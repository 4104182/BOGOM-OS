# SPDX-License-Identifier: AGPL-3.0-only
"""Кто кому адресовал условие. История не превращается в задание планировщика."""
from dataclasses import asdict, dataclass

from information_memory import Scope
from information_search import label
from inner_goals import choose
from inner_memory import hold
from inner_model import frame
from inner_scene import current
from inner_skills import Index
from semantic_memory import digest, encode, key

VERSION = 'world-request/1'


@dataclass(frozen=True)
class RequestOrigin:
    """Идентификаторы участников и разговора задаёт организатор виртуального опыта."""
    message: str
    author: str
    recipient: str
    conversation: str
    source: str
    linked: bool = False


@dataclass(frozen=True)
class RequestWitness:
    """Отдельное текущее свидетельство о конкретной просьбе на той же копии."""
    episode: str
    scope: Scope
    message: str
    author: str
    recipient: str
    conversation: str
    source: str
    goal: dict
    root: str
    present: bool = False
    current: bool = False
    independent: bool = False


def valid(*values):
    return all(label(v) and v.isprintable() and key(v) for v in values)


def summary(model,goal=None):
    p = choose(model,request=goal)
    if p['status']!='proposed':
        return dict(status=p['status'],reason=p.get('reason'))
    row = p['chosen']
    return dict(status='proposed',mode=p['mode'],goal=row['goal'],actions=row['actions'],
                recovery=row['recovery'],score=row['score'])


def contrast(model,goal):
    # Одинаковые исходное состояние, горизонт и цены. Условие меняем только в одном расчёте.
    free,asked = summary(model),summary(model,goal)
    same = None
    if free['status']==asked['status']=='proposed':
        same = free['actions']==asked['actions']
    return dict(free=free,requested=asked,same_actions=same)


def snapshot(api,db,episode,scope,*,historical=False):
    if type(scope) is not Scope:
        return 'changed',None,None
    if not valid(episode):
        return 'unknown',None,None
    item,head = api.memory._read(db,episode)
    if not item.events or item.origin['source']['kind']!='inner_world':
        return 'unknown',None,None
    if not item.active('inner_start') or not item.active('inner_result'):
        return 'unfinished',None,None
    if item.active('inner_start')[0].data['scope']!=asdict(scope):
        return 'changed',None,None
    index = Index(api.memory,db)
    if not index.basis(episode):
        status = 'withdrawn'
    elif not current(index,episode):
        status = 'superseded'
    else:
        status = item.active('inner_result')[0].data['status']
    if status!='model' and not historical:
        return status,None,None
    return status,item,head


def left(item,participant,conversation):
    return any(r.data['participant']==participant and r.data['conversation']==conversation
               for r in item.active('inner_departure'))


def state(item,entry):
    if any(r.term==entry.term for r in item.active('inner_cancel_request')):
        return 'cancelled'
    origin = entry.data['origin']
    if any(left(item,p,origin['conversation']) for p in (origin['author'],origin['recipient'])):
        return 'departed'
    return 'recorded' if origin['linked'] else 'unbound'


def record(api,episode,scope,goal,origin):
    """Фиксировать одно сообщение один раз. Повтор цели от другого лица остаётся отдельным."""
    if (type(origin) is not RequestOrigin or type(origin.linked) is not bool
            or not valid(origin.message,origin.author,origin.recipient,origin.conversation,origin.source)
            or key(origin.author)==key(origin.recipient)):
        raise ValueError('invalid request origin')
    goal = frame(goal)
    token = digest([VERSION,origin.source,origin.message])
    if not valid(episode) or not api.memory.get(episode):
        return hold('unknown')
    with api.memory.transaction(True) as db:
        status,item,head = snapshot(api,db,episode,scope)
        if not item:
            return hold(status)
        payload = dict(version=VERSION,episode=episode,scope=asdict(scope),origin=asdict(origin),goal=goal)
        prior = db.execute('SELECT episode FROM meanings WHERE kind=? AND term=?',
                           ('inner_request',token)).fetchone()
        if prior:
            entry = next((r for r in item.active('inner_request') if r.term==token),None)
            if not entry or any(encode(entry.data[k])!=encode(v) for k,v in payload.items()):
                return hold('message_conflict')
            return hold('already_recorded',request=token,state=state(item,entry))
        if any(left(item,p,origin.conversation) for p in (origin.author,origin.recipient)):
            return hold('departed')
        model = item.active('inner_result')[0].data['model']
        payload.update(model=digest(model),comparison=contrast(model,goal))
        api.memory._append(db,episode,head,'inner_request',token,payload)
        return hold('recorded',request=token,attributed=origin.linked,adopted=False)


