# SPDX-License-Identifier: AGPL-3.0-only
"""Учимся отличать промежуточные состояния по наблюдениям за целым выражением."""
from collections import deque
from itertools import combinations
import re

MAX_STATES = 6
MAX_LEAVES = 31
MAX_FACTS = 1024
TOKEN = re.compile(r'[\w][\w-]{0,23}')


def parse(text):
    """Только имена и полностью расставленные скобки. Никакого исполнения строк."""
    if not isinstance(text,str) or not 1<=len(text)<=4096:
        raise ValueError('invalid expression')
    stream = iter(text.replace('(',' ( ').replace(')',' ) ').split())
    def word(s):
        if not TOKEN.fullmatch(s):
            raise ValueError('invalid expression')
        return s

    def part(depth):
        if depth>MAX_LEAVES:
            raise ValueError('expression too long')
        token = next(stream,'')
        if token!='(':
            return word(token)
        left = part(depth+1)
        op = word(next(stream,''))
        right = part(depth+1)
        if next(stream,None)!=')':
            raise ValueError('invalid expression')
        return op,left,right

    tree = part(1)
    if next(stream,None) is not None or length(tree)>MAX_LEAVES:
        raise ValueError('invalid expression')
    return tree


def show(t):
    if t is None:
        return '□'
    if isinstance(t,str):
        return t
    return '('+show(t[1])+' '+t[0]+' '+show(t[2])+')'


def length(t):
    return length(t[1])+length(t[2]) if isinstance(t,tuple) else int(t is not None)


def replace(t,part):
    if isinstance(t,tuple):
        return t[0],replace(t[1],part),replace(t[2],part)
    return part if t is None else t


def state(rule,t):
    if isinstance(t,str):
        return rule['leaves'][t]
    return rule['join'][t[0]][state(rule,t[1])][state(rule,t[2])]


def apply(rule,x):
    tree = parse(x[0])
    if length(tree)>rule['horizon']:
        return None
    try:
        return rule['answers'][state(rule,tree)]
    except KeyError:
        return None


def substitutions(rule,seen):
    """Если продолжение сохраняет состояние, проверить замену в другой операции."""
    examples = rule['examples']
    if len(examples)<=2:
        return
    representatives = list(map(parse,examples))
    for k in sorted(range(len(examples)),key=lambda i:-length(representatives[i])):
        a = representatives[k]
        for j in sorted(range(len(examples)),key=lambda i:i!=k):
            b = representatives[j]
            if 2*length(a)+length(b)>rule['horizon']:
                continue
            for op,table in sorted(rule['join'].items()):
                for u,v in dict.fromkeys(((j,k),(k,j))):
                    if table[u][v]!=k:
                        continue
                    alias = (op,representatives[u],representatives[v])
                    for other in sorted(rule['join'],key=lambda name:(name==op,name)):
                        for t in ((other,alias,a),(other,a,alias)):
                            if t not in seen:
                                yield t


def returns(rule,seen):
    """Два применения с тем же соседом должны вернуть исходное состояние."""
    reps = list(map(parse,rule['examples']))
    if len(reps)<=2:
        return
    for op,table in sorted(rule['join'].items()):
        for i,a in enumerate(reps):
            for j,b in enumerate(reps):
                middle = (op,a,b)
                k = table[i][j]
                if middle==reps[k]:
                    continue
                for t,start,end in (((op,middle,b),i,table[k][j]),((op,a,middle),j,table[i][k])):
                    if start==end and start!=k and length(t)<=rule['horizon'] and t not in seen:
                        yield t


