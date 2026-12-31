# SPDX-License-Identifier: AGPL-3.0-only
"""Короткие проверки возврата. Все установки и журналы временные."""
from contextlib import closing
from pathlib import Path
import tempfile
import unittest
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'BOGOM-INTELLIGENCE'))
from intelligence import Intelligence
from world_fixture import WorldCell
from world_model import ZERO, add, delta
from world_reference import Lane
from world_memory import Worlds


def lane(session, body='hand', coupling=1.1, *, tag=None, tool='slide', cls=WorldCell):
    c = cls(body,session,12 if body=='tendon' else 11,layout='open',tool=tool)
    c.cargo = (2.,2.,2.)
    c.lever = [coupling,1.,1.]
    if tag:
        c.payload.serial = tag
        c.binding = (*c.binding[:4],tag,c.neighbor.serial)
    return Lane(c)


class HiddenTurn(WorldCell):
    """Три показания указывают на прежний предмет. Движется другой."""
    def arm_floor(self,axis):
        self.floor = (self.neighbor,self.payload)
        super().arm_floor(axis)

    def advance(self,q):
        start = self.item
        h,p = super().advance(q)
        self.neighbor.center = add(self.neighbor.center,p)
        self.item = start
        return h,p

    def reported(self):
        return add(self.item,delta(self.neighbor.center,(-31.,42.,0.)))

    def markers(self):
        frame = super().markers()
        frame['target'][1] = [round(x,3) for x in self.reported()]
        frame['other'][1] = [-31.,42.,0.]
        return frame

    def sample(self,q):
        r = super().sample(q)
        for key,lo,hi in r.tracks:
            if key=='sample':
                lo[:],hi[:] = delta(self.reported(),self.cargo),add(self.reported(),self.cargo)
        return r


