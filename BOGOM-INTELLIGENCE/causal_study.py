# SPDX-License-Identifier: AGPL-3.0-only
"""Выбор и проверка парных вмешательств. Входы — измерения, без доступа к симулятору."""
from dataclasses import dataclass, asdict
import math
import random
from statistics import median

SCHEMA='bogom.causal-study/1'
CALIBRATION='isolated-contact-v1'
FACTORS=('normal_n','shear_n','light')
LEVELS=((.06,.18),(.014,.092),(.2,.8))
OUTPUTS=('compression_mm','shift_mm')
# Максимальная ошибка одного отсчёта и минимальный различимый эффект для стенда.
ERROR=(.006,.002)
RESOLUTION=(.030,.010)
EDGES=tuple((axis,base) for axis in range(3) for base in range(8) if not base&(1<<axis))


def finite(x):
    return type(x) in (float,int) and math.isfinite(x)


def settings(cell):
    if type(cell) is not int or not 0<=cell<8:
        raise ValueError('invalid intervention')
    return tuple(pair[(cell>>i)&1] for i,pair in enumerate(LEVELS))


@dataclass(frozen=True)
class Station:
    """Выделенный неподвижный образец в изолированной ячейке. Класс не нужен."""
    session: str
    track: str
    geometry: tuple
    margin_m: float
    calibration: str=CALIBRATION
    mode: str='virtual'

    def __post_init__(self):
        if self.mode!='virtual' or self.calibration!=CALIBRATION:
            raise ValueError('isolated virtual fixture only')
        if any(type(s) is not str or not s.isascii() or not s.isalnum() or not 1<=len(s)<=64
               for s in (self.session,self.track)):
            raise ValueError('ambiguous track')
        if (type(self.geometry) is not tuple or len(self.geometry)!=9 or
                not all(finite(x) and abs(x)<=1 for x in self.geometry) or
                not all(.012<=x<=.104 for x in self.geometry[:3]) or
                not finite(self.margin_m) or not .0005<self.margin_m<.06):
            raise ValueError('unknown support or scale')

    def key(self):
        return [self.calibration]+[round(r,4) for r in self.geometry]


@dataclass(frozen=True)
class Request:
    session: str
    track: str
    sequence: int
    cell: int


@dataclass(frozen=True)
class Measurement:
    session: str
    track: str
    sequence: int
    normal_n: float
    shear_n: float
    light: float
    initial_width_m: float
    loaded_width_m: float
    gap_m: float
    shift_m: float
    restored_width_m: float
    margin_m: float


def evaluate(deltas,i):
    # Первые три пары образуют прогноз. Четвёртая не участвует в его выборе.
    predicted=median(deltas[:3])
    lo=min(deltas)-2*ERROR[i]
    hi=max(deltas)+2*ERROR[i]
    if abs(deltas[-1]-predicted)>4*ERROR[i] or max(deltas)-min(deltas)>4*ERROR[i]:
        status='inconclusive'
    elif lo>RESOLUTION[i]:
        status='increase'
    elif hi<-RESOLUTION[i]:
        status='decrease'
    elif max(abs(lo),abs(hi))<=RESOLUTION[i]:
        status='below_resolution'
    else:
        status='inconclusive'
    return dict(status=status,predicted=predicted,held_out=deltas[-1],
                interval=[lo,hi],deltas=deltas)


def interactions(comparisons):
    """Разность двух эффектов при изменении ещё одного фактора, третий фиксирован."""
    result=[]
    for row in comparisons:
        for alt in comparisons:
            bit=alt['base']^row['base']
            if (row['factor']!=alt['factor'] or alt['base']<=row['base'] or bit not in (1,2,4)):
                continue
            for i,name in enumerate(OUTPUTS):
                a,b=row['effects'][name],alt['effects'][name]
                if 'inconclusive' in (a['status'],b['status']):
                    continue
                lo=b['interval'][0]-a['interval'][1]
                hi=b['interval'][1]-a['interval'][0]
                if lo>RESOLUTION[i] or hi<-RESOLUTION[i]:
                    result.append(dict(factor=row['factor'],modifier=FACTORS[bit.bit_length()-1],
                                       outcome=name,bases=[row['base'],alt['base']],interval=[lo,hi]))
    return result


