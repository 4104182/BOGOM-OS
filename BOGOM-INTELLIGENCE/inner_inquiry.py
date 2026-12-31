# SPDX-License-Identifier: AGPL-3.0-only
"""Основание вопроса — разные последствия на пути к отложенной цели."""
from inner_goals import binding
from inner_memory import hold
from inner_model import MAX_PATH, simulate
from inner_practice import commit, price
from inner_return import choose, waiting, run as return_one
from inner_route import route
from inner_study import candidates, Study, VERSION
from semantic_memory import digest, encode


def witness(model,other,groups,samples,spec):
    """Ищем первый конфликт именно в условиях поручения на предлагаемом пути."""
    proposed = route(other,groups,samples,spec,[])
    if proposed['status']!='plan':
        return None
    branch = tuple(spec['after']+proposed['actions'])
    fields = sorted({k for frame in [spec['goal'],spec.get('preserve') or {}]+spec['via'] for k in frame})
    for i,((_,old),(_,new)) in enumerate(zip(simulate(model,branch),simulate(other,branch))):
        for field in fields:
            if old[field]!=new[field]:
                return branch[:i],dict(field=field,current=old[field],alternative=new[field],
                                       path=list(branch))
    return None


def question(api,episode,scope,*,required=None,budget=512,examples=None,reference=None):
    decision = choose(api,episode,scope,budget=budget,required=required,reference=reference)
    if decision['status'] not in ('waiting','required_pending'):
        return decision
    row,setup,samples = api._load(episode,scope,current=True)
    if row['status']!='model':
        return hold(row['status'])
    models = candidates(api,episode,row,samples,examples)
    if models is None:
        return hold('example_unavailable')
    tasks,_ = waiting(api,episode)
    issues = []
    best = None
    for number,request in enumerate(decision['requests']):
        token = request['request']
        if required and token!=required:
            continue
        if request['status']!='no_plan':
            issues.append(request['status'])
            continue
        task = tasks[token]
        if task['reference'] is not None and (reference is None or reference.root!=task['reference']):
            issues.append('missing_reference')
            continue
        for source,other in models[1:]:
            option = witness(row['model'],other,row.get('groups',{}),samples,task['task'])
            if option is None:
                continue
            word,reason = option
            if not word or word in samples:
                continue
            rank = (price(word),number,len(reason['path']),word,source)
            if best is None or rank<best[0]:
                best = rank,word,dict(reason,source=source,request=token,goal=task['task']['goal'])
    if best is None:
        return hold(issues[0] if issues else 'no_question',requests=decision['requests'])
    rank,word,reason = best
    if rank[0]>budget:
        return hold('budget',needed=rank[0],requests=decision['requests'])
    branches = {}
    for source,model in models:
        frames = [y for _,y in simulate(model,word)]
        branches.setdefault(encode(frames),dict(frames=frames,sources=[]))['sources'].append(source)
    model = row['model']
    # Зафиксировать следующие шаги и контрольные ветви до наблюдения.
    checks = []
    for prefix in (word,()):
        for a in model['actions']:
            w = prefix+(a,)
            if w in samples or len(w)>MAX_PATH or w==word:
                continue
            predictions = [list(simulate(m,w))[-1][1] for _,m in models]
            checks.append(dict(actions=list(w),before=predictions[0],
                               disputed=len(set(map(encode,predictions)))>1))
    return hold('planned',choice='forecast',version=VERSION,episode=episode,scope=setup['scope'],
                model=digest(model),budget=budget,cost=rank[0],selected=[list(word)],
                paused=None,required=None,programs=[],reason=reason,branches=list(branches.values()),
                challenges=checks,conditional=True,observed=False,localised=False)


def run(api,episode,scope,read,*,required=None,budget=512,examples=None,reference=None,steps=4):
    if (type(steps) is not int or not 1<=steps<=16 or type(budget) is not int
            or not 0<=budget<=8192 or not callable(read)):
        raise ValueError('invalid inquiry limits')
    spent = 0
    history,completed = [],[]
    def stop(status,**details):
        return hold(status,episode=episode,spent=spent,steps=history,completed=completed,
                    localised=False,**details)
    for _ in range(steps):
        remaining = budget-spent
        p = question(api,episode,scope,required=required,budget=remaining,
                     examples=examples,reference=reference)
        if p['status'] not in ('ready','planned'):
            return stop('resolved' if completed and p['status']=='empty' else p['status'],next_plan=p)
        if reference is not None:
            roots = api.memory.get(episode).active('inner_start')[0].data['roots']
            if binding(reference,read,roots)!='pending':
                return stop('reference_unverified')
        if p['status']=='ready':
            token = p['selected']['request']
            d = return_one(api,episode,scope,read,required=token,reference=reference,budget=remaining)
            role = 'verification'
        else:
            token = p['reason']['request']
            d = commit(api,episode,scope,read,p,Study)
            role = 'question'
        episode = d.get('episode',episode)
        spent += d.get('spent',0)
        history.append(dict(role=role,episode=episode,request=token,spent=d.get('spent',0),
                            status=d['status']))
        if d['status']=='verified_on_copy':
            completed.append(token)
            if required:
                return stop('resolved')
        elif d['status'] not in ('checked','revised'):
            return stop(d['status'])
    return stop('step_limit' if waiting(api,episode)[0] else 'resolved')
