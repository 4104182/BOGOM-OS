# SPDX-License-Identifier: AGPL-3.0-only
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'BOGOM-INTELLIGENCE'))
from fresh_bench import Scene,advance as refresh
from freshness import marker,period,rank_stable
from probe_bench import advance as calibrate,archive
from sensor_trust import ticket
from skill_library import run_group
from transfer_bench import advance,objective,calibrator
from transfer_library import Transfer


class Freshness(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.j=Transfer(self.root)
        for _ in range(4):
            advance(self.j)
        self.t=objective('reach')
        self.b=calibrator('rover')
        self.x={'target_x':.45,'target_y':-.7}
        self.v=self.j.forecast(self.t,self.b,self.x)['version']
        self.j.learn_probes(self.v,archive('rover'))
        self.full=7*192
        self.quick=7*48

    def scene(self,tick,**kwargs):
        return Scene('rover',self.v,self.x,tick,**kwargs)

    def use(self,source,**kwargs):
        r=self.j.before_use(self.t,self.b,self.x,source,**kwargs)
        self.assertFalse(r['command_ready'])
        if r['reason']:
            self.assertIsNone(r['choice'])
        return r

    def test_learn_expiry_no_free_renewal(self):
        out=[self.use(self.scene(i)) for i in range(1,9)]
        self.assertEqual([r['spent'] for r in out],
                         [self.full,self.full,self.quick,self.full,self.quick,self.quick,self.quick,self.full])
        self.assertTrue(all(r['choice'] for r in out))
        self.assertEqual(out[1]['freshness']['facts'],out[2]['freshness']['facts'])
        self.assertEqual(set(out[3]['freshness']['checks'].values()),{'expired'})
        self.assertEqual(Transfer(self.root).audit()[-1],out[-1])

    def test_force_and_budget(self):
        self.use(self.scene(1))
        self.use(self.scene(2))
        r=self.use(self.scene(3),force=True,budget=self.full-1)
        self.assertEqual(r['reason'],'budget')
        self.assertLessEqual(r['spent'],self.full-1)
        self.assertEqual(self.use(self.scene(4))['spent'],self.full)

    def test_unknown_drift_and_tight_limit(self):
        for i in range(1,5):
            self.assertEqual(self.use(self.scene(i,rate=None))['spent'],self.full)
        for i in range(5,9):
            self.assertEqual(self.use(self.scene(i,rate=.001))['spent'],self.full)
        for i in range(9,12):
            self.assertEqual(self.use(self.scene(i,limit=0))['spent'],self.full)

    def test_inactive_control_and_foreign_mapping(self):
        self.assertEqual(self.use(None)['reason'],'missing_clock')
        self.assertEqual(self.use(self.scene(1,epoch='old'))['reason'],'missing_clock')
        self.b['revision']='changed'
        self.assertEqual(self.use(self.scene(2))['reason'],'unverified')

    def test_reboot_and_old_clock(self):
        self.use(self.scene(10))
        self.use(self.scene(11))
        head=self.j.history()[1]
        for tick in (10,11):
            self.assertEqual(self.use(self.scene(tick))['reason'],'replay')
        self.assertEqual(head,self.j.history()[1])
        new=self.use(self.scene(1,session='reboot'))
        self.assertEqual(new['spent'],self.full)
        self.assertEqual(self.use(self.scene(20))['reason'],'replay')

    def test_aba_does_not_restore_by_similarity(self):
        for i in (1,2):
            self.use(self.scene(i))
        b=self.use(self.scene(3,generation=2,subject='b'))
        self.assertEqual(b['spent'],self.full)
        self.assertEqual(self.use(self.scene(4,subject='fixture'))['reason'],'replay')
        returned=self.use(self.scene(5,generation=3))
        self.assertEqual(returned['spent'],self.full)
        self.assertEqual(set(returned['freshness']['checks'].values()),{'changed_scope'})
        self.assertTrue(returned['choice'])

    def test_abc_new_object_forces_probe(self):
        self.use(self.scene(1))
        self.use(self.scene(2))
        self.assertEqual(self.use(self.scene(3,subject='similar'))['spent'],self.full)
        self.assertEqual(self.use(self.scene(4,subject='third'))['spent'],self.full)

    def test_unselected_action_changes(self):
        self.use(self.scene(1))
        prev=self.use(self.scene(2))
        source=self.scene(3)
        other=next(k for k in source.values if k!=prev['choice'])
        source.values[other][0]+=.025
        r=self.use(source)
        self.assertEqual(r['reason'],'changed_effect')
        self.assertEqual(r['spent'],192+48*sorted(source.values).index(other))
        self.assertEqual(r['freshness']['checks'][other],'changed_signal')
        recovery=self.use(self.scene(4))
        self.assertEqual(recovery['spent'],self.full)
        self.assertEqual(recovery['choice'],prev['choice'])

    def test_broken_drift_contract_below_marker_resolution(self):
        for i in range(1,5):
            self.use(self.scene(i))
        source=self.scene(5)
        old=source.stamp()
        source.values['wheels0'][0]+=.00024
        self.assertEqual(old,source.stamp())
        r=self.use(source)
        self.assertEqual((r['reason'],r['spent']),('changed_effect',48+192))
        self.assertEqual(r['freshness']['checks']['wheels0'],'spot_mismatch')

    def test_no_spare_budget_for_disputed_sample(self):
        self.use(self.scene(1))
        self.use(self.scene(2))
        source=self.scene(3)
        source.values['wheels0'][0]+=.00024
        r=self.use(source,budget=239)
        self.assertEqual((r['reason'],r['spent']),('budget',48))

    def test_mid_step_relabel_old_packet(self):
        self.use(self.scene(1))
        source=self.scene(2)
        previous=self.scene(1)
        def read(k,q):
            packet=previous.read(k,q)
            token=ticket(self.v,source.frozen['binding'],k,self.x,period(source.frozen))
            packet['ticket']=token
            for row in packet['series']:
                row['ticket']=token
            return packet
        source.read=read
        r=self.use(source)
        self.assertEqual(r['reason'],'no_independent_set')
        self.assertFalse(r['freshness']['current'])

    def test_late_change_while_collecting(self):
        source=self.scene(1)
        read=source.read
        def switch(k,q):
            packet=read(k,q)
            source.clock['generation']=2
            return packet
        source.read=switch
        self.assertEqual(self.use(source)['reason'],'changed_during_check')
        self.assertEqual(self.use(self.scene(2))['reason'],'replay')
        self.assertEqual(self.use(self.scene(3,generation=3))['spent'],self.full)

    def test_expired_before_use(self):
        source=self.scene(1)
        def lag():
            a=Scene.stamp(source)
            source.clock['tick']+=1
            return a
        source.stamp=lag
        self.assertEqual(self.use(source)['reason'],'expired_during_check')
        self.assertEqual(self.use(self.scene(2))['reason'],'replay')

    def test_fast_check_closes_at_use(self):
        self.use(self.scene(1))
        self.use(self.scene(2))
        source=self.scene(3)
        def swap():
            a=Scene.stamp(source)
            source.clock['object']='other'
            return a
        source.stamp=swap
        r=self.use(source)
        self.assertEqual((r['reason'],r['spent']),('changed_during_check',self.quick))

    def test_calibration_change(self):
        self.use(self.scene(1))
        self.use(self.scene(2))
        self.j.learn_probes(self.v,archive('rover',epoch='new'))
        self.assertEqual(self.use(self.scene(3))['reason'],'missing_clock')
        self.assertEqual(self.use(self.scene(4,epoch='new'))['spent'],self.full)

    def test_pause_between_readings(self):
        seen=[]
        source=self.scene(1)
        read=source.read
        def first(k,q):
            seen.append(k)
            return read(k,q)
        source.read=first
        old=self.j.history()[1]
        self.assertEqual(self.use(source,allowed=lambda:not seen)['reason'],'paused')
        self.assertEqual(len(seen),1)
        self.assertEqual(self.j.history()[1],old)

    def test_rank_interval(self):
        v=dict(task=dict(effects=['d']),program=dict(terms=[[['read','d','d'],1]]))
        a=dict(measured=1,rate=.1,box=[[1.,1.]])
        b=dict(measured=1,rate=.1,box=[[.9,.9]])
        self.assertTrue(rank_stable(v,{},'a',dict(a=a,b=b),1))
        self.assertFalse(rank_stable(v,{},'a',dict(a=a,b=b),2))

    def test_corruption_and_restart(self):
        self.use(self.scene(1))
        self.use(self.scene(2))
        self.j=Transfer(self.root)
        self.assertEqual(self.use(self.scene(3))['spent'],self.quick)
        self.assertEqual(len(self.j.audit()),8)
        with closing(self.j.connect()) as db,db:
            db.execute("UPDATE transfers SET input='{}' WHERE id=7")
        with self.assertRaises(ValueError):
            self.j.audit()

    def test_background_once(self):
        while advance(self.j):
            pass
        while calibrate(self.j):
            pass
        self.assertFalse(refresh(self.j,lambda:False))
        for _ in range(9):
            self.assertTrue(refresh(Transfer(self.root)))
        self.assertFalse(refresh(self.j))
        out=[r for r in self.j.audit() if 'freshness' in r]
        self.assertEqual(sum(len(r['freshness']['facts']) for r in out),81)
        self.assertTrue(all(r['choice'] and not r['command_ready'] for r in out))

    def test_contact_swap(self):
        plan=dict(route=dict(order=['sample']),goal=dict(weights=[]))
        rows=[dict(key=str(i),signals={},original={'sample':1.},spent=1,trusted=True) for i in range(2)]
        for field in ('key','original','signals'):
            other=deepcopy(rows)
            other[0][field]='changed'
            with patch('skill_library.observe',side_effect=[rows,other]):
                r=run_group({},dict(policies={}),plan,None,10**9,2,review=True)
                self.assertEqual((r['status'],r['choice']),('defer',None))
                self.assertFalse(r['command_ready'])
