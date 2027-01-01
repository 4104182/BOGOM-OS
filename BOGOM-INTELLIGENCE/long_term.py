# SPDX-License-Identifier: AGPL-3.0-only
"""Долгосрочный план. Каждый переход воспроизводим из одной версии учебного опыта."""
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import sqlite3

from curriculum_memory import Curriculum
from experiment_memory import encode
from plan_evidence import digest
from skill_bench import collect,demonstrate
from skill_composition import (BATCH,acceptable,bind,compose,dependencies,identify,score)


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")

FILE='horizon-v1.sqlite3'
SCHEMA='bogom.horizon/1'
MAX_TRIES=2


def identity(course):
    return digest([course['cycle'],course['books'],course['policies']])


def begin(previous,course,books):
    bindings=bind(books,course)
    goal=identify(course,books)
    previous=previous or {}
    # Проверенное измерение можно использовать вновь только для той же версии навыка.
    keep={b:p for b,p in previous.get('proofs',{}).items() if b in bindings and
          previous['bindings'][b]==bindings[b] and p['trusted']}
    epoch=previous.get('epoch',0)+1
    old=previous.get('goal')
    continuing=bool(old and previous['milestones']<old['criteria']['cycles'] and
                    set(old['bodies'])==set(books) and previous['books']==course['books'])
    if continuing:
        goal=old
    key=previous['key'] if continuing else digest([goal,course['cycle'],course['books']])
    if not continuing:
        keep={}
    # Подтверждение переносится только при неизменных зависимостях. Цель сохраняется
    # и при замене навыка, а затронутая часть плана должна пройти проверку сначала.
    unchanged=continuing and previous['bindings']==bindings
    milestones=previous['milestones'] if unchanged else 0
    route=previous['route'] if unchanged and previous['status']=='verified' else None
    start=previous['survey'] if keep else 31000000+epoch*10000
    return dict(schema=SCHEMA,epoch=epoch,source=identity(course),cycle=course['cycle'],
                bindings=bindings,goal=goal,key=key,proofs=keep,reused=sorted(keep),
                survey=start,route=route,validation=None,transfer=None,
                expected=previous['expected'] if route else None,books=course['books'],
                marker=course['marker'],milestones=milestones,
                last_marker=previous['last_marker'] if unchanged else -1,
                total=previous['total'] if continuing else 0,
                status='working',reason=None,spent=0,rejected=[],history=[],
                command_ready=False,same_cause=None)


def advance(previous,course,books,reader=collect):
    if course['paused'] or course['queue'] or not course['cycle']:
        return previous
    if not previous or previous['source']!=identity(course):
        return begin(previous,course,books)
    if previous['status']!='working':
        return previous
    if previous['bindings']!=bind(books,course):
        raise ValueError('stale skills')
    state=deepcopy(previous)
    goal=state['goal']
    agenda=dependencies(state)
    step=next(k['name'] for k in agenda if k['ready'])
    entry=dict(step=step,before=digest(previous),actions=0)
    state['history'].append(entry)
    if step=='compose':
        choice=compose(state['proofs'],goal['weights'],state['rejected'],goal['criteria']['saving'])
        if choice is None:
            state.update(status='deferred',reason='no_gain')
        else:
            state['route'],state['expected']=choice
            entry['candidate']=digest(state['route'])
        return state
    practice=step.startswith('probe/')
    bodies=[step.split('/')[1]] if practice else goal['bodies']
    transfer=step=='transfer'
    weights=goal['weights']
    if transfer:
        # После отбора меняется относительная цена деформации и сдвига.
        weights=[1,2] if weights!=[1,2] else [2,1]
    forbidden={r['key'] for rows in course['scouts'].values() for r in rows}
    forbidden.update(k for a in course['attempts'] for k in a['keys'])
    if practice:
        start=state['survey']
    else:
        start=31000000+state['epoch']*10000+100*(1+int(transfer)+2*len(state['rejected']))
        forbidden.update(r['key'] for p in state['proofs'].values() for r in p['rows'])
        forbidden.update(k for e in previous['history'] for k in e.get('keys',[]))
    # Берём верхнюю оценку по числу возможных различных программ у исходных моделей и поправок.
    ceiling=sum(2*BATCH*(32+4*(2+len((course['policies'].get(b) or {}).get('patches',[]))))
                for b in bodies)
    if state['spent']+ceiling>goal['budget']:
        state.update(status='deferred',reason='budget')
        return state
    proofs={}
    for b in bodies:
        proof=reader(books[b],course['policies'].get(b),start,forbidden)
        if proof['body']!=b or len(proof['rows'])!=2*BATCH:
            raise ValueError('misdirected skill check')
        entry['actions']+=proof['spent']
        state['spent']+=proof['spent']
        state['total']+=proof['spent']
        if not proof['trusted']:
            # Зависимые источники не считаются двумя свидетельствами.
            entry.update(body=b,evidence=digest(proof),refusal=proof['reason'])
            state['proofs'].pop(b,None)
            state.update(status='deferred',reason=proof['reason'],route=None,validation=None,milestones=0)
            return state
        proofs[b]=proof
    entry['evidence']=digest(proofs)
    if practice:
        state['proofs'].update(proofs)
        return state
    entry.update(keys=[r['key'] for r in proofs[bodies[0]]['rows']],weights=weights,
                 candidate=digest(state['route']))
    result=score(proofs,state['route'],weights)
    entry['result']=result
    if not acceptable(result,goal['criteria']['saving']):
        # Оспоренное сочетание снимается, подтверждённые части остаются в плане.
        state['rejected'].append(entry['candidate'])
        state.update(route=None,validation=None,expected=None,milestones=0,last_marker=-1)
        if len(state['rejected'])>=MAX_TRIES:
            state.update(status='deferred',reason='regression')
    elif transfer:
        state.update(transfer=result,status='verified')
        if state['marker']>state['last_marker']:
            state['milestones']+=1
            state['last_marker']=state['marker']
    else:
        state['validation']=result
    return state


