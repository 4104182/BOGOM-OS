# SPDX-License-Identifier: AGPL-3.0-only
"""Ограниченный синтез формулы из показаний виртуального контакта. Без исполнения кода."""
from math import fsum,sqrt
from causal_study import finite
from knowledge_search import WORDS
from plan_evidence import digest
from skill_composition import distance

OPS=('plus','gap','times','min','max','ratio')
MAX_DEPTH=3
MAX_COST=8
WIDTH=14
FINALISTS=8


def combine(op,a,b):
    if op=='plus':
        return a+b
    if op=='gap':
        return abs(a-b)
    if op=='times':
        return a*b
    if op=='min':
        return min(a,b)
    if op=='max':
        return max(a,b)
    if op=='ratio':
        return a/(.02+abs(b))
    raise ValueError('unknown operator')


def required(tree,depth=0):
    if depth>MAX_DEPTH or type(tree) is not list or len(tree)!=3:
        raise ValueError('invalid expression')
    op,a,b=tree
    if op=='read':
        if a not in WORDS or type(b) is not int or b not in (0,1):
            raise ValueError('invalid input')
        return {a}
    if op=='blend':
        if type(b) is not list or len(b)!=2 or not finite(b[0]) or abs(b[0])>100:
            raise ValueError('invalid blend')
        return required(a,depth+1)|required(b[1],depth+1)
    if op not in OPS:
        raise ValueError('invalid operation')
    return required(a,depth+1)|required(b,depth+1)


def compute(tree,signals):
    op,a,b=tree
    if op=='read':
        return signals[a][b]
    if op=='blend':
        return compute(a,signals)+b[0]*compute(b[1],signals)
    return combine(op,compute(a,signals),compute(b,signals))


def validate(rule):
    if type(rule) is not dict or set(rule)!={'tree','words','scale','bias'}:
        raise ValueError('unknown program format')
    if sorted(required(rule['tree']))!=rule['words'] or price(rule)>MAX_COST:
        raise ValueError('invalid measurement plan')
    if any(not finite(rule[k]) or abs(rule[k])>1e6 for k in ('bias','scale')):
        raise ValueError('unstable coefficients')


def price(rule):
    return sum(map(len,rule['words']))


def execute(rule,signals):
    validate(rule)
    for word in rule['words']:
        pair=signals.get(word)
        if (type(pair) not in (tuple,list) or len(pair)!=2
                or not all(finite(v) and 0<=v<=3 for v in pair)):
            raise ValueError('unusable signal')
    value=compute(rule['tree'],signals)*rule['scale']+rule['bias']
    if not finite(value) or abs(value)>1e6:
        raise ValueError('invalid score')
    return value


