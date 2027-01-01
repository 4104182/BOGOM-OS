# SPDX-License-Identifier: AGPL-3.0-only
"""Ограниченные выводы о копии конкретной формы. Источник, план и результат разделены."""
import json

import facet_memory
import facet_programs as lab
import semantic_grounding as ground
from semantic_memory import digest
import shape_causes as model


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")


def _inputs(memory, item):
    import solids
    if not item or item.origin['source']['kind'] not in ('display','scene'):
        raise ValueError('missing confirmed shape')
    raw = ground.for_display(item, memory.path.parent)
    if not raw:
        raise ValueError('no original geometry')
    parts = json.loads(raw, parse_constant=_reject_json_constant)['parts']
    return parts,solids.mesh(parts)


def _event(item, kind, term):
    rows = [e for e in item.active(kind) if e.term==term]
    if len(rows)>1:
        raise ValueError('ambiguous intervention')
    return rows[0] if rows else None


def _record(memory, owner, subject, plan, run, replay):
    term = model.VERSION + '/' + plan['kind'] + '/' + str(plan.get('size',0))
    stamp = dict(version=term, owner=owner.identity, subject=subject.identity,
                 geometry=subject.origin['visual']['geometry'], plan=plan)
    first = _event(owner,'cause_plan',term)
    last = _event(owner,'cause_result',term)
    if not first:
        if last or replay:
            raise ValueError('missing intervention plan')
        memory.add(owner.identity,'cause_plan',stamp)
        first = _event(memory.get(owner.identity),'cause_plan',term)
    if not first or first.data!=stamp:
        raise ValueError('changed intervention scope')
    reference = digest([first.number,stamp])
    if not last and not replay:
        result = run()
        memory.add(owner.identity,'cause_result',dict(
            version=term,reference=reference,observation=result,executable=False))
        last = _event(memory.get(owner.identity),'cause_result',term)
    if (not last or last.number<=first.number or last.data['reference']!=reference
            or last.data['executable'] is not False):
        raise ValueError('missing intervention evidence')
    result = last.data['observation']
    if result['executable'] is not False or (replay and result!=run()):
        raise ValueError('invalid intervention replay')
    return result


def route(memory, identity, size=20, *, replay=False):
    item = memory.get(identity)
    parts,_ = _inputs(memory,item)
    plan = model.route_plan(parts,size)
    return _record(memory,item,item,plan,lambda:model.passage(parts,plan),replay)


def relation(memory, identity, *, replay=False):
    """Проверяем одну опорную форму из серии, по которой получена гипотеза."""
    owner = memory.get(identity)
    if not owner:
        raise ValueError('missing episode')
    row = facet_memory._row(owner)
    if not row or not row['plan']['link']:
        return None
    link = row['plan']['link']
    if link['examples'] != row['plan']['examples'] or link['examples'][-1] != identity:
        raise ValueError('misbound relation')
    samples = []
    for example in link['examples']:
        present = memory.get(example)
        record = facet_memory._row(present) if present else None
        if not record or record['number']>row['number']:
            raise ValueError('invalid chronology')
        samples.append(record)
    if lab.select(samples)['link'] != {k:v for k,v in link.items() if k!='examples'}:
        raise ValueError('relation no longer supported')
    def reserve(i):
        return min(lab.interval(samples[i]['scan'],link[k]['axes'])[0]-link[k]['cut']
                   for k in ('source','target'))
    chosen = max(link['positive'],key=reserve)
    subject = samples[chosen]['item']
    _,mesh = _inputs(memory,subject)
    plan = model.link_plan(mesh,link)
    plan['evidence'] = [r['number'] for r in samples]
    return _record(memory,owner,subject,plan,
                   lambda:model.contrast(mesh,{k:v for k,v in plan.items() if k!='evidence'}),replay)


def study(memory, identity):
    item = memory.get(identity)
    if not item or item.origin['source']['kind'] not in ('display','scene'):
        return
    route(memory,identity)
    relation(memory,identity)
