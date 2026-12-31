# SPDX-License-Identifier: AGPL-3.0-only
"""Перестройка способа решения в изолированных профилях."""
from itertools import product
from pathlib import Path
import sys
import tempfile
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/path) for path in (
    'BOGOM-CORE/v2','BOGOM-INTELLIGENCE','BOGOM-INTELLIGENCE/gpu/text3d','BOGOM-MOTION')]
from analogy_memory import task
from intelligence import Intelligence
from semantic_dialogue import Conversation
from semantic_memory import Meanings, digest
from concept_search import find
import state_search as solver
import state_ranges

NORTH = ('лево','право','прямо','(лево затем право)')


def north(q):
    text = q['схема']
    return (text.count('лево')-text.count('право'))%4==0


def heat(цель,сейчас,нагреть):
    return цель-сейчас>1 if нагреть else сейчас-цель>1


def chain(steps):
    t = steps[0]
    for v in steps[1:]:
        t = '('+t+' затем '+v+')'
    return t


class Study(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.book = Meanings(self.folder)
        self.api = Intelligence.analogies(self.folder)

    def episode(self,name='А'):
        return self.book.get(digest(task(name)))

    def start(self):
        for t in NORTH:
            q = {'схема':t}
            self.api.teach('А',q,north(q))

    def gather(self,limit=64,observe=north,**kwargs):
        return Intelligence.expand_reasoning(self.folder,'А',observe,limit=limit,source='опыт',**kwargs)

    def test_self_revision_and_all_pair_witnesses(self):
        self.start()
        self.assertFalse(self.api.concepts())
        result = self.gather(review=north,review_source='повтор')
        self.assertEqual(result['stop'],'verified')
        self.assertFalse(result['executable'])
        d = result['diagnosis']
        first,last = self.episode().active('concept_trial')
        self.assertEqual(d['withdrawn'],first.number)
        self.assertLess(first.number,d['refutation'])
        self.assertLess(d['refutation'],last.number)
        self.assertEqual(d['trial'],last.number)
        self.assertEqual(d['expansion']['sizes'],[2,3,4])
        self.assertEqual(len(d['expansion']['pairs']),6)
        self.assertEqual(set(d['sources']),{'повтор'})
        events = {e.number:e.data for e in self.episode().active('analog_fact')}
        for _,_,x,y in d['expansion']['pairs']:
            self.assertNotEqual(events[x]['outcome'],events[y]['outcome'])
        for proof in d['expansion']['distinctions']:
            a,b,x,y = (events[n] for n in proof['events'])
            self.assertEqual(a['outcome'],b['outcome'])
            self.assertNotEqual(x['outcome'],y['outcome'])
            for piece,whole in ((a,x),(b,y)):
                self.assertEqual(proof['context'].replace('□',piece['inputs'][0]),whole['inputs'][0])
        self.assertTrue(all(n>last.number for n in d['evidence']))
        self.assertEqual(len(self.api.concepts()),1)
        self.assertEqual(list(solver.logical_tables(d['rule'])),[])
        for steps in product(NORTH[:3],repeat=4):
            q = {'схема':chain(steps)}
            r = self.api.predict('А',q,record=False)
            self.assertIs(r['prediction'],north(q))
            self.assertFalse(r['executable'])

    def test_prospective_control_cannot_leak_or_use_old_answers(self):
        self.start()
        received = []
        def check(q):
            self.assertEqual(set(q),{'схема'})
            item = self.episode()
            plan = item.active('concept_trial')[-1]
            self.assertTrue(any(c['inputs']==list(q.values()) for c in plan.data['controls']))
            self.assertNotIn(list(q.values()),[e.data['inputs'] for e in item.active('analog_fact')])
            self.assertIsNone(self.api.predict('А',q,record=False)['prediction'])
            received.append(q)
            return None
        before = self.episode()
        self.assertEqual(self.gather(0)['stop'],'budget')
        self.assertEqual(self.episode(),before)
        r = self.gather(review=check,review_source='другая линия')
        self.assertEqual(r['stop'],'unavailable')
        self.assertEqual(received,[r['diagnosis']['question']])
        self.assertEqual(r['spent'],len(r['log']))
        self.assertEqual(r['log'][-1]['source'],'другая линия')
        self.assertFalse(self.api.concepts())
        one = self.gather(1)
        self.assertEqual(one['stop'],'budget')
        self.assertEqual(one['diagnosis']['evidence'],[self.episode().events[-1].number])
        again = Intelligence.missing_concepts(self.folder,'А',record=False)
        self.assertEqual(one['diagnosis'],again)
        self.assertFalse(Intelligence.abstractions(self.folder/'guest'))
        self.assertEqual(self.gather()['stop'],'verified')
        self.assertEqual(self.gather()['spent'],0)

    def test_no_same_source_immunity(self):
        self.start()
        wrong = self.gather(review=lambda q:not north(q),review_source='опровержение',limit=20)
        self.assertNotEqual(wrong['stop'],'verified')
        self.assertFalse(self.api.concepts())
        self.assertTrue(any(e.data.get('source')=='опровержение' for e in self.episode().events))

    def test_withdrawal_only_breaks_dependent_predictions(self):
        self.start()
        self.gather()
        before = self.episode()
        x = {'схема':chain(['лево']*7)}
        self.assertEqual(self.api.predict('А',x)['status'],'hypothesis')
        self.assertEqual(self.api.teach('А',x,not north(x)),'refuted')
        self.assertFalse(self.api.concepts())
        self.assertEqual(self.episode().events[:len(before.events)],before.events)
        self.assertIsNone(self.api.predict('А',{'схема':chain(['право']*7)})['prediction'])

    def test_scoped_verified_forecast(self):
        self.start()
        r = self.gather()['diagnosis']
        h = r['rule']['horizon']
        self.assertLess(h,solver.MAX_LEAVES)
        for t in ('(лево до право)','(лево затем круг)',chain(['лево']*(h+1))):
            answer = self.api.predict('А',dict(схема=t))
            self.assertEqual(answer['status'],'withheld')
            self.assertIsNone(answer['prediction'])
            self.assertEqual(answer['gap']['stage'],'out_of_scope')
        self.assertEqual(self.api.diagnose('А')['trial'],r['trial'])

    def test_conflict_after_reboot(self):
        self.start()
        self.gather()
        old = self.episode()
        self.assertEqual(self.api.teach('А',{'схема':'( ЛЕВО   Затем  право )'},True),'repeat')
        self.assertEqual(self.episode(),old)
        self.assertEqual(self.api.teach('А',{'схема':'(лево затем право)'},False),'conflict')
        self.assertEqual(self.gather()['spent'],0)
        self.assertFalse(Intelligence.abstractions(self.folder))
        self.assertEqual(self.gather()['stop'],'conflict')
        self.api.teach('А',{'схема':'(лево затем право)'},True,correct=True)
        self.assertFalse(self.api.concepts())
        self.assertEqual(self.gather()['stop'],'verified')
        self.assertGreater(self.api.diagnose('А')['trial'],old.events[-1].number)

    def test_boolean_projection_only_when_all_states_agree(self):
        def read(q):
            return 'нет' not in q['схема']
        for t in ('да','нет','(нет вместе да)'):
            self.api.teach('А',dict(схема=t),read(dict(схема=t)))
        r = self.gather(observe=read)
        self.assertEqual(r['stop'],'verified')
        self.assertEqual(r['diagnosis']['expansion']['sizes'],[2])
        for present in (True,False):
            self.api.teach('Б',dict(ключ=present,билет=present),present)
        q = dict(ключ=True,билет=False)
        self.assertIs(self.api.predict('Б',q)['prediction'],False)
        saved = self.episode('Б')
        self.api.recheck('А')
        self.assertIsNone(self.api.predict('Б',q,record=False)['prediction'])
        self.assertEqual(saved,self.episode('Б'))
        self.assertEqual(self.api.teach('Б',q,False),'outdated')

    def test_missing_input_or_broken_context_cannot_be_a_probe(self):
        self.start()
        with self.assertRaises(ValueError):
            self.gather(review=lambda q:True)
        with self.assertRaises(ValueError):
            self.gather(review_source='имя')
        with self.assertRaises(ValueError):
            self.gather(limit=513)
        def change(q):
            self.api.teach('А',dict(схема='(лево затем право)'),False)
            return True
        self.assertEqual(self.gather(observe=change)['stop'],'changed')
        self.assertEqual(self.gather()['stop'],'conflict')

    def test_ambiguous_evidence_is_neither_a_label_nor_an_inconsistent_model(self):
        self.start()
        for compatible,stop in [(frozenset([True,False]),'indistinguishable'),
                                (frozenset(),'incompatible')]:
            r = self.gather(review=lambda q:compatible,review_source='датчик')
            self.assertEqual(r['stop'],stop)
            self.assertEqual(r['log'][-1]['compatible'],sorted(compatible))
            self.assertEqual(r['diagnosis']['evidence'],[])
            self.assertFalse(self.api.concepts())
        with self.assertRaises(ValueError):
            self.gather(review=lambda q:frozenset([0,1]),review_source='данные')
        self.assertEqual(self.gather(review=lambda q:frozenset([north(q)]),
                                     review_source='новые данные')['stop'],'verified')

    def test_removed_counterexample_cannot_reactivate_an_old_plan(self):
        self.start()
        old = self.gather()['diagnosis']
        self.api.teach('А',dict(схема=chain(['лево']*7)),True)
        item = self.episode()
        self.assertFalse(self.api.concepts())
        self.book.add(item.identity,'withdraw',{},replaces=item.events[-1].number)
        self.assertFalse(self.api.concepts())
        result = self.api.diagnose('А')
        self.assertEqual(result['stage'],'test')
        self.assertNotEqual(result['trial'],old['trial'])

    def test_read_only_and_chat(self):
        h = Conversation(self.folder)
        for t in NORTH:
            y = 'да' if north(dict(схема=t)) else 'нет'
            self.assertIn('Запомнил',h.intent('Пример «А»: схема '+t+' — '+y))
        for _ in range(90):
            before = self.episode()
            r = self.api.diagnose('А',record=False)
            self.assertEqual(before,self.episode())
            if r['stage']=='verified':
                break
            self.assertIn(r['question']['схема'],h.intent('Найди новый способ решить задачу «А»'))
            answer = 'да' if north(r['question']) else 'нет'
            self.assertIn('Запомнил',h.intent('Ответ на проверку — '+answer))
        self.assertEqual(r['stage'],'verified')
        self.assertIn('4 состояния',h.intent('Как ты изменил способ решения задачи «А»?'))
        self.assertIn('ответ одинаковый',h.intent('Как ты научился решать задачу «А»?'))
        self.assertIn('4 состояния',h.intent('Какие понятия ты выделил из задачи «А»?'))
        self.assertIn('Предполагаю «нет»',h.intent('В задаче «А» схема '+chain(['лево']*7)+'?'))
        self.assertIn('Приостановил',h.intent('Перепроверь правило для задачи «А»'))
        self.assertIn('нет открытой',Conversation(self.folder).intent('Ответ на проверку — нет'))

    def test_parse_rejects_foreign_syntax_and_limits(self):
        for text in ('','(слово)','а б в','(а б в г)','а(в)', '□','(a . b)','а'*25,
                     chain(['а']*32),'('*3000):
            with self.assertRaises(ValueError):
                self.api.teach('А',dict(схема=text),False)
        self.assertIsNone(self.episode())
        h = Conversation(self.folder)
        self.assertIsNone(h.intent('Как устроено мышление?'))
        self.assertIn('скобках',h.intent('Пример «А»: схема (а затем) — нет'))
        self.assertIsNone(self.episode())

    def test_resource_limits_do_not_mean_inconsistency(self):
        wide = {(s,):s=='a' for s in 'abcdefg'}
        wide['(a op b)',] = False
        self.assertEqual(solver.Study(wide).search()['stage'],'scope')
        seen = {(s,):s=='a' for s in 'ab'}
        seen['(a op b)',] = True
        data = {(chain(['а']*n),):n%7==0 for n in range(1,21)}
        search = solver.Study(data,lambda t:t.count('а')%7==0).search()
        self.assertEqual(search['stage'],'state_limit')
        self.assertEqual(len(search['pairs']),21)
        self.assertEqual(solver.Study(seen).search()['stage'],'distinguish')

    def test_return_probes_reapply_one_operation_to_the_same_neighbor(self):
        labels = ['а','б','в']
        op = [[(j-i)%3 for j in range(3)] for i in range(3)]
        rule = dict(kind='composition',examples=labels,leaves=dict(zip(labels,range(3))),
                    answers=[True,False,False],join={'шаг':op},horizon=6)
        probes = list(solver.returns(rule,set()))
        self.assertTrue(probes)
        for expr in probes:
            _,part,neighbor = expr
            self.assertEqual(part[2],neighbor)
            self.assertNotEqual(solver.state(rule,part),solver.state(rule,part[1]))
            self.assertEqual(solver.state(rule,expr),solver.state(rule,part[1]))
        self.assertFalse(list(solver.returns(rule,set(probes))))

    def test_replay_uses_the_same_probe_order_as_streaming(self):
        facts = {(x,):north(dict(схема=x)) for x in NORTH}
        facts[chain(['право']*6),] = False
        trace = []
        def direct(t):
            trace.append(t)
            return north(dict(схема=t))
        streamed = solver.Study(facts,direct).search()
        for t in trace:
            resumed = solver.Study(dict(facts)).search()
            self.assertEqual(resumed['question'],(t,))
            facts[t,] = north(dict(схема=t))
        self.assertEqual(streamed,solver.Study(facts).search())

    def seed_ranges(self):
        for target,b in product((16,20,24),(False,True)):
            q = dict(цель=target,сейчас=20,нагреть=b)
            self.api.teach('А',q,heat(**q))

    def test_ordinary_input_expands_without_new_schema(self):
        self.seed_ranges()
        data = {tuple(e.data['inputs']):e.data['outcome'] for e in self.episode().active('analog_fact')}
        self.assertEqual(find((True,False,False),data)['stage'],'outside')
        d = self.gather(observe=lambda q:heat(**q))['diagnosis']
        self.assertEqual(d['stage'],'verified')
        self.assertEqual(d['required'],4)
        self.assertEqual(d['expansion']['sizes'],[3])
        self.assertEqual(len(d['expansion']['pairs']),3)
        self.assertEqual(d['rule']['ranges'],[[-4,-2,0],[-1,1,1],[2,4,2]])
        for i,b in product(range(-6,7),(True,False)):
            q = dict(цель=80+i,сейчас=80,нагреть=b)
            v = self.api.predict('А',q)['prediction']
            self.assertIs(v,heat(**q) if abs(i)<=4 else None)
        h = Conversation(self.folder)
        self.assertIn('диапазонов',h.intent('Как ты изменил способ решения задачи «А»?'))
        self.assertIn('вне изученного',h.intent('В задаче «А» цель 99, сейчас 20, нагреть да?'))
        self.assertIn('от -1 до 1',h.intent('Какие правила ты вывел из задачи «А»?'))

    def test_partial_profile_cannot_hide_a_contradiction(self):
        facts = {(1,1):True,(2,2):False,(0,2):False}
        r = state_ranges.find((False,False),facts,{x:i for i,x in enumerate(facts)})
        self.assertEqual(r['stage'],'outside')
        self.assertEqual(len(r['eliminated']),2)

    def test_ambiguous_projection_or_too_many_ranges(self):
        data = {(i,0):i%2==0 for i in range(9)}
        self.assertEqual(state_ranges.find((False,False),data,data)['stage'],'no_test')
        # Сумма 8 уже встречалась, разность −2 новая. Осталась одна ось.
        data[3,5] = False
        self.assertEqual(state_ranges.find((False,False),data,data)['stage'],'state_limit')
