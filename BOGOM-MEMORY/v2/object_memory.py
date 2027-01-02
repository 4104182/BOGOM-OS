# SPDX-License-Identifier: AGPL-3.0-only
"""Код формы принадлежит модели. Состояние относится к экземпляру, эпизод — к одной попытке."""
from dataclasses import dataclass
from math import isfinite
import json


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")
import sqlite3
import time
from typing import Optional, Tuple


def positive(x):
    return type(x) in (float, int) and isfinite(x) and x > 0


def label(x):
    return isinstance(x, str) and 0 < len(x) <= 128 and x.isprintable() and x.strip() == x


@dataclass(frozen=True)
class ObjectView:
    model: str
    code: str
    track: str
    revision: int
    center_m: Tuple[float, float, float]
    size_m: Tuple[float, float, float]
    distance: float
    margin: float
    observed_ns: int

    def __post_init__(self):
        if not all(map(label, (self.model, self.code, self.track))):
            raise ValueError('object reference')
        if type(self.revision) is not int or self.revision < 1:
            raise ValueError('object revision')
        if type(self.observed_ns) is not int or self.observed_ns < 0:
            raise ValueError('observation time')
        if any(type(x) is not tuple or len(x) != 3 for x in (self.center_m, self.size_m)):
            raise ValueError('object dimensions')
        if not all(positive(x) for x in self.size_m):
            raise ValueError('degenerate volume')
        if not all(type(x) in (int, float) and isfinite(x)
                   for x in (*self.center_m, self.distance, self.margin)):
            raise ValueError('nonfinite observation')
        if self.distance < 0 or self.margin < 0:
            raise ValueError('invalid match')


@dataclass(frozen=True)
class Condition:
    contents: str = 'unknown'
    sealed: Optional[bool] = None
    upright: Optional[bool] = None
    source: str = 'unknown'

    def __post_init__(self):
        if self.contents not in ('unknown', 'solid', 'empty', 'liquid', 'loose'):
            raise ValueError('contents')
        if any(v is not None and type(v) is not bool for v in (self.sealed, self.upright)):
            raise ValueError('condition')
        if self.source not in ('unknown', 'reported', 'fixture'):
            raise ValueError('condition source')

    def turn_reason(self):
        if self.upright is True:
            return 'upright required'
        if self.contents in ('liquid', 'loose') and self.sealed is not True:
            return 'spill risk'
        if self.contents == 'unknown' or self.upright is None:
            return 'unknown orientation constraints'
        if self.source != 'fixture':
            return 'unverified condition'
        return None


@dataclass(frozen=True)
class HandlingSpec:
    """Ограничения испытательного образца. К геометрии и чужим экземплярам не переносятся."""
    view: ObjectView
    state: Condition
    body_id: str
    session: str
    calibration: str
    force_limit_n: float
    compression_limit_m: float
    allow_inversion: bool = False

    def __post_init__(self):
        if type(self.view) is not ObjectView or type(self.state) is not Condition:
            raise ValueError('invalid handling evidence')
        if not all(map(label, (self.body_id, self.session, self.calibration))):
            raise ValueError('missing source')
        if not positive(self.force_limit_n) or not positive(self.compression_limit_m):
            raise ValueError('missing limits')
        if self.compression_limit_m >= self.view.size_m[0] or type(self.allow_inversion) is not bool:
            raise ValueError('handling limits')

    def scope(self):
        # Свойства и габариты ограничивают применимость опыта. Запись никогда
        # не выдаёт разрешения. Идентификатор отдельной сессии хранится в событии.
        s = self.state
        return json.dumps([self.view.model, self.view.code, self.body_id, self.calibration,
                           [round(v*1000) for v in self.view.size_m],
                           s.contents, s.sealed, s.upright, s.source, self.force_limit_n,
                           self.compression_limit_m], separators=(',', ':'), allow_nan=False)


