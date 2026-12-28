# SPDX-License-Identifier: AGPL-3.0-only
"""Пересмотр прогноза по независимым наблюдениям и вмешательствам на копиях."""
from freshness import period,rank_stable,timeline,valid,window
from plan_evidence import digest
from portable_policy import predict,require
from probe_search import control,search
from probe_session import profile
from sensor_trust import compare,decode,origins,ticket

# Проверяем модель из трёх звеньев. В исходной калибровке передача без искажений.
OBSERVE=['drive','result']
ISOLATE=['clamp','feed']
METHODS={'survey':'relative','test':'opposite','confirm':'ranges'}


def tag(token,request):
    return digest([token,request])


def channel(packet,token,request,n,epsilon,excluded):
    """Проверяем происхождение, привязку и репер в каждой части пакета."""
    signed=tag(token,request)
    if not isinstance(packet,dict) or packet.get('ticket')!=signed:
        return None,'wrong_sample'
    if set(packet)!={'ticket','source','causes','method','series'} or (
            packet['method']!=METHODS[request['phase']] or type(packet['series']) is not list
            or len(packet['series'])!=len(request['paths'])):
        return None,'invalid_packet'
    try:
        deps=origins(packet)
        if deps & excluded:
            return None,'shared_source'
        excluded.update(deps)
        observations={}
        for path,row in zip(request['paths'],packet['series']):
            if type(row) is not dict or set(row)!={'path','pairs','check'} or row['path']!=path:
                return None,'wrong_path'
            reference=control(digest([signed,path]),n)
            check=decode(dict(method=packet['method'],pairs=row['check']),n)
            if any(abs(a-b)>epsilon for a,b in zip(reference,check)):
                return None,'failed_anchor'
            observations[path]=decode(dict(method=packet['method'],pairs=row['pairs']),n)
        return observations,None
    except (TypeError,KeyError,ValueError):
        return None,'invalid_packet'


def hypothesis(reference,primary,sample,noise,error):
    """Конкурирующие объяснения при одном изменённом звене. Границу оставляем открытой."""
    def match(a,b):
        distance=max(abs(x-y) for x,y in zip(a,b))
        if distance+2*error<=noise:
            return 'supported'
        if distance-2*error>noise:
            return 'conflict'
        return 'uncertain'
    drive,result=sample['drive'],sample['result']
    motor=match(reference,drive)
    response=match(reference,result)
    display=compare(result,[primary],noise-error)
    original=compare(reference,[primary],noise)
    if motor==response==display==original=='supported':
        return 'consistent'
    if display=='supported' and original==response=='conflict':
        if motor=='conflict' and match(drive,result)=='supported':
            return 'drive'
        if motor=='supported':
            return 'interaction'
    if motor==response=='supported' and display==original=='conflict':
        return 'readout'
    return 'unknown'


def falsified(cause,reference,primary,sample,noise,error):
    """Зажать привод в прежнем положении и подать прежний отклик прямо на вход считывания."""
    expect=sample['result'] if cause=='interaction' else reference
    if any(abs(a-b)+2*error>noise for a,b in zip(expect,sample['clamp'])):
        return True
    if cause=='readout':
        return compare(sample['feed'],[primary],noise-error)!='supported'
    return any(abs(a-b)+error>noise for a,b in zip(reference,sample['feed']))


def previous(events,version,stamp):
    return next((e for e in reversed(events) if 'revision' in e and e['version']==version
                 and e['freshness']['object']==stamp['object']),None)


def needs_review(events,version,stamp):
    # Обычный источник без независимой проверки не снимает открытое противоречие.
    event=previous(events,version,stamp)
    return bool(event and event['stage']!='current')


def forecast(events,v,context,stamp):
    """Переносим только гипотезу в пределах одной версии, области и сеанса."""
    record=profile(events,v)
    if not record or not valid(stamp,v,record['probes']):
        return None
    prior=previous(events,v['id'],stamp)
    if not prior or prior['stage']=='deferred':
        return None
    f=prior['freshness']
    if (f['session']!=stamp['session'] or f['profile']!=record['id']
            or f['generation']!=stamp['generation'] or stamp['tick']<=f['until']
            or timeline(events,stamp,v,record['id'])[1]=='replay'
            or any('freshness' in e and e['freshness']['body']==f['body']
                    for e in events[prior['id']:])):
        return None
    m=dict(v['mapping'],traces=prior['revision']['traces'])
    p=predict(v['task'],m,v['program'],context)
    return dict(p,based_on=prior['id'],version=v['id'],status='needs_review')


def interval(a,b,error,tick):
    return dict(measured=tick,rate=0,
                box=[[min(x,y)-error,max(x,y)+error] for x,y in zip(a,b)])


