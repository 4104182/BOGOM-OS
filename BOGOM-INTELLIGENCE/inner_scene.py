# SPDX-License-Identifier: AGPL-3.0-only
"""Прогноз свободного выбора в другой сцене. Запись прогноза не управляет пробой."""
from information_memory import Scope
from inner_memory import hold, term
from inner_practice import selection
from inner_schedule import VERSION as SESSION
from inner_skills import Index
from semantic_memory import digest, encode, key

VERSION = 'world-choice/1'


def setting(scope):
    return tuple(key(scope[k]) for k in ('subject','body','mount','configuration'))


def by_effect(first,old,actions,new,choices):
    """Сравниваем только уже измеренные одиночные кадры, без достраивания по модели."""
    if any((a,) not in table for table,keys in ((old,actions),(new,choices)) for a in keys):
        return None,'incomplete'
    if encode(old[()])!=encode(new[()]):
        return None,'different_start'
    value = encode(old[first,])
    if sum(encode(old[a,])==value for a in actions)!=1:
        return None,'ambiguous_source'
    matches = [a for a in choices if encode(new[a,])==value]
    if len(matches)!=1:
        return None,'ambiguous_target' if matches else 'missing'
    return matches[0],'unique'


def conditions(plan):
    # Результат ранжирования не включается в проверку совпадения условий.
    return {k:plan[k] for k in ('version','episode','model','scope','programs','sources',
                                'previous','limit','switch_cost','steps','horizon')}


def automatic(row):
    check = row.get('practice')
    # При опровержении прогноза проверенная проба всё равно была выбрана.
    if not check or not check.get('checked') or not row.get('review'):
        return None
    proposal = check['proposal']
    if (proposal.get('version')!=SESSION or selection(proposal)!='automatic'
            or 'pause' in proposal):
        return None
    return check


def current(index,episode):
    item = index.get(episode)
    latest = index.db.execute('SELECT episode FROM meanings WHERE kind=? AND term=? ORDER BY id DESC LIMIT 1',
                              ('inner_start',term(item.origin['title']))).fetchone()
    return latest==(episode,) and index.basis(episode)


def valid(index,p):
    sources = set(p['prior_sources']+p['conditions']['sources'])
    return current(index,p['source']) and all(index.basis(i) for i in sources)


def forecast(api,episode,scope,source,*,budget=32,switch_cost=0,steps=4,horizon=3,save=False):
    if type(scope) is not Scope:
        return hold('changed')
    if type(save) is not bool:
        raise ValueError('invalid recording mode')
    actual,setup,new = api._load(episode,scope,current=True)
    if actual['status']!='model':
        return hold(actual['status'])
    source_item = api.memory.get(source) if type(source) is str and source else None
    if not source_item or source_item.origin['source']['kind']!='inner_world':
        return hold('source_unavailable')
    old,start,_ = api._load(source,current=True)
    if old['status']!='model':
        return hold('source_unavailable')
    trial = automatic(old)
    if trial is None:
        return hold('not_free')
    if (setting(start['scope'])==setting(setup['scope'])
            or key(start['scope']['event'])==key(setup['scope']['event'])):
        return hold('same_scene')
    # На исходной стороне читаем таблицу, доступную ДО старого выбора.
    previous,_,measured = api._load(start['previous'])
    if previous['status']!='model':
        return hold('source_unavailable')
    first = trial['word'][0]
    actions = previous['model']['actions']
    choices = actual['model']['actions']
    name = first if first in choices else None
    effect,alignment = by_effect(first,measured,actions,new,choices)
    # Отдельный контроль использует гораздо больше сведений о текущей задаче.
    plan = api.plan_session(episode,scope,budget=budget,switch_cost=switch_cost,steps=steps,horizon=horizon)
    if plan['status']!='planned':
        return plan
    prediction = dict(name=name,effect=effect,calculated=plan['selected'][0][0])
    data = dict(version=VERSION,episode=episode,source=source,previous=first,
                prior_sources=trial['proposal']['sources'],
                conditions=conditions(plan),predictions=prediction,alignment=alignment,
                alternatives=plan['comparison']['starts'],interest=None,observed=False)
    if not save:
        with api.memory.transaction() as db:
            if not valid(Index(api.memory,db),data):
                return hold('basis_changed')
        return hold('preview',**data)
    token = digest(data)
    with api.memory.transaction(True) as db:
        item,head = api.memory._read(db,episode)
        index = Index(api.memory,db)
        if not current(index,episode) or not valid(index,data):
            return hold('basis_changed')
        entries = item.active('inner_choice')
        if entries:
            if entries[0].term!=token:
                return hold('already_predicted')
            return hold('recorded',**data)
        api.memory._append(db,episode,head,'inner_choice',token,data)
    return hold('recorded',**data)


def grade(api,episode,scope):
    """Первая попытка после прогноза. Нельзя выбрать удобное совпадение позднее."""
    if type(scope) is not Scope:
        return hold('changed')
    row,_,_ = api._load(episode,scope,current=True)
    if row['status']!='model':
        return hold(row['status'])
    with api.memory.transaction() as db:
        index = Index(api.memory,db)
        if not current(index,episode):
            return hold('basis_changed')
        token = episode
        child = None
        while token:
            item = index.get(token)
            entries = item.active('inner_choice')
            if entries:
                break
            child = item
            token = item.active('inner_start')[0].data['previous']
        if not token:
            return hold('no_prediction')
        entry = entries[0]
        p = entry.data
        if (p['version']!=VERSION or p['episode']!=token or digest(p)!=entry.term or not valid(index,p)):
            return hold('basis_changed')
        if child is None:
            return hold('pending',prediction=p)
        if child.active('inner_start')[0].number<=entry.number:
            return hold('late_prediction')
        choice = automatic(child.active('inner_result')[0].data)
        if choice is None:
            return hold('not_free')
        if encode(conditions(choice['proposal']))!=encode(p['conditions']):
            return hold('conditions_changed')
        first = choice['word'][0]
        score = {k:None if a is None else a==first for k,a in p['predictions'].items()}
        return hold('compared',prediction=p,episode=child.identity,first=first,score=score,
                    outcome_refuted=choice['refuted'],
                    interest=None,observed=True,localised=False)
