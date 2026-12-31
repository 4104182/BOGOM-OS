# SPDX-License-Identifier: AGPL-3.0-only
"""Выделение операций по продолжениям и поиск составного правила без имён и меток цели."""
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations, permutations, product

from analogy_rules import Rule, assignments, learn

LIMIT = 80000
MAX_INPUTS = 6


def bits(n):
    for k in range(1 << n):
        yield tuple(bool(k & (1 << i)) for i in range(n))


def arity(rule):
    return len(rule.values).bit_length()-1 if rule.kind=='table' else len(rule.values)


def essential(table, i):
    return any(y!=table[k ^ (1<<i)] for k,y in enumerate(table))


def split(table, group):
    """Два набора равносильны, если ответы совпадают при КАЖДОМ продолжении.

    Для двоичного промежуточного результата нужны ровно два класса. Класс
    нулевого набора называем False. Это соглашение, а не физическая метка.
    """
    n = len(table).bit_length()-1
    rest = tuple(i for i in range(n) if i not in group)

    def indices(fields):
        return [sum(1<<j for j,on in zip(fields,x) if on) for x in bits(len(fields))]

    tail = indices(rest)
    contexts = []
    part = []
    for prefix in indices(group):
        row = tuple(table[prefix | t] for t in tail)
        if row not in contexts:
            if len(contexts)==2:
                return None
            contexts.append(row)
        part.append(contexts.index(row)==1)
    if len(contexts)!=2:
        return None
    outer = tuple(v for pair in zip(*contexts) for v in pair)
    return tuple(part),outer


@lru_cache(maxsize=512)
def fragments(table):
    """Для каждой операции оставляем один воспроизводимый путь выделения."""
    found = {}

    def visit(values,path):
        n = len(values).bit_length()-1
        if n<2 or values in found:
            return
        found[values] = path
        used = tuple(i for i in range(n) if essential(values,i))
        if len(used)<n:
            reduced = tuple(values[sum(1<<i for i,on in zip(used,x) if on)]
                            for x in bits(len(used)))
            visit(reduced,path+(('select',used),))
            return
        for size in range(2,n):
            for group in combinations(range(n),size):
                result = split(values,group)
                if result:
                    visit(result[0],path+(('part',group),))
                    visit(result[1],path+(('outer',group),))

    visit(table,())
    return tuple((Rule('table',t),path) for t,path in found.items()
                 if 4<=len(t)<=16 and len(set(t))>1 and
                 (not path or all(essential(t,i) for i in range(len(t).bit_length()-1))))


@lru_cache(maxsize=512)
def variants(rule):
    """Разные назначения ролей. Симметричные перестановки не дают новых голосов."""
    outcomes = {}
    for p in permutations(range(arity(rule))):
        r = rule.remap(tuple((i,) for i in p))
        outcomes.setdefault(r,p)
    return tuple(sorted(outcomes.items(),key=lambda x:x[0].values))


def extract(mode,n,facts,*,parts=True):
    """Оператор, путь разбора и перестановка исходных ролей в канонический порядок."""
    if mode=='bits':
        if not 2<=n<=MAX_INPUTS or len(facts)!=1<<n:
            return
        table = tuple(facts[x] for x in bits(n))
        for rule,path in fragments(table):
            if parts or not path:
                key,p = variants(rule)[0]
                yield key,path,p
    elif parts and mode.startswith('mixed/'):
        # В каждой наблюдавшейся числовой обстановке нужен полный перебор
        # условий. Незаполненные места собственными прогнозами не заполняем.
        group = tuple(i for i,v in enumerate(next(iter(facts))) if type(v) is bool)
        if len(group)<2:
            return
        rest = tuple(i for i in range(n) if i not in group)
        cases = {}
        for x,y in facts.items():
            context = tuple(x[i] for i in rest)
            cases.setdefault(context,{})[tuple(x[i] for i in group)] = y
        if len(cases)<2 or any(len(row)!=1<<len(group) for row in cases.values()):
            return
        profiles = {}
        table = []
        for pattern in bits(len(group)):
            row = tuple(cases[c][pattern] for c in sorted(cases))
            profiles.setdefault(row,len(profiles))
            table.append(profiles[row]==1)
        if len(profiles)==2:
            for rule,path in fragments(tuple(table)):
                key,p = variants(rule)[0]
                yield key,(('part',group),)+path,p
    elif mode=='numbers' and 2<=n<=4:
        rules = learn(mode,n,facts)
        if rules:
            # На новом материале допустимость равенства проверяется заново.
            key,p = variants(Rule('direction',rules[0].values))[0]
            yield key,(),p


@dataclass(frozen=True)
class Plan:
    rule: Rule
    origin: Rule
    children: tuple
    fields: tuple
    depth: int
    cost: int


def partitions(indices,k):
    """Неупорядоченные разбиения. Порядок задаётся позднее самой операцией."""
    if k==1:
        yield (indices,)
        return
    for size in range(len(indices)-k+1):
        for more in combinations(indices[1:],size):
            first = (indices[0],)+more
            remain = tuple(i for i in indices if i not in first)
            for groups in partitions(remain,k-1):
                yield (first,)+groups


def combine(table,values,universe):
    """Таблица всего поддерева на всех формальных наборах ответов его листьев."""
    result = 0
    for index,y in enumerate(table):
        if y:
            mask = universe
            for i,v in enumerate(values):
                mask &= v if index & (1<<i) else universe ^ v
            result |= mask
    return result


