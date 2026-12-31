# SPDX-License-Identifier: AGPL-3.0-only
"""Идентичность предмета, действие и состояние среды проверяются раздельно."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'BOGOM-INTELLIGENCE'))
from intelligence import Intelligence
from world_dialogue import influence, summary
from world_fixture import WorldCell
from world_memory import Worlds, replay_world, retain
from world_model import ZERO, add, scale
from world_session import Session


class Fixture(WorldCell):
    def __init__(self,mode,session='test',body='hand',seed=444):
        super().__init__(body,session,seed,layout='open')
        self.mode=mode
        if mode=='shared':
            self.marker_sources=('camera',)
        if mode=='swapped':
            self.payload.serial='substitute'
        if mode=='coast':
            self.scope=replace(self.scope,goal=add(self.item,(.3,0.,0.)))

    def motion(self,q):
        if q.mode!='advance':
            return super().motion(q)
        if self.mode=='leak':
            self.coupled=True
        h,p=super().motion(q)
        if self.mode=='external':
            p=(2.,0.,0.)
        if self.mode=='stuck':
            p=ZERO
        if self.mode=='coast':
            p=add((.3,0.,0.),scale(p,.2))
        if self.mode=='oneway' and q.signal[0]<0:
            p=ZERO
        return h,p

    def advance(self,q):
        start=self.item
        h,p=super().advance(q)
        if self.mode in ('wrong','both'):
            self.neighbor.center=add(self.neighbor.center,p)
            if self.mode=='wrong':
                self.item=start
        if self.mode=='switch':
            self.payload.serial='another'
        if self.mode=='lost':
            self.attached=False
        return h,p

    def sample(self,q):
        row=super().sample(q)
        if self.mode=='wrong' and q.mode=='advance':
            # Маршрут, энкодер и камера согласны. Движется соседний экземпляр.
            for name,lo,hi in row.tracks:
                if name=='sample':
                    shift=tuple(x-y for x,y in zip(self.neighbor.center,(-31.,42.,0.)))
                    lo[:]=add(lo,shift)
                    hi[:]=add(hi,shift)
        if self.mode=='late' and self.moves and q.mode=='scan':
            self.payload.serial='after'
        return row


class InfluenceTests(unittest.TestCase):
    def evaluate(self,cell):
        r=Intelligence.imagine(cell.scope,cell.sample)
        replay_world(r,[])
        self.assertFalse(r['command_ready'] or r['influence']['hardware'])
        return r

    def test_normal_trajectory_and_control_copies_are_separate(self):
        for body in ('hand','tendon','parallel'):
            c=Fixture('live',body=body)
            r=self.evaluate(c)
            impact=r['influence']
            self.assertTrue(impact['reached_by_action'])
            self.assertEqual(impact['confirmed_steps'],c.moves)
            self.assertEqual(impact['branches'],6*c.moves)
            self.assertEqual(c.seq,len(r['events']))
            self.assertEqual(len(retain([],r)),1)
            for entry in impact['checks']:
                self.assertEqual(entry['result']['affected'],'target')
                self.assertEqual(entry['raw']['after'],entry['settled'])
                self.assertTrue(entry['result']['changed'])

    def test_background_decomposition(self):
        c=WorldCell('parallel','gust',444,layout='open',change='gust')
        r=self.evaluate(c)
        part=r['influence']['checks'][2]['result']
        self.assertAlmostEqual(part['background_mm'][1],.55,places=3)
        self.assertAlmostEqual(part['effect_mm'][1]+.55,part['target_motion_mm'][1])
        self.assertTrue(r['influence']['reached_by_action'])

    def test_contact_and_consistent_camera_cannot_override_the_final_item(self):
        for mode,reason in [('wrong','other_moved'),('both','other_moved'),('leak','uncoupled_response'),
                            ('external','background_only'),('stuck','no_effect'),('switch','identity_changed'),
                            ('late','identity_changed'),('lost','unbound'),('oneway','challenge_failed')]:
            with self.subTest(mode=mode):
                c=Fixture(mode)
                r=self.evaluate(c)
                self.assertEqual(c.moves,1)
                self.assertEqual(r['influence']['reason'],reason)
                self.assertFalse(r['influence']['reached_by_action'])
                self.assertEqual(r['status'],'stopped')
                self.assertEqual(retain([],r),[])
                self.assertNotIn('Доставил',summary(r))
                if mode=='external':
                    self.assertTrue(r['influence']['checks'][0]['result']['changed'])

    def test_floor_stops_a_false_camera_and_a_false_base(self):
        class Duplicate(Fixture):
            def markers(self):
                frame=super().markers()
                if self.moves:
                    start=(-31.,42.,0.)
                    offset=tuple(x-y for x,y in zip(self.neighbor.center,start))
                    frame['target'][1]=[round(x,3) for x in add(self.item,offset)]
                    frame['other'][1]=list(start)
                return frame
        r=self.evaluate(Duplicate('wrong'))
        self.assertEqual(r['influence']['reason'],'floor_conflict')
        self.assertEqual(r['influence']['confirmed_steps'],0)
        self.assertEqual(len(r['steps']),1)

    def test_lost_floor_does_not_authorize_reuse(self):
        class Cut(Fixture):
            def read_floor(self):
                raise OSError('lost')
        r=self.evaluate(Cut('live'))
        self.assertEqual(r['influence']['reason'],'unbound_floor')
        self.assertEqual(retain([],r),[])

    def test_initial_binding_and_source_before_motion(self):
        for mode in ('swapped','shared'):
            c=Fixture(mode)
            r=self.evaluate(c)
            self.assertEqual(c.moves,0)
            self.assertFalse(r['steps'])
            self.assertEqual(r['influence']['status'],'unresolved')

    def test_no_credit_for_arrival_without_command_or_without_action(self):
        c=Fixture('coast')
        report=self.evaluate(c)
        a=report['influence']
        self.assertEqual(report['status'],'reached')
        self.assertEqual(a['status'],'supported')
        self.assertEqual(a['goal_reason'],'goal_without_input')
        self.assertFalse(a['reached_by_action'])
        self.assertEqual(retain([],report),[])
        self.assertIn('без команд',summary(report))
        c=Fixture('live')
        c.scope=replace(c.scope,goal=c.item)
        r=self.evaluate(c)
        self.assertEqual(r['influence']['status'],'no_action')
        self.assertFalse(r['influence']['reached_by_action'])

    def test_replay_uses_original_observations_and_no_new_commands(self):
        with tempfile.TemporaryDirectory() as d:
            cell=Fixture('live','a')
            first=Worlds(d).study(cell.scope,cell.sample)
            bad=Fixture('wrong','b')
            held=Worlds(d).study(bad.scope,bad.sample)
            with patch('world_intervention.Stand.prepare',side_effect=AssertionError('repeated')):
                self.assertEqual(Worlds(d).latest(),held)
                replay_world(first,[])
                self.assertFalse(Intelligence.think(first,step=1)['command_ready'])
            new=Fixture('live','c')
            last=Worlds(d).study(new.scope,new.sample)
            self.assertEqual(last['history'],held['history'])
            self.assertTrue(last['influence']['reached_by_action'])
            self.assertNotEqual(first['influence']['binding'],last['influence']['binding'])
            for field in ('raw','result','settled','key'):
                modified=deepcopy(first)
                modified['influence']['checks'][0][field]=last['influence']['checks'][0][field] if field!='result' else {}
                with self.assertRaises((ValueError,TypeError)):
                    replay_world(modified,[])

    def test_unregistered_source_cannot_claim_authorship(self):
        c=Fixture('live')
        r=Intelligence.imagine(c.scope,lambda q:c.sample(q))
        self.assertFalse(r['influence']['reached_by_action'])
        self.assertEqual(r['influence']['reason'],'no_independent_observer')
        self.assertEqual(retain([],r),[])
        replay_world(r,[])

    def test_legacy_record_does_not_acquire_an_observer(self):
        c=Fixture('live')
        r=Session(c.scope).run(c.sample)
        replay_world(r,[])
        self.assertNotIn('influence',r)
        self.assertIn('нет независимой проверки',influence(r))
        self.assertNotIn('Доставил',summary(r))
