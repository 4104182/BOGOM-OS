# SPDX-License-Identifier: AGPL-3.0-only
"""Различение двух объяснений выбора на исходной виртуальной копии."""
from dataclasses import asdict, dataclass
from itertools import combinations
from json import loads
from secrets import token_hex

from information_memory import Scope
from information_search import label
from inner_criterion import rank
from inner_memory import hold
from inner_practice import prepare, price
from inner_return import waiting
from inner_scene import current
from inner_skills import Index
from inner_study import candidates
from semantic_memory import digest, encode, key

VERSION = 'world-reason/1'


@dataclass(frozen=True)
class ChoiceReport:
    """Свидетельство одного опыта. Пустая программа означает наблюдавшуюся остановку."""
    ticket: str
    episode: str
    scope: Scope
    root: str
    probe: tuple
    frames: tuple
    word: tuple
    at_choice: bool = False
    same_snapshot: bool = False
    same_conditions: bool = False
    independent: bool = False


def explain(offers,previous,budget,fee):
    result = rank(offers,previous,budget,fee)
    available = [o for o in offers if o['word'] in result['affordable']]
    if not available:
        reason = 'stop'
    elif len(available)==1:
        reason = 'only_option'
    else:
        useful = [o for o in available if o['resolved']==result['resolved']]
        cheapest = [o for o in useful if o['frames']+fee*int(
            previous is not None and o['word'][0]!=previous)==result['cost']]
        if len(useful)==1:
            reason = 'gain'
        elif len(cheapest)==1:
            reason = 'cost'
        elif len(result['best'])==1:
            reason = 'continuation'
        else:
            reason = 'order'
    return dict(result,reason=reason)


def options(a,b,probes,budget,fee):
    """Перебор нулевого вмешательства и известных одиночных проб до наблюдения."""
    checks = []
    for probe in [(),*probes]:
        paid = price(probe) if probe else 0
        forecasts = [explain(h['offers'],probe[0],budget,fee) if probe else h['initial']
                     for h in (a,b)]
        words = [f['word'] or [] for f in forecasts]
        costs = [paid+(f['cost'] or 0) for f in forecasts]
        checks.append(dict(probe=list(probe),paid=paid,words=words,costs=costs,
                           cost=max(costs),different=words[0]!=words[1]))
    return checks


def live(index,plan):
    return (current(index,plan['episode']) and
            all(index.basis(i) for h in plan['hypotheses'] for i in h['sources']))


def record(api,plan,head):
    e = plan['episode']
    with api.memory.transaction(True) as db:
        item,top = api.memory._read(db,e)
        if head!=item.events[-1].number or not live(Index(api.memory,db),plan):
            return hold('basis_changed')
        if item.active('inner_reason'):
            return hold('already_recorded')
        data = dict(plan,ticket=token_hex(16))
        api.memory._append(db,e,top,'inner_reason',digest(data),data)
    return hold('recorded',plan=data,spent=0,observed=False,conditional=True)


def plan(api,episode,scope,*,examples=None,alternative=None,programs=None,probes=None,
         budget=32,switch_cost=0,horizon=3,probe_budget=4,total_budget=8196,save=False):
    """Зафиксировать предсказания заранее. Сам расчёт никогда не вызывает устройство."""
    if (type(save) is not bool or type(horizon) is not int or not 2<=horizon<=4 or
            any(type(n) is not int or not 0<=n<=8192 for n in (budget,switch_cost,probe_budget))
            or type(total_budget) is not int or not 0<=total_budget<=8196
            or (examples is None)!=(alternative is None)):
        raise ValueError('invalid reason options')
    if type(scope) is not Scope:
        return hold('changed')
    item = api.memory.get(episode) if type(episode) is str and episode else None
    if not item or item.origin['source']['kind']!='inner_world':
        return hold('unknown')
    head = item.events[-1].number
    guard = prepare(api,episode,scope,programs=[],budget=budget)
    if guard['status']!='covered':
        return hold(guard['status'])
    if waiting(api,episode)[0]:
        return hold('task_pending')
    row,setup,samples = api._load(episode,scope,current=True)
    if row['status']!='model':
        return hold(row['status'])
    actions = row['model']['actions']
    if probes is None:
        probes = [a for a in actions if (a,) in samples]
    if (type(probes) not in (tuple,list) or any(type(a) is not str or a not in actions
            for a in probes) or len(set(probes))!=len(probes)):
        raise ValueError('invalid interventions')
    if any((a,) not in samples for a in probes):
        return hold('unseen_probe')
    # В автоматическом режиме ищем пару объяснений одного и того же первого шага.
    automatic = examples is None
    if automatic:
        ids = [i for i,_ in candidates(api,episode,row,samples,None)[1:]]
        banks = list(combinations(ids,2))
        if len(ids)>2:
            banks.append(ids)
    else:
        banks = [examples,alternative]
    hypotheses = []
    for bank in banks:
        p = api.explain_session(episode,scope,steps=1,budget=8192,switch_cost=0,
                                horizon=horizon,programs=programs,examples=bank)
        if p['status']!='planned':
            if automatic and p['status'] in ('no_alternative','no_dispute','no_separator'):
                continue
            return hold(p['status'])
        if p['explanation']['limited']:
            if automatic:
                continue
            return hold('limited_menu')
        offers = p['explanation']['offers']
        initial = explain(offers,p['previous'],budget,switch_cost)
        hypotheses.append(dict(sources=p['sources'][1:],offers=offers,programs=sorted(p['programs']),
                               initial=initial))
    pairs = []
    for a,b in combinations(hypotheses,2):
        if a['programs']!=b['programs']:
            if automatic:
                continue
            return hold('different_menu')
        x,y = a['initial'],b['initial']
        if automatic and (not x['word'] or x['word']!=y['word'] or a['offers']==b['offers']):
            continue
        tests = options(a,b,[(k,) for k in probes],budget,switch_cost)
        possible = [t for t in tests if t['different']]
        allowed = [t for t in possible if t['paid']<=probe_budget and t['cost']<=total_budget]
        best = min(allowed or possible,key=lambda t:(t['cost'],t['paid'],t['probe']),default=None)
        pairs.append(((not allowed,not possible,best['cost'] if best else 0,
                       x['reason']==y['reason']),a,b,tests,best))
    if not pairs:
        return hold('no_contrast',spent=0)
    (over,none,_,_),a,b,tests,best = min(pairs,key=lambda v:v[0])
    data = dict(version=VERSION,episode=episode,scope=setup['scope'],model=guard['model'],
                roots=setup['roots'],budget=budget,switch_cost=switch_cost,horizon=horizon,
                probe_budget=probe_budget,total_budget=total_budget,automatic=automatic,
                pairs=len(pairs),hypotheses=[a,b],tests=tests,selected=None if over else best,
                minimum=best['cost'] if best else None,distinct=sum(t['different'] for t in tests))
    if not over:
        probe = tuple(best['probe'])
        data['expected'] = [samples[()],samples[probe]] if probe else []
        if save:
            return record(api,data,head)
    with api.memory.transaction() as db:
        index = Index(api.memory,db)
        if index.get(episode).events[-1].number!=head or not live(index,data):
            return hold('basis_changed')
    status = 'indistinguishable' if none else 'budget' if over else 'planned'
    return hold(status,plan=data,spent=0,observed=False,conditional=True)


