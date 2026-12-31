# SPDX-License-Identifier: AGPL-3.0-only
"""Кандидат в отдельной записи. Применимость заново выводится по действующим фактам."""
from itertools import permutations

from abstraction_rules import bits
from concept_search import apply, find, fresh
from semantic_memory import digest

POLICY = 'concept/1'
EXPANDED = 'states/1'
UNRESOLVED = ('no_source','inconsistent','rejected')


def version(rule):
    return EXPANDED if rule['kind'] in ('regions','composition') else POLICY


def current(item,events):
    """После исправления нет автоматического отката на более старый вариант."""
    plans = item.active('concept_trial')
    if not plans:
        return None
    plan = plans[-1]
    d = plan.data
    if d.get('policy')!=version(d['rule']) or not events:
        return None
    original = d['target']
    report = dict(stage='withdrawn',trial=plan.number,training=original,
                  rule=d['rule'],extensions=d.get('extensions'),evidence=[],
                  witness=d.get('witness',[]),prior=d['prior'],previous=d.get('previous'))
    if 'expansion' in d:
        report.update(expansion=d['expansion'],required=len(d['controls']),sources=[])
        for k in ('withdrawn','refutation','scope_change'):
            if k in d:
                report[k] = d[k]
    if d['stage']=='no_test':
        return report
    if 'expansion' in d:
        removed = {e.replaces for e in item.events if e.number>plan.number and e.kind=='withdraw'}
        if removed and any(e.kind=='analog_fact' and e.number in removed for e in item.events):
            return report
    if (original!=[e.number for e in events if e.number<plan.number] or
            any(e.data['review']=='conflict' or (e.number>plan.number and e.replaces is not None)
                for e in events)):
        return report
    received = {}
    for e in events:
        x = tuple(e.data['inputs'])
        predicted = apply(d['rule'],x)
        if predicted is None:
            return dict(report,scope_change=e.number)
        if predicted!=e.data['outcome']:
            return dict(report,refutation=e.number)
        if e.number>plan.number:
            received[x] = e.number
    remaining = []
    for row in d['controls']:
        x = tuple(row['inputs'])
        if row['expected']!=apply(d['rule'],x):
            raise ValueError('inconsistent test forecast')
        if x in received:
            report['evidence'].append(received[x])
        else:
            remaining.append(x)
    if 'sources' in report:
        names = {e.number:e.data['source'] for e in events}
        report['sources'] = [names[n] for n in report['evidence']]
    if remaining:
        return dict(report,stage='test',question=dict(zip(d['fields'],remaining[0])))
    if (len(set(report['evidence']))!=len(d['controls'])
            or {r['expected'] for r in d['controls']}!={True,False}):
        raise ValueError('incomplete test evidence')
    return dict(report,stage='verified')


def source(item,events):
    report = current(item,events)
    if not report or report['stage']!='verified':
        return None
    fields = events[0].data['fields']
    rule = report['rule']
    origin = dict(title=item.origin['title'],fields=fields,
                  evidence=[[item.identity,n] for n in [report['trial']]+[e.number for e in events]],
                  flags=[type(x) is bool for x in events[0].data['inputs']],
                  controls=report['evidence'],path=[],order=list(range(len(fields))))
    return dict(concept=digest([version(rule),item.identity,report['trial'],rule]),
                rule=rule,origins=[origin])


def logical_lesson(entry,flags):
    """В другое задание переносится логическая связь. Числовой порог остаётся местным."""
    op = entry['rule']
    origin, = entry['origins']
    fields = origin['fields']
    if op['kind']=='composition':
        from state_search import logical_tables
        for name,table in logical_tables(op):
            yield 'bits',origin['title'],['слева от '+name,'справа от '+name],table,origin['evidence']
        return
    if op['kind']=='regions':
        return
    if op['kind']=='count':
        if len(fields)>4:
            return
        table = {x:apply(op,x) for x in bits(len(fields))}
    else:
        fields = ['результат сравнения']+[a for a,b in zip(fields,flags) if b]
        if len(fields)<2:
            return
        table = dict(zip(bits(len(fields)),op['table']))
    yield 'bits',origin['title'],fields,table,origin['evidence']


def guidance(entries,n):
    hints = set()
    for entry in entries:
        rule = entry['rule']
        if rule['kind']=='split' and len(rule['weights'])==n:
            for w in permutations(rule['weights']):
                hints.add((tuple(k*w[0] for k in w),rule['absolute']))
    return hints


