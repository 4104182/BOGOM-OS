# SPDX-License-Identifier: AGPL-3.0-only
"""Выбор наблюдения до поручения. Сопоставляются прогнозы, без голосования архивов."""
from itertools import product

from inner_memory import hold
from inner_model import mismatch, simulate
from inner_practice import Practice, commit, prepare, price
from inner_skills import Index
from semantic_memory import digest, encode

VERSION = 'world-study/1'
LIMIT = 8


def candidates(api,episode,current,samples,examples):
    """Только гипотезы о том, что проверить. Числа другого тела не становятся фактами."""
    if examples is not None and (type(examples) not in (tuple,list) or len(examples)>LIMIT or
            not all(type(x) is str and x for x in examples) or len(set(examples))!=len(examples)):
        raise ValueError('invalid study examples')
    model = current['model']
    result = [(episode,model)]
    with api.memory.transaction() as db:
        index = Index(api.memory,db)
        ids = examples
        if ids is None:
            ids = [row[0] for row in db.execute(
                'SELECT episode FROM meanings WHERE kind=? ORDER BY id DESC LIMIT ?',
                ('inner_result',4*LIMIT))]
        seen = {digest(model)}
        for token in ids:
            if token==episode:
                continue
            if not index.basis(token):
                if examples is not None:
                    return None
                continue
            item = index.get(token)
            old = item.active('inner_result')[0].data
            if old['status']!='model':
                if examples is not None:
                    return None
                continue
            other = old['model']
            marker = digest(other)
            if marker in seen:
                continue
            seen.add(marker)
            if (set(other['actions'])!=set(model['actions'])
                    or old.get('groups',{})!=current.get('groups',{})
                    or mismatch(other,samples) is not None):
                continue
            result.append((token,other))
            if len(result)==LIMIT+1:
                break
    return result


def signatures(models,horizon):
    """Имена состояний не сравнимы. Сравниваем только наблюдаемые кадры."""
    actions = models[0][1]['actions']
    rows = {}
    seen = set()
    for token,model in models:
        states = {():0}
        table = {}
        frames = [encode(y) for y in model['frames']]
        for depth in range(1,horizon+1):
            for word in product(actions,repeat=depth):
                states[word] = model['edges'][states[word[:-1]]][word[-1]]
                table[word] = frames[states[word]]
        vector = tuple(table.values())
        if vector not in seen:
            rows[token] = table
            seen.add(vector)
    return rows


def partition(rows,word):
    groups = {}
    for token,table in rows.items():
        key = tuple(table[word[:i]] for i in range(1,len(word)+1))
        groups.setdefault(key,[]).append(token)
    return list(groups.values())


def decide(models,known,horizon,budget):
    """Сколько спорных прогнозов останется в худшей ветви из известных версий."""
    rows = signatures(models,horizon)
    if len(rows)<2:
        return hold('no_alternative')
    table = next(iter(rows.values()))
    disputed = [w for w in table if w not in known and len(w)==horizon
                and len({y[w] for y in rows.values()})>1]
    if not disputed:
        return hold('no_dispute')
    # Вопрос короче горизонта. Ответы экзамена не являются его префиксами.
    # Разбиения с одинаковыми ветвями дают одну и ту же цену незнания.
    best = None
    least = None
    considered = set()
    for word in table:
        if len(word)>=horizon or word in known:
            continue
        branches = partition(rows,word)
        key = tuple(map(tuple,branches))
        if len(branches)==1 or key in considered:
            continue
        considered.add(key)
        remaining = [sum(len({rows[k][w] for k in group})>1 for w in disputed)
                     for group in branches]
        gain = len(disputed)-max(remaining)
        if not gain:
            continue
        cost = price(word)
        least = cost if least is None else min(least,cost)
        rank = (-gain,cost,max(map(len,branches)),word)
        if cost<=budget and (best is None or rank<best[0]):
            best = rank,word,branches,remaining
    if best is None:
        if least is not None:
            return hold('budget',needed=least)
        return hold('no_separator',disputed=len(disputed))
    rank,word,groups,left = best
    return proposal(models,rows,known,horizon,disputed,word,groups,left)


def proposal(models,rows,known,horizon,disputed,word,groups,left):
    """Фиксация конкретной ближайшей пробы и отложенных прогнозов до чтения."""
    table = next(iter(rows.values()))
    by_id = dict(models)
    branches = [dict(sources=g,remaining=count,
                     frames=[y for _,y in simulate(by_id[g[0]],word)])
                for g,count in zip(groups,left)]
    # До пробы фиксируем и спорные примеры, и контроль прежних прогнозов.
    # Оплаченные при последующем уточнении попадут в исключения, без замены.
    contested = set(disputed)
    controls = [w for w in table if len(w)==horizon and w not in known and w not in contested]
    challenges = [dict(actions=list(w),disputed=w in contested,
                       before=list(simulate(models[0][1],w))[-1][1])
                  for w in disputed[:8]+controls[:8]]
    return hold('planned',choice='forecast',selected=[list(word)],cost=price(word),
                sources=list(rows),branches=branches,disputed=len(disputed),resolved=len(disputed)-max(left),
                example=list(disputed[0]),challenges=challenges,conditional=True)


def plan(api,episode,scope,*,horizon=3,budget=128,examples=None):
    if type(horizon) is not int or not 2<=horizon<=4:
        raise ValueError('invalid study horizon')
    # Та же проверка версии, паузы задачи и лимитов, что для обычного упражнения.
    guard = prepare(api,episode,scope,programs=[],budget=budget)
    if guard['status']!='covered':
        return guard
    current,_,samples = api._load(episode,scope,current=True)
    if current['status']!='model':
        return hold(current['status'])
    models = candidates(api,episode,current,samples,examples)
    if models is None:
        return hold('example_unavailable')
    result = decide(models,samples,horizon,budget)
    result.update(version=VERSION,horizon=horizon,observed=False,localised=False,
                  menu_source='automatic' if examples is None else 'restricted',
                  scope=guard['scope'],episode=episode,model=guard['model'],budget=budget,
                  paused=None,required=None,programs=[])
    return result


class Study(Practice):
    def inspect(self,study):
        super().inspect(study)
        self.classify(study)

    def classify(self,study):
        # Не принуждать неизвестный результат к ближайшей из известных версий.
        answer = encode(study.review['observed'])
        branches = self.report['proposal']['branches']
        found = next((b for b in branches if encode(b['frames'])==answer),None)
        self.report.update(matched=[] if found is None else found['sources'],
                           unexpected=found is None,utility=None)


def run(api,episode,scope,read,**options):
    proposal = plan(api,episode,scope,**options)
    return commit(api,episode,scope,read,proposal,Study)
