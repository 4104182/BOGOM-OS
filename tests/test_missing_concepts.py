# SPDX-License-Identifier: AGPL-3.0-only
"""Открытие проверяемых условий по примерам. Временная память и виртуальные наблюдения."""
from contextlib import closing
from itertools import product
from pathlib import Path
import sqlite3
import sys
import tempfile
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/path) for path in (
    'BOGOM-CORE/v2','BOGOM-INTELLIGENCE','BOGOM-INTELLIGENCE/gpu/text3d','BOGOM-MOTION')]
from test_affordances import box, frame
from intelligence import Intelligence
from semantic_dialogue import Conversation
from semantic_memory import Meanings, digest
from analogy_memory import task
from analogy_rules import Rule
from concept_search import find, apply, boundaries, forms, MAX_ROWS
import shape_causes


def near(q):
    return q['on'] and abs(q['u']-q['v'])<=3


def rows():
    return [dict(u=u,v=v,on=b) for u,v,b in
            [(4,10,True),(7,8,True),(1,3,False),(12,1,False)]]


class Invention(TestCase):
    def test_intervals_against_full_enumeration(self):
        points = [(2,1,False),(4,1,False),(3,2,True),(1,3,True),(4,3,True)]
        for labels in product((False,True),repeat=len(points)):
            facts = dict(zip(points,labels))
            if labels[0]==labels[1] and len(set(labels[2:]))==1:
                continue
            for w,a in forms(2):
                kept = list(boundaries(facts,w,a,2))
                for k in range(-9,10):
                    choices = [m for m in kept if m.low<=k<=m.high]
                    allowed = []
                    for table in product((False,True),repeat=4):
                        rule = dict(kind='split',weights=w,absolute=a,threshold=k,table=table)
                        if all(apply(rule,x)==v for x,v in facts.items()):
                            allowed.append(table)
                    self.assertEqual(len(choices),int(bool(allowed)))
                    if choices:
                        for i,y in enumerate(choices[0].table):
                            self.assertEqual({t[i] for t in allowed},{False,True} if y is None else {y})

    def test_distinguish_new_feature_and_new_relation(self):
        both = Rule('table',(False,False,False,True))
        cmp = Rule('direction',(-1,1))
        data = list(product(range(5),range(5),(False,True)))
        for law,ops,expected in [
                (lambda u,v,b:b and abs(u-v)<=2,[cmp,both],(True,False)),
                (lambda u,v,b:b!=(u<=v),[cmp,both],(False,True)),
                (lambda u,v,b:b!=(abs(u-v)<=2),[cmp,both],(False,False))]:
            facts = {x:law(*x) for x in data}
            report = find((False,False,True),facts,ops)
            e = report['extensions']
            self.assertEqual((e['feature'],e['relation']),expected)
            self.assertTrue(e['joint'])

    def test_large_integer_boundaries_do_not_use_a_fixed_grid(self):
        for limit in (18,504,10**6):
            facts = {(0,0):True,(limit*2,0):False,(0,limit*2):False}
            for _ in range(30):
                r = find((False,False),facts)
                if r['stage']=='test':
                    break
                x = r['question']
                self.assertNotIn(x,facts)
                facts[x] = abs(x[0]-x[1])<=limit
            self.assertEqual(r['rule']['threshold'],limit)
            self.assertTrue(r['rule']['absolute'])

    def test_absence_of_contrast_or_budget(self):
        self.assertEqual(find((False,False),{(0,0):True})['stage'],'contrast')
        r = find((False,False,True),{(1,1,True):True,(1,1,False):False})
        self.assertEqual(r['stage'],'contrast')
        r = find((False,False),{(i,i):i%2==0 for i in range(MAX_ROWS+1)})
        self.assertEqual(r['stage'],'budget')
        self.assertFalse(r.get('rule'))

    def test_different_counts_require_new_context(self):
        seen = {(False,True,True):False,(True,True,False):True}
        r = find((True,)*3,seen)
        self.assertEqual(r['stage'],'outside')
        self.assertEqual(set(r['witness']),set(seen))


