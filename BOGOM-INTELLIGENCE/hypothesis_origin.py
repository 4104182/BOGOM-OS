# SPDX-License-Identifier: AGPL-3.0-only
"""Два совпадающих видимых описания с разными последствиями на двух опорах."""
from dataclasses import asdict,replace

from information_memory import Reading, Scope
from information_search import label
from hypothesis_memory import Effect, VERSION, case, stop, design
from semantic_memory import digest


def matched(a,b):
    return (a.scope.subject!=b.scope.subject and a.scope.mount!=b.scope.mount and a.ticket!=b.ticket
            and replace(a.scope,subject=b.scope.subject,mount=b.scope.mount)==b.scope)


def observations(api,owner,example):
    """По одному исходному наблюдению из законченного опыта, включая несовпадение.
    Показания при изменённых условиях и результаты прежнего переноса сюда не попадают.
    """
    term = digest([VERSION,owner.identity,example['base'],None])
    for pos,item in enumerate(api.memory.find(term,'hypothesis_start',limit=64)):
        setup = item.active('hypothesis_start')[0].data
        endings = item.active('hypothesis_result')
        result = endings[0].data if endings else {}
        stable = result.get('status') in ('effects','unchanged','unexplained','restricted','budget')
        initial = result.get('status')=='changed_baseline' and result['spent']==1
        if setup['basis']!=example['basis'] or not (stable or initial):
            if not pos:
                return
            continue
        retired = {e.data['index'] for e in item.active('hypothesis_withdraw')}
        for event in reversed(item.active('hypothesis_trial')):
            d = event.data
            if d['index'] in retired or d['status'] not in ('accepted','changed_baseline'):
                continue
            raw = d['records'][0]['response']
            reading = dict(raw['reading'])
            reading['scope'] = Scope(**reading['scope'])
            if raw.get('at_outcome') is True:
                yield Effect(Reading(**reading),tuple(map(tuple,raw['applied'])),
                             raw['isolated'],True),(item.identity,d['index'])
            break
        else:
            if not pos:
                return


def discover(api,name,read,roots,values,extra_mount,budget,*,anchor=None):
    owner,example = case(api.memory,name,values,paired=True)
    if not owner:
        return example
    records = list(observations(api,owner,example))
    # Объясняем последнее наблюдение. Не заменяем его удобной парой из прошлого.
    if not records:
        return stop('no_observations')
    newest,source = records[0]
    if anchor is not None and source[0]!=anchor:
        return stop('changed')
    opposite = False
    for other,reference in records[1:]:
        if newest.reading.value==other.reading.value:
            continue
        opposite = True
        if matched(newest.reading,other.reading):
            left,right = newest,other
            if bool(left.reading.value)!=example['archive'][0]:
                left,right = right,left
            return separate(api,name,left,right,read,roots=roots,values=example['base'],
                            extra_mount=extra_mount,budget=budget,
                            dependencies=(source,reference),basis=example['basis'])
    return stop('unmatched' if opposite else 'no_contrast')


def separate(api,name,left,right,read,*,roots,values=None,extra_mount=None,budget=16,
             dependencies=(),basis=None):
    owner,example = case(api.memory,name,values,paired=True)
    if not owner:
        return example
    if basis is not None and basis!=example['basis']:
        return stop('stale')
    for sample in (left,right):
        if (type(sample) is not Effect or type(sample.reading) is not Reading
                or type(sample.reading.scope) is not Scope
                or type(sample.reading.value) is not int or sample.reading.value not in (0,1)
                or not label(sample.reading.root) or not label(sample.reading.ticket)):
            raise ValueError('invalid original observation')
        if sample.reading.linked is not True:
            return stop('unbound')
        if sample.at_outcome is not True:
            return stop('proxy')
        if sample.applied!=tuple(example['base'].items()) or any(type(v) is not bool for _,v in sample.applied):
            return stop('wrong_action')
    a,b = left.reading,right.reading
    if not matched(a,b):
        return stop('unmatched')
    if bool(a.value)!=example['archive'][0]:
        return stop('changed_baseline')
    if a.value==b.value:
        return stop('no_contrast')
    if extra_mount is not None and (not label(extra_mount) or extra_mount in (a.scope.mount,b.scope.mount)):
        raise ValueError('reused mount')
    # Варианты строятся на общих основаниях. Скрытыми факторами здесь
    # выступают две изменившиеся координаты происхождения записи.
    data = design(dict(base={'крепление':False,'предмет':False},basis=example['basis'],
                       archive={0:bool(a.value),3:bool(b.value)}),(),'effects')
    data['pair'] = dict(left=asdict(left),right=asdict(right),conditions=example['base'],
                        subject=b.scope.subject,mount=b.scope.mount,extra_mount=extra_mount)
    data['dependencies'] = dependencies
    return api._run(owner,data,a.scope,read,roots,budget)


def bind(batch,pair,extra=False):
    result = []
    for req in batch:
        flags = dict(req.values)
        scope = replace(req.scope,
            subject=pair['subject'] if flags['предмет'] else req.scope.subject,
            mount=pair['extra_mount'] if extra else pair['mount'] if flags['крепление'] else req.scope.mount)
        result.append(replace(req,scope=scope,values=tuple(pair['conditions'].items())))
    return result


def origin(measured,baseline):
    # Первый разряд меняет опору, второй — предмет. Даже полная таблица
    # не отличает свойство экземпляра от взаимодействия на всех данных опорах.
    if measured[3]==baseline:
        return 'not_reproduced'
    if measured[1]==baseline and measured[2]!=baseline:
        return 'subject'
    if measured[1]!=baseline and measured[2]==baseline:
        return 'mount'
    return 'interaction'
