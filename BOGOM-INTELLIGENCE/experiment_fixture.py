# SPDX-License-Identifier: AGPL-3.0-only
"""Генератор измерений изолированной ячейки. Отделён от планировщика."""
from dataclasses import dataclass
import math
import random
from types import SimpleNamespace
from causal_study import Request, Measurement, Station, settings
from object_learning import contact_patch, support_margin
from object_experience import descriptor


def anonymous_cloud(seed):
    """Облако поверхности анонимного пробного тела. Размеры в метрах."""
    rng=random.Random(seed)
    w,d,h=[rng.uniform(.041,.079) for _ in range(3)]
    p=rng.uniform(.8,2.4)
    for i in range(13):
        t=i/12
        scale=1-.29*t**p
        for j in range(32):
            a=math.tau*j/32
            yield scale*w*math.cos(a)/2,scale*d*math.sin(a)/2,t*h


def scan(session,track,points):
    """Стенд даёт одну изолированную область опоры. Семантических меток нет."""
    if not 16<=len(points)<=65536 or any(len(pt)!=3 for pt in points):
        raise ValueError('incomplete scan')
    axes=list(zip(*points))
    size=tuple(max(axis)-min(axis) for axis in axes)
    if not all(.012<=x<=.104 for x in size):
        raise ValueError('unsupported object size')
    center=tuple((max(axis)+min(axis))/2 for axis in axes)
    hull=contact_patch(points,center,size)
    # Отсчёт давления в этом стенде поддерживает центр пятна контакта.
    reference=tuple(sum(a)/len(hull) for a in zip(*hull))
    margin=support_margin(hull,*reference)
    v=SimpleNamespace(size_m=size,center_m=center)
    return Station(session,track,tuple(descriptor(v,points)),margin)


@dataclass(frozen=True)
class Insert:
    stiffness: float
    friction: float
    curvature: float
    compliance: float

    @classmethod
    def draw(cls,seed):
        rng=random.Random(seed)
        return cls(rng.uniform(105.,680.),rng.uniform(.13,1.28),
                   rng.uniform(0.,900.),rng.uniform(.00065,.002))


class Cell:
    def __init__(self,station,points,material,noise_seed,fault=None):
        self.station=station
        self.x=tuple(q[0] for q in points)
        self.material=material
        self.noise=random.Random(noise_seed)
        self.seq=0
        self.fault=fault
        self.observation=None
        self.terminal=None
        self.imprint=None

    def sample(self,r):
        if (type(r) is not Request or type(r.sequence) is not int or r.sequence!=self.seq+1
                or r.sequence>96 or r.track!=self.station.track or r.session!=self.station.session):
            raise ValueError('invalid fixture request')
        n,t,l=settings(r.cell)
        self.seq=r.sequence
        obj=self.material
        # Равновесие нелинейного упругого контакта. При нарушении границ
        # стенд останавливает пробу, данные не обрезаются до разрешённого порога.
        ratio=n/obj.stiffness
        dx=2*ratio/(1+math.sqrt(1+4*obj.curvature*ratio))
        slide=max(0.,t-n*obj.friction)*obj.compliance
        if self.fault=='null':
            dx=slide=0.
        if self.fault=='changing' and self.seq%8 in (7,0):
            dx*=.63
        if dx>.00278 or slide>.000196:
            raise ValueError('fixture cutoff')
        width=max(self.x)-min(self.x)
        # Камера измеряет ширину нагруженного облака, датчик зазора независим.
        scale=1-dx/width
        loaded=max(v*scale for v in self.x)-min(v*scale for v in self.x)
        noise=self.noise.uniform
        gap=width-dx+noise(-4e-6,4e-6)
        restored=width+noise(-3e-6,3e-6)
        if self.fault=='permanent' and self.seq>=3:
            restored-=.0003
        if self.fault=='camera' and self.seq>=2:
            loaded+=.0001
        if self.fault=='coupled' and self.seq>=2:
            l=1-l
        if self.imprint is not None:
            self.imprint(self,obj,n,t,l)
        if self.observation is not None:
            self.observation.contact(self,obj,n,t,l)
        if self.terminal is not None:
            self.terminal(self,obj,n,t,l)
        return Measurement(r.session,r.track,self.seq,n,t,l,width+noise(-2e-6,2e-6),
            loaded+noise(-3e-6,3e-6),gap,max(0.,slide+noise(-1.5e-6,1.5e-6)),restored,
            self.station.margin_m)


class Gripper:
    """Виртуальные контактные механизмы в одной ячейке. Данные материала остаются здесь."""
    def __init__(self,station,points,material,noise_seed,body,fault=None,*,
                 instrument=None,observation=None):
        from contact_transfer import BODIES
        self.body=body
        self.profile=BODIES[body]
        self.fault=fault
        self.cell=Cell(station,points,material,noise_seed,fault)
        self.insert=material
        self.instrument=instrument
        from terminal_fixture import mount
        self.cell.terminal=mount(self,points)
        self.observation=self.cell.observation=observation
        if observation is not None:
            observation.attach(self,points)

    def sample(self,r):
        from dataclasses import asdict,replace
        from contact_transfer import Packet,CALIBRATION
        n,_,_=settings(r.cell)
        b=self.profile
        # Разные передаточные отношения, число контактов и податливость привода.
        effort=[n*w/g for w,g in zip(b.shares,b.gains)]
        forces=[e*g for e,g in zip(effort,b.gains)]
        # В модели несколько разнесённых контактов меняют сцепление и площадь.
        # Инверсия энкодера не отменяет физическое различие контактных поверхностей.
        spread=1.-sum((v/n)**2 for v in forces)-.5
        grip=1.+.45*spread
        stiffness=1.+.25*spread
        if self.fault=='surface' and r.cell==3:
            grip=.18
            stiffness=1.85
        self.cell.material=replace(self.insert,friction=self.insert.friction*grip,
                                   stiffness=self.insert.stiffness*stiffness)
        if self.cell.terminal is not None or self.cell.imprint is not None:
            self.cell.mounted=self.cell.material
        if self.observation is not None:
            self.observation.drive(self,forces)
        data=asdict(self.cell.sample(r))
        gap=data.pop('gap_m')-b.pad_m_per_n*data.pop('normal_n')
        encoder=b.zero+gap*b.ticks_per_m
        if self.fault=='encoder':
            encoder+=.0002*b.ticks_per_m
        if self.fault=='finger':
            effort[-1]=0.
        packet=Packet(self.body,CALIBRATION,effort,encoder,data)
        if self.observation is not None:
            self.observation.deliver(self,packet)
        return packet
