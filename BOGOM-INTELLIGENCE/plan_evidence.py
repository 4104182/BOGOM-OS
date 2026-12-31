# SPDX-License-Identifier: AGPL-3.0-only
"""Основания решения. Пересмотр добавляет запись со ссылкой на предыдущую."""
from hashlib import sha256
from itertools import zip_longest
import math

from experiment_memory import encode
from world_model import MARGIN,add,delta,scale


def aligned(*streams):
    """Сверяем каждую позицию и не теряем хвост более длинной записи на Python 3.9."""
    absent = object()
    for row in zip_longest(*streams, fillvalue=absent):
        if any(value is absent for value in row):
            raise ValueError('incomplete paired observations')
        yield row


def digest(value):
    return sha256(encode(value).encode()).hexdigest()


def alternative(scene,goal,bounds):
    """Ищем конкретное положение преграды в пределах погрешности, при котором
    отрезок предмета теряет зазор. Это возможное объяснение, а не наблюдение."""
    start=scene.item.center
    widths=dict(bounds.radii)
    for wall in scene.walls:
        radius=widths[wall.name]
        lo,hi=0.,1.
        for x,y,w,r,h in zip(start,goal,wall.center,scene.item.half,wall.half):
            limit=r+h+MARGIN+radius
            if abs(y-x)<1e-10:
                if abs(x-w)>limit:
                    lo=2.
                continue
            left,right=sorted(((w-limit-x)/(y-x),(w+limit-x)/(y-x)))
            lo,hi=max(lo,left),min(hi,right)
        if lo>hi:
            continue
        t=(lo+hi)/2
        point=add(start,scale(delta(goal,start),t))
        other=tuple(max(max(-50+h,c-radius),min(min(50-h,c+radius),x))
                    for c,h,x in zip(wall.center,wall.half,point))
        if all(abs(w-x)<=h+r+MARGIN for w,x,h,r in zip(other,point,wall.half,scene.item.half)):
            return dict(obstacle=wall.name,estimated_center=wall.center,possible_center=other,
                        allowed_shift=radius,path_fraction=t,source='imagined')
    return None


def initial(scope,entry,scene,bounds,events):
    direct=entry['comparison']['options'][0]
    risk=direct['estimated_clear'] and direct['rejected'] in ('body','item')
    alternatives=alternative(scene,scope.goal,bounds) if risk else None
    return dict(schema='bogom.plan-review/1',session=scope.session,body=scope.body,
                calibration=scope.calibration,version=entry['version'],after_event=len(events),
                evidence=digest(events),test='independent_range',previous=None,
                estimated_path=direct['estimated_clear'],alternative=alternatives,
                proposed_by='virtual_planner',status='defer',learning=False,
                authorship=None,command_ready=False)


def reassess(first,previous,current,before,after,event):
    """Сужение интервала из зависимого источника само по себе ничего не подтверждает."""
    old,fresh=before['radius'],after['radius']
    common=sorted(set(before['dependencies']) & set(after['dependencies']))
    contradictory=set(old)!=set(fresh)
    narrower=False
    for a,b in zip(previous.walls,current.walls):
        if a.name!=b.name:
            contradictory=True
            break
        dist=max(abs(x-y) for x,y in zip(a.center,b.center))
        if dist>old[a.name]+fresh[a.name]+1e-8 or math.dist(a.half,b.half)>.01:
            contradictory=True
        if dist+old[a.name]>fresh[a.name]+1e-8:
            narrower=True
    if contradictory:
        status,stop='inconsistent',True
    elif common:
        # Неизменившийся интервал допускает только уже устойчивый обход.
        status,stop='defer',narrower
    else:
        status,stop=('updated' if narrower else 'defer'),False
    return dict(schema=first['schema'],session=first['session'],previous=digest(first),
                after_event=event['query']['sequence'],evidence=digest(event),
                shared=common,status=status,stop=stop,learning=False,
                authorship=None,command_ready=False)


def rows(report):
    """Привязка аудита к исходному журналу. Проверяется при чтении."""
    for review in report.get('reviews',()):
        yield digest(review),review['previous'],encode(review)
