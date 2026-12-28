# SPDX-License-Identifier: AGPL-3.0-only
"""Поиск способа получить численный прогноз. Только данные, без доступа к среде."""
from itertools import combinations
from math import fsum,sqrt
from statistics import median

from knowledge_search import WORDS
from plan_evidence import digest
from portable_policy import name,numeric,require

# Ограниченный язык. Комбинации строятся из входов, значений коэффициентов в нём нет.
CHAINS=('', 'r', 's', 'rr', 'ss')
FAMILIES=('current','reason','measure','joint')
MAX_ACTIONS=8
MEAN_LIMIT=.25


def transform(value,chain):
    for op in chain:
        value=sqrt(value) if op=='r' else value*value
    return value


def linear_inputs(rule):
    require(type(rule) is dict and set(rule)=={'terms','bias'} and numeric(rule['bias'])
            and type(rule['terms']) is list and 1<=len(rule['terms'])<=2,'invalid formula')
    words=set()
    for term in rule['terms']:
        require(type(term) is list and len(term)==4,'invalid term')
        word,axis,chain,weight=term
        require(word in WORDS and type(axis) is int and axis in (0,1)
                and chain in CHAINS and numeric(weight),'invalid operation')
        words.add(word)
    require(sum(map(len,words))<=MAX_ACTIONS,'measurement budget')
    return sorted(words)


def validate(rule):
    if type(rule) is not dict or 'gate' not in rule:
        return linear_inputs(rule)
    require(set(rule)=={'gate','left','right'} and type(rule['gate']) is list
            and len(rule['gate'])==3,'invalid branch')
    word,axis,cut=rule['gate']
    require(word in WORDS and type(axis) is int and axis in (0,1)
            and numeric(cut) and 0<=cut<=3,'invalid threshold')
    inputs={word,*linear_inputs(rule['left']),*linear_inputs(rule['right'])}
    require(sum(map(len,inputs))<=MAX_ACTIONS,'measurement budget')
    return sorted(inputs)


def check_pair(pair):
    require(type(pair) in (tuple,list) and len(pair)==2
            and all(numeric(v) and 0<=v<=3 for v in pair),'bad measurement')


def execute(rule,signals):
    validate(rule)
    if 'gate' in rule:
        word,axis,cut=rule['gate']
        check_pair(signals.get(word))
        rule=rule['left' if signals[word][axis]<=cut else 'right']
    for word,_,_,w in rule['terms']:
        if w:
            check_pair(signals.get(word))
    v=rule['bias']+fsum(w*transform(signals[word][i],chain)
                        for word,i,chain,w in rule['terms'] if w)
    require(numeric(v),'out of range')
    return v


def infer(methods,read,budget):
    """Общий кэш отсчётов. В условном правиле открываем только выбранную ветвь."""
    require(type(budget) is int and 0<=budget<=32 and methods,'bad application budget')
    cache={}
    spent=0
    def obtain(word):
        nonlocal spent
        if word not in cache:
            if spent+len(word)>budget:
                return False
            pair=read(word)
            check_pair(pair)
            cache[word]=tuple(pair)
            spent+=len(word)
        return True
    for rule in methods.values():
        validate(rule)
    for rule in methods.values():
        if 'gate' in rule:
            word,i,cut=rule['gate']
            if not obtain(word):
                return dict(status='budget',spent=spent,command_ready=False)
            rule=rule['left' if cache[word][i]<=cut else 'right']
        for word,_,_,weight in rule['terms']:
            if weight and not obtain(word):
                return dict(status='budget',spent=spent,command_ready=False)
    return dict(status='forecast',spent=spent,words=list(cache),
                values={k:execute(m,cache) for k,m in methods.items()},command_ready=False)


def loss(values,targets,unit):
    e=[abs(a-b)/unit for a,b in zip(values,targets,strict=True)]
    return dict(mean=fsum(e)/len(e),worst=max(e),misses=sum(x>1. for x in e))


def sufficient(metrics):
    return metrics['mean']<=MEAN_LIMIT and metrics['misses']==0 and metrics.get('fit_ok',True)


def floor_error(samples,targets,words,unit,ids):
    """Точный минимум средней абсолютной ошибки для повторяющихся входов данного архива."""
    groups={}
    for s,y,key in zip(samples,targets,ids,strict=True):
        groups.setdefault(tuple(x for w in words for x in s[w]),[]).append((y,key))
    total=0.
    collisions=0
    witnesses=[]
    for group in groups.values():
        block=[v for v,_ in group]
        if len(block)>1:
            center=median(block)
            total+=fsum(abs(x-center) for x in block)
            if max(block)-min(block)>2*unit:
                collisions+=1
                witnesses.append([min(group)[1],max(group)[1]])
    return dict(mean=total/(len(samples)*unit),incompatible=collisions,witnesses=witnesses)


