# SPDX-License-Identifier: AGPL-3.0-only
"""Кандидаты, проверки и обратимое применение небольших вычислительных программ."""
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import sqlite3

from experiment_memory import encode
from long_term import Horizon,identity
from plan_evidence import digest
from skill_composition import LIMIT,bind
from skill_synthesis import consensus,invent,validate
from skill_exam import PRACTICE,TRIALS,apply,compare_previous,observe,original,passed,screen


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")

FILE='skills-v1.sqlite3'
SCHEMA='bogom.synth/1'
RUNNING=('proposed','frozen','checked')
LIMIT_SPENT=115000


def scope(plan):
    return digest([SCHEMA,plan['bindings'],plan['route'],plan['goal']['weights']])


def ready(plan,course):
    return (plan and plan['status']=='verified' and not course['paused'] and
            not course['queue'] and plan['source']==identity(course))


def propose(previous,plan,books):
    key=scope(plan)
    active=deepcopy(previous['active']) if previous and previous['scope']==key else None
    generation=previous['generation']+1 if previous else 1
    body=plan['route']['order'][0]
    proposal=invent(books,body,plan['goal']['weights'])
    return dict(schema=SCHEMA,scope=key,plan=digest(plan),generation=generation,
                stage='proposed' if proposal['rules'] else 'unresolved',proposal=proposal,
                active=active,selection=None,results=[],spent=0,evidence=[],reason=None,
                command_ready=False,same_cause=None)


def advance(previous,plan,course,books,reader=observe):
    if not ready(plan,course):
        return previous
    if bind(books,course)!=plan['bindings']:
        raise ValueError('incompatible training scope')
    if not previous or previous['plan']!=digest(plan):
        return propose(previous,plan,books)
    if previous['stage'] not in RUNNING:
        return previous
    s=deepcopy(previous)
    training=s['stage']=='proposed'
    index=len(s['results'])
    proposal=s['proposal']
    prior=s['active']
    current=prior['program'] if prior else None
    if training:
        rules=proposal['rules']
        count=PRACTICE
    else:
        size,cases=TRIALS[index]
        count=size*cases
        rules=[s['selection']['program']['rule']]
        if current:
            rules.append(current['rule'])
    offset=0 if training else (1+index)*1000
    seed=70000000+10000*s['generation']+offset
    protected={row['key'] for p in plan['proofs'].values() for row in p['rows']}
    protected.update(k for e in plan['history'] for k in e.get('keys',[]))
    protected.update(k for e in s['evidence'] for k in e['keys'])
    protected.update(r['key'] for group in course['scouts'].values() for r in group)
    protected.update(k for a in course['attempts'] for k in a['keys'])
    cost=sum(len(w) for w in {w for rule in rules for w in rule['words']})
    if s['spent']+count*(cost+40*len(books))>LIMIT_SPENT:
        s.update(stage='deferred',reason='budget')
        return s
    rows=reader(books,course['policies'],proposal['body'],proposal['weights'],rules,seed,count,protected)
    keys=[row['key'] for row in rows]
    if len(rows)!=count or len(set(keys))!=count or protected.intersection(keys):
        raise ValueError('bad holdout split')
    s['spent']+=sum(r['spent'] for r in rows)
    # Журнал хранит отпечатки фактов. Их можно воспроизвести без повторного обучения.
    s['evidence'].append(dict(seed=seed,keys=keys,samples=digest(rows),words=digest(rules),
                             program=None if training else digest(s['selection']['program'])))
    if not all(r['trusted'] for r in rows):
        s.update(stage='deferred',reason='sensor_conflict')
        return s
    if training:
        pick=screen(rules,rows,plan['route'])
        s.update(selection=pick,stage='frozen' if pick else 'unresolved',
                 reason=None if pick else 'no_advantage')
        return s
    program=s['selection']['program']
    result=compare_previous(rows,plan['route'],program,current,size)
    s['results'].append(result)
    if not passed(result):
        s.update(stage='rejected',reason='regression')
    elif len(s['results'])==len(TRIALS):
        s.update(stage='adopted',active=dict(program=program,results=s['results'],
                 body=proposal['body'],generation=s['generation'],scope=s['scope'],
                 undo={k:v for k,v in prior.items() if k!='undo'} if prior else None))
    else:
        s.update(stage='checked')
    return s


def withdraw(previous,reason):
    s=deepcopy(previous)
    if not s['active']:
        raise ValueError('no active program')
    s.update(active=s['active'].get('undo'),stage='withdrawn',reason=reason)
    return s


