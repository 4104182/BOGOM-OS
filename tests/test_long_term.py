# SPDX-License-Identifier: AGPL-3.0-only
"""Составная цель, повторная загрузка, изоляция навыков и разграничение свидетельств."""
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'BOGOM-INTELLIGENCE'))
from intelligence import Intelligence
from inquiry_fixture import ContactCell
from long_term import Horizon,advance,begin
from skill_bench import collect
from skill_composition import (BATCH,acceptable,agree,compose,decide,dependencies,
                               identify,score,records)


class Shared(ContactCell):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,shared=True,**kwargs)


class SideEffect(ContactCell):
    def read(self,q):
        if self.probes:
            self.devices[0].fault='surface'
        return super().read(q)


class LongTerm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home=tempfile.TemporaryDirectory()
        cls.folder=Path(cls.home.name)/'reference'
        course=Intelligence.learning_goals(cls.folder)
        state=course.step()
        while state['queue']:
            state=course.step()
        cls.course=state
        cls.books=course.books()
        cls.sequence=[]
        for _ in range(14):
            s=Intelligence.long_term_goals(cls.folder).step()
            cls.sequence.append(s)
            if s['status']!='working':
                break
        cls.state=s

    @classmethod
    def tearDownClass(cls):
        cls.home.cleanup()

    def copy(self):
        target=Path(self.home.name)/self._testMethodName
        shutil.copytree(self.folder,target)
        return Horizon(target)

    def test_self_selected_priority_and_missing_evidence(self):
        bias=deepcopy(self.course)
        bias['demand']={b:[0,20] for b in self.books}
        self.assertEqual(identify(bias,self.books)['target'],'shift')
        bias['demand']={b:[20,0] for b in self.books}
        self.assertEqual(identify(bias,self.books)['target'],'compression')
        self.assertEqual(len(dependencies(self.sequence[0])),len(self.books)+3)
        self.assertTrue(all(not x['ready'] for x in dependencies(self.sequence[1])
                            if not x['name'].startswith('probe/')))
        self.assertEqual(self.state['status'],'verified')
        self.assertEqual(dependencies(self.state),[])
        self.assertEqual(self.state['milestones'],1)
        self.assertTrue(acceptable(self.state['transfer']))

    def test_new_profile_and_durable_history(self):
        other=Horizon(Path(self.home.name)/'empty')
        self.assertIsNone(other.step())
        with self.assertRaises(ValueError):
            other.compare(2000000000)
        j=self.copy()
        head=j.head()
        self.assertEqual(j.audit(),self.state)
        self.assertEqual(j.step(),self.state)
        self.assertEqual(j.head(),head)
        demo=j.compare(2000000000)
        self.assertFalse(demo['command_ready'])
        self.assertIsNone(demo['same_cause'])
        self.assertEqual(j.head(),head)
        j.course.change('pause')
        with self.assertRaises(ValueError):
            j.compare(2000000000)
        self.assertEqual(j.step(),self.state)
        j.course.change('resume')
        self.assertEqual(j.compare(2000000000),demo)

    def test_next_cycle_uses_work_and_requires_new_observation(self):
        previous=self.state
        fresh=dict(self.course,cycle=self.course['cycle']+1)
        repeated=begin(previous,fresh,self.books)
        self.assertEqual(set(repeated['reused']),set(self.books))
        self.assertEqual(repeated['route'],previous['route'])
        self.assertEqual(repeated['key'],previous['key'])
        self.assertEqual(dependencies(repeated)[0]['name'],'check')
        for _ in range(2):
            repeated=advance(repeated,fresh,self.books)
        self.assertLessEqual(repeated['milestones'],1)
        new=dict(fresh,marker=fresh['marker']+1)
        retained=begin(previous,new,self.books)
        for _ in range(2):
            retained=advance(retained,new,self.books)
        self.assertEqual(retained['milestones'],2)
        self.assertEqual(retained['key'],previous['key'])
        self.assertEqual(retained['proofs'],previous['proofs'])

    def test_replan_only_affected_parts_on_undo(self):
        j=self.copy()
        self.assertTrue(self.course['policies'])
        j.course.change('undo')
        j.course.change('resume')
        with self.assertRaises(ValueError):
            j.compare(2000000000)
        changed=j.step()
        self.assertEqual(self.state['key'],changed['key'])
        self.assertEqual(len(changed['reused']),len(self.books)-1)
        self.assertIsNone(changed['route'])
        self.assertEqual(changed['milestones'],0)
        self.assertEqual(j.audit(),changed)

    def test_do_not_count_duplicate_sources_or_modified_trajectory(self):
        first=self.sequence[1]
        for cls,reason in [(Shared,'shared_source'),(SideEffect,'changed_response')]:
            def reader(book,policy,start,excluded):
                return collect(book,policy,start,excluded,cls)
            refused=advance(first,self.course,self.books,reader)
            self.assertEqual(refused['status'],'deferred')
            self.assertEqual(refused['reason'],reason)
            self.assertIsNone(refused['same_cause'])
            self.assertFalse(refused['command_ready'])
            resumed=advance(refused,dict(self.course,cycle=3),self.books)
            self.assertEqual(resumed['key'],first['key'])
            self.assertEqual(resumed['proofs'],first['proofs'])

    def test_unmatched_and_leaking_objects(self):
        proofs=deepcopy(self.state['proofs'])
        b=next(iter(proofs))
        keys=[r['key'] for r in proofs[b]['rows']]
        proofs[b]['rows'].reverse()
        with self.assertRaises(ValueError):
            list(records(proofs))
        with self.assertRaises(ValueError):
            collect(self.books[b],None,self.state['survey'],keys,n=1)
        seen=set(keys)
        for entry in self.state['history']:
            current=set(entry.get('keys',[]))
            self.assertFalse(current.intersection(seen))
            seen.update(current)

    def test_conditional_branch_and_uncertainty(self):
        route=dict(order=['left','right'],prefix=1,margin=2.)
        easy=[dict(predicted=[x,0.],actions=3) for x in (0.,.21)]
        hard=[dict(predicted=[0.,0.],actions=3)]*2
        seen=[]
        def read(b):
            seen.append(b)
            return easy
        self.assertEqual(decide(route,read,[1,1])['choice'],0)
        self.assertEqual(seen,['left'])
        result=decide(route,lambda b:hard if b=='left' else easy,[1,1])
        self.assertIsNone(result['choice'])
        self.assertEqual(result['used'],route['order'])
        self.assertIsNone(agree([4.,-4.],1.))
        self.assertIsNone(agree([None,3.],1.))

    def test_regression_removes_combination_and_keeps_skills(self):
        candidate=next(s for s in self.sequence if s['route'])
        def changed(book,policy,start,excluded):
            proof=collect(book,policy,start,excluded)
            for i,r in enumerate(proof['rows']):
                # Одна ветвь изменила знак. Полная проверка откажется от выбора.
                inv=book.body!=candidate['route']['order'][0]
                value=.25 if bool(i%2)!=inv else .01
                r.update(predicted=[value,0.],observed=[value,0.])
            return proof
        failure=advance(candidate,self.course,self.books,changed)
        self.assertIsNone(failure['route'])
        self.assertEqual(failure['proofs'],candidate['proofs'])
        self.assertTrue(failure['rejected'])
        self.assertFalse(failure['command_ready'])
        retry=advance(failure,self.course,self.books)
        self.assertNotEqual(candidate['route'],retry['route'])

    def test_budget_and_corruption(self):
        poor=deepcopy(self.sequence[0])
        poor['goal']['budget']=1
        stopped=advance(poor,self.course,self.books)
        self.assertEqual(stopped['reason'],'budget')
        self.assertFalse(stopped['spent'])
        j=self.copy()
        with closing(j.connect()) as db,db:
            db.execute("UPDATE plans SET payload='{}' WHERE id=2")
        with self.assertRaises(ValueError):
            j.audit()
