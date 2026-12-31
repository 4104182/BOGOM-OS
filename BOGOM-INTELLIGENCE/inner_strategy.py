# SPDX-License-Identifier: AGPL-3.0-only
"""Выбор опыта по доступным кадрам. Прогнозы старых тел не заменяют измерений."""
from collections import defaultdict

from inner_composition import matches, suggestions
from inner_model import learn, Pause, simulate
from semantic_memory import encode, key

MAX_DEPTH = 3


def cost(hints,samples):
    """Цена одного прямого обхода разных предложений с недостающими началами."""
    starts = {tuple(h['origin']) for h in hints}
    return (sum(2*(2+len(h['origin'])) for h in hints)+
            sum(2*(1+len(w)) for w in starts if w not in samples))


def unique(hints):
    found = {}
    for h in hints:
        found.setdefault((tuple(h['origin']),frozenset(h['inputs'])),h)
    return list(found.values())


def screen(api,result,samples,plan,lessons):
    """Сравнение на фактических общих префиксах, без голосования копий."""
    model = result['model']
    groups = result.get('groups',{})
    simple = set(model['actions'])-set(groups)
    recent = {w:y for w,y in samples.items() if len(w)<=MAX_DEPTH and simple.issuperset(w)}
    origins,spec = plan['origins'],plan['task']
    rows,hints,archive = [],[],{}
    for lesson in lessons:
        choices = suggestions(model,groups,origins,spec,[lesson])
        if not choices:
            continue
        token = lesson['episode']
        other,_,paid = api._load(token)
        if other['status']!='model':
            continue
        valid = simple-set(other.get('groups',{}))
        old = {w:y for w,y in paid.items() if valid.issuperset(w)}
        shared = sorted(set(recent)&set(old),key=lambda w:(len(w),w))
        errors = [w for w in shared if not matches(old[w],recent[w])]
        rows.append(dict(source=token,compared=len(shared),differences=len(errors),
                         witness=None if not errors else dict(actions=list(errors[0]),
                         old=old[errors[0]],current=recent[errors[0]])))
        if not errors and any(shared):
            archive[token] = old
            hints.extend(choices)
    return archive,hints,rows


def revision_cost(model,depth,samples,bank,word,cutoff):
    """Мысленный повтор на отдельной таблице. Числа архива не станут замерами."""
    if all(matches(y,bank[word[:i]]) for i,(_,y) in enumerate(simulate(model,word))):
        return 0
    table = dict(samples)
    spent = 0

    def replay(w,reason):
        nonlocal spent
        if reason!='question':
            spent += 2*(len(w)+1)
            if spent>=cutoff:
                raise Pause('cost_limit')
        for i in range(len(w)+1):
            part = w[:i]
            if part not in bank or (part in table and encode(table[part])!=encode(bank[part])):
                raise Pause('unknown')
            table[part] = bank[part]
    try:
        replay(word,'question')
        learn(tuple(model['actions']),table,replay,lambda _:None,depth)
        return spent
    except Pause:
        return None


def split(archive,hints,samples,horizon,model,depth,force):
    """Сравнить вопрос с прямым обходом при худшем из сохранённых ответов.
    Цены включают уточнение по известному ответу, без освоения новой команды.
    """
    base = cost(unique(hints),samples)
    if len(archive)<2 or len(unique(hints))<2:
        return None,None
    words = set.intersection(*(set(bank) for bank in archive.values()))-set(samples)
    best = declined = None
    for w in sorted(words,key=lambda k:(len(k),k)):
        if not w or len(w)>min(MAX_DEPTH,horizon):
            continue
        price = 2*(len(w)+1)
        if price>=base:
            continue
        branches = defaultdict(list)
        for token,bank in archive.items():
            # Все различия должны быть наблюдаемы в одном и том же формате.
            records = [bank[w[:n]] for n in range(len(w)+1)]
            if set(records[0])!=set(samples[()]):
                break
            branches[encode(records)].append(token)
        else:
            if len(branches)<2:
                continue
            cases = []
            for ids in branches.values():
                options = unique([h for h in hints if h['source'] in ids])
                bought = set(samples)|{w[:n] for n in range(len(w)+1)}
                cases.append(dict(sources=ids,answers=[archive[ids[0]][w[:n]] for n in range(len(w)+1)],
                                  hints=options,remaining=cost(options,bought)))
            direct = price+max(b['remaining'] for b in cases)
            if direct>=base:
                continue
            bound = direct
            for b in cases:
                ceiling = base-price-b['remaining']
                extra = [revision_cost(model,depth,samples,archive[i],w,ceiling) for i in b['sources']]
                if None in extra:
                    bound = None
                    break
                b['revision'] = max(extra)
                bound = max(bound,price+b['remaining']+b['revision'])
            if bound is None and not force:
                if declined is None:
                    declined = dict(word=list(w),cost=price,without_revision=direct,
                                    reason='unpriced_or_costly_revision')
                continue
            rank = (direct if force else bound,price,w)
            if best is None or rank<best[0]:
                best = rank,dict(word=list(w),cost=price,worst=rank[0],branches=cases,
                                 includes_revision=not force,unseen='structure_only')
    return (None if best is None else best[1]),declined


