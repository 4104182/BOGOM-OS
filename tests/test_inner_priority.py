# SPDX-License-Identifier: AGPL-3.0-only
"""Сопоставление поручения и свободной пробы на одних и тех же записях."""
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
from inner_goals import Reference
from inner_return import waiting
from semantic_dialogue import Conversation

S = Scope('плата','рама','стол','схема','шкала','старт','такт')



B = replace(S,body='Б')
KEYS = tuple('абв')
ROOTS = ('проекция','срез')


def board(pair=None,mark=1):
    def read(q):
        frames = [dict(x=0)]
        for i in range(len(q.ticks)):
            found = i>0 and q.ticks[i-1:i+1]==pair
            frames.append(dict(x=mark if found else frames[-1]['x']))
        return Trace(q.ticket,q.scope,q.root,q.ticks,tuple(frames),True,True,True,True)
    return read


def paired(q):
    frames = []
    for i in range(len(q.ticks)+1):
        history = ''.join(q.ticks[:i])
        frames.append(dict(x=int('аб' in history),y=int('абв' in history)))
    return Trace(q.ticket,q.scope,q.root,q.ticks,tuple(frames),True,True,True,True)

class Priority(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.api = Intelligence.inner_world(self.root)
        self.bank = [self.learn('Первый',B,board(tuple('аа'))),
                     self.learn('Второй',B,board(tuple('бв'),2))]
        self.ep = self.learn('Пульт',S,board())

    def learn(self,name,scope,read):
        d = self.api.learn(name,scope,KEYS,read,roots=ROOTS,depth=int(scope==B),budget=4096)
        self.assertEqual(d['status'],'model')
        return d['episode']

    def defer(self,value=1,**kw):
        return self.api.defer_task(self.ep,S,dict(x=value),**kw)['request']

    def explain(self,**kw):
        return self.api.explain_priority(self.ep,S,**kw)

    def test_equal_and_distinct_probes(self):
        one,two = self.defer(),self.defer(2)
        for token,word,relation,delay in [(one,'аа','separate',6),(two,'бв','same',0)]:
            p = self.explain(required=token,budget=108,wait_cost=3)
            self.assertEqual((p['request'],p['relation'],p['study']),(token,relation,list('бв')))
            self.assertEqual(p['first'],dict(role='question',word=list(word),cost=6))
            case, = [c for c in p['cases'] if c['task_first']['total'] is not None]
            self.assertEqual(case['extra_frames'],delay)
            self.assertEqual(case['delay_charge'],3*delay)
            self.assertEqual(case['task_first']['costs'],
                             dict(study=0,question=6,revision=94,verification=6))
            self.assertTrue(case['task_first']['fits'])
            self.assertEqual(case['study_first']['fits'],delay==0)
            self.assertEqual(case['task_first']['study_included'],delay==0)
            self.assertTrue(p['conditional'])
            self.assertFalse(p['observed'] or p['spent'] or p['executable'])

    def test_price_never_postpones_required_work(self):
        self.defer(2)
        token = self.defer()
        before = self.api.plan_inquiry(self.ep,S,required=token)
        for rate in (0,1,3,10**6):
            p = self.explain(wait_cost=rate,required=token,budget=6)
            self.assertEqual(p['first']['word'],before['selected'][0])
            self.assertEqual(p['request'],token)
            self.assertNotEqual(p['first']['word'],p['study'])
            self.assertEqual(max(c['delay_charge'] or 0 for c in p['cases']),rate*6)
        self.assertEqual(before,self.api.plan_inquiry(self.ep,S,required=token))
        self.assertEqual(self.api.plan_session(self.ep,S)['status'],'task_pending')

    def test_unknown_continuation_does_not_count_as_success(self):
        self.defer()
        d = self.explain()
        stable, = [c for c in d['cases'] if c['source']==self.ep]
        self.assertEqual(stable['task_first']['status'],'unresolved')
        for side in ('task_first','study_first'):
            self.assertIsNone(stable[side]['total'])
            self.assertIsNone(stable[side]['fits'])
        self.assertIsNone(stable['delay_charge'])

    def test_task_also_measures_shorter_prefix(self):
        self.learn('Сигнал',B,paired)
        e = self.learn('Другой',S,paired)
        self.api.defer_task(e,S,dict(y=1))
        d = self.api.explain_priority(e,S)
        self.assertEqual(d['first']['word'],list('абв'))
        self.assertEqual(d['study'],list('аб'))
        self.assertEqual(d['relation'],'prefix')
        case, = [c for c in d['cases'] if c['task_first']['total'] is not None]
        actual = self.api.learn_for_tasks(e,S,paired)
        self.assertEqual(case['task_first']['total'],actual['spent'])
        self.assertIn(tuple('аб'),self.api._load(actual['episode'],S)[2])

    def test_ready_includes_third_observer_without_reading(self):
        token = self.defer(reference_root='контроль')
        ref = Reference('контроль',self.fail,True,True,True)
        d = self.explain(reference=ref,budget=108)
        case, = [c for c in d['cases'] if c['task_first']['total'] is not None]
        self.assertEqual(case['task_first']['total'],109)
        self.assertFalse(case['task_first']['fits'])
        good = replace(ref,read=board(tuple('аа')))
        e = self.api.learn_for_tasks(self.ep,S,board(tuple('аа')),reference=good,steps=1)['episode']
        compare = self.api.explain_priority(e,S,reference=ref,budget=9)
        self.assertEqual(compare['first'],dict(role='verification',word=list('аа'),cost=9))
        self.assertEqual(compare['relation'],'no_study')
        self.assertEqual(compare['cases'][0]['task_first']['total'],9)
        self.assertEqual(self.api.explain_priority(e,S,reference=ref,budget=8)['status'],'budget')
        self.assertIn(token,waiting(self.api,e)[0])
        done = self.api.learn_for_tasks(e,S,board(tuple('аа')),reference=good,budget=9)
        self.assertEqual(done['completed'],[token])
        self.assertEqual(done['spent'],9)
        self.assertEqual(self.api.explain_priority(done['episode'],S)['status'],'empty')

    def test_missing_and_invalid_reference_hold(self):
        self.defer(reference_root='контроль')
        self.assertEqual(self.explain()['status'],'missing_reference')
        ref = Reference('контроль',self.fail,True,True,True)
        for bad in [replace(ref,current=False),replace(ref,paired=False),
                    replace(ref,independent=False),replace(ref,root=ROOTS[0])]:
            self.assertEqual(self.explain(reference=bad)['status'],'reference_unverified')
        self.assertEqual(self.explain(reference=replace(ref,root='чужой'))['status'],'missing_reference')

    def test_expired_basis_and_scope(self):
        token = self.defer()
        self.assertEqual(self.api.explain_priority(self.ep,B)['status'],'changed')
        self.api.withdraw(self.bank[0],'ошибка')
        self.assertEqual(self.explain(examples=self.bank)['status'],'example_unavailable')
        self.assertEqual(self.explain()['status'],'no_question')
        self.assertIn(token,waiting(self.api,self.ep)[0])
        self.api.withdraw(self.ep,'отзыв текущего')
        self.assertEqual(self.explain()['status'],'withdrawn')

    def test_cannot_reuse_old_report_on_new_episode(self):
        self.defer()
        u = self.api.learn_for_tasks(self.ep,S,board(tuple('аа')),steps=1)
        self.assertEqual(self.explain()['status'],'superseded')
        self.api.withdraw(self.ep,'отзыв основания')
        self.assertEqual(self.api.explain_priority(u['episode'],S)['status'],'withdrawn')

    def test_missing_task_and_limits(self):
        self.assertEqual(self.explain()['status'],'empty')
        self.defer()
        self.assertEqual(self.explain(required='чужое')['status'],'unknown_request')
        self.assertEqual(self.explain(budget=5)['status'],'budget')
        for kw in (dict(budget=True),dict(budget=8193),dict(wait_cost=-1),dict(wait_cost=True),
                   dict(wait_cost=1.5),dict(wait_cost=10**6+1),dict(horizon=5)):
            with self.assertRaises(ValueError):
                self.explain(**kw)

    def test_no_new_records_after_restart_and_dialogue(self):
        self.defer()
        c = Conversation(self.root)
        before = [self.api.memory.get(e) for e in self.bank+[self.ep]]
        p = self.explain()
        answer = c.intent('Что проверишь сначала в модели «Пульт», бюджет 108, цена ожидания 3?')
        for part in ('Сначала поручение','другая проба','106','18','неизвестна','не уложиться'):
            self.assertIn(part,answer)
        self.assertIn('не хватает бюджета',c.intent('Что проверишь сначала в модели «Пульт», бюджет 5?'))
        reopened = Intelligence.inner_world(self.root)
        self.assertEqual(p,reopened.explain_priority(self.ep,S))
        self.assertEqual(before,[reopened.memory.get(e) for e in self.bank+[self.ep]])

    def test_dialogue_when_shared(self):
        self.defer(2)
        q = 'Можно ли совместить поручение и занятие в модели «Пульт»?'
        self.assertIn('та же проба',Conversation(self.root).intent(q))
