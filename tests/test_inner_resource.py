# SPDX-License-Identifier: AGPL-3.0-only
"""Альтернативы подготовки и проверка конечного действия."""
from pathlib import Path
from dataclasses import replace
from tempfile import TemporaryDirectory
from unittest import TestCase
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/path) for path in (
    'BOGOM-CORE/v2','BOGOM-INTELLIGENCE','BOGOM-INTELLIGENCE/gpu/text3d','BOGOM-MOTION')]

from intelligence import Intelligence
from information_memory import Scope
from inner_memory import Trace
from inner_goals import Reference
from inner_resource import assess
from semantic_dialogue import Conversation

S=Scope('пульт','привод','стол','схема','уровень','старт','окно')
KEYS=('левая','правая','ход')
ROOTS=('наблюдение','журнал')
def rig(charge,lamp,resource,bonus,indicator):
    def read(q):
        full=bool(charge)
        frames=[dict(done=False,level=bool(lamp),points=0)]
        for a in q.ticks:
            if a=='ход':
                frames.append(dict(done=full,level=frames[-1]['level'],points=0))
            else:
                full=full or a==resource
                frames.append(dict(done=False,level=a==indicator,points=int(a==bonus)))
        return Trace(q.ticket,q.scope,q.root,q.ticks,tuple(frames),True,True,True,True)
    return read
def build(api,params):
    r=api.learn('Пульт',S,KEYS,rig(*params),roots=ROOTS,depth=1,budget=4096)
    return r

def judge(params):
    charge,lamp,resource,bonus,indicator=params
    def read(q):
        frames=[]
        for i in range(len(q.ticks)+1):
            history=q.ticks[:i]
            buttons=[x for x in history if x!='ход']
            last=history[-1] if history else None
            frames.append(dict(done=last=='ход' and bool(charge or resource in history),
                               level=buttons[-1]==indicator if buttons else bool(lamp),
                               points=int(last==bonus)))
        return Trace(q.ticket,q.scope,q.root,q.ticks,tuple(frames),True,True,True,True)
    return read

FIELDS=dict(work='ход',effect='done',indicator='level',points='points')
def solve(api,params):
    ep=build(api,params)['episode']
    d=api.solve_task(ep,S,{'done':True},rig(*params),limit=2,skills=[],reference=Reference('контроль',judge(params),True,True,True))
    return d['episode']
def check(api,ep,params):
    return api.verify_resource(ep,S,rig(*params),**FIELDS,reference=Reference('контроль',judge(params),True,True,True))


