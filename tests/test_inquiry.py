# SPDX-License-Identifier: AGPL-3.0-only
"""Условия открытия измерения, проверка версии и независимости источника."""
from contextlib import closing
from pathlib import Path
import json
import random
import sys
import tempfile
import unittest

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'BOGOM-INTELLIGENCE'))
from contact_inquiry import Knowledge,advance,calibrate,investigate
from inquiry_fixture import ContactCell,examples
from inquiry_memory import Inquiries,replay_contact,_load
from intelligence import Intelligence
from knowledge_search import FIT,SELECT,CONFIRM,SIZE,WORDS,confirm,propose,programs
from experiment_memory import encode


def artificial(hidden,reverse=False,unrelated=False):
    """Метод не видит названия информативного слова. Остальные каналы — помеха."""
    rng=random.Random(44)
    data=[]
    for i in range(SIZE):
        x=[rng.random()/10 for _ in range(6)]
        value=rng.random()
        sign=-1 if reverse and i>=FIT+SELECT else 1
        effects=[sign*(value-.5),.01]
        signals={w:[rng.random(),rng.random()] for w in WORDS}
        if not unrelated:
            signals[hidden][0]=value
        data.append(dict(key=str(i),x=x,y=effects,signals=signals))
    return data


def discover(rows):
    plan=propose(rows[:-CONFIRM])
    keep=programs(plan)
    exam=[dict(row,signals={w:row['signals'][w] for w in keep}) for row in rows[-CONFIRM:]]
    return plan,confirm(plan,exam)


class DiscoveryTests(unittest.TestCase):
    def test_synthesises_unexpected_order_and_separates_goals(self):
        for hidden in ('pspr','rspp'):
            plan,report=discover(artificial(hidden))
            self.assertEqual(programs(plan),[hidden])
            a,b=report['channels']
            self.assertEqual(a['status'],'discovered')
            self.assertEqual(a['model']['word'],hidden)
            self.assertEqual(b['status'],'sufficient')
            self.assertIsNone(b['model']['word'])

    def test_failed_confirmation_does_not_change_frozen_program(self):
        a,b=discover(artificial('pspr'))
        c,d=discover(artificial('pspr',reverse=True))
        self.assertEqual(a,c)
        self.assertEqual(b['frozen'],d['frozen'])
        self.assertEqual(d['channels'][0]['status'],'insufficient')
        self.assertIsNone(d['channels'][0]['model'])

    def test_no_useful_information_no_numeric_prediction(self):
        _,r=discover(artificial('pp',unrelated=True))
        self.assertEqual(r['channels'][0]['status'],'insufficient')
        self.assertIsNone(r['channels'][0]['model'])

    def test_repeated_object_cannot_confirm_itself(self):
        data=artificial('rpps')
        data[-1]['key']=data[0]['key']
        with self.assertRaises(ValueError):
            discover(data)

    def test_no_extra_measurement_when_base_suffices(self):
        rows=[dict(key=str(k),x=[0]*6,y=[.1,.02],signals={}) for k in range(SIZE)]
        plan,result=discover(rows)
        self.assertFalse(programs(plan))
        self.assertEqual([q['status'] for q in result['channels']],['sufficient','sufficient'])


class KnowledgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive=calibrate('hand',examples('hand',102000))
        cls.book=Knowledge(cls.archive)

    def run_one(self,k,regime='normal',state=None,shared=False):
        c=ContactCell('hand',381227,'s'+str(k),regime=regime,shared=shared,noise=k*42)
        r=investigate(self.book,c.station,321+k,c.read,state)
        self.assertFalse(r['command_ready'])
        self.assertIsNone(r['authorship'])
        replay_contact(self.book,r,state)
        return r,advance(state,r)

    def test_forecast_does_not_know_next_load(self):
        a,_=self.run_one(0)
        b,_=self.run_one(0,'surface')
        self.assertEqual(a['primary']['packets'][:8],b['primary']['packets'][:8])
        self.assertEqual(a['signals'],b['signals'])
        self.assertEqual(a['forecast'],b['forecast'])
        self.assertNotEqual(a['decision']['values'],b['decision']['values'])
        self.assertEqual(a['forecast']['after_contacts'],8)
        self.assertEqual(len(a['forecast']['words']),2)
        self.assertTrue(b['requires_check'])
        self.assertTrue(b['decision']['independent'])

    def test_cache_restore_never_assumes_third_surface_is_first(self):
        for regimes,expected in [(('normal','surface','normal'),['initial','revised','restored']),
                                 (('normal','surface','third'),['initial','revised','revised']),
                                 (('normal','normal'),['initial','confirmed'])]:
            state=None
            for k,regime in enumerate(regimes):
                r,state=self.run_one(k,regime,state)
                self.assertEqual(r['decision']['status'],expected[k])
                if k:
                    self.assertFalse(r['signals'])
                if expected[k] in ('restored','revised'):
                    self.assertTrue(r['decision']['independent'])
            self.assertEqual(state['active'],2 if regimes[-1]=='third' else 0)

    def test_shared_source_blocks_only_current_context(self):
        _,prior=self.run_one(0)
        r,state=self.run_one(1,'surface',prior,True)
        self.assertEqual(r['decision'],dict(status='defer',reason='dependent'))
        self.assertTrue(state['blocked'])
        self.assertEqual(state['versions'],prior['versions'])
        restored,_=self.run_one(2,'normal',state)
        self.assertEqual(restored['forecast']['values'],[None,None])
        self.assertEqual(restored['decision']['status'],'restored')
        c=ContactCell('hand',381228,'next')
        with self.assertRaisesRegex(ValueError,'wrong prior'):
            investigate(self.book,c.station,100,c.read,state)
        self.assertFalse(c.devices)

    def test_conflicting_second_measurement_does_not_create_new_version(self):
        _,prior=self.run_one(0)
        other=ContactCell('hand',381227,'repeat',regime='third')
        first=ContactCell('hand',381227,'repeat',regime='surface')
        def read(q):
            return (other if q.get('instrument')==1 else first).read(q)
        r=investigate(self.book,first.station,101,read,prior)
        self.assertEqual(r['decision'],dict(status='defer',reason='disagreement'))
        self.assertEqual(advance(prior,r)['versions'],prior['versions'])

    def test_unknown_calibration_or_leaked_target_is_rejected(self):
        c=ContactCell('hand',102005,'held')
        with self.assertRaisesRegex(ValueError,'context'):
            Intelligence.inquire(self.book,c.station,100,c.read)
        self.assertFalse(c.devices)
        data=json.loads(encode(self.archive))
        data['rows'][2]['y'][0]+=.08
        with self.assertRaises(ValueError):
            Knowledge(data)

    def test_control_with_same_inputs_and_frozen_transfer(self):
        normal,_=self.run_one(0)
        c=ContactCell('hand',381227,'s0')
        simple=investigate(self.book,c.station,321,c.read,method='nearest')
        self.assertEqual(normal['signals'],simple['signals'])
        self.assertEqual(normal['primary']['packets'],simple['primary']['packets'])
        self.assertFalse(simple['command_ready'])

    def test_return_and_wrong_frame_ignored(self):
        for defect in ('return','mismatch','nan'):
            c=ContactCell('hand',381227,'bad')
            def read(q):
                answer=c.read(q)
                if q['kind']=='pulse':
                    if defect=='return':
                        answer['reset']=False
                    elif defect=='mismatch':
                        answer['request']['body']='parallel'
                    else:
                        answer['signals'][q['words'][0]][0]=float('nan')
                return answer
            with self.assertRaises(ValueError):
                Intelligence.inquire(self.book,c.station,100,read)
            self.assertEqual(c.devices[0].cell.seq,8)

    def test_no_imagined_evidence_or_mutated_future(self):
        r,_=self.run_one(0)
        with self.assertRaises(ValueError):
            replay_contact(self.book,dict(r,source='imagined'))
        with self.assertRaises(ValueError):
            advance(None,dict(r,source='imagined'))
        with self.assertRaises(ValueError):
            advance(advance(None,r),r)
        r['forecast']['values'][0]+=1
        with self.assertRaises(ValueError):
            replay_contact(self.book,r)

    def test_restart_and_duplicate_protection(self):
        with tempfile.TemporaryDirectory() as work:
            j=Inquiries(work)
            b=j.knowledge('hand',examples('hand',102000))
            for k,regime in enumerate(('normal','surface','normal')):
                c=ContactCell('hand',381227,'test'+str(k),regime=regime,noise=k)
                r=Intelligence.inquire(b,c.station,101+k,c.read,journal=j)
                self.assertEqual(Inquiries(work).latest(),r)
                with self.assertRaisesRegex(ValueError,'repeated'):
                    j.study(b,c.station,101+k,lambda q:self.fail('duplicate reached device'))
            _load.cache_clear()
            self.assertEqual(Inquiries(work).latest()['decision']['status'],'restored')
            with closing(j.connect()) as db,db:
                db.execute("UPDATE contacts SET payload='{}' WHERE id=2")
            with self.assertRaisesRegex(ValueError,'changed contact'):
                j.latest()
