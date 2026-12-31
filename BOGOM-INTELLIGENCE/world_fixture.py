# SPDX-License-Identifier: AGPL-3.0-only
"""Изолированная ячейка с кареткой и механической передачей к держателю образца."""
from dataclasses import dataclass
import secrets
import math
import random

from contact_transfer import BODIES
from surface_trace import emboss
from world_model import Scope,Query,Reading,ZERO,STEP,add,scale,delta


# Полуширина механического зазора в мм только для этой виртуальной ячейки.
GATE=.02


@dataclass
class Carrier:
    """Метка закреплена на экземпляре, отдельно от названия в канале камеры."""
    serial: str
    center: tuple


class WorldCell:
    @property
    def item(self):
        return self.payload.center

    @item.setter
    def item(self, center):
        self.payload.center = center

    def markers(self):
        """Отдельный датчик на основании. Округление до 1 мкм."""
        def stamp(carrier):
            return [carrier.serial, [round(x,3) for x in carrier.center]]
        return dict(target=stamp(self.payload), other=stamp(self.neighbor),
                    hand=[round(x,3) for x in self.hand], attached=self.attached,
                    roots=list(self.marker_sources), step=self.moves)

    def arm_floor(self,axis):
        # Две независимые дорожки закреплены за основаниями при создании сцены.
        # Нажатия защёлок считываются относительно начала конкретного такта.
        self.floor_axis=axis
        self.floor_origin=tuple(pad.center for pad in self.floor)

    def read_floor(self):
        if not self.floor_linked:
            return None
        a,b=self.floor_origin
        travel=math.fsum(u*v for u,v in zip(self.floor_axis,delta(self.floor[0].center,a)))
        neighbor=math.dist(self.floor[1].center,b)
        return emboss([travel < -GATE,travel > GATE,neighbor > GATE],self.floor_rng)

    def __init__(self,body,session,seed,*,change='stable',layout='wall',noise=0,tool='slide'):
        rng=random.Random(seed)
        self.noise=random.Random(noise)
        self.change=change
        self.seq=self.moves=0
        self.hand=(-31.,0.,6.)
        self.payload=Carrier(secrets.token_hex(12),(-31.,0.,0.))
        # Контрольный образец в отдельной дорожке за пределами рабочего хода.
        self.neighbor=Carrier(secrets.token_hex(12),(-31.,42.,0.))
        self.binding=(session,body,tool,'sample',self.payload.serial,self.neighbor.serial)
        self.floor=(self.payload,self.neighbor)
        self.floor_linked=True
        self.floor_rng=random.Random(noise+405)
        self.attached=True
        self.coupled=True
        self.marker_sources=('baseGauge',)
        self.half=(2.,2.,2.)
        self.cargo=(rng.uniform(1.7,2.4),rng.uniform(2.,2.8),rng.uniform(2.,2.6))
        self.mass=rng.uniform(.012,.024)
        gain=sum(BODIES[body].gains)/len(BODIES[body].gains)
        self.drive=[gain*rng.uniform(.95,1.05) for _ in range(3)]
        self.lever=[rng.uniform(.96,1.04) for _ in range(3)]
        self.cross=rng.uniform(-.05,.05)
        self.scope=Scope(session,body,tool,'sample',(31.,rng.uniform(-4.,4.),rng.uniform(-3.,3.)))
        self.wall=(rng.uniform(-3.,3.),rng.uniform(-4.,4.),rng.uniform(-4.,4.))
        self.layout=layout

    def barriers(self):
        if self.layout=='open' or (self.layout=='arriving' and self.moves<2):
            return []
        half=(4.,10.,15.)
        if self.layout=='blocked':
            half=(4.,50.,50.)
            return [('barrier',(0.,0.,0.),half)]
        if self.layout=='tall':
            half=(4.,40.,9.)
        return [('barrier',self.wall,half)]

    def motion(self,q):
        # Свойства передачи неизвестны наблюдателю. Освобождённая каретка
        # движется без объекта. В контрольной ветви привод физически разомкнут.
        if q.mode in ('scan','isolated'):
            return ZERO,ZERO
        state=self.change if self.moves>=2 else 'stable'
        x,y,z=q.signal
        hand=[self.drive[0]*x+self.cross*y,self.drive[1]*y,self.drive[2]*z-self.cross*x]
        if state in ('motor','both','compensated') or (state=='return' and self.moves<8):
            hand[0]*=.8
        if state=='hidden':
            hand[2]*=.74
        if state=='singular':
            hand[0]=0.
        if state=='nonlinear':
            hand[0]+=x*x*.08
        item=[v*f for v,f in zip(hand,self.lever)]
        if state in ('contact','both'):
            item[0]*=.84
        if state=='compensated':
            item[0]/=.8
        if not self.coupled:
            item=[0.,0.,0.]
        if state=='gust' and self.moves==2 and q.mode=='advance':
            item[1]+=.55
        if q.mode=='free' and self.change!='ghost':
            item=ZERO
        return tuple(hand),tuple(item)

    def advance(self,q):
        # Одинаковый переход в исходной виртуальной сцене и в её ответвлениях.
        h,p=self.motion(q)
        self.hand=add(self.hand,h)
        self.item=add(self.item,p)
        return h,p

    def sample(self,q):
        if (type(q) is not Query or q.session!=self.scope.session or q.body!=self.scope.body
                or q.sequence!=self.seq+1 or q.mode not in ('probe','advance','scan','free','isolated')
                or math.dist(ZERO,q.signal)>STEP+1e-8):
            raise ValueError('bad virtual query')
        self.seq+=1
        if q.mode=='advance':
            old_hand,old_item=self.hand,self.item
            h,p=self.advance(q)
            # Независимый контроль в симуляторе до фиксации виртуального шага.
            for start,end,half in ((old_hand,self.hand,self.half),(old_item,self.item,self.cargo)):
                for j in range(65):
                    center=add(start,scale(delta(end,start),j/64))
                    if any(abs(a)+b>=50 for a,b in zip(center,half)):
                        raise ValueError('fixture boundary')
                    for _,wall,size in self.barriers():
                        if all(abs(a-b)<=c+d+.06 for a,b,c,d in zip(center,wall,half,size)):
                            raise ValueError('fixture interlock')
            self.moves+=1
        else:
            h,p=self.motion(q)
        def noisy(values,tol=.001):
            return [x+self.noise.uniform(-tol,tol) for x in values]
        v=self.mass*9.81
        share=0. if q.mode in ('isolated','free') else 1.
        if self.change=='support' and self.moves>=2:
            share=0.
        marks=[('self',self.hand,self.half),('sample',self.item,self.cargo),*self.barriers()]
        tracks=[[key,list(delta(center,half)),list(add(center,half))] for key,center,half in marks]
        self.noise.shuffle(tracks)
        witness=noisy(q.check_mm)
        if self.change=='camera' and self.moves>=2:
            witness[0]+=.09
        return Reading(q,tracks,noisy(h),noisy(p),witness,noisy([v]*3,.0003),
                       noisy([share*v]*3,.0003),noisy([(1-share)*v]*3,.0003),0.)
