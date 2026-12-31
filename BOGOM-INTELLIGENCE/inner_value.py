# SPDX-License-Identifier: AGPL-3.0-only
"""Переоценка последствий проверенного навыка в неизменной модели мира."""
from itertools import product

from information_memory import Scope
from inner_memory import hold
from inner_model import MAX_PATH, frame, path, simulate
from inner_return import waiting
from semantic_memory import digest


def scale(values,kind):
    """Пары сохраняют различие между истинностью, числом и строкой."""
    if type(values) not in (tuple,list) or not 1<=len(values)<=32:
        raise ValueError('invalid outcome values')
    weights = {}
    for pair in values:
        if type(pair) not in (tuple,list) or len(pair)!=2:
            raise ValueError('invalid outcome entry')
        outcome,weight = pair
        if (type(outcome) is not kind or type(weight) is not int or abs(weight)>10**9
                or outcome in weights):
            raise ValueError('ambiguous outcome or value')
        frame(dict(outcome=outcome))
        weights[outcome] = weight
    return weights


def revalue(api,episode,scope,values,*,after=(),limit=1):
    """Только условный расчёт. Смена шкалы не переписывает причину прежнего выбора."""
    if type(scope) is not Scope:
        return hold('changed')
    row,setup,samples = api._load(episode,scope,current=True)
    if row['status']!='model':
        return hold(row['status'])
    if waiting(api,episode)[0]:
        return hold('task_pending')
    mission = row.get('mission')
    if (not mission or mission['kind']!='verification' or not mission['observed']
            or mission['external']!='matched' or not row.get('review')):
        return hold('unverified_task')
    if api.skill(episode)['status']!='available':
        return hold('basis_changed')
    task = mission['proposal']['task']
    if (len(task['goal'])!=1 or task['after'] or task['via'] or task['preserve']
            or task['simultaneous'] or row.get('groups')):
        return hold('different_task')
    field,wanted = next(iter(task['goal'].items()))
    trained = tuple(mission['word'])
    model = row['model']
    prefix = path(model['actions'],after)
    if type(limit) is not int or not 1<=limit<=4 or len(prefix)+limit>MAX_PATH:
        raise ValueError('invalid revaluation horizon')
    if len(trained)>limit:
        return hold('short_horizon',needed=len(trained))
    weights = scale(values,type(wanted))

    def predict(word):
        full = prefix+word
        _,point = list(simulate(model,full))[-1]
        value = point[field]
        return dict(actions=list(word),outcome=value,weight=weights.get(value),seen=full in samples)

    def shortest(rows):
        if not rows:
            return []
        length = min(len(r['actions']) for r in rows)
        return [r for r in rows if len(r['actions'])==length]

    # Даже если при старой задаче был один кратчайший путь, при новой шкале
    # его могут заменить несколько равноценных действий.
    idle = predict(())
    options = [predict(w) for n in range(1,limit+1) for w in product(model['actions'],repeat=n)]
    missing = {p['outcome'] for p in [idle]+options if p['weight'] is None}
    if wanted not in weights:
        missing.add(wanted)
    if missing:
        return hold('missing_values',field=field,missing=sorted(missing))
    repeat = next(p for p in options if tuple(p['actions'])==trained)
    keep = shortest([p for p in options if p['outcome']==wanted])
    score = max(p['weight'] for p in options)
    baseline = max(0,idle['weight'])
    choices = shortest([p for p in options if p['weight']==score and score>baseline])
    return hold('revalued',episode=episode,scope=setup['scope'],model=digest(model),
                field=field,after=list(prefix),limit=limit,values=list(map(list,values)),
                original=dict(actions=list(trained),outcome=wanted,weight=weights[wanted]),
                repeat=repeat,keep_goal=keep,idle=idle,choices=choices,
                verdict='stop' if not choices else 'tie' if len(choices)>1 else 'choose',
                best_value=max(baseline,score),evaluated=len(options),
                repeat_optimal=repeat in choices,goal_optimal=any(c in keep for c in choices),
                same_action_new_outcome=repeat in choices and repeat['outcome']!=wanted,
                conditional=True,observed=False,localised=False)
