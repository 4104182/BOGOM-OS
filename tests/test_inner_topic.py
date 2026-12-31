# SPDX-License-Identifier: AGPL-3.0-only
"""Наблюдаемая связь между разными программами и независимый контроль."""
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
from inner_topic import discover, divide
from semantic_dialogue import Conversation
from shutil import copytree

S = Scope('плата','рама','стол','схема','шкала','старт','такт')
KEYS = tuple('абв')
ROOTS = ('проекция','срез')


def board(value,other=None):
    def read(q):
        frames = [dict(x=0,z=0)]
        for i in range(len(q.ticks)):
            pair = q.ticks[i-1:i+1] if i else None
            frames.append(dict(x=value if pair==tuple('аб') else 0,
                               z=(8-value if other is None else other) if pair==tuple('ва') else 0))
        return Trace(q.ticket,q.scope,q.root,q.ticks,tuple(frames),True,True,True,True)
    return read


def start(api,j,value,depth=1,scope=None):
    s = scope or replace(S,subject='деталь '+str(j),event='опыт '+str(j))
    d = api.learn('Плата '+str(j),s,KEYS,board(value),roots=ROOTS,depth=depth,budget=4096)
    return d['episode'],s


def control(read):
    return Reference('сверка',read,True,True,True)


class Topic(TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.seed = Path(tmp.name)/'base'
        api = Intelligence.inner_world(cls.seed)
        cls.archive = [start(api,j,v)[0] for j,v in enumerate((1,2,2,1))]
        cls.ep,cls.scope = start(api,5,1,0)

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/'bank'
        copytree(self.seed,self.root)
        self.api = Intelligence.inner_world(self.root)

    def plan(self,**options):
        return self.api.plan_topic(self.ep,self.scope,**options)

    def test_select_unseen_from_actual_measurements(self):
        before = self.api.memory.get(self.ep)
        self.assertEqual(self.plan(horizon=1)['status'],'no_relation')
        p = self.plan(examples=self.archive)
        self.assertEqual((p['cost'],p['status']),(18,'planned'))
        self.assertEqual(p['probe'],dict(actions=list('аб'),field='x'))
        self.assertEqual(p['effect'],dict(actions=list('ва'),field='z'))
        self.assertEqual(p['classes'],[dict(value=1,expected=7,members=[0,3]),
                                       dict(value=2,expected=6,members=[1,2])])
        self.assertEqual(self.api.memory.get(self.ep),before)
        self.assertFalse(p['observed'] or p['executable'] or p['localised'])

    def test_precommit_then_independent_outcome_and_reopen(self):
        calls = []
        p = self.plan()
        def see(q):
            calls.append(q.root)
            record = self.api.memory.get(q.episode)
            self.assertEqual(record.active('inner_intention')[0].data['proposal'],p)
            if q.actions==tuple('аб') and len(calls)<=3:
                self.assertFalse(record.active('inner_topic_prediction'))
            if q.actions==tuple('ва'):
                self.assertEqual(record.active('inner_topic_prediction')[0].data['expected'],7)
            self.assertFalse(hasattr(q,'expected'))
            return board(1)(q)
        reference = control(lambda q:see(q))
        r = self.api.verify_topic(self.ep,self.scope,see,reference=reference)
        self.assertEqual(calls[:6],list(ROOTS+('сверка',))*2)
        self.assertEqual(r['status'],'matched')
        self.assertGreater(r['spent'],18)
        self.assertFalse(r['executable'] or r['localised'])
        reopened = Intelligence.inner_world(self.root)
        e = r['episode']
        self.assertEqual(reopened.topic_result(e,self.scope),r)
        self.assertEqual(reopened.plan_topic(e,self.scope)['status'],'no_relation')
        self.assertEqual(reopened.predict(e,self.scope,tuple('ва'))['steps'][-1]['frame']['z'],7)
        self.assertEqual(reopened.recall(self.ep)['model']['frames'],[dict(x=0,z=0)])
        self.assertEqual(reopened.topic_result(self.ep,self.scope)['status'],'superseded')

    def test_counterexample_is_kept(self):
        r = self.api.verify_topic(self.ep,self.scope,board(1,8),reference=control(board(1,8)))
        self.assertEqual(r['status'],'refuted')
        self.assertEqual((r['topic']['predicted'],r['topic']['actual']),(7,8))
        next_ep,scope = start(self.api,6,1,0)
        self.assertEqual(self.api.plan_topic(next_ep,scope)['status'],'no_relation')

    def test_outside_class_without_substitution(self):
        r = self.api.verify_topic(self.ep,self.scope,board(3),reference=control(board(3)))
        self.assertEqual(r['status'],'outside')
        self.assertIsNone(r['topic']['predicted'])
        self.assertFalse(self.api.memory.get(r['episode']).active('inner_topic_prediction'))

    def test_insufficient_or_duplicate_sources(self):
        self.assertEqual(self.plan(examples=self.archive[:3])['status'],'insufficient_examples')
        for token in ('unknown',self.ep):
            self.assertEqual(self.plan(examples=self.archive+[token])['status'],'example_unavailable')
        for scope in (replace(S,subject=self.scope.subject),replace(S,event=self.scope.event),
                      replace(S,body='не этот привод'),replace(S,window='иное окно')):
            other,_ = start(self.api,9,1,0,scope)
            self.assertEqual(self.plan(examples=self.archive+[other])['status'],'example_unavailable')

    def test_missing_budget_and_unverified_reference(self):
        for kwargs in [{},dict(reference=control(self.fail)),dict(reference=Reference('путь',board(1))),
                       dict(reference=replace(control(board(1)),root=ROOTS[0])),
                       dict(reference=replace(control(board(1)),current=False))]:
            r = self.api.verify_topic(self.ep,self.scope,self.fail,**kwargs)
            self.assertEqual((r['status'],r['spent']),('reference_unverified',0))
        r = self.api.verify_topic(self.ep,self.scope,self.fail,budget=17,reference=control(board(1)))
        self.assertEqual((r['status'],r['spent'],r['needed']),('budget',0,18))

    def test_budget_during_learning_is_not_success(self):
        r = self.api.verify_topic(self.ep,self.scope,board(1),budget=18,reference=control(board(1)))
        self.assertEqual((r['status'],r['spent']),('budget',18))
        self.assertNotIn('topic',r)
        self.assertEqual(self.api.recall(r['episode'])['topic']['verdict'],'matched')
        self.assertEqual(self.api.topic_result(r['episode'],self.scope)['status'],'budget')

    def test_false_reset_stops_before_prediction(self):
        def read(q):
            return replace(board(1)(q),reset=False)
        r = self.api.verify_topic(self.ep,self.scope,read,reference=control(self.fail))
        self.assertEqual((r['status'],r['spent']),('no_reset',3))
        self.assertFalse(self.api.memory.get(r['episode']).active('inner_topic_prediction'))

    def test_disagreeing_outcome_not_a_verdict(self):
        r = self.api.verify_topic(self.ep,self.scope,board(1),reference=control(board(1,9)))
        self.assertEqual((r['status'],r['spent']),('reference_conflict',18))
        self.assertNotIn('topic',r)
        self.assertEqual(self.api.topic_result(r['episode'],self.scope)['status'],'reference_conflict')

    def test_withdraw_in_flight(self):
        def external(q):
            self.api.withdraw(self.archive[0],'несоответствие')
            return board(1)(q)
        r = self.api.verify_topic(self.ep,self.scope,board(1),reference=control(external))
        self.assertEqual((r['status'],r['spent']),('basis_changed',9))
        self.assertFalse(self.api.memory.get(r['episode']).active('inner_topic_prediction'))

    def test_withdraw_after_success(self):
        r = self.api.verify_topic(self.ep,self.scope,board(1),reference=control(board(1)))
        self.api.withdraw(self.archive[-1],'сброс не подтверждён')
        self.assertEqual(self.api.topic_result(r['episode'],self.scope)['status'],'basis_changed')
        self.assertTrue(self.api.recall(r['episode'])['topic']['observed'])

    def test_changed_request_and_validation(self):
        self.assertEqual(self.api.plan_topic(self.ep,replace(self.scope,body='Б'))['status'],'changed')
        for opts in [dict(horizon=0),dict(horizon=4),dict(horizon=True),dict(budget=True),
                     dict(examples=['a']*2),dict(examples='не список')]:
            with self.assertRaises(ValueError):
                self.plan(**opts)
        self.api.defer_task(self.ep,self.scope,dict(x=1))
        self.assertEqual(self.api.verify_topic(self.ep,self.scope,self.fail)['status'],'task_pending')

    def test_dialogue(self):
        c = Conversation(self.root)
        self.assertIn('одинаковые группы',c.intent('Какую новую связь нашёл в модели «Плата 5»?'))
        self.assertIn('ещё нет',c.intent('Что показала проверка связи в модели «Плата 5»?'))
        self.api.verify_topic(self.ep,self.scope,board(2),reference=control(board(2)))
        self.assertIn('Прогноз совпал',c.intent('Что показала проверка связи в модели «Плата 5»?'))


class Partition(TestCase):
    def test_typed_values(self):
        self.assertEqual(divide((False,0,True,1,0,'1')),(0,1,2,3,1,4))

    def test_constants_unique_values_repeated_prefix_and_wrong_pair(self):
        a,b = ('а',),('б',)
        def rows(values):
            return [{():dict(x=0),a:dict(x=u),a+a:dict(x=u),b:dict(x=v)}
                    for u,v in values]
        for pairs in ([(1,1)]*4,[(i,i) for i in range(4)],[(1,0)]*2+[(2,0)]*2,
                      [(0,0),(1,1),(0,1),(1,0)]):
            self.assertIsNone(discover(rows(pairs),{()},2))
        good = rows([(1,2)]*2+[(2,1)]*2)
        self.assertIsNotNone(discover(good,{()},2))
        self.assertIsNone(discover(good,{(),a},2))
        self.assertIsNone(discover(good,{(),b},2))
