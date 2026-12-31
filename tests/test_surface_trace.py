# SPDX-License-Identifier: AGPL-3.0-only
"""Контроль метки поверхности отдельно от датчиков задания."""
from itertools import product
from pathlib import Path
from random import Random
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'BOGOM-INTELLIGENCE'))
from surface_trace import decode, emboss, EDGES, inspect, VERSION
from execution_trace import window
from plan_evidence import digest


class SurfaceTests(unittest.TestCase):
    def test_every_word_with_one_corruption(self):
        for fault in range(-1,6):
            for word in range(8):
                # Намеренно меняем одну из шести пар до выбора момента остановки.
                pads=[bool(word & (1<<i)) for i in range(3)]+[False]
                row=[]
                for i,(a,b) in enumerate(EDGES):
                    raised=(pads[a]!=pads[b])^(i==fault)
                    row.append([2,7 if raised else -2])
                self.assertEqual(decode(row),word)
        for bits in product((False,True),repeat=3):
            word=sum(x<<i for i,x in enumerate(bits))
            for seed in range(4):
                marks=emboss(bits,Random(seed))
                self.assertEqual(decode(marks),word)
                self.assertIsNone(decode(marks[:-1]))

    def test_no_evidence_without_binding(self):
        self.assertIsNone(decode([[True,1]]*6))
        self.assertIsNone(decode([[0,500]]*6))
        self.assertIsNone(decode([[1,1]]))
        address=digest(['hand',window(11,0,'stamp'),0])
        film=dict(key=address,tag='right',attached=True,rows=[emboss([False]*3,Random(2))]*16)
        event=dict(endpoints={address:dict(film=film)},probe_profile=dict(surface=VERSION,excluded=[]),
                   seed=11,forecast='stamp')
        record=dict(subject=dict(plate='right'),execution=dict(requested=[[i,0] for i in range(1,17)]))
        def verdict():
            return inspect(event,('hand',0,0),record)[0]
        self.assertEqual(verdict(),'confirmed')
        film['tag']='other'
        self.assertEqual(verdict(),'contradicted')
        film['tag']='right'
        film['attached']=False
        self.assertEqual(verdict(),'missing')
        film['attached']=True
        event['probe_profile']['excluded'].append('surfaceFilm')
        self.assertEqual(verdict(),'missing')
