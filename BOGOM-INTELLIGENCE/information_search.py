# SPDX-License-Identifier: AGPL-3.0-only
"""Какие исходы надо различить и какой опыт соберёт недостающие сведения.

Каждый опыт начинает с той же исходной ситуации на копии. Операции меняют
доступ к наблюдению, цель всегда относится к исходному состоянию.
"""
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations


@dataclass(frozen=True)
class Channel:
    name: str
    root: str
    intervals: tuple   # замкнутые границы в целых делениях для каждого состояния
    cost: int = 1
    available: bool = True


@dataclass(frozen=True)
class Step:
    name: str
    destinations: tuple
    cost: int = 1
    available: bool = True


@dataclass(frozen=True)
class Model:
    goal: str
    answers: tuple
    channels: tuple
    steps: tuple = ()
    depth: int = 0
    loss: tuple = ()   # если задана, доля потери в десятитысячных

    def __post_init__(self):
        if not (label(self.goal) and type(self.answers) is tuple and 1<=len(self.answers)<=64
                and all(v is None or type(v) is bool for v in self.answers)
                and type(self.depth) is int and 0<=self.depth<=12
                and type(self.channels) is tuple and len(self.channels)<=64
                and type(self.steps) is tuple and len(self.steps)<=48
                and type(self.loss) is tuple):
            raise ValueError('invalid information model')
        n = len(self.answers)
        if self.loss and (len(self.loss)!=n or
                          any(type(x) is not int or not 0<=x<=10000 for x in self.loss)):
            raise ValueError('invalid loss')
        for group,kind in ((self.channels,Channel),(self.steps,Step)):
            seen = set()
            for item in group:
                if (type(item) is not kind or not label(item.name) or item.name in seen
                        or type(item.cost) is not int or not 1<=item.cost<=10000
                        or type(item.available) is not bool):
                    raise ValueError('invalid operation')
                seen.add(item.name)
        for s in self.steps:
            if (type(s.destinations) is not tuple or len(s.destinations)!=n or
                    any(type(i) is not int or not 0<=i<n for i in s.destinations)):
                raise ValueError('invalid transition')
        for c in self.channels:
            if (not label(c.root) or type(c.intervals) is not tuple or len(c.intervals)!=n
                    or any(type(p) is not tuple or len(p)!=2 or not all(integer(x) for x in p)
                           or p[0]>p[1] for p in c.intervals)):
                raise ValueError('invalid calibration')


def label(x):
    return type(x) is str and 0<len(x)<=160 and x.strip()==x


def integer(x):
    return type(x) is int and abs(x)<=10**15


class SearchLimit(Exception):
    pass


def programs(model, optional=False, blocked=()):
    """Обратный поиск. Одинаковые отклики на ВСЕХ состояниях взаимозаменяемы
    при добавлении любого начала. Сохраняем более короткие пути до их расширения.
    """
    best = {}
    layer = {}
    for c in model.channels:
        if c.root in blocked or not (c.available or optional):
            continue
        plan = (c.cost, (), c.name, c.root)
        layer[c.intervals] = min(plan,layer.get(c.intervals,plan))
    work = 0
    for level in range(model.depth+1):
        more = {}
        for profile,plan in sorted(layer.items(),key=lambda entry:entry[1]):
            if profile in best and best[profile]<=plan:
                continue
            best[profile] = plan
            if len(best)>1024:
                raise SearchLimit
            if level==model.depth:
                continue
            cost,path,name,root = plan
            for op in model.steps:
                if not op.available and not optional:
                    continue
                work += len(profile)
                if work>1000000:
                    raise SearchLimit
                pred = tuple(profile[j] for j in op.destinations)
                new = (cost+op.cost,(op.name,)+path,name,root)
                if pred not in more or new<more[pred]:
                    more[pred] = new
        layer = more
        if not layer:
            break
    return sorted((plan,profile) for profile,plan in best.items())


def describe(plan):
    cost,path,name,root = plan
    return dict(steps=list(path),channel=name,root=root,cost=cost)


def separate(p,a,b):
    return p[a][1]<p[b][0] or p[b][1]<p[a][0]


