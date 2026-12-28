# SPDX-License-Identifier: AGPL-3.0-only
"""Мысленные опыты на неизменяемой сцене. Здесь нет датчиков, записи опыта или исполнения."""
from dataclasses import dataclass,replace
import math

from world_model import (ZERO,STEP,MARGIN,GOAL_TOLERANCE,add,delta,scale,
                         clear,paths,vector)

# Стоимость в условных единицах симуляции, без вероятностной трактовки.
LOOK_COST=2.5
MAX_STEPS=36


@dataclass(frozen=True)
class Bounds:
    # Неопределённость положения стенок, коэффициенты бокового хода,
    # остаточная ошибка за один такт. Коэффициенты раздельны для двух тел.
    radii: tuple=()
    bend: tuple=(0.,0.)
    error: tuple=(.003,.003)
    refinable: bool=False

    def __post_init__(self):
        if (len(self.bend)!=2 or len(self.error)!=2 or
                len(dict(self.radii))!=len(self.radii) or
                any(type(x) not in (int,float) or not 0<=x<=20
                    for x in (*self.bend,*self.error,*dict(self.radii).values()))):
            raise ValueError('invalid uncertainty')

    def enlarge(self,scene):
        widths=dict(self.radii)
        if widths and set(widths)!={box.name for box in scene.walls}:
            raise ValueError('missing obstacle bound')
        return replace(scene,walls=tuple(replace(w,half=tuple(x+widths.get(w.name,0.)
                              for x in w.half)) for w in scene.walls))


def routes(scene,expanded,goal):
    seen=set()
    for prefix,context in (('',scene),('wide/',expanded)):
        if prefix and context==scene:
            break
        for via,route in paths(context,goal):
            key=tuple(route)
            if key not in seen:
                seen.add(key)
                yield prefix+via,route


def legs(scene,dynamics,route):
    hand,item=scene.hand.center,scene.item.center
    for target in route:
        wanted=delta(target,item)
        if math.dist(wanted,ZERO)<GOAL_TOLERANCE/2:
            continue
        command=dynamics.inverse(wanted)
        dh,dp=dynamics.forward(command)
        h,p=add(hand,dh),add(item,dp)
        yield command,(hand,item),(h,p)
        hand,item=h,p


def hazard(scene,segment,bounds,count,used):
    """Проверяем непрерывную траекторию. Ошибки концов шагов могут складываться,
    боковое отклонение внутри одного шага учитывается один раз."""
    command,starts,ends=segment
    amplitude=math.dist(command,ZERO)/count
    for i,box in ((1,scene.item),(0,scene.hand)):
        extra=bounds.bend[i]*amplitude**2+bounds.error[i]*(used+count)
        if not clear(box,starts[i],ends[i],scene.walls,MARGIN+extra):
            return 'item' if i else 'body'
    return None


def attempt(scene,segments,bounds,remaining):
    # На каждом прямом участке перебираем число шагов по возрастанию.
    # Более ранний допустимый вариант оставляет больше бюджета и меньшую
    # накопленную погрешность для всех оставшихся участков.
    path=[]
    used=0
    cost=0.
    fast_failure=None
    for segment in segments:
        command,starts,ends=segment
        length=math.dist(command,ZERO)
        count=minimum=max(1,math.ceil(length/STEP))
        if used+count>remaining:
            return None,'budget',fast_failure
        while True:
            failure=hazard(scene,segment,bounds,count,used)
            if failure is None:
                break
            if fast_failure is None:
                fast_failure=failure
            # При нулевом изгибе следующие шаги только добавят погрешности.
            part=int(failure=='item')
            if used+count>=remaining or not bounds.bend[part]:
                return None,failure,fast_failure
            # Если даже прямая без бокового хода не проходит, дробление бесполезно.
            if count==minimum and hazard(scene,segment,replace(bounds,bend=(0.,0.)),count,used):
                return None,failure,fast_failure
            count+=1
        used+=count
        cost+=length+.45*count+.2*math.dist(starts[0],ends[0])
        path.append(dict(signal=scale(command,1/count),repeat=count,minimum=minimum,
                         hand=ends[0],item=ends[1]))
    if not path:
        return None,'empty',None
    return dict(cost=cost,steps=used,rollout=path,first=path[0]['signal'],
                shorter_steps=any(s['repeat']>s['minimum'] for s in path)),None,fast_failure


def prefer(current,candidate,via):
    if candidate is None:
        return current
    if current is None or (candidate['cost'],candidate['steps'],via)<(
            current['cost'],current['steps'],current['via']):
        return dict(candidate,via=via)
    return current


def deliberate(scene,dynamics,goal,bounds,remaining=MAX_STEPS):
    """Ищем наименьшую стоимость среди проверенных вариантов с допустимым запасом."""
    if (type(goal) is not tuple or not vector(goal) or max(map(abs,goal))>46 or
            type(remaining) is not int or not 0<=remaining<=MAX_STEPS):
        raise ValueError('invalid goal or horizon')
    expanded=bounds.enlarge(scene)
    options=[]
    best=precise=None
    if math.dist(scene.item.center,goal)<=GOAL_TOLERANCE:
        return dict(decision='arrived',options=[],selected=None)
    for via,route in routes(scene,expanded,goal):
        chain=tuple(legs(scene,dynamics,route))
        candidate,reason,fast=attempt(expanded,chain,bounds,remaining)
        exact=candidate
        if scene!=expanded:
            exact,_,_=attempt(scene,chain,bounds,remaining)
        precise=prefer(precise,exact,via)
        best=prefer(best,candidate,via)
        options.append(dict(via=via,rejected=reason,full_step_risk=fast,
                            steps=candidate['steps'] if candidate else None,
                            cost=candidate['cost'] if candidate else None,
                            estimated_clear=exact is not None))
    # Оценка пользы измерения условна. Даже если точечная оценка допускает
    # проход, движение планируется только после нового измерения.
    inspect=(bounds.refinable and precise is not None and
             (best is None or precise['cost']+LOOK_COST<best['cost']))
    result=dict(options=options,selected=None,
                assumed_cost=precise['cost'] if precise else None,
                robust_cost=best['cost'] if best else None)
    if inspect:
        return dict(result,decision='inspect',look_cost=LOOK_COST)
    if best is None:
        reason='step budget' if any(q['rejected']=='budget' for q in options) else 'no clear route'
        return dict(result,decision='stop',reason=reason)
    return dict(result,decision='advance',selected=best)
