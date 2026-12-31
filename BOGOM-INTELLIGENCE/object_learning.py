# SPDX-License-Identifier: AGPL-3.0-only
"""Изучение одного внешнего предмета по измерениям. Нет доступа к модели стенда или приводам."""
from __future__ import annotations
from dataclasses import dataclass
import math
from statistics import median
from physical_prediction import footprint, number
from object_experience import descriptor, estimate_mass

SCHEMA='bogom.object-study/1'
RIG='virtual-plate-pads-v1'
G=9.81
# Разрешение стенда. Интервалы определяются калибровкой, не являются статистической гарантией.
FORCE_ERROR=.001
WIDTH_ERROR=.00002
PATCH_DEPTH=.001
MAX_RATIO=1.2


@dataclass(frozen=True)
class Reading:
    """Синхронный ответ датчика испытательного устройства в системе координат предмета."""
    session: str
    track: str
    sequence: int
    mode: str
    force_n: float
    moment_x: float=0.
    moment_y: float=0.
    slip_m: float=0.
    support_n: float | None=None


def contact_patch(points,center,size):
    """Оценка пятна опоры на податливой площадке, вертикаль Z."""
    if not 16<=len(points)<=65536:
        raise ValueError('incomplete depth scan')
    x,y,z=center
    floor=z-size[2]/2
    low=[]
    for a,b,c in points:
        if not all(math.isfinite(v) and abs(v-u)<=w/2+.00001
                   for v,u,w in zip((a,b,c),center,size)):
            raise ValueError('inconsistent point cloud')
        if c<=floor+PATCH_DEPTH:
            low.append((a-x,b-y))
    hull=footprint(low)
    if len(hull)<3:
        raise ValueError('unresolved support')
    return hull


def support_margin(hull,x,y):
    # Знак расстояния от центра давления до ближайшей границы опоры.
    return min(((u-a)*(y-b)-(v-b)*(x-a))/math.hypot(u-a,v-b)
               for (a,b),(u,v) in zip(hull,hull[1:]+hull[:1]))


def prior_for(previous):
    """Только завершённые эпизоды. История влияет на выбор первой пробы."""
    for entry in previous:
        if (type(entry) is not dict or entry.get('schema')!=SCHEMA or entry.get('rig')!=RIG
                or entry.get('stage')!='complete' or entry.get('reason') is not None
                or entry.get('source')!='virtual' or entry.get('command_ready') is not False):
            continue
        try:
            mass=number(entry['mass_kg'],1e-6,1.)
            lo,hi=entry['friction']
            lo=number(lo,0.,MAX_RATIO)
            hi=number(hi,0.,MAX_RATIO)
            if 0<hi-lo<=.055:
                return dict(mass_kg=mass,friction=[lo,hi])
        except (ValueError,TypeError,KeyError):
            continue
    return None


