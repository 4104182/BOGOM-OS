# SPDX-License-Identifier: AGPL-3.0-only
"""История локальных опытов. Прежняя связь может изменить порядок проверок, но не вывод."""
import errno
import json
import os
from pathlib import Path
import sqlite3
import stat

from causal_study import Experiment, Station, Measurement, SCHEMA, FACTORS, OUTPUTS, RESOLUTION


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")


def _ensure_private_file(path, message='invalid storage path'):
    try:
        fd = os.open(
            path,
            os.O_CREAT
            | os.O_RDWR
            | getattr(os, 'O_NOFOLLOW', 0)
            | getattr(os, 'O_NONBLOCK', 0)
            | getattr(os, 'O_CLOEXEC', 0),
            0o600,
        )
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ValueError(message) from exc
        raise
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(message)
        if hasattr(os, 'fchmod') and stat.S_IMODE(st.st_mode) != 0o600:
            os.fchmod(fd, 0o600)
    finally:
        os.close(fd)


def encode(data):
    return json.dumps(data,sort_keys=True,allow_nan=False,separators=(',',':'))


def replay(record):
    """Воспроизводим все решения по измерениям. Выводам из готовой сводки не доверяем."""
    if type(record) is not dict or record.get('schema')!=SCHEMA or len(encode(record))>170000:
        raise ValueError('bad experiment format')
    if record.get('status') not in ('complete','limited'):
        raise ValueError('unfinished experiment')
    kwargs=dict(record['station'])
    kwargs['geometry']=tuple(kwargs['geometry'])
    run=Experiment(Station(**kwargs),record['seed'],record['budget'],record['hints'],record['reference'])
    for row in record['log']:
        request=run.next()
        if request is None or request.cell!=row['cell']:
            raise ValueError('invalid trial order')
        run.observe(Measurement(**row['reading']))
    if run.next() is not None or encode(run.result())!=encode(record):
        raise ValueError('experiment replay mismatch')
    return run.result()


def priority(record):
    """По одному самому сильному контрасту каждого фактора. Измерения всегда новые."""
    strongest={}
    for row in record['comparisons']:
        for i,k in enumerate(OUTPUTS):
            value=row['effects'][k]
            if value['status'] in ('increase','decrease'):
                idx=FACTORS.index(row['factor'])
                score=abs(value['predicted'])/RESOLUTION[i]
                if idx not in strongest or strongest[idx][0]<score:
                    strongest[idx]=(score,row['base'])
    return [(i,base) for i,(_,base) in strongest.items()]


class Experiments:
    def __init__(self,folder):
        folder=Path(folder)
        path=folder/'experiments-v1.sqlite3'
        if folder.is_symlink() or path.is_symlink():
            raise ValueError('invalid experiment storage')
        folder.mkdir(parents=True,exist_ok=True,mode=0o700)
        _ensure_private_file(path,'invalid experiment storage')
        self.path=path
        db=self.connect()
        try:
            db.executescript('''CREATE TABLE IF NOT EXISTS runs(
                id INTEGER PRIMARY KEY, session TEXT UNIQUE NOT NULL, scope TEXT NOT NULL,
                local_sample INTEGER, evidence TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS local_scope ON runs(scope,id);''')
        finally:
            db.close()

    def connect(self):
        return sqlite3.connect(self.path,timeout=.3)

    def save(self,report,local_sample=None):
        data=replay(report)
        st=data['station']
        station=Station(**st)
        db=self.connect()
        try:
            with db:
                db.execute('INSERT INTO runs(session,scope,local_sample,evidence) VALUES(?,?,?,?)',
                           (st['session'],encode(station.key()),local_sample,encode(data)))
        finally:
            db.close()

    def lookup(self,station=None):
        db=self.connect()
        try:
            if station is None:
                row=db.execute('SELECT evidence,local_sample FROM runs ORDER BY id DESC LIMIT 1').fetchone()
            else:
                row=db.execute('SELECT evidence,local_sample FROM runs WHERE scope=? ORDER BY id DESC LIMIT 1',
                               (encode(station.key()),)).fetchone()
            if not row:
                return None,None
            evidence=replay(json.loads(row[0], parse_constant=_reject_json_constant))
            if station is not None and Station(**evidence['station']).key()!=station.key():
                raise ValueError('wrong calibration or geometry')
            return evidence,row[1]
        finally:
            db.close()

    def suggest(self,station):
        evidence,_=self.lookup(station)
        if not evidence or evidence['status']!='complete':
            return (),()
        comparisons=[]
        for row in evidence['comparisons']:
            for i,key in enumerate(OUTPUTS):
                effect=row['effects'][key]
                if effect['status']!='inconclusive':
                    comparisons.append((FACTORS.index(row['factor']),row['base'],i,effect['predicted']))
        return priority(evidence),comparisons
