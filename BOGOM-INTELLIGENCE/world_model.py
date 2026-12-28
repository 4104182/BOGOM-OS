# SPDX-License-Identifier: AGPL-3.0-only
"""Локальная 3D-модель. Измерения и прогнозы в мм, действия только в изолированной ячейке."""
from dataclasses import dataclass
import math
from itertools import product

from load_evidence import balance_load

ZERO=(0.,0.,0.)
AXES=((1.,0.,0.),(0.,1.,0.),(0.,0.,1.))
SCHEMA='bogom.internal-world/1'
MARGIN=2.2
STEP=6.
GOAL_TOLERANCE=.18
ERROR=.09


def add(a,b):
    return tuple(x+y for x,y in zip(a,b))


def delta(a,b):
    return tuple(x-y for x,y in zip(a,b))


def scale(a,k):
    return tuple(x*k for x in a)


def transform(matrix,v):
    # Столбцы — отклик на единичный сигнал вдоль каждой оси.
    return tuple(sum(x*y for x,y in zip(row,v)) for row in zip(*matrix))


def solve(matrix,v):
    """Решаем систему с выбором главного элемента, вырожденный случай запрещён."""
    rows=[list(r) for r in zip(*matrix,v)]
    for i in range(3):
        k=max(range(i,3),key=lambda j:abs(rows[j][i]))
        rows[k],rows[i]=rows[i],rows[k]
        if abs(rows[i][i])<.08:
            raise ValueError('unobservable direction')
        rows[i]=[x/rows[i][i] for x in rows[i]]
        for j in range(3):
            if j!=i:
                rows[j]=list(delta(rows[j],scale(rows[i],rows[j][i])))
    return tuple(row[-1] for row in rows)


def vector(v):
    return (type(v) in (tuple,list) and len(v)==3 and
            all(type(x) in (float,int) and math.isfinite(x) and abs(x)<=100 for x in v))


def label(s):
    return type(s) is str and s.isascii() and s.isalnum() and 0<len(s)<=48


@dataclass(frozen=True)
class Scope:
    session: str
    body: str
    tool: str
    target: str
    goal: tuple
    mode: str='virtual'
    calibration: str='isolated-cartesian-mm/1'

    def __post_init__(self):
        if (self.mode!='virtual' or self.calibration not in ('isolated-cartesian-mm/1','isolated-curved-mm/1')
                or not all(label(s) for s in (self.session,self.body,self.tool,self.target))
                or self.target=='self' or not vector(self.goal) or type(self.goal) is not tuple
                or max(map(abs,self.goal))>46):
            raise ValueError('invalid virtual world')

    def key(self):
        return [self.calibration,self.body,self.tool]


@dataclass(frozen=True)
class Query:
    session: str
    body: str
    sequence: int
    mode: str
    signal: tuple
    check_mm: tuple


@dataclass(frozen=True)
class Reading:
    query: Query
    # Видимые границы тел в системе ячейки, независимые каналы хода и нагрузки.
    tracks: list
    encoder: list
    object_motion: list
    witness: list
    rest: list
    wrist: list
    support: list
    returned_mm: float
    # Необязательный канал стенда. Границы локализации и поперечный ход.
    uncertainty: dict = None


@dataclass(frozen=True)
class Box:
    name: str
    center: tuple
    half: tuple


@dataclass(frozen=True)
class Scene:
    hand: Box
    item: Box
    walls: tuple


def observe(reading,query,scope,old):
    if (type(reading) is not Reading or type(reading.query) is not Query or reading.query!=query
            or type(reading.query.sequence) is not int):
        raise ValueError('wrong body or frame')
    if not all(vector(a) for a in (reading.encoder,reading.object_motion,reading.witness)):
        raise ValueError('invalid position signal')
    if (type(reading.returned_mm) not in (int,float) or not 0<=reading.returned_mm<=.01
            or math.dist(reading.witness,query.check_mm)>.01):
        raise ValueError('reference mismatch')
    if not all(type(samples) is list and len(samples)==3 for samples in
               (reading.rest,reading.wrist,reading.support)):
        raise ValueError('missing load evidence')
    required='external' if query.mode in ('free','isolated') else 'wrist'
    if balance_load(reading.rest,reading.wrist,reading.support)['state']!=required:
        raise ValueError('unverified load')
    if type(reading.tracks) is not list or not 2<=len(reading.tracks)<=10:
        raise ValueError('invalid observation')
    boxes={}
    for name,lo,hi in reading.tracks:
        if (not label(name) or name in boxes or not vector(lo) or not vector(hi)
                or not all(-50<=x<y<=50 for x,y in zip(lo,hi))):
            raise ValueError('ambiguous scene')
        boxes[name]=Box(name,scale(add(lo,hi),.5),scale(delta(hi,lo),.5))
    if 'self' not in boxes or scope.target not in boxes:
        raise ValueError('lost target')
    scene=Scene(boxes.pop('self'),boxes.pop(scope.target),tuple(boxes[k] for k in sorted(boxes)))
    if old:
        for a,b,motion in ((old.hand,scene.hand,reading.encoder),(old.item,scene.item,reading.object_motion)):
            if math.dist(a.half,b.half)>.01:
                raise ValueError('shape changed')
            measured=motion if query.mode=='advance' else ZERO
            if math.dist(delta(b.center,a.center),measured)>.025:
                raise ValueError('motion channels disagree')
    if query.mode in ('scan','inspect','isolated') and math.dist(reading.encoder,ZERO)>.015:
        raise ValueError('uncontrolled actuator')
    if query.mode in ('scan','inspect','isolated','free') and math.dist(reading.object_motion,ZERO)>.015:
        raise ValueError('external motion')
    if query.mode=='free' and math.dist(reading.encoder,ZERO)<.15:
        raise ValueError('unresponsive actuator')
    return scene


