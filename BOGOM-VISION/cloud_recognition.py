# SPDX-License-Identifier: AGPL-3.0-only
"""ОКО. Описание 3D-облака относительно вертикали, без камеры и внешней сети."""
import json
import math
from pathlib import Path


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")

SIDE=8
WIDTH=SIDE*SIDE*4

def features(points):
    """Плотность, асимметрия и две гармоники в каждом кольце и слое."""
    samples=[]
    for p in points:
        if len(samples)>=65536 or len(p)!=3 or not all(math.isfinite(a) and abs(a)<1.e6 for a in p):
            raise ValueError('invalid points')
        samples.append(tuple(map(float,p)))
    if len(samples)<64:
        raise ValueError('need another view')
    n=len(samples)
    x0,y0,z0=(math.fsum(t)/n for t in zip(*samples))
    centered=[(x-x0,y-y0,z-z0) for x,y,z in samples]
    scale=math.sqrt(max(x*x+y*y+z*z for x,y,z in centered))
    if scale<1e-8:
        raise ValueError('empty extent')
    rows=[[0.]*7 for _ in range(SIDE*SIDE)]
    for x,y,z in centered:
        r=math.hypot(x,z)
        i=min(SIDE-1,int((y/scale+1)*SIDE*.5))
        j=min(SIDE-1,int(r/scale*SIDE))
        row=rows[i*SIDE+j]
        row[0]+=1
        if not r:
            continue
        a,b=x/r,z/r
        c,d=a*a-b*b,2*a*b
        row[1]+=a
        row[2]+=b
        row[3]+=c
        row[4]+=d
        row[5]+=c*c-d*d
        row[6]+=2*c*d
    out=[]
    for mass,a,b,c,d,e,f in rows:
        t=math.sqrt(max(1.,mass)*n)
        out.extend((mass/t,math.hypot(a,b)/t,math.hypot(c,d)/t,math.hypot(e,f)/t))
    return out

class CloudReader:
    """Закрытый перечень кандидатов. На неизвестных объектах ответ не подтверждает класс."""
    def __init__(self,path):
        with Path(path).open("rb") as f:
            raw=f.read(4_000_001)
        if len(raw)>4_000_000:
            raise ValueError("weights size")
        m=json.loads(raw, parse_constant=_reject_json_constant)
        self.names=m["names"]
        if m["format"]!="bogom-cloud-1" or not 1<len(self.names)<=100 or len(set(self.names))!=len(self.names):
            raise ValueError("schema")
        if not all(isinstance(s,str) and s.isascii() and len(s)<=48 for s in self.names):
            raise ValueError("labels")
        self.hidden,self.head=m["layers"]
        if not 1<len(self.hidden)<=256 or len(self.head)!=len(self.names):
            raise ValueError("network size")
        for layer,n in ((self.hidden,WIDTH),(self.head,len(self.hidden))):
            if any(len(r)!=n+1 or not all(type(v) in (float,int) and abs(v)<=100000 for v in r) for r in layer):
                raise ValueError("network weights")

    def rank(self,points):
        x=features(points)+[1.]
        h=[math.tanh(math.fsum(a*b for a,b in zip(row,x))) for row in self.hidden]+[1.]
        z=[math.fsum(a*b for a,b in zip(row,h)) for row in self.head]
        high=max(z)
        p=[math.exp(v-high) for v in z]
        total=sum(p)
        return sorted(((name,v/total) for name,v in zip(self.names,p)),key=lambda item:-item[1])
