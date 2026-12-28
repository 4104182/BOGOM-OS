# SPDX-License-Identifier: AGPL-3.0-only
"""Виртуальный датчик с погрешностью и поперечным прогибом между конечными точками."""
from dataclasses import replace
import math
import random

from world_fixture import WorldCell
from world_model import ZERO,add,delta,scale

LAYOUTS=('near','far','haze','channel','doubt','curved')


class RiskCell(WorldCell):
    def __init__(self,body,session,seed,*,layout='near',noise=0,change='stable'):
        if layout not in LAYOUTS:
            raise ValueError('unknown risk scenario')
        super().__init__(body,session,seed,layout=layout,noise=noise,change=change,tool='flex')
        rng=random.Random(seed+8847)
        self.side=rng.choice((-1,1))
        self.peak=rng.uniform(.093,.112) if layout in ('channel','curved') else 0.
        self.opening=rng.uniform(6.6,7.1)
        self.exact=False
        self.scope=replace(self.scope,goal=(31.,0.,0.),calibration='isolated-curved-mm/1')

    def barriers(self):
        if self.layout in ('channel','doubt'):
            return [('right',(0.,self.opening+20.,0.),(5.,20.,47.)),
                    ('left',(0.,-self.opening-20.,0.),(5.,20.,47.))]
        edge={'near':1.,'far':15.,'haze':1.,'curved':self.opening}[self.layout]
        return [('screen',(0.,self.side*(edge+12.),0.),(5.,12.,44.))]

    def sample(self,q):
        original=q
        if q.mode=='inspect':
            if q.signal!=ZERO:
                raise ValueError('inspection moved actuator')
            q=replace(q,mode='scan')
            self.exact=self.layout in ('near','far')
        before=(self.hand,self.item)
        reading=super().sample(q)
        power=math.dist(q.signal,ZERO)**2
        peaks=[self.peak*power,.78*self.peak*power] if q.mode in ('probe','advance') else [0.,0.]
        if q.mode=='advance':
            # Другой алгоритм проверки. Тело выгибается между концами шага.
            for k,(a,b,half) in enumerate(zip(before,(self.hand,self.item),(self.half,self.cargo))):
                for i in range(1,64):
                    t=i/64
                    point=list(add(a,scale(delta(b,a),t)))
                    point[1]+=self.side*peaks[k]*math.sin(math.pi*t)
                    if (any(abs(x)+r>=50 for x,r in zip(point,half)) or
                            any(all(abs(x-c)<=r+h+.06 for x,c,r,h in zip(point,w,half,size))
                                for _,w,size in self.barriers())):
                        self.hand,self.item=before
                        self.moves-=1
                        raise ValueError('curved interlock')
        widths={name:0. for name,_,_ in self.barriers()}
        if self.layout in ('near','far','haze') and not self.exact:
            for name,lo,hi in reading.tracks:
                if name=='screen':
                    lo[1],hi[1]=self.side*20.-12.,self.side*20.+12.
                    widths[name]=7.
        if self.layout=='doubt':
            widths={name:4.5 for name in widths}
        sources=['range','depthScale'] if self.exact else ['front','imageScale']
        channel=dict(radius=widths,excursion=peaks,refinable=any(widths.values()),dependencies=sources)
        return replace(reading,query=original,uncertainty=channel)
