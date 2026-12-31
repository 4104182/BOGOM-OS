# SPDX-License-Identifier: AGPL-3.0-only
"""Проверка влияния платы за смену темы по первым попыткам на трёх копиях."""
from dataclasses import asdict
from json import loads
from secrets import token_hex

from information_memory import Scope
from inner_memory import InnerWorlds, Probe, hold, term
from inner_return import waiting
from inner_scene import automatic, conditions, current
from inner_skills import Index
from semantic_memory import digest, encode, key

VERSION = 'world-explanation/1'


def ready(api,episode,scope):
    if type(scope) is not Scope:
        return hold('changed')
    item = api.memory.get(episode) if type(episode) is str and episode else None
    if not item or item.origin['source']['kind']!='inner_world':
        return hold('unknown')
    row,_,_ = api._load(episode,scope,current=True)
    if row['status']!='model':
        return hold(row['status'])
    if waiting(api,episode)[0]:
        return hold('task_pending')
    return item


def live(index,plan):
    ctx = plan['conditions']
    return current(index,ctx['episode']) and all(index.basis(i) for i in ctx['sources'])


def freeze(api,episode,scope,*,budget=32,switch_cost=2,steps=4,horizon=3):
    """Фиксировать обе версии до копирования. Проверка касается только первого действия."""
    item = ready(api,episode,scope)
    if isinstance(item,dict):
        return item
    p = api.explain_session(episode,scope,budget=budget,switch_cost=switch_cost,steps=steps,horizon=horizon)
    if p['status']!='planned':
        return hold(p['status'])
    if not switch_cost:
        return hold('equal_prices')
    info = p['explanation']
    if info['limited']:
        return hold('limited_menu')
    if not info['free']['first']:
        return hold('no_control')
    data = dict(version=VERSION,ticket=token_hex(16),conditions=conditions(p),
                explanation=info,base=info['topic'],free=info['free']['first'],
                change=info['price_sensitive'],control='request_author')
    data = loads(encode(data))
    with api.memory.transaction(True) as db:
        source,head = api.memory._read(db,episode)
        if source!=item or not live(Index(api.memory,db),data):
            return hold('basis_changed')
        if source.active('inner_explanation'):
            return hold('already_recorded')
        api.memory._append(db,episode,head,'inner_explanation',digest(data),data)
    return hold('recorded',plan=data,observed=False,spent=0)


def first_attempt(api,entry,fee):
    """Принять только первый переход после фиксации, даже если позже был удачный."""
    ctx = entry.data['conditions']
    episode = ctx['episode']
    if type(api) is not InnerWorlds or not api.memory.get(episode):
        return dict(status='missing')
    with api.memory.transaction() as db:
        index = Index(api.memory,db)
        parent = index.get(episode)
        if parent.active('inner_explanation')!=[entry]:
            return dict(status='different_snapshot')
        if not all(index.basis(i) for i in ctx['sources']):
            return dict(status='basis_changed')
        title = term(parent.origin['title'])
        row = db.execute('SELECT episode,id FROM meanings WHERE kind=? AND term=? AND id>? '
                         'ORDER BY id LIMIT 1',('inner_start',title,entry.number)).fetchone()
        if not row:
            return dict(status='missing')
        child = index.get(row[0])
        if child.origin['parent']!=episode or not index.basis(child.identity):
            return dict(status='different_snapshot')
        changes = [r for r in parent.events if entry.number<r.number<row[1]]
        if len(changes)!=1 or changes[0].kind!='inner_request':
            return dict(status='different_context')
        message = changes[0].data
        start = child.active('inner_start')[0].data
        check = automatic(child.active('inner_result')[0].data)
        if not check:
            return dict(status='not_free')
        offer = check['proposal']
        expected = dict(ctx,switch_cost=fee)
        if (encode(conditions(offer))!=encode(expected) or start['scope']!=ctx['scope']
                or start['previous']!=episode or message['scope']!=ctx['scope']
                or message['episode']!=episode or message['model']!=ctx['model']
                or message['origin']['linked'] is not True):
            return dict(status='different_conditions')
        return evidence(child,start,check,message)


