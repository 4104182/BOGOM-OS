# SPDX-License-Identifier: AGPL-3.0-only
"""Один шаг за обращение. Журнал предложений и проверок отделён от первичных контактов."""
from contextlib import closing
import json


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")
from pathlib import Path
import sqlite3

from causal_study import OUTPUTS
from curriculum import rank,judge,models,SCHEMA,MAX_GOALS
from experiment_memory import encode
from inquiry_fixture import examples
from inquiry_memory import Inquiries
from learning_bench import survey,exam
from plan_evidence import digest

BODIES=('hand','parallel','tendon')
FILE='goals-v1.sqlite3'


def current_policy(folder,book):
    state=Curriculum(folder).read()
    policy=state['policies'].get(book.body)
    if policy is not None:
        models(book,[0.]*6,policy)
    return policy


def initial():
    return dict(schema=SCHEMA,cycle=0,marker=-1,paused=False,policies={},queue=[],attempts=[],
                versions=[],feedback={},spent=0,command_ready=False)


def demand_from(journal,books,through=2**63-1):
    """Только подтверждённые расхождения. Сигнал важности, без подмены обучающей выборки."""
    counts={body:[0,0] for body in books}
    with closing(journal.connect()) as db:
        db.execute('BEGIN')
        marker=db.execute('SELECT coalesce(max(id),0) FROM contacts WHERE id<=?',(through,)).fetchone()[0]
        for body,key in db.execute('SELECT body,context FROM contacts WHERE id<=? GROUP BY body,context '
                                   'ORDER BY max(id) DESC LIMIT 12',(marker,)):
            _,_,r=journal.history(db,books[body],key,marker)
            if r['decision'].get('independent') and r['decision']['status']!='defer':
                for i,name in enumerate(OUTPUTS):
                    counts[body][i]+=int(name in r['conflicts'])
    return marker,counts


def start_cycle(previous,books,marker,demand):
    # Непересекающиеся диапазоны генератора. Одна попытка на свойство за раунд.
    cycle=previous['cycle']+1
    seed=7000000+cycle*10000
    policies=previous['policies']
    scouts={b:survey(book,seed+100*i,policies.get(b)) for i,(b,book) in enumerate(books.items())}
    queue=rank(books,scouts,policies,[],demand,previous['feedback'])
    cost=sum(16+sum(map(len,r['signals'])) for rows in scouts.values() for r in rows)
    return dict(previous,cycle=cycle,marker=marker,demand=demand,seed=seed,scouts=scouts,
                queue=queue,attempts=[],spent=cost,paused=False,
                books={b:book.key for b,book in books.items()})


def evaluate(previous,books):
    """Очередь уже записана. Данные проверки не используются при подборе коэффициентов."""
    goal=previous['queue'][0]
    body=goal['body']
    if previous['books']!={b:book.key for b,book in books.items()}:
        raise ValueError('changed learning archive')
    attempts=previous['attempts'][:]
    policies=previous['policies'].copy()
    if len(attempts)>=MAX_GOALS:
        raise ValueError('cycle budget exhausted')
    excluded={r['key'] for entries in previous['scouts'].values() for r in entries}
    excluded.update(k for entry in attempts for k in entry['keys'])
    start=previous['seed']+1000+100*len(attempts)
    rows=list(exam(books[body],start,policies.get(body),goal,excluded))
    result=judge(goal,rows)
    versions=previous['versions'][:]
    if result['status']=='accepted':
        versions.append(dict(body=body,prior=policies.get(body),trial=len(attempts),
                             cycle=previous['cycle']))
        policies[body]=goal['policy']
    # Скрытый ответ вычислен на тех же действиях. Покупаем три траектории.
    cost=sum(48+r['new']['actions']+r['old']['actions'] for r in rows)
    attempts.append(dict(goal=goal,result=result,actions=cost,keys=[r['key'] for r in rows],
                         evidence=digest(rows)))
    tried=[[a['goal']['body'],a['goal']['axis']] for a in attempts]
    feedback=previous['feedback'].copy()
    if result['status']!='defer':
        passed,count=feedback.get(goal['method'],[0,0])
        feedback[goal['method']]=[passed+int(result['status']=='accepted'),count+1]
    queue=rank(books,previous['scouts'],policies,tried,previous['demand'],feedback)
    return dict(previous,policies=policies,queue=queue,attempts=attempts,
                versions=versions[-8:],feedback=feedback,spent=previous['spent']+cost),rows


