# SPDX-License-Identifier: AGPL-3.0-only
"""Факты, версии и проверка независимых измерений. Никаких команд оборудованию."""
from plan_evidence import digest
from portable_policy import predict,require,vector
from sensor_trust import assess,inspect,statistics,ticket


def inputs(chosen,context,choice,sample):
    t,m=chosen['task'],chosen['mapping']
    p=predict(t,m,chosen['program'],context)
    require(p['choice'] is not None and p['choice']==choice,'observation does not match forecast')
    token=ticket(chosen['id'],m['binding'],choice,context,sample)
    return p,token,(m['traces'][choice],t['effects'])


def inspect_prediction(chosen,context,choice,sample,trace,bank,reader,budget):
    _,token,args=inputs(chosen,context,choice,sample)
    checks,spent=inspect(*args,trace,token,chosen['mapping']['noise'],bank,reader,budget)
    return dict(token=token,checks=checks,spent=spent,bank=bank,budget=budget)


def verdict(events,chosen,data,original=None):
    """Пересчёт по сохранённым отсчётам без новых запросов к измерителям."""
    t,m=chosen['task'],chosen['mapping']
    p,token,args=inputs(chosen,data['context'],data['choice'],data['sample'])
    trace=data['trace']
    if original is None:
        require(not any(e.get('token')==token for e in events),'duplicate sensor event')
    else:
        require(original['token']==token and original['raw']==digest(trace),'changed primary fact')
    inspection=data['inspection']
    require(inspection['token']==token,'wrong sample')
    recorded=iter(inspection['checks'])
    def replay(key,stamp):
        row=next(recorded,None)
        require(row is not None,'missing check')
        return row
    checks,cost=inspect(*args,trace,token,m['noise'],inspection['bank'],replay,inspection['budget'])
    require(checks==inspection['checks'] and cost==inspection['spent'],'unexpected check or price')
    trust=assess(*args,trace,token,checks,m['noise'])
    scores=data['scores']
    status='pending'
    reason=trust['status']
    if trust['expected']=='conflict':
        status,reason='blocked','changed_effect'
    elif trust['expected']=='supported':
        status,reason='confirmed',None
    elif trust['status']=='resolved':
        reason='uncertain_boundary'
    if scores is not None:
        values=vector(scores,m['traces'])
        if max(values)-scores[p['choice']]>t['tolerance']:
            status,reason='blocked','contradicted'
    if not checks and any(v=='unknown' for v in trust['sensors'].values()):
        # Без отдельного ориентира можно заметить сбой, но нельзя назначить виновника.
        from portable_policy import confirmed
        try:
            agrees=confirmed(t,m,p['choice'],trace)
        except (ValueError,TypeError,KeyError):
            agrees=False
        if not agrees:
            status,reason='blocked','unverified_effect'
    domain=digest([chosen['key'],m['binding']])
    past=[e for e in events if e.get('domain')==domain]
    ratings=statistics(past,chosen['key'])
    supported=[k for k,v in trust['sensors'].items() if v=='supported']
    trust['preferred']=min(supported,key=lambda k:(
        -(ratings.get(k,{}).get('recent') or .5),k)) if supported else None
    event=dict(task=t,key=chosen['key'],version=chosen['id'],prediction=p,token=token,
               sample=data['sample'],raw=digest(trace),trust=trust,spent=cost,stage=status,
               reason=reason,domain=domain)
    if original is not None:
        event['original']=original['id']
        event['replaces']=data['replaces']
        # Отзыв исправляет вклад в историю. Закрытая версия не открывается сама.
    return event


def decision(events,data):
    from transfer_library import current,event_at
    if 'replaces' not in data:
        chosen=current(events,data['version'])
        return verdict(events,chosen,data)
    i=data['replaces']
    require(type(i) is int and 0<i<=len(events) and 'trust' in events[i-1],'invalid review')
    previous=events[i-1]
    first=previous.get('original',i)
    require(not any(e.get('original')==first for e in events[i:]),'outdated review')
    chosen=event_at(events,previous['version'],'accepted')
    require(chosen['id']==data['version'],'different source')
    outcome=verdict(events,chosen,data,events[first-1])
    fields=('status','expected','sensors','references','excluded')
    require(any(outcome['trust'][k]!=previous['trust'][k] for k in fields)
            or outcome['reason']!=previous['reason'],
            'duplicate review')
    # Новые сведения о старом опыте не могут закрыть более позднюю версию.
    from transfer_library import active
    if active(events,chosen['key'])!=chosen:
        outcome['reviewed_stage']=outcome['stage']
        outcome['stage']='reviewed'
    return outcome


def history_report(events,version):
    from transfer_library import event_at
    v=event_at(events,version,'accepted')
    domain=digest([v['key'],v['mapping']['binding']])
    return statistics([e for e in events if e.get('domain')==domain],v['key'])
