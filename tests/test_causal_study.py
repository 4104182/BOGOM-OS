# SPDX-License-Identifier: AGPL-3.0-only
"""Управляемые контрасты, независимое подтверждение, неизвестные формы и запрет приводов."""
from dataclasses import replace
from pathlib import Path
import copy
import math
from statistics import mean
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'BOGOM-INTELLIGENCE'))
from intelligence import Intelligence
from causal_study import Experiment,Measurement,Request,settings,FACTORS,OUTPUTS
from experiment_fixture import Cell,Insert,anonymous_cloud,scan
from experiment_memory import Experiments,replay


class CausalStudyTests(unittest.TestCase):
    def setUp(self):
        self.points=list(anonymous_cloud(29))
        self.st=scan('trial','unclassified',self.points)

    def simulate(self,*,station=None,fault=None,history=None,material=None,budget=64):
        st=station or self.st
        e=Intelligence.experiment(st,137,history=history,budget=budget)
        f=Cell(st,self.points,material or Insert.draw(3),707,fault)
        while True:
            q=e.next()
            if q is None:
                break
            e.observe(f.sample(q))
        return e.result()

    def test_isolated_only(self):
        for changes in (dict(mode='physical'),dict(calibration='different'),
                        dict(margin_m=.0001),dict(track=''),dict(geometry=(1.,)*9)):
            with self.assertRaises(ValueError):
                replace(self.st,**changes)
        with self.assertRaises(ValueError):
            scan('a','b',[(0.,0.,0.)]*20)
        with self.assertRaises(ValueError):
            Experiment(self.st,1,budget=200)

    def test_holdout_is_reserved(self):
        e=Experiment(self.st,7,budget=8)
        f=Cell(self.st,self.points,Insert.draw(6),12)
        for i in range(6):
            e.observe(f.sample(e.next()))
        prediction=tuple(e.next_prediction)
        self.assertFalse(e.result()['comparisons'])
        for i in range(2):
            e.observe(f.sample(e.next()))
        report=e.result()
        self.assertEqual(report['status'],'limited')
        self.assertEqual(report['plan'][0]['prediction'],list(prediction))
        self.assertEqual(tuple(report['comparisons'][0]['effects'][k]['predicted']
                               for k in OUTPUTS),prediction)
        self.assertIsNone(e.next())

    def test_controlled_pairs_are_counterbalanced(self):
        record=self.simulate()
        self.assertEqual(record['status'],'complete')
        self.assertFalse(record['command_ready'])
        self.assertEqual(set(x['cell'] for x in record['log']),set(range(8)))
        for p in record['plan']:
            a,b=p['base'],p['other']
            self.assertEqual(a^b,1<<FACTORS.index(p['factor']))
            pairs=list(zip(p['order'][::2],p['order'][1::2]))
            self.assertEqual(pairs.count((a,b)),2)
            self.assertEqual(pairs.count((b,a)),2)

    def test_no_blind_step_or_unrelated_feedback(self):
        e=Experiment(self.st,2)
        e.next()
        with self.assertRaisesRegex(ValueError,'feedback required'):
            e.next()
        for bad in (dict(track='other'),dict(session='other'),dict(sequence=2),
                    dict(restored_width_m=math.nan),dict(shift_m=.01),dict(margin_m=0.)):
            e=Experiment(self.st,2)
            f=Cell(self.st,self.points,Insert.draw(3),15)
            with self.assertRaises(ValueError):
                e.observe(replace(f.sample(e.next()),**bad))
            self.assertEqual(e.result()['status'],'stopped')
            self.assertFalse(e.result()['comparisons'])
            with self.assertRaises(ValueError):
                e.next()

    def test_faults_do_not_produce_evidence(self):
        for fault in ('camera','permanent','coupled'):
            with self.assertRaises(ValueError):
                self.simulate(fault=fault)
        record=self.simulate(fault='changing')
        for q in record['comparisons']:
            if q['factor']=='normal_n':
                self.assertEqual(q['effects']['compression_mm']['status'],'inconclusive')

    def test_null_effect_costs_and_interactions(self):
        null=self.simulate(fault='null')
        for q in null['comparisons']:
            for e in q['effects'].values():
                self.assertEqual(e['status'],'below_resolution')
        self.assertFalse(null['interactions'])
        active=self.simulate(material=Insert.draw(0))
        self.assertTrue(active['interactions'])
        self.assertNotEqual(null['plan'],active['plan'])
        self.assertLessEqual(len(active['log']),64)
        self.assertTrue(any(x['modifier']=='shear_n' and x['outcome']=='shift_mm'
                            for x in active['interactions']))

    def test_passive_association_is_not_credited(self):
        # Во внешнем потоке свет всегда повышался вместе с нагрузкой.
        plant=Cell(self.st,self.points,Insert.draw(3),906)
        passive={.2:[],.8:[]}
        for seq,cell in enumerate((0,5)*6,1):
            q=plant.sample(Request(self.st.session,self.st.track,seq,cell))
            passive[q.light].append(1000*(q.initial_width_m-q.loaded_width_m))
        self.assertGreater(mean(passive[.8])-mean(passive[.2]),.1)
        record=self.simulate()
        for q in record['comparisons']:
            if q['factor']=='light':
                self.assertEqual(q['effects']['compression_mm']['status'],'below_resolution')
            if q['factor']=='normal_n':
                self.assertEqual(q['effects']['compression_mm']['status'],'increase')

    def test_unknown_mechanism_every_single_trigger(self):
        for trigger in range(8):
            w=self.st.geometry[0]
            e=Experiment(self.st,41)
            while True:
                q=e.next()
                if q is None:break
                e.observe(Measurement(q.session,q.track,q.sequence,*settings(q.cell),
                            w,w-.0001,w-.0001,.000075 if q.cell==trigger else 0.,w,self.st.margin_m))
            detected=set()
            for row in e.result()['comparisons']:
                if row['effects']['shift_mm']['status'] in ('increase','decrease'):
                    detected.add(row['factor'])
            self.assertEqual(detected,set(FACTORS))

    def test_history_is_not_a_substitute_for_measuring(self):
        with tempfile.TemporaryDirectory() as work:
            data=self.simulate()
            Experiments(work).save(data)
            db=Experiments(work)
            self.assertEqual(db.lookup()[0],data)
            with self.assertRaises(sqlite3.IntegrityError):
                db.save(data)
            new=replace(self.st,session='next',track='other')
            material=Insert.draw(3)
            replaced=replace(material,friction=1.48)
            next_run=self.simulate(station=new,material=replaced,history=db)
            self.assertTrue(next_run['hints'])
            self.assertTrue(next_run['plan'][0]['why']['prior'])
            self.assertFalse(any(q['why']['prior'] for q in next_run['plan'][1:]))
            self.assertEqual(min(q['after'] for q in next_run['rechecks']
                                 if q['verdict']=='changed'),8)
            unrelated=scan('new','third',list(anonymous_cloud(85)))
            self.assertEqual(db.suggest(unrelated),((),()))

    def test_replay_recomputes_order_and_results(self):
        data=self.simulate()
        self.assertEqual(replay(data),data)
        for kind in ('order','reading','summary'):
            edited=copy.deepcopy(data)
            if kind=='order':
                edited['log'][0]['cell']^=1
            if kind=='reading':
                edited['log'][0]['reading']['sequence']=5
            if kind=='summary':
                edited['comparisons'][0]['effects']['compression_mm']['status']='invented'
            with self.assertRaises(ValueError):
                replay(edited)

    def test_limited_history_not_reused(self):
        with tempfile.TemporaryDirectory() as work:
            db=Experiments(work)
            partial=self.simulate(budget=12)
            self.assertEqual(len(partial['log']),8)
            db.save(partial)
            self.assertEqual(db.suggest(self.st),((),()))
            with self.assertRaises(ValueError):
                db.save(Experiment(self.st,3).result())


if __name__=='__main__':
    unittest.main()
