# SPDX-License-Identifier: AGPL-3.0-only
"""Агрегаты подтверждённых виртуальных опытов для локального BOGOM INTELLIGENCE."""
import json


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")
import os
import re
import tempfile
from pathlib import Path
import prior
from object_learning import prior_for, RIG
from physical_prediction import number

FORMAT='bogom.virtual-profiles/1'
NAME='virtual-profiles-v1.json'


def validate(item):
    if (type(item) is not dict or set(item)!={'code','model','samples','mass_kg','friction',
            'secant_stiffness_n_m','recovered_fraction','support_margin_m','geometry','tests'} or
            not isinstance(item['code'],str) or not re.fullmatch(r'[a-z0-9_~-]{1,64}',item['code']) or
            not isinstance(item['model'],str) or not re.fullmatch(r'[a-f0-9]{64}',item['model'])):
        raise ValueError('bad object reference')
    for key,limit in (('samples',100000000),('tests',10)):
        if type(item[key]) is not int or not 1<=item[key]<=limit:
            raise ValueError('bad count')
    number(item['mass_kg'],1e-6,1.)
    number(item['secant_stiffness_n_m'],.001,1e6)
    number(item['recovered_fraction'],0.,1.)
    number(item['support_margin_m'],.0005,1.)
    a,b=item['friction']
    if not number(a,0.,1.2)<number(b,0.,1.2) or b-a>.055:
        raise ValueError('bad bracket')
    if type(item['geometry']) is not list or len(item['geometry'])!=9:
        raise ValueError('bad dimensions')
    for i,x in enumerate(item['geometry']):
        number(x,1e-5 if i<3 else -1.,1.)
    return item


def summarize(rows):
    # Данные идут от новых к старым. Закрываем область после последней неудачи.
    cache={}
    blocked=set()
    for scope,status,payload in rows:
        if status!='placed':
            blocked.add(scope)
        if scope in blocked or not payload:
            continue
        key=json.loads(scope, parse_constant=_reject_json_constant)
        if key[8]!='fixture':
            continue
        result=json.loads(payload, parse_constant=_reject_json_constant)
        study=result.get('study')
        if not prior_for([study]) or not result.get('world',{}).get('confirmed_lift'):
            continue
        if scope in cache:
            cache[scope]['samples']+=1
        elif len(cache)<64:
            selected={k:study[k] for k in ('mass_kg','friction','recovered_fraction',
                      'secant_stiffness_n_m','support_margin_m','geometry')}
            cache[scope]=validate(dict(code=key[1],model=key[0],samples=1,
                                       tests=len(study['probes']),**selected))
    return list(cache.values())


def save(folder,profiles):
    folder=Path(folder)
    if folder.is_symlink() or (folder/NAME).is_symlink() or len(profiles)>64:
        raise ValueError('invalid profile location')
    folder.mkdir(exist_ok=True,parents=True,mode=0o700)
    doc=dict(schema=FORMAT,rig=RIG,source='virtual',command_ready=False,
             objects=[validate(row) for row in profiles])
    doc['digest']=prior.digest(doc)
    fd,name=tempfile.mkstemp(dir=folder,prefix='.virtual-')
    try:
        try:
            stream = os.fdopen(fd,'w')
        except BaseException:
            os.close(fd)
            raise
        with stream:
            json.dump(doc,stream,allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        if (folder/NAME).is_symlink():
            raise ValueError('invalid profile file')
        os.replace(name,folder/NAME)
    finally:
        Path(name).unlink(missing_ok=True)


def read(folder):
    folder=Path(folder)
    if folder.is_symlink():
        raise ValueError('invalid profile location')
    path=folder/NAME
    if path.is_symlink():
        raise ValueError('invalid profile file')
    if not path.exists():
        return []
    if not path.is_file() or path.stat().st_size>131072:
        raise ValueError('invalid profile file')
    doc=json.loads(path.read_bytes(), parse_constant=_reject_json_constant)
    if (type(doc) is not dict or doc.pop('digest',None)!=prior.digest(doc)
            or doc.get('schema')!=FORMAT or doc.get('rig')!=RIG or doc.get('source')!='virtual'
            or doc.get('command_ready') is not False or type(doc.get('objects')) is not list
            or len(doc['objects'])>64):
        raise ValueError('invalid object profiles')
    return [validate(row) for row in doc['objects']]


def report(folder,labels):
    try:
        profiles=read(folder)
    except (OSError,ValueError,TypeError,KeyError,RecursionError):
        return 'Не удалось проверить журнал виртуального стенда. Измерения пока недоступны.'
    if not profiles:
        return 'На виртуальном стенде пока нет подтверждённых измерений предметов.'
    lines=['На виртуальном стенде изучено образцов — '+str(len(profiles))+'. Последние измерения.']
    for p in profiles[:3]:
        lo,hi=p['friction']
        label=labels.get(p['code'],(p['code'],))[0]
        msg=(f"«{label}» — {p['mass_kg']*1000:.1f} г, коэффициент трения с накладкой "
             f"{lo:.2f}–{hi:.2f}, восстановление после сжатия {100*p['recovered_fraction']:.0f}%")
        lines.append(msg.replace('.',',')+'.')
    return ' '.join(lines)+' У реального предмета эти свойства нужно измерить заново.'
