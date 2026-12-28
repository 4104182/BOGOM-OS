# SPDX-License-Identifier: AGPL-3.0-only
"""Границы обмена между памятью объёмов, адаптером и виртуальным телом."""
from pathlib import Path
import math
import os
import struct
import unittest
import sys
import json
import tempfile
import zlib
import base64

base=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(base/v) for v in ('BOGOM-CORE/v2','BOGOM-ADAPT','BOGOM-CONNECTORS/ROS2',
               'BOGOM-VISION','BOGOM-MOTION','BOGOM-INTELLIGENCE','BOGOM-TOUCH')]
from cloud_recognition import features,CloudReader
from volume_match import clusters,signature,VolumeMatch
from spatial_decoder import Decoder,surface,matrix,token_name
from joint_observer import JointObserver,describe
from observed_device import inventory
from virtual_pick import waypoints,PickEvidence
from virtual_lab import description,AXES,check_target
from body_skills import Body
from sorting_task import sorting_plan
from types import SimpleNamespace as Record

class Connection(unittest.TestCase):
    def setUp(self):
        self.sensor=JointObserver(description(),'stand',100)
        self.sensor.read('stand',AXES,(0.,0.,.1,.03),(),10,11,30)

    def test_description(self):
        info=inventory(self.sensor,31,True)
        self.assertEqual(len(info['joints']),4)
        self.assertFalse(info['command_ready'])
        self.assertFalse(any(c['command_ready'] or c['existing_read'] for c in info['channels']))
        for xml in ('<robot>', '<!DOCTYPE x>'+description(),description().replace('name="gap"','name="x"'),
                    description().replace('velocity=".8"','velocity="nan"'),
                    description().replace('parent link="base"','parent link="z"')):
            with self.assertRaises(ValueError):describe(xml)

    def test_reorder(self):
        r=self.sensor.read('stand',AXES[::-1],(.04,.08,-.2,.1),(1.,0.,0.,0.),20,20,45)
        self.assertEqual(r.positions,(.1,-.2,.08,.04))
        self.assertEqual(r.effort[-1],1.)

    def test_fail_closed(self):
        for index,bad in ((0,'next'),(1,('x','x','z','gap')),(2,[0]*3),(2,[0,0,.1,math.nan]),
                          (2,[0,0,.1,.6]),(3,[0,0,0,6]),(4,10),(5,5),(5,400),(6,400)):
            with self.subTest(index=index,bad=bad):
                self.setUp()
                args=['stand',AXES,[0.,0.,.1,.05],[],20,25,40]
                args[index]=bad
                with self.assertRaises(ValueError):self.sensor.read(*args)
                self.assertIsNone(self.sensor.sample)
                with self.assertRaises(ValueError):self.sensor.read('stand',AXES,[0.,0.,.1,.05],[],50,50,53)

    def test_sequence_and_expiry(self):
        r=Record(header=Record(frame_id='env_1',stamp=Record(sec=1,nanosec=0)),joint_names=list(AXES),
                 points=[Record(positions=[0.,0.,.1,.04],velocities=[],accelerations=[],effort=[],
                                 time_from_start=Record(sec=1,nanosec=0))])
        self.assertEqual(check_target(r,'env',1,10**9)[2],.1)
        for args in (('env',2,10**9),('other',1,10**9),('env',1,2*10**9)):
            with self.assertRaises(ValueError):check_target(r,*args)
        r.points[0].positions[0]=float('inf')
        with self.assertRaises(ValueError):check_target(r,'env',1,10**9)

    def test_motion_permission(self):
        physical=Body('physical','robot',1)
        with self.assertRaises(ValueError):waypoints(physical,(0.,0.,.05),(.2,.2),.07)
        with self.assertRaises(ValueError):PickEvidence(physical)
        obj=Body('virtual','stand',1)
        proof=PickEvidence(obj)
        with self.assertRaises(ValueError):proof.verify(obj,(0.,0.,0.),(0.,0.))
        with self.assertRaises(ValueError):proof.observe(obj,'lift',[0]*4,[0]*4,True)
        self.assertEqual(len(waypoints(obj,(0.,0.,.04),(.2,.2),.07)),8)

    def test_goals(self):
        plan=sorting_plan('Положи яблоки в коробку которая справа, а груши в коробку которая слева')
        self.assertEqual(plan,(('apple','right'),('pear','left')))
        for command in ('Не положи яблоко вправо и груши влево','Сложи всё',
                        'Положи груши влево и груши вправо','Положи яблоки влево, а груши влево',
                        'Если положи яблоко вправо и грушу влево', 'Положи яблоко влево и грушу вправо?'):
            with self.assertRaises(ValueError):sorting_plan(command)