def run_group(books,course,plan,active,seed,count,*,review=False):
    if not 2<=count<=3 or type(count) is not int or type(seed) is not int or not 10**9<=seed<2**53:
        raise ValueError('invalid skill challenge')
    route=plan['route']
    body=route['order'][0]
    if active and (active['scope']!=scope(plan) or active['body']!=body):
        raise ValueError('foreign skill')
    program=active['program'] if active else None
    rules=[program['rule']] if program else []
    rows=observe(books,course['policies'],body,plan['goal']['weights'],rules,seed,count)
    report=dict(count=count,command_ready=False,same_cause=None,created=bool(program),
                checked_cost=sum(r['spent'] for r in rows))
    if not all(r['trusted'] for r in rows):
        return dict(report,status='defer',choice=None,observed=None,verified=False)
    if review:
        # Перед применением повторяем наблюдение на новых виртуальных копиях.
        # Итоговая метка не участвует в проверке совпадения.
        fresh=observe(books,course['policies'],body,plan['goal']['weights'],rules,seed,count)
        report['rechecked']=True
        report['checked_cost']+=sum(r['spent'] for r in fresh)
        if (len(rows)!=count or len(fresh)!=count or
                not all(b['trusted'] and all(a[k]==b[k] for k in ('key','signals','original'))
                        for a,b in zip(rows,fresh))):
            return dict(report,status='defer',reason='changed_observation',
                        choice=None,observed=None,verified=False)
        rows=fresh
    base,cost=original(rows,route)
    if program:
        choice,actions,keep=apply(rows,route,program)
    else:
        choice,actions,keep=base,cost,list(range(count))
    truth=consensus([[r['truth'][b] for r in rows] for b in route['order']],LIMIT)
    regression=program is not None and ((choice!=base and (
        (choice is not None and choice!=truth) or (base is not None and base==truth)))
        or (len(keep)==1 and choice!=truth))
    return dict(report,status='conflict' if regression else 'checked',choice=choice,
                observed=truth,verified=choice is not None and choice==truth,
                actions=actions,baseline=cost,kept=len(keep))


