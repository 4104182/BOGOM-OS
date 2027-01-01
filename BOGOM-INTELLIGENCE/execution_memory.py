# SPDX-License-Identifier: AGPL-3.0-only
"""Основания виртуального сравнения. Поздние наблюдения не заменяют исходную запись."""
import json


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")
from math import isfinite

from causal_study import settings
from execution_trace import TICKS, verify_record, window
from experiment_memory import encode
from plan_evidence import digest
import surface_trace

VERSION = 'bogom.comparison/2'


def install(db):
    db.execute('CREATE TABLE IF NOT EXISTS contact_reviews('
               'series INTEGER, revision INTEGER, parent TEXT, payload TEXT, checksum TEXT,'
               'PRIMARY KEY(series,revision))')
    db.execute('CREATE TABLE IF NOT EXISTS contact_heads('
               'series INTEGER PRIMARY KEY, revision INTEGER, checksum TEXT)')


def start(db, series, key):
    db.execute('INSERT INTO contact_heads VALUES(?,0,?)', (series, key))


def roots(readers, channels):
    """Корни отказа задаёт стенд до начала опыта. В сообщении прибора их выбирать нельзя."""
    used = {'cell', 'drive', *channels}
    for group in channels.values():
        if isinstance(group, (list, tuple)):
            used.update(x for x in group if type(x) is str)
    if len(readers) > 4:
        raise ValueError('too many witnesses')
    for origin, reader in readers.items():
        if (type(origin) is not str or not origin.isascii() or not origin.isalnum()
                or len(origin) > 48 or origin in used or not callable(reader)):
            raise ValueError('unbound execution witness')
    if len(set(map(id, readers.values()))) != len(readers):
        raise ValueError('duplicate witness')
    return sorted(readers)


def records(event):
    if not event['facts']:
        return
    for body in event['preview']['order']:
        for index, pair in enumerate(event['facts'].get(body, [])):
            for channel, record in enumerate(pair):
                yield (body, index, channel), record


def check_trace(event, key, record):
    body, index, channel = key
    if event['schema'] != VERSION:
        return 'missing'
    result = verify_record(record)
    if result != 'confirmed':
        return result
    expected = record['execution']['expected']
    session = window(event['seed'] + index, channel, event['forecast'])
    if (expected['session'] != session or expected['track'] != 'blind'
            or record['forecast'] != event['forecast'] or record['body'] != body
            or record['channel'] != channel
            or record['subject'] != event['preview']['objects'][index]):
        return 'contradicted'
    return 'confirmed'


def scope(event, key, record):
    """Адрес запрошенной записи. Само значение, объект контакта и прогноз не передаются."""
    body, index, channel = key
    trace = record['execution']
    return dict(series=event['series'], forecast=event['forecast'], body=body,
                archive=record['archive'], position=index, channel=channel,
                session=trace['expected']['session'], track=trace['expected']['track'],
                program=digest(trace['requested']), first=1, last=TICKS)


def _matches(record, observation):
    # Один полный ряд от наблюдателя. Ноль действий и пропущенные пакеты —
    # разные факты. Отсутствие ответа представляется None на границе reader.
    if type(observation) is not list or len(observation) != TICKS:
        raise ValueError('incomplete witness')
    matches = True
    for (tick, code), row in zip(record['execution']['requested'], observation):
        if type(row) is not list or len(row) != 5:
            raise ValueError('invalid contact reading')
        seq, actual, normal, shear, light = row
        if (type(seq) is not int or seq != tick or type(actual) is not str
                or len(actual) != 64 or any(c not in '0123456789abcdef' for c in actual)
                or not all(type(v) in (float, int) and isfinite(v) for v in row[2:])):
            raise ValueError('unbound contact reading')
        if actual != record['subject']['instance'] or (normal, shear, light) != settings(code):
            matches = False
    return matches


