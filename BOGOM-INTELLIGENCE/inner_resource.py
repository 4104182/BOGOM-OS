# SPDX-License-Identifier: AGPL-3.0-only
"""Что обеспечила подготовка к заданному действию на виртуальной копии."""
from information_memory import Scope
from information_search import label
from inner_goals import binding
from inner_memory import hold, add
from inner_model import forecast, Pause
from inner_progress import Examination
from inner_return import waiting
from semantic_memory import digest, encode

VERSION = 'world-resource/1'


def assess(rows,chosen):
    """Три простых объяснения. Среди одинаковых результатов предпочитаем короткий путь."""
    rules = {}
    for field in ('effect','indicator','points'):
        def value(r):
            return r[field],-len(r['word'])
        best = value(max(rows,key=value))
        rules[field] = [r['word'] for r in rows if value(r)==best]
    possible = [k for k,words in rules.items() if chosen in words]
    verdict = 'ambiguous' if len(possible)>1 else possible[0] if possible else 'unexplained'
    selected = next(row for row in rows if row['word']==chosen)
    return dict(rules=rules,compatible=possible,verdict=verdict,
                direct=rows[0]['effect'],selected=selected['effect'],
                restored=not rows[0]['effect'] and selected['effect'])


def outcome(word,frames,fields):
    # Индикатор и очки видны перед рабочим действием, эффект измеряется после него.
    effect,indicator,points = fields
    return dict(word=list(word),effect=frames[-1][effect],indicator=frames[-2][indicator],
                points=frames[-2][points])


def prepare(api,episode,scope,*,work,effect,indicator,points,budget=128):
    if type(scope) is not Scope:
        return hold('changed')
    fields = [effect,indicator,points]
    if (not all(label(s) for s in fields+[work]) or len(set(fields))!=3
            or type(budget) is not int or not 0<=budget<=8192):
        raise ValueError('invalid resource comparison')
    row,setup,samples = api._load(episode,scope,current=True)
    if row['status']!='model':
        return hold(row['status'])
    if waiting(api,episode)[0]:
        return hold('task_pending')
    mission = row.get('mission')
    if (not mission or mission['kind']!='verification' or not mission['observed']
            or mission['external']!='matched' or not row.get('review')):
        return hold('unverified_task')
    task = mission['proposal']['task']
    chosen = mission['word']
    if (not 1<=len(chosen)<=2 or chosen[-1]!=work or work in chosen[:-1] or task['limit']<2
            or task['after'] or task['via'] or task['preserve'] or task['simultaneous']
            or encode(task['goal'])!=encode({effect:True})):
        return hold('different_task')
    model = row['model']
    if any(type(samples[()].get(k)) is not t for k,t in zip(fields,(bool,bool,int))):
        return hold('missing_observation')
    if api.skill(episode)['status']!='available':
        return hold('basis_changed')
    # На каждом старте сначала доступен сам ход, затем варианты с одной подготовкой.
    menu = [(work,)]+[(a,work) for a in model['actions'] if a!=work]
    if len(menu)<2:
        return hold('no_alternative')
    rows = []
    for w in menu:
        frames = [s['frame'] for s in forecast(model,w,samples)]
        rows.append(outcome(w,frames,fields))
    cost = sum(3*(1+len(w)) for w in menu)
    if budget<cost:
        return hold('budget',needed=cost)
    return hold('planned',version=VERSION,source=episode,scope=setup['scope'],
                model=digest(model),fields=fields,chosen=chosen,reference=mission['reference'],
                forecasts=rows,expected=assess(rows,chosen),cost=cost,observed=False,localised=False)


class Contrast(Examination):
    slot = 'resource'

    def __init__(self,api,plan,reference):
        self.api = api
        self.reference = reference
        self.report = dict(proposal=plan,observed=False,executable=False,localised=False)

    def inspect(self,study):
        p = self.report['proposal']
        ref = self.reference
        study.record('inner_intention',dict(proposal=p,reference=dict(root=ref.root,
                     independent=ref.independent,current=ref.current,paired=ref.paired)))
        check = dict(study.samples)
        rows = []
        for before in p['forecasts']:
            w = tuple(before['word'])
            trace = study.collect(w,'contrast',forecast(study.current,w,study.samples))
            if encode(trace)!=encode(self.external(study,w)):
                raise Pause('reference_conflict')
            # Даже после согласия трёх отчётов проверяем общие префиксы и исходный опыт.
            add(check,w,trace)
            if self.api.skill(p['source'])['status']!='available':
                raise Pause('basis_changed')
            rows.append(outcome(w,trace,p['fields']))
            study.trials += 1
            study.pending = study.reason = None
        differences = [i for i,(a,b) in enumerate(zip(p['forecasts'],rows)) if a!=b]
        self.report.update(observed=True,rows=rows,differences=differences,
                           **assess(rows,p['chosen']))


def verify(api,episode,scope,read,*,reference=None,**options):
    if not callable(read):
        raise ValueError('invalid resource observer')
    p = prepare(api,episode,scope,**options)
    if p['status']!='planned':
        return dict(p,spent=0)
    current,setup,samples = api._load(episode,scope,current=True)
    if current['status']!='model' or digest(current['model'])!=p['model']:
        return hold('basis_changed',spent=0)
    roots = tuple(setup['roots'])
    status = binding(reference,read,roots)
    if status!='pending' or reference.root!=p['reference']:
        return hold('reference_unverified',external='changed' if status=='pending' else status,spent=0)
    item = api.memory.get(episode)
    result = api._run(item.origin['title'],scope,setup['actions'],read,roots,p['cost'],
                      setup['depth'],prior=(episode,current['model'],samples),
                      audit=Contrast(api,p,reference))
    if result['status']!='model':
        # Отзыв предка во время чтения закрывает данные, но не отменяет расходы.
        recorded = api.memory.get(result['episode']).active('inner_result')
        return hold(result['status'],episode=result['episode'],spent=recorded[0].data['spent'])
    return last(api,result['episode'],scope)


def last(api,episode,scope):
    if type(scope) is not Scope:
        return hold('changed')
    row,_,_ = api._load(episode,scope,current=True)
    if row['status']!='model':
        return hold(row['status'])
    check = row.get('resource')
    if not check or not check['observed']:
        return hold('no_comparison')
    if api.skill(check['proposal']['source'])['status']!='available':
        return hold('basis_changed',spent=row['spent'])
    return hold('compared',episode=episode,report=check,spent=row['spent'],
                conditional=True,localised=False)