def control(state,command):
    if command in ('pause','resume'):
        return dict(state,paused=command=='pause')
    if command=='undo' and state['versions']:
        versions=state['versions'][:]
        last=versions.pop()
        policies=state['policies'].copy()
        if last['prior'] is None:
            policies.pop(last['body'])
        else:
            policies[last['body']]=last['prior']
        return dict(state,policies=policies,versions=versions,queue=[],paused=True)
    raise ValueError('no version to restore')


class Curriculum:
    def __init__(self,folder):
        self.path=Path(folder)/FILE
        if self.path.parent.is_symlink() or self.path.is_symlink():
            raise ValueError('invalid goal path')
        self.path.parent.mkdir(parents=True,mode=0o700,exist_ok=True)
        if not self.path.exists():
            self.path.touch(mode=0o600,exist_ok=True)
        with closing(self.connect()) as db:
            db.execute('CREATE TABLE IF NOT EXISTS steps('
                       'id INTEGER PRIMARY KEY, parent TEXT NOT NULL, kind TEXT NOT NULL, '
                       'checksum TEXT NOT NULL, payload TEXT NOT NULL)')

    def connect(self):
        return sqlite3.connect(self.path,timeout=1.)

    @staticmethod
    def unpack(record):
        index,parent,kind,checksum,payload=record
        if len(payload)>2000000 or digest([index,parent,kind,payload])!=checksum:
            raise ValueError('invalid goal record')
        entry=json.loads(payload, parse_constant=_reject_json_constant)
        state=entry['state']
        if state['schema']!=SCHEMA or state['command_ready'] is not False:
            raise ValueError('invalid goal state')
        return state,entry.get('rows')

    def head(self):
        with closing(self.connect()) as db:
            row=db.execute('SELECT * FROM steps ORDER BY id DESC LIMIT 1').fetchone()
        if row is None:
            return (0,''),initial()
        return (row[0],row[3]),self.unpack(row)[0]

    def read(self):
        return self.head()[1]

    def save(self,head,kind,state,rows=None):
        index,parent=head
        payload=encode(dict(state=state,rows=rows))
        checksum=digest([index+1,parent,kind,payload])
        with closing(self.connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            current=db.execute('SELECT id,checksum FROM steps ORDER BY id DESC LIMIT 1').fetchone()
            if (current or (0,''))!=head:
                return False
            db.execute('INSERT INTO steps VALUES(?,?,?,?,?)',(index+1,parent,kind,checksum,payload))
        return True

    def change(self,command):
        for _ in range(3):
            head,state=self.head()
            new=control(state,command)
            if new==state or self.save(head,command,new):
                return new
        raise ValueError('concurrent goal change')

    def books(self):
        journal=Inquiries(self.path.parent)
        return {b:journal.knowledge(b,examples(b,102000)) for b in BODIES}

    def step(self,*,force=False,allowed=lambda:True):
        head,state=self.head()
        if state['paused'] or not allowed():
            return state
        if state['queue']:
            new,rows=evaluate(state,self.books())
            kind='review'
        else:
            journal=Inquiries(self.path.parent)
            with closing(journal.connect()) as db:
                marker=db.execute('SELECT coalesce(max(id),0) FROM contacts').fetchone()[0]
            if not force and marker==state['marker']:
                return state
            books=self.books()
            marker,demand=demand_from(journal,books)
            new=start_cycle(state,books,marker,demand)
            rows=None
            kind='survey'
        if allowed() and self.save(head,kind,new,rows):
            return json.loads(encode(new), parse_constant=_reject_json_constant)
        return self.read()

    def audit(self):
        """Повторяем выбор, виртуальные воздействия и каждое решение, включая отказы."""
        books=self.books()
        state=initial()
        head=(0,'')
        with closing(self.connect()) as db:
            for row in db.execute('SELECT * FROM steps ORDER BY id'):
                index,parent,kind,checksum,_=row
                if (index-1,parent)!=head:
                    raise ValueError('missing goal step')
                saved,measurements=self.unpack(row)
                rows=None
                if kind=='survey' and not state['queue'] and not state['paused']:
                    journal=Inquiries(self.path.parent)
                    marker,demand=demand_from(journal,books,saved['marker'])
                    state=start_cycle(state,books,marker,demand)
                elif kind=='review' and state['queue'] and not state['paused']:
                    state,rows=evaluate(state,books)
                else:
                    state=control(state,kind)
                if encode(state)!=encode(saved) or encode(rows)!=encode(measurements):
                    raise ValueError('learning replay mismatch')
                head=index,checksum
        return json.loads(encode(state), parse_constant=_reject_json_constant)
