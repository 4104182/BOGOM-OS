# SPDX-License-Identifier: AGPL-3.0-only
"""Создание правила выбора по наблюдаемой пользе. Модель не видит кодов приводов."""
from math import fsum,isfinite,sqrt

from plan_evidence import digest


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def name(k):
    return type(k) is str and 0<len(k)<=64 and k.isprintable() and k.strip()==k


def numeric(x):
    return type(x) in (float,int) and abs(x)<=10000 and isfinite(x)


def vector(row,keys):
    require(type(row) is dict and row.keys()==set(keys) and
            all(numeric(v) for v in row.values()),'channel mismatch')
    return [float(row[k]) for k in keys]


def contract(task):
    require(type(task) is dict and set(task)=={'name','revision','inputs','effects','tolerance'}
            and name(task['name']) and name(task['revision']) and
            numeric(task['tolerance']) and 0<=task['tolerance']<=1,'invalid task')
    for key in ('inputs','effects'):
        fields=task[key]
        require(type(fields) is list and 1<=len(fields)<=6 and all(map(name,fields))
                and len(set(fields))==len(fields),'invalid channels')
    require(not set(task['inputs']).intersection(task['effects']),'ambiguous channels')


def measure(frame,keys,noise):
    """Два независимых канала на середине и в конце опыта. Причина отказа задаётся явно."""
    require(type(frame) is list and len(frame)==2,'missing external reference')
    sources=set()
    traces=[]
    for sensor in frame:
        require(type(sensor) is dict and set(sensor)=={'source','causes','mid','end'}
                and name(sensor['source']) and type(sensor['causes']) is list and
                1<=len(sensor['causes'])<=8 and all(map(name,sensor['causes'])),'missing provenance')
        groups={sensor['source'],*sensor['causes']}
        require(not sources.intersection(groups),'shared calibration')
        sources.update(groups)
        traces.append(vector(sensor['mid'],keys)+vector(sensor['end'],keys))
    require(all(abs(a-b)<=noise for a,b in zip(*traces)),'conflicting observers')
    return [(a+b)/2 for a,b in zip(*traces)]


def calibrate(task,body):
    contract(task)
    require(type(body) is dict and set(body)=={'name','revision','noise','actions'} and
            name(body['name']) and name(body['revision']) and numeric(body['noise'])
            and 0<=body['noise']<=.05 and type(body['actions']) is dict and
            2<=len(body['actions'])<=24 and all(map(name,body['actions'])),'invalid embodiment')
    noise=body['noise']
    traces={}
    for code,frames in sorted(body['actions'].items()):
        require(type(frames) is list and 2<=len(frames)<=6,'repeat calibration')
        samples=[measure(f,task['effects'],noise) for f in frames]
        require(all(max(col)-min(col)<=noise for col in zip(*samples)),'unstable action')
        traces[code]=[fsum(col)/len(col) for col in zip(*samples)]
    return dict(name=body['name'],revision=body['revision'],noise=noise,traces=traces,
                binding=digest(body),task=digest(task))


def confirmed(task,mapping,code,frame):
    require(mapping['task']==digest(task) and code in mapping['traces'],'unknown action')
    actual=measure(frame,task['effects'],mapping['noise'])
    return all(abs(a-b)<=mapping['noise'] for a,b in zip(actual,mapping['traces'][code]))


def features(task):
    """Слагаемые зависят от схемы данных. Названия задач и механизмов здесь не используются."""
    x=task['inputs']
    y=task['effects']
    linear=[['read',k,k] for k in y]
    cross=[['product',a,b] for i,a in enumerate(y) for b in y[i:]+x]
    gap=[['distance',a,b] for a in y for b in x]
    return [linear,linear+cross,linear+gap,linear+cross+gap]


def evaluate(term,row):
    op,a,b=term
    if op=='read':
        return row[a]
    if op=='product':
        return row[a]*row[b]
    if op=='distance':
        return abs(row[a]-row[b])
    raise ValueError('unknown expression')


def cases(task,mapping,x):
    require(mapping['task']==digest(task),'wrong task')
    vector(x,task['inputs'])
    fields=task['effects']
    return {k:dict(x,**dict(zip(fields,ts[-len(fields):]))) for k,ts in mapping['traces'].items()}


def split_keys(task,rows):
    require(type(rows) is list and 2<=len(rows)<=128,'invalid sample size')
    ids=set()
    for r in rows:
        require(type(r) is dict and set(r)=={'context','scores'},'invalid example')
        ids.add(digest([v or 0. for v in vector(r['context'],task['inputs'])]))
    require(len(ids)==len(rows),'duplicated context')
    return ids


