# SPDX-License-Identifier: AGPL-3.0-only
"""Изолированная имитация приводов, площадки, оптических меток и упругой накладки."""
import math
import random

from body_discovery import Bench, Probe, Feedback
from contact_transfer import BODIES


class BodyCell:
    def __init__(self,body,session,seed,*,surface=0,load='wrist',fault=None,noise=0):
        profile=BODIES[body]
        rng=random.Random(seed)
        self.random=random.Random(noise)
        self.surface=surface
        self.load=load
        self.fault=fault
        self.gains=profile.gains
        n=len(self.gains)
        self.limit=[(rng.uniform(.43,.88),rng.uniform(.52,1.08)) for _ in range(n)]
        self.order=list(range(n+3))
        rng.shuffle(self.order)
        self.bench=Bench(session,body,n,n+3)
        self.weight=rng.uniform(.09,.22)
        self.k=rng.uniform(.12,.25)
        self.c=rng.uniform(.05,.13)
        self.seq=0

    def force(self,x):
        if self.surface==0:
            return self.k*x+self.c*x*x
        if self.surface==1:
            return self.k*math.sqrt(x)+self.c*max(0.,x-.6)
        if self.surface==2:
            return self.k*x**1.5
        if self.surface==3:
            return self.k*x+self.c*max(0.,x-.9)
        if self.surface==4:
            # Материал вне используемого словаря зависимостей.
            return self.k*x+.12*(x>.82)
        raise ValueError('unknown fixture')

    def sample(self,q):
        if (type(q) is not Probe or q.session!=self.bench.session or self.bench.body!=q.body
                or q.sequence!=self.seq+1 or q.sequence>240):
            raise ValueError('wrong fixture context')
        self.seq+=1
        noise=lambda bound:self.random.uniform(-bound,bound)
        arm=target=depth=force=0.
        drives=[0.]*self.bench.drives
        wrist=plate=None
        shadow=0.
        if q.kind=='motion':
            if not (0<=q.channel<len(drives) and abs(q.level)<=16 and not q.contact):
                raise ValueError('unsafe simulated movement')
            i=q.channel
            lo,hi=self.limit[i]
            desired=q.level*self.gains[i]/8
            if i==0:
                shadow=max(-lo,min(hi,desired))
            if not q.isolated and not (self.fault=='jam' and i==0):
                drives[i]=max(-lo,min(hi,desired))
            if self.fault=='cross' and i==0:
                drives[1]=.15
        elif q.kind=='lift':
            if q.level not in (0,5,8):
                raise ValueError('bad lift')
            arm=0. if q.isolated else q.level/10
            if self.fault=='compensation':
                arm*=.625
            if q.contact and arm:
                target=arm*1.6 if self.fault=='compensation' else arm
            if self.load=='sync':
                target=q.level/10
            ratio={'wrist':1.,'sync':0.,'external':0.,'shared':.38,'blind':1.}[self.load]
            share=ratio if q.contact and arm else 0.
            wrist=self.weight*share+noise(.00035)
            plate=self.weight*(1-share)+noise(.00035)
            if self.load=='blind':
                wrist=plate=None
            if self.fault=='balance' and share:
                plate+=.06
        elif q.kind=='pad' and q.contact and 0<=q.level<=30:
            depth=q.level/20
            force=self.force(depth)+noise(.00015)
            if self.fault=='change' and q.level==19:
                force+=.025
        else:
            raise ValueError('unsupported virtual probe')
        # Ложная метка копирует намерение, другая следует за предметом.
        # У точного двойника нет отличающего признака в этой системе датчиков.
        markers=drives+[shadow,target,drives[0] if self.fault=='twin' else 0.]
        return Feedback(q,[v+noise(.001) for v in drives],
                        [markers[i]+noise(.001) for i in self.order],noise(.001),
                        depth,force,arm+noise(.001),target+noise(.001),wrist,plate)
