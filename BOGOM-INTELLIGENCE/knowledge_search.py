# SPDX-License-Identifier: AGPL-3.0-only
"""Поиск дополнительного измерения по ошибке прогноза. Без доступа к симулятору."""
from itertools import product
from math import fsum
from statistics import mean

from causal_study import OUTPUTS,RESOLUTION,ERROR,finite
from plan_evidence import digest

# Виртуальный датчик понимает только три элементарных воздействия.
ACTIONS=('p','s','r')
WORDS=tuple(''.join(w) for k in range(1,5) for w in product(ACTIONS,repeat=k))
FIT=48
SELECT=24
CONFIRM=24
SIZE=FIT+SELECT+CONFIRM


def fields(x,reading):
    # Две первые координаты измеряют сжатие и сдвиг на слабой пробе.
    a,b=x[0],x[3]*10
    base=(a,b,a*a,b*b,a*b)
    if reading is None:
        return base
    u,v=reading
    v*=10
    return base+(u,v,u*u,v*v,u*v,a*u,b*v)


def fit(rows,axis,word):
    features=[fields(r['x'],r['signals'].get(word)) for r in rows]
    targets=[r['y'][axis] for r in rows]
    centers=[mean(col) for col in zip(*features)]
    scales=[max(.003,(fsum((v-c)**2 for v in col)/len(rows))**.5)
            for c,col in zip(centers,zip(*features))]
    columns=[[(x-c)/s for x in col] for col,c,s in zip(zip(*features),centers,scales)]
    # Регуляризованный прогноз. Один и тот же алгоритм для исходной и расширенной модели.
    matrix=[[fsum(x*y for x,y in zip(a,b))+.06*(i==j) for j,b in enumerate(columns)]
             +[fsum(x*y for x,y in zip(a,targets))] for i,a in enumerate(columns)]
    for i,row in enumerate(matrix):
        pivot=row[i]
        if pivot<1e-10:
            raise ValueError('ill-conditioned observation')
        row[:]=[v/pivot for v in row]
        for j,other in enumerate(matrix):
            if i!=j:
                weight=other[i]
                other[:]=[x-weight*y for x,y in zip(other,row)]
    return dict(word=word,bias=mean(targets),center=centers,scale=scales,
                weights=[r[-1] for r in matrix])


def predict(model,x,signals):
    word=model['word']
    reading=signals[word] if word else None
    values=fields(x,reading)
    return model['bias']+fsum(w*(x-c)/s for w,x,c,s in zip(
            model['weights'],values,model['center'],model['scale']))


def errors(model,rows,axis):
    return [abs(predict(model,r['x'],r['signals'])-r['y'][axis]) for r in rows]


def score(model,rows,axis):
    return mean(errors(model,rows,axis))


def validate(rows,programs):
    for row in rows:
        if (len(row['x'])!=6 or len(row['y'])!=2 or set(row['signals'])!=set(programs)
                or any(not finite(x) or abs(x)>4 for x in (*row['x'],*row['y']))):
            raise ValueError('incomplete learning data')
        for pair in row['signals'].values():
            if len(pair)!=2 or not all(finite(v) and 0<=v<=3 for v in pair):
                raise ValueError('invalid probe')


def gaps(rows):
    if len(rows)!=FIT+SELECT:
        raise ValueError('incomplete pilot')
    return [score(fit(rows[:FIT],i,None),rows[FIT:],i)>RESOLUTION[i]/2 for i in range(len(OUTPUTS))]


def propose(rows):
    """Фиксируем способ и его параметры до открытия контрольных результатов."""
    if len(rows)!=FIT+SELECT or len({r['key'] for r in rows})!=len(rows):
        raise ValueError('invalid discovery sample')
    validate(rows,WORDS if any(gaps(rows)) else ())
    train,selection=rows[:FIT],rows[FIT:]
    proposals=[]
    for i,name in enumerate(OUTPUTS):
        base=fit(train,i,None)
        initial=score(base,selection,i)
        gap=initial>RESOLUTION[i]/2
        chosen=None
        if gap:
            def quality(model):
                return score(model,selection,i)+len(model['word'])*ERROR[i]*.05
            chosen=min((fit(train,i,w) for w in WORDS),key=quality)
        proposals.append(dict(outcome=name,gap=gap,base=base,choice=chosen,
                              before=initial,after=score(chosen,selection,i) if chosen else None))
    return dict(proposals=proposals,keys=[r['key'] for r in rows])


def programs(plan):
    return sorted({q['choice']['word'] for q in plan['proposals'] if q['choice']})


def confirm(plan,rows):
    """На новой группе доступна только замороженная проба. Другие варианты не подбираем."""
    if len(rows)!=CONFIRM or len(set(plan['keys']+[r['key'] for r in rows]))!=SIZE:
        raise ValueError('confirmation overlaps selection')
    validate(rows,programs(plan))
    result=[]
    for axis,entry in enumerate(plan['proposals']):
        base,candidate=entry['base'],entry['choice']
        old=errors(base,rows,axis)
        fresh=errors(candidate,rows,axis) if candidate else []
        # Преимущество требуется на двух раздельных группах и на большинстве новых форм.
        wins=sum(b+ERROR[axis]/2<a for a,b in zip(old,fresh))
        accepted=bool(candidate and entry['after']<.85*entry['before'] and
                      mean(fresh)+ERROR[axis]/2<.85*mean(old) and wins>=15)
        status=('discovered' if accepted else
                'insufficient' if entry['gap'] or mean(old)>RESOLUTION[axis]/2 else 'sufficient')
        result.append(dict(outcome=entry['outcome'],status=status,old_mae=mean(old),
                 candidate_mae=mean(fresh) if fresh else None,wins=wins,
                 tentative=candidate['word'] if candidate else None,
                 model=candidate if accepted else base if status=='sufficient' else None))
    return dict(frozen=digest(plan),channels=result)
