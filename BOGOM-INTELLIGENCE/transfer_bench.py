# SPDX-License-Identifier: AGPL-3.0-only
"""Изолированные тела. Доступ к устройствам отсутствует. Оценка цели известна только стенду."""
import random

from portable_policy import require
from transfer_library import active,scope

BODIES=('hand','rover','avatar')
TASKS=('reach','balance','align')


def objective(kind):
    names={'reach':['target_x','target_y'],'balance':['tilt','support'],'align':['offset','level']}
    return dict(name=kind,revision='virtual-1',inputs=names[kind],effects=['dx','dy'],tolerance=.00001)


def mechanics(body):
    """Виртуальные приводы имеют разные оси, число входов и конечные положения."""
    if body=='hand':
        links=[(-1,0),(1,0),(0,1),(0,-1),(.8,.7),(-.7,.8),(.65,-.8),(-.9,-.6),(.2,.15)]
        return {f'joint{i}':(.82*a+.14*b,.91*b-.08*a) for i,(a,b) in enumerate(links)}
    if body=='rover':
        wheels=[(.9,.9),(.9,-.9),(-.9,.9),(-1,-1),(.4,1),(-1,.35),(.24,-.63)]
        return {f'wheels{i}':(.46*(l+r),.5*(r-l)) for i,(l,r) in enumerate(wheels)}
    if body=='avatar':
        poses=[(0,-1,.3),(0,1,-.8),(-1,0,1),(1,.2,-1),(-.8,-1,0),(.9,-1,-1),
               (.95,.85,.1),(-.85,.9,.4),(.05,0,.7),(.55,.35,-.3),(-.75,-.4,-.6)]
        return {f'pose{i}':(-.77*b+.18*c,.72*a+.25*c) for i,(a,b,c) in enumerate(poses)}
    raise ValueError('unknown fixture')


def trace(effect):
    a,b=effect
    return [dict(source=k,causes=[cause],mid=dict(dx=.4*a,dy=.6*b),end=dict(dx=a,dy=b))
            for k,cause in [('local','encoder'),('external','world')]]


def witnesses(body):
    return {k:trace(effect) for k,effect in mechanics(body).items()}


def calibrator(body):
    return dict(name=body,revision='virtual-1',noise=.0001,
                actions={k:[trace(effect),trace(effect)] for k,effect in mechanics(body).items()})


def utility(kind,x,effect):
    a,b=effect
    if kind=='reach':
        return -(a-x['target_x'])**2-(b-x['target_y'])**2
    if kind=='balance':
        return -(a-b-x['tilt'])**2-.17*(b-x['support'])**2
    if kind=='align':
        return -abs(a-x['offset'])-.7*abs(b-x['level'])
    raise ValueError('missing task')


def examples(kind,body,seed,count):
    rng=random.Random(seed)
    options=mechanics(body)
    rows=[]
    for _ in range(count):
        x={k:rng.uniform(-1,1) for k in objective(kind)['inputs']}
        rows.append(dict(context=x,scores={k:utility(kind,x,e) for k,e in options.items()}))
    return rows


def jobs():
    return [(kind,b) for kind in TASKS for b in BODIES]


def advance(library,allowed=lambda:True):
    """Один шаг. Сначала сохраняется предложение, на следующем такте открывается экзамен."""
    events,_=library.history()
    last={e['key']:e for e in events}
    for i,(kind,body) in enumerate(jobs()):
        task=objective(kind)
        calibration=calibrator(body)
        prior=last.get(scope(task,calibration))
        if prior and prior['stage']!='frozen':
            continue
        if not allowed():
            return False
        seed=2504100+i*1000
        if prior:
            library.verify(prior['id'],calibration,examples(kind,body,seed+500,32),witnesses(body),allowed)
        else:
            source=active(events,scope(task,dict(name=BODIES[0]))) if body!=BODIES[0] else None
            library.propose(task,calibration,examples(kind,body,seed,4 if source else 28),
                            source['id'] if source else None,allowed)
        return True
    return False


def demo(library,kind,body,context):
    task=objective(kind)
    require(kind in TASKS and body in BODIES,'unsupported simulator')
    p=library.forecast(task,calibrator(body),context)
    if p['choice'] is None:
        return p
    from sensor_bench import BANK,instrument
    sample='trial-'+str(len(library.history()[0])+1)
    events,_=library.history()
    from probe_bench import archive,frame
    from probe_session import profile
    if not profile(events,active(events,scope(task,calibrator(body)))):
        library.learn_probes(p['version'],archive(body))
    from revision_bench import Lab as Scene
    source=Scene(body,p['version'],context,len(library.history()[0])+1,session='demo-'+body)
    gate=library.before_use(task,calibrator(body),context,source)
    if gate['choice'] is None or gate['choice']!=p['choice'] or gate['version']!=p['version']:
        return dict(gate,choice=None,confirmed=False,correct=False)
    effect=mechanics(body)[gate['choice']]
    scores={k:utility(kind,context,v) for k,v in mechanics(body).items()}
    frozen=frame(body,p['version'],p['choice'],context,sample,effect)
    event=library.investigate(p['version'],context,p['choice'],trace(effect),sample,
                              BANK,instrument(effect),snapshot=frozen,scores=scores)
    score=utility(kind,context,effect)
    best=max(scores.values())
    return dict(p,confirmed=event['stage']=='confirmed',correct=best-score<=task['tolerance'],
                effect=list(effect))
