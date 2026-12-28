# SPDX-License-Identifier: AGPL-3.0-only
"""Учебные цели из измеренной ошибки и стоимости. Чистые операции, без доступа к стенду."""
from math import fsum
from statistics import median

from causal_study import OUTPUTS,ERROR,RESOLUTION,finite
from knowledge_search import fit,predict,WORDS
from plan_evidence import digest

TRAIN=32
SCREEN=32
EXAM=64
MAX_GOALS=6
MAX_PATCHES=8
SCHEMA='bogom.learning-goals/1'


def applicable(guard,x):
    return not guard or guard[1]<=x[guard[0]]<=guard[2]


def models(book,x,policy=None):
    """Поправки не меняют исходный архив. Прогноз привязан к нему и механизму."""
    result=[ch['model'] for ch in book.channels]
    if policy is not None:
        if (policy['knowledge']!=book.key or policy['body']!=book.body or
                len(policy['patches'])>MAX_PATCHES):
            raise ValueError('incompatible learning policy')
        for patch in policy['patches']:
            guard,m=patch['guard'],patch['model']
            n=12 if m['word'] else 5
            if (patch['axis'] not in (0,1) or (m['word'] is not None and m['word'] not in WORDS)
                    or guard is not None and (len(guard)!=3 or guard[0] not in (0,3) or
                        not all(finite(v) for v in guard[1:]) or guard[1]>guard[2])
                    or not finite(m['bias']) or min(m['scale'])<=0 or
                    any(len(m[k])!=n or not all(finite(v) for v in m[k])
                        for k in ('scale','center','weights'))):
                raise ValueError('invalid adjustment')
            if applicable(patch['guard'],x):
                result[patch['axis']]=patch['model']
    return result


def requested(estimators):
    return sorted({m['word'] for m in estimators if m and m['word']})


def forecast(estimators,x,signals):
    return [predict(m,x,signals) if m else None for m in estimators]


def cost(estimators):
    return sum(map(len,requested(estimators)))


def measurements(rows,book,policy):
    result=[]
    for row in rows:
        estimators=models(book,row['x'],policy)
        values=forecast(estimators,row['x'],row['signals'])
        result.append(dict(predicted=values,observed=row['y'],actions=cost(estimators)))
    return result


def summary(data):
    n=len(data)
    if n==0:
        raise ValueError('empty comparison')
    errors=[]
    for row in data:
        if (type(row['actions']) is not int or row['actions']<0 or
                len(row['observed'])!=2 or len(row['predicted'])!=2 or
                any(not finite(v) for v in row['observed']) or
                any(v is not None and not finite(v) for v in row['predicted'])):
            raise ValueError('invalid evaluation')
        errors.append([abs(p-y) if p is not None else None
                       for p,y in zip(row['predicted'],row['observed'])])
    misses=[sum(e is None or e>limit for e in col) for col,limit in zip(zip(*errors),RESOLUTION)]
    # Среднюю ошибку приводим только при полном охвате.
    mae=[fsum(col)/n if None not in col else None for col in zip(*errors)]
    return dict(count=n,misses=misses,mae=mae,
                failed=sum(any(e is None or e>limit for e,limit in zip(row,RESOLUTION)) for row in errors),
                actions=sum(r['actions'] for r in data))


def contrast(before,after,axis):
    """Ограничения защищают второе свойство и отказывают при неполном результате."""
    old,new=summary(before),summary(after)
    if len(before)!=len(after):
        raise ValueError('unpaired evaluation')
    available=all(v is not None for v in new['mae'])
    saved=old['actions']-new['actions']
    introduced=0
    for a,b in zip(before,after):
        for i,limit in enumerate(RESOLUTION):
            x,y=a['predicted'][i],b['predicted'][i]
            if (x is not None and abs(x-a['observed'][i])<=limit and
                    (y is None or abs(y-b['observed'][i])>limit)):
                introduced+=1
    gain=0.
    aim=None
    if available and not introduced and saved>=0:
        tolerable=all(a is None or b<=a+e/2 for a,b,e in zip(old['mae'],new['mae'],ERROR))
        if tolerable:
            fewer=old['misses'][axis]-new['misses'][axis]
            reduction=(old['mae'][axis]-new['mae'][axis]) if old['mae'][axis] is not None else 0.
            if fewer>0:
                aim='reliability'
            elif saved>=len(before)/2:
                aim='economy'
            elif reduction>=ERROR[axis]/8:
                aim='precision'
            if aim:
                gain=(8*fewer+saved/6+len(before)*reduction/RESOLUTION[axis])/len(before)
    return dict(old=old,new=new,aim=aim,gain=gain,introduced=introduced)


