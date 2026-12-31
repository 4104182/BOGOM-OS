# SPDX-License-Identifier: AGPL-3.0-only
"""Модель и наблюдатель разделены. Оценка знает скрытый переход, поиск получает только снимки."""
import copy
from dataclasses import replace
from itertools import product
from pathlib import Path
import math
import sys
import tempfile
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/path) for path in (
    'BOGOM-CORE/v2','BOGOM-INTELLIGENCE','BOGOM-INTELLIGENCE/gpu/text3d','BOGOM-MOTION')]

from intelligence import Intelligence
from semantic_dialogue import Conversation
from semantic_grounding import visual, world_source
from semantic_memory import Meanings, encode
from information_memory import Scope
from inner_memory import Trace
from world_fixture import WorldCell
from world_memory import Worlds
import inner_model as engine

S = Scope('object','tool','base','settings','scale','event','window')
ROOTS = ('first','second')
ACT = ('вверх','вниз')


def sense(q,trajectory):
    return Trace(q.ticket,q.scope,q.root,q.actions,tuple(trajectory),
                 reset=True,linked=True,at_outcome=True,same_path=True)


def ring(word,n=5):
    pos = 0
    yield dict(цель=False,готов=True)
    for a in word:
        pos = (pos+(1 if a==ACT[0] else -1))%n
        yield dict(цель=pos==n//2,готов=pos!=n//2)


def read(q):
    return sense(q,ring(q.actions))


class Discrete(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.book = Meanings(self.folder)
        self.api = Intelligence.inner_world(self.folder)
        self.name = 'Кольцо'

    def study(self,observer=read,**opts):
        return self.api.learn(self.name,S,ACT,observer,roots=ROOTS,**opts)

    def test_histories_that_look_the_same(self):
        r = self.study()
        self.assertEqual(r['status'],'model')
        model = r['model']
        self.assertEqual(len(model['frames']),5)
        self.assertEqual(len({encode(y) for y in model['frames']}),2)
        for t in r['witnesses']:
            self.assertTrue(t['continuation'])
            for k,output in (('left','first'),('right','second')):
                self.assertEqual(list(ring(t[k]))[-1],t['visible'])
                self.assertEqual(list(ring(t[k]+t['continuation']))[-1],t[output])
            self.assertNotEqual(t['first'],t['second'])
        for word in product(ACT,repeat=8):
            self.assertEqual([x for _,x in engine.simulate(model,word)],list(ring(word)))

    def test_no_impossible_pair_from_independent_marginals(self):
        r = self.study()
        p = self.api.plan(r['episode'],S,dict(цель=True,готов=True))
        self.assertEqual(p['status'],'not_found')
        p = self.api.plan(r['episode'],S,dict(цель=True))
        self.assertEqual(p['actions'],[ACT[0]]*2)
        self.assertFalse(p['executable'])
        self.assertEqual(self.api.plan(r['episode'],S,dict(цель=True),limit=1)['status'],'not_found')
        p = self.api.plan(r['episode'],S,dict(цель=True),after=[ACT[1]]*2)
        self.assertEqual(p['actions'],[ACT[1]])
        self.assertEqual(self.api.plan(r['episode'],S,dict(цель=True),after=[ACT[0]]*2)['actions'],[])

    def test_no_observer_or_writes_during_rollout(self):
        calls = []
        def observed(q):
            calls.append(q)
            return read(q)
        r = self.study(observed)
        word = [ACT[1]]*15
        paid = len(calls)
        old = self.book.get(r['episode'])
        guess = Intelligence.inner_world(self.folder).predict(r['episode'],S,word)
        self.assertFalse(guess['steps'][-1]['seen'])
        self.assertEqual([x['frame'] for x in guess['steps']],list(ring(word)))
        self.assertEqual(self.book.get(r['episode']),old)
        self.assertEqual(len(calls),paid)
        self.assertEqual(sum(len(q.actions)+1 for q in calls),r['spent'])
        self.assertEqual(len({q.ticket for q in calls}),paid)
        self.assertEqual(self.api.recall(r['episode'],S),r)

    def test_prediction_before_probe_and_no_outcome_leak(self):
        r = self.study()
        word = (ACT[1],)*9
        frozen = self.api.predict(r['episode'],S,word)
        def control(q):
            events = self.book.get(q.episode).active('inner_plan')
            self.assertNotIn('forecast',vars(q))
            plan = events[0].data
            self.assertEqual(plan['forecast'],frozen['steps'])
            self.assertIn(q.ticket,[s['ticket'] for s in plan['requests']])
            return read(q)
        after = self.api.check(r['episode'],S,word,control)
        self.assertEqual(after['review']['forecast'],frozen['steps'])
        self.assertEqual(after['review']['differences'],[])
        self.assertEqual(after['spent'],20)
        self.assertEqual(self.api.predict(r['episode'],S,word)['status'],'superseded')
        self.assertEqual(self.api.recall(r['episode']),r)

    def test_goal_replanned_after_an_unseen_history(self):
        def delayed(q):
            frames = [dict(lit=False)]
            for i,a in enumerate(q.actions):
                last = q.actions[max(0,i-3):i]
                frames.append(dict(lit=a=='p' and last!=('w',)*3))
            return sense(q,frames)
        r = self.api.learn(self.name,S,('p','w'),delayed,roots=ROOTS)
        goal = dict(lit=True)
        for cost in (0,9):
            d = self.api.pursue(r['episode'],S,goal,self.fail,after=['w']*3,budget=cost)
            self.assertEqual((d['status'],d['spent']),('budget',0))
        d = self.api.pursue(r['episode'],S,goal,delayed,after=['w']*3,budget=2048)
        self.assertEqual(d['status'],'verified_on_copy')
        self.assertFalse(d['executable'])
        self.assertEqual([x['actions'] for x in d['attempts']],[['p'],['p','p']])
        self.assertEqual([x['review']['differences'] for x in d['attempts']],[[4],[]])
        self.assertEqual(d['spent'],sum(self.api.recall(x['episode'])['spent'] for x in d['attempts']))
        for x in d['attempts']:
            self.assertEqual(self.book.get(x['episode']).active('inner_start')[0].data['goal'],goal)

    def test_return_may_hide_an_accumulating_effect(self):
        def delayed(q):
            return sense(q,[dict(open=n>=6) for n in range(len(q.actions)+1)])
        goal = dict(open=True)
        r = self.study(delayed)
        self.assertEqual(len(r['model']['frames']),1)
        plan = self.api.plan(r['episode'],S,goal,limit=9)
        self.assertEqual(plan['status'],'not_found')
        self.assertEqual(len(plan['probe']),9)
        d = self.api.pursue(r['episode'],S,goal,delayed,limit=9,budget=4096)
        self.assertEqual(d['status'],'verified_on_copy')
        check,solution = d['attempts']
        self.assertEqual(check['review']['differences'],[6,7,8,9])
        self.assertEqual(len(solution['actions']),6)
        for item,aim in zip(d['attempts'],('explore','target')):
            self.assertEqual(self.book.get(item['episode']).active('inner_plan')[0].data['aim'],aim)

    def test_failed_search_never_claims_impossibility_or_success(self):
        flat = lambda q:sense(q,[dict(open=False)]*(len(q.actions)+1))
        r = self.study(flat)
        d = self.api.pursue(r['episode'],S,dict(open=True),flat,attempts=6,limit=5)
        self.assertEqual(d['status'],'attempt_limit')
        self.assertEqual(len({tuple(t['actions']) for t in d['attempts']}),6)
        self.assertFalse(d['executable'])

    def test_seek_novel_subsequences_after_exhausting_cycles(self):
        acts = ('x','y')
        words = ['x'*12,'y'*12,'xy'*6,'yx'*6]
        seen = {tuple(w[:n]):{} for w in words for n in range(13)}
        next_word = engine.novel_sequence(acts,(),12,seen)
        triples = {tuple(w[k:k+3]) for w in words+[next_word] for k in range(len(w)-2)}
        self.assertEqual(triples,set(product(acts,repeat=3)))
        seen.update({w:{} for n in range(5) for w in product(acts,repeat=n)})
        self.assertEqual(engine.novel_sequence(acts,(),4,seen),())

    def test_combine_different_return_cycles(self):
        trigger = tuple('xyxyxy')
        def delayed(q):
            return sense(q,[dict(open=q.actions[:n][-6:]==trigger) for n in range(len(q.actions)+1)])
        r = self.api.learn(self.name,S,('x','y'),delayed,roots=ROOTS)
        d = self.api.pursue(r['episode'],S,dict(open=True),delayed,limit=10,budget=8192)
        self.assertEqual(d['status'],'verified_on_copy')
        self.assertTrue(all(t['exploratory'] for t in d['attempts'][:-1]))
        self.assertEqual(d['attempts'][-1]['actions'],list(trigger))
        self.assertEqual(d['attempts'][-1]['review']['differences'],[])

    def test_unseen_continuation_can_refute_old_model(self):
        def probe(q):
            return sense(q,ring(q.actions,n=6))
        before = self.study(probe)
        self.assertEqual(len(before['model']['frames']),1)
        word = (ACT[0],)*6
        after = self.api.check(before['episode'],S,word,probe,budget=4096)
        self.assertEqual(after['review']['differences'],[3])
        self.assertEqual(after['status'],'model')
        self.assertGreater(len(after['model']['frames']),1)
        for w in product(ACT,repeat=6):
            self.assertEqual([x for _,x in engine.simulate(after['model'],w)],list(ring(w,n=6)))
        self.assertEqual(self.api.recall(before['episode']),before)

    def test_same_prefix_disagreement_stops_reuse(self):
        r = self.study()
        def shifted(q):
            d = read(q)
            return replace(d,frames=(dict(цель=True,готов=False),)+d.frames[1:])
        newer = self.api.check(r['episode'],S,[ACT[0]],shifted)
        self.assertEqual(newer['status'],'inconsistent')
        self.assertEqual(newer['review']['differences'],[0])
        self.assertNotIn('model',self.api.latest(self.name))
        self.assertEqual(self.api.predict(r['episode'],S,[])['status'],'superseded')
        self.assertEqual(self.api.recall(r['episode']),r)

    def test_all_context_fields_and_endpoint(self):
        for k in vars(S):
            def wrong(q):
                return replace(read(q),scope=replace(S,**{k:'elsewhere'}))
            self.assertEqual(self.study(wrong)['status'],'changed')
        for change,status in [({'linked':False},'unbound'),({'reset':False},'no_reset'),
                              ({'same_path':False},'path_unverified'),({'at_outcome':False},'proxy'),
                              ({'applied':('other',)},'wrong_action'),({'frames':()},'incomplete'),
                              ({'root':'third'},'wrong_request'),({'ticket':'old'},'wrong_request')]:
            self.assertEqual(self.study(lambda q:replace(read(q),**change))['status'],status)
        self.assertEqual(self.study(lambda q:None)['status'],'unavailable')
        self.assertEqual(self.api.learn('A',S,ACT,self.fail,roots=('Same','same'))['status'],'shared_source')

    def test_disagree_or_replay(self):
        def other(q):
            return sense(q,[dict(цель=True,готов=False)]*(len(q.actions)+1))
        stop = self.study(lambda q:read(q) if q.root==ROOTS[0] else other(q))
        self.assertEqual(stop['status'],'disagreement')
        self.assertNotIn('model',stop)
        # Полная согласованная подмена обоих путей внешне правдоподобна.
        forged = self.study(other)
        self.assertNotEqual(forged['model']['frames'][0],next(ring(())))
        self.assertFalse(forged['executable'])

    def test_budget_resume_and_checked_repetition(self):
        r = self.study(budget=5)
        self.assertEqual((r['status'],r['spent']),('budget',2))
        self.assertEqual(self.api.resume(r['episode'],replace(S,window='late'),self.fail)['status'],'changed')
        again = Intelligence.inner_world(self.folder).resume(r['episode'],S,read)
        self.assertEqual(again['status'],'model')
        word = [ACT[0]]*8
        limited = self.api.check(again['episode'],S,word,self.fail,budget=17)
        self.assertEqual((limited['status'],limited['spent']),('budget',0))
        complete = self.api.resume(limited['episode'],S,read)
        self.assertEqual(complete['review']['differences'],[])
        self.assertEqual(complete['spent'],18)

    def test_revocation_disables_descendant_only(self):
        r = self.study()
        new = self.api.check(r['episode'],S,ACT,read)
        other = self.api.learn('Другая',S,ACT,read,roots=ROOTS)
        self.assertTrue(self.api.withdraw(r['episode'],'ошибка опоры'))
        self.assertFalse(self.api.withdraw(r['episode'],'повтор'))
        h = Intelligence.inner_world(self.folder)
        self.assertEqual(h.predict(new['episode'],S,ACT)['status'],'withdrawn')
        self.assertEqual(h.recall(other['episode']),other)

    def test_unfinished_and_corrupt_history(self):
        self.study()
        def interrupt(q):
            raise RuntimeError
        with self.assertRaises(RuntimeError):
            self.study(interrupt)
        d = self.api.latest(self.name,S)
        self.assertEqual(d['status'],'unfinished')
        with self.book.transaction(True) as db:
            db.execute("UPDATE meanings SET payload='{}' WHERE kind='inner_plan' AND episode=?",(d['episode'],))
        with self.assertRaises(ValueError):
            self.api.latest(self.name,S)

    def test_schema_limits_and_missing_binding(self):
        r = self.study()
        self.assertEqual(self.api.predict(r['episode'],None,ACT)['status'],'changed')
        self.assertEqual(self.api.check(r['episode'],replace(S,body='new'),ACT,self.fail)['status'],'changed')
        self.assertEqual(self.api.plan(r['episode'],replace(S,mount='x'),dict(цель=True))['status'],'changed')
        for bad in ((),('x','x'),('a','b','c','d','e','f','g')):
            with self.assertRaises(ValueError):
                self.api.learn(self.name,S,bad,self.fail,roots=ROOTS)
        for bad in ((ACT[0],)*33,('other',),'up'):
            with self.assertRaises(ValueError):
                self.api.predict(r['episode'],S,bad)
        with self.assertRaises(ValueError):
            self.api.plan(r['episode'],S,dict(время=True))
        def schema(q):
            return sense(q,[dict(бит=False)]+[dict(бит=1)]*len(q.actions))
        self.assertEqual(self.study(schema)['status'],'schema_changed')

    def test_chat_uses_existing_predictions(self):
        r = self.study()
        before = self.book.get(r['episode'])
        answer = Conversation(self.folder).intent('Что будет в модели «Кольцо» после вверх, вверх?')
        self.assertIn('цель — да',answer)
        self.assertEqual(self.book.get(r['episode']),before)

    def test_copy_and_chat_return(self):
        image = visual(encode(dict(seed=0,parts=[
            ['box',x,0,0,.03,.35,.55,0,0,0] for x in (-1,1,0,0)])))
        subject = self.book.remember(dict(kind='display',attempt='A',geometry=image['geometry']),'Лад',visual=image)
        self.book.add(subject,'name',dict(text='Лад'))
        saved = self.book.get(subject)
        c = Conversation(self.folder)
        self.assertIsNone(c.intent('Изучи поведение «Лад»?'))
        self.assertIn('Сначала',c.intent('Как открыть проход в «Лад»?'))
        self.assertIn('различаю',c.intent('Изучи поведение «Лад»'))
        c = Conversation(self.folder)
        self.assertIn('1, затем 3',c.intent('Как открыть проход в «Лад»?'))
        sentence = 'если сдвинуть группы 1, затем 3, 1'
        self.assertIn('закрыт → открыт → закрыт',c.intent('Что будет с «Лад», '+sentence+'?'))
        self.assertIn('совпал',c.intent('Проверь прогноз для «Лад», '+sentence))
        self.assertIn('Проход открылся',c.intent('Проверь, как открыть проход в «Лад»'))
        self.assertEqual(saved,self.book.get(subject))

    def test_ambiguous_names_do_not_choose_a_scene(self):
        for i in range(2):
            ident = self.book.remember(dict(kind='word',term=str(i)),'Лад')
            self.book.add(ident,'name',dict(text='Лад'))
        self.assertIn('одна',Conversation(self.folder).intent('Изучи поведение «Лад»'))

    def test_three_dimensional_prefix_and_old_world_journal(self):
        cell = WorldCell('parallel','experiment',444,layout='open')
        report = Intelligence.imagine(cell.scope,cell.sample,journal=Worlds(self.folder))
        self.assertEqual(report['status'],'reached')
        identity = self.book.remember(world_source(report),'Опыт')
        signals = [(1.,0.,0.),(0.,2.,0.),(0.,0.,3.)]
        before = copy.deepcopy(report)
        r = self.api.motion(identity,signals)
        self.assertEqual(r['status'],'forecast')
        self.assertFalse(r['command_ready'] or r['executable'])
        self.assertEqual(len(r['steps']),3)
        altered = copy.deepcopy(report)
        del altered['events'][r['observations']:]
        self.assertEqual(engine.motion(altered,signals),r)
        altered['events'][0]['query']['sequence'] = -1
        with self.assertRaises(ValueError):
            engine.motion(altered,signals)
        self.assertEqual(before,report)
        self.assertNotEqual(r['steps'][1]['item'],r['steps'][1]['hand'])
        self.assertGreater(r['steps'][2]['error_margin'][0],r['steps'][0]['error_margin'][0])

    def test_motion_stops_at_obstacle_or_boundary(self):
        cell = WorldCell('hand','example',443,layout='wall')
        record = Intelligence.imagine(cell.scope,cell.sample)
        r = engine.motion(record,[(5.,0.,0.)]*10)
        self.assertEqual(r['status'],'obstacle')
        self.assertEqual(r['stopped_before'],len(r['steps'])+1)
        self.assertLess(len(r['steps']),10)
        for invalid in [[],[(1.,2.)],[(math.nan,0.,0.)],[(7.,0.,0.)]]:
            with self.assertRaises(ValueError):
                engine.motion(record,invalid)
