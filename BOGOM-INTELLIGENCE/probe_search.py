# SPDX-License-Identifier: AGPL-3.0-only
"""Составление способов измерения на калибровочных копиях. Нет доступа к приводам."""
from itertools import combinations,product
from math import fsum

from plan_evidence import digest
from portable_policy import name,numeric,require
from sensor_trust import origins,read_trace


def words(buttons,depth):
    require(type(buttons) is list and 1<=len(buttons)<=3 and all(map(name,buttons))
            and len(set(buttons))==len(buttons) and type(depth) is int and 1<=depth<=4,
            'invalid primitives')
    for n in range(1,depth+1):
        for word in product(sorted(buttons),repeat=n):
            yield list(word)


def scales(n):
    # Две последние точки не используются при подборе коэффициентов.
    return [[0.]*n]+[[float(i==j) for i in range(n)] for j in range(n)]+[
        [(-1)**i*(i+1)/(n+1) for i in range(n)],
        [1.25-i*.37 for i in range(n)]]


def difference(pair):
    require(type(pair) is list and len(pair)==2 and all(map(numeric,pair)),'bad pair')
    return pair[0]-pair[1]


def dot(a,b):
    return fsum(x*y for x,y in zip(a,b))


def inverse(rows):
    """Малые квадратные системы. Проверяем обратное преобразование и усиление ошибки."""
    n=len(rows)
    a=[row+[float(i==j) for i in range(n)] for j,row in enumerate(rows)]
    for i in range(n):
        k=max(range(i,n),key=lambda j:abs(a[j][i]))
        a[k],a[i]=a[i],a[k]
        if abs(a[i][i])<1.e-8:
            return None
        a[i]=[x/a[i][i] for x in a[i]]
        for k in range(n):
            if k!=i:
                a[k]=[x-y*a[k][i] for x,y in zip(a[k],a[i])]
    out=[r[n:] for r in a]
    if any(fsum(map(abs,row))>16 for row in out):
        return None
    if any(abs(dot(row,col)-(i==j))>1.e-9 for i,row in enumerate(out)
           for j,col in enumerate(zip(*rows))):
        return None
    return out


def synthesize(device,n,tolerance):
    """Ищем набор разных по смыслу программ, измеряющих все компоненты события."""
    require(set(device)=={'source','causes','buttons','depth','cost','data','error','origin'}
            and device['origin'] in ('snapshot','report'),'invalid probe device')
    origins(device)
    basis=scales(n)
    err=device['error']
    require(numeric(err) and 1.e-12<=err<=.01 and type(device['cost']) is int
            and 1<=device['cost']<=10,'invalid error or price')
    programs=list(words(device['buttons'],device['depth']))
    require(type(device['data']) is list and len(programs)==len(device['data']),'incomplete atlas')
    candidates=[]
    preparation=0
    for word,pairs in zip(programs,device['data']):
        require(type(pairs) is list and len(pairs)==len(basis),'missing calibration')
        y=list(map(difference,pairs))
        price=2*(len(word)+1)*device['cost']
        preparation+=price*len(y)
        offset=y[0]
        row=[v-offset for v in y[1:n+1]]
        if max(map(abs,row))<1.e-7 or any(abs(dot(row,x)+offset-v)>err
                                        for x,v in zip(basis[-2:],y[-2:])):
            continue
        candidates.append(dict(word=word,cost=price,row=row,offset=offset))
    # Дешёвые независимые направления. Если система плохо обусловлена, пробуем
    # начать с другой программы. Без полного базиса вектор не восстанавливаем.
    candidates.sort(key=lambda c:(c['cost'],-dot(c['row'],c['row']),c['word']))
    if device['origin']!='snapshot':
        return None,preparation
    seen=set()
    for start in range(min(8,len(candidates))):
        chosen=[]
        axes=[]
        for c in [candidates[start]]+candidates:
            v=c['row']
            for axis in axes:
                proj=dot(v,axis)
                v=[x-proj*a for x,a in zip(v,axis)]
            norm=dot(v,v)**.5
            if norm<1.e-7:
                continue
            axes.append([a/norm for a in v])
            chosen.append(c)
            if len(chosen)==n:
                break
        if len(chosen)<n:
            continue
        key=tuple(sorted(tuple(c['word']) for c in chosen))
        if key in seen:
            continue
        seen.add(key)
        inv=inverse([c['row'] for c in chosen])
        if inv is None:
            continue
        bound=err*max(fsum(map(abs,row)) for row in inv)+1.e-10
        if bound>tolerance/8:
            continue
        return dict(source=device['source'],causes=device['causes'],parts=chosen,
                    cost=2*sum(c['cost'] for c in chosen),inverse=inv,error=err,bound=bound),preparation
    return None,preparation