def diagnosed(memory,item,events,old,library,entries,record):
    flags = tuple(type(x) is bool for x in events[0].data['inputs'])
    fields = old['fields']
    facts = {tuple(e.data['inputs']):e.data['outcome'] for e in events}
    ids = {tuple(e.data['inputs']):e.number for e in events}
    if old['mode']=='expression':
        import state_search
        report = state_search.find(facts,ids)
    else:
        report = find(flags,facts,library.bank,guidance(entries,flags.count(False)))
        if report['stage']=='outside' and flags.count(False)>=2:
            import state_ranges
            report = dict(state_ranges.find(flags,facts,ids),witness=report['witness'])
    if 'method' in report:
        details = {k:report.pop(k) for k in list(report)
                   if k not in ('stage','witness','question','checks','rule')}
        report['expansion'] = details
    report['prior'] = old['status']
    if 'witness' in report:
        report['witness'] = [ids[x] for x in report['witness']]
    q = report.pop('question',None)
    if q is not None:
        report['question'] = dict(zip(fields,q))
    checks = report.pop('checks',[])
    if report['stage']=='test':
        if not record:
            return dict(report,stage='candidate')
        if 'expansion' in report:
            previous = current(item,events)
            if previous and previous['stage']=='withdrawn':
                report['withdrawn'] = previous['trial']
                for k in ('refutation','scope_change'):
                    if k in previous:
                        report[k] = previous[k]
        return freeze(memory,item,old,report,checks)
    return report


def freeze(memory,item,old,report,checks):
    rule,fields = report['rule'],old['fields']
    controls = [dict(inputs=list(x),expected=apply(rule,x)) for x in checks]
    d = dict(report,policy=version(rule),version=old['version'],mode=old['mode'],
             target=old['target'],fields=fields,controls=controls,executable=False)
    memory.add(item.identity,'concept_trial',d)
    # Повторно читаем именно зафиксированный план, включая номера исходных событий.
    latest = memory.get(item.identity)
    now = [e for e in latest.active('analog_fact') if e.term==d['version']]
    if [e.number for e in now]!=d['target']:
        raise ValueError('changed trial basis')
    return current(latest,now)



def renew(memory,item,events,old,review):
    # Даже если свежих комбинаций больше нет, старый допуск приостанавливается.
    flags = tuple(type(x) is bool for x in events[0].data['inputs'])
    data = {tuple(e.data['inputs']):e.data['outcome'] for e in events}
    rule = review['rule']
    checks = fresh(flags,data,rule)
    entry = dict(stage='test' if checks else 'no_test',prior=review['prior'],
                 previous=review['trial'],rule=rule,witness=review['witness'],
                 extensions=review['extensions'])
    if 'expansion' in review:
        entry['expansion'] = review['expansion']
    pending = freeze(memory,item,old,entry,checks)
    if not checks:
        pending = dict(stage='no_test',withdrawn=review['trial'],prior=review['prior'])
    return overlay(old,pending,None)


def overlay(old,report,x):
    """Проверенное правило действует только здесь. Старая аналогия хранится отдельно."""
    result = dict(old,gap=report)
    if report['stage']=='verified':
        prediction = apply(report['rule'],x) if x is not None else None
        if x is not None and prediction is None:
            return dict(result,gap=dict(report,stage='out_of_scope'),status='withheld',
                        prediction=None,question=None,executable=False)
        if x is not None and (old['status']=='ambiguous' or
                              (old['status']=='hypothesis' and prediction!=old['prediction'])):
            return dict(result,gap=dict(report,stage='disagreement'),status='ambiguous',
                        prediction=None,question=dict(zip(old['fields'],x)),executable=False)
        fields = ('fields','mode','inputs','target','version')
        return dict({k:old[k] for k in fields},gap=report,policy=version(report['rule']),
                    status='mapped' if x is None else 'hypothesis',
                    prediction=prediction,question=None,executable=False)
    return dict(result,prediction=None,question=report.get('question'),
                status=report['prior'] if report['stage']=='test' else old['status'])


def diagnosis(report):
    status = report['status']
    if report.get('gap'):
        d = report['gap']
    elif status=='conflict':
        d = dict(stage='conflict',conflicts=report['conflicts'],question=report['question'],
                 witnesses=report['witnesses'])
    elif status in ('ambiguous','mapped','hypothesis','observed'):
        d = dict(stage='distinguish_known' if status=='ambiguous' else 'known',
                 question=report.get('question'))
    else:
        d = dict(stage={'unknown':'examples','need_contrast':'contrast'}.get(status,status))
    return dict(d,status=status,fields=report.get('fields',[]),target=report.get('target',[]),
                executable=False)