def synthesize(samples,targets):
    """Поиск сохраняет несколько независимых ветвей с разными наборами измерений."""
    if len(samples)!=len(targets) or len(samples)<24 or not all(finite(t) for t in targets):
        raise ValueError('incomplete training')
    n=len(samples)
    mean=fsum(targets)/n
    spread=fsum((v-mean)**2 for v in targets)
    if spread<1e-10:
        return [],0
    words=sorted(set.intersection(*(set(s) for s in samples)) & set(WORDS))
    scanned=0
    leaves=[]
    def estimate(tree,values,inputs):
        nonlocal scanned
        scanned+=1
        center=fsum(values)/n
        denom=fsum((v-center)**2 for v in values)
        if denom<1e-10:
            return None
        scale=fsum((v-center)*(t-mean) for v,t in zip(values,targets))/denom
        bias=mean-center*scale
        if max(abs(scale),abs(bias))>1e6:
            return None
        loss=sqrt(fsum((bias+scale*v-t)**2 for v,t in zip(values,targets))/spread)
        rule=dict(tree=tree,words=sorted(inputs),bias=bias,scale=scale)
        return (loss+.003*price(rule),rule,values)
    for w in words:
        for i in range(2):
            values=[s[w][i] for s in samples]
            if not all(finite(v) and 0<=v<=3 for v in values):
                raise ValueError('bad calibration')
            # Отсчёты с разбросом в пределах погрешности не создают новую операцию.
            if max(values)-min(values)<=(.004,.0016)[i]:
                continue
            item=estimate(['read',w,i],values,{w})
            if item:
                leaves.append(item)
    def shortlist(pool,width):
        best=[]
        seen=set()
        for item in sorted(pool,key=lambda a:a[0]):
            signature=tuple(item[1]['words'])
            if signature not in seen:
                best.append(item)
                seen.add(signature)
                if len(best)==width:
                    break
        return best
    # Для расширения оставляем также входы с иным физическим смыслом.
    beam=shortlist(leaves,WIDTH)
    anchors=[]
    for i in range(2):
        anchors.extend(shortlist([item for item in leaves if item[1]['tree'][2]==i],WIDTH//2))
    pool=list(beam)
    # Каждый канал может дополнить найденную формулу. Оцениваем независимый вклад
    # через проекцию на остаток по второму входу, без доступа к контрольным задачам.
    def mix(parent,other,x,y,inputs):
        mx,my=fsum(x)/n,fsum(y)/n
        x0=[v-mx for v in x]
        y0=[v-my for v in y]
        def dot(a,b):
            return fsum(u*v for u,v in zip(a,b))
        xx,yy,xy=dot(x0,x0),dot(y0,y0),dot(x0,y0)
        if xx*yy-xy*xy<1e-10:
            return None
        xt,yt=dot(x0,targets),dot(y0,targets)
        den=xt*yy-yt*xy
        if abs(den)<1e-10:
            return None
        weight=(yt*xx-xt*xy)/den
        if not 1e-5<abs(weight)<=100:
            return None
        return estimate(['blend',parent,[weight,other]],[u+weight*v for u,v in zip(x,y)],inputs)
    for w in words:
        x,y=([s[w][i] for s in samples] for i in range(2))
        if max(x)-min(x)<=.004 or max(y)-min(y)<=.0016:
            continue
        item=mix(['read',w,0],['read',w,1],x,y,{w})
        if item:
            pool.append(item)
    for _ in range(MAX_DEPTH):
        generated=[]
        for _,parent,x in beam:
            for _,other,y in anchors:
                inputs=set(parent['words']+other['words'])
                if sum(map(len,inputs))>MAX_COST:
                    continue
                item=mix(parent['tree'],other['tree'],x,y,inputs)
                if item:
                    generated.append(item)
                for op in OPS:
                    values=[combine(op,a,b) for a,b in zip(x,y)]
                    item=estimate([op,parent['tree'],other['tree']],values,inputs)
                    if item:
                        generated.append(item)
        beam=shortlist(generated,WIDTH)
        pool.extend(beam)
    finalists=shortlist(pool,FINALISTS)
    # Отдельно сохраняем лучшие варианты при каждом меньшем бюджете.
    for cost in range(1,MAX_COST):
        alternatives=[item for item in pool+leaves if price(item[1])<=cost]
        if alternatives:
            best=min(alternatives,key=lambda a:a[0])
            if best not in finalists:
                finalists.append(best)
    return [r for _,r,_ in finalists],scanned


def invent(books,body,weights):
    rows=books[body].references
    keys=[r['key'] for r in rows]
    if len(set(keys))!=len(keys):
        raise ValueError('repeated training object')
    # Объект одинаковый для всех механизмов. Имена сессий и признаки формы недоступны поиску.
    indices=[{r['key']:r['y'] for r in book.references} for book in books.values()]
    if any(set(index)!=set(keys) for index in indices):
        raise ValueError('different exercises')
    targets=[fsum(distance(index[k],weights) for index in indices)/len(indices) for k in keys]
    rules,scanned=synthesize([r['signals'] for r in rows],targets)
    return dict(body=body,weights=list(weights),rules=rules,examined=scanned,examples=len(rows),
                origin=digest([k.key for k in books.values()]))


def select(values,margin):
    if not 2<=len(values)<=8 or not finite(margin) or margin<0 or any(not finite(v) for v in values):
        raise ValueError('invalid ranking')
    order=sorted(range(len(values)),key=values.__getitem__)
    return order[0] if values[order[1]]-values[order[0]]>margin else None


def consensus(scores,margin):
    choices={select(values,margin) for values in scores}
    return next(iter(choices)) if len(choices)==1 else None
