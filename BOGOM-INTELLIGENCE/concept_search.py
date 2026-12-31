# SPDX-License-Identifier: AGPL-3.0-only
"""Поиск недостающего признака по разным результатам при одинаковых условиях."""
from dataclasses import dataclass
from itertools import product

from abstraction_rules import Search, Exhausted, bits

MAX_ROWS = 128
MAX_PROBES = 512
MAX_VALUE = 999999999


def context(x):
    return sum(int(v) << i for i,v in enumerate(v for v in x if type(v) is bool))


def numbers(x):
    return tuple(v for v in x if type(v) is int)


def score(weights,absolute,x):
    result = sum(a*b for a,b in zip(weights,numbers(x)))
    return abs(result) if absolute else result


def apply(rule,x):
    if rule['kind']=='composition':
        from state_search import apply as evaluate
        return evaluate(rule,x)
    if rule['kind']=='regions':
        from state_ranges import apply as evaluate
        return evaluate(rule,x)
    if rule['kind']=='count':
        return rule['table'][sum(x)]
    s = score(rule['weights'],rule['absolute'],x)
    return rule['table'][2*context(x)+int(s<=rule['threshold'])]


def forms(n):
    # Замена всех знаков сразу задаёт ту же границу с обратным порядком сторон.
    for tail in product((1,-1),repeat=n-1):
        for absolute in (False,True):
            yield (1,)+tail,absolute


@dataclass(frozen=True)
class Candidate:
    weights: tuple
    absolute: bool
    low: int
    high: int
    table: tuple

    def count(self):
        return (self.high-self.low+1) << self.table.count(None)

    def positive(self,x):
        """Сколько заполнений таблицы и целых границ дадут «да» в этом случае."""
        i = 2*context(x)
        s = score(self.weights,self.absolute,x)
        left = max(0,min(s,self.high+1)-self.low)
        right = self.high-self.low+1-left
        free = self.table.count(None)
        def ways(value):
            if value is None:
                return 1 << (free-1)
            return int(value) << free
        return left*ways(self.table[i])+right*ways(self.table[i+1])

    def complete(self):
        return self.low==self.high and None not in self.table

    def rule(self):
        if not self.complete():
            raise ValueError('incomplete concept')
        return dict(kind='split',weights=list(self.weights),absolute=self.absolute,
                    threshold=self.low,table=list(self.table))


def boundaries(facts,weights,absolute,size):
    """Все целые границы с разными наблюдаемыми исходами хотя бы в одном контексте."""
    data = sorted((score(weights,absolute,x),context(x),y) for x,y in facts.items())
    # Для смежных наблюдавшихся уровней сохраняется весь промежуток порогов.
    for low,following in zip(data,data[1:]):
        if low[0]==following[0]:
            continue
        table = [None]*(2*size)
        for s,c,y in data:
            i = 2*c+int(s<=low[0])
            if table[i] is not None and table[i]!=y:
                break
            table[i] = y
        else:
            yield Candidate(weights,absolute,low[0],following[0]-1,tuple(table))


def coordinate(flags,operands,c):
    it = iter(operands)
    tail = iter(bool(c & (1<<j)) for j in range(sum(flags)))
    return tuple(next(tail) if flag else next(it) for flag in flags)


def probe(flags,model,value,c,used,*,avoid=(),mirror=False):
    """Из заданного значения выражения восстановить другой целочисленный пример."""
    w = model.weights
    values = (value,-value) if model.absolute else (value,)
    for positive in (True,False):
        for target in (values[::-1] if mirror else values):
            for t in range(1,len(used)+5):
                for pivot in range(len(w)):
                    a = [t+i for i in range(len(w))]
                    a[pivot] = 0
                    a[pivot] = w[pivot]*(target-sum(k*v for k,v in zip(w,a)))
                    if (positive and min(a)<0) or max(map(abs,a))>MAX_VALUE:
                        continue
                    q = coordinate(flags,a,c)
                    if q not in used and tuple(a) not in avoid:
                        return q
    return None