@dataclass(frozen=True)
class Signature:
    # Первый индекс каждой числовой группы представляет результат сравнения.
    # Не склеиваем разные сравнения из-за совпадения на видимых примерах.
    checks: tuple
    table: int

    def apply(self,x):
        k = sum(1<<i for i,v in enumerate(x) if type(v) is bool and v)
        for indices,kind,weights in self.checks:
            delta = sum(x[i]*w for i,w in zip(indices,weights))
            if delta>0 or (kind=='ge' and delta==0):
                k |= 1<<indices[0]
        return bool(self.table & (1<<k))


class Exhausted(Exception):
    pass


class Search:
    """Конечный поиск. Переиспользуются отношения, каждый вход задачи читается один раз."""
    def __init__(self,flags,operations,limit=LIMIT):
        if not 2<=len(flags)<=MAX_INPUTS or not all(type(v) is bool for v in flags):
            raise ValueError('invalid input kinds')
        self.flags = flags
        self.limit = limit
        self.spent = 0
        self.universe = (1 << (1<<len(flags)))-1
        self.columns = [sum(1<<k for k,x in enumerate(bits(len(flags))) if x[i])
                        for i in range(len(flags))]
        self.logic = {}
        self.directions = []
        # Прежняя задача могла иметь лишнее поле. Её целиком по-прежнему
        # можно сопоставить с другой. Вложение не должно скрывать пропуск входа.
        self.direct_only = set()
        for op in sorted(set(operations),key=lambda r:(r.kind,r.values)):
            if op.kind=='table':
                if not all(essential(op.values,i) for i in range(arity(op))):
                    self.direct_only.add(op)
                for rule,_ in variants(op):
                    self.logic.setdefault(arity(op),[]).append((rule,op))
            else:
                self.directions.append(op)
        self.memo = {}

    def charge(self):
        if self.spent>=self.limit:
            raise Exhausted
        self.spent += 1

    def build(self,indices):
        if indices in self.memo:
            return self.memo[indices]
        pool = {}
        self.memo[indices] = pool
        n = len(indices)
        column = self.columns[indices[0]]
        if n==1 and self.flags[indices[0]]:
            pool[Signature((),column)] = Plan(None,None,(),indices,0,0)
        if 2<=n<=4 and not any(self.flags[i] for i in indices):
            for op in self.directions:
                if arity(op)>n or (0 in op.values and n!=len(self.flags)):
                    continue
                weights = sorted({op.remap(g).values for g in assignments(op,n,False)})
                for w in weights:
                    for kind in ('gt','ge'):
                        self.charge()
                        sig = Signature(((indices,kind,w),),column)
                        pool.setdefault(sig,Plan(Rule(kind,w),op,(),indices,1,1))
        for count,operations in self.logic.items():
            if count>n:
                continue
            for groups in partitions(indices,count):
                parts = [self.build(g) for g in groups]
                if not all(parts):
                    continue
                for entries in product(*(part.items() for part in parts)):
                    signatures,children = zip(*entries)
                    checks = tuple(sorted(c for s in signatures for c in s.checks))
                    depth = 1+max(child.depth for child in children)
                    cost = 1+sum(child.cost for child in children)
                    tables = [s.table for s in signatures]
                    for rule,op in operations:
                        if op in self.direct_only and not (count==n==len(self.flags) and all(self.flags)):
                            continue
                        self.charge()
                        sig = Signature(checks,combine(rule.values,tables,self.universe))
                        prior = pool.get(sig)
                        if prior is None or (cost,depth)<(prior.cost,prior.depth):
                            pool[sig] = Plan(rule,op,children,indices,depth,cost)
        return pool


def choose_question(flags,facts,options,x=None):
    """Сбалансированное разделение версий. Значение ответа здесь неизвестно."""
    axes = [(False,True) if flag else (1,2,3,4) for flag in flags]
    best,question = -1,None
    for q in product(*axes):
        if q in facts:
            continue
        yes = sum(s.apply(q) for s in options)
        split_count = min(yes,len(options)-yes)
        if split_count>best or (split_count==best and question==x):
            best,question = split_count,q
        if 2*best>=len(options)-1 and question!=x:
            break
    if best<=0 and x is not None and len({s.apply(x) for s in options})>1:
        return x
    return question if best>0 or len(options)==1 else None


def solve(flags,facts,operations,x=None,*,limit=LIMIT,ask=True):
    """Дедупликация по целым функциям. Достаточность класса предпослана, не доказана."""
    if x in facts:
        return dict(status='observed',prediction=facts[x],spent=0)
    if len(set(facts.values()))<2:
        return dict(status='need_contrast',prediction=None,spent=0)
    search = Search(flags,operations,limit)
    try:
        all_plans = search.build(tuple(range(len(flags))))
    except Exhausted:
        return dict(status='budget',prediction=None,spent=search.spent)
    options = {s:p for s,p in all_plans.items() if all(s.apply(k)==v for k,v in facts.items())}
    outputs = {s.apply(x) for s in options} if x is not None else set()
    value = next(iter(outputs)) if len(outputs)==1 else None
    if not all_plans:
        status = 'no_source'
    elif not options:
        status = 'rejected'
    elif x is None:
        status = 'mapped' if len(options)==1 else 'ambiguous'
    else:
        status = 'hypothesis' if value is not None else 'ambiguous'
    question = choose_question(flags,facts,options,x) if ask and options and (
        x is None or status=='ambiguous') else None
    return dict(status=status,prediction=value,question=question,options=options,
                spent=search.spent,total=len(all_plans))
