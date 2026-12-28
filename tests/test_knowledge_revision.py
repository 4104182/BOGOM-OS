# SPDX-License-Identifier: AGPL-3.0-only
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'BOGOM-INTELLIGENCE'))
from fresh_bench import Scene
from probe_bench import archive,advance as calibrate
from revision_bench import Lab,advance as review
from transfer_bench import advance,calibrator,objective
from transfer_library import Transfer,transition


def mirror(k,v):
    return [v[0],v[1],-v[2],-v[3]]


class Revision(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.j=Transfer(self.root)
        for _ in range(4):
            advance(self.j)
        self.t=objective('reach')
        self.b=calibrator('rover')
        self.x={'target_x':.45,'target_y':-.7}
        self.v=self.j.forecast(self.t,self.b,self.x)['version']
        self.j.learn_probes(self.v,archive('rover'))
        self.start=self.j.history()[0]

    def scene(self,tick=1,**kwargs):
        return Lab('rover',self.v,self.x,tick,**kwargs)

    def use(self,scene,**kwargs):
        result=self.j.before_use(self.t,self.b,self.x,scene,**kwargs)
        self.assertFalse(result['command_ready'])
        self.assertIsNone(result['same_cause'])
        if result['reason']:
            self.assertIsNone(result['choice'])
            self.assertFalse(result.get('revision',{}).get('changes'))
            self.assertFalse(result.get('revision',{}).get('traces'))
        return result

    def change(self,**kwargs):
        s=self.scene(**kwargs)
        s.values={k:mirror(k,row) for k,row in s.values.items()}
        return s

    def test_baseline(self):
        r=self.use(self.scene())
        self.assertEqual((r['stage'],r['choice'],r['spent']),('current','wheels1',7*256))
        self.assertFalse(r['revision']['changes'])
        self.assertEqual(len(r['revision']['findings']),7)

    def test_drive_changes_choice(self):
        r=self.use(self.change())
        self.assertEqual(set(r['revision']['changes'].values()),{'drive'})
        self.assertEqual((r['stage'],r['choice'],r['spent']),('revised','wheels5',7*352))
        self.assertEqual(r['revision']['original'],'wheels1')

    def test_contact_and_drive_same_output_different_cause(self):
        r=self.use(self.change())
        s=self.scene(2)
        s.interact=mirror
        contact=self.use(s)
        self.assertEqual(contact['choice'],r['choice'])
        self.assertEqual(set(contact['revision']['changes'].values()),{'interaction'})

    def test_readout_only(self):
        s=self.scene()
        s.display=mirror
        r=self.use(s)
        self.assertEqual(set(r['revision']['changes'].values()),{'readout'})
        self.assertEqual(r['choice'],r['revision']['original'])

    def test_changed_loser_can_win(self):
        s=self.scene()
        s.values['wheels0']=[.18,-.42,.45,-.7]
        r=self.use(s)
        self.assertEqual(r['choice'],'wheels0')
        self.assertEqual(r['revision']['changes'],{'wheels0':'drive'})

    def test_compensating_failure_hidden_in_result(self):
        s=self.change()
        s.interact=mirror
        self.assertEqual(s.stamp(),self.scene().stamp())
        self.assertEqual(self.use(s)['reason'],'unresolved')

    def test_changed_drive_and_contact(self):
        s=self.change()
        s.interact=lambda k,x:[z+.015 for z in x]
        self.assertEqual(self.use(s)['reason'],'unresolved')

    def test_false_correction_refuted_by_bypass(self):
        s=self.change()
        s.interact=lambda k,x:[z+.2 for z in x] if x==s.reference[k] else x
        self.assertEqual(self.use(s)['reason'],'counterexample')

    def test_same_witness_named_twice(self):
        s=self.change()
        probe=s.challenge
        s.challenge=lambda k,q:dict(probe(k,q),causes=['one-mount'])
        self.assertEqual(self.use(s)['reason'],'shared_source')

    def test_dependency_on_existing_sensor(self):
        s=self.scene()
        probe=s.challenge
        s.challenge=lambda k,q:dict(probe(k,q),causes=['frame-loop'])
        self.assertEqual(self.use(s)['reason'],'shared_source')

    def test_anchor_repeated_on_validation(self):
        s=self.change()
        probe=s.challenge
        def damaged(k,q):
            packet=probe(k,q)
            if q['phase']=='confirm':
                packet['series'][-1]['check'][0][0]+=.15
            return packet
        s.challenge=damaged
        self.assertEqual(self.use(s)['reason'],'failed_anchor')

    def test_late_change_after_proposal(self):
        s=self.change()
        probe=s.challenge
        def late(k,q):
            if q['phase']=='confirm':
                s.values[k]=s.reference[k]
            return probe(k,q)
        s.challenge=late
        s.stamp=self.change().stamp
        r=self.use(s)
        self.assertEqual(r['reason'],'failed_replication')
        self.assertTrue(r['revision']['candidate'])

    def test_cross_option_packet(self):
        s=self.scene()
        probe=s.challenge
        s.challenge=lambda k,q:probe('wheels6',q)
        self.assertEqual(self.use(s)['reason'],'wrong_sample')

    def test_changed_object(self):
        s=self.scene()
        probe=s.challenge
        def late(k,q):
            s.clock['object']='another'
            return probe(k,q)
        s.challenge=late
        self.assertEqual(self.use(s)['reason'],'changed_during_check')

    def test_changed_marker(self):
        s=self.change()
        s.stamp=self.scene().stamp
        self.assertEqual(self.use(s)['reason'],'conflicting_marker')

    def test_limit_no_fallback_to_old_knowledge(self):
        r=self.use(self.change(),budget=7*352-1)
        self.assertEqual(r['reason'],'budget')
        self.assertLessEqual(r['spent'],7*352-1)
        self.assertEqual(self.use(Scene('rover',self.v,self.x,2))['reason'],'review_required')
        self.assertEqual(self.use(self.scene(2))['stage'],'current')
        self.assertEqual(self.use(Scene('rover',self.v,self.x,3))['stage'],'current')

    def test_ambiguous_revision(self):
        s=self.scene()
        s.values['wheels0']=s.values['wheels1']
        self.assertEqual(self.use(s)['reason'],'indistinguishable')

    def test_return_and_restart(self):
        first=self.use(self.scene())
        b=self.use(self.change(tick=2))
        self.j=Transfer(self.root)
        self.assertEqual(b['revision']['previous'],first['id'])
        s=self.scene(3)
        p=self.j.forecast(self.t,self.b,self.x,stamp=s.stamp())
        self.assertEqual(p['choice'],b['choice'])
        self.assertEqual(p['status'],'needs_review')
        self.assertFalse(p['command_ready'])
        back=self.use(s)
        self.assertEqual(back['revision']['anticipated'],p)
        self.assertEqual(back['choice'],first['choice'])
        events=self.j.audit()
        self.assertEqual(events[:len(self.start)],self.start)
        self.assertEqual(events[-2],b)

    def test_no_inheritance(self):
        self.use(self.change())
        for scope in (dict(generation=2),dict(subject='different'),dict(session='elsewhere')):
            p=self.j.forecast(self.t,self.b,self.x,stamp=self.scene(2,**scope).stamp())
            self.assertIsNone(p['choice'])
        self.j.learn_probes(self.v,archive('rover','stock-2'))
        p=self.j.forecast(self.t,self.b,self.x,stamp=self.scene(2,epoch='stock-2').stamp())
        self.assertIsNone(p['choice'])

    def test_pause_no_partial_publication(self):
        s=self.change()
        probe=s.challenge
        flag=[True]
        def pause(k,q):
            flag[0]=False
            return probe(k,q)
        s.challenge=pause
        self.assertEqual(self.use(s,allowed=lambda:flag[0])['reason'],'paused')
        self.assertEqual(self.j.audit(),self.start)

    def test_replay_request_and_surplus(self):
        r=self.use(self.change())
        with closing(self.j.connect()) as db:
            data=json.loads(db.execute('select input from transfers where id=?',(r['id'],)).fetchone()[0])
        self.assertEqual(transition(self.start,'review',data),r)
        broken=deepcopy(data)
        broken['packets'][-1]['request']['phase']='survey'
        with self.assertRaises(ValueError):
            transition(self.start,'review',broken)
        data['packets'].append(data['packets'][-1])
        with self.assertRaises(ValueError):
            transition(self.start,'review',data)

    def test_background_is_finite(self):
        while advance(self.j):
            pass
        while calibrate(self.j):
            pass
        self.assertFalse(review(self.j,lambda:False))
        for _ in range(9):
            self.assertTrue(review(self.j))
        self.assertFalse(review(Transfer(self.root)))
        rows=self.j.audit()[-9:]
        self.assertEqual(sum(len(e['revision']['findings']) for e in rows),81)
        self.assertTrue(all(e['stage']=='current' and not e['command_ready'] for e in rows))