def crosses(start,end,half,wall,margin=MARGIN):
    """Пересечение всего отрезка с расширенным объёмом, включая касание."""
    low,high=0.,1.
    for a,b,r,c,w in zip(start,end,half,wall.center,wall.half):
        lower,upper=c-w-r-margin,c+w+r+margin
        if abs(b-a)<1e-10:
            if a<lower or a>upper:
                return False
            continue
        i,j=sorted(((lower-a)/(b-a),(upper-a)/(b-a)))
        low,high=max(low,i),min(high,j)
        if low>high:
            return False
    return True


def clear(box,start,end,walls,margin=MARGIN):
    return (all(max(abs(a),abs(b))+h+margin<=50 for a,b,h in zip(start,end,box.half))
            and not any(crosses(start,end,box.half,w,margin) for w in walls))


@dataclass(frozen=True)
class Dynamics:
    arm: tuple
    contact: tuple

    def forward(self,u):
        hand=transform(self.arm,u)
        return hand,transform(self.contact,hand)

    def inverse(self,wanted):
        return solve(self.arm,solve(self.contact,wanted))

    def errors(self,u,measured_hand,measured_item):
        h,p=self.forward(u)
        return dict(body=math.dist(h,measured_hand),
                    contact=math.dist(transform(self.contact,measured_hand),measured_item),
                    end=math.dist(p,measured_item))


def identify(pairs):
    arm=tuple(scale(delta(p.encoder,n.encoder),1/6) for p,n in pairs)
    combined=tuple(scale(delta(p.object_motion,n.object_motion),1/6) for p,n in pairs)
    contact=tuple(transform(combined,solve(arm,unit)) for unit in AXES)
    for matrix in (arm,contact):
        if any(math.dist(ZERO,solve(matrix,c))>2.2 for c in AXES):
            raise ValueError('unobservable direction')
        if any(math.dist(ZERO,c)>1.65 for c in matrix):
            raise ValueError('response outside calibration')
    return Dynamics(arm,contact)


def paths(scene,goal):
    """Прямой маршрут, обходы рёбер и углов в трёх измерениях."""
    start=scene.item.center
    yield 'direct',[goal]
    direction=max(range(3),key=lambda i:abs(goal[i]-start[i]))
    others=[i for i in range(3) if i!=direction]
    offset=delta(scene.hand.center,start)
    for wall in scene.walls:
        if not (crosses(start,goal,scene.item.half,wall,5.)
                or crosses(scene.hand.center,add(goal,offset),scene.hand.half,wall,5.)):
            continue
        for sign in product((-1,0,1),repeat=2):
            if not any(sign):
                continue
            entry,exit_point=list(start),list(goal)
            for i,s in zip(others,sign):
                if s:
                    pad=max(scene.item.half[i],scene.hand.half[i]-s*offset[i])
                    entry[i]=exit_point[i]=wall.center[i]+s*(wall.half[i]+pad+MARGIN+4.)
            yield wall.name+str(sign),[tuple(entry),tuple(exit_point),goal]
            # Вторая альтернатива с диагональным подходом и отходом.
            # Проверка всей траектории обязательна и для этого сокращения.
            d=direction
            sense=1 if goal[d]>start[d] else -1
            buffer=max(scene.item.half[d],scene.hand.half[d])+wall.half[d]+MARGIN+5.
            entry[d]=wall.center[d]-sense*buffer
            exit_point[d]=wall.center[d]+sense*buffer
            corners=[tuple(q) for q in (entry,exit_point) if
                     sense*(q[d]-start[d])>0 and sense*(goal[d]-q[d])>0]
            if corners:
                yield wall.name+str(sign)+'slant',corners+[goal]


def plan(scene,dynamics,goal):
    """Сравниваем целые последовательности. Наружу передаётся только первый шаг."""
    options=[]
    best=None
    for via,route in paths(scene,goal):
        hand,item=scene.hand.center,scene.item.center
        first=None
        cost=0.
        steps=0
        path=[]
        failure=None
        for waypoint in route:
            desired=delta(waypoint,item)
            if math.dist(desired,ZERO)<GOAL_TOLERANCE/2:
                continue
            signal=dynamics.inverse(desired)
            n=max(1,math.ceil(math.dist(signal,ZERO)/STEP))
            control=scale(signal,1/n)
            dh,dp=dynamics.forward(signal)
            next_hand,next_item=add(hand,dh),add(item,dp)
            if not clear(scene.item,item,next_item,scene.walls):
                failure='item'
            elif not clear(scene.hand,hand,next_hand,scene.walls):
                failure='body'
            if failure:
                break
            if first is None:
                first=control
            cost+=math.dist(signal,ZERO)+.45*n+.2*math.dist(hand,next_hand)
            steps+=n
            hand,item=next_hand,next_item
            path.append(dict(signal=control,repeat=n,hand=hand,item=item))
        options.append(dict(via=via,rejected=failure,cost=None if failure else cost,steps=steps))
        if not failure and first is not None and (best is None or cost<best['cost']):
            best=dict(via=via,cost=cost,first=first,rollout=path,steps=steps)
    return dict(options=options,selected=best)