class Skills:
    def __init__(self,folder):
        self.path=Path(folder)/FILE
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError('invalid skill path')
        self.horizon=Horizon(folder)
        if not self.path.exists():
            self.path.touch(mode=0o600,exist_ok=True)
        with closing(self.connect()) as db:
            db.execute('CREATE TABLE IF NOT EXISTS skills('
                       'id INTEGER PRIMARY KEY,parent TEXT NOT NULL,plan INTEGER NOT NULL,'
                       'anchor TEXT NOT NULL,kind TEXT NOT NULL,checksum TEXT NOT NULL,payload TEXT NOT NULL)')

    def connect(self):
        return sqlite3.connect(self.path,timeout=1.)

    @staticmethod
    def unpack(row):
        i,parent,plan,key,kind,checksum,payload=row
        if len(payload)>2000000 or digest([i,parent,plan,key,kind,payload])!=checksum:
            raise ValueError('damaged program journal')
        s=json.loads(payload, parse_constant=_reject_json_constant)
        if (s['schema']!=SCHEMA or s['command_ready'] is not False or s['same_cause'] is not None
                or s['spent']>LIMIT_SPENT):
            raise ValueError('skill boundary')
        if s['active']:
            entry=s['active']
            validate(entry['program']['rule'])
            if (entry['scope']!=s['scope'] or len(entry['results'])!=len(TRIALS)
                    or not all(passed(r) for r in entry['results'])):
                raise ValueError('unverified program')
        return s

    def head(self):
        with closing(self.connect()) as db:
            row=db.execute('SELECT * FROM skills ORDER BY id DESC LIMIT 1').fetchone()
        return ((row[0],row[5]),self.unpack(row)) if row else ((0,''),None)

    def read(self):
        return self.head()[1]

    def _save(self,head,anchor,lesson,kind,state,allowed):
        i,parent=head
        payload=encode(state)
        key=digest([i+1,parent,*anchor,kind,payload])
        with closing(self.connect()) as db,db,closing(self.horizon.connect()) as p,closing(self.horizon.course.connect()) as c:
            db.execute('BEGIN IMMEDIATE')
            p.execute('BEGIN')
            c.execute('BEGIN')
            current=db.execute('SELECT id,checksum FROM skills ORDER BY id DESC LIMIT 1').fetchone()
            version=p.execute('SELECT id,checksum FROM plans ORDER BY id DESC LIMIT 1').fetchone()
            source=c.execute('SELECT id,checksum FROM steps ORDER BY id DESC LIMIT 1').fetchone()
            if (current or (0,''))!=head or version!=anchor or source!=lesson or not allowed():
                return False
            db.execute('INSERT INTO skills VALUES(?,?,?,?,?,?,?)',(i+1,parent,*anchor,kind,key,payload))
            db.commit()
        return True

    def step(self,allowed=lambda:True):
        anchor,plan=self.horizon.head()
        lesson,course=self.horizon.course.head()
        head,old=self.head()
        if (not allowed() or not ready(plan,course) or
                old and old['plan']==digest(plan) and old['stage'] not in RUNNING):
            return old
        s=advance(old,plan,course,self.horizon.course.books())
        if self._save(head,anchor,lesson,'learn',s,allowed):
            return s
        return self.read()

    def undo(self):
        head,state=self.head()
        anchor,plan=self.horizon.head()
        lesson,course=self.horizon.course.head()
        if not state or not state['active'] or not plan or state['scope']!=scope(plan):
            return False
        return self._save(head,anchor,lesson,'undo',withdraw(state,'manual'),lambda:True)

    def compare(self,seed,count):
        anchor,plan=self.horizon.head()
        lesson,course=self.horizon.course.head()
        head,s=self.head()
        if not ready(plan,course):
            raise ValueError('plan unavailable')
        active=s['active'] if s and s['scope']==scope(plan) else None
        books=self.horizon.course.books()
        if bind(books,course)!=plan['bindings']:
            raise ValueError('changed calibration')
        # Самостоятельно построенный способ даёт второй прогноз. Исходный навык
        # продолжает принимать своё решение независимо от этой проверки.
        secondary=None
        from transfer_library import FILE as TRANSFER
        if (self.path.parent/TRANSFER).exists():
            from reasoning_memory import Reasoning,CHANGE
            from skill_synthesis import select
            from skill_composition import distance
            first=books[plan['route']['order'][0]]
            assessment=Reasoning(self.path.parent).check(first,seed,count)
            if assessment:
                secondary=dict(assessment,choice=None)
                preview=assessment['checked']['predictions']
                if preview and set(CHANGE)<=preview[0].keys() and set(CHANGE)<=set(assessment['retained']):
                    values=[distance([row[k] for k in CHANGE],plan['goal']['weights'])
                            for row in preview]
                    secondary['choice']=select(values,LIMIT)
        result=run_group(books,course,plan,active,seed,count,review=True)
        if (self.horizon.head()[0]!=anchor or self.horizon.course.head()[0]!=lesson
                or self.head()[0]!=head):
            raise ValueError('stale comparison')
        if result['status']=='conflict':
            corrected=withdraw(s,'counterexample')
            corrected['counterexample']=dict(seed=seed,count=count,result=result)
            if not self._save(head,anchor,lesson,'contradiction',corrected,lambda:True):
                raise ValueError('concurrent revision')
        if secondary:
            result=dict(result,secondary=secondary)
        return result

    def audit(self):
        previous=None
        books=self.horizon.course.books()
        head=(0,'')
        with closing(self.connect()) as db,closing(self.horizon.connect()) as p,closing(self.horizon.course.connect()) as c:
            for row in db.execute('SELECT * FROM skills ORDER BY id'):
                i,parent,num,key,kind,checksum,_=row
                pin=p.execute('SELECT * FROM plans WHERE id=?',(num,)).fetchone()
                if (i-1,parent)!=head or not pin or pin[4]!=key:
                    raise ValueError('invalid skill source')
                plan=self.horizon.unpack(pin)
                lesson=c.execute('SELECT * FROM steps WHERE id=?',(pin[2],)).fetchone()
                if not lesson or lesson[3]!=pin[3]:
                    raise ValueError('unavailable course')
                course,_=self.horizon.course.unpack(lesson)
                stored=self.unpack(row)
                if kind=='learn':
                    expected=advance(previous,plan,course,books)
                elif kind=='undo':
                    expected=withdraw(previous,'manual')
                elif kind=='contradiction':
                    case=stored['counterexample']
                    outcome=run_group(books,course,plan,previous['active'],case['seed'],case['count'],
                                      review=case['result'].get('rechecked',False))
                    if outcome['status']!='conflict':
                        raise ValueError('unconfirmed contradiction')
                    expected=withdraw(previous,'counterexample')
                    expected['counterexample']=dict(seed=case['seed'],count=case['count'],result=outcome)
                else:
                    raise ValueError('invalid revision')
                if previous==expected or encode(stored)!=encode(expected):
                    raise ValueError('inconsistent program replay')
                previous=stored
                head=i,checksum
        return previous