class ObjectStudy:
    """Цикл наблюдения для одной версии формы, калибровки, сессии и трека."""
    def __init__(self,spec,points,previous=(),related=()):
        if spec.state.source!='fixture':
            raise ValueError('virtual measurements only')
        self.spec=spec
        self.track=spec.view.track
        self.hull=contact_patch(points,spec.view.center_m,spec.view.size_m)
        self.stage='support'
        self.sequence=0
        self.reason=None
        self.pending=None
        self.lo=0.
        self.hi=None
        self.samples=[]
        self.normal=None
        self.prior=prior_for(previous)
        self.edges=list(self.prior['friction']) if self.prior else []
        self.probes=[]
        self.result=dict(schema=SCHEMA,rig=RIG,source='virtual',command_ready=False,
                         prior=self.prior,strength_n=None,probes=self.probes)
        self.revision=spec.view.revision
        self.observed_ns=spec.view.observed_ns
        self.center=spec.view.center_m
        features=descriptor(spec.view,points)
        geometry=estimate_mass(features,(q for q in related if prior_for([q]) is not None))
        self.result.update(geometry=features,mass_by_geometry=geometry)

    def stop(self,reason):
        self.reason=self.reason or reason
        self.stage='stopped'
        raise ValueError(self.reason)

    def check(self,ok,reason):
        if self.reason or not ok:
            self.stop(reason)

    def report(self):
        return dict(self.result,stage=self.stage,reason=self.reason,measurements=self.sequence)

    def frame(self,view):
        self.check(view.track==self.track and view.model==self.spec.view.model and
                   view.code==self.spec.view.code and view.revision>self.revision and
                   view.observed_ns>self.observed_ns and view.distance<=.85 and
                   view.margin>=.10,'wrong visual observation')
        self.revision=view.revision
        self.observed_ns=view.observed_ns
        self.center=view.center_m

    def receive(self,obs):
        self.check(type(obs) is Reading and obs.session==self.spec.session and obs.track==self.track
                   and type(obs.sequence) is int and obs.sequence==self.sequence+1
                   and obs.mode==self.stage and self.stage in ('support','shear','wrist','settled'),
                   'wrong sensor context')
        self.check(all(type(v) in (float,int) and math.isfinite(v)
                       for v in (obs.force_n,obs.moment_x,obs.moment_y,obs.slip_m)) and
                   (-FORCE_ERROR<=obs.force_n<=10 if self.stage=="wrist" else 0<obs.force_n<=10) and 0<=obs.slip_m<=.0002,'invalid study sensor')
        self.sequence+=1
        if self.stage=='shear':
            self.shear(obs)
            return
        self.check(not obs.slip_m and abs(obs.moment_x)<=1 and abs(obs.moment_y)<=1,
                   'invalid force plate')
        self.samples.append(obs)
        if len(self.samples)<3:
            return
        forces=[row.force_n for row in self.samples]
        self.check(max(forces)-min(forces)<=2*FORCE_ERROR,'unsettled load')
        f=median(forces)
        if self.stage in ('support','settled'):
            self.check(f>FORCE_ERROR,'unresolved weight')
            x=median(-row.moment_y/row.force_n for row in self.samples)
            y=median(row.moment_x/row.force_n for row in self.samples)
            self.check(all(math.hypot(x+q.moment_y/q.force_n,y-q.moment_x/q.force_n)<.00025
                           for q in self.samples),'unsettled pressure')
            margin=support_margin(self.hull,x,y)
            if self.stage=='settled':
                self.result.update(final_margin_m=margin,final_load_n=f)
                self.check(margin>.0005 and abs(f-self.result['weight_n'])<=2*FORCE_ERROR,
                           'placement not supported')
                self.samples=[]
                self.stage='complete'
                return
            self.rest_forces=forces
            self.result.update(mass_kg=f/G,mass_bounds_kg=[(f-FORCE_ERROR)/G,(f+FORCE_ERROR)/G],
                               support_margin_m=margin,pressure_xy_m=[x,y],weight_n=f)
            self.check(margin>.0005,'unstable support')
            guess=self.result['mass_by_geometry']
            if guess and guess['mass_kg'] is not None:
                self.result['visual_mass_error_kg']=f/G-guess['mass_kg']
            if self.prior:
                self.result['prior_mass_error_kg']=f/G-self.prior['mass_kg']
                if abs(self.result['prior_mass_error_kg'])>2*FORCE_ERROR/G:
                    self.edges.clear()
            self.stage='contact'
        else:
            self.result['lift_force_n']=f
            try:
                self.world.weigh(self.spec.body_id,self.spec.session,self.lift_view,self.rest_forces,
                                 forces,[s.support_n for s in self.samples])
            except ValueError as exc:
                self.stop(str(exc))
            self.result['balance']=self.world.load
            self.stage='carrying'
        self.samples=[]

    def contact(self,view,gap,normal):
        self.check(self.stage=='contact','unexpected contact')
        self.frame(view)
        self.check(type(gap) in (float,int) and 0<gap<=self.spec.view.size_m[0]
                   and type(normal) in (float,int) and .22<=normal<self.spec.force_limit_n,
                   'invalid contact evidence')
        tactile=self.spec.view.size_m[0]-gap
        depth=self.spec.view.size_m[0]-view.size_m[0]
        self.check(WIDTH_ERROR<tactile<=self.spec.compression_limit_m and
                   abs(tactile-depth)<=WIDTH_ERROR and depth>WIDTH_ERROR and
                   math.dist(view.center_m,self.spec.view.center_m)<=.002,'vision touch disagreement')
        self.normal=normal
        self.result.update(normal_n=normal,visual_compression_m=depth,tactile_compression_m=tactile,
                           secant_stiffness_n_m=normal/depth)
        self.stage='shear'

    def next_probe(self):
        """Выбираем отношение касательной силы к нормальной на каждой площадке.

        Два противоположных микросдвига на опоре. Прошлый диапазон только
        задаёт порядок проверок. Нужны новые наблюдения по обе стороны порога.
        """
        self.check(self.stage=='shear' and self.pending is None,'unconfirmed friction sample')
        required=(self.result['weight_n']+FORCE_ERROR)*1.10
        reserve=2*(self.normal-FORCE_ERROR)*self.lo-required
        if self.hi is not None:
            ambiguous=reserve<=0<2*(self.normal-FORCE_ERROR)*self.hi-required
        if self.hi is not None and self.hi-self.lo<=(.006 if ambiguous else .05):
            self.result['friction']=[self.lo,self.hi]
            self.result['hold_reserve_n']=reserve
            self.check(reserve>0,'insufficient grip margin')
            self.stage='probe'
            return None
        self.check(len(self.probes)<10,'friction unresolved')
        ceiling=self.hi if self.hi is not None else MAX_RATIO
        if self.edges:
            ratio=self.edges.pop(0)
            if not self.lo<ratio<=ceiling:
                self.edges.clear()
                ratio=(self.lo+ceiling)/2
        elif self.hi is None and self.lo>0:
            self.check(self.lo<MAX_RATIO-1e-8,'friction outside sensor range')
            ratio=MAX_RATIO
        else:
            ratio=(self.lo+ceiling)/2
        self.pending=ratio
        return ratio*self.normal

    def shear(self,obs):
        ratio=self.pending
        self.check(ratio is not None and abs(obs.force_n-ratio*self.normal)<1e-6,
                   'unmatched friction sample')
        self.pending=None
        self.check(obs.slip_m<.000005 or obs.slip_m>.00002,'uncertain slip')
        slip=obs.slip_m>.00002
        self.probes.append(dict(ratio=ratio,slip=slip,shift_m=obs.slip_m))
        if slip:
            self.hi=ratio
            self.edges.clear()
        else:
            self.lo=ratio

    def lifted(self,view,world):
        self.check(self.stage=='probe' and world.motion_observed and not world.reason
                   and world.current==view and world.body==(self.spec.body_id,self.spec.session)
                   and world.initial==self.spec.view,'lift evidence missing')
        self.frame(view)
        self.world,self.lift_view=world,view
        self.stage='wrist'

    def released(self,view,world,points):
        self.check(self.stage=='carrying' and world.current==view and not world.reason and
                   world.initial==self.spec.view and world.body==(self.spec.body_id,self.spec.session)
                   and world.pending is None and world.steps[-1]['phase']=='release',
                   'release evidence missing')
        self.frame(view)
        remaining=self.spec.view.size_m[0]-view.size_m[0]
        depth=self.result['visual_compression_m']
        self.check(-WIDTH_ERROR<=remaining<=depth+WIDTH_ERROR,'unresolved recovery')
        self.result.update(residual_m=remaining,recovered_fraction=max(0.,min(1.,1-remaining/depth)))
        self.hull=contact_patch(points,view.center_m,view.size_m)
        self.stage='settled'
