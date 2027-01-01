# SPDX-License-Identifier: AGPL-3.0-only
"""Актуальность локальной версии к моменту применения на виртуальном стенде."""
from math import floor

from plan_evidence import digest
from portable_policy import name,numeric,predict,require
from probe_session import profile
from probe_search import decode,search
from sensor_trust import compare,origins,ticket


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")


def period(stamp):
    """Такт наблюдения и номер изменения обстановки выдаёт отдельный источник."""
    return digest([stamp[k] for k in ('session','generation','object','binding','epoch','tick')])


def marker(values):
    # Грубое независимое наблюдение. Разрешение стенда ниже точности основных приборов.
    return [round(x*1000) for x in values]


def valid(stamp,chosen,bank):
    if type(stamp) is not dict or set(stamp)!={'session','tick','generation','object',
                                              'binding','epoch','limit','rate','marks'}:
        return False
    if not all(name(stamp[k]) for k in ('session','object','binding','epoch')):
        return False
    if any(type(stamp[k]) is not int or not 0<=stamp[k]<2**53 for k in ('tick','generation','limit')):
        return False
    if stamp['rate'] is not None and (not numeric(stamp['rate']) or stamp['rate']<0):
        return False
    marks=stamp['marks']
    traces=chosen['mapping']['traces']
    return (stamp['binding']==bank['binding'] and stamp['epoch']==bank['epoch']
            and type(marks) is dict and marks.keys()==traces.keys()
            and all(type(v) is list and len(v)==len(traces[k])
                    and all(type(x) is int and abs(x)<=10**7 for x in v) for k,v in marks.items()))


def timeline(events,stamp,chosen,proof_id):
    """Законченный период не возобновляется при сходстве значений."""
    history=[e['freshness'] for e in events if 'freshness' in e
             and e['freshness']['body']==chosen['mapping']['name']]
    if not history:
        return None,'first'
    previous=history[-1]
    prior=next((e for e in reversed(history) if e['version']==chosen['id']),None)
    same=[r for r in history if r['session']==stamp['session']]
    if same and (previous['session']!=stamp['session'] or
                 stamp['tick']<=max(e['until'] for e in same) or
                 stamp['generation']<max(e['generation'] for e in same)):
        return None,'replay'
    if prior and any(h['object']!=stamp['object'] or not h['current']
                     for h in reversed(history) if h['start']>prior['start'] and
                     h['session']==stamp['session']):
        return None,'interrupted'
    if not prior:
        return None,'new_version'
    if prior['profile']!=proof_id or prior['session']!=stamp['session']:
        return None,'new_source'
    if prior['generation']!=stamp['generation'] or prior['object']!=stamp['object']:
        return None,'changed_scope'
    if not prior['current']:
        return None,'recovery'
    return prior,'stable'


def window(previous,now,reference,box,tolerance):
    """Возраст растёт от исходного чтения. Дешёвая сверка отсчёт не обнуляет."""
    tick=now['tick']
    span=0
    if previous:
        span=min(2*previous['span']+1,tick-previous['measured']+previous['span'])
    error=max(max(abs(x-lo),abs(x-hi)) for x,(lo,hi) in zip(reference,box))
    rate=now['rate']
    cap=min(span,now['limit'])
    if rate is None:
        cap=0
    elif rate:
        cap=min(cap,floor(max(0.,tolerance-error)/rate))
    return dict(measured=tick,span=span,deadline=tick+cap,box=box,
                rate=rate,mark=marker(reference))


def widen(fact,tick):
    radius=(tick-fact['measured'])*(fact['rate'] or 0.)
    return [[lo-radius,hi+radius] for lo,hi in fact['box']]


