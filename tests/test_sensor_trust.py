# SPDX-License-Identifier: AGPL-3.0-only
from pathlib import Path
from copy import deepcopy
from contextlib import closing
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'BOGOM-INTELLIGENCE'))
from transfer_library import Transfer
from transfer_bench import advance,calibrator,mechanics,objective,trace
from sensor_trust import assess,inspect,priority,read_trace
from sensor_bench import BANK,advance as sweep,instrument,readout
from transfer_dialogue import summary
from intelligence import Intelligence


class SensorTrust(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.lib=Transfer(self.root)
        for _ in range(4):
            advance(self.lib)
        self.t=objective('reach')
        self.b=calibrator('rover')
        self.x=dict(target_x=.45,target_y=-.7)
        self.p=self.lib.forecast(self.t,self.b,self.x)
        self.key=self.p['choice']
        self.value=mechanics('rover')[self.key]
        self.raw=trace(self.value)
        self.true=instrument(self.value)
        self.false=instrument(tuple(-x for x in self.value))
        self.v=self.p['version']
        self.args=(self.v,self.x,self.key)
        self.expected=self.lib.history()[0][-1]['mapping']['traces'][self.key]

    def read(self,sample,reader=None,raw=None,bank=None,**kwargs):
        return self.lib.inspect(*self.args,raw or self.raw,sample,bank or BANK,reader or self.true,**kwargs)

    def test_equal_wrong_readings_without_reference(self):
        result=self.lib.observe(*self.args,self.raw)
        self.assertEqual(result['stage'],'pending')
        self.assertEqual(result['trust']['status'],'missing')
        self.assertIsNone(self.lib.reliability(self.v)['local']['recent'])
        self.assertFalse(result['command_ready'])

    def test_hidden_double_failure(self):
        result=self.read('trial',self.false)
        self.assertTrue(result['trust']['common_discrepancy'])
        self.assertEqual(result['trust']['expected'],'conflict')
        self.assertEqual(result['stage'],'blocked')
        self.assertIsNone(self.lib.forecast(self.t,self.b,self.x)['choice'])
        self.assertEqual(self.lib.forecast(self.t,calibrator('hand'),self.x)['status'],'forecast')
        self.assertEqual(Transfer(self.root).audit()[-1],result)

    def test_mechanics_vs_sensor_failure(self):
        inverted=tuple(-x for x in self.value)
        result=self.read('swap',self.false,trace(inverted))
        self.assertEqual(result['stage'],'blocked')
        self.assertTrue(all(v=='supported' for v in result['trust']['sensors'].values()))
        self.assertFalse(result['trust']['common_discrepancy'])
        self.assertIsNone(result['same_cause'])

    def test_single_drift_and_preference(self):
        self.raw[1]['mid']['dx']+=.11
        result=self.read('drift')
        self.assertEqual(result['stage'],'confirmed')
        self.assertEqual(result['trust']['preferred'],'local')
        self.assertEqual(result['trust']['sensors']['external'],'conflict')
        second=self.read('normal',raw=trace(self.value))
        self.assertEqual(second['trust']['preferred'],'local')
        self.assertLess(self.lib.reliability(self.v)['external']['recent'],.5+1/6)

    def test_active_budget_and_compromised_reference(self):
        log=[]
        def sample(channel,token):
            log.append(channel)
            return (self.false if channel=='beacons' else self.true)(channel,token)
        a=self.read('no',sample,budget=4)
        self.assertEqual((a['stage'],log),('pending',[]))
        b=self.read('partial',sample,budget=5)
        self.assertEqual((b['trust']['status'],b['spent']),('ambiguous',5))
        c=self.read('complete',sample)
        self.assertEqual((c['stage'],c['spent']),('pending',9))
        self.assertEqual(c['trust']['status'],'disputed')
        self.assertIsNone(c['trust']['preferred'])
        self.assertEqual(log,['beacons','optical','beacons','optical','scale'])
        self.assertEqual(self.read('early')['spent'],9)

    def test_agreement_must_survive_another_independent_check(self):
        budget=self.read('pair',budget=5)
        self.assertEqual(budget['stage'],'pending')
        self.assertEqual(budget['trust']['status'],'needs_check')
        result=self.read('two-copies',lambda c,t:(self.false if c=='scale' else self.true)(c,t))
        self.assertEqual(result['trust']['status'],'disputed')
        self.assertEqual(result['stage'],'pending')
        self.assertIsNone(result['trust']['preferred'])
        self.assertIsNone(self.lib.reliability(self.v)['external']['recent'])
        self.assertEqual(self.read('third')['stage'],'confirmed')

    def test_physical_contradiction_outside_model(self):
        def read(k,t):
            return readout(k,t,[float(['beacons','optical','scale'].index(k))]*4)
        r=self.read('conflict',read)
        self.assertEqual(r['trust']['status'],'inconsistent')
        self.assertIsNone(r['trust']['preferred'])
        self.assertEqual(r['stage'],'pending')

    def test_time_and_object_binding(self):
        result=self.read('now',lambda k,t:self.true(k,'old'))
        self.assertEqual(result['stage'],'pending')
        self.assertEqual(set(result['trust']['excluded'].values()),{'other_sample'})
        old=deepcopy(self.raw)
        old[0]['mid']['dy']+=.3
        with self.assertRaises(ValueError):
            self.read('now',raw=old)
        self.assertEqual(len(self.lib.audit()),5)

    def test_common_calibration_and_copies(self):
        shared=[dict(r,causes=['shared']) for r in BANK]
        self.assertEqual(priority(shared,set(),20),[])
        overlap=[dict(r,causes=['world']) for r in BANK]
        self.assertEqual(self.read('overlap',bank=overlap)['stage'],'pending')
        dup=self.raw+[self.raw[0]]*10
        result=self.read('copies',raw=dup)
        self.assertEqual(len(result['trust']['sensors']),2)
        self.assertEqual(self.lib.reliability(self.v)['local']['checked'],1)
        dup[-1]=deepcopy(dup[0])
        dup[-1]['end']['dx']+=.04
        with self.assertRaises(ValueError):
            self.read('different',raw=dup)

    def test_indistinguishable_and_broken_assumption(self):
        rows=[self.true(r['source'],'same') for r in BANK]
        for r in rows[:2]:
            r['causes']=['same cause']
        rows[2]=self.false('scale','same')
        decision=assess(self.expected,self.t['effects'],self.raw,'same',rows,.0001)
        self.assertEqual(decision['status'],'ambiguous')
        self.assertEqual(decision['expected'],'unknown')
        # Без объявления общей причины два одинаково испорченных ориентира неотличимы от исправных.
        self.assertEqual(self.read('double',self.true)['trust']['expected'],'supported')

    def test_delayed_revision_retraction_restart(self):
        a=self.read('missing',budget=0)
        self.read('later')
        changed=Transfer(self.root).revise(a['id'],BANK,self.true)
        baseline=self.lib.reliability(self.v)
        self.assertEqual(baseline['local']['checked'],2)
        with self.assertRaises(ValueError):
            self.lib.revise(a['id'],BANK,self.true)
        with self.assertRaises(ValueError):
            self.lib.revise(changed['id'],BANK,self.true)
        revoked=self.lib.revise(changed['id'],[],None,budget=0)
        self.assertEqual(self.lib.reliability(self.v)['local']['checked'],1)
        self.lib.revise(revoked['id'],BANK,self.true)
        self.assertEqual(Transfer(self.root).reliability(self.v),baseline)
        self.assertEqual(self.lib.audit()[4],a)

    def test_joint_errors_learned_per_context(self):
        self.read('normal')
        for i in range(4):
            failed=trace(tuple(-x for x in self.value))
            self.read(str(i),raw=failed)
        self.assertEqual(self.lib.correlated_errors(self.v)[0]['joint'],4)
        self.assertEqual(self.lib.correlated_errors(2),[])
        self.assertEqual(self.lib.reliability(2),{})
        self.assertTrue(all(not r['command_ready'] for r in self.lib.audit()))

    def test_bad_values_and_source_swap(self):
        raw=deepcopy(self.raw)
        raw[0]['mid']['dx']=float('nan')
        with self.assertRaises(ValueError):
            self.read('bad',raw=raw)
        with self.assertRaises(ValueError):
            self.read('bad',lambda c,t:self.true('scale',t))
        self.assertEqual(len(self.lib.audit()),4)

    def test_review_cannot_block_retrained_profile(self):
        a=self.read('ok')
        self.lib.withdraw(self.v)
        rev=self.lib.revise(a['id'],BANK,self.false)
        self.assertEqual(rev['stage'],'reviewed')
        self.assertEqual(rev['reviewed_stage'],'blocked')
        self.assertIsNone(self.lib.forecast(self.t,self.b,self.x)['choice'])

    def test_background_only_once(self):
        while advance(self.lib):
            pass
        self.assertFalse(sweep(self.lib,lambda:False))
        for _ in range(9):
            self.assertTrue(sweep(Transfer(self.root)))
        self.assertFalse(sweep(self.lib))
        state=self.lib.audit()
        self.assertEqual(len(state),27)
        self.assertIn('9 из 9',summary(state))
        self.assertTrue(all(e['stage']=='confirmed' and e['spent']==9 for e in state[18:]))
        self.assertTrue(all(not e['command_ready'] for e in state))

    def test_edited_event_rejected(self):
        self.read('verified')
        with closing(self.lib.connect()) as db,db:
            db.execute("UPDATE transfers SET input='{}' WHERE id=5")
        with self.assertRaises(ValueError):
            self.lib.audit()


if __name__=='__main__':
    unittest.main()