class Preparation(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profiles = TemporaryDirectory()
        cls.base = Path(cls.profiles.name)/'base'
        cls.params = False,True,'правая','левая','левая'
        cls.ep = solve(Intelligence.inner_world(cls.base),cls.params)

    @classmethod
    def tearDownClass(cls):
        cls.profiles.cleanup()

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/'copy'
        shutil.copytree(self.base,self.root)
        self.api = Intelligence.inner_world(self.root)
        self.ref = Reference('контроль',judge(self.params),True,True,True)

    def verify(self,read,ref,**kw):
        return self.api.verify_resource(self.ep,S,read,reference=ref,**dict(FIELDS,**kw))

    def test_choice_and_recovery(self):
        initial = self.api.memory.get(self.ep)
        plan = self.api.plan_resource(self.ep,S,**FIELDS)
        self.assertEqual(self.api.memory.get(self.ep),initial)
        self.assertEqual(plan['cost'],24)
        self.assertEqual(plan['expected']['verdict'],'effect')
        self.assertFalse(plan['observed'])
        before = self.api._load(self.ep,S)[2]
        result = self.verify(rig(*self.params),self.ref,budget=24)
        self.assertEqual((result['status'],result['spent']),('compared',24))
        self.assertTrue(result['report']['restored'])
        self.assertEqual(result['report']['compatible'],['effect'])
        self.assertEqual(self.api._load(result['episode'],S)[2],before)
        self.assertFalse(result['executable'] or result['localised'])
        self.assertEqual(self.verify(self.fail,self.ref)['status'],'superseded')

    def test_direct_and_ambiguous(self):
        for params,verdict,restored in [
                ((False,False,'левая','левая','левая'),'ambiguous',True),
                ((True,False,'левая','левая','левая'),'effect',False),
                ((True,True,'левая','левая','левая'),'ambiguous',False)]:
            ep = solve(self.api,params)
            report = check(self.api,ep,params)['report']
            self.assertEqual((report['verdict'],report['restored']),(verdict,restored))

    def test_tied_buttons_not_resolved_by_order(self):
        paths = [['тест'],['а','тест'],['б','тест']]
        rows = [dict(word=w,effect=i!=0,points=i,indicator=i==0) for i,w in enumerate(paths)]
        self.assertEqual(assess(rows,paths[2])['compatible'],['effect','points'])
        self.assertEqual(assess(rows,paths[0])['compatible'],['indicator'])
        self.assertEqual(assess(rows,paths[1])['compatible'],['effect'])

    def test_binding_and_limits(self):
        for ref in (None,replace(self.ref,current=False),replace(self.ref,paired=False),
                    replace(self.ref,independent=False),replace(self.ref,root='другой'),
                    replace(self.ref,root='наблюдение')):
            out = self.verify(self.fail,ref)
            self.assertEqual((out['status'],out['spent']),('reference_unverified',0))
        out = self.verify(self.fail,self.ref,budget=23)
        self.assertEqual((out['status'],out['needed'],out['spent']),('budget',24,0))
        self.assertEqual(self.verify(self.fail,self.ref,indicator='другое')['status'],'missing_observation')
        self.assertEqual(self.verify(self.fail,self.ref,work='левая')['status'],'different_task')
        self.assertEqual(self.api.plan_resource(self.ep,replace(S,body='Б'),**FIELDS)['status'],'changed')
        for change in (dict(points='level'),dict(work=''),dict(budget=True)):
            with self.assertRaises(ValueError):
                self.verify(self.fail,self.ref,**change)

    def test_forecast_registered_before_independent_read(self):
        tickets = []
        def read(q):
            item = self.api.memory.get(q.episode)
            self.assertTrue(item.active('inner_intention'))
            self.assertEqual(item.events[-1].kind,'inner_reference_plan')
            tickets.append(q.ticket)
            return judge(self.params)(q)
        result = self.verify(rig(*self.params),replace(self.ref,read=read))
        self.assertEqual(len(set(tickets)),3)
        self.assertEqual(result['report']['differences'],[])

    def test_ordinary_model_is_not_a_confirmed_task(self):
        r = build(self.api,self.params)
        self.assertEqual(self.api.plan_resource(r['episode'],S,**FIELDS)['status'],'unverified_task')
        d = self.api.solve_task(r['episode'],S,{'done':True},rig(*self.params),limit=2,skills=[])
        self.assertEqual(self.api.plan_resource(d['episode'],S,**FIELDS)['status'],'unverified_task')

    def test_reference_conflict_blocks_explanation(self):
        faulty = (True,)+self.params[1:]
        d = self.verify(rig(*self.params),replace(self.ref,read=judge(faulty)))
        self.assertEqual((d['status'],d['spent']),('reference_conflict',6))
        self.assertNotIn('report',d)
        self.assertEqual(self.api.resource_result(d['episode'],S)['status'],'reference_conflict')

    def test_stale_inputs_and_incomplete_reset(self):
        bad = (True,)+self.params[1:]
        d = self.verify(rig(*bad),replace(self.ref,read=judge(bad)))
        self.assertEqual(d['status'],'inconsistent')
        ep = solve(self.api,self.params)
        d = self.api.verify_resource(ep,S,lambda q:replace(self.ref.read(q),reset=False),
                                     reference=self.ref,**FIELDS)
        self.assertEqual((d['status'],d['spent']),('no_reset',2))

    def test_interruption_preserves_price_and_raw_observation(self):
        def revoke(q):
            self.api.withdraw(self.ep,'снят исходный опыт')
            return self.ref.read(q)
        d = self.verify(rig(*self.params),replace(self.ref,read=revoke))
        self.assertEqual((d['status'],d['spent']),('withdrawn',6))
        self.assertEqual(len(self.api.memory.get(d['episode']).active('inner_reference')),1)

    def test_reopening_and_withdrawing(self):
        q = 'Что дала подготовка в модели «Пульт»?'
        self.assertIn('Нужна проверка',Conversation(self.root).intent(q))
        d = check(self.api,self.ep,self.params)
        other = Intelligence.inner_world(self.root)
        self.assertEqual(other.resource_result(d['episode'],S),d)
        self.assertIn('рабочий результат',Conversation(self.root).intent(q))
        other.withdraw_skill(self.ep,'истёк контроль')
        self.assertEqual(other.resource_result(d['episode'],S)['status'],'basis_changed')
        self.assertIn('отозвано',Conversation(self.root).intent(q))
        self.assertTrue(self.api.memory.get(d['episode']).active('inner_reference'))
