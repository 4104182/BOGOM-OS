# SPDX-License-Identifier: AGPL-3.0-only
"""Отбор на отдельных формах и два закрытых испытания. Только виртуальные приборы."""
from causal_study import finite
from inquiry_fixture import ContactCell
from plan_evidence import digest
from skill_bench import sample
from skill_composition import LIMIT,distance
from skill_synthesis import consensus,execute,price,validate

PRACTICE=192
TRIALS=((2,96),(3,64))


def observe(books,policies,body,weights,rules,start,count,excluded=(),factory=ContactCell):
    """Формула получает только показания своих проб. Контрольные показания приходят позже."""
    for rule in rules:
        validate(rule)
    programs=sorted({w for rule in rules for w in rule['words']})
    seen=set(excluded)
    rows=[]
    for seed in range(start,start+count):
        cell=factory(body,seed,'skilltest'+str(seed))
        signals={w:cell.pulse(w) for w in programs}
        forecasts=[execute(rule,signals) for rule in rules]
        frozen=digest([signals,forecasts])
        facts={b:sample(k,policies.get(b),seed,factory) for b,k in books.items()}
        keys={f['key'] for f in facts.values()}
        if len(keys)!=1 or seen.intersection(keys) or any(keys & k.keys for k in books.values()):
            raise ValueError('reused skill example')
        seen.update(keys)
        predictions={b:distance(f['predicted'],weights) for b,f in facts.items()}
        observed={b:distance(f['observed'],weights) for b,f in facts.items()}
        trusted=all(f['independent'] and f['consistent'] and not f['command_ready'] for f in facts.values())
        costs={b:8+f['actions'] for b,f in facts.items()}
        rows.append(dict(key=next(iter(keys)),signals=signals,forecasts=forecasts,freeze=frozen,
                         original=predictions,truth=observed,costs=costs,
                         trusted=trusted and None not in predictions.values(),
                         spent=sum(map(len,programs))+sum(costs.values())+24*len(books)))
    return rows


def original(group,route):
    seen=[]
    cost=0
    winner=None
    for b in route['order']:
        seen.append([row['original'][b] for row in group])
        cost+=sum(row['costs'][b] for row in group)
        if len(seen)==route['prefix'] and len(seen)<len(route['order']):
            winner=consensus(seen,route['margin'])
            if winner is not None:
                break
        if len(seen)==len(route['order']):
            winner=consensus(seen,LIMIT)
    return winner,cost


def shortlist(program,signals):
    values=[execute(program['rule'],s) for s in signals]
    if not finite(program['margin']) or program['margin']<LIMIT:
        raise ValueError('unprotected comparison')
    return [i for i,v in enumerate(values) if v-min(values)<=program['margin']]


def apply(group,route,program):
    keep=shortlist(program,[r['signals'] for r in group])
    cost=price(program['rule'])*len(group)
    if len(keep)==1:
        return keep[0],cost,keep
    choice,extra=original([group[i] for i in keep],route)
    return (keep[choice] if choice is not None else None),cost+extra,keep


def evaluate(rows,route,program,size):
    if (size not in range(2,9) or not rows or len(rows)%size or
            len({r['key'] for r in rows})!=len(rows)):
        raise ValueError('incomplete skill evaluation')
    if not all(r['trusted'] for r in rows):
        return dict(status='defer',reason='unconfirmed',command_ready=False)
    result=dict(status='tested',cases=len(rows)//size,solved=0,early_errors=0,wrong=0,partial=0,created_errors=0,
                correct=0,abstained=0,old_correct=0,old_wrong=0,lost=0,actions=0,baseline=0,
                spent=sum(r['spent'] for r in rows),command_ready=False,same_cause=None)
    for i in range(0,len(rows),size):
        group=rows[i:i+size]
        choice,spent,keep=apply(group,route,program)
        early=len(keep)==1
        before,cost=original(group,route)
        truth=consensus([[r['truth'][b] for r in group] for b in route['order']],LIMIT)
        good=choice is not None and choice==truth
        bad=choice is not None and choice!=truth
        old_good=before is not None and before==truth
        result['correct']+=int(good)
        result['old_correct']+=int(old_good)
        result['wrong']+=int(bad)
        result['old_wrong']+=int(before is not None and before!=truth)
        result['abstained']+=int(choice is None)
        result['lost']+=int(old_good and not good)
        result['solved']+=int(early)
        result['early_errors']+=int(early and bad)
        result['partial']+=int(1<len(keep)<size)
        result['created_errors']+=int(bad and choice!=before)
        result['actions']+=spent
        result['baseline']+=cost
    return result


def passed(r):
    return (r['status']=='tested' and not r['early_errors'] and not r['lost'] and not r['created_errors'] and
            r['wrong']<=r['old_wrong'] and r['actions']<r['baseline'] and r['solved']>=2
            and not r.get('previous_lost') and r['actions']<r.get('previous_actions',r['baseline']))


def screen(rules,rows,route):
    if len(rows)!=PRACTICE or not all(r['trusted'] for r in rows):
        return None
    finalists=[]
    for rule in rules:
        # Оцениваем именно ошибки порядка. Внутри интервала неопределённости
        # продолжаем измерения, за пределами проверяем новое правило отдельно.
        values=[execute(rule,row['signals']) for row in rows]
        errors=[values[j]-values[i] for i,a in enumerate(rows) for j,b in enumerate(rows)
                if values[j]>values[i] and any(b['truth'][k]-v<=LIMIT for k,v in a['truth'].items())]
        proposal=dict(rule=rule,margin=LIMIT+max(errors,default=0.))
        checks=[evaluate(rows,route,proposal,size) for size,_ in TRIALS]
        if all(map(passed,checks)):
            finalists.append((sum(c['actions'] for c in checks),price(rule),proposal,checks))
    if not finalists:
        return None
    _,_,program,checks=min(finalists,key=lambda a:a[:2])
    return dict(program=program,checks=checks,qualified=len(finalists))


def compare_previous(rows,route,program,incumbent,size):
    """Проверяем обе версии на одинаковых предметах, включая отказы прошлой версии."""
    r=evaluate(rows,route,program,size)
    if r['status']!='tested' or incumbent is None:
        return r
    older=evaluate(rows,route,incumbent,size)
    r['previous_actions']=older['actions']
    r['previous_lost']=0
    for i in range(0,len(rows),size):
        group=rows[i:i+size]
        a=apply(group,route,incumbent)[0]
        b=apply(group,route,program)[0]
        truth=consensus([[q['truth'][k] for q in group] for k in route['order']],LIMIT)
        if a is not None and a==truth and a!=b:
            r['previous_lost']+=1
    return r
