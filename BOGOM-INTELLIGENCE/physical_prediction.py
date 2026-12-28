# SPDX-License-Identifier: AGPL-3.0-only
"""Короткие прогнозы по наблюдениям. Модель не имеет доступа к параметрам стенда и приводам."""
from dataclasses import dataclass
import math
from statistics import median
from typing import Optional


def number(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError('outside prediction domain')
    return float(value)


@dataclass(frozen=True)
class Response:
    """Локальное приближение F = a * (x / 1 мм)^b, сила в Н."""
    a: float
    b: float

    def __post_init__(self):
        number(self.a, 1e-8, 1e5)
        number(self.b, .55, 2.)

    def at(self, depth_m):
        return self.a*(1000*number(depth_m, 0., .2))**self.b

    def depth(self, force_n):
        return .001*(number(force_n, 0., 1e4)/self.a)**(1/self.b)


class ContactModel:
    """Свежие измерения заменяют априорную оценку. Разброс — эвристика, не гарантия."""
    def __init__(self, previous=()):
        previous=tuple(previous)
        if len(previous)>8 or any(type(p) is not Response for p in previous):
            raise ValueError('invalid prior')
        self.prior=previous
        self.fit=None
        self.samples=[]
        self.residual=0.
        self.surprises=0

    def observe(self, depth_m, force_n):
        number(depth_m, 1e-7, .2)
        number(force_n, 1e-7, 1e4)
        if self.samples and depth_m <= self.samples[-1][0]:
            raise ValueError('non-increasing depth')
        if len(self.samples)>=128:
            raise ValueError('observation budget')
        # В локальной модели больший вес имеют последние измерения.
        window=self.samples[-7:]+[(depth_m,force_n)]
        points=[(math.log(x*1000),math.log(f)) for x,f in window]
        mx=sum(x for x,_ in points)/len(points)
        my=sum(y for _,y in points)/len(points)
        var=sum((x-mx)**2 for x,_ in points)
        if var<1e-8:
            exponent=1.
        else:
            exponent=sum((x-mx)*(y-my) for x,y in points)/var
            exponent=max(.55,min(2.,exponent))
        fit=Response(math.exp(my-exponent*mx),exponent)
        self.residual=max(abs(f-fit.at(x)) for x,f in window)
        self.samples.append((depth_m,force_n))
        self.fit=fit

    def estimate(self, depth_m):
        number(depth_m,0.,.2)
        if not self.fit:
            if not self.prior:
                return None
            values=[model.at(depth_m) for model in self.prior]
            return median(values),0.,max(values)*1.6+.02
        mid=self.fit.at(depth_m)
        stretch=max(1.,depth_m/self.samples[-1][0])
        spread=(.7 if len(self.samples)==1 else .13 if len(self.samples)==2 else .06)
        delta=max(.004,2*self.residual)*stretch
        return mid,max(0.,mid/stretch**spread-delta),mid*stretch**spread+delta


def free_fall(height_m):
    """Падение из покоя в однородном поле без сопротивления воздуха."""
    g=9.81
    t=math.sqrt(2*number(height_m,0.,10000.)/g)
    return t,g*t


def cylinder_retained(height_m, diameter_m, angle_deg):
    """Доля вместимости открытого цилиндра до нижнего края при медленном наклоне."""
    h=number(height_m,1e-5,100.)
    r=number(diameter_m,1e-5,100.)/2
    angle=number(angle_deg,0.,180.)
    if angle>=90:
        return 0.
    gradient=math.tan(math.radians(angle))
    if 2*r*gradient<=h:
        return 1-r*gradient/h
    # Интеграл высоты столба жидкости по диску. При большом наклоне
    # часть дна оказывается выше плоскости поверхности воды.
    start=1-h/(r*gradient)
    steps=512
    dx=(1-start)/steps
    volume=0.
    for i in range(steps):
        x=start+(i+.5)*dx
        volume+=2*math.sqrt(max(0.,1-x*x))*max(0.,1-(1-x)*r*gradient/h)
    return min(1.,volume*dx/math.pi)


def spill_estimate(height_m, diameter_m, fraction, angle_deg):
    """Объём потери в м³ и предельный угол в градусах. Только открытый цилиндр."""
    number(fraction,0.,1.)
    capacity=cylinder_retained(height_m,diameter_m,angle_deg)
    lost=math.pi*(diameter_m/2)**2*height_m*max(0.,fraction-capacity)
    lo,hi=0.,90.
    for _ in range(24):
        mid=(lo+hi)/2
        if cylinder_retained(height_m,diameter_m,mid)<fraction:
            hi=mid
        else:
            lo=mid
    return lost,lo


def footprint(points):
    """Выпуклая оболочка точек опоры в плоскости XZ."""
    points=sorted(set(points))
    def chain(order):
        out=[]
        for x,z in order:
            while len(out)>=2:
                a,b=out[-2]
                u,v=out[-1]
                if (u-a)*(z-b)>(v-b)*(x-a):
                    break
                out.pop()
            out.append((x,z))
        return out[:-1]
    return chain(points)+chain(reversed(points))


@dataclass(frozen=True)
class Balance:
    relative_center_height: float
    support_points: int
    # Минимальный угол до края в наименее устойчивом направлении.
    # None означает, что площадка опоры не определена.
    tilt_deg: Optional[float]


def balance(vertices,faces):
    """Однородное связное тело на плоскости Y=min(Y). Без трения скольжение неизвестно."""
    if not 4<=len(vertices)<=100000 or not 4<=len(faces)<=200000:
        raise ValueError('mesh size')
    if any(len(v)!=3 or any(type(c) not in (int,float) or not math.isfinite(c)
            for c in v) for v in vertices):
        raise ValueError('invalid vertices')
    top=max(v[1] for v in vertices)
    bottom=min(v[1] for v in vertices)
    height=top-bottom
    if not math.isfinite(height) or height<=1e-10:
        raise ValueError('degenerate mesh')
    # Считаем объём тетраэдров относительно одной из вершин.
    origin=vertices[0]
    points=[tuple((x-o)/height for x,o in zip(v,origin)) for v in vertices]
    volume=cx=cy=cz=0.
    edges=set()
    adjacent=[[] for v in vertices]
    for i,j,k in faces:
        if any(type(q) is not int or not 0<=q<len(points) for q in (i,j,k)):
            raise ValueError('triangle index')
        for a,b in ((i,j),(j,k),(k,i)):
            if a==b or (a,b) in edges:
                raise ValueError('winding')
            edges.add((a,b))
            adjacent[a].append(b)
        x,y,z=points[i]
        a,b,c=points[j]
        u,v,w=points[k]
        six=x*(b*w-c*v)+y*(c*u-a*w)+z*(a*v-b*u)
        volume+=six
        cx+=six*(x+a+u)
        cy+=six*(y+b+v)
        cz+=six*(z+c+w)
    if abs(volume)<1e-10 or any((b,a) not in edges for a,b in edges):
        raise ValueError('open or degenerate mesh')
    reached={0}
    queue=[0]
    for idx in queue:
        for q in adjacent[idx]:
            if q not in reached:
                reached.add(q)
                queue.append(q)
    if len(reached)!=len(vertices):
        raise ValueError('separate parts')
    plane=(bottom-origin[1])/height
    x,y,z=cx/(4*volume),cy/(4*volume)-plane,cz/(4*volume)
    if not 0<y<1 or not all(map(math.isfinite,(x,y,z))):
        raise ValueError('invalid centroid')
    hull=footprint((a,c) for a,b,c in points if abs(b-plane)<=1e-7)
    if len(hull)<3:
        return Balance(y,len(hull),None)
    margin=min(((u-a)*(z-b)-(v-b)*(x-a))/math.hypot(u-a,v-b)
               for (a,b),(u,v) in zip(hull,hull[1:]+hull[:1]))
    return Balance(y,len(hull),math.degrees(math.atan2(max(0.,margin),y)))
