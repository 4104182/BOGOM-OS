# SPDX-License-Identifier: AGPL-3.0-only
"""Проверяемая история наблюдений, прогнозов и изменений модели виртуального мира."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from experiment_memory import _ensure_private_file, encode
from world_model import Scope,Reading,SCHEMA
from plan_evidence import rows
from world_session import Session,LIMIT
from deliberation import Deliberation,SCHEMA_2


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")


def scope_of(record):
    spec=dict(record['scope'])
    spec['goal']=tuple(spec['goal'])
    return Scope(**spec)


def replay_world(record,history):
    if (type(record) is not dict or record.get('schema') not in (SCHEMA,SCHEMA_2) or
            not 1<=len(record['events'])<=LIMIT or len(encode(record))>2000000):
        raise ValueError('invalid world evidence')
    events=iter(record['events'])
    def read(q):
        event=next(events,None)
        if not event:
            raise ValueError('missing world observation')
        return Reading(q,**event['reading'])
    session=Deliberation if record['schema']==SCHEMA_2 else Session
    trial=session(scope_of(record),history)
    trial.replay_record=record
    confirmed=trial.run(read)
    if encode(confirmed)!=encode(record):
        raise ValueError('world replay mismatch')
    return json.loads(encode(confirmed), parse_constant=_reject_json_constant)


def retain(history,record):
    # Неуспешная попытка остаётся в журнале. Её оценки не меняют рабочие гипотезы.
    if (record.get('source')!='virtual' or record.get('command_ready') is not False
            or record.get('status')!='reached' or record.get('schema') not in (SCHEMA,SCHEMA_2)
            or ('influence' in record and not record['influence']['reached_by_action'])
            or any(v.get('stop') for v in record.get('reviews',()))):
        return history
    versions=record['versions']
    if 'motion_review' in record:
        # После смены режима только последняя версия может стать гипотезой
        # для новой попытки. Первичные события и прежние версии остаются в runs.
        checks=record['motion_review']['versions']
        if (not checks or len(checks)!=len(versions)
                or checks[-1]['status'] not in ('improved','consistent')):
            return history
        versions=versions[-1:]
    updated=list(history)
    for version in versions:
        item={key:version[key] for key in ('origin','model')}
        updated=[item]+[old for old in updated if old['model']!=item['model']]
    return updated[:4]


class Worlds:
    def __init__(self,folder):
        folder=Path(folder)
        self.path=folder/'world-v1.sqlite3'
        if folder.is_symlink() or self.path.is_symlink():
            raise ValueError('invalid world storage')
        folder.mkdir(parents=True,mode=0o700,exist_ok=True)
        _ensure_private_file(self.path,'invalid world storage')
        with closing(self.connect()) as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS runs(
                id INTEGER PRIMARY KEY, scope TEXT NOT NULL, session TEXT UNIQUE NOT NULL,
                record TEXT NOT NULL, checksum TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS world_scope ON runs(scope,id);
                CREATE TABLE IF NOT EXISTS reviews(
                    session TEXT NOT NULL, seq INTEGER NOT NULL, fingerprint TEXT UNIQUE NOT NULL,
                    previous TEXT UNIQUE, payload TEXT NOT NULL, PRIMARY KEY(session,seq),
                    FOREIGN KEY(session) REFERENCES runs(session));''')

    def connect(self):
        return sqlite3.connect(self.path,timeout=.5)

    def history(self,db,key,through=None):
        history=[]
        latest=None
        last_id=0
        # Каждый эпизод содержит полный снимок доступных тогда гипотез.
        # Пересчитываем последние четыре серии вместе с неудачными попытками.
        start=db.execute('SELECT id FROM runs WHERE scope=? AND (? IS NULL OR id<=?) ORDER BY id DESC LIMIT 1 OFFSET 3',
                         (key,through,through)).fetchone()
        for index,session,payload,checksum in db.execute(
                'SELECT id,session,record,checksum FROM runs WHERE scope=? AND id>=? AND (? IS NULL OR id<=?) ORDER BY id',
                (key,start[0] if start else 0,through,through)):
            if sha256(payload.encode()).hexdigest()!=checksum:
                raise ValueError('damaged world journal')
            stored=json.loads(payload, parse_constant=_reject_json_constant)
            if latest is None and start:
                history=stored['history']
                if len(history)>4:
                    raise ValueError('invalid snapshot')
            latest=replay_world(stored,history)
            saved=db.execute('SELECT seq,fingerprint,previous,payload FROM reviews WHERE session=? ORDER BY seq',
                             (session,)).fetchall()
            if saved!=[(seq,*row) for seq,row in enumerate(rows(latest))]:
                raise ValueError('changed review chain')
            spec=scope_of(latest)
            if spec.session!=session or encode(spec.key())!=key:
                raise ValueError('world context changed')
            history=retain(history,latest)
            last_id=index
        return last_id,history,latest

    def recall(self,session):
        """Повтор строго до указанной попытки. Следующая не заменяет прошлую."""
        with closing(self.connect()) as db:
            db.execute('BEGIN')
            row=db.execute('SELECT id,scope FROM runs WHERE session=?',(session,)).fetchone()
            if row:
                index,_,result=self.history(db,row[1],through=row[0])
                if index!=row[0] or result['scope']['session']!=session:
                    raise ValueError('wrong world session')
                return result
            return None

    def latest(self):
        with closing(self.connect()) as db:
            db.execute('BEGIN')
            row=db.execute('SELECT scope FROM runs ORDER BY id DESC LIMIT 1').fetchone()
            return self.history(db,row[0])[2] if row else None

    def study(self,scope,sensor):
        key=encode(scope.key())
        with closing(self.connect()) as db:
            db.execute('BEGIN')
            index,history,_=self.history(db,key)
        report=Deliberation(scope,history).run(sensor)
        checked=replay_world(report,history)
        payload=encode(checked)
        with closing(self.connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT coalesce(max(id),0) FROM runs WHERE scope=?',(key,)).fetchone()[0]!=index:
                raise ValueError('concurrent world update')
            db.execute('INSERT INTO runs(scope,session,record,checksum) VALUES(?,?,?,?)',
                       (key,scope.session,payload,sha256(payload.encode()).hexdigest()))
            db.executemany('INSERT INTO reviews(session,seq,fingerprint,previous,payload) VALUES(?,?,?,?,?)',
                           [(scope.session,seq,*row) for seq,row in enumerate(rows(checked))])
        return checked
