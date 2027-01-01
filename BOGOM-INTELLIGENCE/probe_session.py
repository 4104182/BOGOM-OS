# SPDX-License-Identifier: AGPL-3.0-only
"""История поиска и применения дополнительных способов проверки."""
import json

from experiment_memory import encode
from portable_policy import require,vector
from sensor_session import inputs,verdict
from sensor_trust import compare,read_trace,statistics
from probe_search import compile_bank,search


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")


def profile(events,chosen):
    mapping=chosen['mapping']
    return next((e for e in reversed(events) if 'probes' in e
                 and e['probes']['binding']==mapping['binding']
                 and e['probes']['fields']==chosen['task']['effects']),None)


def develop(events,data):
    from transfer_library import current
    v=current(events,data['version'])
    t,m=v['task'],v['mapping']
    reserve=compile_bank(data['archive'],m['binding'],t['effects'],m['noise'])
    require(not any(e['probes']['binding']==m['binding'] and e['probes']['epoch']==reserve['epoch']
                    and e['probes']['fields']==reserve['fields']
                    for e in events if 'probes' in e),'calibration epoch reused')
    return dict(task=t,key=v['key'],version=v['id'],stage='calibrated',probes=reserve)


def collect(chosen,record,data,reader,allowed):
    t,m=chosen['task'],chosen['mapping']
    _,token,_=inputs(chosen,data['context'],data['choice'],data['sample'])
    packets=[]
    def capture(query):
        if not allowed():
            raise InterruptedError('probe session paused')
        reply=reader(json.loads(encode(query), parse_constant=_reject_json_constant))
        packets.append(json.loads(encode(reply), parse_constant=_reject_json_constant))
        return packets[-1]
    if record and reader is not None:
        search(record['probes'],t['effects'],data['trace'],data['inspection']['bank'],
               token,m['noise'],capture,data['extra'])
    return packets


def decision(events,data):
    from transfer_library import current
    chosen=current(events,data['version'])
    previous=None
    if 'replaces' in data:
        i=data['replaces']
        require(type(i) is int and 0<i<=len(events) and 'trust' in events[i-1],'invalid observation')
        previous=events[i-1]
        first=previous.get('original',i)
        require(not any(e.get('original')==first for e in events[i:]),'outdated review')
    base=verdict(events,chosen,data,events[first-1] if previous else None)
    if previous:
        require(previous['version']==chosen['id'] and data['connected'],'different event')
    record=profile(events,chosen)
    require(data['profile']==(record['id'] if record else None),'calibration changed')
    require(type(data['extra']) is int and 0<=data['extra']<=10000 and
            type(data['packets']) is list and type(data['connected']) is bool,'invalid probe journal')
    task=chosen['task']
    m=chosen['mapping']
    fields=task['effects']
    iterator=iter(data['packets'])
    def playback(request):
        row=next(iterator,False)
        require(row is not False,'missing observation')
        return row
    if not record or not data['connected']:
        proof=dict(status='no_calibration' if not record else 'no_snapshot',spent=0,log=[],bounds=None)
    else:
        proof=search(record['probes'],fields,data['trace'],data['inspection']['bank'],base['token'],
                     m['noise'],playback,data['extra'])
    require(next(iterator,False) is False and len(proof['log'])==len(data['packets']),
            'unexpected observation')
    prior=base['trust']
    trace=read_trace(data['trace'],fields)
    boxes=[proof['bounds']] if proof['bounds'] else None
    expected=compare(m['traces'][data['choice']],boxes,m['noise'])
    flags={k:compare(vector(r['mid'],fields)+vector(r['end'],fields),boxes,m['noise'])
           for k,r in trace.items()}
    ratings=statistics([e for e in events if e.get('domain')==base['domain']],chosen['key'])
    supported=[k for k in flags if flags[k]=='supported']
    preferred=min(supported,key=lambda k:(-(ratings.get(k,{}).get('recent') or .5),k)) if supported else None
    reason,stage=proof['status'],'pending'
    if base['reason']=='contradicted':
        reason,stage='contradicted','blocked'
    elif expected=='conflict':
        reason,stage='changed_effect','blocked'
    elif expected=='supported':
        reason,stage=None,'confirmed'
    elif boxes:
        reason='uncertain_boundary'
    elif base['stage']=='blocked':
        # Не снимаем запрет из-за отсутствия отдельного измерения.
        reason,stage='unverified_effect','blocked'
    trust=dict(status=proof['status'],expected=expected,sensors=flags,preferred=preferred,
               references={r['source']:('excluded' if r['error'] else
                           compare(r['values'],boxes,m['noise'])) for r in proof['log']},
               excluded={r['source']:r['error'] for r in proof['log'] if r['error']},
               common_discrepancy=len(flags)>=2 and all(v=='conflict' for v in flags.values()),
               same_cause=None,command_ready=False)
    if previous:
        require(proof['status'] in ('resolved','inconsistent'),'no new evidence for this capture')
        require(previous['trust']!=trust or previous.get('profile')!=data['profile']
                or previous['stage']!=stage,'duplicate probe review')
    return dict(base,stage=stage,reason=reason,trust=trust,profile=data['profile'],probe=proof,
                initial=dict(stage=base['stage'],trust=prior,spent=base['spent']),
                spent=base['spent']+proof['spent'])