class Returns(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name
        self.j = Intelligence.journeys(self.folder)

    def test_return_and_scoped_withdrawal(self):
        a = self.j.run('первый',[lane('a')])
        b = self.j.run('второй',[lane('decoy','tendon'),lane('b','tendon',1.02)])
        j = Intelligence.journeys(self.folder)
        c = j.run('такой же образец',[lane('c',coupling=1.02)],reference='a')
        for trial in (a,b,c):
            self.assertTrue(trial['delivered'] and trial['eligible'])
            self.assertFalse(trial['command_ready'] or trial['hardware'])
        self.assertEqual(c['inputs'],[{'arm':'a','contact':'b'}])
        self.assertEqual(c['model']['arm'],a['model']['arm'])
        self.assertNotEqual(c['model']['arm'],b['model']['arm'])
        self.assertEqual(c['model']['contact'],b['model']['contact'])
        self.assertEqual(c['calibration'],8)
        self.assertEqual(b['report']['history'],[])
        self.assertEqual(sum(r['role']=='independent_test' for r in c['report']['events']),3)
        d = j.run('первый',[lane('d',coupling=1.02)])
        self.assertTrue(d['inputs'])
        first = j.audit()
        j.withdraw('b','отозвана шкала')
        j = Intelligence.journeys(self.folder)
        result = j.audit()
        self.assertNotEqual(result['head'],first['head'])
        self.assertEqual(result['visits'][0],first['visits'][0])
        self.assertIsNone(j.recall('b')['then'])
        for name in ('c','d'):
            self.assertTrue(j.recall(name)['then'])
            self.assertFalse(j.recall(name)['reusable'])
            self.assertEqual(j.recall(name)['invalidated_by'],'b')
        with self.assertRaises(ValueError):
            j.withdraw('b','ещё раз')
        new = j.run('первый',[lane('e')])
        self.assertEqual(new['inputs'],[dict(arm='a',contact='a')])
        self.assertEqual([row['session'] for row in j.audit()['visits']],list('abcde'))
        with tempfile.TemporaryDirectory() as other:
            self.assertIsNone(Intelligence.journeys(other).recall('a'))

    def test_now_is_not_then(self):
        a = lane('a',tag='box')
        self.j.run('первый',[a])
        current = self.j.inspect('a',[a])
        self.assertTrue(current['now']['at_old_goal'])
        self.assertIsNone(current['control_now'])
        new = lane('b','parallel',tag='box')
        now = self.j.inspect('a',[lane('d'),new])
        self.assertFalse(now['now']['at_old_goal'])
        self.assertEqual(now['now']['index'],1)
        self.assertTrue(now['then'])
        self.assertEqual(new.cell.seq,0)
        self.assertIsNone(self.j.recall('a')['now'])
        class Broken(WorldCell):
            def motion(self,q):
                h,p = super().motion(q)
                return h,ZERO if q.mode == 'advance' else p
        r = self.j.run('тот же',[lane('lost','parallel',tag='box',cls=Broken)],reference='a')
        self.assertFalse(r['delivered'])
        self.assertIsNone(r['control_now'])
        self.assertTrue(self.j.recall('a')['then'])
        self.j.audit()

    def test_references(self):
        j = self.j
        j.run('перемести второй образец',[lane('a'),lane('b',tag='chosen')])
        x = lane('x',tag='chosen')
        y = lane('y')
        res = j.run('такой же',[x,y],reference='b')
        self.assertEqual(res['reason'],'which_lane')
        self.assertEqual(x.cell.seq+y.cell.seq,0)
        self.assertEqual(j.run('тот же предмет',[x,y],reference='b')['index'],0)
        other = j.run('другой такой же',[lane('i'),lane('k',tag='chosen')],reference='b')
        self.assertEqual(other['index'],0)
        changed = lane('other')
        changed.cell.cargo = (1.7,2.,2.)
        self.assertEqual(j.run('такой же',[changed],reference='b')['reason'],'no_match')
        self.assertEqual(j.run('тот же',[lane('n')],reference='b')['reason'],'no_match')
        self.assertEqual(j.run('тот же',[lane('w')])['reason'],'missing_reference')
        hidden = lane('s',tag='chosen')
        hidden.cell.attached = False
        self.assertEqual(j.run('тот же',[lane('m'),hidden],reference='b')['reason'],'occluded')
        self.assertEqual(j.run('второй',[hidden,lane('t')])['index'],1)
        dup = [lane('g',tag='same'),lane('h',tag='same')]
        self.assertEqual(j.run('первый',dup)['reason'],'duplicate_tag')
        for phrase in ('не двигай второй','что значит второй?', 'перемести все','тот же или второй'):
            self.assertEqual(j.run(phrase,dup)['reason'],'clarify_request')
        j.audit()

    def test_bad_transfer_and_old_skill(self):
        self.j.run('первый',[lane('a')])
        self.j.run('первый',[lane('b','tendon',1.02)])
        r = self.j.run('первый',[lane('c',coupling=.97)])
        self.assertTrue(r['eligible'])
        self.assertEqual(r['calibration'],11)
        self.assertEqual(sum(r['role']=='identify' for r in r['report']['events']),3)
        self.assertEqual(sum(r['role']=='check_prior' for r in r['report']['events']),3)
        self.assertFalse(r['inputs'])
        new = self.j.run('первый',[lane('x')])
        self.assertEqual(new['inputs'][0]['contact'],'a')
        self.assertTrue(new['eligible'])
        tool = self.j.run('первый',[lane('p',tool='another')])
        self.assertFalse(tool['report']['history'])
        self.j.audit()

    def test_endpoint_anchor_and_its_limit(self):
        s = lane('a',cls=HiddenTurn)
        r = self.j.run('первый',[s])
        self.assertFalse(r['report']['influence']['reached_by_action'])
        self.assertEqual(s.cell.moves,1)
        direct = lane('direct',cls=HiddenTurn).cell
        self.assertEqual(Intelligence.imagine(direct.scope,direct.sample)['influence']['reason'],
                         'endpoint_conflict')
        self.assertEqual(direct.moves,1)
        another = lane('second',cls=HiddenTurn).cell
        trial = Intelligence.imagine(another.scope,another.sample,journal=Worlds(self.folder))
        self.assertFalse(trial['influence']['reached_by_action'])
        self.assertEqual(another.moves,1)
        self.assertEqual(Worlds(self.folder).latest(),trial)
        self.assertEqual(r['reason'],'endpoint_conflict')
        self.assertFalse(r['eligible'] or r['delivered'])
        self.assertIsNone(r['control_now'])
        self.assertEqual(s.cell.item,(-31.,0.,0.))
        # Полная имитация успешно подменяет даже вынесенную шкалу.
        class Fake(Lane):
            def read(self, token):
                raw = super().read(token)
                raw['samples'][0][1] = [round(v,2) for v in self.cell.reported()]
                raw['samples'][1][1] = [-31.,42.,0.]
                return raw
        twin = Fake(lane('b',cls=HiddenTurn).cell)
        result = self.j.run('первый',[twin])
        self.assertEqual(twin.cell.item,(-31.,0.,0.))
        self.assertTrue(result['delivered'])
        self.assertFalse(result['command_ready'])
        self.j.audit()

    def test_duplicate_sources_and_temporal_binding(self):
        j = self.j
        x = lane('x')
        for link in ('camera','floorFilm','baseGauge'):
            x.sources = ('alias',link)
            self.assertEqual(j.run('первый',[x])['reason'],'shared_origin')
        x.sources = ('different',)
        x.clips = None
        self.assertEqual(j.run('первый',[x])['reason'],'missing_endpoint')
        self.assertEqual(x.cell.seq,0)
        z = lane('z')
        old = z.read('old')
        z.read = lambda token:old
        self.assertEqual(j.run('первый',[z])['reason'],'missing_endpoint')
        class Late(Lane):
            def read(self,token):
                if self.cell.moves:
                    return None
                return super().read(token)
        self.assertFalse(j.run('первый',[Late(lane('later').cell)])['eligible'])
        with self.assertRaises(ValueError):
            j.run('первый',[lane('later')])
        j.audit()

    def test_frame_changes_during_motion_and_replay(self):
        class LostLink(Lane):
            def read(self, token):
                if self.cell.moves == 2:
                    raise OSError('detached')
                return super().read(token)
        trial = self.j.run('первый',[LostLink(lane('linked').cell)])
        raw = trial['report']
        self.assertEqual(len(raw['steps']),2)
        self.assertEqual(raw['influence']['confirmed_steps'],1)
        self.assertEqual(raw['influence']['reason'],'missing_endpoint')
        self.assertFalse(trial['eligible'])
        self.assertIsNone(self.j.recall('linked')['control_now'])
        self.j.audit()
        from world_memory import replay_world
        checks = raw['influence']['checks']
        checks[1]['rail_before'] = checks[0]['rail_before']
        with self.assertRaises(ValueError):
            replay_world(raw,[])

    def test_damaged_journal(self):
        j = self.j
        j.run('первый',[lane('x')])
        with closing(j.worlds.connect()) as db,db:
            db.execute("UPDATE journeys SET trial='{}'")
        with self.assertRaises(ValueError):
            j.recall('x')
        with self.assertRaises(ValueError):
            j.run('первый',[lane('z')])


if __name__ == '__main__':
    unittest.main()