def assess(events,data,read,finish):
    from transfer_library import current
    v=current(events,data['version'])
    t,m=v['task'],v['mapping']
    stamp=data['start']
    budget=data['budget']
    require(type(budget) is int and 0<=budget<=100000 and data['head']==len(events)
            and type(data['force']) is bool,'invalid review request')
    record=profile(events,v)
    require(record and record['id']==data['profile'] and valid(stamp,v,record['probes']),
            'invalid calibration or clock')
    require(timeline(events,stamp,v,record['id'])[1]!='replay','outdated clock')
    bank=record['probes']
    context=data['context']
    base=predict(t,m,v['program'],context)
    prior=previous(events,v['id'],stamp)
    anticipated=forecast(events,v,context,stamp)
    tick=stamp['tick']
    noise=m['noise']
    # Контракт дополнительных приборов стенда, в единицах допуска калибровки.
    error=noise/16
    spent=0
    findings={}
    facts={}
    proposal={}
    proof={}
    dependencies={}
    trial={}
    failure=None
    choice=None
    candidate=None

    def witness(key,phase,paths):
        nonlocal spent
        request=dict(phase=phase,paths=paths)
        size=len(m['traces'][key])
        cost=4*size*len(paths)  # пары отсчётов для наблюдения и репера
        if spent+cost>budget:
            return None,'budget'
        spent+=cost
        packet=read(key,request)
        return channel(packet,ticket(v['id'],m['binding'],key,context,period(stamp)),
                       request,size,error,dependencies[key])

    for k,ref in sorted(m['traces'].items()):
        # Все альтернативы, включая проигравшие в исходном прогнозе.
        token=ticket(v['id'],m['binding'],k,context,period(stamp))
        channels=data['channels'][k]
        result=search(bank,t['effects'],channels,[],token,noise,
                      lambda q:read(k,q),min(10000,budget-spent))
        spent+=result['spent']
        if not result['bounds']:
            failure=result['status']
            break
        proof[k]=result['bounds']
        dependencies[k]=set().union(*(origins(r) for r in channels+bank['recipes']))
        row,failure=witness(k,'survey',OBSERVE)
        if failure:
            break
        cause=hypothesis(ref,proof[k],row,noise,error)
        findings[k]=dict(hypothesis=cause,confirmed=False)
        if cause=='unknown':
            failure='unresolved'
            break
        if cause!='consistent':
            test,failure=witness(k,'test',OBSERVE+ISOLATE)
            if failure:
                break
            if (any(abs(a-b)>2*error for key in OBSERVE for a,b in zip(row[key],test[key]))
                    or falsified(cause,ref,proof[k],test,noise,error)):
                failure='counterexample'
                break
            row=test
        trial[k]=row
        proposal[k]=ref if cause in ('consistent','readout') else row['result']
    if not failure:
        # Фиксируем решение до вскрытия независимого контроля.
        candidate=predict(t,dict(m,traces=proposal),v['program'],context)['choice']
        if not candidate:
            failure='indistinguishable'
    if not failure:
        for k,ref in sorted(m['traces'].items()):
            cause=findings[k]['hypothesis']
            repeat,failure=witness(k,'confirm',list(trial[k]))
            if failure:
                break
            if (any(abs(a-b)>2*error for key in repeat for a,b in zip(repeat[key],trial[k][key]))
                    or hypothesis(ref,proof[k],repeat,noise,error)!=cause
                    or (cause!='consistent' and falsified(cause,ref,proof[k],repeat,noise,error))):
                failure='failed_replication'
                break
            facts[k]=interval(trial[k]['result'],repeat['result'],error,tick)
            if any(not (lo-.0005<=x/1000<=hi+.0005)
                   for (lo,hi),x in zip(facts[k]['box'],stamp['marks'][k])):
                failure='conflicting_marker'
                break
            findings[k]['confirmed']=True
        if not failure and not rank_stable(v,context,candidate,facts,tick):
            failure='uncertain_rank'
    end=finish()
    until=tick
    generation=stamp['generation']
    if not valid(end,v,bank):
        failure='unverified_end'
    elif end!=stamp:
        failure='changed_during_check'
        if end['session']==stamp['session']:
            until=max(tick,end['tick'])
            generation=max(generation,end['generation'])
    changed={k:r['hypothesis'] for k,r in findings.items() if r['hypothesis']!='consistent'}
    stage='deferred'
    if not failure:
        choice=candidate
        stage='revised' if changed else 'current'
    stable=stage=='current'
    original_facts={k:window(None,stamp,m['traces'][k],fact['box'],noise)
                    for k,fact in facts.items()} if stable else {}
    # Нельзя продлевать срок исходной калибровки результатами местной поправки.
    status=dict(version=v['id'],profile=record['id'],body=m['name'],session=stamp['session'],
                object=stamp['object'],generation=generation,start=tick,until=until,
                current=stable,facts=original_facts,checks={k:r['hypothesis'] for k,r in findings.items()},
                period=period(stamp))
    revision=dict(previous=prior['id'] if prior else None,original=base['choice'],
                  anticipated=anticipated,candidate=candidate,findings=findings,changes=changed if not failure else {},
                  context=context,traces=proposal if not failure else {},bounds=facts if not failure else {})
    return dict(key=v['key'],task=t,version=v['id'],freshness=status,spent=spent,revision=revision,
                stage=stage,choice=choice,reason=failure,command_ready=False,same_cause=None)
