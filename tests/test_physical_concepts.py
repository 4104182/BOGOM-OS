# SPDX-License-Identifier: AGPL-3.0-only
"""Формирование понятий, перенос на новые тела и воспроизведение проверок."""
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import copy
import json
import sqlite3
import sys
import tempfile
import unittest

root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/'BOGOM-INTELLIGENCE'),str(root/'BOGOM-CONNECTORS/ROS2')]
from intelligence import Intelligence
from concept_memory import Library,verify
from physical_concepts import Concepts
from contact_transfer import BODIES,observation
from experiment_fixture import Gripper,Cell,Insert,anonymous_cloud,scan
from experiment_memory import Experiments
from transfer_lab import virtual_sources


def scene(seed=35000,body='hand',fault=None,model=None):
    points=list(anonymous_cloud(seed))
    st=scan('s'+str(seed),'blind',points)
    trial=Intelligence.transfer(st,body,seed,model or Concepts())
    return trial,Gripper(st,points,Insert.draw(seed+401),seed+501,body,fault)


def complete(trial,plant):
    while (request:=trial.next()) is not None:
        trial.observe(plant.sample(request))
    return trial.result()


class TransferTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources=list(virtual_sources())
        cls.model=Concepts(cls.sources)

    def test_group_discovery_is_not_a_label_table(self):
        fixed=[dict(q,y=(.12,.025)) for q in self.sources]
        self.assertFalse(Concepts(fixed).rules)
        # Неожиданное направление и порог на другом канале.
        for feature,cut in [(0,.14),(3,.04)]:
            data=[dict(q,y=(.5 if q['x'][feature]<cut else -.3,.025)) for q in fixed]
            rules=[q for q in Concepts(data).rules if q['status']=='validated']
            self.assertTrue(rules)
            self.assertTrue(all(q['path'][0][0]==feature for q in rules))
            self.assertTrue(all(abs(q['path'][0][1]-cut)<.015 for q in rules))
            self.assertTrue(all(q['validation']>=3 and q['mae']<q['baseline_mae'] for q in rules))

    def test_repetitions_do_not_inflate_evidence(self):
        q=self.sources[0]
        self.assertEqual(Concepts([q]*40).counts['objects'],1)
        self.assertEqual(Concepts([q,dict(q,y=(2.7,.1))]).counts['objects'],0)
        self.assertTrue(all(p['status']=='known_geometry' for p in self.model.predict(q['x'],q['key'])))
        self.assertFalse(Concepts(self.sources[:12]).rules)

    def test_known_shape_new_body_excludes_target(self):
        old=self.sources[0]
        expected=Concepts(self.sources[1:]).predict(old['x'],old['key'],'hand')
        actual=self.model.predict(old['x'],old['key'],'hand')
        self.assertEqual(actual,[dict(p,excluded_geometry=True) for p in expected])
        self.assertTrue(all(p['status']=='known_geometry' for p in
                            self.model.predict(old['x'],old['key'],'parallel')))

    def test_failed_checks_block_only_affected_body(self):
        from physical_concepts import digest
        items=[]
        for q in self.sources:
            held=int(digest(q['key'])[:8],16)%3==0
            harm=held and q['x'][0] < .14 and sum(z['body']=='hand' for z in items)<3
            value=.45 if q['x'][0] < .14 else -.45
            items.append(dict(q,body='hand' if harm else 'parallel',y=(value+.12*harm,.025)))
        model=Concepts(items)
        x=next(q['x'] for q in items if q['body']=='hand')
        self.assertEqual(model.predict(x,'unseen','hand')[0]['status'],'unreliable_body')
        self.assertEqual(model.predict(x,'unseen','tendon')[0]['status'],'hypothesis')

        duplicates=[dict(q,body='parallel') for q in items if q['body']=='hand']
        for batch in (items+duplicates,duplicates+items):
            observed=Concepts(batch)
            self.assertEqual(observed.counts,model.counts)
            self.assertEqual(observed.predict(x,'unseen','hand')[0]['status'],'unreliable_body')
            self.assertEqual(observed.predict(x,'unseen','tendon')[0]['status'],'hypothesis')

    def test_no_extrapolation(self):
        self.assertFalse(any(q['status']=='hypothesis' for q in self.model.predict((100.,)*6,'new')))

    def test_forecast_precedes_contact(self):
        trial,plant=scene(model=self.model)
        for i in range(8):
            request=trial.next()
            self.assertIn(request.cell,(0,2))
            self.assertIsNone(trial.prediction)
            trial.observe(plant.sample(request))
        forecast=copy.deepcopy(trial.prediction)
        self.assertTrue(forecast)
        with self.assertRaises(ValueError):
            trial.result()
        result=complete(trial,plant)
        self.assertEqual(forecast,result['prediction'])
        self.assertFalse(result['command_ready'])
        self.assertEqual(verify(result,self.model),observation(trial.station,trial.log,trial.body))

    def test_zero_target_training(self):
        self.assertEqual(self.model.bodies,['parallel'])
        for body in ('hand','tendon'):
            records=[complete(*scene(i,body,model=self.model)) for i in range(22000,22012)]
            self.assertTrue(all(len(r['packets'][0]['effort'])==len(BODIES[body].shares) for r in records))
            successes=[p for r in records for p,c in zip(r['prediction'],r['checks']) if c['status']=='consistent']
            self.assertGreater(len(successes),6)
            self.assertTrue(all(p['origins']==['parallel'] for p in successes))

    def test_rejects_changed_response(self):
        changed=0
        for i in range(23000,23016):
            try:
                result=complete(*scene(i,'hand','surface',self.model))
            except ValueError as ex:
                self.assertEqual(str(ex),'unstable contact')
                continue
            changed+=sum(c['status']=='contradicted' for c in result['checks'])
        self.assertGreater(changed,5)

    def test_invalid_packet_latches_stop(self):
        for fault in ('encoder','finger','camera','coupled','permanent','changing'):
            trial,plant=scene(fault=fault)
            with self.assertRaises(ValueError):
                complete(trial,plant)
            with self.assertRaises(ValueError):
                trial.next()
        for change in (dict(body='tendon'),dict(calibration='unknown'),dict(encoder=float('nan')),
                       dict(effort=[.02,.02,.01,.01])):
            trial,plant=scene()
            with self.assertRaises(ValueError):
                trial.observe(replace(plant.sample(trial.next()),**change))
        with self.assertRaises(ValueError):
            scene(body='physical')

    def test_replay_rejects_changed_evidence(self):
        good=complete(*scene(model=self.model))
        for key in ('checks','packets','prediction'):
            bad=copy.deepcopy(good)
            bad[key][0][{'checks':'observed','packets':'encoder','prediction':'status'}[key]]=999
            with self.assertRaises(ValueError):
                verify(bad,self.model)

    def test_persistent_replay_atomicity_and_conflicts(self):
        with tempfile.TemporaryDirectory() as folder:
            book=Library(folder)
            other=Library(folder)
            batch=[complete(*scene(i,'parallel')) for i in range(80)]
            book.add(batch)
            self.assertTrue(book.model.rules)
            with self.assertRaises(ValueError):
                other.add(batch[:1])
            target=complete(*scene(model=book.model))
            with self.assertRaises(sqlite3.IntegrityError):
                book.add([target,target])
            self.assertEqual(len(Library(folder).samples),80)
            book.add([target])
            fresh=Library(folder)
            self.assertEqual(fresh.model.summary(),book.model.summary())
            self.assertEqual(fresh.last,json.loads(json.dumps(target)))
            with closing(book.connect()) as db,db:
                db.execute("UPDATE trials SET evidence='{}' WHERE id=2")
            with self.assertRaises(ValueError):
                Library(folder)

    def test_prior_experiments_join_without_writing_old_records(self):
        with tempfile.TemporaryDirectory() as folder:
            book=Library(folder)
            book.add([complete(*scene())])
            db=Experiments(folder)
            points=list(anonymous_cloud(7263))
            for idx in range(2):
                st=scan('legacy'+str(idx),'unseen',points)
                plant=Cell(st,points,Insert.draw(3),idx)
                report=complete(Intelligence.experiment(st,idx),plant)
                db.save(report)
            before=db.lookup()
            self.assertEqual(Library(folder).model.counts['objects'],2)
            self.assertEqual(before,db.lookup())

    def test_explanation_intersects_ranges_and_preserves_signed_changes(self):
        from concept_dialogue import limits
        rule=dict(limits=[(1,-.004,.012),(3,.044,.14),(5,-.05,.08)],
                  path=[(1,.001,True),(3,.047,False)])
        self.assertEqual(list(limits(rule)),[(1,0.,.001),(3,.047,.14),(5,-.05,.08)])

    def test_explicit_intent_only(self):
        from concept_dialogue import respond
        with tempfile.TemporaryDirectory() as folder:
            brain=Intelligence.__new__(Intelligence)
            brain.folder=Path(folder)
            brain.enabled=False
            cmd='перенеси опыт на кисть'
            self.assertIn('приостановлено',respond(brain,cmd,cmd))
            self.assertIsNone(respond(brain,'«'+cmd+'»',cmd))
            self.assertIn('команду',respond(brain,cmd+'?',cmd))
            self.assertFalse(list(Path(folder).iterdir()))


if __name__=='__main__':
    unittest.main()
