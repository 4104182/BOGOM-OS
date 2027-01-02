# SPDX-License-Identifier: AGPL-3.0-only
"""История переноса. Исходные опыты остаются в своём журнале."""
from contextlib import closing
import json


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")
from pathlib import Path
import sqlite3

from causal_study import Station
from contact_transfer import Transfer, Packet, observation, previous
from experiment_memory import Experiments, _ensure_private_file, encode
from physical_concepts import Concepts, digest


def verify(record,model):
    """Воспроизводим протокол с тем словарём, который был доступен до проверки."""
    if (type(record) is not dict or record.get('schema')!='bogom.transfer/1'
            or len(record['packets'])!=16 or len(encode(record))>40000):
        raise ValueError('invalid transfer record')
    st = dict(record['station'])
    st['geometry'] = tuple(st['geometry'])
    run = Transfer(Station(**st),record['body'],record['seed'],model)
    for packet in record['packets']:
        run.next()
        run.observe(Packet(**packet))
    if run.next() is not None or encode(run.result())!=encode(record):
        raise ValueError('transfer replay mismatch')
    return observation(run.station,run.log,run.body)


class Library:
    """Обучение сериями. Ни один ответ серии не участвует в прогнозах той же серии."""
    def __init__(self,folder):
        self.legacy = Experiments(folder)
        self.path = Path(folder)/'concepts-v1.sqlite3'
        if self.path.parent.is_symlink() or self.path.is_symlink():
            raise ValueError('invalid concept storage')
        _ensure_private_file(self.path,'invalid concept storage')
        with closing(self.connect()) as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS batches(
                id INTEGER PRIMARY KEY, horizon INTEGER NOT NULL, vocabulary TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS trials(
                id INTEGER PRIMARY KEY, batch INTEGER NOT NULL REFERENCES batches(id),
                session TEXT UNIQUE NOT NULL, evidence TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS batch_order ON trials(batch,id);''')
        self.samples = []
        self.ordered = []
        self.last = None
        self.version = 0
        self.known = {}
        with closing(self.connect()) as db:
            db.execute('BEGIN')
            for index,horizon,vocabulary in db.execute('SELECT * FROM batches ORDER BY id'):
                # Архивные прогнозы до сборки 23 воспроизводятся с прежней
                # политикой. Для последующих серий сохраняем версию явно.
                legacy=not vocabulary.startswith('v2:')
                model = self._before(horizon,legacy=legacy)
                if ('' if legacy else 'v2:')+digest(model.summary())!=vocabulary:
                    raise ValueError('changed transfer history')
                count = 0
                for session,encoded in db.execute(
                        'SELECT session,evidence FROM trials WHERE batch=? ORDER BY id',(index,)):
                    self.last = json.loads(encoded, parse_constant=_reject_json_constant)
                    row = verify(self.last,model)
                    if session!=row['session']:
                        raise ValueError('mismatched transfer')
                    self.samples.append(row)
                    count += 1
                if not count:
                    raise ValueError('empty training batch')
                self.ordered.extend(sorted(self.samples[-count:],key=lambda q:q['session']))
                self.version = index
        with closing(self.legacy.connect()) as db:
            self.horizon = db.execute('SELECT coalesce(max(id),0) FROM runs').fetchone()[0]
        self.model = self._before(self.horizon)

    def connect(self):
        return sqlite3.connect(self.path,timeout=.3)

    def _before(self,horizon,*,legacy=False):
        with closing(self.legacy.connect()) as db:
            prior = db.execute('SELECT id,evidence FROM runs WHERE id<=? ORDER BY id DESC LIMIT 48',
                               (horizon,)).fetchall()
        examples = []
        for index,record in reversed(prior):
            if index not in self.known:
                self.known[index] = previous(json.loads(record, parse_constant=_reject_json_constant))
            if self.known[index]:
                examples.append(self.known[index])
        # Последние 512 проверок участвуют в текущем словаре. Архив остаётся целиком.
        return Concepts(examples+(self.samples if legacy else self.ordered)[-512:],legacy=legacy)

    def add(self,records):
        if not 1<=len(records)<=256:
            raise ValueError('invalid training batch')
        verified = [verify(r,self.model) for r in records]
        with closing(self.connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT coalesce(max(id),0) FROM batches').fetchone()[0]!=self.version:
                raise ValueError('concurrent training')
            index = db.execute('INSERT INTO batches(horizon,vocabulary) VALUES(?,?)',
                               (self.horizon,"v2:"+digest(self.model.summary()))).lastrowid
            db.executemany('INSERT INTO trials(batch,session,evidence) VALUES(?,?,?)',
                [(index,row['session'],encode(r)) for row,r in zip(verified,records)])
        self.last = records[-1]
        self.samples.extend(verified)
        self.ordered.extend(sorted(verified,key=lambda q:q["session"]))
        self.version = index
        self.model = self._before(self.horizon)