def propose_patch(book,rows,policy,axis,feedback=None):
    """Учимся на архиве и первой группе, выбираем на второй. Экзамен здесь недоступен."""
    if len(rows)!=TRAIN+SCREEN or len({r['key'] for r in rows})!=len(rows):
        raise ValueError('bad discovery split')
    train,screen=rows[:TRAIN],rows[TRAIN:]
    before=measurements(screen,book,policy)
    words=sorted(set.intersection(*(set(r['signals']) for r in rows)))
    if not set(words)<=set(WORDS):
        raise ValueError('unavailable measurement')
    source=book.references+train
    guards=[None]
    for index in (0,3):
        values=[r['x'][index] for r in train]
        middle=median(values)
        guards.extend(([index,min(values),middle],[index,middle,max(values)]))
    choices=[]
    for word in [None]+words:
        for guard in guards:
            group=[r for r in source if applicable(guard,r['x']) and (not word or word in r['signals'])]
            if len(group)<20 or sum(applicable(guard,r['x']) for r in screen)<8:
                continue
            candidate=fit(group,axis,word)
            patch=dict(axis=axis,guard=guard,model=candidate)
            # Полная замена перекрывает старые поправки к той же величине.
            keep=[p for p in (policy['patches'] if policy else [])
                  if p['axis']!=axis or (guard and guard!=p['guard'])]
            if len(keep)>=MAX_PATCHES:
                continue
            trial=dict(knowledge=book.key,body=book.body,patches=keep+[patch])
            assessment=contrast(before,measurements(screen,book,trial),axis)
            if assessment['aim'] and assessment['gain']>0:
                # Опыт одного способа ограничен прогнозом, целью и механизмом.
                method=digest([book.key,axis,assessment['aim'],word,guard[0] if guard else None])
                passed,tried=(feedback or {}).get(method,[0,0])
                # Сглаживание сохраняет шанс у редко проверенных вариантов.
                priority=assessment['gain']*(2+passed)/(2+tried)
                choices.append(dict(assessment=assessment,policy=trial,priority=priority,
                                    method=method,history=[passed,tried]))
    if not choices:
        return None
    chosen=max(choices,key=lambda q:q['priority'])
    check=chosen['assessment']
    return dict(body=book.body,axis=axis,outcome=OUTPUTS[axis],aim=check['aim'],
                priority=chosen['priority'],method=chosen['method'],history=chosen['history'],
                policy=chosen['policy'],baseline=digest(policy),
                evidence=check,alternatives=len(choices))


def rank(books,scouts,policies,attempted,demand=None,feedback=None):
    queue=[]
    for body,rows in sorted(scouts.items()):
        for axis in range(len(OUTPUTS)):
            if [body,axis] in attempted:
                continue
            goal=propose_patch(books[body],rows,policies.get(body),axis,feedback)
            if goal is not None:
                # Отдельно учитываем подтверждённые расхождения в недавних сеансах.
                goal['conflicts']=(demand or {}).get(body,[0,0])[axis]
                goal['priority']*=1+min(3,goal['conflicts'])/3
                queue.append(goal)
    return sorted(queue,key=lambda g:(-g['priority'],g['body'],g['axis']))


def judge(goal,rows):
    """Результаты новых объектов открываются только после фиксации единственного варианта."""
    if len(rows)!=EXAM or len({r['key'] for r in rows})!=EXAM:
        raise ValueError('incomplete independent evaluation')
    old,new,hidden,skip=([r[arm] for r in rows] for arm in ('old','new','hidden','skip'))
    for op,blind,base in zip(new,hidden,skip):
        if (op['observed']!=blind['observed'] or op['actions']!=blind['actions'] or
                blind['predicted']!=base['predicted'] or base['actions']!=0):
            raise ValueError('unmatched control')
    test=contrast(old,new,goal['axis'])
    # Изменившаяся реакция объекта не должна засчитываться как улучшение модели.
    trace=max(abs(x-y) for row in rows for arm in ('new','old')
              for x,y in zip(row[arm]['observed'],row['skip']['observed']))
    stable=all(abs(x-y)<=4*e for row in rows for arm in ('new','old')
               for x,y,e in zip(row[arm]['observed'],row['skip']['observed'],ERROR))
    axis=goal['axis']
    if goal['aim']=='reliability':
        met=test['new']['misses'][axis]<test['old']['misses'][axis]
    elif goal['aim']=='precision':
        met=(test['new']['mae'][axis] is not None and test['old']['mae'][axis] is not None and
             test['new']['mae'][axis]+ERROR[axis]/8<=test['old']['mae'][axis])
    else:
        met=test['old']['actions']-test['new']['actions']>=EXAM/2
    status=('defer' if not stable else 'accepted' if met and test['gain']>0 else 'rejected')
    return dict(status=status,comparison=test,hidden=summary(hidden),skip=summary(skip),
                max_effect_mm=trace,goal=digest(goal),command_ready=False)
