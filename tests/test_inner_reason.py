# SPDX-License-Identifier: AGPL-3.0-only
"""Два объяснения выбора. Условия сравнения и отзыв оснований."""
from dataclasses import fields, replace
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

from inner_reason import assess, ChoiceReport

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

def reason_rig(api):
    pairs=(tuple('аб'),tuple('ба'))
    models={(i,once):start(api,'Архив '+str(i)+' '+str(int(once)),board(pair,1,once),replace(S,body="Б"),1)
            for i,pair in enumerate(pairs) for once in (False,True)}
    seed=start(api,'Пульт',board(None))
    e=seed
    for letter in 'ба':
        d=api.practice(e,S,board(None),required=(letter,),programs=[],budget=4)
        assert d['status']=='checked'
        e=d['episode']
    args=dict(examples=[models[0,False],models[1,False]],alternative=[models[0,False],models[1,True]],
              programs=pairs,budget=10,switch_cost=2)
    return e,args

class Reason(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.api = Intelligence.inner_world(self.root)
        self.e,self.opts = reason_rig(self.api)

    def plan(self,**options):
        return self.api.plan_reason(self.e,S,**dict(self.opts,**options))

    def saved(self):
        d = self.plan(save=True)
        self.assertEqual(d['status'],'recorded')
        p = d['plan']
        self.assertEqual(self.api.reason_result(self.e,S)['plan'],p)
        primary = ChoiceReport(p['ticket'],self.e,S,'журнал',('б',),
                               ({'x':0},{'x':0}),('б','а'),True,True,True)
        return p,primary,replace(primary,root='контроль',independent=True)

    def test_equal_first_actions_different_reasons(self):
        before = self.api.memory.get(self.e)
        p = self.plan()['plan']
        self.assertEqual([h['initial']['word'] for h in p['hypotheses']],[list('аб')]*2)
        self.assertEqual([h['initial']['reason'] for h in p['hypotheses']],['cost','gain'])
        self.assertEqual(p['selected'],dict(probe=['б'],paid=4,words=[list('ба'),list('аб')],
                                             costs=[10,12],cost=12,different=True))
        self.assertEqual(p['distinct'],1)
        self.assertEqual(len(p['tests']),4)
        self.assertEqual(self.plan(switch_cost=0)['plan']['minimum'],10)
        self.assertEqual(self.api.memory.get(self.e),before)
        self.assertEqual(self.api.reason_result(self.e,S)['status'],'no_prediction')

    def test_no_intervention_when_direct_choice_separates(self):
        bank = [self.opts['examples'][1],self.opts['alternative'][0]]
        # Продолжительный отклик у обратной пары, короткий у прямой.
        short = self.api.latest('Архив 0 1')['episode']
        p = self.plan(alternative=[bank[0],short])['plan']
        self.assertEqual(p['selected']['probe'],[])
        self.assertEqual(p['selected']['cost'],8)
        self.assertEqual(p['expected'],[])

    def test_limits_and_indistinguishable(self):
        for kw in [dict(probe_budget=3),dict(total_budget=11)]:
            p = self.plan(save=True,**kw)
            self.assertEqual(p['status'],'budget')
            self.assertIsNone(p['plan']['selected'])
            self.assertEqual(p['plan']['minimum'],12)
        for kw in [dict(probes=[]),dict(probes=['а']),dict(budget=6),
                   dict(alternative=self.opts['examples'])]:
            p = self.plan(save=True,**kw)
            self.assertEqual(p['status'],'indistinguishable')
            self.assertIsNone(p['plan']['minimum'])
        self.assertEqual(self.api.reason_result(self.e,S)['status'],'no_prediction')
        for kw in [dict(probes=['а','а']),dict(probes=['нет']),dict(budget=-1),dict(switch_cost=True),
                   dict(horizon=5),dict(total_budget=8197),dict(probe_budget=-1),dict(alternative=None)]:
            with self.assertRaises(ValueError):
                self.plan(**kw)

    def test_explicit_and_automatic(self):
        p = self.api.plan_reason(self.e,S,budget=10,switch_cost=2)
        self.assertEqual(p['status'],'planned')
        self.assertEqual(p['plan']['selected']['cost'],12)
        self.assertTrue(p['plan']['automatic'])
        self.assertFalse(p['observed'] or p['spent'] or p['executable'])
        self.assertEqual(self.plan(alternative=self.opts['examples'][:1])['status'],'different_menu')

    def test_one_result_survives_reopen(self):
        p,m,r = self.saved()
        self.assertEqual(self.plan(save=True)['status'],'already_recorded')
        result = self.api.assess_reason(self.e,S,m,r)
        self.assertEqual((result['status'],result['within_pair']),('distinguished',0))
        self.assertTrue(result['observed'] and result['conditional'])
        self.assertFalse(result['executable'])
        self.assertIsNone(result['interest'])
        other = Intelligence.inner_world(self.root)
        self.assertEqual(other.reason_result(self.e,S),result)
        self.assertEqual(other.assess_reason(self.e,S,m,r)['status'],'already_assessed')
        self.api.withdraw(self.opts['examples'][1],'отозвано наблюдение')
        self.assertEqual(other.reason_result(self.e,S)['status'],'basis_changed')

    def test_unverified_primary_and_no_retry(self):
        p,m,r = self.saved()
        result = self.api.assess_reason(self.e,S,m)
        self.assertEqual(result['status'],'unverified')
        self.assertTrue(result['observed'])
        self.assertEqual(result['compatible'],[0,1])
        self.assertIsNone(result['within_pair'])
        self.assertEqual(self.api.assess_reason(self.e,S,m,r)['status'],'already_assessed')
        self.assertEqual(Intelligence.inner_world(self.root).reason_result(self.e,S),result)

    def test_origin_and_disagreement(self):
        p,m,r = self.saved()
        for bad in [replace(r,independent=False),replace(r,root='ЖУРНАЛ'),replace(r,root=ROOTS[0])]:
            self.assertEqual(assess(p,m,bad)['status'],'shared_source')
        self.assertEqual(assess(p,m,replace(r,word=tuple('аб')))['status'],'disagreement')
        self.assertEqual(assess(p,None,r)['status'],'missing')
        self.assertEqual(assess(p,replace(m,frames=({'x':0},{'x':1})),r)['status'],'probe_changed')
        self.assertEqual(assess(p,replace(m,word=()),replace(r,word=()))['status'],'outside_pair')
        self.assertEqual(assess(p,replace(m,word=tuple('аб')),replace(r,word=tuple('аб')))['within_pair'],1)

    def test_event_binding(self):
        p,m,r = self.saved()
        wrong = [replace(m,scope=replace(S,**{f.name:'подмена'})) for f in fields(S)]
        wrong.extend([replace(m,episode='другой'),replace(m,ticket='позже'),replace(m,probe=('в',)),
                      replace(m,at_choice=False),replace(m,same_snapshot=False),replace(m,same_conditions=False),
                      replace(m,word=None),replace(m,word='ба'),replace(m,frames=({},)),None])
        for bad in wrong:
            for a,b in [(bad,r),(m,bad)]:
                d = assess(p,a,b)
                self.assertIsNone(d['within_pair'])
                self.assertEqual(d['compatible'],[0,1])
        self.assertEqual(self.api.reason_result(self.e,replace(S,window='другое'))['status'],'changed')

    def test_task_preempts_pending_question(self):
        p,m,r = self.saved()
        self.api.defer_task(self.e,S,dict(x=1))
        self.assertEqual(self.plan()['status'],'task_pending')
        self.assertEqual(self.api.assess_reason(self.e,S,m,r)['status'],'task_pending')
        self.assertFalse(self.api.memory.get(self.e).active('inner_reason_result'))

    def test_no_snapshot_or_stale_snapshot(self):
        p,m,r = self.saved()
        self.assertEqual(self.api.plan_reason('нет',S)['status'],'unknown')
        self.assertEqual(self.api.reason_result('нет',S)['status'],'unknown')
        changed = self.api.practice(self.e,S,board(None),required=('в',),programs=[],budget=4)
        self.assertEqual(self.api.assess_reason(self.e,S,m,r)['status'],'superseded')
        self.assertEqual(self.api.reason_result(changed['episode'],S)['status'],'no_prediction')

    def test_dialogue_preview_record_and_withdraw(self):
        c = Conversation(self.root)
        q = 'Как различить причины выбора в модели «Пульт», бюджет 10, смена 2?'
        report = 'Что показала проверка причины выбора в модели «Пульт»?'
        self.assertIn('повторить «б»',c.intent(q))
        self.assertIn('неизвестной',c.intent(q.replace('10','6')))
        self.assertIn('записанного вопроса нет',c.intent(report))
        self.assertIn('Записал проверку',c.intent('Запомни проверку причины выбора в модели «Пульт»'))
        self.assertIn('Наблюдения ещё нет',c.intent(report))
        self.api.withdraw(self.e,'утрата причины')
        self.assertIn('Отозвано',c.intent(report))
