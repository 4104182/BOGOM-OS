# SPDX-License-Identifier: AGPL-3.0-only
"""Короткая память текущей сцены. Координаты экрана и виртуального объёма независимы."""
from __future__ import annotations
from dataclasses import dataclass
import math

HORIZON=.25


@dataclass(frozen=True)
class Track:
    time: float
    center: tuple
    velocity: tuple=()
    residual: float|None=None
    corrections: int=0

    def forecast(self,seconds=HORIZON):
        if self.velocity:
            return tuple(x+v*seconds for x,v in zip(self.center,self.velocity))
        return None

    def advance(self,now,point):
        dt=now-self.time
        if not 0<dt<=1.:
            return Track(now,point)
        if dt<.008:
            return self
        velocity=tuple((x-y)/dt for x,y in zip(point,self.center))
        if not self.velocity:
            return Track(now,point,velocity)
        residual=math.dist(self.forecast(dt),point)
        # Резкий поворот сбрасывает инерцию предыдущего направления.
        change=residual>max(.002,.65*math.dist(point,self.center))
        if not change:
            velocity=tuple(.35*v+.65*w for v,w in zip(velocity,self.velocity))
        return Track(now,point,velocity,residual,self.corrections+int(change))


class DesktopPrediction:
    def __init__(self):
        self.body=None
        self.context=None
        self.objects={}

    def update(self,now,particles,items,external):
        context=(particles.screen_key,particles.revision)
        if not particles.sample or external or context!=self.context:
            self.body=None
            self.objects={}
        self.context=context
        if not particles.sample:
            return
        xy=tuple(particles.sample[1:3])
        self.body=self.body.advance(now,xy) if self.body else Track(now,xy)
        objects={}
        for obj in items:
            key=(obj['id'],obj.get('parent'),obj['r'])
            xyz=tuple(obj['p'])
            track=self.objects.get(key)
            objects[key]=track.advance(now,xyz) if track else Track(now,xyz)
        self.objects=objects

    def describe(self):
        if not self.body:
            return 'Сейчас нет свежего измерения моего тела на экране.'
        def pos(p):
            x,y=p
            return f'{x:.1%} по ширине и {y:.1%} по высоте'.replace('.',',')
        message=(f'Центр моих частиц сейчас на {pos(self.body.center)} от нижнего левого угла. '
                 f'Отдельных предметов в виртуальном мире — {len(self.objects)}. ')
        future=self.body.forecast()
        if future is None:
            return message+'Для прогноза жду последовательных измерений без внешнего вмешательства.'
        if any(x<0 or x>1 for x in future):
            return message+'При таком движении центр скоро достигнет края экрана.'
        message+=f'Если скорость сохранится, через четверть секунды ожидаю центр на {pos(future)}.'
        if self.body.residual is not None:
            err=f'{self.body.residual*100:.2f}'.replace('.',',')
            message+=f' Расхождение с прогнозом для текущего кадра — {err}% в координатах экрана.'
        return message
