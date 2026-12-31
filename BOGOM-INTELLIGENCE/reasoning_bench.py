# SPDX-License-Identifier: AGPL-3.0-only
"""Анонимные упражнения на копиях. Приборы сильной нагрузки недоступны поиску."""
from causal_study import ERROR,RESOLUTION
from contact_inquiry import contacts
from contact_transfer import geometry_key
from inquiry_fixture import ContactCell
from knowledge_search import FIT,SELECT,WORDS
from plan_evidence import digest
from portable_policy import require
from reasoning_search import discover,execute,loss,sufficient,validate

CHANGE=('compression_change','shift_change')
UNITS=dict(zip(('compression','shift',*CHANGE),RESOLUTION*2))
TRIAL_SIZE=32
MONITOR_SIZE=16


def targets(row):
    # Отклик под нагрузкой и разность относительно слабой пробы.
    values=[a+b for a,b in zip(row['x'][2:4],row['y'])]
    return dict(zip(UNITS,values+list(row['y'])))


def propose(book,allowed=lambda:True,*,version=2):
    require(len(book.pilot)==FIT+SELECT and all(r['body']==book.body and
            set(r['signals'])==set(WORDS) for r in book.pilot),'missing probe archive')
    rows=[dict(id=digest(r['key']),signals=r['signals'],targets=targets(r)) for r in book.pilot]
    return discover(rows,FIT,UNITS,allowed=allowed,version=version)


def candidates(plan):
    return {k:q['alternatives'][q['diagnosis']]['rule'] for k,q in plan['reports'].items()
            if q['diagnosis'] in q['alternatives']}


def baseline(plan):
    return {k:q['alternatives']['current']['rule'] for k,q in plan['reports'].items()}


def programs(methods):
    return sorted({word for rule in methods.values() for word in validate(rule)})


def forecasts(methods,signals):
    return {key:execute(rule,signals) for key,rule in methods.items()}


def observe(book,seed,words,factory):
    cell=factory(book.body,seed,'pilot'+str(seed))
    return dict(id=digest(geometry_key(cell.station)),signals={w:cell.pulse(w) for w in words})


def measure(book,seed,index,factory,*,session=None):
    cell=factory(book.body,seed,session or 'gauge'+str(index)+'x'+str(seed))
    row,report,deps,_=contacts(cell.station,book.body,seed+100+index,cell.read,book.model,
                               index,lambda x,p:([],lambda signals:None))
    require(not report['command_ready'],'not a simulation')
    return dict(id=digest(row['key']),values=targets(row),sources=deps)


def independent(a,b):
    if set(a['sources']) & set(b['sources']):
        return False
    return all(abs(a['values'][k]-b['values'][k])<=4*e
               for k,e in zip(UNITS,ERROR*2))


def trial(book,plan,start,count,methods,allowed=lambda:True,factory=ContactCell):
    """Фиксируем весь набор прогнозов до первого измерения контрольной нагрузки."""
    old=baseline(plan)
    words=sorted(set(programs(methods)+programs(old)))
    rows=[]
    for seed in range(start,start+count):
        if not allowed():
            raise InterruptedError('paused')
        row=observe(book,seed,words,factory)
        row.update(previous=forecasts(old,row['signals']),new=forecasts(methods,row['signals']))
        rows.append(row)
    frozen=digest([book.key,methods,rows])
    evidence=[]
    for seed,r in enumerate(rows,start):
        if not allowed():
            raise InterruptedError('paused')
        a,b=[measure(book,seed,index,factory) for index in (0,1)]
        require(a['id']==b['id']==r['id'],'cross-object answer')
        evidence.append((a,b))
    return dict(frozen=frozen,rows=rows,evidence=evidence,actions=count*(32+sum(map(len,words))))


def judge(book,plan,methods,batch,used):
    rows=batch['rows']
    require(batch['frozen']==digest([book.key,methods,rows]),'changed forecasts')
    keys={r['id'] for r in rows}
    require(len(keys)==len(rows) and not keys.intersection(used)
            and not keys.intersection(digest(k) for k in book.keys),'repeated object')
    evidence=batch['evidence']
    require(len(evidence)==len(rows) and all(a['id']==b['id']==r['id']
            for r,(a,b) in zip(rows,evidence)),'wrong exam')
    trusted=all(independent(a,b) for a,b in evidence)
    report={}
    if trusted:
        for k,rule in methods.items():
            unit=UNITS[k]
            truth=[b['values'][k] for a,b in evidence]
            old=[r['previous'][k] for r in rows]
            new=[r['new'][k] for r in rows]
            before,after=loss(old,truth,unit),loss(new,truth,unit)
            retained=plan['reports'][k]['diagnosis']=='current'
            # Проверяем по каждому объекту и на группе. Не заменяем при равенстве.
            lost=sum(abs(z-x)<=unit<abs(y-x) for x,y,z in zip(truth,new,old))
            passed=sufficient(after) and not lost and (retained or after['mean']<before['mean'])
            report[k]=dict(before=before,after=after,passed=passed,lost=lost)
    return dict(keys=sorted(keys),forecast=batch['frozen'],evidence=digest(evidence),
                basis=dict(archive=book.key,body=book.body,model=digest(methods),
                           source='virtual',binding='geometry',validity='sample',
                           sources=[list(src) for src in sorted({tuple(m['sources'])
                                    for pair in evidence for m in pair})]),
                response='measured' if trusted else 'untrusted',state='not_inferred',
                predictions=[r['new'] for r in rows] if trusted else [],
                test=report,trusted=trusted,spent=batch['actions'],command_ready=False)


def assess(book,plan,methods,start,count,used=(),allowed=lambda:True,factory=ContactCell):
    batch=trial(book,plan,start,count,methods,allowed,factory)
    return dict(judge(book,plan,methods,batch,used),start=start,count=count)
