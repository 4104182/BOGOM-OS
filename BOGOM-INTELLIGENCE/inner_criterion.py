# SPDX-License-Identifier: AGPL-3.0-only
"""Что изменило выбор одной пробы при одинаковых наблюдениях на двух копиях."""
from information_memory import Scope
from inner_memory import hold
from inner_practice import prepare
from inner_return import waiting
from semantic_memory import encode


def rank(offers,previous,budget,fee):
    """Независимый расчёт для одной пробы, включая все варианты при ничьей."""
    scores = {}
    affordable = []
    for option in offers:
        word = tuple(option['word'])
        changed = int(previous is not None and word[0]!=previous)
        cost = option['frames']+fee*changed
        if cost<=budget:
            affordable.append(list(word))
            scores[word] = (option['resolved'],-cost,-changed)
    if not scores:
        return dict(previous=previous,word=None,best=[],cost=None,resolved=0,affordable=[])
    best = max(scores.values())
    words = sorted(list(w) for w,s in scores.items() if s==best)
    return dict(previous=previous,word=words[0],best=words,cost=-best[1],
                resolved=best[0],affordable=sorted(affordable))


def common(choices):
    overlap = set.intersection(*(set(map(tuple,c['best'])) for c in choices))
    return sorted(map(list,overlap))


def effect(left,right,offers,fee):
    if left['word'] is None and right['word'] is None:
        return 'unaffordable'
    if left['word']==right['word']:
        return 'stable' if left['best']==right['best'] else 'ties_changed'
    if left['word'] not in right['affordable'] or right['word'] not in left['affordable']:
        return 'budget'
    # При равной пользе и доступности проверяем, была ли достаточна сама цена.
    for current,other in ((left,right),(right,left)):
        word = other['word']
        frames = next(o['frames'] for o in offers if o['word']==word)
        cost = frames+(fee if current['previous'] not in (None,word[0]) else 0)
        if current['cost']<cost:
            return 'price'
    return 'tie'


def fixed(row,setup,samples):
    return (encode(row['model']),encode(row.get('groups',{})),setup['depth'],
            setup['roots'],{w:encode(y) for w,y in samples.items()})


def compare(api,episode,scope,other,*,examples=None,alternative=None,
            programs=None,budget=32,switch_cost=0,horizon=3):
    """Рассматриваем два журнала и до двух наборов прогнозов. Ничего не переносим в память."""
    if any(type(v) is not int or not 0<=v<=8192 for v in (budget,switch_cost)):
        raise ValueError('invalid comparison budget')
    if type(scope) is not Scope:
        return hold('changed')
    if episode==other:
        return hold('same_history')
    histories = [episode,other]
    basis = []
    for e in histories:
        item = api.memory.get(e) if type(e) is str and e else None
        if not item or item.origin['source']['kind']!='inner_world':
            return hold('unknown')
        guard = prepare(api,e,scope,programs=[],budget=budget)
        if guard['status']!='covered':
            return hold(guard['status'])
        if waiting(api,e)[0]:
            return hold('task_pending')
        row,setup,samples = api._load(e,scope,current=True)
        if row['status']!='model':
            return hold(row['status'])
        basis.append(fixed(row,setup,samples))
    if basis[0]!=basis[1]:
        return hold('different_basis')

    banks = []
    menu = None
    origins = []
    for ids in ([examples] if alternative is None else [examples,alternative]):
        args = dict(steps=1,horizon=horizon,programs=programs,examples=ids)
        plans = []
        # Сначала берём все предложения без влияния лимита и платы за смену.
        for e in histories:
            p = api.explain_session(e,scope,budget=8192,switch_cost=0,**args)
            if p['status']!='planned':
                return hold(p['status'])
            if p['explanation']['limited']:
                return hold('limited_menu')
            words = sorted(p['programs'])
            if menu is not None and words!=menu:
                return hold('different_menu')
            menu = words
            plans.append(p)
        first,second = plans
        offers = first['explanation']['offers']
        if (first['sources'][1:]!=second['sources'][1:] or
                offers!=second['explanation']['offers']):
            return hold('different_forecast')
        choices = []
        for p in plans:
            choice = rank(offers,p['previous'],budget,switch_cost)
            actual = api.plan_session(p['episode'],scope,budget=budget,switch_cost=switch_cost,**args)
            if actual['status'] not in ('planned','budget'):
                return hold(actual['status'])
            if actual['status']=='planned':
                expected = actual['comparison']['plan']
                if (actual['sources']!=p['sources'] or actual['previous']!=p['previous']
                        or (choice['word'],choice['cost'],choice['resolved'])!=
                        (expected['selected'][0],expected['cost'],expected['resolved'])
                        or sorted({w[0] for w in choice['best']})!=actual['comparison']['starts']):
                    return hold('inconsistent')
            elif choice['word'] is not None:
                return hold('inconsistent')
            choices.append(choice)
        origins.append([p['explanation']['previous_source'] for p in plans])
        banks.append(dict(sources=first['sources'][1:],offers=offers,choices=choices,
                          neutral=rank(offers,None,budget,switch_cost),
                          common=common(choices),history_effect=effect(*choices,offers,switch_cost)))
    if any(p!=origins[0] for p in origins):
        return hold('changed')
    forecast = None
    if len(banks)==2:
        forecast = [a['word']!=b['word'] for a,b in zip(banks[0]['choices'],banks[1]['choices'])]
    return hold('compared',histories=histories,scope=first['scope'],model=first['model'],
                previous_sources=origins[0],budget=budget,switch_cost=switch_cost,
                horizon=horizon,programs=menu,banks=banks,forecast_changes=forecast,
                common=common([c for b in banks for c in b['choices']]),
                fixed_rule_fits=True,criterion_changed=None,executor_verified=False,
                conditional=True,observed=False,spent=0,localised=False)
