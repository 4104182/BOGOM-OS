# SPDX-License-Identifier: AGPL-3.0-only
"""Границы наблюдений, запрет переноса разрешений и обратная связь."""
import math
import sqlite3
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/name) for name in (
    'BOGOM-CORE/v2','BOGOM-MEMORY/v2','BOGOM-TOUCH','BOGOM-MOTION')]
from body_skills import Body
from grip_monitor import GripMonitor
from object_memory import Condition, HandlingSpec, ObjectView, ObjectHistory
from object_handling import require_virtual


class ObjectTests(unittest.TestCase):
    def setUp(self):
        self.body=Body('virtual','grip','session-1')
        self.obj=ObjectView('v1','item','t1',1,(0.,0.,.04),(.08,.08,.08),.5,.25,1)
        self.spec=HandlingSpec(self.obj,Condition('empty',False,False,'fixture'),
                               'grip','session-1','pads-v1',.6,.0028,True)

    def test_expiry_and_tracking(self):
        self.assertIs(require_virtual(self.body,self.obj,self.spec,2),self.spec)
        for obj in (replace(self.obj,track='t2'),replace(self.obj,revision=2),
                    replace(self.obj,model='v2'),replace(self.obj,code='other')):
            with self.assertRaises(ValueError):
                require_virtual(self.body,obj,self.spec,3)
        for t in (0,500000001,math.nan):
            with self.assertRaises(ValueError):
                require_virtual(self.body,self.obj,self.spec,t)

    def test_unknown_never_authorizes(self):
        with self.assertRaises(ValueError):
            require_virtual(self.body,self.obj,None,2)
        for spec in (replace(self.spec,session='other'),replace(self.spec,body_id='other'),
                     replace(self.spec,state=Condition('empty',False,False,'reported'))):
            with self.assertRaises(ValueError):
                require_virtual(self.body,self.obj,spec,2)
        with self.assertRaises(ValueError):
            require_virtual(Body('physical','grip','session-1'),self.obj,self.spec,2)
        for v in (replace(self.obj,distance=.9),replace(self.obj,margin=.01)):
            with self.assertRaisesRegex(ValueError,'another view'):
                require_virtual(self.body,v,replace(self.spec,view=v),2)

    def test_condition_is_independent_of_shape(self):
        require_virtual(self.body,self.obj,self.spec,2,invert=True)
        for state in (Condition('liquid',False,False,'fixture'),Condition('unknown',None,False,'fixture'),
                      Condition('loose',None,False,'fixture'),Condition('solid',None,True,'fixture'),
                      Condition('empty',False,None,'fixture')):
            restricted=replace(self.spec,state=state)
            require_virtual(self.body,self.obj,restricted,2)
            with self.assertRaises(ValueError):
                require_virtual(self.body,self.obj,restricted,2,invert=True)
        with self.assertRaises(ValueError):
            require_virtual(self.body,self.obj,replace(self.spec,allow_inversion=False),2,invert=True)

    def test_nonfinite_and_fake_numbers(self):
        for x in (True,0.,-1.,math.nan,math.inf,None):
            with self.assertRaises(ValueError):
                replace(self.obj,size_m=(.1,.1,x))
            with self.assertRaises(ValueError):
                replace(self.spec,force_limit_n=x)
        with self.assertRaises(ValueError):
            Condition('liquid',1,None,'fixture')

    def test_contact_is_not_strength(self):
        g=GripMonitor(self.spec,.0001)
        self.assertIsNone(g.slope)
        g.read('close',.0798,.10)
        g.read('close',.0795,.25)
        self.assertAlmostEqual(g.slope,500)
        self.assertIsNone(g.summary()['strength_n'])
        self.assertEqual(g.next_gap(.0795),.0795)
        with self.assertRaisesRegex(ValueError,'lost grip'):
            g.read('lift',.0795,.03)
        with self.assertRaises(ValueError):
            g.next_gap(.0795)

    def test_stops_latch(self):
        for gap,force in ((.079,.61),(.079,.60),(.076,.1),(.08,None),(.08,math.nan),(.079,-1.)):
            g=GripMonitor(self.spec,.0001)
            with self.assertRaises(ValueError):
                g.read('close',gap,force)
            with self.assertRaises(ValueError):
                g.read('close',.079,.25)

    def test_experience_scoped_and_persistent(self):
        path=tempfile.TemporaryDirectory()
        self.addCleanup(path.cleanup)
        db=Path(path.name)/'test.sqlite'
        history=ObjectHistory(db)
        try:
            history.record(self.spec,'placed',.36,.0006,600.)
            with self.assertRaises(sqlite3.IntegrityError):
                history.record(self.spec,'placed',.36,.0006,600.)
        finally:
            history.close()
        history=ObjectHistory(db)
        self.addCleanup(history.close)
        other=replace(self.spec,session='session-2')
        step,n=history.cautious_step(other,.00015)
        self.assertEqual(n,1)
        self.assertLess(step,.00015)
        for v in (replace(other,calibration='pads-v2'),replace(other,state=Condition('liquid',False,False,'fixture')),
                  replace(other,view=replace(self.obj,model='v2')),replace(other,body_id='other')):
            self.assertEqual(history.cautious_step(v,.00015),(.00015,0))
        history.record(other,'lost grip',.28,.0006,470.)
        self.assertEqual(history.cautious_step(other,.00015),(.000075,0))
        with self.assertRaises(ValueError):
            history.record(replace(other,session='session-3'),'placed',.8,.0006,600.)

    def test_init_closes_sqlite_connection_on_error(self):
        from unittest import mock

        fake_db = mock.MagicMock()
        fake_db.executescript.side_effect = sqlite3.DatabaseError('corrupt')
        with mock.patch('object_memory.sqlite3.connect', return_value=fake_db):
            with self.assertRaises(sqlite3.DatabaseError):
                ObjectHistory(':memory:')
        fake_db.close.assert_called_once()