def advise(api,result,samples,plan,lessons):
    if not plan.get('suggestions') or plan['task'].get('advice')=='ordered':
        return
    archive,hints,rows = screen(api,result,samples,plan,lessons)
    options = unique(hints)
    # Возражение против отклика не отменяет саму возможность сочетания.
    # Разрешённые, но неподтверждённые варианты проверяем после совместимых.
    # Порядок при равной цене не зависит от того, чей опыт записан первым.
    ordered = sorted(plan['suggestions'],key=lambda h:(
        len(h['origin']),tuple(h['origin']),sorted(h['inputs'])))
    fallback = unique(options+ordered)[len(options):]
    plan['suggestions'] = options+[dict(h,structure_only=True) for h in fallback]
    spec = plan['task']
    depth = api.memory.get(result['episode']).active('inner_start')[0].data['depth']
    q,skip = split(archive,hints,samples,len(spec['after'])+spec['limit'],result['model'],
                   depth,spec.get('advice')=='probe')
    # После вопроса может подорожать и освоение будущей составной команды.
    # Цена выбора этого не учитывает. Если можно испытать все подсказки
    # прямо, по умолчанию не оплачиваем дополнительную развилку.
    if q and q['includes_revision'] and len(options)<=spec['checks']:
        skip = dict(word=q['word'],cost=q['cost'],worst=q['worst'],reason='direct_menu_fits')
        q = None
    mode = ('structure_only' if not options else 'question' if q else
            'one_hint' if len(options)==1 else 'unresolved')
    plan['strategy'] = dict(mode=mode,sources=rows,compatible=list(archive),
                            direct=cost(options,samples),question=q,declined=skip,
                            all_hints=cost(plan['suggestions'],samples),structural=len(fallback),
                            accepted=False,localised=False,executable=False)

def compare(api,left,right):
    """Отдельный результат для смены крепления. Одна повторяемость не локализует свойство."""
    from inner_memory import hold
    from inner_skills import Index
    def result(status,**details):
        return hold(status,localised=False,accepted=False,**details)
    if left==right:
        return result('same_record')
    if not api.memory.path.is_file():
        return result('unavailable')
    with api.memory.transaction() as db:
        index = Index(api.memory,db)
        if not index.available(left) or not index.available(right):
            return result('skill_unavailable')
        def read(token):
            item = index.get(token)
            skill = item.active('inner_skill')[0].data
            row = item.active('inner_result')[0].data
            groups = row.get('groups',{})
            word = [groups.get(a,a) for a in skill['task']['after']]+skill['ticks']
            steps = [sorted(v) if type(v) is list else v for v in word]
            return skill,steps,row['review']['observed']
        a,u,x = read(left)
        b,v,y = read(right)
    p,q = a['scope'],b['scope']
    changed = [key for key in p if p[key]!=q[key]]
    if any(key not in ('mount','event') for key in changed):
        return result('scope_changed',fields=changed)
    if u!=v or len(a['task']['after'])!=len(b['task']['after']):
        return result('different_program')
    if p['event']==q['event']:
        return result('same_event')
    if set(x[0])!=set(y[0]) or any(type(x[0][k]) is not type(y[0][k]) for k in x[0]):
        return result('schema_changed')
    diff = [i for i,(l,r) in enumerate(zip(x,y)) if encode(l)!=encode(r)]
    return result('different_response' if diff else 'repeated_mount' if p['mount']==q['mount']
                  else 'matched_after_remount',sources=[left,right],changes=diff,
                  same_end=encode(x[-1])==encode(y[-1]),changed_mount=p['mount']!=q['mount'],
                  shared_roots=sorted(s for s in a['roots'] if key(s) in {key(t) for t in b['roots']}),
                  external=[a['external'],b['external']])
