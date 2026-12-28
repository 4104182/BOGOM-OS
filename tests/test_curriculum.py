# SPDX-License-Identifier: AGPL-3.0-only
"""Закрытые формы, смена цели, стоимость воздействия и повторная загрузка."""
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'BOGOM-INTELLIGENCE'))
from contact_inquiry import investigate
from curriculum import EXAM,MAX_GOALS,contrast,judge,models,rank,summary,cost
from curriculum_memory import Curriculum,current_policy
from inquiry_fixture import ContactCell
from inquiry_memory import Inquiries,replay_contact
from intelligence import Intelligence
from learning_bench import exam
from plan_evidence import digest


class ChangedByProbe(ContactCell):
    def read(self,q):
        if self.probes:
            self.devices[0].fault='surface'
        return super().read(q)


class Learning(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home=tempfile.TemporaryDirectory()
        cls.folder=Path(cls.home.name)/'original'
        c=Intelligence.learning_goals(cls.folder)
        cls.books=c.books()
        cls.start=c.step()
        assert len(cls.start['queue'])>1
        cls.samples=[cls.start]
        for _ in range(MAX_GOALS):
            c=Curriculum(cls.folder)
            cls.samples.append(c.step())
            if not cls.samples[-1]['queue']:
                break
        cls.end=cls.samples[-1]

    @classmethod
    def tearDownClass(cls):
        cls.home.cleanup()

    def copy(self):
        folder=Path(self.home.name)/self._testMethodName
        shutil.copytree(self.folder,folder)
        return Curriculum(folder)

    def test_round_reopens_and_stops(self):
        c=self.copy()
        self.assertEqual(self.end,c.audit())
        self.assertFalse(self.end['queue'])
        head,_=c.head()
        self.assertEqual(c.step(),self.end)
        self.assertEqual(c.head()[0],head)
        tried=set()
        seen={r['key'] for entries in self.start['scouts'].values() for r in entries}
        for before,after in zip(self.samples,self.samples[1:]):
            attempt=after['attempts'][-1]
            goal=attempt['goal']
            self.assertEqual(before['queue'][0],goal)
            self.assertNotIn((goal['body'],goal['axis']),tried)
            tried.add((goal['body'],goal['axis']))
            self.assertEqual(len(set(attempt['keys'])-seen),EXAM)
            seen.update(attempt['keys'])
            self.assertFalse(attempt['result']['command_ready'])
            self.assertEqual(after['spent']-before['spent'],attempt['actions'])
            if attempt['result']['status']!='accepted':
                self.assertEqual(before['policies'],after['policies'])
        self.assertLessEqual(len(tried),MAX_GOALS)
        self.assertTrue(self.end['policies'])
        self.assertLess(len(self.end['versions']),len(tried))

    def test_queue_is_recomputed_from_evidence(self):
        s=self.start
        self.assertEqual(rank(self.books,s['scouts'],{},[]),s['queue'])
        first,other=s['queue'][:2]
        order=rank(self.books,s['scouts'],{},[],{other['body']:[3,3]})
        self.assertNotEqual(first['body'],other['body'])
        self.assertEqual(order[0]['body'],other['body'])
        self.assertEqual(rank(self.books,s['scouts'],{},[[first['body'],first['axis']]])[0],other)
        self.assertEqual(rank(self.books,{}, {},[]),[])

    def test_experience_changes_priority_without_erasing_the_program(self):
        s=self.start
        g=s['queue'][0]
        learned=rank(self.books,s['scouts'],{},[],feedback={g['method']:[0,12]})
        self.assertNotEqual(learned[0]['method'],g['method'])
        self.assertIn(g['body'],[q['body'] for q in learned])
        self.assertEqual(self.end['feedback'][g['method']],[0,1])

    def test_held_out_and_changed_baseline(self):
        s=self.start
        g=s['queue'][0]
        b=self.books[g['body']]
        with self.assertRaises(ValueError):
            next(exam(b,15000000,g['policy'],g))
        with self.assertRaises(ValueError):
            next(exam(b,15000000,None,g,excluded={next(exam(b,15000000,None,g))['key']}))
        rows=list(exam(b,15000000,None,g))
        with self.assertRaises(ValueError):
            judge(g,rows[1:]+[rows[-1]])
        rows[0]['hidden']['actions']+=1
        with self.assertRaises(ValueError):
            judge(g,rows)

    def test_side_effect_overrides_utility(self):
        g=self.start['queue'][0]
        rows=list(exam(self.books[g['body']],15100000,None,g,factory=ChangedByProbe))
        result=judge(g,rows)
        self.assertEqual(result['status'],'defer')
        self.assertGreater(result['max_effect_mm'],0.)
        self.assertFalse(result['command_ready'])

    def test_missing_and_noisy_measurements_do_not_count_as_progress(self):
        def output(values,actions):
            return dict(observed=[0.,0.],predicted=values,actions=actions)
        good=output([.01,0.],6)
        for incomplete in ([None,0.],[.005,.014]):
            bad=output(incomplete,3)
            check=contrast([good]*8,[good]*7+[bad],0)
            self.assertEqual(check['introduced'],1)
            self.assertIsNone(check['aim'])
        with self.assertRaises(ValueError):
            summary([output([float('nan'),0.],3)])
        self.assertEqual(cost([{'word':'pps'},{'word':'pps'}]),3)

    def test_retention_undo_and_replay(self):
        c=self.copy()
        j=Inquiries(c.path.parent)
        last=self.end['versions'][-1]
        b=self.books[last['body']]
        active=current_policy(c.path.parent,b)
        station=ContactCell(b.body,16000000,'after')
        r=j.study(b,station.station,91,station.read)
        self.assertEqual(r['policy'],active)
        self.assertFalse(r['command_ready'])
        self.assertEqual(replay_contact(b,r),r)
        self.assertEqual(c.change('undo')['policies'].get(b.body),last['prior'])
        self.assertEqual(j.latest(),r)
        self.assertEqual(c.step(force=True),c.read())
        self.assertTrue(c.read()['paused'])
        c.change('resume')
        s=c.step()
        self.assertEqual(s['cycle'],2)
        self.assertEqual(s['marker'],1)
        self.assertEqual(j.latest(),r)
        self.assertEqual(c.step(allowed=lambda:False),s)

    def test_unrelated_body_and_old_journal(self):
        b=self.books[self.end['versions'][-1]['body']]
        other=next(k for k in self.books.values() if k.body!=b.body)
        policy=self.end['policies'][b.body]
        with self.assertRaises(ValueError):
            models(other,[0.]*6,policy)
        invalid=deepcopy(policy)
        invalid['patches'][0]['model']['word']='unknown'
        with self.assertRaises(ValueError):
            models(b,[0.]*6,invalid)
        station=ContactCell(b.body,16000001,'before')
        r=investigate(b,station.station,92,station.read)
        self.assertNotIn('policy',r)
        self.assertEqual(digest(replay_contact(b,r)),digest(r))

    def test_concurrent_pause_and_damage(self):
        c=self.copy()
        old,state=c.head()
        c.change('pause')
        self.assertFalse(c.save(old,'review',state))
        self.assertTrue(c.read()['paused'])
        with closing(c.connect()) as db,db:
            db.execute("UPDATE steps SET payload='{}' WHERE id=(SELECT max(id) FROM steps)")
        with self.assertRaises(ValueError):
            c.read()
