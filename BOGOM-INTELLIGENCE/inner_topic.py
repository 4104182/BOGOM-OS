# SPDX-License-Identifier: AGPL-3.0-only
"""Группы по общим различиям в откликах разных действий на виртуальной копии."""
from itertools import combinations

from information_memory import Scope
from inner_goals import binding
from inner_memory import hold
from inner_model import Pause
from inner_practice import prepare
from inner_progress import Examination
from inner_return import waiting
from semantic_memory import digest, encode, key

VERSION = 'world-topic/1'
LIMIT = 12


def divide(values):
    """Порядок групп задаётся первым появлением. Значения из разных полей не сравниваются."""
    ids = {}
    return tuple(ids.setdefault(encode(v),len(ids)) for v in values)


def discover(samples,known,horizon):
    """Выделить одну связь на общей части реально наблюдавшихся программ."""
    common = set.intersection(*(set(row) for row in samples))
    common = sorted((w for w in common if w and len(w)<=horizon),key=lambda w:(len(w),w))
    groups = {}
    for w in common:
        if w in known:
            continue
        # Различие должно проявиться именно сейчас. Продолжения одного и того
        # же обнаруженного различия не приносят дополнительных подтверждений.
        if any(len({encode(row[w[:i]]) for row in samples})!=1 for i in range(len(w))):
            continue
        for field in sorted(samples[0][w]):
            values = [row[w][field] for row in samples]
            pattern = divide(values)
            if len(set(pattern))<2 or any(pattern.count(i)<2 for i in set(pattern)):
                continue
            # Для данного разбиения и начала достаточно кратчайшей программы.
            groups.setdefault(pattern,{}).setdefault(w[0],(w,field,values))
    winner = None
    for pattern,starts in groups.items():
        for one,two in combinations(starts.values(),2):
            u,v = one[0],two[0]
            sizes = [pattern.count(i) for i in range(max(pattern)+1)]
            rank = (len(u)+len(v),-min(sizes),-len(starts),len(u),u,v,one[1],two[1])
            if winner is None or rank<winner[0]:
                winner = rank,pattern,one,two
    if winner is None:
        return None
    _,pattern,(u,x,inputs),(v,y,outputs) = winner
    rows = []
    for group in range(max(pattern)+1):
        ids = [i for i,g in enumerate(pattern) if g==group]
        rows.append(dict(value=inputs[ids[0]],expected=outputs[ids[0]],members=ids))
    return dict(probe=dict(actions=list(u),field=x),effect=dict(actions=list(v),field=y),
                classes=rows,programs=len(common),alternatives=sum(len(g)>1 for g in groups.values()))


def context(setup):
    return {k:v for k,v in setup['scope'].items() if k not in ('subject','event')}


def schema(samples):
    return {k:type(v) for k,v in samples[()].items()}


def bank(api,episode,setup,samples,examples):
    if examples is not None and (type(examples) not in (tuple,list) or len(examples)>LIMIT or
            not all(type(x) is str and x for x in examples) or len(set(examples))!=len(examples)):
        raise ValueError('invalid topic examples')
    ids = examples
    if ids is None:
        with api.memory.transaction() as db:
            ids = [r[0] for r in db.execute(
                'SELECT episode FROM meanings WHERE kind=? ORDER BY id DESC LIMIT ?',
                ('inner_start',4*LIMIT))]
    records,raw = [],[]
    subjects = {key(setup['scope']['subject'])}
    events = {key(setup['scope']['event'])}
    for token in ids:
        item = api.memory.get(token)
        if not item or not item.active('inner_start'):
            if examples is not None:
                return None
            continue
        result,other,observations = api._load(token,current=True)
        if (token==episode or result['status']!='model' or context(other)!=context(setup)
                or set(other['actions'])!=set(setup['actions'])
                or other.get('groups',{})!=setup.get('groups',{})
                or other['roots']!=setup['roots'] or schema(observations)!=schema(samples)):
            if examples is not None:
                return None
            continue
        subject,event = key(other['scope']['subject']),key(other['scope']['event'])
        if subject in subjects or event in events:
            if examples is not None:
                return None
            continue
        subjects.add(subject)
        events.add(event)
        records.append(token)
        raw.append(observations)
        if len(records)==LIMIT:
            break
    return records,raw