class Investigation(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.book = Meanings(self.folder)
        self.api = Intelligence.analogies(self.folder)

    def seed(self,name='А',outcome=near):
        for q in rows():
            self.api.teach(name,q,outcome(q))

    def episode(self,name='А'):
        return self.book.get(digest(task(name)))

    def run_test(self,limit=15,name='А',observer=near):
        return self.api.investigate(name,observer,source='test',limit=limit)

    def test_forecast_precedes_both_facts_and_checks_survive_restart(self):
        self.seed()
        before = self.episode()
        r = self.run_test(0)
        self.assertEqual((r['stop'],r['spent']),('budget',0))
        self.assertEqual(self.episode(),before)
        while r['diagnosis']['stage']!='test':
            r = self.run_test(1)
            self.assertLess(len(self.episode().events),30)
        frozen, = self.episode().active('concept_trial')
        checks = frozen.data['controls']
        self.assertEqual({c['expected'] for c in checks},{False,True})
        self.assertTrue(all(c['inputs'] not in [f.data['inputs'] for f in self.episode().active('analog_fact')]
                            for c in checks))
        self.assertFalse(frozen.data['executable'])
        self.assertTrue(all(c['expected']==near(dict(zip(frozen.data['fields'],c['inputs']))) for c in checks))
        u,v = [c['inputs'][1]-c['inputs'][2] for c in checks]
        self.assertLess(u*v,0)
        self.assertIsNone(self.api.predict('А',dict(u=101,v=100,on=True))['prediction'])
        r = self.run_test(1)
        self.assertEqual(r['stop'],'budget')
        self.assertEqual(r['diagnosis']['stage'],'test')
        self.assertFalse(self.api.concepts())
        self.api = Intelligence.analogies(self.folder)
        r = self.run_test(1)
        self.assertEqual(r['stop'],'verified')
        self.assertEqual(self.episode().active('concept_trial'),[frozen])
        self.assertTrue(all(i>frozen.number for i in r['diagnosis']['evidence']))
        self.assertEqual(r['diagnosis']['rule']['threshold'],3)
        self.assertEqual(self.run_test()['spent'],0)
        self.assertFalse(self.run_test()['executable'])
        self.assertTrue(self.api.predict('А',dict(u=101,v=100,on=True))['prediction'])
        self.assertTrue(self.api.concepts())
        self.assertFalse(Intelligence.abstractions(self.folder/'elsewhere'))

    def test_read_only_probe_and_rejected_control(self):
        self.seed()
        for _ in range(20):
            d = Intelligence.missing_concepts(self.folder,'А',record=False)
            if d['stage']=='candidate':
                break
            q = d['question']
            self.api.teach('А',q,near(q))
        self.assertEqual(d['stage'],'candidate')
        self.assertFalse(self.episode().active('concept_trial'))
        frozen = self.api.diagnose('А')
        self.assertEqual(frozen['stage'],'test')
        q = frozen['question']
        self.api.teach('А',q,not near(q))
        r = self.api.diagnose('А')
        self.assertEqual(r['withdrawn'],frozen['trial'])
        self.assertIn('refutation',r)
        self.assertNotEqual(r['stage'],'verified')
        self.assertFalse(self.api.concepts())

    def test_no_new_fact_on_missing_observation_or_changed_basis(self):
        self.seed()
        n = len(self.episode().events)
        r = self.run_test(observer=lambda x:None)
        self.assertEqual((r['spent'],r['stop']),(1,'unavailable'))
        self.assertEqual(len(self.episode().events),n)
        def modified(q):
            self.api.teach('А',dict(u=99,v=8,on=True),False)
            return True
        self.assertEqual(self.run_test(observer=modified)['stop'],'changed')
        self.assertEqual(len(self.episode().events),n+1)
        with self.assertRaises(ValueError):
            self.run_test(observer=lambda q:1)
        with self.assertRaises(ValueError):
            self.run_test(limit=-1)

    def test_repeated_same_input_is_not_an_additional_test(self):
        self.seed()
        r = self.run_test()
        q = r['log'][-1]['question']
        before = self.episode()
        self.assertEqual(self.api.teach('А',q,near(q)),'repeat')
        self.assertEqual(before,self.episode())
        self.assertEqual(self.api.teach('А',q,not near(q)),'conflict')
        detail = self.api.diagnose('А')
        self.assertEqual(detail['stage'],'conflict')
        self.assertEqual(set(detail['witnesses'][0]['outcomes']),{True,False})
        self.assertFalse(self.api.concepts())
        self.assertEqual(self.run_test()['spent'],0)
        self.api.teach('А',q,near(q),correct=True)
        self.assertNotEqual(self.api.diagnose('А')['stage'],'verified')
        self.assertEqual(self.episode().events[:len(before.events)],before.events)
        self.assertEqual(self.run_test()['stop'],'verified')
        self.assertEqual(len(self.episode().active('concept_trial')),2)

    def test_derived_rule_transfers_and_withdraws_locally(self):
        self.seed()
        self.run_test()
        for on in (True,False):
            self.api.teach('Доступ',dict(оплата=on,ключ=on),on)
        fields = dict(оплата=True,ключ=False)
        previous = self.api.predict('Доступ',fields)
        self.assertIs(previous['prediction'],False)
        self.assertEqual(previous['sources'][0]['title'],'А')
        old = self.episode('Доступ')
        q = dict(u=60,v=59,on=True)
        self.assertTrue(self.api.predict('А',q)['prediction'])
        self.assertEqual(self.api.teach('А',q,False),'refuted')
        self.assertIsNone(self.api.predict('Доступ',fields,record=False)['prediction'])
        self.assertEqual(self.episode('Доступ'),old)
        self.assertEqual(self.api.teach('Доступ',fields,False),'outdated')

    def test_never_copy_a_local_cutoff(self):
        self.seed()
        self.run_test()
        def second(x):
            return abs(x['u']-x['v'])<=5 and x['on']
        self.seed('Б',second)
        self.assertIsNone(self.api.predict('Б',dict(u=14,v=10,on=True))['prediction'])
        result = self.run_test(name='Б',observer=second)
        self.assertEqual(result['stop'],'verified')
        self.assertEqual(result['diagnosis']['rule']['threshold'],5)
        for name,expected in [('А',False),('Б',True)]:
            answer = self.api.predict(name,dict(u=14,v=10,on=True))
            self.assertIs(answer['prediction'],expected)

    def test_memory_damage_does_not_confirm_a_rule(self):
        self.seed()
        self.run_test()
        with closing(sqlite3.connect(self.book.path)) as db,db:
            db.execute("UPDATE meanings SET payload='{}' WHERE kind='concept_trial'")
        with self.assertRaises(ValueError):
            self.api.diagnose('А')

    def test_boolean_discovery(self):
        for n in range(5):
            self.api.teach('Кворум',dict(zip('abcd',[i<n for i in range(4)])),n>=3)
        r = self.run_test(name='Кворум',observer=lambda q:sum(q.values())>=3)
        self.assertEqual((r['stop'],r['spent']),('verified',2))
        self.assertEqual(r['diagnosis']['rule']['kind'],'count')
        self.assertTrue(self.api.predict('Кворум',dict(a=False,b=True,c=True,d=True))['prediction'])
        self.assertFalse(self.api.predict('Кворум',dict(a=True,b=False,c=False,d=True))['prediction'])
        self.assertIn('число выполненных',Conversation(self.folder).intent('Какие понятия ты выделил из задачи «Кворум»?'))

    def test_virtual_passage_probe_without_labels_from_formula(self):
        def observe(q):
            delta = q['u']-q['v']
            parts = frame()
            if q['on']:
                parts.append(box(.05*delta,0,0,.025,.1,.4))
            r = shape_causes.passage(parts,shape_causes.route_plan(parts,20))
            self.assertFalse(r['executable'])
            self.assertIn(r['status'],('clear','single'))
            return r['status']=='single'
        self.seed(outcome=observe)
        r = self.run_test(observer=observe)
        self.assertEqual(r['stop'],'verified')
        self.assertEqual(r['diagnosis']['rule']['threshold'],4)
        for delta,on in product(range(-10,11),(False,True)):
            q = dict(u=70+delta,v=70,on=on)
            got = self.api.predict('А',q,record=False)
            self.assertIs(got['prediction'],observe(q))
            self.assertFalse(got['executable'])

    def test_suspend_before_new_check_and_revoke_after_shift(self):
        self.seed()
        first = self.run_test()['diagnosis']
        before = self.episode()
        h = Conversation(self.folder)
        self.assertIsNone(h.intent('Перепроверь понятие для задачи «А»?'))
        self.assertEqual(self.episode(),before)
        self.assertIn('Приостановил',h.intent('Перепроверь понятие для задачи «А»'))
        q = dict(u=30,v=29,on=True)
        self.assertIsNone(self.api.predict('А',q)['prediction'])
        self.assertFalse(self.api.concepts())
        task_b = self.api.diagnose('А')
        self.assertEqual(first['trial'],task_b['previous'])
        self.assertEqual(task_b['trial'],self.api.recheck('А')['gap']['trial'])
        for case in range(2):
            current = self.api.diagnose('А')
            values = current['question']
            self.assertNotIn(list(values.values()),[e.data['inputs'] for e in before.active('analog_fact')])
            self.api.teach('А',values,values['on'] and abs(values['u']-values['v'])<=4)
        after = self.api.diagnose('А')
        self.assertEqual(after['withdrawn'],task_b['trial'])
        self.assertIn('refutation',after)
        self.assertFalse(self.api.concepts())
        self.assertIsNone(self.api.predict('А',q)['prediction'])
        self.assertEqual(self.episode().events[:len(before.events)],before.events)

    def test_renewal_uses_new_facts_not_previous_forecasts(self):
        self.seed()
        old = self.run_test()['diagnosis']
        self.api.recheck('А')
        one = self.run_test(1)
        self.assertEqual(one['stop'],'budget')
        self.assertEqual(len(one['diagnosis']['evidence']),1)
        self.api = Intelligence.analogies(self.folder)
        report = self.run_test(1)['diagnosis']
        self.assertEqual(report['stage'],'verified')
        self.assertEqual(report['previous'],old['trial'])
        self.assertGreater(min(report['evidence']),max(old['evidence']))

    def test_no_fresh_case_does_not_restore_old_check(self):
        for n in range(4):
            self.api.teach('Кворум',dict(zip('abc',[i<n for i in range(3)])),n>=2)
        observer = lambda q:sum(q.values())>=2
        self.assertEqual(self.run_test(name='Кворум',observer=observer)['stop'],'verified')
        self.api.recheck('Кворум')
        self.assertEqual(self.run_test(name='Кворум',observer=observer)['stop'],'verified')
        self.assertEqual(self.api.recheck('Кворум')['gap']['stage'],'no_test')
        self.assertNotEqual(self.api.diagnose('Кворум')['stage'],'verified')
        self.assertFalse(self.api.concepts())

    def test_unsupported_numeric_arity_withholds(self):
        for i in (0,1):
            self.api.teach('Объём',dict(a=i,b=i,c=i,d=i,e=i),bool(i))
        self.assertEqual(self.api.diagnose('Объём')['stage'],'scope')
        self.assertFalse(self.api.predict('Объём',dict(a=3,b=3,c=3,d=3,e=3))['executable'])

    def test_dialogue_new_check_is_bound_to_question(self):
        self.seed()
        h = Conversation(self.folder)
        query = 'Какого понятия тебе не хватает для задачи «А»?'
        self.assertIn('если',h.intent(query))
        before = self.episode()
        self.assertIn('нет открытой',h.intent('Ответ на проверку — да?'))
        self.assertEqual(before,self.episode())
        h.intent(query)
        self.api.teach('А',dict(u=31,v=33,on=True),True)
        self.assertIn('изменились',h.intent('Ответ на проверку — да'))
        for _ in range(20):
            text = h.intent(query)
            d = self.api.diagnose('А')
            if d['stage']=='verified':
                break
            self.assertIn('если',text)
            h.intent('Ответ на проверку — '+('да' if near(d['question']) else 'нет'))
        self.assertIn('две проверки',text)
        self.assertIn('|u − v| ≤ 3',text)
        self.assertIn('предполагаю «нет»',h.intent('В задаче «А» u 26, v 22, on да?'))
