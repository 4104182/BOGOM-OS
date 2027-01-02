# SPDX-License-Identifier: AGPL-3.0-only
"""Индекс эпизодов профиля. Имена и сходство дают ссылки, а не тождество."""
from __future__ import annotations
from contextlib import closing, contextmanager
from dataclasses import dataclass
from hashlib import sha256
import errno
import json
import os
from pathlib import Path
import sqlite3
import stat
import time
import unicodedata


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")


def key(text):
    return ' '.join(unicodedata.normalize('NFC', text).casefold().replace('ё', 'е').split())


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return sha256(encode(value).encode()).hexdigest()


@dataclass(frozen=True)
class Event:
    number: int
    when: int
    kind: str
    term: str
    data: dict
    replaces: int | None


@dataclass(frozen=True)
class Episode:
    identity: str
    events: tuple[Event, ...]

    @property
    def origin(self):
        return self.events[0].data

    def active(self, kind):
        retired = {row.replaces for row in self.events}
        return [r for r in self.events if r.kind == kind and r.number not in retired]

    @property
    def finding(self):
        # Заметка после опыта не меняет ни его результат, ни отзыв.
        rows = self.active('finding')
        return rows[0] if len(rows)==1 and not self.active('revocation') else None

    @property
    def title(self):
        names = self.active('name')
        return names[-1].data['text'] if names else self.origin['title']


def _ensure_private_file(path, message='unsafe memory path'):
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