def evidence(child,start,check,message):
    """Сверить оплаченные запросы с предложением и обеими исходными записями."""
    orders = child.active('inner_plan')
    samples = child.active('inner_sample')
    responses = child.active('inner_reading')[:2]
    if not orders or not samples or len(responses)!=2:
        return dict(status='missing')
    requests = orders[0].data['requests']
    sample = samples[0].data
    word = sample['word']
    offer = check['proposal']
    fee = offer['switch_cost'] if offer['previous'] not in (None,word[0]) else 0
    if (word!=check['word'] or [word]!=offer['selected'] or offer['fee']!=fee
            or offer['budget']+fee!=offer['limit'] or start['budget']!=offer['budget']
            or orders[0].data['cost']!=offer['cost'] or orders[0].data['reason']!='review'
            or [q['root'] for q in requests]!=start['roots']):
        return dict(status='different_conditions')
    readings = []
    for q,r in zip(requests,responses):
        y = r.data['response']
        if (r.data['status']!='accepted' or not y or q['actions']!=word
                or q['scope']!=start['scope'] or q['episode']!=child.identity
                or not orders[0].number<r.number<samples[0].number
                or any(y[k]!=q[k] for k in ('ticket','scope','root'))
                or encode(Probe(**q).ticks)!=encode(y['applied'])
                or encode(y['frames'])!=encode(sample['frames'])):
            return dict(status='unconfirmed')
        readings.append(y)
    return dict(status='observed',episode=child.identity,word=word,price=offer['switch_cost'],
                paid=offer['cost']+fee,requests=requests,readings=readings,
                request=message,forecast_missed=check['refuted'])


def compare(entry,branches):
    p = entry.data
    fee = p['conditions']['switch_cost']
    rows = [first_attempt(b,entry,f) for b,f in zip(branches,(fee,0,fee))]
    data = dict(trials=rows,observed=False,effect=None,first_match=None,stable=None)
    for row in rows:
        if row['status']!='observed':
            return dict(data,status=row['status'])
    base,free,detail = rows
    if len({r['episode'] for r in rows})!=3:
        return dict(data,status='reused_branch')
    a,b,c = [r['request'] for r in rows]
    original,other = a['origin'],c['origin']
    if (encode(a)!=encode(b) or key(original['author'])==key(other['author'])
            or encode(dict(c,origin=dict(other,author=original['author'])))!=encode(a)):
        return dict(data,status='different_context')
    x,y,z = [r['word'][0] for r in rows]
    change = x!=y
    match = (x,y)==(p['base'],p['free'])
    if z!=x:
        status = 'unstable_control'
    elif not match:
        status = 'refuted'
    else:
        status = 'supported'
    return dict(data,status=status,observed=True,effect=change,first_match=match,
                effect_match=p['change']==change,stable=x==z)


def outcome(api,episode,scope,branches=None):
    """Одна оценка на снимок. Восстановление исходной причины по ответу запрещено."""
    item = ready(api,episode,scope)
    if isinstance(item,dict):
        return item
    entries = item.active('inner_explanation')
    if not entries:
        return hold('no_prediction')
    entry, = entries
    plan = entry.data
    if (entry.term!=digest(plan) or plan['version']!=VERSION
            or plan['conditions']['episode']!=episode or plan['conditions']['scope']!=asdict(scope)):
        return hold('basis_changed')
    old = item.active('inner_explanation_result')
    if old and branches is not None:
        return hold('already_assessed')
    if old:
        if old[0].term!=entry.term or old[0].number<=entry.number:
            return hold('basis_changed')
        result = old[0].data
    elif branches is not None:
        result = compare(entry,branches)
    else:
        result = dict(status='pending',observed=False)
    with api.memory.transaction(branches is not None) as db:
        stored,head = api.memory._read(db,episode)
        if item!=stored or not live(Index(api.memory,db),plan):
            return hold('basis_changed')
        if branches is not None:
            api.memory._append(db,episode,head,'inner_explanation_result',entry.term,result)
    return hold(plan=plan,conditional=True,interest=None,localised=False,**result)