class Geometry(unittest.TestCase):
    def test_closed_surface(self):
        n=15
        values=[sum((u-7)**2 for u in (x,y,z))-25.5 for x in range(n) for y in range(n) for z in range(n)]
        vertices,faces=surface(values,n)
        edges={}
        for tri in faces:
            for a,b in zip(tri,tri[1:]+tri[:1]):
                key=tuple(sorted((a,b)))
                edges[key]=edges.get(key,0)+1
        self.assertEqual(set(edges.values()),{2})
        self.assertEqual(len(vertices)-len(edges)+len(faces),2)
        for bad in ([1.]*n**3,[math.nan]*n**3,[-1.]*n**3):
            with self.assertRaises(ValueError):surface(bad,n)

    def test_all_cell_signs(self):
        # Все непустые заполнения восьми углов. Положительные поля вокруг
        # центральной ячейки позволяют проверить замкнутость без допущений о краях.
        for mask in range(1,256):
            data=[1.0]*64
            for i in range(8):
                if mask & (1<<i):
                    data[21+(i&1)+4*((i>>1)&1)+16*(i>>2)]=-1.
            points,faces=surface(data,4)
            around=[{} for _ in points]
            volume=0
            for a,b,c in faces:
                x,y,z=points[a]
                u,v,w=points[b]
                i,j,k=points[c]
                volume+=x*(v*k-w*j)+y*(w*i-u*k)+z*(u*j-v*i)
                for m,r,t in ((a,b,c),(b,c,a),(c,a,b)):
                    self.assertNotIn(r,around[m],mask)
                    around[m][r]=t
            self.assertGreater(volume,0,mask)
            for cycle in around:
                start=q=next(iter(cycle))
                while q in cycle:
                    q=cycle.pop(q)
                self.assertEqual(start,q,mask)
                self.assertFalse(cycle,mask)

    def test_tensor(self):
        def pack(data):return base64.b64encode(zlib.compress(data)).decode()
        with self.assertRaises(ValueError):matrix(pack(struct.pack('<f',math.nan)),1,1)
        with self.assertRaises(ValueError):matrix(pack(b'\0'*120),2,3)
        with self.assertRaises(ValueError):token_name('../demo')
        with self.assertRaises(ValueError):token_name('name~0')
        with tempfile.TemporaryDirectory() as work:
            path=Path(work)/'weights'
            doc=dict(format='bogom-sdf-1',hidden=1,latent=1,frequencies=2,
                     projection=pack(struct.pack('<ff',1.,0.)),readout=pack(struct.pack('<16f',*range(16))),
                     concepts=dict(test=dict(support=1,codes=[[0.],[1.]])))
            path.write_text(json.dumps(doc))
            net=Decoder(path)
            a=net.spectrum('test');b=net.spectrum('test~2')
            self.assertEqual(net.spectrum('test','test~2',100),b)
            self.assertNotEqual(a,b)
            with self.assertRaises(ValueError):net.code('test~3')
            with self.assertRaises(ValueError):net.spectrum('test','test',101)

    def test_rotation(self):
        cloud=[(.03*math.sin(i),i*.0001,.05*math.cos(i)) for i in range(1200)]
        moved=[(z+.3,y+.1,-x+.2) for x,y,z in cloud]
        f=features(cloud)
        self.assertEqual(len(f),256)
        self.assertLess(max(abs(a-b) for a,b in zip(f,features(moved))),1e-8)
        self.assertEqual(len(clusters(cloud+moved)),2)
        self.assertIsNone(VolumeMatch({'left':cloud,'right':moved}).identify(cloud))
        for bad in ([(0.,1.,0.)]*500,[(math.nan,1.,2.)]*400,[]):
            with self.assertRaises(ValueError):features(bad)
            with self.assertRaises(ValueError):signature(bad)

if __name__=='__main__':unittest.main()
