# SPDX-License-Identifier: AGPL-3.0-only
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import random
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'BOGOM-INTELLIGENCE'))
from intelligence import Intelligence
from inquiry_fixture import ContactCell,examples
from inquiry_memory import Inquiries
from reasoning_search import discover,execute,infer,validate
from reasoning_bench import CHANGE,assess,candidates,judge,trial
from reasoning_memory import Reasoning,revise
from transfer_library import Transfer


def exercises():
    result=[]
    for i in range(72):
        x,y=(i%2),(i//2)%2
        signals={'p':[x,.2],'ss':[.4,y]}
        values=dict(easy=x,measure=y,pair=x+y,branch=x!=y,hidden=(i//4)%2)
        result.append(dict(id=str(i),signals=signals,targets={k:float(v) for k,v in values.items()}))
    return result


class Search(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows=exercises()
        cls.units={k:.08 for k in cls.rows[0]['targets']}
        cls.reports=discover(cls.rows,48,cls.units)['reports']

    def test_existing_method(self):
        self.assertEqual(self.reports['easy']['diagnosis'],'current')

    def test_different_observation(self):
        self.assertEqual(self.reports['measure']['diagnosis'],'measure')

    def test_combined_reading(self):
        q=self.reports['pair']
        self.assertEqual(q['diagnosis'],'joint')
        self.assertEqual(len(q['alternatives']['joint']['rule']['terms']),2)

    def test_new_operation_without_measurement(self):
        rows=[dict(id=str(i),signals={'p':[i/72,0.]},targets={'x':(i/72)**2}) for i in range(72)]
        q=discover(rows,48,{'x':.01})['reports']['x']
        self.assertEqual(q['diagnosis'],'reason')
        rule=q['alternatives']['reason']['rule']
        self.assertAlmostEqual(execute(rule,{'p':[.2,0]}),.04)

    def test_neither_change_alone_works(self):
        q=self.reports['branch']
        self.assertEqual(q['diagnosis'],'joint')
        self.assertIn('gate',q['alternatives']['joint']['rule'])
        for row in self.rows:
            score=execute(q['alternatives']['joint']['rule'],row['signals'])
            self.assertAlmostEqual(score,row['targets']['branch'])

    def test_threshold_between_repeated_values(self):
        rows=exercises()
        for i,r in enumerate(rows):
            x=int(28<=i<48 or i>=60)
            y=i%2
            r.update(signals={'p':[x,0.],'ss':[y,.1]},targets={'z':float(x!=y)})
        old=discover(rows,48,{'z':.08},version=1)
        self.assertNotIn('search_version',old)
        self.assertEqual(old['reports']['z']['diagnosis'],'unresolved')
        new=discover(rows,48,{'z':.08})
        self.assertEqual(new['search_version'],2)
        rule=new['reports']['z']['alternatives']['joint']['rule']
        self.assertEqual(rule['gate'],['p',0,.5])
        for r in rows:
            self.assertAlmostEqual(execute(rule,r['signals']),r['targets']['z'])

    def test_selection_does_not_cancel_known_counterexamples(self):
        rows=exercises()
        for i,r in enumerate(rows):
            x,y=int(24<=i<48),i%2
            r.update(signals={'p':[x,i/72],'ss':[y,.1]},targets={'z':x*y})
        old=discover(rows,48,{'z':.08},version=1)['reports']['z']
        self.assertEqual(old['diagnosis'],'current')
        new=discover(rows,48,{'z':.08})['reports']['z']
        self.assertFalse(new['alternatives']['current']['error']['fit_ok'])
        self.assertEqual(new['diagnosis'],'joint')
        for r in rows:
            self.assertAlmostEqual(execute(new['alternatives']['joint']['rule'],r['signals']),
                                   r['targets']['z'])

    def test_unknown_search_version(self):
        for version in (0,True,3,None):
            with self.assertRaises(ValueError):
                discover(self.rows,48,self.units,version=version)

    def test_conflicting_duplicates_are_explained(self):
        q=self.reports['hidden']
        self.assertEqual(q['diagnosis'],'indistinguishable')
        floor=q['floor']['available']
        self.assertEqual(floor['incompatible'],4)
        self.assertAlmostEqual(floor['mean'],.5/self.units['hidden'])
        for a,b in floor['witnesses']:
            l,r=self.rows[int(a)],self.rows[int(b)]
            self.assertEqual(l['signals'],r['signals'])
            self.assertNotEqual(l['targets']['hidden'],r['targets']['hidden'])

    def test_absence_of_solution_is_not_proof(self):
        rng=random.Random(310)
        rows=[dict(id=str(i),signals={'p':[rng.random(),rng.random()]},
                   targets=dict(y=rng.random())) for i in range(72)]
        q=discover(rows,48,dict(y=.001))['reports']['y']
        self.assertEqual(q['diagnosis'],'unresolved')
        self.assertFalse(q['floor']['available']['incompatible'])

    def test_illegal_operations_and_malformed_inputs(self):
        for term in (['rrrrr',0,'',1],['p',True,'',1],['p',1,'code',1],
                     ['p',0,'',float('nan')],['p',0,'',1.e7]):
            with self.assertRaises(ValueError):
                validate(dict(terms=[term],bias=0))
        rule=self.reports['branch']['alternatives']['joint']['rule']
        with self.assertRaises(ValueError):
            validate(dict(rule,left=rule))
        with self.assertRaises(ValueError):
            execute(rule,{'p':[float('inf'),0]})

    def test_calibration_leak(self):
        rows=deepcopy(self.rows)
        rows[-1]=rows[0]
        with self.assertRaises(ValueError):
            discover(rows,48,self.units)
        with self.assertRaises(InterruptedError):
            discover(self.rows,48,self.units,allowed=lambda:False)

    def test_budget_and_shared_read(self):
        rule=self.reports['pair']['alternatives']['joint']['rule']
        seen=[]
        def read(w):
            seen.append(w)
            return self.rows[1]['signals'][w]
        out=infer({'a':rule,'b':rule},read,3)
        self.assertEqual(out['spent'],3)
        self.assertEqual(len(seen),2)
        self.assertFalse(out['command_ready'])
        seen.clear()
        out=infer({'a':rule},read,0)
        self.assertFalse(seen)
        self.assertNotIn('values',out)

    def test_condition_can_skip_paid_reading(self):
        rows=exercises()
        for row in rows:
            x,y=row['signals']['p'][0],row['signals']['ss'][1]
            row['targets']={'y':x*y}
        q=discover(rows,48,dict(y=.04))['reports']['y']
        rule=q['alternatives']['joint']['rule']
        seen=[]
        def read(w):
            seen.append(w)
            return [0,0]
        r=infer({'test':rule},read,1)
        self.assertEqual(seen,['p'])
        self.assertEqual(r['values']['test'],0)


class SameSource(ContactCell):
    def __init__(self,*args):
        super().__init__(*args,shared=True)


class NewLoad(ContactCell):
    def __init__(self,*args):
        super().__init__(*args,regime='surface')


class Methods(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.original=Path(cls.tmp.name)/'original'
        cls.original.mkdir()
        cls.book=Inquiries(cls.original).knowledge('hand',examples('hand',102000))
        cls.stages=[]
        for i in range(4):
            j=Intelligence.reasoning_methods(cls.original)
            assert j.step()
            cls.stages.append(j.history()[1]['hand'])
        cls.state=cls.stages[-1]
        cls.plan=cls.state['plan']

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def clone(self):
        dest=Path(self.tmp.name)/self._testMethodName
        shutil.copytree(self.original,dest)
        return Reasoning(dest)

    def test_two_exams_and_independent_use(self):
        self.assertEqual([s['stage'] for s in self.stages],['frozen','tested','qualified','adopted'])
        self.assertTrue(all(not s['active'] for s in self.stages[:-1]))
        self.assertTrue(self.state['active'])
        self.assertTrue(all(not s['command_ready'] for s in self.stages))
        keys=[key for r in self.state['rounds'] for key in r['keys']]
        self.assertEqual(len(set(keys)),80)
        self.assertEqual(Transfer(self.original).audit(),[])

    def test_preserve_program_and_replay(self):
        j=self.clone()
        self.assertEqual(j.audit()['hand'],self.state)
        self.assertTrue(j.undo('hand'))
        self.assertFalse(j.undo('hand'))
        self.assertFalse(Reasoning(j.folder).audit()['hand']['active'])
        self.assertEqual(Transfer(j.folder).history()[0],[])

    def test_pause_no_write(self):
        j=self.clone()
        head=j.history()[0]
        self.assertFalse(j.step(lambda:False))
        self.assertIsNone(j.check(self.book,1010000000,2,lambda:False))
        self.assertEqual(j.history()[0],head)

    def test_wrong_profile_and_recall_while_reading(self):
        j=self.clone()
        foreign=deepcopy(self.book)
        foreign.key='different'
        self.assertEqual(j.predict(foreign,CHANGE,None)['status'],'unavailable')
        def read(word):
            j.undo('hand')
            return [.5,.2]
        self.assertEqual(j.predict(self.book,CHANGE,read,budget=16)['status'],'superseded')

    def test_direct_use(self):
        j=self.clone()
        cell=ContactCell('hand',1030000001,'unseen')
        p=j.predict(self.book,CHANGE,cell.pulse,budget=16)
        self.assertFalse(p['command_ready'])
        self.assertEqual(p['status'],'forecast')
        self.assertEqual(set(p['values']),set(CHANGE))
        self.assertEqual(p['spent'],sum(map(len,p['words'])))
        self.assertNotIn('values',j.predict(self.book,CHANGE,cell.pulse,budget=0))

    def test_no_second_vote(self):
        j=self.clone()
        result=j.check(self.book,1030000000,3)
        self.assertTrue(result['checked']['trusted'])
        self.assertFalse(j.check(self.book,1030000002,2))
        self.assertEqual(Reasoning(j.folder).audit(),j.history()[1])

    def test_late_change_disables_failed_predictions(self):
        report=assess(self.book,self.plan,self.state['active'],37190000,24,factory=NewLoad)
        self.assertTrue(report['trusted'])
        self.assertTrue(any(r['after']['misses'] for r in report['test'].values()))
        after=revise(self.state,report)
        self.assertLess(len(after['active']),len(self.state['active']))

    def test_small_batch_does_not_replace_a_good_rule(self):
        check={'trusted':True,'test':{k:dict(passed=False,after=dict(misses=0))
                                     for k in self.state['active']},'spent':1}
        self.assertEqual(revise(self.state,check)['active'],self.state['active'])
        key=next(iter(check['test']))
        check['test'][key]['after']['misses']=1
        self.assertEqual(set(revise(self.state,check)['active']),set(self.state['active'])-{key})

    def test_correlated_evidence_suspended(self):
        r=assess(self.book,self.plan,self.state['active'],37200000,4,factory=SameSource)
        self.assertFalse(r['trusted'])
        self.assertFalse(r['predictions'])
        self.assertFalse(revise(self.state,r)['active'])

    def test_swapped_label_rejected(self):
        methods=candidates(self.plan)
        batch=trial(self.book,self.plan,37200000,3,methods,lambda:True,ContactCell)
        batch['evidence'].reverse()
        with self.assertRaises(ValueError):
            judge(self.book,self.plan,methods,batch,())

    def test_prediction_precedes_reference(self):
        methods=candidates(self.plan)
        good=trial(self.book,self.plan,37200000,4,methods,lambda:True,ContactCell)
        bad=trial(self.book,self.plan,37200000,4,methods,lambda:True,NewLoad)
        self.assertEqual(good['frozen'],bad['frozen'])
        self.assertNotEqual(good['evidence'],bad['evidence'])
        good['rows'][0]['new']['shift']=1.
        with self.assertRaises(ValueError):
            judge(self.book,self.plan,methods,good,())

    def test_overlap_with_training(self):
        with self.assertRaises(ValueError):
            assess(self.book,self.plan,candidates(self.plan),102002,3)

    def test_journal_integrity(self):
        j=self.clone()
        with closing(j.journal.connect()) as db,db:
            db.execute("UPDATE methods SET payload='{}' WHERE id=2")
        with self.assertRaises(ValueError):
            j.history()