def rank_stable(chosen,context,choice,facts,tick):
    """Интервальная оценка всех альтернатив. Пересечение границ оставляет выбор открытым."""
    fields=chosen['task']['effects']
    scores={}
    for k,fact in facts.items():
        row={key:(value,value) for key,value in context.items()}
        row.update(zip(fields,widen(fact,tick)[-len(fields):]))
        low=high=0.
        for (op,a,b),weight in chosen['program']['terms']:
            x,y=row[a],row[b]
            if op=='read':
                lo,hi=x
            elif op=='product':
                terms=[u*v for u in x for v in y]
                lo,hi=min(terms),max(terms)
            else:
                lo=max(0.,x[0]-y[1],y[0]-x[1])
                hi=max(abs(x[0]-y[1]),abs(x[1]-y[0]))
            low+=min(weight*lo,weight*hi)
            high+=max(weight*lo,weight*hi)
        scores[k]=(low,high)
    return all(k==choice or scores[choice][0]>hi+1.e-7 for k,(_,hi) in scores.items())


def spot(bank,channels,token,ref,fact,tick,tolerance,read,budget):
    """Малая проба может опровергнуть знание, но не продлевает его срок."""
    exclude=set().union(*(origins(s) for s in channels))
    candidates=[r for r in bank['recipes'] if not origins(r)&exclude]
    if not candidates:
        return 'no_independent_set',0
    lowest=min(r['cost'] for r in candidates)
    if lowest>budget:
        return 'budget',0
    cheap=sorted((r for r in candidates if r['cost']==lowest),key=lambda r:r['source'])
    recipe=cheap[tick%len(cheap)]
    packet=read(dict(source=recipe['source'],words=[p['word'] for p in recipe['parts']]))
    values,error=decode(recipe,packet,token,bank)
    if error:
        return error,lowest
    uncertainty=recipe['bound']
    if any(v<lo-uncertainty or v>hi+uncertainty or abs(r-v)+uncertainty>tolerance
           for r,v,(lo,hi) in zip(ref,values,widen(fact,tick))):
        return 'spot_mismatch',lowest
    return None,lowest


def assess(events,data,read,finish):
    from transfer_library import current
    v=current(events,data['version'])
    t,m=v['task'],v['mapping']
    stamp=data['start']
    budget=data['budget']
    require(type(budget) is int and 0<=budget<=100000 and type(data['force']) is bool,
            'invalid pre-use request')
    p=predict(t,m,v['program'],data['context'])
    record=profile(events,v)
    require(record and record['id']==data['profile'] and data['head']==len(events),
            'stale pre-use plan')
    bank=record['probes']
    require(valid(stamp,v,bank),'invalid start')
    prior,reason=timeline(events,stamp,v,record['id'])
    require(reason!='replay','outdated clock')
    tick=stamp['tick']
    keys=sorted(m['traces'])
    facts={}
    checks={}
    spent=0
    failure=None if p['choice'] else 'indistinguishable'
    for k in keys:
        if failure:
            break
        old=prior['facts'][k] if prior else None
        ref=m['traces'][k]
        change=reason
        token=ticket(v['id'],m['binding'],k,data['context'],period(stamp))
        if data['force']:
            change='forced'
        elif old:
            if old['mark']!=stamp['marks'][k]:
                change='changed_signal'
            elif stamp['rate']!=old['rate'] or tick-old['measured']>stamp['limit']:
                change='changed_limits'
            elif tick>old['deadline']:
                change='expired'
            else:
                change,cost=spot(bank,data['channels'][k],token,ref,old,tick,m['noise'],
                                 lambda query:read(k,query),budget-spent)
                spent+=cost
                if change is None:
                    facts[k]=old
                    checks[k]='retained'
                    continue
                if change in ('budget','wrong_capture','changed_capture'):
                    failure=checks[k]=change
                    break
                old=None
        checks[k]=change
        # Сокращённые метки не служат новыми измерениями при полном контроле.
        proof=search(bank,t['effects'],data['channels'][k],[],token,m['noise'],
                     lambda request:read(k,request),min(10000,budget-spent))
        spent+=proof['spent']
        if not proof['bounds']:
            failure=proof['status']
            break
        match=compare(ref,[proof['bounds']],m['noise'])
        if match!='supported':
            failure='changed_effect' if match=='conflict' else 'uncertain'
            break
        if stamp['marks'][k]!=marker(ref):
            failure='changed_signal'
            break
        facts[k]=window(old,stamp,ref,proof['bounds'],m['noise'])
    stop=finish()
    end_tick=tick
    generation=stamp['generation']
    if not valid(stop,v,bank):
        failure='unverified_end'
    else:
        if stop['session']==stamp['session']:
            end_tick=max(tick,stop['tick'])
            generation=max(generation,stop['generation'])
        if stop['tick']<tick or dict(stamp,tick=stop['tick'])!=stop:
            failure='changed_during_check'
        elif not failure and any(end_tick>f['deadline'] for f in facts.values()):
            failure='expired_during_check'
        elif not failure and not rank_stable(v,data['context'],p['choice'],facts,end_tick):
            failure='uncertain_rank'
    good=failure is None
    status=dict(version=v['id'],profile=record['id'],body=m['name'],session=stamp['session'],
                object=stamp['object'],generation=generation,start=tick,until=end_tick,
                current=good,facts=facts if good else {},checks=checks,period=period(stamp))
    return dict(key=v['key'],task=t,version=v['id'],freshness=status,spent=spent,
                stage='current' if good else 'deferred',reason=failure,
                choice=p['choice'] if good else None,command_ready=False,same_cause=None)


