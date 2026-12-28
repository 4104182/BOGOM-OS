# SPDX-License-Identifier: AGPL-3.0-only
"""Границы переноса и независимость зрения, контакта и сведений о материале."""
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
import sys
import json
import math

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/p) for p in ('BOGOM-CORE/v2','BOGOM-MEMORY/v2','BOGOM-MOTION','BOGOM-INTELLIGENCE')]
from body_skills import Body
from intelligence import Intelligence
from object_memory import Condition, HandlingSpec, ObjectView, ObjectHistory
from object_learning import Reading, ObjectStudy, SCHEMA, RIG, prior_for
from object_experience import estimate_mass
import object_profiles as profiles


class StudyTests(unittest.TestCase):
    def setUp(self):
        self.body=Body('virtual','tool','s1')
        self.obj=ObjectView('a'*64,'sample','track',1,(0.,0.,.04),(.08,.08,.08),.5,.25,3)
        self.spec=HandlingSpec(self.obj,Condition('empty',False,False,'fixture'),
                               'tool','s1','pads-v1',.6,.0028,False)
        self.points=[(x,y,z) for x in (-.04,0.,.04) for y in (-.04,0.,.04) for z in (0.,.08)]
        self.db=ObjectHistory()
        self.addCleanup(self.db.close)
        self.study=Intelligence.study_object(self.body,self.obj,self.spec,self.points,self.db,5)

    def send(self,f,**kwargs):
        s=self.study
        s.receive(Reading('s1','track',s.sequence+1,s.stage,f,**kwargs))

    def support(self,load=.135):
        for noise in (0.,.0004,-.0004):
            self.send(load+noise)

    def close(self):
        self.support()
        obs=replace(self.obj,size_m=(.079,.08,.08),observed_ns=12,revision=2)
        self.study.contact(obs,.079,.225)

    def pulses(self,mu):
        while True:
            f=self.study.next_probe()
            if f is None:
                break
            self.send(f,slip_m=.00005 if f>.225*mu else 0.)

    def successful(self,lo=.49,hi=.52,mass=.135/9.81):
        # Тестовая запись истории. Предыдущий успех не отменяет измерений.
        return dict(schema=SCHEMA,stage='complete',source='virtual',command_ready=False,
            rig=RIG,friction=[lo,hi],mass_kg=mass,geometry=self.study.result['geometry'],
            support_margin_m=.008,secant_stiffness_n_m=225.,probes=[{},{}],recovered_fraction=.9)

    def test_physical_body_unavailable(self):
        with self.assertRaisesRegex(ValueError,'virtual'):
            Intelligence.study_object(replace(self.body,mode='physical'),self.obj,
                                      self.spec,self.points,self.db,4)
        with self.assertRaises(ValueError):
            ObjectStudy(replace(self.spec,state=Condition(source='reported')),self.points)

    def test_pressure_requires_a_support_region(self):
        with self.assertRaisesRegex(ValueError,'support'):
            ObjectStudy(self.spec,[(0.,.001,.0)]*18)
        with self.assertRaisesRegex(ValueError,'point cloud'):
            ObjectStudy(self.spec,self.points+[(.4,.4,.4)])

    def test_mass_and_support(self):
        self.assertNotIn('mass_kg',self.study.report())
        self.support()
        self.assertAlmostEqual(self.study.result['mass_kg'],.135/9.81)
        self.assertAlmostEqual(self.study.result['support_margin_m'],.04)
        self.assertIsNone(self.study.result['strength_n'])
        self.assertFalse(self.study.result['command_ready'])

    def test_unsettled_or_off_center(self):
        for f in (.1,.14):
            self.send(f)
        with self.assertRaisesRegex(ValueError,'unsettled load'):
            self.send(.1)
        self.study=ObjectStudy(self.spec,self.points)
        with self.assertRaisesRegex(ValueError,'unstable support'):
            for _ in range(3):
                self.send(.15,moment_y=.0075)

    def test_misaligned_streams(self):
        reading=Reading('s1','track',1,'support',.13)
        for new in (replace(reading,session='s2'),replace(reading,track='x'),
                    replace(reading,sequence=2),replace(reading,mode='wrist'),
                    replace(reading,force_n=math.nan)):
            s=ObjectStudy(self.spec,self.points)
            with self.assertRaises(ValueError):
                s.receive(new)
            with self.assertRaises(ValueError):
                s.receive(reading)
        self.study.receive(reading)
        with self.assertRaises(ValueError):
            self.study.receive(reading)

    def test_contact_needs_two_matching_sensors(self):
        self.support()
        with self.assertRaisesRegex(ValueError,'vision touch disagreement'):
            self.study.contact(replace(self.obj,revision=2,observed_ns=5),.079,.23)
        self.assertNotIn('secant_stiffness_n_m',self.study.report())

    def test_changed_friction_is_relearned(self):
        self.study=ObjectStudy(self.spec,self.points,[self.successful()])
        self.close()
        self.pulses(.86)
        lo,hi=self.study.result['friction']
        self.assertTrue(lo<=.86<=hi and hi-lo<=.05)
        self.assertGreater(len(self.study.probes),2)
        self.assertAlmostEqual(self.study.result['secant_stiffness_n_m'],225.)

    def test_prior_only_selects_probes(self):
        self.study=ObjectStudy(self.spec,self.points,[self.successful()])
        self.close()
        self.assertNotIn('friction',self.study.report())
        self.pulses(.5)
        self.assertEqual(len(self.study.probes),2)
        self.assertEqual(self.study.stage,'probe')
        self.assertFalse(self.study.report()['command_ready'])

    def test_insufficient_margin(self):
        self.close()
        with self.assertRaisesRegex(ValueError,'insufficient grip margin'):
            self.pulses(.1)
        self.assertEqual(self.study.stage,'stopped')

    def test_confirmation_required_before_next_probe(self):
        self.close()
        self.study.next_probe()
        with self.assertRaisesRegex(ValueError,'unconfirmed'):
            self.study.next_probe()

    def test_history_boundaries(self):
        r=self.successful()
        self.db.record(self.spec,'placed',.225,.001,225.,forecast={'study':r})
        s=replace(self.spec,session='s2')
        self.assertEqual(len(self.db.studies(s)),1)
        self.assertFalse(self.db.studies(self.spec))
        new=replace(s,view=replace(self.obj,code='different'))
        self.assertFalse(self.db.studies(new))
        self.assertEqual(len(list(self.db.related_studies(new))),1)
        self.assertFalse(list(self.db.related_studies(replace(s,calibration='other'))))
        self.assertFalse(list(self.db.related_studies(replace(s,state=replace(s.state,contents='liquid')))))
        self.db.record(s,'unsettled load',0.,0.,None)
        self.assertFalse(list(self.db.related_studies(replace(new,session='s3'))))
        self.assertIsNone(prior_for([{**r,'stage':'stopped'},{**r,'command_ready':True},
                                    {**r,'source':'physical'},{**r,'rig':'old'}]))

    def test_visual_estimate_can_abstain(self):
        row=self.successful()
        features=row['geometry']
        self.assertIsNone(estimate_mass(features,[]))
        self.assertIsNone(estimate_mass([.02]*3+features[3:],[row]))
        self.assertEqual(estimate_mass(features,[row,self.successful(mass=.07)])['state'],'conflict')
        self.assertAlmostEqual(estimate_mass(features,[row])['mass_kg'],row['mass_kg'])

    def test_local_summary_only_completed_rows(self):
        summary=json.dumps(dict(study=self.successful(),world={'confirmed_lift':True}))
        rows=[(self.spec.scope(),'placed',summary)]
        self.assertFalse(profiles.summarize([(self.spec.scope(),'lost grip',None)]+rows))
        self.assertFalse(profiles.summarize([(self.spec.scope(),'placed','{}')]))
        with tempfile.TemporaryDirectory() as work:
            data=profiles.summarize(rows)
            profiles.save(work,data)
            self.assertEqual(profiles.read(work),data)
            self.assertNotIn('session',data[0])
            p=Path(work)/profiles.NAME
            p.write_text(p.read_text().replace('virtual-plate','physical-plate'))
            with self.assertRaises(ValueError):
                profiles.read(work)


if __name__=='__main__':
    unittest.main()
