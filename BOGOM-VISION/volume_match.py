# SPDX-License-Identifier: AGPL-3.0-only
"""Сопоставление объёмных наблюдений в локальной системе координат. Ось Y вверх."""
from math import hypot,isfinite,sqrt
from statistics import median

def bounds(points):
    if not 128<=len(points)<=65536 or not all(len(p)==3 and all(isfinite(x) and abs(x)<100 for x in p) for p in points):
        raise ValueError("invalid point cloud")
    return [(min(a),max(a)) for a in zip(*points)]

def signature(points):
    """Трёхмерная плотность, высота и изменение радиуса. Поворот вокруг Y свободный."""
    bounds(points)
    x,y,z=map(sorted,zip(*points))
    n=len(x)
    lo,hi=int(n*.02),int(n*.98)
    height=y[hi]-y[lo]
    width,depth=x[hi]-x[lo],z[hi]-z[lo]
    if min(height,width,depth)<.00001:
        raise ValueError("degenerate volume")
    cx,cz=median(x),median(z)
    rings=[[] for _ in range(8)]
    bins=[0]*64
    for a,b,c in points:
        r=hypot(a-cx,c-cz)
        h=max(0,min(7,int(8*(b-y[lo])/height)))
        j=min(7,int(14*r/max(width,depth)))
        bins[8*h+j]+=1
        rings[h].append(r)
    if min(map(len,rings))<3:
        raise ValueError("missing views")
    profile=[sorted(r)[int(.8*len(r))] for r in rings]
    scale=max(profile)
    return ([v/scale for v in profile]+[height/max(width,depth),min(width,depth)/max(width,depth)]
            +[sqrt(v/n) for v in bins])

def distance(a,b):
    if len(a)!=74 or len(b)!=74:raise ValueError("descriptor width")
    return sqrt(sum((x-y)**2 for x,y in zip(a,b)))

class VolumeMatch:
    """Сравнение только в заданном наборе кандидатов, с отказом при малом отрыве."""
    def __init__(self,library):
        if not 2<=len(library)<=128:raise ValueError("candidate count")
        self.references={k:signature(pts) for k,pts in library.items()}

    def rank(self,points):
        f=signature(points)
        return sorted((distance(f,ref),name) for name,ref in self.references.items())

    def evidence(self,points):
        rows=self.rank(points)
        first,key=rows[0]
        if first>.85 or rows[1][0]-first<.10:
            return None
        return key,first,rows[1][0]-first

    def identify(self,points):
        evidence=self.evidence(points)
        return evidence[0] if evidence else None

def clusters(points,spacing=.018):
    """Выделяем раздельные группы точек до определения названий. Координаты в метрах."""
    bounds(points)
    if not .001<=spacing<=.05:
        raise ValueError("voxel step")
    cells={}
    for p in points:
        k=tuple(int(a//spacing) for a in p)
        cells.setdefault(k,[]).append(p)
    out=[]
    while cells:
        first,values=cells.popitem()
        stack=[first]
        while stack:
            a,b,c=stack.pop()
            for i in range(a-1,a+2):
                for j in range(b-1,b+2):
                    for k in range(c-1,c+2):
                        if (i,j,k) in cells:
                            values.extend(cells.pop((i,j,k)))
                            stack.append((i,j,k))
        if len(values)>=128:
            out.append(values)
        elif len(values)>8:
            raise ValueError("fragmented cloud")
    return out