class Review:
    """Обрабатываем только сохранённые факты. Нет голосования и возврата по большинству."""
    def __init__(self, event):
        self.event = event
        self.series = event['series']
        self.status = {}
        self.slots = {}
        self.seen = set()
        self.pending = set()
        self.revision = 0
        self.film = None
        if event['schema']==VERSION and 'surface' in event.get('probe_profile',{}):
            self.film=dict(confirmed=0,comparisons=0,conflicts=[],unavailable=[])
        for key, record in records(event):
            self.status[key] = check_trace(event, key, record)
            if self.status[key] == 'confirmed':
                address = scope(event, key, record)
                self.slots[encode(address)] = (key, record)
                if self.film is not None:
                    result, ticks, cost = surface_trace.inspect(event,key,record)
                    self.status[key] = result
                    self.film['comparisons'] += cost
                    if result=='confirmed':
                        self.film['confirmed'] += 1
                    elif result=='missing':
                        self.film['unavailable'].append(list(key))
                    else:
                        self.film['conflicts'].append(dict(window=list(key),ticks=ticks))

    def state(self):
        scene = self.event['preview']
        statuses = {body: [[self.status.get((body, i, c), 'missing') for c in (0, 1)]
                           for i in range(len(scene['objects']))] for body in scene['order']}
        for _, (body, index, channel) in self.pending:
            if statuses[body][index][channel] == 'confirmed':
                statuses[body][index][channel] = 'missing'
        failed = [list(key) for key, result in self.status.items() if result != 'confirmed']
        expected = 2 * len(scene['objects']) * len(scene['order'])
        status = ('contradicted' if 'contradicted' in self.status.values() else
                  'missing' if self.pending or failed or len(self.status) != expected else 'confirmed')
        verified = sum(s == 'confirmed' for group in statuses.values() for pair in group for s in pair)
        return dict(execution=status, revision=self.revision, disputed=failed,
                    **(dict(surface=self.film) if self.film is not None else {}),
                    execution_by_channel=statuses, physical_binding='unverified',
                    unread=[[origin, list(key)] for origin, key in sorted(self.pending)],
                    contacts_verified=TICKS * verified)

    def accept(self, origin, item):
        if (origin not in self.event['witnesses'] or type(item) is not dict
                or set(item) != {'scope', 'readings'}):
            raise ValueError('unknown witness report')
        slot = self.slots.get(encode(item['scope']))
        if slot is None:
            raise ValueError('foreign contact window')
        key, record = slot
        target = (origin, key)
        if item['readings'] is None:
            # Потеря связи с архивом не доказывает неверное исполнение.
            if target in self.pending:
                return False
            self.pending.add(target)
            return True
        identity = digest([origin, item])
        if identity in self.seen and target not in self.pending:
            return False
        if not _matches(record, item['readings']):
            self.status[key] = 'contradicted'
        self.pending.discard(target)
        self.seen.add(identity)
        return True

    def collect(self, readers):
        extra = []
        for origin in self.event.get('witnesses', []):
            if origin not in readers:
                continue
            for address in self.slots:
                try:
                    item = readers[origin](json.loads(address, parse_constant=_reject_json_constant))
                    if item is None:
                        continue
                    if type(item) is not dict or encode(item.get('scope')) != address:
                        raise ValueError('foreign contact window')
                    # Не сохраняем ссылки на изменяемые объекты адаптера.
                    item = json.loads(encode(item), parse_constant=_reject_json_constant)
                    if self.accept(origin, item):
                        extra.append([origin, item])
                except Exception:
                    # Ошибка адаптера не отменяет факты из остальных окон.
                    # Запоминаем окно запроса, данные чужого профиля не копируем.
                    missing = dict(scope=json.loads(address, parse_constant=_reject_json_constant), readings=None)
                    if self.accept(origin, missing):
                        extra.append([origin, missing])
        return extra

    def replay(self, db, initial, snapshots=None):
        parent = initial
        for n, previous, raw, key in db.execute(
                'SELECT revision,parent,payload,checksum FROM contact_reviews '
                'WHERE series=? ORDER BY revision', (self.series,)):
            if (n != self.revision + 1 or previous != parent
                    or digest([self.series, n, parent, raw]) != key):
                raise ValueError('damaged execution history')
            packet = json.loads(raw, parse_constant=_reject_json_constant)
            if not packet or not all(self.accept(*item) for item in packet):
                raise ValueError('duplicate execution history')
            parent, self.revision = key, n
            if snapshots is not None:
                snapshots.append(self.state())
        head = db.execute('SELECT revision,checksum FROM contact_heads WHERE series=?',
                          (self.series,)).fetchone()
        if head != (self.revision, parent):
            raise ValueError('incomplete execution history')
        return parent

    def append(self, db, parent, packet):
        if not packet:
            return
        n = self.revision + 1
        raw = encode(packet)
        key = digest([self.series, n, parent, raw])
        db.execute('INSERT INTO contact_reviews VALUES(?,?,?,?,?)',
                   (self.series, n, parent, raw, key))
        db.execute('UPDATE contact_heads SET revision=?,checksum=? WHERE series=?',
                   (n, key, self.series))
        self.revision = n