def questions(flags,cases,facts):
    """Сначала разделить пороги и заполнить пропуски, затем менять остальные входы."""
    n = 1<<sum(flags)
    # Сравниваем действие одного и двух слагаемых. Амплитуды определяются
    # оставшимися границами. Известной заранее шкалы и знаков у нас нет.
    count = flags.count(False)
    peak = 1+max(max(abs(m.low),abs(m.high)) for m in cases)
    if peak<=MAX_VALUE and len(cases)>1:
        for i in range(-1,count):
            x = [0]*count
            x[0] = -peak if i<0 else peak
            if i>0:
                x[i] = peak
            for c in range(n):
                yield coordinate(flags,x,c)
    for model in cases:
        for c in range(n):
            pair = model.table[2*c:2*c+2]
            if model.low<model.high and (None in pair or pair[0]!=pair[1]):
                yield probe(flags,model,(model.low+model.high)//2+1,c,facts)
            for i,v in enumerate(pair):
                if v is None:
                    yield probe(flags,model,model.low if i else model.high+1,c,facts)
    for model in cases:
        for value in (model.low,model.high+1):
            for c in range(n):
                yield probe(flags,model,value,c,facts)
    for model in cases:
        if not model.absolute:
            for c in range(n):
                yield probe(flags,model,-max(abs(model.low),abs(model.high))-1,c,facts)
    # Дополнительные продолжения отличают, например, модуль от знаковой разности.
    for a in product((1,3,0,-2),repeat=flags.count(False)):
        for c in range(n):
            yield coordinate(flags,a,c)


def separate(flags,cases,facts,prior):
    best,q,spent = None,None,0
    used = set(facts)
    counts = [m.count() for m in cases]
    total = sum(counts)
    for x in questions(flags,cases,facts):
        if x is None or x in used:
            continue
        used.add(x)
        answers = [m.positive(x) for m in cases]
        yes = sum(answers)
        spent += 1
        # Минимизируем число выживших вариантов в худшей ветви. Совпадающие
        # формулы не считаем независимыми голосами за истинность результата.
        cut = min(yes,total-yes)
        if cut:
            guided = any(0<v<k and (m.weights,m.absolute) in prior
                         for m,v,k in zip(cases,answers,counts))
            whole = sum(v in (0,k) for v,k in zip(answers,counts))
            rank = (cut,whole,guided,min(numbers(x))>=0)
            if best is None or rank>best:
                best,q = rank,x
            if cut*2==total and whole==len(cases):
                break
        if spent>=MAX_PROBES:
            break
    return q,spent


def controls(flags,model,facts):
    # Две ещё не виденные пары исходных величин по разные стороны границы.
    used = set(facts)
    avoid = {numbers(x) for x in facts}
    for c in range(1<<sum(flags)):
        a,b = model.table[2*c:2*c+2]
        if a==b:
            continue
        result = []
        for value in (model.low,model.high+1):
            x = probe(flags,model,value,c,used,avoid=avoid,mirror=bool(result))
            if x is None:
                return []
            result.append(x)
            used.add(x)
            avoid.add(numbers(x))
        return result
    return []


def alternatives(flags,facts,ops,models):
    """Проверить два отдельных расширения того же банка на тех же примерах."""
    n = flags.count(False)
    k = sum(flags)+1
    try:
        # Произвольная таблица поверх одного прежнего сравнения.
        old = Search((False,)*n,[r for r in ops if r.kind=='direction'])
        numeric = old.build(tuple(range(n)))
        other = any(consistent(s,facts) for s in numeric)
        # Новый разрез при прежних способах связывать условия.
        if k==1:
            tables = {2}
        else:
            logic = Search((True,)*k,[r for r in ops if r.kind=='table'])
            tables = {s.table for s in logic.build(tuple(range(k)))}
        # Можно передать в прежнее сочетание условие ≤ или его дополнение.
        tables.update({((t & 0x5555)<<1) | ((t & 0xaaaa)>>1) for t in tables})
        feature = any(all(y is None or bool(t & (1<<j))==y for j,y in enumerate(m.table))
                      for t in tables for m in models)
    except Exhausted:
        return None
    return dict(feature=feature,relation=other,joint=bool(models))


def consistent(check,facts):
    seen = {}
    for x,y in facts.items():
        k = context(x),check.apply(numbers(x))
        if seen.setdefault(k,y)!=y:
            return False
    return True


def fresh(flags,facts,rule):
    if rule['kind']=='composition':
        from state_search import controls as trials
        return trials(rule,facts)
    if rule['kind']=='regions':
        from state_ranges import controls as trials
        return trials(flags,rule,facts)
    if rule['kind']=='count':
        unseen = [x for x in bits(len(flags)) if x not in facts]
        checks = [next((x for x in unseen if apply(rule,x)==v),None) for v in (False,True)]
        return [] if None in checks else checks
    k = rule['threshold']
    model = Candidate(tuple(rule['weights']),rule['absolute'],k,k,tuple(rule['table']))
    return controls(flags,model,facts)


def counting(flags,facts):
    """Гипотеза об обмене ролей. Исход определяется количеством выполненных условий."""
    n = len(flags)
    table = [None]*(n+1)
    first = {}
    unseen = list(x for x in bits(n) if x not in facts)
    for x,y in facts.items():
        j = sum(x)
        if table[j] is not None and table[j]!=y:
            return dict(stage='outside',witness=[first[j],x])
        table[j] = y
        first[j] = x
    for j in range(n+1):
        if table[j] is None:
            return dict(stage='distinguish',question=next(x for x in unseen if sum(x)==j))
    rule = dict(kind='count',table=table)
    pair = fresh(flags,facts,rule)
    if not pair:
        return dict(stage='no_test',rule=rule)
    return dict(stage='test',rule=rule,checks=pair)


def find(flags,facts,ops=(),prior=()):
    """Только наблюдения. Возвращает задание для проверки, без разрешения применения."""
    if len(facts)>MAX_ROWS:
        return dict(stage='budget')
    if len(set(facts.values()))<2:
        return dict(stage='contrast')
    n = flags.count(False)
    if n==0 and 3<=len(flags)<=6:
        return counting(flags,facts)
    if not 2<=n<=4 or sum(flags)>3:
        return dict(stage='scope')
    first = {}
    pair = None
    for x,y in facts.items():
        old = first.setdefault(context(x),x)
        if facts[old]!=y:
            pair = [old,x]
            break
    if not pair:
        # Изменить только числа, оставив наблюдавшиеся условия неизменными.
        for x,y in facts.items():
            for z,t in facts.items():
                if y!=t:
                    q = coordinate(flags,numbers(z),context(x))
                    if q not in facts:
                        return dict(stage='contrast',question=q)
        return dict(stage='contrast')
    variants = [m for w,a in forms(n) for m in boundaries(facts,w,a,1<<sum(flags))]
    info = dict(variants=len(variants),witness=pair)
    if not variants:
        return dict(info,stage='outside')
    if len(variants)>1 or not variants[0].complete():
        q,spent = separate(flags,variants,facts,prior)
        choices = sorted({(m.weights,m.absolute) for m in variants})
        return dict(info,stage='distinguish' if q else 'no_test',question=q,probes=spent,
                    features=[dict(weights=list(w),absolute=a) for w,a in choices])
    m, = variants
    tests = controls(flags,m,facts)
    comparison = alternatives(flags,facts,ops,variants)
    return dict(info,stage='test' if tests else 'no_test',rule=m.rule(),checks=tests,
                extensions=comparison)