def replay(events,data,assessor=assess):
    packets=iter(data['packets'])
    sentinel=object()
    def playback(k,request):
        row=next(packets,None)
        require(row and row['channel']==k and row['request']==request,'altered review')
        return row['answer']
    result=assessor(events,data,playback,lambda:data['stop'])
    require(next(packets,sentinel) is sentinel,'unrequested reading')
    return result


def before_use(journal,task,body,context,source,*,budget=6000,force=False,allowed=lambda:True):
    """Проверка данного запроса. Решение нельзя переносить на следующий такт."""
    import json
    from experiment_memory import encode
    from transfer_library import active,scope
    def defer(reason):
        return dict(choice=None,stage='deferred',reason=reason,spent=0,
                    command_ready=False,same_cause=None)
    def copy(x):
        return json.loads(encode(x), parse_constant=_reject_json_constant)
    events,_=journal.history()
    view=active(events,scope(task,body))
    if not view or view['mapping']['binding']!=digest(body):
        return defer('unverified')
    record=profile(events,view)
    if not record:
        return defer('no_calibration')
    if not allowed():
        return defer('paused')
    binding=digest(body)
    start=copy(source.stamp()) if source else None
    if not valid(start,view,record['probes']):
        return defer('missing_clock')
    if timeline(events,start,view,record['id'])[1]=='replay':
        return defer('replay')
    data=dict(version=view['id'],profile=record['id'],context=copy(context),start=start,
              head=len(events),budget=budget,force=force,packets=[],
              channels={k:copy(frames[0]) for k,frames in body['actions'].items()})
    from knowledge_revision import assess as review,needs_review
    diagnostic=callable(getattr(source,'challenge',None))
    if not diagnostic and needs_review(events,view['id'],start):
        return defer('review_required')
    assessor=review if diagnostic else assess
    def read(k,request):
        if not allowed():
            raise InterruptedError('paused')
        reader=source.challenge if 'phase' in request else source.read
        packet=copy(reader(k,copy(request)))
        data['packets'].append(dict(channel=k,request=request,answer=packet))
        return packet
    def finish():
        data['stop']=copy(source.stamp())
        return data['stop']
    try:
        assessor(events,data,read,finish)
    except InterruptedError:
        if allowed():
            raise
        return defer('paused')
    if not allowed():
        return defer('paused')
    if binding!=digest(body) or digest(context)!=digest(data['context']):
        return defer('changed_request')
    return journal.append('review' if diagnostic else 'use',data,allowed) or defer('paused')
