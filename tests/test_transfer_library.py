# SPDX-License-Identifier: AGPL-3.0-only
from copy import deepcopy
from contextlib import closing
from pathlib import Path
import random
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'BOGOM-INTELLIGENCE'))
from intelligence import Intelligence
from transfer_bench import advance,calibrator,demo,examples,mechanics,objective,trace,witnesses
from transfer_dialogue import summary
from transfer_library import Transfer
from portable_policy import calibrate,grade,predict


class TestPortability(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.lib=Intelligence.transferable_skills(self.root)
        self.task=objective('reach')
        self.body=calibrator('hand')
        self.x={'target_x':-.48,'target_y':.82}

    def train(self,body='hand',source=None,offset=0):
        b=calibrator(body)
        trial=self.lib.propose(self.task,b,examples('reach',body,100+offset,18),source)
        return self.lib.verify(trial['id'],b,examples('reach',body,200+offset,24),witnesses(body))

    def test_learn_transfer_and_restart(self):
        for i in range(18):
            self.assertTrue(advance(Transfer(self.root)))
        self.assertFalse(advance(self.lib))
        events=self.lib.audit()
        self.assertEqual(len(events),18)
        self.assertTrue(all(not r['command_ready'] and r['same_cause'] is None for r in events))
        self.assertIn('9 из 9',summary(events))
        self.assertEqual(sum(r.get('method')=='transfer' for r in events),6)
        for e in events[1::2]:
            b=e['mapping']['name']
            k=e['task']['name']
            test=grade(e['task'],e['mapping'],e['program'],examples(k,b,783410,96))
            self.assertEqual(test['wrong'],0)
            if e['source']:
                self.assertEqual(e['program'],events[e['source']-1]['program'])
                self.assertNotEqual(e['mapping']['traces'].keys(),
                                    events[e['source']-1]['mapping']['traces'].keys())

    def test_new_task_outside_fixture(self):
        # Клиент знает только цены и наблюдения. Новых операций или названий в ядре нет.
        t=dict(name='storage',revision='trial-1',inputs=['backlog','price'],
               effects=['saved','power'],tolerance=.00001)
        rng=random.Random(9003)
        source=None
        for label in ('unit1','unit2'):
            options={str(i):[rng.random(),rng.random()] for i in range(8)}
            readings={}
            for code,(s,p) in options.items():
                values={'saved':s,'power':p}
                readings[code]=[dict(source=k,causes=[k],mid=values,end=values)
                                for k in ('meter','independent')]
            body=dict(name=label,revision='r1',noise=.001,
                      actions={k:[v,v] for k,v in readings.items()})
            def lessons(n):
                result=[]
                for _ in range(n):
                    a,b=rng.random(),rng.random()
                    result.append(dict(context=dict(backlog=a,price=b),
                                       scores={k:a*s-p*b for k,(s,p) in options.items()}))
                return result
            trial=self.lib.propose(t,body,lessons(24 if not source else 4),source)
            event=self.lib.verify(trial['id'],body,lessons(32),readings)
            self.assertEqual(event['stage'],'accepted')
            if source:
                self.assertEqual(event['method'],'transfer')
            for r in lessons(50):
                p=self.lib.forecast(t,body,r['context'])
                self.assertEqual(p['choice'],max(r['scores'],key=r['scores'].get))
            source=event['id']

    def test_frozen_model_and_no_leaks(self):
        advance(self.lib)
        self.assertIsNone(self.lib.forecast(self.task,self.body,self.x)['choice'])
        frozen=self.lib.audit()[0]
        rows=examples('reach','hand',2504100,16)
        with self.assertRaises(ValueError):
            self.lib.verify(1,self.body,rows,witnesses('hand'))
        self.assertEqual(self.lib.audit(),[frozen])
        advance(self.lib)
        self.assertEqual(self.lib.audit()[1]['program'],frozen['local'])
        with self.assertRaises(ValueError):
            self.lib.verify(1,self.body,examples('reach','hand',9200,12),witnesses('hand'))

    def test_duplicate_lesson_and_renamed_units(self):
        rows=examples('reach','hand',421,16)
        rows[1]['context']=rows[0]['context']
        with self.assertRaises(ValueError):
            self.lib.propose(self.task,self.body,rows)
        e=self.train()
        other=dict(self.task,revision='centimeters')
        self.assertIsNone(self.lib.forecast(other,self.body,self.x)['choice'])
        with self.assertRaises(ValueError):
            self.lib.propose(other,calibrator('avatar'),examples('reach','avatar',4,8),e['id'])

    def test_shared_source_conflicting_reading_and_drift(self):
        for mode in ('shared','conflict','drift'):
            b=calibrator('rover')
            f=b['actions']['wheels1'][0]
            if mode=='shared':
                f[0]['causes']=f[1]['causes']
            else:
                f[0]['end']['dx']+=.3
                if mode=='drift':
                    f[1]['end']['dx']+=.3
            with self.assertRaises(ValueError):
                calibrate(self.task,b)

    def test_mid_action_shift_is_local_and_reversible(self):
        first=self.train()
        b=calibrator('rover')
        v=self.train('rover',first['id'],1000)
        chosen=self.lib.forecast(self.task,b,self.x)
        k=chosen['choice']
        f=witnesses('rover')[k]
        for sensor in f:
            sensor['mid']['dx']+=.13
        blocked=self.lib.observe(v['id'],self.x,k,f)
        self.assertEqual(blocked['stage'],'blocked')
        self.assertEqual(Transfer(self.root).forecast(self.task,b,self.x)['status'],'unverified')
        self.assertEqual(self.lib.forecast(self.task,self.body,self.x)['version'],first['id'])
        self.assertEqual(self.train('rover',first['id'],2000)['stage'],'accepted')
        self.assertEqual(len(self.lib.audit()),7)

    def test_false_return_then_real_return(self):
        first=self.train()
        changed=calibrator('hand')
        changed['revision']='changed'
        trial=self.lib.propose(self.task,changed,examples('reach','hand',44,16))
        self.assertIsNone(self.lib.forecast(self.task,self.body,self.x)['choice'])
        f=witnesses('hand')
        f['joint0'][1]['end']['dx']+=.16
        check=self.lib.verify(trial['id'],changed,examples('reach','hand',551,16),f)
        self.assertEqual(check['stage'],'blocked')
        self.assertEqual(self.lib.forecast(self.task,self.body,self.x)['status'],'unverified')
        last=self.train(offset=500)
        self.assertEqual(last['stage'],'accepted')
        self.assertEqual(first,self.lib.audit()[1])

    def test_tied_prediction_and_counterexample(self):
        e=self.train()
        p=self.lib.forecast(self.task,self.body,self.x)
        k=p['choice']
        scores={c:float(c!=k) for c in mechanics('hand')}
        out=self.lib.observe(e['id'],self.x,k,witnesses('hand')[k],scores)
        self.assertEqual(out['reason'],'contradicted')
        self.assertIsNone(self.lib.forecast(self.task,self.body,self.x)['choice'])
        m=deepcopy(e['mapping'])
        m['traces']={c:m['traces'][k] for c in m['traces']}
        self.assertIsNone(predict(self.task,m,e['program'],self.x)['choice'])

    def test_indistinguishable_or_invalid_data(self):
        for value in (float('nan'),True,0.):
            rows=examples('reach','hand',9,16)
            for row in rows:
                row['scores']=dict.fromkeys(row['scores'],value)
            with self.assertRaises(ValueError):
                self.lib.propose(self.task,self.body,rows)
        self.assertEqual(self.lib.audit(),[])

    def test_old_policy_survives_bad_challenger(self):
        first=self.train()
        rows=examples('reach','hand',654,16)
        for r in rows:
            r['scores']={k:-v for k,v in r['scores'].items()}
        trial=self.lib.propose(self.task,self.body,rows)
        e=self.lib.verify(trial['id'],self.body,examples('reach','hand',344,16),witnesses('hand'))
        self.assertEqual(e['stage'],'rejected')
        self.assertEqual(self.lib.forecast(self.task,self.body,self.x)['version'],first['id'])

    def test_no_unverified_transfer_after_withdrawal(self):
        v=self.train()
        b=calibrator('rover')
        evt=self.lib.propose(self.task,b,examples('reach','rover',490,6),v['id'])
        self.lib.withdraw(v['id'])
        with self.assertRaises(ValueError):
            self.lib.verify(evt['id'],b,examples('reach','rover',800,24),witnesses('rover'))
        self.assertIsNone(self.lib.forecast(self.task,b,self.x)['choice'])

    def test_pause_between_work_and_commit(self):
        self.assertFalse(advance(self.lib,lambda:False))
        trial=self.lib.propose(self.task,self.body,examples('reach','hand',9,8),allowed=lambda:False)
        self.assertIsNone(trial)
        self.assertEqual(self.lib.audit(),[])

    def test_profiles_and_history_integrity(self):
        self.train()
        with tempfile.TemporaryDirectory() as separate:
            self.assertFalse(Transfer(separate).audit())
        outcome=demo(self.lib,'reach','hand',self.x)
        self.assertTrue(outcome['correct'] and outcome['confirmed'])
        with closing(self.lib.connect()) as db,db:
            db.execute("UPDATE transfers SET input='{}' WHERE id=1")
        with self.assertRaises(ValueError):
            self.lib.forecast(self.task,self.body,self.x)


if __name__=='__main__':
    unittest.main()
