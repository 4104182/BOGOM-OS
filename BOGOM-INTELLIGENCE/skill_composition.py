# SPDX-License-Identifier: AGPL-3.0-only
"""Выбор и совместное использование навыков для сравнения двух виртуальных откликов."""
from itertools import permutations
from math import fsum

from causal_study import RESOLUTION,finite
from curriculum import measurements,summary
from plan_evidence import digest

# Вес обоих свойств ненулевой. Меньшее значение соответствует меньшему изменению.
TASKS=((1,1),(2,1),(1,2))
LIMIT=1.
BATCH=24
BUDGET=60000


def distance(response,weights):
    if len(response)!=2 or not all(finite(v) for v in response):
        return None
    return fsum(abs(x)*w/d for x,w,d in zip(response,weights,RESOLUTION))*2/sum(weights)


def contrast(pair,field,weights):
    a,b=(distance(row[field],weights) for row in pair)
    return None if a is None or b is None else b-a


def agree(margins,threshold):
    """Близость оценок или разный порядок у механизмов оставляет вопрос открытым."""
    if not margins or any(v is None or not finite(v) for v in margins):
        return None
    if min(margins)>threshold:
        return 0
    if max(margins)<-threshold:
        return 1
    return None


def dependencies(state):
    """План от требуемого результата к недостающим свидетельствам."""
    bodies=state['goal']['bodies']
    graph={f'probe/{b}':[] for b in bodies}
    graph['compose']=list(graph)
    graph['check']=['compose']
    graph['transfer']=['check']
    done={f'probe/{b}' for b in state['proofs']}
    if state['route']:
        done.add('compose')
    if state['validation']:
        done.add('check')
    if state['status']=='verified':
        done.add('transfer')
    return [dict(name=k,requires=v,ready=all(q in done for q in v))
            for k,v in graph.items() if k not in done]


def identify(course,books):
    """Выводим требуемые свойства и горизонт из прошлых ошибок и цены наблюдений."""
    data={}
    for b in sorted(books):
        rows=course['scouts'][b]
        if len(rows)<2 or any(r['body']!=b for r in rows):
            raise ValueError('bad evidence scope')
        assessment=summary(measurements(rows,books[b],course['policies'].get(b)))
        data[b]=dict(misses=assessment['misses'],requests=assessment['actions'],
                     conflicts=course['demand'].get(b,[0,0]),seen=len(rows))
    if len(data)<2:
        raise ValueError('need multiple mechanisms')
    risks=[sum(d['misses'][i]+d['conflicts'][i] for d in data.values()) for i in range(2)]
    weights=TASKS[0] if risks[0]==risks[1] else TASKS[1+int(risks[1]>risks[0])]
    def priority(b):
        d=data[b]
        return -(sum(d['misses'])+sum(d['conflicts'])),d['requests'],b
    # Цель цены выводится из разницы между полным и самым дешёвым маршрутом.
    # Половину потенциального выигрыша оставляем на уточнения трудных случаев.
    prices=[16+d['requests']/d['seen'] for d in data.values()]
    saving=(1-min(prices)/sum(prices))/2
    target={TASKS[0]:'balanced',TASKS[1]:'compression',TASKS[2]:'shift'}[weights]
    return dict(bodies=sorted(data,key=priority),basis=data,weights=list(weights),
                aim='reliability' if sum(risks) else 'economy',
                target=target,budget=BUDGET,
                criteria=dict(new_errors=0,lost_correct=0,saving=saving,cycles=2))


def bind(books,course):
    if course['books']!={b:k.key for b,k in books.items()}:
        raise ValueError('calibration changed')
    return {b:digest([k.key,course['policies'].get(b)]) for b,k in books.items()}


def decide(route,read,weights):
    """Поставщик следующего измерения вызывается только при нехватке сведений."""
    order=route['order']
    if (len(set(order))!=len(order) or not 1<=route['prefix']<=len(order)
            or not finite(route['margin']) or route['margin']<LIMIT):
        raise ValueError('bad composition')
    used=[]
    margins=[]
    cost=0
    decision=None
    for b in order:
        pair=read(b)
        if len(pair)!=2:
            raise ValueError('unpaired samples')
        used.append(b)
        cost+=sum(16+p['actions'] for p in pair)
        margins.append(contrast(pair,'predicted',weights))
        if len(used)==route['prefix'] and len(used)<len(order):
            decision=agree(margins,route['margin'])
            if decision is not None:
                break
        if len(used)==len(order):
            decision=agree(margins,LIMIT)
    return dict(choice=decision,used=used,actions=cost,forecast_available=decision is not None,
                same_cause=None,command_ready=False)