class Experiment:
    """Планировщик выбирает контраст и порядок проб, не получает ответов из истории."""
    def __init__(self,station,seed,budget=64,hints=(),reference=()):
        if type(station) is not Station or type(seed) is not int or not 0<=seed<2**63:
            raise ValueError('invalid experiment')
        if type(budget) is not int or not 8<=budget<=96:
            raise ValueError('invalid budget')
        self.station=station
        self.seed=seed
        self.rng=random.Random(seed)
        self.budget=budget
        self.hints=tuple(tuple(q) for q in hints)
        if len(self.hints)>12 or any(q not in EDGES for q in self.hints):
            raise ValueError('invalid prior')
        self.reference=tuple(tuple(q) for q in reference)
        if len(self.reference)>24 or any(len(q)!=4 or q[:2] not in EDGES or q[2] not in (0,1)
                                         or not finite(q[3]) or abs(q[3])>3 for q in self.reference):
            raise ValueError('invalid comparison memory')
        self.rechecks=[]
        self.changed=False
        self.log=[]
        self.rows=[]
        self.values={}
        self.queue=[]
        self.pending=None
        self.reason=None
        self.next_prediction=None
        self.plan=[]

    def stop(self,reason):
        self.reason=self.reason or reason
        raise ValueError(self.reason)

    def choose(self,*,preview=False):
        """Отдаём приоритет непроверенным факторам и контрастам с заметным расхождением."""
        tested={(FACTORS.index(q['factor']),q['base']) for q in self.rows}
        candidates=[]
        for axis,base in EDGES:
            if (axis,base) in tested:
                continue
            other=base|(1<<axis)
            past=[q for q in self.rows if q['factor']==FACTORS[axis]]
            # Нельзя завершать исследование, пока остались невидимые условия.
            # При известных концах ребра сравниваем ожидаемый эффект с уже
            # проверенными контрастами этого фактора. Это только подсказка
            # для выбора: подтверждение всегда требует отдельного вмешательства.
            unseen=sum(q not in self.values for q in (base,other))
            distance=min((bin(base^q['base']).count('1') for q in past),default=2)
            observed=surprise=0.
            if not unseen:
                difference=[median(b)-median(a) for a,b in zip(self.values[base],self.values[other])]
                observed=max(abs(v)/res for v,res in zip(difference,RESOLUTION))
                if past:
                    surprise=min(max(abs(v-row['effects'][k]['predicted'])/res
                                     for k,v,res in zip(OUTPUTS,difference,RESOLUTION)) for row in past)
            uncertain=any(e['status']=='inconclusive' for q in past for e in q['effects'].values())
            if len(past)>=2 and not unseen and surprise<1. and not uncertain:
                continue
            cost=sum(settings(base)[:2])+sum(settings(other)[:2])
            hint=not self.changed and (axis,base) in self.hints
            priority=(150*int(not past)+36*unseen+16*int(len(past)==1)
                      +10*distance+min(25.,8*surprise)+min(6.,observed)+6*int(hint)-cost)
            candidates.append((priority,axis,base,dict(covered=len(past),novel=unseen,
                              contrast_score=observed,prior=hint,surprise=surprise)))
        if not candidates:
            return False
        if preview:
            return True
        _,axis,base,why=max(candidates,key=lambda q:(q[0],-q[1],-q[2]))
        return self.schedule(axis,base,why)

    def schedule(self,axis,base,why):
        """Общий протокол восьми измерений для исследования и переноса."""
        if (axis,base) not in EDGES or self.queue or self.pending is not None:
            self.stop('invalid comparison')
        other=base|(1<<axis)
        directions=[0,1,0,1]
        self.rng.shuffle(directions)
        for flip in directions:
            self.queue.extend((other,base) if flip else (base,other))
        self.plan.append(dict(factor=FACTORS[axis],base=base,other=other,why=why,
                              order=list(self.queue),offset=len(self.log)))
        return True

    def next(self):
        if self.reason:
            raise ValueError(self.reason)
        if self.pending is not None:
            self.stop('feedback required')
        if not self.queue:
            if self.budget-len(self.log)<8 or not self.choose():
                return None
        self.pending=Request(self.station.session,self.station.track,len(self.log)+1,self.queue.pop(0))
        return self.pending

    def observe(self,frame):
        if self.reason:
            raise ValueError(self.reason)
        r=self.pending
        if (r is None or type(frame) is not Measurement or type(frame.sequence) is not int
                or (frame.session,frame.track,frame.sequence)!=(r.session,r.track,r.sequence)):
            self.stop('unmatched measurement')
        measured=(frame.normal_n,frame.shear_n,frame.light)
        if not all(map(finite,(*measured,frame.initial_width_m,frame.loaded_width_m,
                               frame.gap_m,frame.shift_m,frame.restored_width_m,frame.margin_m))):
            self.stop('invalid reading')
        if any(abs(a-b)>1e-6 for a,b in zip(measured,settings(r.cell))):
            self.stop('uncontrolled intervention')
        width=self.station.geometry[0]
        if (abs(frame.initial_width_m-width)>.000012 or abs(frame.restored_width_m-width)>.000012
                or frame.margin_m<=.0005 or abs(frame.margin_m-self.station.margin_m)>.0002):
            self.stop('baseline changed')
        if abs(frame.loaded_width_m-frame.gap_m)>.000018:
            self.stop('sensor disagreement')
        delta=1000*(frame.initial_width_m-frame.loaded_width_m)
        if not -.006<=delta<=2.8 or not 0<=frame.shift_m<=.0002:
            self.stop('measurement outside fixture')
        values=(delta,1000*frame.shift_m)
        for group,value in zip(self.values.setdefault(r.cell,([],[])),values):
            group.append(value)
        self.log.append(dict(cell=r.cell,reading=asdict(frame),values=list(values)))
        self.pending=None
        if len(self.queue) in (0,2):
            plan=self.plan[-1]
            series=self.log[plan['offset']:]
            diffs=[[],[]]
            for a,b in zip(series[::2],series[1::2]):
                if a['cell']!=plan['base']:
                    a,b=b,a
                for i in range(2):
                    diffs[i].append(b['values'][i]-a['values'][i])
            if self.queue:
                self.next_prediction=[median(d) for d in diffs]
                plan['prediction']=self.next_prediction
            else:
                effects={name:evaluate(diffs[i],i) for i,name in enumerate(OUTPUTS)}
                self.rows.append(dict(factor=plan['factor'],base=plan['base'],effects=effects))
                # Сравнение с прошлым опытом происходит после независимой
                # контрольной пары. При изменении отклика дальше планируем с нуля.
                for axis,base,i,prior in self.reference:
                    if plan['factor']!=FACTORS[axis] or plan['base']!=base:
                        continue
                    fresh=effects[OUTPUTS[i]]
                    verdict='consistent'
                    if fresh['status']=='inconclusive':
                        verdict='inconclusive'
                    elif abs(fresh['predicted']-prior)>4*ERROR[i]+RESOLUTION[i]:
                        verdict='changed'
                        self.changed=True
                    self.rechecks.append(dict(factor=plan['factor'],base=base,outcome=OUTPUTS[i],
                                              prior=prior,measured=fresh['predicted'],
                                              after=len(self.log),verdict=verdict))
                self.next_prediction=None

    def result(self):
        closed=self.pending is None and not self.queue and not self.reason
        if closed and self.budget-len(self.log)>=8:
            # Не меняем генератор случайных чисел при чтении результата.
            closed=not self.choose(preview=True)
        status='stopped' if self.reason else 'open'
        if closed:
            status='complete' if len(self.values)==8 and all(sum(q['factor']==f for q in self.rows)>=2 for f in FACTORS) else 'limited'
        return dict(schema=SCHEMA,station=asdict(self.station),seed=self.seed,budget=self.budget,
                    hints=[list(q) for q in self.hints],reference=[list(q) for q in self.reference],
                    rechecks=self.rechecks if closed else [],source='virtual',command_ready=False,
                    status=status,reason=self.reason,plan=self.plan,log=self.log,
                    comparisons=self.rows if closed else [],interactions=interactions(self.rows) if closed else [])