class ObjectHistory:
    """Локальный журнал виртуальных контактов, отдельный от параметров модели."""
    def __init__(self, path=':memory:'):
        self.db = sqlite3.connect(path)
        try:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS virtual_grips_v1 (
                    id INTEGER PRIMARY KEY, scope TEXT NOT NULL, session TEXT NOT NULL,
                    track TEXT NOT NULL, revision INTEGER NOT NULL, created_ns INTEGER NOT NULL,
                    position TEXT NOT NULL, size TEXT NOT NULL, match_distance REAL NOT NULL,
                    margin REAL NOT NULL, result TEXT NOT NULL, peak_n REAL NOT NULL,
                    compression_m REAL NOT NULL, slope_n_m REAL, UNIQUE(session,track,revision));
                CREATE TABLE IF NOT EXISTS virtual_predictions_v1 (
                    episode INTEGER PRIMARY KEY REFERENCES virtual_grips_v1(id),
                    forecast TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS grip_context_v1 ON virtual_grips_v1(scope,id);
            """)
        except BaseException:
            self.db.close()
            raise

    def close(self):
        self.db.close()

    def record(self, spec, result, peak, compression, slope, *, forecast=None):
        if type(spec) is not HandlingSpec or spec.state.source != 'fixture' or not label(result):
            raise ValueError('unverified episode')
        if not all(type(x) in (float, int) and isfinite(x) and x >= 0 for x in (peak, compression)):
            raise ValueError('invalid measurement')
        if slope is not None and not positive(slope):
            raise ValueError('contact slope')
        if result == 'placed' and (not 0 < peak <= spec.force_limit_n or
                                   not 0 < compression <= spec.compression_limit_m):
            raise ValueError('unconfirmed success')
        v = spec.view
        with self.db:
            cursor=self.db.execute('''INSERT INTO virtual_grips_v1
                (scope,session,track,revision,created_ns,position,size,match_distance,margin,
                 result,peak_n,compression_m,slope_n_m) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (spec.scope(), spec.session, v.track, v.revision, time.time_ns(),
                 json.dumps(v.center_m, allow_nan=False), json.dumps(v.size_m, allow_nan=False), v.distance, v.margin,
                 result, peak, compression, slope))

            if forecast is not None:
                if type(forecast) is not dict:
                    raise ValueError('forecast type')
                encoded=json.dumps(forecast,allow_nan=False,separators=(',',':'))
                if len(encoded)>65536:
                    raise ValueError('forecast size')
                self.db.execute('INSERT INTO virtual_predictions_v1 VALUES(?,?)',
                                (cursor.lastrowid,encoded))

    def _forecasts(self, spec):
        """Берём кривые только из завершённых предыдущих сеансов той же калибровки."""
        rows=self.db.execute("""SELECT g.result,p.forecast FROM virtual_grips_v1 g
            LEFT JOIN virtual_predictions_v1 p ON p.episode=g.id
            WHERE g.scope=? AND g.session<>? ORDER BY g.id DESC LIMIT 8""",
            (spec.scope(),spec.session))
        for status,record in rows:
            if status!='placed':
                break
            if record is None:
                continue
            if not isinstance(record,str) or len(record)>65536:
                raise ValueError('invalid forecast')
            summary=json.loads(record, parse_constant=_reject_json_constant)
            if type(summary) is not dict:
                raise ValueError('invalid forecast')
            yield summary

    def related_studies(self,spec):
        """Отдельный подбор похожих форм. Не переносим название, позу или разрешения."""
        def context(key):
            return key[0],key[2:4],key[5:]
        target=context(json.loads(spec.scope(), parse_constant=_reject_json_constant))
        rows=self.db.execute("""SELECT g.scope,g.result,p.forecast FROM virtual_grips_v1 g
            LEFT JOIN virtual_predictions_v1 p ON p.episode=g.id
            WHERE g.session<>? ORDER BY g.id DESC LIMIT 128""",(spec.session,))
        blocked=set()
        for key,status,payload in rows:
            if key in blocked or context(json.loads(key, parse_constant=_reject_json_constant))!=target:
                continue
            if status!='placed':
                blocked.add(key)
            elif payload and len(payload)<=65536:
                entry=json.loads(payload, parse_constant=_reject_json_constant)
                if type(entry) is dict and type(entry.get('study')) is dict:
                    yield entry['study']

    def studies(self,spec):
        return [s['study'] for s in self._forecasts(spec) if 'study' in s]

    def responses(self,spec):
        result=[]
        for summary in self._forecasts(spec):
            pair=summary.get('learned')
            if pair is not None:
                if not isinstance(pair,list) or len(pair)!=2 or not all(map(positive,pair)):
                    raise ValueError('invalid response')
                result.append(tuple(pair))
        return result

    def cautious_step(self, spec, default):
        """Опыт может только уменьшить шаг. После сбоя прежние успехи не используются."""
        if not positive(default):
            raise ValueError('step')
        rows = self.db.execute('''SELECT result, slope_n_m FROM virtual_grips_v1
            WHERE scope=? ORDER BY id DESC LIMIT 8''', (spec.scope(),))
        step, count = default, 0
        for result, slope in rows:
            if result != 'placed':
                if not count:
                    step *= .5
                break
            if positive(slope):
                count += 1
                step = min(step, spec.force_limit_n / (16*slope))
        return max(default/4, step), count
