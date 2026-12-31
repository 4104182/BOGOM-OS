# SPDX-License-Identifier: AGPL-3.0-only
"""Изолированные расходящиеся отклики на слабую пробу. Истинные параметры остаются здесь."""
from dataclasses import asdict,replace
import math
import random

from causal_study import Request
from contact_transfer import BODIES
from experiment_fixture import Gripper,Insert,anonymous_cloud,scan
from knowledge_search import WORDS


class ContactCell:
    def __init__(self,body,seed,session,*,material=None,noise=0,regime='normal',shared=False):
        self.body=body
        self.points=list(anonymous_cloud(seed))
        self.station=scan(session,'blind',self.points)
        self.material=material or Insert.draw(seed+500)
        self.noise=seed+900+noise
        self.regime=regime
        self.shared=shared
        self.devices={}
        self.probes=set()
        self.observation=None

    def pulse(self,word):
        # Каждое слово начинается с одинакового состояния виртуальной накладки.
        # Нажатие, сдвиг и разгрузка имеют разное время установления.
        n,t=.024,.006
        for key in word:
            if key=='p':
                n+=.64*(.17-n)
                t*=.86
            elif key=='s':
                t+=.81*(.089-t)
                n*=.95
            elif key=='r':
                n=.024+.28*(n-.024)
                t*=.21
        b=BODIES[self.body]
        spread=.5-sum(f*f for f in b.shares)
        obj=self.material
        ratio=n/(obj.stiffness*(1+.25*spread))
        deformation=2*ratio/(1+math.sqrt(1+4*obj.curvature*ratio))
        slip=max(0.,t-n*obj.friction*(1+.45*spread))*obj.compliance
        rng=random.Random(str(self.noise)+word)
        return [max(0.,deformation*1000+rng.uniform(-.002,.002)),
                max(0.,slip*1000+rng.uniform(-.0008,.0008))]

    def read(self,q):
        if q['session']!=self.station.session or q['body']!=self.body:
            raise ValueError('wrong fixture')
        if q['kind'] in ('pulse','survey'):
            words=q['words']
            if (self.probes or not words or not set(words)<=set(WORDS)
                    or len(set(words))!=len(words) or self.devices[0].cell.seq!=(16 if q["kind"]=="survey" else 8)):
                raise ValueError('invalid pulse series')
            self.probes.update(words)
            return dict(request=q,signals={w:self.pulse(w) for w in words},reset=True)
        index=q['instrument']
        if q['kind']!='contact' or index not in (0,1):
            raise ValueError('unknown instrument')
        if index not in self.devices:
            self.devices[index]=Gripper(self.station,self.points,self.material,
                                    self.noise+index*37391,self.body,self.regime,
                                    instrument=index,observation=self.observation)
        device=self.devices[index]
        request=Request(**q['request'])
        # Третий режим меняет отклик только при проверочной нагрузке.
        if self.regime=='third':
            device.insert=(replace(self.material,stiffness=self.material.stiffness*2.7,
                           friction=self.material.friction*.55) if request.cell==3 else self.material)
        p=device.sample(request)
        source=['cameraA','gaugeA'] if index==0 else ['cameraB','gaugeA' if self.shared else 'gaugeB']
        return dict(request=q,packet=asdict(p),dependencies=source)


def examples(body,start):
    def generate(i):
        k=start+i
        cell=ContactCell(body,k,'example'+str(k))
        return cell.station,k+100,cell.read
    return generate
