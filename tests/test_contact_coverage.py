# SPDX-License-Identifier: AGPL-3.0-only
"""Карта образца с перестановкой участков, сменой захвата и перезапуском."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'BOGOM-INTELLIGENCE'))
from contact_coverage import Survey, track
from experiment_fixture import Insert, Gripper, scan, anonymous_cloud
from intelligence import Intelligence
from world_reference import Lane, parse, select
from world_fixture import WorldCell

SITES=tuple('abcdef')
ID=('left','right')
PTS=tuple(anonymous_cloud(240))


def stand(session,body,stiffness):
    def mount(subject,site):
        st=scan(session,track(subject,site),PTS)
        mat=Insert(stiffness[subject][SITES.index(site)],.5,0.,.001)
        return st,Gripper(st,PTS,mat,201+SITES.index(site),body).sample
    return mount


class Coverage(unittest.TestCase):
    def test_identical_first_half_opposite_complete_results(self):
        same=[]
        decisions=[]
        for second in ([130]*3,[670]*3):
            s=Intelligence.surface_comparison('a','hand',ID,SITES)
            mount=stand('a','hand',dict(left=[270]*3+second,right=[310]*6))
            for _ in range(3):
                s.measure(mount)
            r=s.report()
            self.assertTrue(all(x['choice']==1 for x in r['measured'].values()))
            self.assertEqual(r['reason'],'unmeasured_sites')
            self.assertFalse(r['complete'])
            self.assertIsNone(r['choice'])
            self.assertEqual(r['next_site'],'d')
            same.append(s.archive())
            restored=Survey.resume(json.loads(json.dumps(s.archive())))
            while restored.next_site():
                restored.measure(mount)
            decisions.append(restored.report()['choice'])
            self.assertFalse(restored.report()['command_ready'])
        self.assertEqual(*same)
        self.assertEqual(decisions,[1,0])

    def test_order_only_and_early_decision(self):
        s=Intelligence.surface_comparison('s','tendon',ID,SITES)
        mount=stand('s','tendon',dict(left=[600]*6,right=[107]*6))
        while s.next_site():
            s.measure(mount)
        self.assertEqual(s.report()['choice'],0)
        self.assertFalse(s.report()['complete'])
        new=Intelligence.surface_comparison('next','parallel',ID,SITES,order=s.report()['order_hint'])
        self.assertIsNone(new.report()['choice'])
        opposite=stand('next','parallel',dict(right=[600]*6,left=[107]*6))
        while new.next_site():
            new.measure(opposite)
        self.assertEqual(new.report()['choice'],1)
        self.assertFalse(new.report()['hardware'])
        self.assertFalse(new.report()['complete'])
        with self.assertRaises(ValueError):
            new.measure(opposite)

    def test_wrong_address_or_calibration_and_duplicates(self):
        for bad in (('x','hand','a'),('s','tendon','a'),('s','hand','c')):
            session,body,site=bad
            s=Intelligence.surface_comparison('s','hand',ID,SITES)
            read=stand(session,body,dict(left=[200]*6,right=[220]*6))
            with self.assertRaises(ValueError):
                s.measure(lambda obj,i:read(obj,site))
            self.assertEqual(s.report()['reason'],'untrusted')
            self.assertIsNone(s.next_site())
        for order in (['a']*6,SITES[:5]):
            with self.assertRaises(ValueError):
                Intelligence.surface_comparison('s','hand',ID,SITES,order=order)

    def test_no_decision_at_noise_floor(self):
        s=Intelligence.surface_comparison('s','hand',ID,SITES)
        while s.next_site():
            s.measure(stand('s','hand',dict(left=[200]*6,right=[200]*6)))
        r=s.report()
        self.assertTrue(r['complete'])
        self.assertEqual(r['samples'],96)
        self.assertEqual(r['reason'],'insufficient_margin')
        self.assertIsNone(r['choice'])
        data=s.archive()
        data['log'][0]['samples'][1]['packets'][0]['sensors']['track']='changed'
        with self.assertRaises(ValueError):
            Survey.resume(data)

    def test_separate_widths_and_no_shared_baseline(self):
        points = {'left':tuple(anonymous_cloud(240)), 'right':tuple(anonymous_cloud(923))}
        for body in ('hand','tendon','parallel'):
            def mount(subject,site):
                cloud = points[subject]
                st = scan('s',track(subject,site),cloud)
                mat = Insert(270 if subject=='left' else 320,.5,0.,.001)
                return st,Gripper(st,cloud,mat,45,body).sample
            s = Intelligence.surface_comparison('s',body,ID,SITES)
            while s.next_site():
                s.measure(mount)
            r = s.report()
            self.assertEqual(r['choice'],1)
            self.assertEqual(r['measurement_profile'],'virtual-gripper-width/1')
            self.assertEqual(r['samples'],96)
            self.assertFalse(r['hardware'] or r['command_ready'])
            self.assertLess(r['mean_difference_mm'][1]-r['mean_difference_mm'][0],.024)
            self.assertEqual(Survey.resume(json.loads(json.dumps(s.archive()))).report(),r)

    def test_width_conflict_stops_series(self):
        from contact_coverage import InconsistentWidths
        # В каждый исходный сигнал добавляем небольшой сдвиг разного знака.
        # Обычный контроль исходной ширины пропускает эти значения, но общей
        # постоянной ширины с допуском двух микрометров не существует.
        def mount(subject,site):
            st=scan('s',track(subject,site),PTS)
            gripper=Gripper(st,PTS,Insert(400,.5,0.,.001),42,'hand')
            original=gripper.cell.sample
            def offset(q):
                from dataclasses import replace
                m=original(q)
                return replace(m, initial_width_m=st.geometry[0]+(3e-6 if q.sequence%2 else -3e-6))
            gripper.cell.sample=offset
            return st,gripper.sample
        s=Intelligence.surface_comparison('s','hand',ID,SITES)
        with self.assertRaises(InconsistentWidths):
            s.measure(mount)
        self.assertIsNone(s.next_site())
        r=s.report()
        self.assertEqual((r['reason'],r['failure_reason']),('untrusted','width_conflict'))
        self.assertEqual(r['failed_site'],'a')
        self.assertIsNone(r['choice'])
        with self.assertRaises(ValueError):
            s.archive()

    def test_width_conflict_and_repeated_values(self):
        from contact_coverage import InconsistentWidths, width_limits, bounded_compression
        from fractions import Fraction
        self.assertEqual(width_limits([(.05,2)]),width_limits([(.05,2)]*8))
        import math
        def log(gap):
            return [dict(cell=cell,reading=dict(initial_width_m=.05,loaded_width_m=.049,gap_m=gap))
                    for cell in (2,3)*4]
        with self.assertRaises(InconsistentWidths):
            bounded_compression(log(.049008))
        lo,hi=bounded_compression(log(.049))
        self.assertTrue(lo <= Fraction(1) <= hi)
        with self.assertRaises(ValueError):
            bounded_compression(log(.049)[:-1])
        with self.assertRaises(ValueError):
            bounded_compression(log(math.nan))

    def test_unknown_driver_legacy_and_lost_profile(self):
        mount=stand('s','parallel',dict(left=[300]*6,right=[320]*6))
        def wrapped(subject,site):
            st,acquire=mount(subject,site)
            return st,lambda q:acquire(q)
        current=Intelligence.surface_comparison('s','parallel',ID,SITES)
        current.measure(mount)
        with self.assertRaises(ValueError):
            current.measure(wrapped)
        self.assertEqual(current.report()['failure_reason'],'profile_changed')
        old=Intelligence.surface_comparison('s','parallel',ID,SITES)
        old.measure(wrapped)
        data=old.archive()
        self.assertNotIn('measurement_profile',data['report'])
        restored=Survey.resume(data)
        restored.measure(mount)
        self.assertNotIn('measurement_profile',restored.report())
        with self.assertRaises(ValueError):
            data['report']['measurement_profile']='unknown'
            Survey.resume(data)

    def test_free_choice_only_when_explicit(self):
        snapshots=[Lane(WorldCell('hand',i,34)).snapshot() for i in ('a','b','c')]
        old=snapshots[0]
        self.assertEqual(select(parse('такой же'),snapshots,old),(None,'which_lane'))
        self.assertEqual(select(parse('любой другой такой же'),snapshots,old),(1,None))
        self.assertEqual(select(parse('сдвинь любой такой же образец'),snapshots,old),(0,None))
        self.assertEqual(select(parse('тот же'),snapshots,old),(0,None))
        self.assertIsNone(parse('не перемещай любой такой же'))


if __name__=='__main__':
    unittest.main()
