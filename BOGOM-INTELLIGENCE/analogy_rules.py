# SPDX-License-Identifier: AGPL-3.0-only
"""Аналогии по структуре примеров. Имена полей и предметов в поиске не участвуют."""
from dataclasses import dataclass
from functools import lru_cache
from itertools import permutations, product
from math import gcd


@dataclass(frozen=True)
class Rule:
    kind: str
    values: tuple

    def apply(self, x):
        if self.kind == 'table':
            return self.values[sum(int(bit)<<i for i,bit in enumerate(x))]
        delta = sum(a*b for a,b in zip(self.values,x))
        return delta > 0 if self.kind=='gt' else delta >= 0

    def remap(self, groups):
        if self.kind == 'table':
            order = [g[0] for g in groups]
            values = tuple(self.apply([(k>>j)&1 for j in order]) for k in range(len(self.values)))
        else:
            values = [0]*sum(map(len,groups))
            for k,indices in zip(self.values,groups):
                for i in indices:
                    values[i] = k
            values = tuple(values)
        return Rule(self.kind,values)


def assignments(rule,n,fixed):
    """Каждой старой роли соответствует поле или сумма непересекающихся полей."""
    count = (len(rule.values).bit_length()-1 if rule.kind=='table' else len(rule.values))
    if count==n:
        for order in ([range(n)] if fixed else permutations(range(n))):
            yield tuple((i,) for i in order)
    elif not fixed and rule.kind!='table' and count<n:
        for owners in product(range(count),repeat=n):
            if len(set(owners))==count:
                yield tuple(tuple(j for j,v in enumerate(owners) if v==i) for i in range(count))


@lru_cache(maxsize=3)
def numeric(n):
    if not 2 <= n <= 4:
        raise ValueError('unsupported arity')
    return tuple(Rule(kind,values) for values in product(range(-2,3), repeat=n)
                 if min(values)<0<max(values) and gcd(*values)==1 for kind in ('gt','ge'))


def fits(rule, facts):
    return all(rule.apply(x)==value for x,value in facts.items())


def compatible(mode, n, facts):
    if mode=='bits':
        if len(facts)!=2**n:
            return ()
        return (Rule('table',tuple(facts[tuple(bool((k>>i)&1) for i in range(n))]
                                   for k in range(2**n))),)
    return tuple(r for r in numeric(n) if fits(r,facts))


def learn(mode, n, facts):
    """Переносим только отделённую структуру. Знак сравнения на границе может быть неизвестен."""
    if len(facts)<4 or len(set(facts.values()))<2:
        return ()
    rules = compatible(mode,n,facts)
    return rules if len({r.values for r in rules})==1 else ()


def align(n, facts, sources, *, fixed=False):
    """Все перестановки, выдержавшие все наблюдения. Дубли не дают лишних голосов."""
    matches = {}
    for index,rules in enumerate(sources):
        # Равенство может иметь разный смысл даже при тех же ролях и весах.
        # Оставляем обе границы до проверки на материале новой задачи.
        candidates = dict.fromkeys(rules)
        for rule in rules:
            if rule.kind in ('gt','ge'):
                other = 'ge' if rule.kind=='gt' else 'gt'
                candidates[Rule(other,rule.values)] = None
        for rule in candidates:
            for order in assignments(rule,n,fixed):
                mapped = rule.remap(order)
                if fits(mapped,facts):
                    matches.setdefault(mapped,{}).setdefault(index,[]).append(order)
    return matches


def agree(rules, x):
    answers = {r.apply(x) for r in rules}
    return next(iter(answers)) if len(answers)==1 else None


def distinguish(mode, n, facts, rules, local=()):
    """Сначала разделить переносимые версии, затем искать проверку против местных."""
    choices = (False,True) if mode=='bits' else (1,2,3,4)
    best = None
    question = None
    for x in product(choices,repeat=n):
        if x in facts:
            continue
        positive = sum(r.apply(x) for r in rules)
        split = min(positive,len(rules)-positive)
        if split:
            rank = (2,split)
        elif mode=='bits':
            rank = (1,0)
        elif local:
            yes = sum(r.apply(x) for r in local)
            if yes in (0,len(local)):
                continue
            rank = (1,min(yes,len(local)-yes))
        else:
            continue
        if best is None or rank>best:
            best,question = rank,x
    return question


def margin_test(rules, facts, x):
    """Допустим произвольный целый порог при неизменном направлении сравнения."""
    directions = {r.values for r in rules}
    if len(directions)!=1:
        return None
    weights, = directions

    def margin(row):
        return sum(k*v for k,v in zip(weights,row))

    low = 1+max(margin(u) for u,ok in facts.items() if not ok)
    high = min(margin(u) for u,ok in facts.items() if ok)
    value = margin(x)
    return dict(low=low,high=high,value=value,stable=value<low or value>=high)


def parallel_example(weights,x,facts):
    """Иной набор с тем же запасом. Меняем по одному полю в обеих частях суммы."""
    for i,a in enumerate(weights):
        for j,b in enumerate(weights):
            if a>0>b:
                d = gcd(a,-b)
                for sign in (1,-1):
                    q = list(x)
                    q[i] -= sign*b//d
                    q[j] += sign*a//d
                    if tuple(q) not in facts and all(-10**9<=v<=10**9 for v in q):
                        return tuple(q)
    return None


def reason(mode, n, facts, sources, x=None, *, fixed=False, ask=True):
    """Все выводы условны. Сравнение без переноса ведётся на тех же местных фактах."""
    if x in facts:
        return dict(status='observed', prediction=facts[x])
    local = compatible(mode,n,facts)
    matches = align(n,facts,sources,fixed=fixed)
    competing = tuple(matches)
    inferred = agree(local,x) if x is not None else None
    prediction = agree(competing,x) if x is not None else None
    if mode=='numbers' and not local:
        status = 'inconsistent'
    elif len(set(facts.values())) < 2:
        status = 'need_contrast'
    elif not competing:
        status = 'rejected' if any(sources) else 'no_source'
    elif x is None:
        status = 'mapped' if len(matches)==1 else 'ambiguous'
    elif prediction is None:
        status = 'ambiguous'
    else:
        status = 'hypothesis'
    margin = margin_test(competing,facts,x) if mode=='numbers' and status=='hypothesis' else None
    question = None
    if ask and margin and not margin['stable']:
        question = parallel_example(competing[0].values,x,facts)
    elif ask and (competing or local):
        question = distinguish(mode,n,facts,competing,local)
        if status=='ambiguous' and x is not None and (
                question is None or agree(competing,question) is not None):
            question = x
    return dict(status=status, prediction=prediction if status=='hypothesis' else None,
                local=inferred, matches=matches, margin=margin, question=question)
