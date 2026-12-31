# SPDX-License-Identifier: AGPL-3.0-only
"""Контроль переноса прогнозов и последней темы между копиями."""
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
from inner_memory import Trace
from semantic_dialogue import Conversation

from inner_criterion import rank, common

S=Scope('плата','рама','стол','схема','шкала','старт','такт')
KEYS=tuple('абв')
ROOTS=('проекция','срез')
def board(pair,mark=1,once=False):
    def read(q):
        y=[dict(x=0)]
        for i in range(len(q.ticks)):
            on=(i>=1 and q.ticks[i-1:i+1]==pair)
            y.append(dict(x=mark if on else 0 if once else y[-1]['x']))
        return Trace(q.ticket,q.scope,q.root,q.ticks,tuple(y),reset=True,linked=True,at_outcome=True,same_path=True)
    return read
def start(api,title,rig,scope=S,depth=0):
    d=api.learn(title,scope,KEYS,rig,roots=ROOTS,depth=depth,budget=4096)
    assert d['status']=='model',d['status']
    return d['episode']

def copies(api,pairs):
    models={(i,once):start(api,'Архив '+str(i)+' '+str(int(once)),board(pair,1,once),replace(S,body="Б"),1)
            for i,pair in enumerate(pairs) for once in (False,True)}
    right=[]
    for title,pair in zip(('Первый','Второй'),pairs):
        e=start(api,title,board(None))
        for letter in reversed(pair):
            d=api.practice(e,S,board(None),required=(letter,),programs=[],budget=4)
            assert d['status']=='checked'
            e=d['episode']
        right.append(e)
    return models,right

class Criterion(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.api = Intelligence.inner_world(self.root)
        self.pairs = (tuple('аб'),tuple('ба'))
        self.models,(self.e,self.f) = copies(self.api,self.pairs)
        self.same = [self.models[0,False],self.models[1,False]]
        self.first = [self.models[0,False],self.models[1,True]]
        self.second = [self.models[0,True],self.models[1,False]]

    def report(self,**kw):
        return self.api.compare_choice(self.e,S,self.f,**kw)

    def test_tied_usefulness_and_price(self):
        for budget,fee,reason in [(10,0,'tie'),(10,2,'price'),(6,2,'budget')]:
            p = self.report(examples=self.same,budget=budget,switch_cost=fee)
            self.assertEqual(p['status'],'compared')
            bank, = p['banks']
            self.assertEqual(bank['history_effect'],reason)
            self.assertEqual([x['previous'] for x in bank['choices']],list('аб'))
            self.assertEqual([x['word'] for x in bank['choices']],list(map(list,self.pairs)))
            self.assertEqual(bank['neutral']['best'],list(map(list,self.pairs)))
            self.assertFalse(p['common'])
            self.assertFalse(p['executor_verified'] or p['observed'] or p['executable'] or p['spent'])
            self.assertTrue(p['fixed_rule_fits'])
            self.assertIsNone(p['criterion_changed'])
            self.assertIsNone(p['forecast_changes'])

    def test_alternative_forecasts(self):
        p = self.report(examples=self.first,alternative=self.second,switch_cost=2,budget=10)
        self.assertEqual(p['forecast_changes'],[True,True])
        self.assertEqual(p['common'],[])
        for bank,pair in zip(p['banks'],self.pairs):
            self.assertEqual(bank['common'],[list(pair)])
            self.assertEqual(bank['history_effect'],'stable')
            self.assertEqual([c['resolved'] for c in bank['choices']],[5,5])
        p = self.report(examples=self.first,alternative=self.second,switch_cost=2,budget=6)
        self.assertEqual(p['forecast_changes'],[False,False])
        self.assertEqual([b['history_effect'] for b in p['banks']],['budget','budget'])

    def test_common_and_tied_sets(self):
        offers = [dict(word=list(w),frames=6,resolved=3) for w in ['ав','аб','ба']]
        a = rank(offers,'а',10,0)
        b = rank(offers,None,10,0)
        self.assertEqual(common([a,b]),[list('аб'),list('ав')])
        self.assertEqual(common([a,rank(offers,'б',10,0)]),[])
        p = self.report(budget=5)
        self.assertEqual(p['banks'][0]['history_effect'],'unaffordable')
        self.assertFalse(p['common'])

    def test_different_programs(self):
        p = self.report(examples=self.same,alternative=self.first[:1])
        self.assertEqual(p['status'],'different_menu')
        self.assertNotIn('common',p)

    def test_hidden_difference_in_observations(self):
        a = self.api
        fresh = a.practice(self.f,S,board(None),required=self.pairs[1],programs=[],budget=6)
        e = fresh['episode']
        self.assertEqual(a.recall(e)['model'],a.recall(self.e)['model'])
        self.assertEqual(a.compare_choice(self.e,S,e)['status'],'different_basis')
        self.assertEqual(self.report()['status'],'superseded')

    def test_deferred_task_on_either_side(self):
        self.api.defer_task(self.f,S,dict(x=1))
        self.assertEqual(self.report()['status'],'task_pending')
        self.assertEqual(self.api.compare_choice(self.f,S,self.e)['status'],'task_pending')

    def test_scope_and_expired_evidence(self):
        f = self.api.compare_choice
        self.assertEqual(f(self.e,S,self.e)['status'],'same_history')
        self.assertEqual(f(self.e,replace(S,window='другое'),self.f)['status'],'changed')
        self.api.withdraw(self.same[1],'нет привязки')
        self.assertEqual(self.report(examples=self.same)['status'],'example_unavailable')
        self.api.withdraw(self.e,'утрата основания')
        self.assertEqual(self.report()['status'],'withdrawn')

    def test_no_writes_and_deterministic_after_reopen(self):
        ids = [self.e,self.f]+list(self.models.values())
        before = [self.api.memory.get(e) for e in ids]
        p = self.report()
        q = 'Что повлияло на выбор в модели «Первый» по сравнению с «Второй», бюджет 10, смена 2?'
        c = Conversation(self.root)
        self.assertIn('цена смены темы',c.intent(q))
        self.assertIn('выходит за бюджет',c.intent(q.replace('10','6')))
        self.assertIn('продолжить предыдущую тему',c.intent(q.replace('смена 2','смена 0')))
        self.assertIn('от 0 до 8192',c.intent(q.replace('10','9000')))
        b = Intelligence.inner_world(self.root)
        self.assertEqual(b.compare_choice(self.e,S,self.f),p)
        self.assertEqual(before,[b.memory.get(e) for e in ids])

    def test_limits(self):
        for kw in [dict(horizon=5),dict(budget=True),dict(switch_cost=-1),dict(switch_cost=1.5),
                   dict(budget=8193),dict(programs=[('а',),('а',)])]:
            with self.assertRaises(ValueError):
                self.report(**kw)
