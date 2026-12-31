# SPDX-License-Identifier: AGPL-3.0-only
"""После отказа одного порога учимся различать значения по их поведению в разных условиях."""
from itertools import combinations

from concept_search import Candidate, context, coordinate, forms, numbers, probe, score, MAX_VALUE
from state_search import MAX_STATES


def apply(rule,x):
    value = score(rule['weights'],False,x)
    for low,high,k in rule['ranges']:
        if low<=value<=high:
            return rule['profiles'][k][context(x)]
    return None


def controls(flags,rule,facts):
    """Каждая область должна выдержать новое наблюдение до принятия всей программы."""
    model = Candidate(rule['weights'],False,0,0,())
    avoid = {numbers(x) for x in facts}
    tests = []
    profiles = rule['profiles']
    for (lo,hi,i),(a,b,j) in zip(rule['ranges'],rule['ranges'][1:]):
        c = next(k for k,v in enumerate(profiles[i]) if v!=profiles[j][k])
        for value in (hi,a):
            x = probe(flags,model,value,c,facts,avoid=avoid)
            if x is None:
                return []
            tests.append(x)
            avoid.add(numbers(x))
    return tests


def separate(flags,axes,facts):
    # Пересечение двух уровней. Сохраняем значение первого выражения для одного
    # примера, второго — для другого. Разные метки исключат одну из двух осей.
    for a,b in combinations(axes,2):
        j = next(i for i in range(len(a)) if a[i]!=b[i])
        for x,y in combinations(facts,2):
            if context(x)!=context(y) or facts[x]==facts[y]:
                continue
            u,v = score(a,False,x),score(b,False,y)
            if (u+v)%2:
                continue
            operands = [0]*len(a)
            operands[0],operands[j] = (u+v)//2,a[j]*(u-v)//2
            if max(map(abs,operands))<=MAX_VALUE:
                return coordinate(flags,operands,context(x))
    return None


def find(flags,facts,ids):
    """Места смены и число различимых промежуточных результатов заранее неизвестны."""
    count = flags.count(False)
    axes = {}
    rejected = []
    for weights,absolute in forms(count):
        if absolute:
            continue
        data = {}
        for x,y in facts.items():
            key = score(weights,False,x),context(x)
            first = data.setdefault(key,x)
            if facts[first]!=y:
                rejected.append(dict(weights=list(weights),events=[ids[first],ids[x]]))
                break
        else:
            axes[weights] = data
    report = dict(method='regions',eliminated=rejected,axes=[list(a) for a in axes])
    if not axes:
        return dict(report,stage='outside')
    if len(axes)>1:
        q = separate(flags,axes,facts)
        return dict(report,stage='distinguish' if q else 'no_test',question=q)
    (weights,data), = axes.items()
    levels = sorted({s for s,c in data})
    width = 1<<sum(flags)
    gate = Candidate(weights,False,0,0,())

    def request(s,c):
        q = probe(flags,gate,s,c,facts)
        return dict(report,stage='distinguish' if q else 'no_test',question=q)

    # Одной метки на уровень недостаточно. Достраиваем наблюдаемый профиль.
    profiles,ranges,anchors = [],[],[]
    for s in levels:
        for c in range(width):
            if (s,c) not in data:
                return request(s,c)
        row = [facts[data[s,c]] for c in range(width)]
        if row not in profiles:
            profiles.append(row)
            anchors.append([ids[data[s,c]] for c in range(width)])
        k = profiles.index(row)
        if ranges and ranges[-1][2]==k:
            ranges[-1][1] = s
        else:
            ranges.append([s,s,k])
    proof = []
    for i,j in combinations(range(len(profiles)),2):
        c = next(c for c in range(width) if profiles[i][c]!=profiles[j][c])
        proof.append([i,j,anchors[i][c],anchors[j][c]])
    report.update(pairs=proof,anchors=anchors,sizes=[len(profiles)],intervals=len(ranges))
    if len(ranges)>MAX_STATES:
        return dict(report,stage='state_limit')
    for (_,hi,i),(lo,_,j) in zip(ranges,ranges[1:]):
        if lo-hi>1:
            c = next(c for c in range(width) if profiles[i][c]!=profiles[j][c])
            return request((lo+hi)//2,c)
    rule = dict(kind='regions',weights=list(weights),absolute=False,profiles=profiles,ranges=ranges)
    checks = controls(flags,rule,facts)
    return dict(report,stage='test' if checks else 'no_test',rule=rule,checks=checks)
