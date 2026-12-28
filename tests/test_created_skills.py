# SPDX-License-Identifier: AGPL-3.0-only
"""Синтез, закрытые проверки и отказ от ложной замены."""
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import random
import shutil
import sys
import tempfile
import unittest

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'BOGOM-INTELLIGENCE'))
from intelligence import Intelligence
from inquiry_fixture import ContactCell
from skill_synthesis import execute,synthesize,validate
from skill_exam import observe,evaluate,passed,shortlist,compare_previous
from skill_library import Skills,RUNNING,advance


class CommonSource(ContactCell):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,shared=True,**kwargs)


class Generated(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home=tempfile.TemporaryDirectory()
        cls.folder=Path(cls.home.name)/'original'
        j=Intelligence.created_skills(cls.folder)
        c=j.horizon.course
        cls.course=c.step()
        while cls.course['queue']:
            cls.course=c.step()
        cls.plan=j.horizon.step()
        while cls.plan['status']=='working':
            cls.plan=j.horizon.step()
        cls.books=c.books()
        cls.snapshots=[]
        for _ in range(5):
            item=Skills(cls.folder).step()
            cls.snapshots.append(item)
            if item['stage'] not in RUNNING:
                break
        cls.state=item

    @classmethod
    def tearDownClass(cls):
        cls.home.cleanup()

    def copy(self):
        target=Path(self.home.name)/self._testMethodName
        shutil.copytree(self.folder,target)
        return Skills(target)

    def test_synthesizes_new_expression_for_unknown_target(self):
        rng=random.Random(938)
        samples=[{w:[rng.random(),rng.random()] for w in ('sr','r','s')} for _ in range(96)]
        def objective(x):
            return 3.*abs(x['sr'][1]-x['r'][0])+.125
        rules,n=synthesize(samples[:48],[objective(x) for x in samples[:48]])
        self.assertGreater(n,10)
        self.assertLess(min(max(abs(execute(rule,row)-objective(row)) for row in samples[48:])
                            for rule in rules),1e-8)
        self.assertFalse(synthesize(samples,[1.]*len(samples))[0])

    def test_bounded_interpreter(self):
        rule=dict(tree=['read','p',0],words=['p'],bias=0.,scale=1.)
        self.assertEqual(execute(rule,{'p':[.2,0.]}),.2)
        for tree in (['run','p',0],['read','x',0],['read','p',2],['times',1,2]):
            with self.assertRaises(ValueError):
                validate(dict(rule,tree=tree))
        tree=rule['tree']
        for _ in range(4):
            tree=['gap',tree,rule['tree']]
        with self.assertRaises(ValueError):
            validate(dict(rule,tree=tree))
        with self.assertRaises(ValueError):
            execute(rule,{'p':[float('nan'),0.]})
        with self.assertRaises(ValueError):
            validate(dict(rule,words=[]))

    def test_freeze_check_and_reopen(self):
        self.assertEqual([q['stage'] for q in self.snapshots],['proposed','frozen','checked','adopted'])
        self.assertTrue(all(not q['active'] for q in self.snapshots[:-1]))
        self.assertEqual(self.state['active']['program'],self.snapshots[1]['selection']['program'])
        self.assertEqual(self.state['selection'],self.snapshots[2]['selection'])
        self.assertEqual(self.state['proposal']['examples'],48)
        self.assertFalse(self.state['command_ready'])
        self.assertIsNone(self.state['same_cause'])
        self.assertTrue(all(map(passed,self.state['results'])))
        keys=set()
        for e in self.state['evidence']:
            self.assertFalse(keys.intersection(e['keys']))
            keys.update(e['keys'])
        j=self.copy()
        head=j.head()
        self.assertEqual(j.audit(),self.state)
        self.assertEqual(j.step(),self.state)
        self.assertEqual(j.head(),head)
        self.assertIsNone(Skills(Path(self.home.name)/'other').read())

    def test_reject_leaks_and_dependent_sources(self):
        h=self.plan
        s=self.state
        pg=s['active']['program']
        b=s['active']['body']
        def batch(**kwargs):
            return observe(self.books,self.course['policies'],b,h['goal']['weights'],
                           [pg['rule']],93000000,6,**kwargs)
        rows=batch(factory=CommonSource)
        result=evaluate(rows,h['route'],pg,2)
        self.assertEqual(result['status'],'defer')
        self.assertFalse(passed(result))
        with self.assertRaises(ValueError):
            batch(excluded={rows[0]['key']})
        with self.assertRaises(ValueError):
            evaluate([rows[0]]*6,h['route'],pg,3)

    def test_no_access_to_late_answer(self):
        pg=self.state['active']['program']
        b=self.state['active']['body']
        rows=observe(self.books,self.course['policies'],b,self.plan['goal']['weights'],
                     [pg['rule']],94000000,6)
        second=deepcopy(rows)
        for i,row in enumerate(second):
            row['truth']={key:100.*i for key in row['truth']}
        keep=lambda group:shortlist(pg,[r['signals'] for r in group])
        self.assertEqual(keep(rows),keep(second))
        result=compare_previous(rows,self.plan['route'],pg,pg,3)
        self.assertEqual(result['previous_actions'],result['actions'])
        self.assertFalse(passed(result))

    def test_false_correction_cannot_displace_incumbent(self):
        old=deepcopy(self.snapshots[1])
        old['active']=deepcopy(self.state['active'])
        def disputed(books,policies,body,weights,rules,start,count,excluded):
            return [dict(key=str(k),spent=1,trusted=False) for k in range(count)]
        decision=advance(old,self.plan,self.course,self.books,reader=disputed)
        self.assertEqual(decision['stage'],'deferred')
        self.assertEqual(decision['active'],old['active'])
        bad=dict(self.state['results'][0],early_errors=1)
        self.assertFalse(passed(bad))
        self.assertFalse(passed(dict(bad,early_errors=0,created_errors=1)))
        self.assertFalse(passed(dict(bad,early_errors=0,lost=1)))

    def test_scope_and_manual_rollback(self):
        j=self.copy()
        report=j.compare(2100000200,3)
        self.assertFalse(report['command_ready'])
        self.assertIsNone(report['same_cause'])
        self.assertTrue(report['created'])
        self.assertTrue(j.undo())
        self.assertFalse(j.undo())
        self.assertFalse(j.compare(2100000200,3)['created'])
        self.assertEqual(j.step()['stage'],'withdrawn')
        self.assertEqual(j.audit(),j.read())

    def test_pause_and_changed_plan(self):
        j=self.copy()
        j.horizon.course.change('pause')
        with self.assertRaises(ValueError):
            j.compare(2100000000,2)
        j.horizon.course.change('resume')
        j.horizon.course.change('undo')
        j.horizon.course.change('resume')
        with self.assertRaises(ValueError):
            j.compare(2100000000,2)
        self.assertEqual(j.step(),self.state)

    def test_damaged_journal(self):
        j=self.copy()
        with closing(j.connect()) as db,db:
            db.execute("UPDATE skills SET payload='{}' WHERE id=(SELECT max(id) FROM skills)")
        with self.assertRaises(ValueError):
            j.read()

    def test_identical_channels_preserve_both_hypotheses(self):
        rule=self.state['active']['program']
        readings={w:[.04,.02] for w in rule['rule']['words']}
        for n in (2,3):
            self.assertEqual(shortlist(rule,[readings]*n),list(range(n)))

    def test_stale_worker_cannot_reactivate_a_removed_version(self):
        j=self.copy()
        head,old=j.head()
        anchor,_=j.horizon.head()
        course,_=j.horizon.course.head()
        self.assertTrue(j.undo())
        self.assertFalse(j._save(head,anchor,course,'learn',old,lambda:True))
        self.assertIsNone(j.read()['active'])

    def test_shared_error_of_old_and_new_is_not_confirmation(self):
        pg=self.state['active']['program']
        b=self.state['active']['body']
        class Inverted(ContactCell):
            def pulse(self,word):
                x,y=super().pulse(word)
                return [max(0.,2-x),y]
        observed=observe(self.books,self.course['policies'],b,self.plan['goal']['weights'],
                         [pg['rule']],95500000,64,factory=Inverted)
        r=evaluate(observed,self.plan['route'],pg,2)
        self.assertGreater(r['early_errors'],0)
        self.assertGreater(r['old_wrong'],0)
        self.assertFalse(passed(r))