def dot(a,b):
    return fsum(u*v for u,v in zip(a,b))


def column(values,n):
    mu=fsum(values[:n])/n
    centered=[x-mu for x in values[:n]]
    return mu,centered,dot(centered,centered),values[n:]


def family(parts,initial):
    extra=any(a!=initial for a,_,_ in parts)
    reason=len(parts)>1 or any(chain for _,_,chain in parts)
    return FAMILIES[2*int(extra)+int(reason)]


def split_rules(samples,targets,n,initial,allowed,version):
    """Если общей зависимости не хватило, ищем условие и два локальных вывода.

    Условие может само по себе ничего не предсказывать. Порог выводим на обучающей
    части, для каждой стороны отдельно определяем наклон и свободный член.
    """
    sources={(w,i):[s[w][i] for s in samples[:n]] for w in sorted(samples[0]) for i in (0,1)}
    for (gate,axis),observed in sources.items():
        if len(gate)>1 and gate!=initial:
            continue
        ordered=sorted(observed)
        if version==1:
            # Прежний выбор порогов нужен только для воспроизведения старого журнала.
            cuts=sorted({(ordered[j-1]+ordered[j])/2 for j in (n//4,n//2,n*3//4)
                         if ordered[j]>ordered[j-1]})
        else:
            # У повторяющихся показаний граница может не попасть ни в один квартиль.
            edges=[i for i in range(4,n-3) if ordered[i-1]<ordered[i]]
            if not edges:
                continue
            indices=edges if len(edges)<=7 else sorted({
                min(edges,key=lambda i:abs(8*i-j*n)) for j in range(1,8)})
            cuts=[(ordered[j-1]+ordered[j])/2 for j in indices]
        for cut in cuts:
            if not allowed():
                raise InterruptedError('paused')
            groups=[[i for i,v in enumerate(observed) if (v<=cut)==left] for left in (True,False)]
            for (w,i),values in sources.items():
                pieces=[]
                for idx in groups:
                    xx=[values[j] for j in idx]
                    yy=[targets[j] for j in idx]
                    mx,my=fsum(xx)/len(xx),fsum(yy)/len(yy)
                    var=fsum((v-mx)**2 for v in xx)
                    a=fsum((v-mx)*(z-my) for v,z in zip(xx,yy))/var if var>1e-12 else 0.
                    b=my-a*mx
                    if not numeric(a) or not numeric(b):
                        break
                    pieces.append(dict(terms=[[w,i,'',a]],bias=b))
                if len(pieces)==2:
                    yield dict(gate=[gate,axis,cut],left=pieces[0],right=pieces[1])


def discover(rows,n,units,initial='p',allowed=lambda:True,*,version=2):
    """Сравниваем замену операции, замену способа наблюдения и их сочетание.

    Коэффициенты учатся на первых n строках. Отбор использует только остаток
    пилотной выборки. Проверочные ответы в функцию не передаются.
    """
    require(type(version) is int and version in (1,2),'unknown search version')
    require(type(n) is int and n>=24 and n+12<=len(rows)<=256
            and type(units) is dict and 1<=len(units)<=8
            and all(name(k) and numeric(v) and v>0 for k,v in units.items()),'bad split')
    keys=set()
    samples=[r['signals'] for r in rows]
    words=sorted(samples[0])
    require(initial in words and set(words)<=set(WORDS),'unknown measurement')
    for r in rows:
        require(name(r['id']) and r['id'] not in keys and r['targets'].keys()==units.keys()
                and all(map(numeric,r['targets'].values()))
                and sorted(r['signals'])==words,'invalid example')
        keys.add(r['id'])
        for pair in r['signals'].values():
            check_pair(pair)
    targets={k:[r['targets'][k] for r in rows] for k in units}
    columns={k:column(y,n) for k,y in targets.items()}
    ids=[r['id'] for r in rows]
    pilots={k:{'initial':floor_error(samples,y,[initial],units[k],ids),
               'available':floor_error(samples,y,words,units[k],ids)} for k,y in targets.items()}
    # Лучшие формулы по разным изменениям, включая прежний способ.
    best={k:{} for k in units}
    examined={k:0 for k in units}
    def verify_fit(k,rule,metrics):
        # Удачная контрольная подгруппа не отменяет известных опровержений.
        if version==2 and sufficient(metrics):
            errors=loss([execute(rule,r) for r in samples[:n]],targets[k][:n],units[k])
            metrics.update(fit_ok=sufficient(errors),fit=errors)

    def offer(k,parts,weights):
        examined[k]+=1
        if not all(map(numeric,weights)):
            return
        family_id=family(parts,initial)
        bias=columns[k][0]-fsum(x[c][0]*w for c,w in zip(parts,weights))
        if not numeric(bias):
            return
        rule=dict(terms=[[*c,w] for c,w in zip(parts,weights)],bias=bias)
        cost=sum(map(len,{c[0] for c in parts}))
        value=[bias]*len(columns[k][3])
        for c,w in zip(parts,weights):
            value=[a+w*b for a,b in zip(value,x[c][3])]
        metrics=loss(value,columns[k][3],units[k])
        verify_fit(k,rule,metrics)
        size=sum(len(c[2]) for c in parts)+len(parts)-1
        # Цена учитывается только после ошибки. Из близких вариантов выбираем более простой.
        rank=(not sufficient(metrics),metrics['misses'],
              metrics['mean']+.003*cost+.002*size,cost,size,parts)
        old=best[k].get(family_id)
        if not old or rank<old[0]:
            best[k][family_id]=(rank,dict(rule=rule,cost=cost,error=metrics))

    x={}
    correlations={}
    for word in sorted(words,key=lambda w:(w!=initial,w)):
        if not allowed():
            raise InterruptedError('paused')
        for axis in (0,1):
            for chain in CHAINS:
                code=(word,axis,chain)
                x[code]=column([transform(s[word][axis],chain) for s in samples],n)
                _,centered,power,_=x[code]
                correlations[code]={k:dot(centered,v[1]) for k,v in columns.items()}
                for k,xy in correlations[code].items():
                    if power>1e-12 or not chain and word==initial:
                        offer(k,(code,),(xy/power if power>1e-12 else 0.,))

    # Пары могут объяснить цель, даже когда ни одна составляющая по отдельности не помогла.
    # Проверяем все пары сырого и корневого представлений, без жадного отсева по первой пробе.
    pending=[k for k in units if not any(sufficient(v[1]['error']) for v in best[k].values())
             and not pilots[k]['available']['incompatible'] and pilots[k]['available']['mean']<=MEAN_LIMIT]
    if pending:
        for chain in ('','r'):
            codes=[c for c in x if c[2]==chain and x[c][2]>1e-12]
            for i,(a,b) in enumerate(combinations(codes,2)):
                if i%256==0 and not allowed():
                    raise InterruptedError('paused')
                aa,bb=x[a][2],x[b][2]
                ab=dot(x[a][1],x[b][1])
                det=aa*bb-ab*ab
                if det<=1e-7*aa*bb:
                    continue
                for k in pending:
                    ay,by=correlations[a][k],correlations[b][k]
                    wa,wb=(ay*bb-by*ab)/det,(by*aa-ay*ab)/det
                    if min(abs(wa),abs(wb))>1.e-8:
                        offer(k,(a,b),(wa,wb))
    for k in pending:
        if any(sufficient(v[1]['error']) for v in best[k].values()):
            continue
        for rule in split_rules(samples,targets[k],n,initial,allowed,version):
            inputs=validate(rule)
            f='reason' if inputs==[initial] else 'joint'
            cost=sum(map(len,inputs))
            measured=loss([execute(rule,r) for r in samples[n:]],targets[k][n:],units[k])
            examined[k]+=1
            verify_fit(k,rule,measured)
            if not sufficient(measured):
                continue
            rank=(False,0,measured['mean']+.003*cost+.006,cost,3,())
            if f not in best[k] or rank<best[k][f][0]:
                best[k][f]=(rank,dict(rule=rule,cost=cost,error=measured))
    reports={}
    for k in units:
        shortlist={f:v for f,(_,v) in best[k].items()}
        possible=[f for f,r in shortlist.items() if sufficient(r['error'])]
        impossible=pilots[k]['available']
        missing=pilots[k]['initial']
        if impossible['incompatible'] or impossible['mean']>MEAN_LIMIT:
            diagnosis='indistinguishable'
        else:
            if missing['incompatible'] or missing['mean']>MEAN_LIMIT:
                possible=[f for f in possible if f in ('measure','joint')]
            diagnosis=min(possible,key=lambda f:((0,1,1,2)[FAMILIES.index(f)],
                          shortlist[f]['cost'],shortlist[f]['error']['mean'],f),default='unresolved')
        reports[k]=dict(diagnosis=diagnosis,alternatives=shortlist,
                        floor=pilots[k],examined=examined[k],unit=units[k])
    plan=dict(initial=initial,reports=reports,examples=len(rows),fit=n,source=digest(rows),
              observations=len(rows)*sum(map(len,words)),command_ready=False)
    return dict(plan,search_version=version) if version==2 else plan
