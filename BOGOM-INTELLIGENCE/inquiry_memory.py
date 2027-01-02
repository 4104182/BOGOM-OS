# SPDX-License-Identifier: AGPL-3.0-only
"""Отдельный журнал поиска и пересмотра. Порядок решений проверяем по исходным кадрам."""
from contextlib import closing
from functools import lru_cache
from hashlib import sha256
import json


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")
from pathlib import Path
import sqlite3

from contact_inquiry import Knowledge,advance,calibrate,context,investigate,station_of
from experiment_memory import _ensure_private_file, encode
from plan_evidence import digest


def replay_contact(book,record,prior=None):
    if (type(record) is not dict or record.get('source')!='virtual' or
            record.get('command_ready') is not False or record['knowledge']!=book.key
            or len(encode(record))>180000):
        raise ValueError('invalid knowledge evidence')
    def reader(q):
        if q['kind']=='pulse':
            return dict(request=q,signals=record['signals'],reset=True)
        other=q['instrument']==1
        data=record['secondary' if other else 'primary']
        return dict(request=q,dependencies=record['second_dependencies' if other else 'dependencies'],
                    packet=data['packets'][q['request']['sequence']-1])
    verified=investigate(book,station_of(record['station']),record['seed'],reader,prior,record['method'],record.get('policy'))
    if encode(verified)!=encode(record):
        raise ValueError('knowledge replay mismatch')
    return json.loads(encode(verified), parse_constant=_reject_json_constant)


@lru_cache(maxsize=3)
def _load(payload):
    return Knowledge(json.loads(payload, parse_constant=_reject_json_constant))


class Inquiries:
    def __init__(self,folder):
        folder=Path(folder)
        self.path=folder/'inquiry-v1.sqlite3'
        if folder.is_symlink() or self.path.is_symlink():
            raise ValueError('invalid knowledge path')
        folder.mkdir(parents=True,mode=0o700,exist_ok=True)
        _ensure_private_file(self.path,'invalid knowledge path')
        with closing(self.connect()) as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS lessons(
                body TEXT PRIMARY KEY, checksum TEXT UNIQUE NOT NULL, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS contacts(
                id INTEGER PRIMARY KEY, session TEXT UNIQUE NOT NULL, body TEXT NOT NULL,
                context TEXT NOT NULL, checksum TEXT UNIQUE NOT NULL, payload TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS contact_order ON contacts(context,id);''')

    def connect(self):
        return sqlite3.connect(self.path,timeout=1.)

    def knowledge(self,body,examples=None):
        with closing(self.connect()) as db:
            archived=db.execute('SELECT checksum,payload FROM lessons WHERE body=?',(body,)).fetchone()
        if archived is None:
            if examples is None:
                raise ValueError('missing knowledge archive')
            payload=encode(calibrate(body,examples))
            book=_load(payload)
            with closing(self.connect()) as db,db:
                db.execute('INSERT INTO lessons VALUES(?,?,?)',(body,book.key,payload))
            return book
        key,payload=archived
        if len(payload)>6000000 or sha256(payload.encode()).hexdigest()!=key:
            raise ValueError('lesson modified')
        book=_load(payload)
        if book.body!=body or book.key!=key:
            raise ValueError('lesson context mismatch')
        return book

    def history(self,db,book,key,through=2**63-1):
        state=latest=None
        last=0
        for index,session,body,checksum,payload in db.execute(
                'SELECT id,session,body,checksum,payload FROM contacts WHERE context=? AND id<=? ORDER BY id',(key,through)):
            if len(payload)>180000 or sha256(payload.encode()).hexdigest()!=checksum:
                raise ValueError('changed contact evidence')
            r=json.loads(payload, parse_constant=_reject_json_constant)
            if (r['method']!='active' or r['session']!=session or r['body']!=body or
                    r['context']!=key or book.body!=body):
                raise ValueError('misdirected contact')
            latest=replay_contact(book,r,state)
            state=advance(state,latest)
            last=index
        return last,state,latest

    def latest(self):
        with closing(self.connect()) as db:
            db.execute('BEGIN')
            entry=db.execute('SELECT body,context FROM contacts ORDER BY id DESC LIMIT 1').fetchone()
            if entry is None:
                return None
            book=self.knowledge(entry[0])
            return self.history(db,book,entry[1])[2]

    def study(self,book,station,seed,sensor):
        key=context(station,book.body)
        if self.knowledge(book.body).key!=book.key:
            raise ValueError('different learning archive')
        with closing(self.connect()) as db:
            db.execute('BEGIN')
            if db.execute('SELECT 1 FROM contacts WHERE session=?',(station.session,)).fetchone():
                raise ValueError('repeated contact')
            index,prior,_=self.history(db,book,key)
        policy=None
        if (self.path.parent/'goals-v1.sqlite3').exists():
            from curriculum_memory import current_policy
            policy=current_policy(self.path.parent,book)
        result=investigate(book,station,seed,sensor,prior,policy=policy)
        r=replay_contact(book,result,prior)
        with closing(self.connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT coalesce(max(id),0) FROM contacts WHERE context=?',(key,)).fetchone()[0]!=index:
                raise ValueError('concurrent contact')
            db.execute('INSERT INTO contacts(session,body,context,checksum,payload) VALUES(?,?,?,?,?)',
                       (station.session,book.body,key,digest(r),encode(r)))
        return r
