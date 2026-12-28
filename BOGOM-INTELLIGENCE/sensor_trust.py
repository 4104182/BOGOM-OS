# SPDX-License-Identifier: AGPL-3.0-only
"""Сверка измерений одного события. Согласие исходных каналов не делает их эталоном."""
from itertools import combinations
from math import fsum

from plan_evidence import digest
from portable_policy import name,numeric,require,vector


def ticket(version,binding,choice,context,sample):
    """Идентификатор включает привязку к образцу, версии, действию и ситуации."""
    require(name(sample),'missing sample identifier')
    return digest([version,binding,choice,context,sample])


def origins(row):
    causes=row['causes']
    require(name(row['source']) and type(causes) is list and 1<=len(causes)<=12
            and all(map(name,causes)),'missing provenance')
    return {row['source'],*causes}


def read_trace(trace,fields):
    require(type(trace) is list and 1<=len(trace)<=24,'invalid sensor count')
    result={}
    for item in trace:
        origins(item)
        key=item['source']
        require(key not in result or result[key]==item,'conflicting readings from same sensor')
        require(set(item)=={'source','causes','mid','end'},'invalid reading')
        vector(item['mid'],fields)
        vector(item['end'],fields)
        result[key]=item
    return result


def decode(check,size):
    """Независимые пары отсчётов. Разности гасят постоянный сдвиг исходного нуля."""
    data=check['pairs']
    require(type(data) is list and len(data)==size,'missing witness channel')
    values=[]
    for pair in data:
        require(type(pair) is list and len(pair)==2 and all(map(numeric,pair)),'bad witness')
        a,b=pair
        if check['method']=='ranges':
            # Квадраты расстояний до ориентиров −1 и +1 на данной оси.
            require(min(a,b)>=0,'invalid squared range')
            v=(a-b)/4
        elif check['method']=='opposite':
            v=(a-b)/2
        elif check['method']=='relative':
            v=b-a
        else:
            raise ValueError('unknown witness')
        values.append(v)
    return values


def possibilities(rows,radius):
    """Допустимые интервалы при отказе не более одного известного основания."""
    if len(rows)<2:
        return None
    faults=set().union(*(s for s,_ in rows))
    boxes=[]
    for cause in [None]+sorted(faults):
        kept=[v for s,v in rows if cause not in s]
        if not kept:
            return None
        box=[(max(col)-radius,min(col)+radius) for col in zip(*kept)]
        if all(lo<=hi for lo,hi in box):
            boxes.append(box)
    return boxes


def compare(values,boxes,epsilon):
    if not boxes:
        return 'unknown'
    outcomes=[]
    for box in boxes:
        if any(v<lo-epsilon or v>hi+epsilon for v,(lo,hi) in zip(values,box)):
            outcomes.append('conflict')
        elif all(v-epsilon<=lo<=hi<=v+epsilon for v,(lo,hi) in zip(values,box)):
            outcomes.append('supported')
        else:
            outcomes.append('unknown')
    return outcomes[0] if len(set(outcomes))==1 else 'unknown'


def assess(expected,fields,trace,token,checks,noise):
    """Каждый канал, привязка и ожидаемая траектория проверяются по отдельности."""
    require(type(expected) is list and len(expected)==2*len(fields) and all(map(numeric,expected))
            and numeric(noise) and 0<=noise<=.05 and name(token),'invalid expectation')
    require(type(checks) is list and len(checks)<=8,'invalid check count')
    sensors=read_trace(trace,fields)
    raw=set().union(*(origins(item) for item in sensors.values()))
    accepted={}
    reasons={}
    seen={}
    groups=[]
    for check in checks:
        require(type(check) is dict and name(check.get('source')),'bad reference')
        k=check['source']
        require(k not in seen or seen[k]==check,'conflicting duplicate')
        if k in seen:
            continue
        seen[k]=check
        if check.get('ticket')!=token:
            reasons[k]='other_sample'
            continue
        deps=origins(check)
        if deps & raw:
            reasons[k]='shared_source'
            continue
        require(set(check)=={'source','ticket','causes','method','pairs'},'invalid reference')
        values=decode(check,len(expected))
        accepted[k]=values
        groups.append((deps,values))
    tolerance=max(noise,1.e-9)
    boxes=possibilities(groups,tolerance/4)
    if boxes is None:
        status='missing'
    elif not boxes:
        status='inconsistent'
    elif any(max(b[i][1] for b in boxes)-min(b[i][0] for b in boxes)>tolerance
             for i in range(len(expected))):
        status='ambiguous'
    else:
        status='resolved'
    # Два одинаковых свидетельства могут быть скрытыми копиями.
    # Не принимаем положительный вывод без третьего раздельного измерения.
    if status=='resolved' and compare(expected,boxes,tolerance)=='supported':
        triple=any(not (a & b or b & c or a & c)
                   for (a,_),(b,_),(c,_) in combinations(groups,3))
        if not triple:
            status='needs_check'
        elif not all(compare(v,boxes,tolerance)=='supported' for v in accepted.values()):
            status='disputed'
    usable=boxes if status=='resolved' else None
    values={k:vector(r['mid'],fields)+vector(r['end'],fields) for k,r in sensors.items()}
    flags={k:compare(v,usable,tolerance) for k,v in values.items()}
    references={k:compare(v,usable,tolerance) for k,v in accepted.items()}
    return dict(status=status,expected=compare(expected,usable,tolerance),sensors=flags,
                references=references,excluded=reasons,possible=len(boxes or ()),
                common_discrepancy=len(flags)>=2 and all(v=='conflict' for v in flags.values()),
                command_ready=False,same_cause=None)