def branches(profile):
    # Любое множество совместимых состояний вложено в множество на левом
    # конце одного из интервалов. Касание границ сохраняет обе версии.
    masks = set()
    for x in {lo for lo,_ in profile}:
        masks.add(sum(1<<j for j,(lo,hi) in enumerate(profile) if lo<=x<=hi))
    return tuple(m for m in sorted(masks) if not any(m!=k and k&m==m for k in masks))


def select(bank,pairs,mask):
    """Минимальная худшая цена снятия всех доступных различий по цели.
    Неустранимые пары сохраняются, даже когда другие пары разделимы.
    """
    # Одинаковое разбиение за меньшую цену уже стоит раньше.
    distinct = {}
    for plan,profile in bank:
        distinct.setdefault(branches(profile),(plan,profile))
    tests = tuple(distinct.items())
    # Если у каждого случая есть точный двойник с другим ответом, уточнение
    # номера такой пары не даст ответа даже при самой удачной ветви.
    signatures = {i:tuple(p[i] for _,p in bank) for i in {x for pair in pairs for x in pair}}
    blind = {k for i,j in pairs if signatures[i]==signatures[j] for k in (i,j)}
    todo = tuple((1<<i)|(1<<j) for i,j in pairs if (i not in blind or j not in blind)
                 and any(separate(p,i,j) for _,p in distinct.values()))
    work = 0

    @lru_cache(maxsize=16384)
    def visit(active):
        nonlocal work
        work += len(todo)
        if work>2000000:
            raise SearchLimit
        if not any(active&pair==pair for pair in todo):
            return 0,None
        best = None
        for masks,option in tests:
            price = option[0][0]
            if best and price>=best[0]:
                continue
            work += len(masks)
            if work>2000000:
                raise SearchLimit
            children = {active&m for m in masks}
            if active in children:
                continue
            worst = price+max(visit(child)[0] for child in children if child)
            if best is None or worst<best[0]:
                best = worst,option
        return best
    return visit(mask)


def plan(model, *, remaining=None, budget=10000, blocked=()):
    """Чистая функция. Нет доступа к конкретному скрытому состоянию или датчику."""
    n = len(model.answers)
    if (type(budget) is not int or not 0<=budget<=10**7 or type(blocked) is not tuple
            or not all(label(s) for s in blocked)):
        raise ValueError('invalid budget or exclusions')
    ids = list(range(n)) if remaining is None else list(remaining)
    if any(type(j) is not int or not 0<=j<n for j in ids) or sorted(set(ids))!=ids:
        raise ValueError('invalid hypotheses')
    report = dict(goal=model.goal,remaining=ids,answer=None,executable=False)
    if not ids:
        return dict(report,status='incompatible')
    if model.loss:
        report['hidden_loss_bound'] = max(model.loss[j] for j in ids)
    pairs = [(i,j) for i,j in combinations(ids,2) if model.answers[i]!=model.answers[j]]
    if not pairs:
        answer = model.answers[ids[0]]
        return dict(report,status='resolved' if answer is not None else 'missing_example',answer=answer)
    report['witness'] = list(pairs[0])
    try:
        bank = programs(model,blocked=blocked)
        worst,option = select(bank,pairs,sum(1<<j for j in ids))
        report['worst'] = worst
        if option:
            candidate,profile = option
            # Иногда дешевле сначала узнать, какая из двух проверок понадобится.
            pair = next(((i,j) for i,j in pairs if separate(profile,i,j)),None)
            if pair:
                report['witness'] = list(pair)
            report.update(program=describe(candidate),
                          forecast=[list(profile[i]) for i in ids])
            return dict(report,status='ask' if worst<=budget else 'budget')
        hard = [(i,j) for i,j in pairs if not any(separate(p,i,j) for _,p in bank)]
        report['witness'] = list(hard[0])
        # Новое оборудование, если оно описано, можно только предложить.
        if any(not x.available for x in model.channels+model.steps):
            for candidate,profile in programs(model,optional=True,blocked=blocked):
                pair = next(((i,j) for i,j in hard if separate(profile,i,j)),None)
                if pair:
                    report.update(witness=list(pair),proposal=describe(candidate),
                                  predicted=[list(profile[i]) for i in pair])
                    break
        return dict(report,status='indistinguishable')
    except SearchLimit:
        return dict(report,status='search_limit')
