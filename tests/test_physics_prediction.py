# SPDX-License-Identifier: AGPL-3.0-only
"""Предсказание до шага, независимое наблюдение, границы опыта и геометрии."""
import math
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/p) for p in ('BOGOM-CORE/v2','BOGOM-MEMORY/v2','BOGOM-TOUCH',
    'BOGOM-MOTION','BOGOM-ADAPT','BOGOM-INTELLIGENCE','BOGOM-CONNECTORS/ROS2')]
from body_skills import Body
from grip_monitor import GripMonitor
from object_memory import Condition, HandlingSpec, ObjectView, ObjectHistory
from physical_prediction import ContactModel, Response, balance, cylinder_retained, spill_estimate
from object_reasoning import ObjectPhysics, Interaction
from virtual_pick import intersects, clear_route
from predict_grip import PredictGrip
from manipulation import Transfer
from virtual_lab import Simulation, description
from joint_observer import describe


class PhysicsTests(unittest.TestCase):
    def setUp(self):
        self.body=Body('virtual','grip','s1')
        self.obj=ObjectView('v1','item','t1',1,(0.,0.,.04),(.08,.08,.08),.5,.25,1)
        self.spec=HandlingSpec(self.obj,Condition('empty',False,False,'fixture'),
                               'grip','s1','pads-v1',.6,.0028,False)
        self.monitor=GripMonitor(self.spec,.00015)
        self.grip=PredictGrip(self.body,self.obj,self.monitor,2)
        self.world=Interaction('grip','s1',self.obj,self.spec.state,2)

    def test_forecast_precedes_each_reading(self):
        flow=self.grip
        g=flow.plan(.08)
        self.assertIsNone(flow.pending['predicted_n'])
        self.assertAlmostEqual(.08-g,.00008)
        flow.feedback(g,.016)
        next_gap=flow.plan(g)
        estimate=flow.pending['predicted_n']
        self.assertAlmostEqual(estimate,(.08-next_gap)*200)
        flow.feedback(next_gap,.042)
        self.assertEqual(flow.trace[1]['predicted_n'],estimate)
        self.assertAlmostEqual(flow.trace[1]['error_n'],.042-estimate)
        self.assertEqual(flow.trace[1]['before'],1)
        self.assertTrue(flow.summary()['learned'])

    def test_no_blind_second_step(self):
        g=self.grip.plan(.08)
        with self.assertRaisesRegex(ValueError,'feedback required'):
            self.grip.plan(g)
        with self.assertRaisesRegex(ValueError,'feedback required'):
            self.grip.feedback(g,.016)

    def test_force_limiter_precedes_adaptation(self):
        g=self.grip.plan(.08)
        with self.assertRaisesRegex(ValueError,'excess force'):
            self.grip.feedback(g,.6)
        self.assertFalse(self.grip.model.samples)

    def test_physical_body_and_expired_evidence(self):
        with self.assertRaises(ValueError):
            PredictGrip(replace(self.body,mode='physical'),self.obj,self.monitor,2)
        with self.assertRaises(ValueError):
            Transfer(self.body,self.spec,[self.obj],500000001)

    def test_new_feedback_supersedes_prior(self):
        m=ContactModel([Response(.5,1.)])
        self.assertAlmostEqual(m.estimate(.001)[0],.5)
        m.observe(.0001,.01)
        self.assertAlmostEqual(m.estimate(.001)[0],.1)
        m.observe(.0004,.08)
        self.assertAlmostEqual(m.fit.b,1.5)
        self.assertAlmostEqual(m.fit.depth(.08),.0004)
        for x in (.0004,0.,math.nan):
            with self.assertRaises(ValueError):
                m.observe(x,.1)

    def test_memory_is_scoped_and_atomic(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'history.db'
            db=ObjectHistory(path)
            s=self.spec
            db.record(s,'placed',.23,.001,225.,forecast={'learned':[.225,1.]})
            self.assertEqual(db.responses(s),[])
            db.close()
            db=ObjectHistory(path)
            second=replace(s,session='s2')
            self.assertEqual(db.responses(second),[(.225,1.)])
            for new in (replace(second,calibration='v2'),replace(second,body_id='alt'),
                        replace(second,view=replace(self.obj,model='v2')),
                        replace(second,state=replace(s.state,contents='liquid'))):
                self.assertEqual(db.responses(new),[])
            with self.assertRaises(ValueError):
                db.record(second,'placed',.23,.001,225.,forecast={'x':math.nan})
            self.assertEqual(db.db.execute('select count(*) from virtual_grips_v1').fetchone()[0],1)
            db.record(second,'lost grip',.22,.001,None,forecast={'learned':[.33,1.]})
            self.assertEqual(db.responses(replace(s,session='s3')),[])
            db.close()

    def test_unseen_contact_curve_and_limit(self):
        sim=Simulation([])
        sim.force_ceiling=.6
        obj=dict(width=.08,curve=800.,spring=530.)
        gap=sim.contact_gap(obj,.074)
        x=.08-gap
        self.assertAlmostEqual(.6,530*x*(1+800*x))
        for k in (110.,280.,500.,720.,1100.):
            g=.08
            obj['spring']=k
            m=GripMonitor(self.spec,.00015)
            p=PredictGrip(self.body,self.obj,m,2)
            for _ in range(40):
                g=sim.contact_gap(obj,p.plan(g))
                p.feedback(g,sim.effort)
                if m.hold_gap is not None:
                    break
            self.assertIsNotNone(m.hold_gap)
            self.assertLess(m.peak,.3)

    def test_accelerating_force_not_rejected_early(self):
        for k in range(10,110,2):
            for curve in (0,150,500,750,1200):
                sim=Simulation([])
                sim.force_ceiling=.6
                m=GripMonitor(self.spec,.00015)
                p=PredictGrip(self.body,self.obj,m,2)
                g=.08
                try:
                    for _ in range(40):
                        g=sim.contact_gap(dict(width=.08,spring=k,curve=curve),p.plan(g))
                        p.feedback(g,sim.effort)
                        if m.hold_gap is not None:
                            break
                except ValueError as exc:
                    self.assertIn(str(exc),('predicted insufficient grip','compression budget exhausted'))
                self.assertEqual(m.hold_gap is not None,.0028*k*(1+.0028*curve)>=.22)
                self.assertLessEqual(m.compression,.0028)

    def test_continuous_collision(self):
        a,b=(-1.,0.,0.),(1.,0.,0.)
        half=(.01,.01,.01)
        self.assertTrue(intersects(a,b,half,((.121,.02,0.),(.001,.02,.02)),pad=0.))
        self.assertFalse(intersects(a,b,half,((0.,.03,0.),(.01,.02,.02))))
        start=(0.,0.,.16,.11)
        goal=(.2,0.)
        args=(self.body,start,self.obj,goal)
        wall=((.10,0.,.065),(.01,.02,.13))
        self.assertEqual(clear_route(*args,[wall],.0028)[1],.18)
        with self.assertRaisesRegex(ValueError,'predicted collision'):
            clear_route(*args,[((.1,0.,.1),(.01,.01,.2))],.0028)

    def test_reach_is_body_specific(self):
        _,joints=describe(description())
        limited=(replace(joints[0],upper=.12),*joints[1:])
        t=Transfer(self.body,self.spec,[self.obj],2)
        with self.assertRaisesRegex(ValueError,'unreachable'):
            t.plan(limited,(0.,0.,.16,.11),(.2,0.),[],0.,3)

    def test_belief_rejects_replayed_or_unrelated_observations(self):
        for obs in (self.obj,replace(self.obj,track='other',observed_ns=4,revision=2),
                    replace(self.obj,observed_ns=2,revision=2)):
            w=Interaction('grip','s1',self.obj,self.spec.state,2)
            w.anticipate('approach',self.obj.center_m,0.,3)
            with self.assertRaises(ValueError):
                w.compare('grip','s1',obs,5)
        with self.assertRaisesRegex(ValueError,'unexpected interaction'):
            self.world.anticipate('transfer',self.obj.center_m,0.,3)

    def test_tactile_contact_does_not_prove_transport(self):
        w=self.world
        w.anticipate('approach',self.obj.center_m,0.,3)
        w.compare('grip','s1',replace(self.obj,observed_ns=4,revision=2),5)
        w.anticipate('probe',(0.,0.,.046),0.,6)
        with self.assertRaisesRegex(ValueError,'did not follow'):
            w.compare('grip','s1',replace(self.obj,observed_ns=7,revision=3),8)
        self.assertFalse(w.confirmed_lift)
        self.assertAlmostEqual(w.steps[-1]['error_m'],.006)
        self.assertFalse(w.summary()['command_ready'])

    def test_release_depends_on_actual_bottom(self):
        self.assertEqual(ObjectPhysics.release(None)['effect'],'support unknown')
        self.assertEqual(ObjectPhysics.release(-.1)['effect'],'support overlap')
        self.assertEqual(ObjectPhysics.release(0.)['effect'],'at support')
        fall=ObjectPhysics.release(1.)
        self.assertAlmostEqual(fall['speed_m_s'],math.sqrt(19.62))
        self.assertIsNone(fall['damage'])
        self.assertFalse(fall['command_ready'])

    def test_liquid_requires_open_vessel(self):
        state=Condition('liquid',False,False,'reported')
        model=ObjectPhysics(vessel=(.1,.08,.8))
        r=model.tilt(state,45.)
        self.assertAlmostEqual(r['lost_m3']*1e6,100.530965,places=5)
        self.assertAlmostEqual(r['edge_deg'],math.degrees(math.atan(.5)),places=4)
        self.assertIsNone(model.tilt(replace(state,sealed=None),90.)['lost_m3'])
        self.assertIsNone(ObjectPhysics().tilt(state,90.)['lost_m3'])
        a=[cylinder_retained(.08,.1,x) for x in range(181)]
        self.assertEqual(a,sorted(a,reverse=True))
        self.assertEqual(a[0],1.)
        self.assertEqual(a[-1],0.)
        with self.assertRaises(ValueError):
            spill_estimate(.1,.1,1.2,0.)

    def test_balance_is_derived_from_mesh(self):
        v=[(float(x),float(y),float(z)) for y in (2,4) for x,z in ((-1,-1),(1,-1),(1,1),(-1,1))]
        faces=[(0,1,2),(0,2,3),(4,6,5),(4,7,6)]
        for i in range(4):
            j=(i+1)%4
            faces.extend(((i,i+4,j+4),(i,j+4,j)))
        solid=balance(v,faces)
        self.assertAlmostEqual(solid.relative_center_height,.5)
        self.assertAlmostEqual(solid.tilt_deg,45.)
        tall=balance([(x+23,y*2,z-2) for x,y,z in v],faces)
        self.assertAlmostEqual(tall.tilt_deg,math.degrees(math.atan(.5)))
        with self.assertRaises(ValueError):
            balance(v,faces[1:])

if __name__=='__main__':
    unittest.main()