def full(bodies):
    return dict(order=list(bodies),prefix=len(bodies),margin=LIMIT)


def records(proofs):
    if not proofs:
        raise ValueError('empty composition')
    sizes={len(p['rows']) for p in proofs.values()}
    if len(sizes)!=1 or not next(iter(sizes)) or next(iter(sizes))%2:
        raise ValueError('unpaired evidence')
    expected=None
    for b,p in proofs.items():
        keys=[q['key'] for q in p['rows']]
        if (p['body']!=b or not p['trusted'] or len(set(keys))!=len(keys)
                or (expected is not None and keys!=expected)):
            raise ValueError('unverified or misaligned evidence')
        expected=keys
    for i in range(0,len(expected),2):
        yield {b:p['rows'][i:i+2] for b,p in proofs.items()}


def score(proofs,route,weights):
    if set(route['order'])!=set(proofs):
        raise ValueError('uncovered mechanism')
    total=dict(correct=0,wrong=0,deferred=0,ambiguous=0,unneeded_refusals=0,
               introduced=0,lost=0,actions=0,baseline=0,independent_correct=0,independent_wrong=0,
               early=0,early_wrong=0,pairs=0)
    for pairs in records(proofs):
        forecast=decide(route,pairs.__getitem__,weights)
        ordinary=decide(full(route['order']),pairs.__getitem__,weights)
        # Точный ответ открывается после обоих прогнозов.
        truth=agree([contrast(p,'observed',weights) for p in pairs.values()],LIMIT)
        a,b=forecast['choice'],ordinary['choice']
        good=a is not None and a==truth
        old_good=b is not None and b==truth
        bad=a is not None and a!=truth
        total['pairs']+=1
        total['correct']+=int(good)
        total['wrong']+=int(bad)
        total['deferred']+=int(a is None)
        total['ambiguous']+=int(truth is None)
        total['unneeded_refusals']+=int(a is None and truth is not None)
        total['independent_correct']+=int(old_good)
        total['independent_wrong']+=int(b is not None and b!=truth)
        total['lost']+=int(old_good and not good)
        total['introduced']+=int(bad and a!=b)
        total['actions']+=forecast['actions']
        total['baseline']+=ordinary['actions']
        early=len(forecast['used'])<len(proofs)
        total['early']+=int(early)
        total['early_wrong']+=int(early and bad)
    return total


def acceptable(result,minimum=0.):
    return (not result['early_wrong'] and not result['introduced'] and not result['lost'] and
            result['correct']>0 and result['actions']<result['baseline'] and
            result['actions']<=result['baseline']*(1-minimum))


def compose(proofs,weights,excluded=(),minimum=0.):
    """Подбираем стоимость, порядок, состав первой группы и границу уточнения."""
    pairs=list(records(proofs))
    proposals=[]
    bodies=sorted(proofs)
    for size in range(1,len(bodies)):
        for order in permutations(bodies):
            if tuple(sorted(order[:size]))!=order[:size] or tuple(sorted(order[size:]))!=order[size:]:
                continue
            # Измеренная ошибка переноса на остальные тела ограничивает ранний выбор.
            discrepancy=[]
            for row in pairs:
                early=[contrast(row[b],'predicted',weights) for b in order[:size]]
                if None in early:
                    continue
                truth=[contrast(p,'observed',weights) for p in row.values()]
                discrepancy.extend(abs(a-b) for a in early for b in truth)
            if not discrepancy:
                continue
            margin=LIMIT+max(discrepancy)
            route=dict(order=list(order),prefix=size,margin=margin)
            if digest(route) in excluded:
                continue
            check=score(proofs,route,weights)
            if acceptable(check,minimum):
                proposals.append((route,check))
    if not proposals:
        return None
    return min(proposals,key=lambda x:(x[1]['wrong'],x[1]['actions'],-x[1]['correct'],x[0]['order']))
