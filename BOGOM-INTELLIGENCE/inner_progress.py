# SPDX-License-Identifier: AGPL-3.0-only
"""Проверка отдачи от занятия. Контрольные ответы остаются вне обучающей таблицы."""
from dataclasses import asdict

from information_memory import Scope
from inner_goals import binding
from inner_memory import accept, add, hold
from inner_model import Pause, simulate
from semantic_memory import digest, encode

VERSION = 'world-progress/1'


def freeze(row,setup,samples,reference):
    exercise = row.get('practice',{})
    proposal = exercise.get('proposal',{})
    if proposal.get('choice')!='forecast' or not proposal.get('challenges'):
        return hold('no_study')
    checks,omitted = [],[]
    for task in proposal['challenges']:
        w = tuple(task['actions'])
        if w in samples:
            omitted.append(list(w))
            continue
        checks.append(dict(task,after=list(simulate(row['model'],w))[-1][1]))
    if not checks:
        return hold('no_holdout',omitted=omitted)
    # Повтор исходной пробы с двумя внутренними и одним внешним чтением.
    # Затем по два новых контрольных чтения с разными квитанциями.
    word = exercise['word']
    total = 3*(1+len(word))+sum(2*(1+len(q['actions'])) for q in checks)
    return hold('planned',version=VERSION,source=row['episode'],scope=setup['scope'],
                before=proposal['model'],after=digest(row['model']),word=word,
                surprise=exercise['refuted'],reference=reference.root,checks=checks,
                omitted=omitted,cost=total,localised=False)


def grade(rows):
    gained = sum(int(not r['old'] and r['new']) for r in rows)
    lost = sum(int(r['old'] and not r['new']) for r in rows)
    outcome = ('mixed' if lost and gained else 'worse' if lost else
               'improved' if gained else 'unchanged')
    return dict(outcome=outcome,count=len(rows),before=sum(r['old'] for r in rows),
                after=sum(r['new'] for r in rows),gained=gained,lost=lost,
                missed=sum(not r['old'] and not r['new'] for r in rows))


class Examination:
    slot = 'progress'

    def __init__(self,proposal,reference):
        self.reference = reference
        self.report = dict(proposal=proposal,observed=False,repeated=False,
                           score=None,executable=False,localised=False)

    def external(self,study,w):
        q = study.probe(w,self.reference.root)
        cost = len(w)+1
        study.record('inner_reference_plan',dict(request=asdict(q),cost=cost))
        observation = self.reference.read(q)
        study.spent += cost
        status = accept(q,observation)
        raw = asdict(observation) if observation is not None else None
        study.record('inner_reference',dict(status=status,response=raw))
        if status!='accepted':
            raise Pause(status)
        return raw['frames']

    def inspect(self,study):
        plan = self.report['proposal']
        ref = self.reference
        study.record('inner_intention',dict(proposal=plan,
                     reference=dict(root=ref.root,independent=ref.independent,
                                    current=ref.current,paired=ref.paired)))
        w = tuple(plan['word'])
        check = dict(study.samples)
        observed = study.collect(w,'repeat',None)
        study.trials += 1
        study.pending = study.reason = None
        add(check,w,observed)
        if encode(observed)!=encode(self.external(study,w)):
            raise Pause('reference_conflict')
        self.report['repeated'] = True
        rows = []
        for example in plan['checks']:
            w = tuple(example['actions'])
            first = self.external(study,w)
            second = self.external(study,w)
            if encode(first)!=encode(second):
                raise Pause('unstable_control')
            # Сверяем также общие префиксы, никогда не дополняя учебный опыт.
            add(check,w,first)
            value = encode(first[-1])
            rows.append(dict(actions=list(w),old=encode(example['before'])==value,
                             new=encode(example['after'])==value,outcome=first[-1]))
        self.report.update(observed=True,rows=rows,score=grade(rows))


def assess(api,episode,scope,read,reference,budget):
    if type(scope) is not Scope:
        return hold('changed',spent=0)
    if type(budget) is not int or not 0<=budget<=8192 or not callable(read):
        raise ValueError('invalid assessment')
    row,setup,samples = api._load(episode,scope,current=True)
    if row['status']!='model':
        return hold(row['status'],spent=0)
    if 'progress' in row:
        return hold('already_checked',spent=0,episode=episode,progress=row['progress'])
    roots = tuple(setup['roots'])
    status = binding(reference,read,roots)
    if status!='pending':
        return hold('reference_unverified',external=status,spent=0)
    plan = freeze(row,setup,samples,reference)
    if plan['status']!='planned':
        return dict(plan,spent=0)
    if plan['cost']>budget:
        return hold('budget',needed=plan['cost'],spent=0,proposal=plan)
    own = api.memory.get(episode)
    result = api._run(own.origin['title'],scope,setup['actions'],read,roots,budget,setup['depth'],
                      prior=(episode,row['model'],samples),audit=Examination(plan,reference))
    return hold('assessed' if result['status']=='model' else result['status'],
                episode=result['episode'],progress=result.get('progress'),
                spent=result.get('spent',0),localised=False)