def priority(bank,excluded,budget):
    """Самая дешёвая пара раздельных измерений, затем запасной канал при разногласии."""
    require(type(budget) is int and 0<=budget<=1000 and type(bank) is list and len(bank)<=8,
            'invalid inspection budget')
    eligible={}
    for item in bank:
        deps=origins(item)
        k=item['source']
        require(k not in eligible and type(item['cost']) is int and 0<item['cost']<=1000,
                'invalid price or repeated offer')
        if not deps.intersection(excluded):
            eligible[k]=(deps,item['cost'])
    pairs=[(eligible[a][1]+eligible[b][1],a,b) for a,b in combinations(sorted(eligible),2)
           if not eligible[a][0].intersection(eligible[b][0])]
    if not pairs or min(pairs)[0]>budget:
        return []
    cost,a,b=min(pairs)
    order=[a,b]
    covered=eligible[a][0]|eligible[b][0]
    for k in sorted(eligible,key=lambda v:(eligible[v][1],v)):
        deps,c=eligible[k]
        if cost+c<=budget and not deps.intersection(covered):
            order.append(k)
            covered.update(deps)
            cost+=c
    return order


def inspect(expected,fields,trace,token,noise,bank,reader,budget):
    """Запрашивает только измерения. Чтение изолировано от кода пересчёта истории."""
    sensors=read_trace(trace,fields)
    order=priority(bank,set().union(*(origins(row) for row in sensors.values())),budget)
    offers={r['source']:r for r in bank}
    checks=[]
    spent=0
    for key in order:
        offer=offers[key]
        payload=reader(key,token)
        require(payload['source']==key and origins(payload)==origins(offer)
                and payload['method']==offer['method'],'swapped witness')
        checks.append(payload)
        spent+=offer['cost']
        verdict=assess(expected,fields,trace,token,checks,noise)
        if verdict['status']=='resolved':
            break
    return checks,spent


def statistics(events,key):
    """Недавние результаты по исходному времени события, с учётом отзыва и уточнения."""
    latest={}
    for e in events:
        if e['key']==key and 'trust' in e:
            latest[e.get('original',e['id'])]=e
    record={}
    for i in sorted(latest):
        event=latest[i]
        verdict=event['trust']
        for k,result in verdict['sensors'].items():
            channel=record.setdefault(k,[])
            if result!='unknown':
                channel.append(result=='supported')
    stats={}
    for k,history in record.items():
        window=history[-16:]
        weights=[.8**i for i in range(len(window))]
        stats[k]=dict(checked=len(history),conflicts=history.count(False),
                      recent=(1+fsum(w*v for w,v in zip(weights,reversed(window))))/
                             (2+fsum(weights)) if window else None)
    return stats


def shared_failures(events,key):
    """Совпадение промахов служит поводом для отдельной проверки. Причина остаётся неизвестной."""
    latest={}
    for e in events:
        if e['key']==key and 'trust' in e:
            latest[e.get('original',e['id'])]=e['trust']['sensors']
    pairs={}
    for i in sorted(latest)[-32:]:
        flags=latest[i]
        for a,b in combinations(sorted(flags),2):
            if 'unknown' in (flags[a],flags[b]):
                continue
            counter=pairs.setdefault((a,b),[0,0,0])
            counter[0]+=1
            if 'conflict' in (flags[a],flags[b]):
                counter[1]+=1
                counter[2]+=int(flags[a]==flags[b])
    return [dict(sources=[a,b],n=n,joint=both,errors=e)
            for (a,b),(n,e,both) in sorted(pairs.items()) if both>=3 and 4*both>=3*e and both<n]