def check(plan,report):
    if report is None:
        return 'missing'
    if (type(report) is not ChoiceReport or not label(report.root) or not key(report.root) or
            type(report.independent) is not bool or
            type(report.scope) is not Scope or type(report.probe) is not tuple or
            type(report.word) is not tuple or not all(label(a) for a in report.word) or
            len(report.word)>=plan['horizon'] or type(report.frames) is not tuple):
        return 'invalid'
    if (plan['ticket']!=report.ticket or plan['episode']!=report.episode or
            plan['scope']!=asdict(report.scope) or tuple(plan['selected']['probe'])!=report.probe):
        return 'wrong_event'
    if (report.at_choice is not True or report.same_snapshot is not True
            or report.same_conditions is not True):
        return 'unbound'
    try:
        if encode(plan['expected'])!=encode(report.frames):
            return 'probe_changed'
    except (TypeError,ValueError):
        return 'invalid'
    return 'accepted'


def assess(plan,report,reference):
    main,other = check(plan,report),check(plan,reference)
    observed = main=='accepted'
    word = list(report.word) if observed else None
    data = dict(observed=observed,word=word,primary=main,reference=other,
                reports=[asdict(r) if status=='accepted' else None
                         for r,status in ((report,main),(reference,other))],
                compatible=[0,1],within_pair=None)
    if not observed:
        status = main
    elif other!='accepted':
        status = 'unverified'
    elif (reference.independent is not True or
          key(reference.root) in {key(s) for s in [report.root,*plan['roots']]}):
        status = 'shared_source'
    elif reference.word!=report.word:
        status = 'disagreement'
    elif word not in plan['selected']['words']:
        status = 'outside_pair'
        data['compatible'] = []
    else:
        status = 'distinguished'
        i = plan['selected']['words'].index(word)
        data.update(compatible=[i],within_pair=i)
    return dict(data,status=status)


def outcome(api,episode,scope,*,report=None,reference=None,save=False):
    """Только первое предъявление. После отказа подстановка более удобного ответа запрещена."""
    if type(scope) is not Scope:
        return hold('changed')
    item = api.memory.get(episode) if type(episode) is str and episode else None
    if not item or item.origin['source']['kind']!='inner_world':
        return hold('unknown')
    row,_,_ = api._load(episode,scope,current=True)
    if row['status']!='model':
        return hold(row['status'])
    head = api.memory.get(episode).events[-1].number
    if waiting(api,episode)[0]:
        return hold('task_pending')
    with api.memory.transaction(save) as db:
        item,top = api.memory._read(db,episode)
        entries = item.active('inner_reason')
        if not entries:
            return hold('no_prediction')
        entry, = entries
        plan = entry.data
        if (head!=item.events[-1].number or entry.term!=digest(plan) or plan['version']!=VERSION
                or plan['episode']!=episode or plan['scope']!=asdict(scope)
                or digest(row['model'])!=plan['model'] or not live(Index(api.memory,db),plan)):
            return hold('basis_changed')
        old = item.active('inner_reason_result')
        if old:
            if save:
                return hold('already_assessed')
            if old[0].number<=entry.number or old[0].term!=entry.term:
                return hold('basis_changed')
            data = old[0].data
        elif save:
            data = loads(encode(assess(plan,report,reference)))
            api.memory._append(db,episode,top,'inner_reason_result',entry.term,data)
        else:
            return hold('pending',plan=plan,observed=False,conditional=True)
    return hold(plan=plan,conditional=True,localised=False,interest=None,**data)