def end(api,episode,scope,participant,conversation,request=None):
    """Локальное закрытие. Уход затрагивает обе роли лишь в данном разговоре на копии."""
    if not valid(participant,conversation) or (request is not None and not valid(request)):
        raise ValueError('invalid participant or request')
    if not valid(episode) or not api.memory.get(episode):
        return hold('unknown')
    with api.memory.transaction(True) as db:
        status,item,head = snapshot(api,db,episode,scope)
        if not item:
            return hold(status)
        data = dict(participant=participant,conversation=conversation)
        if request is None:
            if left(item,participant,conversation):
                return hold('already_departed')
            api.memory._append(db,episode,head,'inner_departure',digest(data),data)
            return hold('departed')
        entry = next((r for r in item.active('inner_request') if r.term==request),None)
        if entry is None:
            return hold('unknown_request')
        src = entry.data['origin']
        if (participant,conversation)!=(src['author'],src['conversation']):
            return hold('wrong_origin')
        if state(item,entry)=='cancelled':
            return hold('already_cancelled')
        api.memory._append(db,episode,head,'inner_cancel_request',request,data)
        return hold('cancelled')


def history(api,episode,scope):
    """Исторические сравнения сохраняются после отзыва, текущую применимость здесь не выдаём."""
    if not valid(episode) or not api.memory.get(episode):
        return hold('unknown')
    with api.memory.transaction() as db:
        status,item,_ = snapshot(api,db,episode,scope,historical=True)
        if not item:
            return hold(status)
        rows = [dict(r.data,request=r.term,state=state(item,r),number=r.number,
                     attributed=r.data['origin']['linked']) for r in item.active('inner_request')]
        return hold('history',episode=episode,basis=status,requests=rows,adopted=False,interest=None)


def check(item,entry,actor,w):
    status = state(item,entry)
    if status!='recorded':
        return status
    data = entry.data
    source = data['origin']
    if actor is None or w is None:
        return 'unverified'
    if (type(w) is not RequestWitness or type(w.scope) is not Scope
            or not valid(actor,w.episode,w.root,w.source,w.author,w.recipient,w.message,w.conversation)):
        return 'invalid'
    if actor!=source['recipient']:
        return 'other_recipient'
    try:
        same_goal = encode(frame(w.goal))==encode(data['goal'])
    except ValueError:
        return 'invalid'
    if (w.episode!=data['episode'] or asdict(w.scope)!=data['scope'] or not same_goal or
            w.source!=source['source'] or
            w.message!=source['message'] or w.conversation!=source['conversation'] or
            w.author!=source['author'] or w.recipient!=source['recipient']):
        return 'wrong_event'
    if w.present is not True:
        return 'absent'
    if w.current is not True:
        return 'stale'
    roots = item.active('inner_start')[0].data['roots']
    if w.independent is not True or key(w.root) in {key(x) for x in [source['source'],*roots]}:
        return 'shared_source'
    return 'addressed'


def review(api,episode,scope,request,*,actor=None,witness=None):
    """Никакая просьба не назначается ядру автоматически, даже при совпадении программы."""
    if not valid(request):
        return hold('unknown_request')
    if not valid(episode) or not api.memory.get(episode):
        return hold('unknown')
    with api.memory.transaction() as db:
        status,item,_ = snapshot(api,db,episode,scope)
        if not item:
            return hold(status)
        entry = next((r for r in item.active('inner_request') if r.term==request),None)
        if not entry:
            return hold('unknown_request')
        data = entry.data
        model = item.active('inner_result')[0].data['model']
        if data['version']!=VERSION or data['model']!=digest(model):
            return hold('basis_changed')
        verdict = check(item,entry,actor,witness)
        route = None
        if verdict=='addressed':
            # Расчёт намеренно отделён от очереди реальных поручений и от выбора без условия.
            compare = contrast(model,data['goal'])
            if encode(compare)!=encode(data['comparison']):
                return hold('basis_changed')
            if compare['requested']['status']=='proposed':
                route = compare['requested']
        return hold(verdict,request=request,origin=data['origin'],goal=data['goal'],
                    comparison=data['comparison'],conditional=True,attributed=data['origin']['linked'],
                    addressed=verdict=='addressed',proposal=route,observed=False,adopted=False,
                    interest=None,spent=0)