def controls(rule,facts):
    """Новые конструкции. По возможности охватить каждое состояние и обе метки."""
    horizon = rule['horizon']
    pools = [{} for _ in range(horizon+1)]
    for leaf,k in rule['leaves'].items():
        pools[1].setdefault(k,[]).append(leaf)
    cases = {}
    seen = {parse(x[0]) for x in facts}
    for size in range(2,horizon+1):
        for i in dict.fromkeys((size//2,1,size-1)):
            for op,table in sorted(rule['join'].items()):
                for p,left in sorted(pools[i].items()):
                    for q,right in sorted(pools[size-i].items()):
                        k = table[p][q]
                        bucket = pools[size].setdefault(k,[])
                        for j in range(min(2,max(len(left),len(right)))):
                            expr = (op,left[j%len(left)],right[j%len(right)])
                            if len(bucket)<8:
                                bucket.append(expr)
                            if expr not in seen:
                                cases.setdefault(k,[]).append(expr)
    if len({rule['answers'][k] for k in cases})<2:
        return []
    chosen,used_ops,shapes = [],set(),set()

    def select(k):
        def rank(expr):
            return (length(expr)==horizon,expr[0] not in used_ops,
                    (length(expr[1]),length(expr[2])) not in shapes,length(expr))
        take = max(cases[k],key=rank)
        used_ops.add(take[0])
        shapes.add((length(take[1]),length(take[2])))
        chosen.append(take)
        cases[k].remove(take)

    # Приоритет длинным проверкам, затем разным операциям и группировкам.
    for k in sorted(cases):
        select(k)
    while len(chosen)<4:
        available = [k for k in sorted(cases) if cases[k]]
        if not available:
            return []
        k = max(available,key=lambda a:len(cases[a]))
        select(k)
    if max(map(length,chosen))<horizon:
        return []
    extra = []
    for t in substitutions(rule,seen.union(chosen)):
        if t not in extra:
            extra.append(t)
        # Два положения заменяемой части и две стороны продолжения на операцию.
        if len(extra)>=min(8,4*len(rule['join'])):
            break
    cycles = []
    for t in returns(rule,seen.union(chosen,extra)):
        if t not in cycles:
            cycles.append(t)
        if len(cycles)>=min(4,2*len(rule['join'])):
            break
    return [(show(t),) for t in cycles+extra+chosen]


class Pause(Exception):
    """Следующий ещё не полученный ответ, либо конкретное ограничение."""


class Study:
    def __init__(self,facts,observe=None):
        self.labels = {parse(x[0]):y for x,y in facts.items()}
        self.observe = observe
        self.leaves = set()
        self.ops = set()
        self.contexts = [None]
        self.changes = []
        self.sizes = []
        self.representatives = []
        self.proof = []
        self.initial = None
        self.cost = 0

    def scan(self,t):
        if isinstance(t,str):
            self.leaves.add(t)
        else:
            self.ops.add(t[0])
            self.scan(t[1])
            self.scan(t[2])

    def read(self,t):
        if t not in self.labels:
            if length(t)>MAX_LEAVES:
                raise Pause('length')
            if len(self.labels)>=MAX_FACTS:
                raise Pause('budget')
            if self.observe is None:
                raise Pause('distinguish',(show(t),))
            y = self.observe(show(t))
            if type(y) is not bool:
                raise Pause('unavailable')
            self.labels[t] = y
        return self.labels[t]

    def build(self):
        # Начальный ключ состоит ровно из ответа. При опровержении добавляется
        # контекст, в котором два считавшихся взаимозаменяемыми фрагмента расходятся.
        indices,representatives,profiles = {},[],[]
        self.representatives = representatives
        agenda = deque()
        links = {}

        def classify(t):
            profile = tuple(self.read(replace(c,t)) for c in self.contexts)
            if profile not in indices:
                i = len(indices)
                indices[profile] = i
                representatives.append(t)
                profiles.append(profile)
                for j,u in enumerate(profiles[:-1]):
                    d = next(k for k,v in enumerate(u) if v!=profile[k])
                    c = self.contexts[d]
                    self.proof.append([j,i,show(replace(c,representatives[j])),show(replace(c,t))])
                if i>=MAX_STATES:
                    self.sizes.append(i+1)
                    raise Pause('state_limit')
                for j in range(i+1):
                    for op in sorted(self.ops):
                        agenda.append((op,i,j))
                        if i!=j:
                            agenda.append((op,j,i))
            return indices[profile]

        self.proof = []
        leaves = {a:classify(a) for a in sorted(self.leaves)}
        while agenda:
            op,i,j = agenda.popleft()
            links[op,i,j] = classify((op,representatives[i],representatives[j]))
        ids = range(len(indices))
        join = {op:[[links[op,i,j] for j in ids] for i in ids] for op in sorted(self.ops)}
        self.sizes.append(len(ids))
        return dict(kind='composition',leaves=leaves,join=join,
                    answers=[row[0] for row in profiles],
                    examples=[show(t) for t in representatives]),representatives

    def refine(self,failed,rule,reps):
        """Сжимаем части до представителей. Ищем одно наблюдаемое место потери."""
        chain = []
        def visit(t,path):
            if isinstance(t,str):
                k = rule['leaves'][t]
                value = t
            else:
                op,a,b = t
                i = visit(a,replace(path,(op,None,b)))
                j = visit(b,replace(path,(op,reps[i],None)))
                k = rule['join'][op][i][j]
                value = (op,reps[i],reps[j])
            if value!=reps[k]:
                chain.append((path,value,reps[k]))
            return k

        visit(failed,None)
        lo,hi = 0,len(chain)
        original = self.read(failed)
        while hi-lo>1:
            mid = (lo+hi)//2
            c,a,_ = chain[mid]
            if self.read(replace(c,a))==original:
                lo = mid
            else:
                hi = mid
        c,a,b = chain[lo]
        first,second = replace(c,a),replace(c,b)
        if (self.read(first)==self.read(second) or self.read(a)!=self.read(b)
                or c in self.contexts):
            raise ValueError('invalid state witness')
        self.changes.append(dict(parts=[show(a),show(b)],context=show(c),
                                 wholes=[show(first),show(second)],before=self.read(a),
                                 after=[self.read(first),self.read(second)]))
        self.contexts.append(c)

    def report(self,stage,**extra):
        return dict(stage=stage,method='composition',sizes=self.sizes,
                    representatives=[show(t) for t in self.representatives],
                    distinctions=self.changes,pairs=self.proof,initial=self.initial,
                    comparisons=self.cost,**extra)

    def search(self):
        if len(self.labels)>MAX_FACTS:
            return self.report('budget')
        for t in self.labels:
            self.scan(t)
        if len(self.leaves)>6 or len(self.ops)>3:
            return self.report('scope')
        if not self.ops or len(set(self.labels.values()))<2:
            return self.report('contrast')
        try:
            while True:
                rule,reps = self.build()
                if self.initial is None:
                    self.initial = rule
                # Включаем и все ответы, купленные для построения предыдущих версий.
                for t,y in tuple(self.labels.items()):
                    self.cost += 1
                    if rule['answers'][state(rule,t)]!=y:
                        # Новая короткая проба не должна задним числом изменить
                        # уже выбранную развилку при воспроизведении из памяти.
                        self.refine(t,rule,reps)
                        break
                else:
                    break
        except Pause as p:
            return self.report(p.args[0],question=p.args[1] if len(p.args)>1 else None)
        rule['horizon'] = min(MAX_LEAVES,max(6,2*max(map(length,self.labels))))
        checks = controls(rule,[(show(t),) for t in self.labels])
        return self.report('test' if checks else 'no_test',rule=rule,checks=checks)


def find(facts,ids):
    report = Study(facts).search()
    # Номера первичных фактов позволяют после перезапуска проверить обе подстановки.
    for change in report['distinctions']:
        change['events'] = [ids[x,] for x in change['parts']+change['wholes']]
    for pair in report['pairs']:
        pair[2:] = [ids[x,] for x in pair[2:]]
    return report


def logical_tables(rule):
    """Передаём обычной аналогии только операции с однозначным двоичным результатом."""
    outputs = rule['answers']
    for name,table in rule['join'].items():
        grouped = {}
        for i,row in enumerate(table):
            for j,k in enumerate(row):
                grouped.setdefault((outputs[i],outputs[j]),set()).add(outputs[k])
        if len(grouped)==4 and all(len(ys)==1 for ys in grouped.values()):
            yield name,{pair:next(iter(ys)) for pair,ys in grouped.items()}
