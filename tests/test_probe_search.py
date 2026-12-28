# SPDX-License-Identifier: AGPL-3.0-only
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'BOGOM-INTELLIGENCE'))
from plan_evidence import digest
from probe_bench import archive,advance,capture,frame
from probe_search import compile_bank,inverse
from sensor_bench import BANK,instrument
from sensor_trust import ticket
from transfer_bench import advance as train,calibrator,mechanics,objective,trace
from transfer_library import Transfer


class ProbeSearch(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.lib=Transfer(self.root)
        for _ in range(4):
            train(self.lib)
        self.body='rover'
        self.task=objective('reach')
        self.b=calibrator(self.body)
        self.x=dict(target_x=.45,target_y=-.7)
        p=self.lib.forecast(self.task,self.b,self.x)
        self.v=p['version']
        self.k=p['choice']
        self.e=mechanics(self.body)[self.k]
        self.bad=tuple(-x for x in self.e)
        self.args=(self.v,self.x,self.k)
        self.raw=trace(self.e)
        self.reader=instrument(self.e)

    def calibrate(self,a=None):
        return self.lib.learn_probes(self.v,a or archive(self.body))

    def snap(self,sample='case',effect=None):
        return frame(self.body,self.v,self.k,self.x,sample,effect or self.e)

    def verify(self,snap=None,sample='case',**kw):
        return self.lib.investigate(*self.args,self.raw,sample,BANK,self.reader,snapshot=snap,**kw)

    def test_find_combinations_and_unseen_controls(self):
        for body in ('hand','rover','avatar'):
            binding=digest(calibrator(body))
            def synth(a):
                return compile_bank(a,binding,self.task['effects'],.0001)
            self.assertFalse(synth(archive(body,depth=2))['recipes'])
            found=synth(archive(body))
            self.assertEqual(len(found['recipes']),3)
            self.assertEqual(found['examined'],117)
            self.assertGreater(found['preparation'],0)
            for r in found['recipes']:
                self.assertEqual(max(len(p['word']) for p in r['parts']),3)
            a=archive(body)
            for d in a['devices']:
                for row in d['data']:
                    row[-1][0]+=.001
            self.assertFalse(synth(a)['recipes'])
        self.assertIsNone(inverse([[1.,0.],[1.,.00001]]))

    def test_no_independent_view(self):
        r=self.verify(self.snap())
        self.assertEqual(r['initial']['stage'],'confirmed')
        self.assertEqual((r['stage'],r['reason']),('pending','no_calibration'))
        self.calibrate()
        r=self.lib.inspect(*self.args,self.raw,'ordinary',BANK,self.reader)
        self.assertEqual((r['stage'],r['reason']),('pending','no_snapshot'))
        self.assertIsNone(self.lib.reliability(self.v)['local']['recent'])

    def test_all_old_references_wrong(self):
        self.calibrate()
        r=self.verify(self.snap(effect=self.bad))
        self.assertEqual((r['initial']['stage'],r['stage']),('confirmed','blocked'))
        self.assertTrue(r['trust']['common_discrepancy'])
        self.assertFalse(r['command_ready'])
        self.assertIsNone(r['same_cause'])
        self.assertIsNone(self.lib.forecast(self.task,self.b,self.x)['choice'])
        self.assertEqual(self.lib.forecast(self.task,calibrator('hand'),self.x)['status'],'forecast')
        self.assertEqual(Transfer(self.root).audit()[-1],r)

    def test_mid_step_error_only(self):
        self.calibrate()
        token=ticket(self.v,digest(self.b),self.k,self.x,'case')
        a,b=self.e
        r=self.verify(capture(self.body,token,[.4*a+.02,.6*b,a,b]))
        self.assertEqual(r['stage'],'blocked')

    def test_failed_ordinary_sources(self):
        self.calibrate()
        broken=trace(self.bad)
        r=self.lib.investigate(*self.args,broken,'case',[],None,snapshot=self.snap(),budget=0)
        self.assertEqual((r['stage'],r['initial']['stage']),('confirmed','blocked'))
        self.assertIsNone(r['trust']['preferred'])
        self.assertTrue(r['trust']['common_discrepancy'])
        self.assertEqual(r['spent'],192)

    def spare(self):
        data=archive(self.body)
        data['devices'].append(dict(deepcopy(data['devices'][0]),source='reserve',causes=['extra'],cost=2))
        return data

    def spare_read(self,plan):
        original=plan['source']
        query=dict(plan,source='plate' if original=='reserve' else original)
        return dict(self.snap()(query),source=original)

    def test_cost_and_fallback(self):
        self.calibrate(self.spare())
        reads=[]
        def measured(plan):
            reads.append(plan['source'])
            self.assertEqual(set(plan),{'source','words'})
            return None if len(reads)==1 else self.spare_read(plan)
        r=self.verify(measured,'cheap',extra=191)
        self.assertEqual((r['stage'],r['reason'],reads),('pending','budget',[]))
        r=self.verify(measured,extra=288)
        self.assertEqual((r['stage'],r['probe']['spent'],len(set(reads))),('confirmed',288,4))
        self.assertEqual(Transfer(self.root).audit()[-1],r)
        self.assertEqual(len(reads),4)

    def test_duplicate_and_pause(self):
        self.calibrate()
        called=[]
        def read(plan):
            called.append(plan)
            return self.snap()(plan)
        before=self.lib.history()[1]
        self.assertIsNone(self.verify(read,allowed=lambda:not called))
        self.assertEqual(self.lib.history()[1],before)
        self.verify(read)
        with self.assertRaises(ValueError):
            self.verify(read)
        self.assertEqual(len(called),4)

    def test_mixed_and_late_record(self):
        self.calibrate()
        r=self.verify(self.snap('another'))
        self.assertEqual(r['reason'],'wrong_capture')
        def late(plan):
            packet=self.snap('late')(plan)
            packet['series'][-1]['ticket']='other'
            return packet
        self.assertEqual(self.verify(late,'late')['reason'],'changed_capture')
        self.assertEqual(self.lib.reliability(self.v)['external']['checked'],0)

    def test_late_common_swap_with_valid_tags_remains_a_limit(self):
        self.calibrate()
        # Два возможных мира дают одну и ту же запись, включая опоры.
        copies=self.snap()
        # Все ответы относятся к подменённой копии и несут прежнюю метку.
        r=self.verify(copies)
        self.assertNotEqual(self.bad,self.e)
        self.assertEqual(r['stage'],'confirmed')
        self.assertFalse(self.lib.audit()[-1]['command_ready'])

    def test_two_secret_copies(self):
        self.calibrate()
        def mix(plan):
            return self.snap(effect=self.bad if plan['source']=='beam' else self.e)(plan)
        r=self.verify(mix)
        self.assertEqual((r['stage'],r['reason']),('pending','inconsistent'))
        self.assertEqual(len(r['probe']['log']),3)

    def test_unrelated_review_keeps_valid_record(self):
        self.calibrate()
        e=self.verify(self.snap())
        with self.assertRaises(ValueError):
            self.lib.recheck(e['id'],self.snap('late'))
        self.assertEqual(self.lib.audit()[-1],e)

    def test_disagree_after_capture(self):
        self.calibrate()
        def mix(plan):
            return self.snap(effect=self.e if plan['source']=='plate' else self.bad)(plan)
        r=self.verify(mix)
        self.assertEqual((r['stage'],r['reason']),('pending','inconsistent'))
        self.assertIsNone(r['trust']['preferred'])

    def test_changed_gain_or_binding(self):
        with self.assertRaises(ValueError):
            self.calibrate(archive('avatar'))
        self.calibrate()
        with self.assertRaises(ValueError):
            self.calibrate()
        def changed(plan):
            packet=self.snap()(plan)
            packet['series'][1]['check'][0]+=.05
            return packet
        r=self.verify(changed)
        self.assertEqual(r['stage'],'pending')
        self.assertTrue(all(k=='failed_control' for k in r['trust']['excluded'].values()))
        self.calibrate(archive('rover','fresh'))
        self.assertEqual(self.verify(self.snap('old'),'old')['reason'],'wrong_capture')

    def test_same_cause_and_downstream(self):
        for i in range(3):
            a=archive('rover',str(i))
            for d in a['devices']:
                if i==0:
                    d['causes']=['same']
                elif i==1:
                    d['causes']=['optics']
                else:
                    d['origin']='report'
            self.calibrate(a)
            r=self.verify(lambda plan:self.fail('dependent probe'),str(i))
            self.assertEqual((r['stage'],r['reason']),('pending','no_independent_set'))

    def test_non_greedy_set(self):
        a=self.spare()
        for d in a['devices']:
            d['causes']={'plate':['x','y'],'loop':['x'],'beam':['y'],'reserve':['z']}[d['source']]
        self.calibrate(a)
        r=self.verify(self.spare_read,extra=240)
        self.assertEqual((r['stage'],r['probe']['spent']),('confirmed',240))
        self.assertEqual(set(r['trust']['references']),{'loop','beam','reserve'})

    def test_restore_and_late_evidence(self):
        old=self.lib.inspect(*self.args,self.raw,'case',BANK,self.reader)
        self.calibrate()
        r=Transfer(self.root).recheck(old['id'],self.snap(effect=self.bad))
        self.assertEqual(r['stage'],'blocked')
        stats=Transfer(self.root).reliability(self.v)
        self.assertEqual((stats['local']['checked'],stats['local']['conflicts']),(1,1))
        self.assertEqual(self.lib.audit()[old['id']-1],old)
        with self.assertRaises(ValueError):
            self.lib.recheck(old['id'],self.snap())
        with self.assertRaises(ValueError):
            self.lib.revise(r['id'],BANK,self.reader)

    def test_missing_then_recover_and_no_downgrade(self):
        self.calibrate()
        first=self.verify()
        reviewed=self.lib.recheck(first['id'],self.snap())
        self.assertEqual((first['stage'],reviewed['stage']),('pending','confirmed'))
        self.assertEqual(self.lib.reliability(self.v)['external']['checked'],1)
        with self.assertRaises(ValueError):
            self.lib.recheck(reviewed['id'],self.snap())
        self.assertEqual(Transfer(self.root).audit()[-1],reviewed)

    def test_journal_scope_and_once(self):
        while train(self.lib):
            pass
        self.assertFalse(advance(self.lib,lambda:False))
        for _ in range(12):
            self.assertTrue(advance(Transfer(self.root)))
        self.assertFalse(advance(self.lib))
        state=self.lib.audit()
        self.assertEqual(len(state),30)
        self.assertEqual(sum('probes' in r for r in state),3)
        self.assertEqual(sum('probe' in r and r['stage']=='confirmed' for r in state),9)
        self.assertTrue(all(not r['command_ready'] for r in state))
        with closing(self.lib.connect()) as db,db:
            db.execute("UPDATE transfers SET input='{}' WHERE id=19")
        with self.assertRaises(ValueError):
            self.lib.audit()
