# SPDX-License-Identifier: AGPL-3.0-only
"""Гипотезы об одном событии. Архив помогает выбрать опыт, не заменяя его."""
from itertools import combinations
from functools import lru_cache

from information_search import SearchLimit, select


def subsets(m):
    """Все собственные непустые подмножества."""
    k = (m-1)&m
    while k:
        yield k
        k = (k-1)&m


def group(fields,mask):
    return [s for i,s in enumerate(fields) if mask&(1<<i)]


def assignment(base,mask):
    return {k:v^bool(mask&(1<<j)) for j,(k,v) in enumerate(base.items())}


def difference(base,values):
    return sum(1<<j for j,(k,v) in enumerate(base.items()) if values[k]!=v)


def bit(table,index):
    return bool(table&(1<<index))


@lru_cache(maxsize=6)
def influence(n):
    """Значение произведения выбранных изменений на всех входах сразу."""
    return tuple(sum(1<<x for x in range(1<<n) if x&m==m) for m in range(1<<n))


def interpolate(n,known):
    # Полином Жегалкина. Неизвестные коэффициенты временно полагаем нулевыми.
    # Значение в подходящей ещё не проверенной точке можно опровергнуть.
    table = terms = 0
    columns = influence(n)
    for m in sorted(known):
        if bit(table,m)!=known[m]:
            table ^= columns[m]
            terms |= 1<<m
    return table,terms


def propose(n,archive,measured):
    """Проецируем наблюдения на разные наборы действующих факторов.
    При расхождении отбрасываем предположение о достаточности набора.
    Для остального приоритет имеют вмешательства на копии данного события.
    """
    versions = {}
    for allowed in range(1<<n):
        fixed = {x&allowed:y for x,y in measured.items()}
        if any(fixed[x&allowed]!=y for x,y in measured.items()):
            continue
        votes = {}
        for x,y in archive.items():
            votes.setdefault(x&allowed,set()).add(y)
        hints = {x:next(iter(v)) for x,v in votes.items() if len(v)==1}
        hints.update(fixed)
        table,terms = interpolate(n,hints)
        if table not in versions:
            versions[table] = terms
    return versions


def explain(fields,terms):
    # Каждый член меняет знак ответа при одновременной смене всех входящих условий.
    return [group(fields,m) for m in range(1,1<<len(fields)) if bit(terms,m)]


def predictions(n,archive,measured,options):
    versions = propose(n,archive,measured)
    tables = sorted(versions)
    # Отдаём предпочтение простым одиночным опытам при равенстве цены.
    ordered = sorted(options,key=lambda x:(bin(x).count('1'),x))
    balance = {x:abs(len(tables)-2*sum(bit(t,x) for t in tables)) for x in ordered}
    selected = min(ordered,key=balance.get)
    policy = 'split'
    # Тот же поиск по цене, что и у вопросов о недостающей информации.
    # Здесь надо разделить все разные прогнозы, а не только два класса.
    if len(tables)<=10 and balance[selected]<len(tables):
        bank = [((1,(),str(x),'copy'),tuple((int(bit(t,x)),)*2 for t in tables))
                for x in ordered]
        try:
            _,best = select(bank,list(combinations(range(len(tables)),2)),(1<<len(tables))-1)
            if best:
                selected = int(best[0][2])
                policy = 'minimax'
        except SearchLimit:
            pass
    if balance[selected]==len(tables):
        # Согласие не исключает скрытого исключения. Строим контргипотезу,
        # меняющую ровно одну ещё не проверенную строку.
        alt = tables[0]^(1<<selected)
        _,terms = interpolate(n,{i:bit(alt,i) for i in range(1<<n)})
        versions[alt] = terms
        policy = 'exception'
    return selected,versions,policy


def assess(base,archive,measured,allowed,goal):
    """Локальное причинное утверждение опирается только на реально проверенные строки."""
    fields = list(base)
    n = len(fields)
    if not (2<=n<=6 and goal in ('effects','minimal') and 0 in measured
            and archive.get(0) is measured[0]):
        raise ValueError('invalid causal anchor')
    size = 1<<n
    active = {i for i,y in measured.items() if i and y!=measured[0]}
    certain = sorted(i for i in active if all(measured.get(k) is measured[0] for k in subsets(i)))
    unknown = [x for x in range(1,size) if x not in measured and
               (goal=='effects' or not any(x&m==m for m in certain))]
    pending = [x for x in unknown if x in allowed]
    mismatch = [x for x,y in measured.items() if x in archive and archive[x]!=y]
    # Взаимодействие можно вычислять только на полностью наблюдаемой грани.
    _,terms = interpolate(n,measured)
    joint = [group(fields,x) for x in sorted(measured)
             if x&(x-1) and bit(terms,x) and all(j in measured for j in subsets(x))]
    report = dict(base=base,outcome=measured[0],goal=goal,executable=False,
                  tested=len(measured)-1,remaining=len(unknown),
                  minimal=[group(fields,x) for x in certain],interactions=joint,
                  counterexamples=[dict(values=assignment(base,x),observed=archive[x],
                                        controlled=measured[x]) for x in sorted(mismatch)],
                  unresolved=[group(fields,x) for x in unknown if x not in allowed])
    if not pending:
        if unknown:
            return dict(report,status='restricted')
        status = 'effects' if certain else 'unexplained' if mismatch else 'unchanged'
        return dict(report,status=status)
    if goal=='minimal':
        # Пока можно проверить подмножество, более крупный опыт может
        # оказаться лишним. Сравниваем версии только на нижней границе.
        available = set(pending)
        pending = [x for x in pending if not any(j in available for j in subsets(x))]
    x,versions,policy = predictions(n,archive,measured,pending)
    proposals = [dict(table=t,terms=terms,expected=bit(t,x)) for t,terms in versions.items()]
    alternatives = []
    for value in (False,True):
        chosen = min((p for p in proposals if p['expected']==value),
                     key=lambda p:(sum(bit(p['table'],i)!=y for i,y in archive.items()),
                                   bin(p['terms']).count('1')))
        alternatives.append(dict(changes=explain(fields,chosen['terms']),**chosen))
    return dict(report,status='test',question=assignment(base,x),change=group(fields,x),
                index=x,policy=policy,versions=proposals,alternatives=alternatives)