def center(values):
    mean=fsum(values)/len(values)
    return [v-mean for v in values]


def solve(columns,target):
    """Регрессия с нормировкой и малой регуляризацией для совпадающих признаков."""
    scales=[sqrt(fsum(t*t for t in col)) or 1. for col in columns]
    norm=[[t/s for t in col] for col,s in zip(columns,scales)]
    matrix=[]
    for i,a in enumerate(norm):
        matrix.append([fsum(u*v for u,v in zip(a,b)) for b in norm+[target]])
        matrix[i][i]+=1.e-8
    for i,pivot in enumerate(matrix):
        div=pivot[i]
        require(div>0,'singular system')
        pivot[:]=[v/div for v in pivot]
        for j,row in enumerate(matrix):
            if i!=j:
                coef=row[i]
                row[:]=[x-coef*z for x,z in zip(row,pivot)]
    return [r[-1]/s for r,s in zip(matrix,scales)]


def fit(task,mapping,rows):
    split_keys(task,rows)
    families=features(task)
    terms=families[-1]
    columns=[[] for _ in terms]
    target=[]
    for r in rows:
        options=cases(task,mapping,r['context'])
        target.extend(center(vector(r['scores'],options)))
        for term,col in zip(terms,columns):
            col.extend(center([evaluate(term,z) for z in options.values()]))
    require(max(map(abs,target))>1.e-9,'no distinguishable effect')
    models=[]
    for family in families:
        weights=solve([columns[terms.index(t)] for t in family],target)
        parts=[[t,v] for t,v in zip(family,weights) if abs(v)>1.e-6]
        if parts and all(numeric(v) for _,v in parts):
            models.append(dict(task=digest(task),terms=parts))
    require(models,'unlearnable task')
    return models


def predict(task,mapping,program,x):
    require(program['task']==digest(task),'different objective')
    opts=cases(task,mapping,x)
    allowed=features(task)[-1]
    terms=program['terms']
    require(0<len(terms)<=len(allowed) and all(t in allowed and numeric(v) for t,v in terms),
            'invalid program')
    scores={k:fsum(w*evaluate(t,z) for t,w in terms) for k,z in opts.items()}
    ranked=sorted(scores,key=scores.get,reverse=True)
    margin=scores[ranked[0]]-scores[ranked[1]]
    # Неразличимые лучшие действия оставляем без выбора.
    return dict(choice=ranked[0] if margin>1.e-7 else None,margin=margin,command_ready=False)


def grade(task,mapping,program,rows):
    split_keys(task,rows)
    forecasts=[predict(task,mapping,program,r['context']) for r in rows]
    outcomes=[]
    regret=[]
    errors=[]
    for r,p in zip(rows,forecasts):
        scores=r['scores']
        values=vector(scores,mapping['traces'])
        gap=max(values)-scores[p['choice']] if p['choice'] else max(values)-min(values)
        regret.append(gap)
        outcomes.append('defer' if not p['choice'] else 'ok' if gap<=task['tolerance'] else 'miss')
        opts=cases(task,mapping,r['context'])
        estimates=[fsum(w*evaluate(t,z) for t,w in program['terms']) for z in opts.values()]
        errors.extend(abs(a-b) for a,b in zip(center(estimates),center(values)))
    return dict(n=len(rows),correct=outcomes.count('ok'),wrong=outcomes.count('miss'),
                deferred=outcomes.count('defer'),decisions=outcomes,regret=fsum(regret)/len(rows),
                error=fsum(errors)/len(errors),forecast=digest(forecasts),command_ready=False)


def rank(result):
    return (-result['correct'],result['wrong'],round(result['regret'],7),round(result['error'],6))


def learn(task,mapping,lessons):
    """Отбор семейства до получения контрольных примеров. Итоговая подгонка по всем урокам."""
    split_keys(task,lessons)
    require(len(lessons)>=4,'more lessons required')
    cut=min(len(lessons)-2,len(lessons)*3//4)
    candidates=fit(task,mapping,lessons[:cut])
    rated=[(rank(grade(task,mapping,p,lessons[cut:])),len(p['terms']),p) for p in candidates]
    winner=min(rated,key=lambda r:r[:2])[2]
    # Сохраняем выбранный набор операций при повторном обучении.
    family=next(f for f in features(task) if all(t in f for t,_ in winner['terms']))
    options=[p for p in fit(task,mapping,lessons) if all(t in family for t,_ in p['terms'])]
    return options[-1] if options else winner