def plan(api,episode,scope,*,examples=None,horizon=3,budget=512):
    if type(horizon) is not int or not 1<=horizon<=3:
        raise ValueError('invalid topic horizon')
    guard = prepare(api,episode,scope,programs=[],budget=budget)
    if guard['status']!='covered':
        return guard
    if waiting(api,episode)[0]:
        return hold('task_pending')
    current,setup,samples = api._load(episode,scope,current=True)
    if current['status']!='model':
        return hold(current['status'])
    evidence = bank(api,episode,setup,samples,examples)
    if evidence is None:
        return hold('example_unavailable')
    tokens,observations = evidence
    if len(tokens)<4:
        return hold('insufficient_examples',subjects=len(tokens))
    found = discover(observations,samples,horizon)
    if found is None:
        return hold('no_relation',subjects=len(tokens))
    cost = sum(3*(1+len(found[w]['actions'])) for w in ('probe','effect'))
    if cost>budget:
        return hold('budget',needed=cost)
    return hold('planned',version=VERSION,episode=episode,scope=setup['scope'],sources=tokens,
                model=digest(current['model']),conditional=True,localised=False,observed=False,
                budget=budget,cost=cost,horizon=horizon,**found)


def active(api,plan):
    return all(api._load(token,current=True)[0]['status']=='model' for token in plan['sources'])


class TopicCheck(Examination):
    slot = 'topic'

    def __init__(self,api,proposal,reference):
        self.api = api
        self.reference = reference
        self.report = dict(proposal=proposal,observed=False,verdict=None,predicted=None,
                           actual=None,executable=False,localised=False)

    def check(self,study,kind):
        plan = self.report['proposal']
        w = tuple(plan[kind]['actions'])
        study.observe(w,'topic_'+kind)
        observed = [study.samples[w[:i]] for i in range(len(w)+1)]
        if encode(observed)!=encode(self.external(study,w)):
            raise Pause('reference_conflict')
        if not active(self.api,plan):
            raise Pause('basis_changed')
        return observed[-1][plan[kind]['field']]

    def inspect(self,study):
        plan = self.report['proposal']
        ref = self.reference
        study.record('inner_intention',dict(proposal=plan,reference=dict(root=ref.root,
                     independent=ref.independent,current=ref.current,paired=ref.paired)))
        value = self.check(study,'probe')
        self.report['value'] = value
        chosen = next((g for g in plan['classes'] if encode(g['value'])==encode(value)),None)
        if chosen is None:
            self.report.update(verdict='outside',observed=True)
            return
        expected = chosen['expected']
        self.report['predicted'] = expected
        study.record('inner_topic_prediction',dict(value=value,expected=expected,
                     effect=plan['effect'],sources=plan['sources']))
        actual = self.check(study,'effect')
        verdict = 'matched' if encode(expected)==encode(actual) else 'refuted'
        self.report.update(verdict=verdict,observed=True,actual=actual)


def run(api,episode,scope,read,*,reference=None,**options):
    if not callable(read):
        raise ValueError('invalid topic observer')
    p = plan(api,episode,scope,**options)
    if p['status']!='planned':
        return dict(p,spent=0)
    current,setup,samples = api._load(episode,scope,current=True)
    if current['status']!='model' or digest(current['model'])!=p['model'] or not active(api,p):
        return hold('basis_changed',spent=0)
    status = binding(reference,read,tuple(setup['roots']))
    if status!='pending':
        return hold('reference_unverified',external=status,spent=0)
    own = api.memory.get(episode)
    result = api._run(own.origin['title'],scope,setup['actions'],read,tuple(setup['roots']),
                      p['budget'],setup['depth'],prior=(episode,current['model'],samples),
                      audit=TopicCheck(api,p,reference))
    report = result.get('topic',{})
    status = result['status']
    if status!='model' or not active(api,p):
        return hold('basis_changed' if status=='model' else status,episode=result['episode'],
                    spent=result.get('spent',0),localised=False)
    status = report['verdict']
    return hold(status,episode=result['episode'],topic=report,spent=result.get('spent',0),
                conditional=True,localised=False)


def last(api,episode,scope):
    if type(scope) is not Scope:
        return hold('changed')
    row,_,_ = api._load(episode,scope,current=True)
    if row['status']!='model':
        return hold(row['status'])
    report = row.get('topic')
    if not report:
        return hold('no_topic')
    if not active(api,report['proposal']):
        return hold('basis_changed')
    return hold(report['verdict'],episode=episode,topic=report,spent=row['spent'],
                conditional=True,localised=False)
