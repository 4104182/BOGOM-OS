# SPDX-License-Identifier: AGPL-3.0-only
"""Выбор наблюдения, цена пересмотра и сохранение незавершённых упражнений."""
from dataclasses import replace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/path) for path in (
    'BOGOM-CORE/v2','BOGOM-INTELLIGENCE','BOGOM-INTELLIGENCE/gpu/text3d','BOGOM-MOTION')]

from intelligence import Intelligence
from information_memory import Scope
from inner_goals import Reference
from inner_memory import Trace
from inner_practice import schedule
from inner_shape import context, name
from inner_strategy import split, unique
from semantic_dialogue import Conversation
from semantic_grounding import visual
from semantic_memory import encode

S = Scope('плата','рама','стол','схема','шкала','старт','такт')
B = replace(S,body='другая рама',mount='новый стол',event='другой опыт')
ROOTS = ('отклик','сверка')
KEYS = tuple('абвгд')
SETS = (('в','г','д'),('б','в','г'),('б','в','д'))
P,Q,R = ('а',)*6,('б',)*5,('в',)*4
GOAL = dict(этап=3)


def panel(group=None,tag=0,pulse=('в',)):
    def read(q):
        stage = 0
        rows = [dict(этап=0,метка=0)]
        for i,op in enumerate(q.ticks):
            if stage==0 and op=='а':
                stage = 1
            elif stage==1 and op==group:
                stage = 2
            elif stage==2 and op=='б':
                stage = 3
            rows.append(dict(этап=stage,метка=tag if q.ticks[:i+1]==pulse else 0))
        return Trace(q.ticket,q.scope,q.root,q.ticks,tuple(rows),reset=True,linked=True,
                     at_outcome=True,same_path=True)
    return read


