# SPDX-License-Identifier: AGPL-3.0-only
"""Оценка по предыдущим наблюдениям. Название предмета не является признаком модели."""
import math
from statistics import median
from physical_prediction import number

def descriptor(view,points):
    w,d,h=view.size_m
    cx,cy,cz=view.center_m
    # Три габарита и моменты распределения поверхности по глубине и высоте.
    feature=[0.]*6
    for a,b,c in points:
        x,y,z=(a-cx)/w,(b-cy)/d,(c-cz)/h
        for i,k in enumerate((abs(x),abs(y),abs(z),z,x*x*z,y*y*z)):
            feature[i]+=k/len(points)
    return [w,d,h,*feature]


def estimate_mass(query,records):
    """Локальная регрессия по геометрии и прежним взвешиваниям, без команд."""
    candidates=[]
    for row in records:
        try:
            v=row['geometry']
            if not isinstance(v,(list,tuple)) or len(v)!=9:
                continue
            mass=number(row['mass_kg'],1e-6,1.)
            dims=[number(x,1e-5,1.) for x in v[:3]]
            moments=[number(x,-1.,1.) for x in v[3:]]
        except (ValueError,TypeError,KeyError):
            continue
        length=math.dist([math.log(x/y) for x,y in zip(query[:3],dims)],(0.,0.,0.))
        distance=math.hypot(length,5*math.dist(query[3:],moments))
        if distance<=.32:
            # В окрестности схожих форм используем объём габаритной коробки
            # как признак масштаба. Это не измерение объёма или плотности.
            est=mass*math.prod(query[:3])/math.prod(dims)
            candidates.append((distance,est))
    near=sorted(candidates,key=lambda row:row[0])[:5]
    if not near:
        return None
    mid=median(v for _,v in near)
    if max(abs(x-mid) for _,x in near)>.18*mid:
        return dict(state='conflict',examples=len(near),mass_kg=None)
    weights=[1/(.02+d)**2 for d,_ in near]
    mass=sum(w*v for w,(_,v) in zip(weights,near))/sum(weights)
    return dict(state='hypothesis',examples=len(near),mass_kg=mass,distance=near[0][0])
