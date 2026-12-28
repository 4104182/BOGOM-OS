# SPDX-License-Identifier: AGPL-3.0-only
"""Границы мысленного эксперимента, пересмотр и сохранность доказательств."""
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import copy
import math
import sqlite3
import sys
import tempfile
import unittest

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'BOGOM-INTELLIGENCE'))
from deliberation import Deliberation,SCHEMA_2
from experiment_memory import encode
from intelligence import Intelligence
from mental_trials import Bounds,deliberate
from plan_evidence import digest
from risk_fixture import RiskCell
from world_fixture import WorldCell
from world_memory import Worlds,replay_world,retain
from world_model import AXES,Box,Dynamics,Scene,ZERO,MARGIN
from world_session import Session


def simulate_trial(layout,seed=444):
    c=RiskCell('parallel','experiment',seed,layout=layout)
    return Intelligence.imagine(c.scope,c.sample)


def first_move(report):
    return next(e['plan'] for e in report['events'] if 'plan' in e)


class DeliberationTests(unittest.TestCase):
    def test_indistinguishable_prefix_requires_information(self):
        near,far=(simulate_trial(layout) for layout in ('near','far'))
        self.assertEqual(near['reviews'][0],far['reviews'][0])
        self.assertEqual(near['reviews'][0]['status'],'defer')
        for r in (near,far):
            self.assertEqual(r['schema'],SCHEMA_2)
            self.assertEqual(r['status'],'reached')
            self.assertEqual(r['decisions'][0]['decision'],'inspect')
            self.assertIsNone(r['decisions'][0]['comparison']['selected'])
            self.assertLess(r['reviews'][1]['after_event'],r['steps'][0])
            self.assertEqual(r['reviews'][1]['previous'],digest(r['reviews'][0]))
            self.assertEqual(r['reviews'][1]['status'],'updated')
            self.assertFalse(any(q['learning'] or q['authorship'] or q['command_ready'] for q in r['reviews']))
            self.assertEqual(sum(e['query']['mode']=='inspect' for e in r['events']),1)
        self.assertNotEqual(first_move(near)['selected']['via'],'direct')
        self.assertEqual(first_move(far)['selected']['via'],'direct')
        self.assertEqual(Intelligence.think(near),Intelligence.think(far))

    def test_concrete_alternative_respects_sensor_range(self):
        r=simulate_trial('near')
        a=r['reviews'][0]['alternative']
        item,wall=({q[0]:q for q in r['events'][0]['reading']['tracks']}[k] for k in ('sample','screen'))
        for i,(center,other) in enumerate(zip(a['estimated_center'],a['possible_center'])):
            self.assertLessEqual(abs(center-other),a['allowed_shift'])
            pos=(item[1][i]+item[2][i])/2
            point=pos+(r['scope']['goal'][i]-pos)*a['path_fraction']
            self.assertLessEqual(abs(point-other),MARGIN+(item[2][i]-item[1][i]+wall[2][i]-wall[1][i])/2)
        self.assertEqual(a['source'],'imagined')

    def test_no_speculative_motion_or_repeated_inspection(self):
        c=RiskCell('parallel','quiet',444,layout='doubt')
        s=Deliberation(c.scope)
        calls=[]
        def read(q):
            self.assertNotEqual(q.mode,'advance')
            if q.mode=='inspect':
                self.assertEqual(s.reviews[0]['status'],'defer')
                self.assertIsNone(s.decisions[0]['comparison']['selected'])
                self.assertEqual(q.signal,ZERO)
            calls.append(q.mode)
            return c.sample(q)
        r=s.run(read)
        self.assertEqual(calls.count('inspect'),1)
        self.assertEqual(len(r['events']),len(calls))
        self.assertEqual(c.moves,0)
        self.assertEqual(r['status'],'stopped')
        self.assertIsNone(r['decisions'][-1]['comparison']['selected'])
        self.assertEqual(retain([],r),[])

    def test_repeated_observation_can_leave_conservative_detour(self):
        r=simulate_trial('haze')
        self.assertEqual(r['reviews'][-1]['status'],'defer')
        self.assertTrue(r['reviews'][-1]['shared'])
        self.assertEqual(r['status'],'reached')
        self.assertTrue(first_move(r)['selected']['via'].startswith('wide/'))

    def test_shared_calibration_or_contradiction_cannot_authorize_motion(self):
        for kind in ('shared','inconsistent'):
            cell=RiskCell('parallel','range',444,layout='far')
            def sample(q):
                row=cell.sample(q)
                if q.mode=='inspect':
                    if kind=='shared':
                        row.uncertainty['dependencies']=['secondSensor','imageScale']
                    else:
                        for name,lo,hi in row.tracks:
                            if name=='screen':
                                lo[0]+=10
                                hi[0]+=10
                return row
            r=Intelligence.imagine(cell.scope,sample)
            self.assertEqual(r['steps'],[])
            self.assertEqual(r['reason'],'unresolved evidence')
            self.assertEqual(r['reviews'][-1]['status'],'defer' if kind=='shared' else 'inconsistent')
            self.assertEqual(retain([],r),[])
            replay_world(r,[])

    def test_missing_or_unusable_channel_is_not_zero_error(self):
        for defect in ('missing','radius','id','nan','empty'):
            cell=RiskCell('parallel','bad',444)
            def invalid(q):
                r=cell.sample(q)
                if defect=='missing':
                    return replace(r,uncertainty=None)
                if defect=='radius':
                    r.uncertainty['radius']['screen']=-1.
                if defect=='id':
                    r.uncertainty['radius']={}
                if defect=='nan':
                    r.uncertainty['excursion'][0]=math.nan
                if defect=='empty':
                    r.uncertainty['dependencies']=[]
                return r
            with self.assertRaises(ValueError):
                Intelligence.imagine(cell.scope,invalid)
            self.assertEqual(cell.moves,0)

    def test_shorter_step_chosen_and_checked_against_alternatives(self):
        r=simulate_trial('channel')
        self.assertEqual(r['status'],'reached')
        plan=first_move(r)
        self.assertTrue(plan['selected']['shorter_steps'])
        self.assertIsNotNone(plan['options'][0]['full_step_risk'])
        for e in r['events']:
            if 'plan' in e:
                plan=e['plan']
                self.assertEqual(plan['selected']['cost'],
                                 min(opt['cost'] for opt in plan['options'] if not opt['rejected']))
                self.assertEqual(plan['selected']['first'],e['query']['signal'])
        self.assertFalse(r['reviews'])

    def test_budget_and_arrival_have_no_control(self):
        s=Scene(Box('self',(0.,0.,5.),(1.,)*3),Box('sample',ZERO,(1.,)*3),())
        model=Dynamics(AXES,AXES)
        for goal,state in ((ZERO,'arrived'),((15,0,0),'stop')):
            decision=deliberate(s,model,goal,Bounds(),1)
            self.assertEqual(decision['decision'],state)
            self.assertIsNone(decision['selected'])
        with self.assertRaises(ValueError):
            deliberate(s,model,(math.inf,0,0),Bounds())

    def test_counterfactual_uses_only_prefix_and_cannot_teach(self):
        r=simulate_trial('near')
        original=encode(r)
        alt=Intelligence.think(r,(-25,0,0))
        self.assertEqual(alt['source'],'imagined')
        self.assertFalse(alt['command_ready'])
        self.assertEqual(alt['comparison']['selected']['via'],'direct')
        self.assertEqual(retain([],alt),[])
        self.assertEqual(retain([],dict(r,source='imagined')),[])
        self.assertEqual(encode(r),original)
        trimmed=dict(r,events=r['events'][:alt['observations']])
        self.assertEqual(Intelligence.think(trimmed,(-25,0,0)),alt)
        later=Intelligence.think(r,step=1)
        self.assertGreater(later['observations'],alt['observations'])
        corrupt=copy.deepcopy(r)
        corrupt['events'][0]['query']['session']='alien'
        with self.assertRaises(ValueError):
            Intelligence.think(corrupt)
        for step in (True,-1,36):
            with self.assertRaises(ValueError):
                Intelligence.think(r,step=step)

    def test_legacy_replay_and_new_proposal_without_rewriting(self):
        c=WorldCell('parallel','past',444,layout='arriving')
        old=Session(c.scope).run(c.sample)
        before=encode(old)
        replay_world(old,[])
        imagined=Intelligence.think(old,step=2)
        self.assertTrue(imagined['comparison']['options'][0]['rejected'])
        self.assertEqual(before,encode(old))

    def test_tampering_and_duplicate_reviews(self):
        with tempfile.TemporaryDirectory() as d:
            cell=RiskCell('parallel','evidence',444)
            j=Worlds(d)
            r=j.study(cell.scope,cell.sample)
            self.assertEqual(Worlds(d).latest(),r)
            altered=copy.deepcopy(r)
            altered['reviews'][0]['status']='updated'
            with self.assertRaises(ValueError):
                replay_world(altered,[])
            with closing(j.connect()) as db,db:
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("INSERT INTO reviews SELECT session,5,'double',previous,payload FROM reviews WHERE seq=1")
                db.execute("UPDATE reviews SET payload='{}' WHERE seq=0")
            with self.assertRaisesRegex(ValueError,'review chain'):
                Worlds(d).latest()

    def test_stopped_trial_is_recorded_without_updating_history(self):
        with tempfile.TemporaryDirectory() as d:
            for k,layout in enumerate(('near','doubt','far')):
                c=RiskCell('hand','episode'+str(k),444,layout=layout,noise=k)
                r=Worlds(d).study(c.scope,c.sample)
                if k==1:
                    history=r['history']
                if k==2:
                    self.assertEqual(history,r['history'])
                    self.assertTrue(r['versions'][0]['reused'])