class Practice(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.api = Intelligence.inner_world(self.folder)
        self.rig = panel()
        self.start = self.api.learn('Пульт',S,KEYS[:3],self.rig,roots=ROOTS,depth=0)['episode']

    def test_return_after_partial_overlap(self):
        first = self.api.practice(self.start,S,self.rig,programs=(P,Q,R),budget=26)
        self.assertEqual((first['spent'],first['practice']['pending']),(14,list(Q)))
        after = self.api.practice(first['episode'],S,self.rig,required=Q[:4],budget=10)
        self.assertEqual(after['practice']['word'],list(Q[:4]))
        api = Intelligence.inner_world(self.folder)
        choice = api.plan_practice(after['episode'],S,budget=12)
        self.assertEqual((choice['choice'],choice['selected']),('switch',[list(R)]))
        self.assertEqual((choice['expected'],choice['cost']),(3,10))
        self.assertEqual(choice['forced'],dict(expected=1,cost=12))
        used = api.practice(after['episode'],S,self.rig,budget=12)
        self.assertEqual(used['proposal'],choice)
        self.assertEqual((used['acquired'],used['spent']),(3,10))
        self.assertEqual(api.plan_practice(used['episode'],S)['selected'],[list(Q)])

    def test_resume_on_tie_or_without_overlap(self):
        result = self.api.practice(self.start,S,self.rig,programs=(P,Q,R),budget=26)
        urgent = self.api.practice(result['episode'],S,self.rig,required=('б','в'),budget=6)
        choice = self.api.plan_practice(urgent['episode'],S,budget=12)
        self.assertEqual((choice['choice'],choice['selected']),('resume',[list(Q)]))
        equal = schedule([('а','в'),('б','в')],set(),6,('б','в'))
        self.assertEqual(equal['choice'],'resume')

    def test_covered_programs_do_not_cancel_required_check(self):
        used = self.api.practice(self.start,S,self.rig,programs=[Q],budget=12)
        skip = self.api.practice(used['episode'],S,self.fail,budget=12)
        self.assertEqual((skip['status'],skip['spent']),('covered',0))
        explicit = self.api.practice(used['episode'],S,self.rig,required=Q,budget=12)
        self.assertEqual((explicit['acquired'],explicit['spent']),(0,12))

    def test_insufficient_budget_never_substitutes_for_request(self):
        stop = self.api.practice(self.start,S,self.fail,required=P,programs=[R],budget=12)
        self.assertEqual((stop['status'],stop['needed'],stop['spent']),('required_pending',14,0))
        self.assertEqual(self.api.latest('Пульт')['episode'],self.start)
        self.assertEqual(self.api.plan_practice(self.start,S,budget=0)['status'],'budget')

    def test_same_history_counted_once(self):
        plan = schedule([('б','б','б'),('б','б','в'),('в','в','в')],{('б',),('в',)},16)
        self.assertEqual(plan['expected'],4)
        self.assertEqual(plan['remaining'],1)
        self.assertEqual(plan['selected'],[list('ббб'),list('ввв')])

    def test_planning_does_not_read_or_write_and_precedes_observation(self):
        before = self.api.memory.get(self.start)
        plan = self.api.plan_practice(self.start,S,budget=8)
        self.assertEqual(self.api.memory.get(self.start),before)
        self.assertEqual(self.api.latest('Пульт')['episode'],self.start)
        self.assertFalse(plan['observed'] or plan['executable'])
        self.assertLessEqual(len(plan['programs']),12)
        seen = []
        def check(q):
            seen.append(q.root)
            recorded = self.api.memory.get(q.episode).active('inner_intention')[0].data
            self.assertEqual(recorded['proposal'],plan)
            self.assertEqual(q.actions,tuple(plan['selected'][0]))
            return self.rig(q)
        d = self.api.practice(self.start,S,check,budget=8)
        self.assertEqual(d['status'],'checked')
        self.assertEqual(seen,list(ROOTS))

    def test_bad_path_or_changed_context_cannot_supply_a_lesson(self):
        self.assertEqual(self.api.practice(self.start,B,self.fail)['status'],'changed')
        def bad(q):
            return replace(self.rig(q),same_path=False)
        stopped = self.api.practice(self.start,S,bad,required=Q)
        self.assertEqual(stopped['status'],'path_unverified')
        self.assertEqual(self.api.plan_practice(self.start,S)['status'],'superseded')
        self.assertFalse(stopped['practice']['observed'])

    def test_revise_and_retain_original(self):
        changed = panel(tag=7,pulse=('б','в'))
        d = self.api.practice(self.start,S,changed,required=('б','в'),budget=1024)
        self.assertEqual(d['status'],'revised')
        self.assertGreater(d['spent'],6)
        self.assertTrue(d['practice']['refuted'])
        for row,value in [(d['episode'],7),(self.start,0)]:
            previous = self.api.recall(row,S)
            self.assertEqual(max(y['метка'] for y in previous['model']['frames']),value)
        self.api.withdraw(self.start,'ошибка исходного замера')
        self.assertEqual(self.api.plan_practice(d['episode'],S)['status'],'withdrawn')

    def test_pending_mission_precedes_exercise(self):
        d = self.api.solve_task(self.start,S,GOAL,self.rig,simultaneous=KEYS[:3],checks=1)
        self.assertEqual(d['status'],'attempt_limit')
        self.assertEqual(self.api.practice(d['episode'],S,self.fail)['status'],'task_pending')

    def test_arguments_and_limits(self):
        for options in [dict(programs=[()]),dict(programs=['а']),dict(programs=[Q,Q]),
                        dict(programs=[Q]*13),dict(required=('я',)),dict(budget=True),
                        dict(budget=-1),dict(required=[]),dict(budget=8193)]:
            with self.assertRaises(ValueError):
                self.api.plan_practice(self.start,S,**options)

    def test_dialogue_requires_command_and_private_copy(self):
        book = self.api.memory
        image = visual(encode(dict(seed=0,parts=[
            ['box',x,0,0,.03,.35,.55,0,0,0] for x in (-1,1,0,0)])))
        subject = book.remember(dict(kind='display',attempt='A',geometry=image['geometry']),'Лад',visual=image)
        book.add(subject,'name',dict(text='Лад'))
        saved = book.get(subject)
        c = Conversation(self.folder)
        self.assertIn('различаю',c.intent('Изучи поведение «Лад»'))
        episode = self.api.latest(name(subject),context(saved))['episode']
        self.assertIn('Во всём плане',c.intent('Какое упражнение ты выберешь для «Лад»?'))
        self.assertIsNone(c.intent('Проверь следующее упражнение для «Лад»?'))
        self.assertIn('доступ',c.intent('Проверь следующее упражнение в модели «Пульт»'))
        self.assertEqual(self.api.latest(name(subject),context(saved))['episode'],episode)
        self.assertIn('одно упражнение',c.intent('Проверь следующее упражнение для «Лад»'))
        self.assertIn('Внешнего подтверждения нет',Conversation(self.folder).intent(
            'Что показало упражнение для «Лад»?'))
        self.assertIn('Исходных событий — 1',c.intent('Сколько было проверок для «Лад»?'))
        latest = self.api.latest(name(subject),context(saved))
        self.assertTrue(latest['reused_model'])
        self.assertEqual(latest['spent'],2*(1+len(latest['practice']['word'])))
        self.assertEqual(book.get(subject),saved)

    def test_existing_skill_after_practice_keeps_the_same_basis(self):
        solved = self.api.solve_task(self.start,S,dict(этап=1),self.rig)
        used = self.api.practice(solved['episode'],S,self.rig,required=Q,budget=12)
        c = Conversation(self.folder)
        self.assertIn('Проверенный путь',c.intent('Какой навык ты запомнил в модели «Пульт»?'))
        self.assertIn('Отозвал',c.intent('Отзови навык в модели «Пульт»'))
        self.assertEqual(self.api.skill(solved['episode'])['status'],'withdrawn')
        self.assertEqual(self.api.recall(used['episode'])['status'],'model')

    def test_paid_attempts_distinct_from_events_and_utility(self):
        for i in range(2):
            used = self.api.practice(self.start,S,self.rig,required=Q,budget=12)
            self.start = used['episode']
        new = Intelligence.inner_world(self.folder)
        history = new.practice_history(self.start,S)
        self.assertEqual(history,new.practice_history(self.start,S))
        self.assertEqual((history['attempts'],history['events']),(2,1))
        self.assertEqual([r['repeated'] for r in history['records']],[False,True])
        self.assertEqual(history['programs'][0]['first_match'],history['records'][0]['episode'])
        self.assertEqual(history['programs'][0]['matched'],2)
        self.assertEqual(history['programs'][0]['external_matches'],0)
        self.assertIsNone(history['utility'])
        self.assertEqual(new.practice_history(self.start,B)['status'],'changed')

    def test_independent_comparison_is_one_attempt(self):
        ref = Reference('внешний',panel(),True,True,True)
        d = self.api.solve_task(self.start,S,dict(этап=1),self.rig,reference=ref)
        history = self.api.practice_history(d['episode'],S)
        self.assertEqual((history['attempts'],history['events']),(1,1))
        record = history['records'][0]
        self.assertEqual((record['role'],record['external'],record['reference']),
                         ('verification','matched','внешний'))
        self.assertEqual(record['spent'],6)
        self.assertEqual(history['programs'][0]['external_matches'],1)


class Strategy(TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.api = Intelligence.inner_world(Path(tmp.name))
        cls.visible = cls.make(('в',),0)
        cls.hidden = cls.make(('в','г'),1)

    @classmethod
    def make(cls,pulse,depth):
        sources = []
        for i,group in enumerate(SETS):
            rig = panel(group,i+1,pulse)
            row = cls.api.learn('пример'+str(i)+str(depth),S,KEYS,rig,
                                roots=ROOTS,depth=depth,budget=4096)
            d = cls.api.solve_task(row['episode'],S,GOAL,rig,simultaneous=KEYS,
                                   via=[dict(этап=1)],checks=128,skills=(),budget=8192)
            sources.append(d['skill'])
        return sources

    def begin(self,rig,**options):
        row = self.api.learn(self.id(),B,KEYS,rig,roots=ROOTS,depth=0)
        return row['episode'],dict(dict(skills=self.visible,simultaneous=KEYS,
                                        via=[dict(этап=1)],checks=1),**options)

    def test_choose_by_common_observations(self):
        rig = panel(SETS[-1],3)
        row,args = self.begin(rig)
        p = self.api.plan_task(row,B,GOAL,**args)
        strategy = p['strategy']
        self.assertEqual(strategy['mode'],'one_hint')
        self.assertEqual(strategy['compatible'],self.visible[-1:])
        self.assertEqual(strategy['sources'][0]['witness']['actions'],['в'])
        self.assertFalse(strategy['accepted'] or strategy['localised'] or p['observed'])
        naive = self.api.solve_task(row,B,GOAL,rig,advice='ordered',**args)
        self.assertEqual(naive['status'],'attempt_limit')
        row,args = self.begin(rig)
        d = self.api.solve_task(row,B,GOAL,rig,**args)
        self.assertEqual(d['status'],'verified_on_copy')
        self.assertEqual(d['attempts'][0]['selected']['suggested_by'],self.visible[2])
        self.assertEqual([x['kind'] for x in d['attempts']],['joint_search','verification'])
        self.assertEqual((d['joint_checks'],d['external']),(1,'not_requested'))

    def test_unseen_answer_keeps_structure_without_old_prediction(self):
        rig = panel(SETS[1],99)
        row,args = self.begin(rig)
        p = self.api.plan_task(row,B,GOAL,**args)
        self.assertEqual(p['strategy']['mode'],'structure_only')
        self.assertEqual(p['strategy']['compatible'],[])
        self.assertEqual((p['strategy']['structural'],p['strategy']['all_hints']),(3,18))
        self.assertTrue(all(h['structure_only'] for h in p['suggestions']))
        reverse = self.api.plan_task(row,B,GOAL,**dict(args,skills=self.visible[::-1]))
        self.assertEqual(p['suggestions'],reverse['suggestions'])
        trial = self.api.solve_task(row,B,GOAL,rig,**args)
        plain,args = self.begin(rig,skills=())
        other = self.api.solve_task(plain,B,GOAL,rig,**args)
        self.assertEqual(trial['status'],'verified_on_copy')
        self.assertEqual(other['status'],'attempt_limit')
        self.assertFalse(trial['executable'])

    def test_changing_mechanism_can_fool_a_familiar_pulse(self):
        rig = panel(SETS[2],1)
        row,args = self.begin(rig)
        d = self.api.solve_task(row,B,GOAL,rig,**args)
        self.assertEqual(d['status'],'attempt_limit')
        self.assertIsNone(d['attempts'][0]['selected'])
        self.assertEqual(d['attempts'][0]['proposal']['strategy']['structural'],2)
        self.assertEqual(self.api.skill(d['episode'])['status'],'no_skill')
        self.assertEqual(self.api.continue_task(d['episode'],B,rig)['attempts'][0]['reused'],1)

    def test_reject_costly_discriminator_before_buying_it(self):
        rig = panel(SETS[-1],3,('в','г'))
        row,args = self.begin(rig,skills=self.hidden)
        p = self.api.plan_task(row,B,GOAL,**args)
        s = p['strategy']
        self.assertEqual((s['mode'],s['direct']),('unresolved',18))
        self.assertIsNone(s['question'])
        self.assertEqual((s['declined']['cost'],s['declined']['without_revision']),(6,12))
        self.assertEqual(self.api.solve_task(row,B,GOAL,rig,**args)['spent'],6)

    def test_comparison_policy_pays_for_question_and_revision(self):
        rig = panel(SETS[-1],3,('в','г'))
        row,args = self.begin(rig,skills=self.hidden,advice='probe')
        plan = self.api.plan_task(row,B,GOAL,**args)
        question = plan['strategy']['question']
        self.assertFalse(question['includes_revision'])
        self.assertEqual((question['word'],question['worst']),(['в','г'],12))
        cost = []
        def check(q):
            if not cost:
                intent = self.api.memory.get(q.episode).active('inner_intention')[0].data
                self.assertEqual(intent['proposal'],plan)
            cost.append(len(q.actions)+1)
            return rig(q)
        d = self.api.solve_task(row,B,GOAL,check,**args)
        self.assertEqual(d['status'],'verified_on_copy')
        self.assertEqual([x['kind'] for x in d['attempts']],['diagnostic','joint_search','verification'])
        self.assertEqual(d['spent'],sum(cost))
        self.assertGreater(d['spent'],question['worst'])
        self.assertFalse(d['executable'])

    def test_no_question_if_not_enough_for_comparison(self):
        rig = panel(SETS[-1],3,('в','г'))
        row,args = self.begin(rig,skills=self.hidden,advice='probe')
        d = self.api.solve_task(row,B,GOAL,rig,budget=6,**args)
        self.assertEqual(d['attempts'][0]['kind'],'joint_search')
        self.assertEqual(d['spent'],6)

    def test_permission_and_reference_still_required(self):
        rig = panel(SETS[2],3)
        row,args = self.begin(rig,simultaneous=KEYS[:2])
        p = self.api.plan_task(row,B,GOAL,**args)
        self.assertFalse(p['suggestions'])
        with self.assertRaises(ValueError):
            self.api.plan_task(row,B,GOAL,advice='unchecked',**args)
        args['simultaneous'] = KEYS
        ref = Reference(ROOTS[0],panel(),True,True,True)
        stop = self.api.solve_task(row,B,GOAL,self.fail,reference=ref,**args)
        self.assertEqual(stop['external'],'shared_source')
        ref = replace(ref,root='отдельно')
        stop = self.api.solve_task(row,B,GOAL,rig,reference=ref,**args)
        self.assertEqual(stop['status'],'reference_conflict')
        self.assertEqual(self.api.skill(stop['episode'])['status'],'no_skill')

    def test_duplicates_are_not_votes(self):
        hint = dict(origin=['а'],inputs=['б','в'],source='первый')
        copy = dict(origin=['а'],inputs=['в','б'],source='второй')
        self.assertEqual(unique([hint,copy]),[hint])

    def test_priced_split_keeps_a_cheap_useful_question(self):
        # Одинаковое начало. В одной версии конец длинной программы иной.
        # Пять прямых предложений на ветвь, цена каждого с общим длинным началом.
        from inner_model import learn
        word = ('а','а')
        samples = {():dict(x=0),('а',):dict(x=0),('б',):dict(x=0)}
        model = learn(('а','б'),samples,self.fail,lambda _:None,0)['model']
        banks = {}
        for tag in (0,1):
            table = dict(samples)
            table[word] = dict(x=tag)
            def read(w,why):
                for i in range(len(w)+1):
                    table[w[:i]] = dict(x=int(w[:i]==word)*tag)
            learn(('а','б'),table,read,lambda _:None,0)
            banks[tag] = table
        hints = [dict(origin=['б']*n,inputs=['а','б'],source=n%2) for n in range(3,13)]
        before = dict(samples)
        q,_ = split(banks,hints,samples,14,model,0,False)
        self.assertEqual(q['word'],list(word))
        self.assertTrue(q['includes_revision'])
        self.assertGreater(max(b['revision'] for b in q['branches']),0)
        self.assertEqual(samples,before)

    def test_question_reserved_for_scarce_joint_checks(self):
        controls = KEYS[:3]
        old = []
        for n,combination in enumerate([('а','б'),('а','в'),('б','в')]):
            rig = panel(combination,n,('в','в'))
            row = self.api.learn('пример'+str(n),S,controls,rig,roots=ROOTS,depth=1,budget=4096)
            self.assertEqual(row['status'],'model')
            d = self.api.solve_task(row['episode'],S,GOAL,rig,skills=(),checks=128,
                                    simultaneous=controls,via=[dict(этап=1)],budget=8192)
            self.assertEqual(d['status'],'verified_on_copy')
            old.append(d['skill'])
        row = self.api.learn('Цепочка',B,controls,rig,roots=ROOTS,depth=0)['episode']
        args = dict(skills=old,simultaneous=controls,after=('б',)*28,limit=4,via=[dict(этап=1)])
        direct = self.api.plan_task(row,B,GOAL,checks=3,**args)['strategy']
        self.assertIsNone(direct['question'])
        self.assertEqual(direct['declined']['reason'],'direct_menu_fits')
        rare = self.api.plan_task(row,B,GOAL,checks=1,**args)['strategy']
        self.assertLess(rare['question']['worst'],rare['direct'])
        self.assertTrue(rare['question']['includes_revision'])
        result = self.api.solve_task(row,B,GOAL,rig,checks=1,**args)
        self.assertEqual(result['status'],'verified_on_copy')
        self.assertEqual(result['joint_checks'],1)
        self.assertEqual(result['attempts'][0]['kind'],'diagnostic')
        self.assertEqual(result['attempts'][1]['selected']['suggested_by'],old[2])
        self.assertEqual(result['attempts'][-1]['kind'],'verification')


class Remount(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.api = Intelligence.inner_world(Path(tmp.name))
        self.a = self.skill(S)

    def skill(self,scope,tag=0,after=()):
        rig = panel(tag=tag,pulse=('б',))
        d = self.api.learn('Запись',scope,KEYS[:2],rig,roots=ROOTS,depth=0)
        return self.api.solve_task(d['episode'],scope,dict(этап=1),rig,skills=(),after=after)['skill']

    def test_compare_after_mount_change_without_claim_of_identity(self):
        p = self.skill(replace(S,mount='второй',event='другой'))
        r = self.api.compare_skills(self.a,p)
        self.assertEqual(r['status'],'matched_after_remount')
        self.assertFalse(r['accepted'] or r['localised'] or r['executable'])
        self.assertEqual(set(r['shared_roots']),set(ROOTS))
        self.api.withdraw_skill(self.a,'поменялась установка')
        self.assertEqual(self.api.compare_skills(self.a,p)['status'],'skill_unavailable')

    def test_look_at_prefixes_even_when_final_frame_is_the_same(self):
        l = self.skill(S,after=('б',))
        r = self.skill(replace(S,mount='новый',event='дальше'),tag=3,after=('б',))
        review = self.api.compare_skills(l,r)
        self.assertEqual((review['status'],review['changes']),('different_response',[1]))
        self.assertTrue(review['same_end'])
        self.assertEqual(self.api.compare_skills(self.a,r)['status'],'different_program')

    def test_do_not_confuse_event_mount_and_body(self):
        self.assertEqual(self.api.compare_skills(self.a,self.a)['status'],'same_record')
        for change,status in [(dict(mount='ещё'),'same_event'),(dict(event='повтор'),'repeated_mount'),
                              (dict(body='другое',event='2'),'scope_changed'),
                              (dict(calibration='другая',event='3'),'scope_changed')]:
            self.assertEqual(self.api.compare_skills(self.a,self.skill(replace(S,**change)))['status'],status)