class Horizon:
    """Приложение может остановиться между любыми двумя шагами. Журнал отдельный."""
    def __init__(self,folder):
        self.path=Path(folder)/FILE
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError('invalid plan path')
        self.course=Curriculum(folder)
        if not self.path.exists():
            self.path.touch(mode=0o600,exist_ok=True)
        with closing(self.connect()) as db:
            db.execute('CREATE TABLE IF NOT EXISTS plans('
                       'id INTEGER PRIMARY KEY,parent TEXT NOT NULL,lesson INTEGER NOT NULL,'
                       'source TEXT NOT NULL,checksum TEXT NOT NULL,payload TEXT NOT NULL)')

    def connect(self):
        return sqlite3.connect(self.path,timeout=1.)

    @staticmethod
    def unpack(row):
        i,parent,lesson,source,checksum,payload=row
        if len(payload)>2000000 or digest([i,parent,lesson,source,payload])!=checksum:
            raise ValueError('invalid plan record')
        s=json.loads(payload, parse_constant=_reject_json_constant)
        if (s['schema']!=SCHEMA or s['command_ready'] is not False or s['same_cause'] is not None
                or s['spent']>s['goal']['budget']):
            raise ValueError('invalid plan boundary')
        return s

    def head(self):
        with closing(self.connect()) as db:
            row=db.execute('SELECT * FROM plans ORDER BY id DESC LIMIT 1').fetchone()
        return ((row[0],row[4]),self.unpack(row)) if row else ((0,''),None)

    def read(self):
        return self.head()[1]

    def step(self,allowed=lambda:True):
        version,course=self.course.head()
        head,old=self.head()
        if (not allowed() or course['paused'] or course['queue'] or not course['cycle'] or
                old and old['source']==identity(course) and old['status']!='working'):
            return old
        s=advance(old,course,self.course.books())
        i,parent=head
        payload=encode(s)
        checksum=digest([i+1,parent,*version,payload])
        with closing(self.connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            latest=db.execute('SELECT id,checksum FROM plans ORDER BY id DESC LIMIT 1').fetchone()
            with closing(self.course.connect()) as source:
                source.execute('BEGIN')
                base=source.execute('SELECT id,checksum FROM steps ORDER BY id DESC LIMIT 1').fetchone()
                if (latest or (0,''))!=head or base!=version or not allowed():
                    return self.read()
                db.execute('INSERT INTO plans VALUES(?,?,?,?,?,?)',(i+1,parent,*version,checksum,payload))
                db.commit()
        return json.loads(payload, parse_constant=_reject_json_constant)

    def audit(self):
        previous=None
        books=self.course.books()
        head=(0,'')
        with closing(self.connect()) as db,closing(self.course.connect()) as source:
            for row in db.execute('SELECT * FROM plans ORDER BY id'):
                i,parent,lesson,origin,checksum,_=row
                base=source.execute('SELECT * FROM steps WHERE id=?',(lesson,)).fetchone()
                if head!=(i-1,parent) or not base or base[3]!=origin:
                    raise ValueError('lost plan provenance')
                course,_=self.course.unpack(base)
                current=self.unpack(row)
                expected=advance(previous,course,books)
                if expected==previous or encode(expected)!=encode(current):
                    raise ValueError('plan replay mismatch')
                previous=current
                head=i,checksum
        return previous

    def compare(self,seed):
        version,course=self.course.head()
        s=self.read()
        if (not s or course['paused'] or course['queue'] or s['status']!='verified' or
                s['source']!=identity(course) or type(seed) is not int or not 10**9<=seed<2**53):
            raise ValueError('no matching composition')
        books=self.course.books()
        if bind(books,course)!=s['bindings']:
            raise ValueError('changed model')
        r=demonstrate(books,course['policies'],s['route'],s['goal']['weights'],seed)
        if version!=self.course.head()[0]:
            raise ValueError('changed experience')
        return r