def compile_bank(archive,binding,fields,tolerance):
    require(type(archive) is dict and set(archive)=={'binding','fields','epoch','devices'}
            and binding==archive['binding'] and archive['fields']==fields and name(archive['epoch']),
            'wrong calibration')
    devices=archive['devices']
    require(type(devices) is list and len(devices)<=6,'too many devices')
    names=set()
    recipes=[]
    spent=0
    for device in devices:
        plan,cost=synthesize(device,len(fields)*2,tolerance)
        require(device['source'] not in names,'repeated probe source')
        names.add(device['source'])
        if plan:
            recipes.append(plan)
        spent+=cost
    return dict(binding=binding,fields=fields,epoch=archive['epoch'],archive=digest(archive),
                recipes=recipes,preparation=spent,examined=sum(len(d['data']) for d in devices))


def control(token,n):
    """Независимая контрольная копия, привязанная к текущему опыту."""
    return [(int(token[2*i:2*i+2],16)+1)/257. for i in range(n)]


def decode(recipe,packet,token,bank):
    # Метка выдаётся источником в момент записи. В запросе её нет.
    if packet is None:
        return None,'unavailable'
    if (type(packet) is not dict or set(packet)!={'ticket','epoch','binding','source','series'}
            or packet['source']!=recipe['source'] or packet['ticket']!=token
            or packet['epoch']!=bank['epoch'] or packet['binding']!=bank['binding']):
        return None,'wrong_capture'
    rows=packet['series']
    n=len(recipe['parts'])
    if type(rows) is not list or len(rows)!=n:
        return None,'incomplete'
    anchor=control(token,n)
    values=[]
    for part,r in zip(recipe['parts'],rows):
        if (type(r) is not dict or set(r)!={'word','pair','check','ticket'}
                or r['word']!=part['word'] or r['ticket']!=token):
            return None,'changed_capture'
        try:
            if abs(difference(r['check'])-part['offset']-dot(part['row'],anchor))>recipe['error']:
                return None,'failed_control'
            values.append(difference(r['pair'])-part['offset'])
        except ValueError:
            return None,'bad_signal'
    y=[dot(v,values) for v in recipe['inverse']]
    if not all(map(numeric,y)) or any(abs(dot(c['row'],y)-x)>recipe['error']
                                     for c,x in zip(recipe['parts'],values)):
        return None,'out_of_range'
    return y,None


def search(bank,fields,trace,previous,token,tolerance,reader,budget):
    """Ищем доступное независимое множество. При отказе заново планируем остаток."""
    require(type(budget) is int and 0<=budget<=10000,'invalid extra budget')
    excluded=set().union(*(origins(r) for r in [*read_trace(trace,fields).values(),*previous]))
    available=[r for r in bank['recipes'] if not origins(r)&excluded]
    log=[]
    spent=0
    accepted=[]
    while len(accepted)<3:
        options=[r for r in available if not origins(r)&excluded]
        sets=[group for group in combinations(options,3-len(accepted))
              if all(not origins(a)&origins(b) for a,b in combinations(group,2))]
        if not sets:
            reason='no_independent_set'
            break
        group=min(sets,key=lambda p:(sum(r['cost'] for r in p),sorted(r['source'] for r in p)))
        if spent+sum(r['cost'] for r in group)>budget:
            reason='budget'
            break
        chosen=min(group,key=lambda r:(r['cost'],r['source']))
        available.remove(chosen)
        request=dict(source=chosen['source'],words=[p['word'] for p in chosen['parts']])
        packet=reader(request)
        spent+=chosen['cost']
        y,error=decode(chosen,packet,token,bank)
        log.append(dict(source=chosen['source'],error=error,values=y))
        if error in ('changed_capture','wrong_capture'):
            reason=error
            break
        if error:
            continue
        if any(abs(a-b)>bound+chosen['bound'] for old,bound in accepted for a,b in zip(old,y)):
            reason='inconsistent'
            break
        accepted.append((y,chosen['bound']))
        excluded.update(origins(chosen))
    else:
        bounds=[[min(v[i]-err for v,err in accepted),max(v[i]+err for v,err in accepted)]
                for i in range(len(fields)*2)]
        return dict(status='resolved',log=log,spent=spent,bounds=bounds)
    return dict(status=reason,log=log,spent=spent,bounds=None)
