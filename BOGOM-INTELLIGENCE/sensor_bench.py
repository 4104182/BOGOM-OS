# SPDX-License-Identifier: AGPL-3.0-only
"""Отдельные измерители виртуального перемещения в двух фазах."""
from plan_evidence import digest

BANK=[
    dict(source='beacons',method='ranges',causes=['landmarks'],cost=2),
    dict(source='optical',method='opposite',causes=['optics'],cost=3),
    dict(source='scale',method='relative',causes=['track'],cost=4),
]


def readout(channel,token,values):
    row=next(r for r in BANK if r['source']==channel)
    pairs=[]
    for i,x in enumerate(values):
        offset=.08*(1+i)
        if row['method']=='ranges':
            a,b=(x+1)**2,(x-1)**2
        elif row['method']=='opposite':
            a,b=x,-x
        else:
            a,b=0.,x
        pairs.append([offset+a,offset+b])
    return dict(source=channel,method=row['method'],causes=row['causes'],ticket=token,pairs=pairs)


def instrument(effect):
    a,b=effect
    def read(channel,token):
        return readout(channel,token,[.4*a,.6*b,a,b])
    return read


def advance(library,allowed=lambda:True):
    """Проверка принятой версии в фоне без подмены показаний и обучения на собственном ответе."""
    from transfer_library import active,scope
    from transfer_bench import jobs,objective,calibrator,mechanics,examples,trace
    events,_=library.history()
    done={e['version'] for e in events if 'trust' in e and e['sample']=='background-v1'}
    for idx,(task,body) in enumerate(jobs()):
        t,b=objective(task),calibrator(body)
        v=active(events,scope(t,b))
        if not v or v['id'] in done or v['mapping']['binding']!=digest(b):
            continue
        if not allowed():
            return False
        row=examples(task,body,10801200+idx,1)[0]
        p=library.forecast(t,b,row['context'])
        if p['choice'] is None:
            continue
        value=mechanics(body)[p['choice']]
        library.inspect(p['version'],row['context'],p['choice'],trace(value),'background-v1',
                        BANK,instrument(value),budget=9,scores=row['scores'],allowed=allowed)
        return True
    return False
