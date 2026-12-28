# SPDX-License-Identifier: AGPL-3.0-only
"""Предсказания до измерений, независимые каналы и память виртуальной сцены."""
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import copy
import math
import sys
import tempfile
import unittest

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'BOGOM-INTELLIGENCE'))
from desktop_prediction import DesktopPrediction
from intelligence import Intelligence
from world_fixture import WorldCell
from world_memory import Worlds,replay_world
from world_model import Scope,Box,Scene,Dynamics,AXES,clear,plan,GOAL_TOLERANCE,ERROR
from world_session import Session
from world_dialogue import answer_world


def run(change='stable',layout='wall',body='parallel'):
    c=WorldCell(body,'trial',444,layout=layout,change=change,noise=867)
    return Intelligence.imagine(c.scope,c.sample)


class WorldTests(unittest.TestCase):
    def test_forecast_exists_before_motion_and_is_not_observation(self):
        c=WorldCell('tendon','exam',789)
        s=Session(c.scope)
        plans=[]
        def sensor(q):
            row=s.events[-1]
            self.assertNotIn('reading',row)
            if q.mode=='advance':
                path=row['plan']['selected']['rollout']
                plans.append((row['forecast']['item_end'],len(path)))
                self.assertEqual(q.signal,path[0]['signal'])
                self.assertLess(math.dist(path[-1]['item'],c.scope.goal),GOAL_TOLERANCE)
            return c.sample(q)
        r=s.run(sensor)
        self.assertGreater(plans[0][1],1)
        self.assertEqual(len(plans),len(r['steps']))
        self.assertFalse(r['command_ready'])
        self.assertLess(r['distance_mm'],GOAL_TOLERANCE)
        with self.assertRaises(ValueError):
            s.run(sensor)

    def test_full_path_for_hand_and_cargo(self):
        hand=Box('self',(-12,0,9),(1,1,1))
        item=Box('payload',(-12,0,0),(1,1,1))
        obstacle=Box('sheet',(0,0,9),(.01,2,1))
        goal=(12,0,0)
        self.assertTrue(clear(item,item.center,goal,[obstacle]))
        self.assertFalse(clear(hand,hand.center,(12,0,9),[obstacle]))
        decision=plan(Scene(hand,item,(obstacle,)),Dynamics(AXES,AXES),goal)
        self.assertEqual(decision['options'][0]['rejected'],'body')
        self.assertNotEqual(decision['selected']['via'],'direct')

    def test_replan_appearing_wall_and_stop_if_blocked(self):
        r=run(layout='arriving')
        self.assertEqual(r['status'],'reached')
        self.assertEqual(len(r['scene_updates']),1)
        routes=[e['plan']['selected']['via'] for e in r['events'] if 'plan' in e]
        self.assertEqual(routes[0],'direct')
        self.assertNotEqual(routes[2],'direct')
        r=run(layout='blocked')
        self.assertEqual((r['status'],r['steps'],r['reason']),('stopped',[],'no clear route'))

    def test_separate_repairs_and_blind_directions(self):
        for kind,parts in [('motor',['body']),('contact',['contact']),('hidden',['body']),
                           ('both',['body','contact']),('compensated',['body','contact'])]:
            with self.subTest(kind=kind):
                r=run(kind,layout='open')
                self.assertEqual(r['status'],'reached')
                change,=r['changes']
                self.assertEqual(change['replaced'],parts)
                self.assertGreater(change['old_max_mm'],ERROR)
                self.assertLess(change['new_max_mm'],ERROR)
                old,new=r['versions']
                for link,key in [('body','arm'),('contact','contact')]:
                    self.assertEqual(old['model'][key]==new['model'][key],link not in parts)
                fresh=r['events'][new['tests_from']-1:new['tests_through']]
                self.assertEqual(len(fresh),3)
                for e in fresh:
                    self.assertEqual(e['role'],'independent_test')
                if kind=='compensated':
                    event=r['events'][r['steps'][2]-1]
                    self.assertLess(event['error']['end'],ERROR)
                    self.assertGreater(event['error']['body'],ERROR)
                if kind=='hidden':
                    self.assertEqual(change['reason'],'audit')

    def test_single_disturbance_and_return(self):
        r=run('gust')
        self.assertEqual(r['changes'][0]['replaced'],[])
        self.assertEqual(r['versions'][0]['model'],r['versions'][-1]['model'])
        r=run('return')
        self.assertEqual(len(r['changes']),2)
        self.assertEqual(r['versions'][0]['origin'],r['versions'][-1]['origin'])
        self.assertTrue(r['versions'][-1]['reused'])

    def test_invalid_load_or_motion_does_not_teach(self):
        with tempfile.TemporaryDirectory() as d:
            journal=Worlds(d)
            for failure in ('camera','support','ghost','singular','nonlinear'):
                c=WorldCell('hand','rejected',44,change=failure)
                with self.assertRaises(ValueError):
                    Intelligence.imagine(c.scope,c.sample,journal=journal)
            self.assertIsNone(journal.latest())

    def test_wrong_sensor_or_missing_target(self):
        for defect in ('sequence','session','marks','nan','stuck'):
            c=WorldCell('parallel','session',555)
            def invalid(q):
                r=c.sample(q)
                if defect=='sequence':
                    return replace(r,query=replace(q,sequence=0))
                if defect=='session':
                    return replace(r,query=replace(q,session='other'))
                if defect=='marks':
                    return replace(r,tracks=[b for b in r.tracks if b[0]!='sample'])
                if defect=='nan':
                    return replace(r,witness=[math.nan,0,0])
                return replace(r,encoder=[0,0,0]) if q.mode=='advance' else r
            with self.assertRaises(ValueError):
                Intelligence.imagine(c.scope,invalid)
        with self.assertRaises(ValueError):
            Scope('s','body','t','target',(0,1,2),mode='physical')

    def test_replay_recomputes_choices_and_predictions(self):
        r=run('motor')
        replay_world(r,[])
        for field in ('forecast','plan','error','reading'):
            changed=copy.deepcopy(r)
            changed['events'][r['steps'][0]-1][field]={}
            with self.assertRaises((ValueError,TypeError)):
                replay_world(changed,[])

    def test_reopen_history_retest_and_separate_bodies(self):
        with tempfile.TemporaryDirectory() as d:
            def episode(k,body='parallel',tool='slide',layout='wall',seed=42):
                c=WorldCell(body,'s'+str(k),seed,tool=tool,layout=layout,noise=k)
                r=Intelligence.imagine(c.scope,c.sample,journal=Worlds(d))
                self.assertEqual(Worlds(d).latest(),r)
                return r
            a=episode(1)
            self.assertEqual(episode(2,body='hand')['history'],[])
            self.assertEqual(episode(3,tool='other')['history'],[])
            for k in range(4,9):
                b=episode(k)
                self.assertEqual(b['versions'][0]['origin'],a['versions'][0]['origin'])
            c=episode(9,seed=835)
            self.assertFalse(c['versions'][0]['reused'])
            episode(10,layout='blocked')
            self.assertEqual(episode(11)['history'][0]['origin'],c['versions'][0]['origin'])
            with closing(Worlds(d).connect()) as db,db:
                db.execute("UPDATE runs SET record='{}' WHERE session='s11'")
            with self.assertRaises(ValueError):
                Worlds(d).latest()

    def test_stale_writer(self):
        with tempfile.TemporaryDirectory() as d:
            j=Worlds(d)
            c=WorldCell('parallel','outer',811)
            inner=WorldCell('parallel','inner',811)
            def nested(q):
                if q.sequence==1:
                    j.study(inner.scope,inner.sample)
                return c.sample(q)
            with self.assertRaisesRegex(ValueError,'concurrent'):
                j.study(c.scope,nested)
            self.assertEqual(j.latest()['scope']['session'],'inner')

    def test_no_launch_by_question_quote_pause_or_denial(self):
        with tempfile.TemporaryDirectory() as d:
            brain=SimpleNamespace(enabled=True,phase='paused',folder=Path(d))
            action='построй модель мира'
            self.assertIn('приостановлено',answer_world(brain,action,action))
            brain.phase='learning'
            self.assertIn('прямую команду',answer_world(brain,action+'?',action))
            self.assertIsNone(answer_world(brain,'«'+action+'»',action))
            self.assertIsNone(answer_world(brain,'не '+action,'не '+action))
            self.assertFalse(list(Path(d).iterdir()))

    def test_live_projection_corrects_turn_without_crossing_spaces(self):
        model=DesktopPrediction()
        p=SimpleNamespace(screen_key='1',revision=0)
        obj=dict(id=14,r=.3,p=[4,5,6])
        def update(t,x,touch=False):
            p.sample=(100,x,.5,.4,.4)
            model.update(t,p,[obj],touch)
        update(0,.1)
        obj['p'][2]=7
        update(.1,.2)
        self.assertAlmostEqual(model.body.forecast()[0],.45)
        self.assertAlmostEqual(next(iter(model.objects.values())).forecast()[2],9.5)
        update(.2,.15)
        self.assertLess(model.body.forecast()[0],.15)
        self.assertEqual(model.body.corrections,1)
        update(.3,.2,True)
        self.assertIsNone(model.body.forecast())
        update(2,.2)
        self.assertIsNone(model.body.forecast())
        p.screen_key='2'
        update(2.1,.3)
        self.assertIsNone(model.body.forecast())
        p.revision+=1
        update(2.2,.3)
        self.assertIsNone(model.body.forecast())
        p.sample=None
        model.update(2.3,p,[],False)
        self.assertFalse(model.objects)
        self.assertIsNone(model.body)