class Meanings:
    """Первичные журналы остаются у владельцев. Здесь нет допуска к действию."""
    def __init__(self, folder):
        self.path = Path(folder) / 'semantic-v1.sqlite3'

    @contextmanager
    def transaction(self, write=False):
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError('unsafe memory path')
        if write:
            self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            _ensure_private_file(self.path, 'unsafe memory path')
        with closing(sqlite3.connect(self.path, timeout=.2)) as db, db:
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            if write:
                db.execute('''CREATE TABLE IF NOT EXISTS meanings(
                    id INTEGER PRIMARY KEY, episode TEXT, stamp INTEGER, kind TEXT,
                    term TEXT, payload TEXT, replaces INTEGER UNIQUE, checksum TEXT)''')
                db.execute('CREATE INDEX IF NOT EXISTS by_episode ON meanings(episode,id)')
                db.execute('CREATE INDEX IF NOT EXISTS by_term ON meanings(kind,term)')
            yield db

    @staticmethod
    def _read(db, identity):
        rows = []
        previous = identity
        for n, stamp, kind, term, payload, replaces, check in db.execute(
                'SELECT id,stamp,kind,term,payload,replaces,checksum FROM meanings '
                'WHERE episode=? ORDER BY id', (identity,)):
            if check != digest([previous, n, stamp, kind, term, payload, replaces]):
                raise ValueError('broken semantic record')
            rows.append(Event(n, stamp, kind, term, json.loads(payload, parse_constant=_reject_json_constant), replaces))
            previous = check
        if rows and (rows[0].kind != 'origin' or digest(rows[0].data['source']) != identity):
            raise ValueError('wrong semantic source')
        return Episode(identity, tuple(rows)), previous

    @staticmethod
    def _append(db, identity, previous, kind, term, data, replaces=None):
        stamp = time.time_ns()
        payload = encode(data)
        n = db.execute('SELECT coalesce(max(id),0)+1 FROM meanings').fetchone()[0]
        check = digest([previous, n, stamp, kind, term, payload, replaces])
        db.execute('INSERT INTO meanings VALUES(?,?,?,?,?,?,?,?)',
                   (n, identity, stamp, kind, term, payload, replaces, check))
        return check

    def remember(self, source, title, *, visual=None, parent=None):
        """Повтор того же события идемпотентен. Два одинаковых объекта различимы."""
        if source['kind'] not in ('display', 'comparison', 'world', 'scene', 'word', 'problem',
                                  'information', 'hypothesis', 'inner_world') or not title:
            raise ValueError('missing origin')
        identity = digest(source)
        data = dict(source=source, title=title, visual=visual, parent=parent)
        with self.transaction(True) as db:
            item, previous = self._read(db, identity)
            if item.events:
                if encode(item.origin) != encode(data):
                    raise ValueError('source collision')
                return identity
            if parent and not self._read(db, parent)[0].events:
                raise ValueError('unknown parent')
            previous = self._append(db, identity, previous, 'origin', key(title), data)
            if visual:
                self._append(db, identity, previous, 'mesh', visual['geometry'], {})
        return identity

    def add(self, identity, kind, data, *, replaces=None, basis=None):
        """Исправление относится к одной записи. Два поздних ответа её не раздваивают."""
        if kind not in ('name', 'note', 'view', 'state', 'turn', 'measurement', 'change', 'received', 'shape_trial', 'purpose', 'withdraw',
                         'facet_prediction', 'facet_scan', 'cause_plan', 'cause_result', 'analog_fact', 'analog_guess', 'concept_trial'):
            raise ValueError('unknown association')
        term = key(data['text']) if kind in ('name', 'note') else ''
        if kind in ('shape_trial', 'facet_prediction', 'facet_scan', 'cause_plan', 'cause_result', 'analog_fact', 'analog_guess', 'concept_trial'):
            term = data['version']
        elif kind == 'purpose':
            term = key(data['purpose'])
        elif kind == 'change':
            term = data['action']
        elif kind == 'measurement':
            term = data['criterion']
        elif kind == 'state':
            term = data['contents']
        if kind in ('name', 'note') and not 1 <= len(term) <= (60 if kind == 'name' else 500):
            raise ValueError('invalid label')
        with self.transaction(True) as db:
            item, previous = self._read(db, identity)
            if not item.events:
                raise ValueError('missing episode')
            if kind in ('analog_fact', 'analog_guess', 'concept_trial'):
                if item.origin['source']['kind'] != 'problem' or not term:
                    raise ValueError('missing task')
                facts = [e for e in item.active('analog_fact') if e.term == term]
                if basis is not None and basis!=[e.number for e in facts]:
                    raise ValueError('changed example basis')
                if any((e.data['fields'], e.data['mode']) != (data['fields'], data['mode'])
                       for e in facts):
                    raise ValueError('changed task schema')
                if kind=='concept_trial':
                    controls = data['controls']
                    plans = item.active('concept_trial')
                    pause = (data['stage']=='no_test' and not controls and plans
                             and data.get('previous')==plans[-1].number)
                    count = len(controls)
                    kind_name = data['rule']['kind']
                    valid_count = (4<=count<=18 if kind_name=='composition' else
                                   count==2*(len(data['rule']['ranges'])-1) if kind_name=='regions'
                                   else count==2)
                    if (not facts or data['target']!=[e.number for e in facts]
                            or data['executable'] is not False
                            or any(e.data['review']=='conflict' for e in facts)
                            or (not pause and (not valid_count or data['stage']!='test'
                                               or any(type(c['expected']) is not bool for c in controls)
                                               or len({c['expected'] for c in controls})!=2
                                               or len({tuple(c['inputs']) for c in controls})!=count))
                            or any(c['inputs']==e.data['inputs'] for c in controls for e in facts)):
                        raise ValueError('invalid trial basis')
                    if any(e.data==data for e in item.active(kind)):
                        return
                prior = next((e for e in facts if e.data['inputs']==data.get('inputs')), None)
                if kind == 'analog_fact' and replaces != (prior.number if prior else None):
                    raise ValueError('changed example')
                if kind=='analog_fact' and 'acquisition' in data:
                    check = self._read(db,data['acquisition'])[0]
                    finding = check.finding
                    design = check.active('design')
                    if (not check.events or check.origin['source']['kind']!='information'
                            or check.origin['parent']!=identity or not finding or len(design)!=1
                            or finding.data['status']!='resolved' or not finding.data['spent']
                            or finding.data['answer'] is not data['outcome']
                            or encode(design[0].data['question'])!=encode(dict(zip(data['fields'],data['inputs'])))):
                        raise ValueError('unconfirmed observation')
                if kind == 'analog_guess':
                    if (prior or not facts or data['target'] != [e.number for e in facts]
                            or any(e.data.get('review')=='conflict' for e in facts)):
                        raise ValueError('changed prediction basis')
                    if any(e.data==data for e in item.active(kind)):
                        return
            if replaces is not None:
                target = next((r for r in item.events if r.number == replaces), None)
                if (not target or target.kind not in ('note', 'name', 'state', 'purpose', 'analog_fact')
                        or (kind == 'purpose' and term != target.term)
                        or kind not in (target.kind, 'withdraw') or target not in item.active(target.kind)):
                    raise ValueError('invalid revision')
            elif kind == 'withdraw':
                raise ValueError('missing revision')
            elif kind in ('shape_trial', 'purpose', 'facet_prediction', 'facet_scan', 'cause_plan', 'cause_result') and any(r.term == term for r in item.active(kind)):
                if kind == 'purpose':
                    raise ValueError('concurrent report')
                return
            elif kind in ('name', 'note', 'measurement') and any(r.term == term for r in item.active(kind)):
                return
            self._append(db, identity, previous, kind, term, data, replaces)

    def get(self, identity):
        if not self.path.exists():
            return None
        with self.transaction() as db:
            item = self._read(db, identity)[0]
            return item if item.events else None

    def word(self, label):
        return self.get(digest(dict(kind='word', term=key(label))))

    def define(self, label, meaning, *, revise=False):
        prior = self.word(label)
        notes = prior.active('note') if prior else []
        if revise and not notes:
            return None
        if not 1 <= len(meaning.strip()) <= 500:
            raise ValueError('bad definition')
        identity = prior.identity if prior else self.remember(dict(kind='word', term=key(label)), label)
        self.add(identity, 'note', dict(text=meaning), replaces=notes[-1].number if revise else None)
        return identity

    def find(self, term, kind='name', limit=6):
        """При неоднозначности сохраняем несколько кандидатов без автоматического выбора."""
        if (not term and kind not in ('turn', 'view')) or not self.path.exists():
            return []
        term = key(term)
        result = []
        with self.transaction() as db:
            condition = 'instr(term,?)>0' if kind == 'note' else 'term=?'
            if kind == 'mesh':
                condition += " AND episode IN (SELECT episode FROM meanings WHERE kind='name')"
            for (identity,) in db.execute(
                    'SELECT episode FROM meanings WHERE kind=? AND ' + condition +
                    ' GROUP BY episode ORDER BY max(id) DESC', (kind, term)):
                item = self._read(db, identity)[0]
                if any((term in r.term if kind == 'note' else r.term == term) for r in item.active(kind)):
                    result.append(item)
                    if len(result) == limit:
                        break
        return result
