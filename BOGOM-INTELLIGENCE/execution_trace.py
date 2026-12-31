# SPDX-License-Identifier: AGPL-3.0-only
"""Наблюдение виртуальной ячейки отдельно от команд и показаний прибора."""
from dataclasses import asdict
from math import isclose, isfinite

from causal_study import settings
from contact_transfer import BODIES, geometry_key
from experiment_memory import encode
from plan_evidence import digest


SCHEMA = 'bogom.virtual-contact/1'
TICKS = 16


def window(seed, channel, forecast):
    # Даже для того же образца новый опыт получает другой адрес до начала проб.
    return f'gauge{channel}x{seed}e{forecast[:32]}'


def instance_id(object_id, insert):
    """По копиям одного образца сверяется только идентификатор, без свойств вставки."""
    return digest([object_id, asdict(insert)])


def _address(session, track, body, channel, obj):
    return dict(session=session, track=track, body=body, channel=channel,
                object=obj['id'], geometry=obj['geometry'], instance=obj['instance'])


def _binding(record, trace):
    # Связь со снимком для обнаружения подмены записей, не подпись оборудования.
    fields = ('subject', 'id', 'body', 'archive', 'forecast', 'channel', 'sources', 'values')
    return digest([trace, [record[k] for k in fields]])


class Observation:
    """На одну серию. Только установленный на самом стенде наблюдатель видит контакт."""
    def __init__(self, source, seed, session, body, channel, obj):
        self.seed = seed
        self.station = source.station
        self.sensor = source.read
        self.expected = _address(session, self.station.track, body, channel, obj)
        self.actual = None
        self.requested = []
        self.applied = []
        self.failure = None
        self.device = self.cell = None
        self.pending = self.forces = self.packet = None
        self.open = False

    def read(self, message):
        # Снимаем задание до передачи прибору. Его ответное эхо здесь не используется.
        req = message['request']
        if (self.open or message['kind'] != 'contact' or message['body'] != self.expected['body']
                or message['instrument'] != self.expected['channel']
                or message['session'] != self.expected['session']
                or req['session'] != self.expected['session'] or req['track'] != self.expected['track']):
            self.failure = 'dispatch'
        self.requested.append([req['sequence'], req['cell']])
        self.open = True
        self.pending = self.forces = self.packet = None
        try:
            response = self.sensor(message)
        finally:
            self.open = False
        if self.packet is None:
            self.failure = 'missing_packet'
        elif self.packet != encode(response['packet']):
            self.failure = 'substituted_packet'
        return response

    def attach(self, device, points):
        if self.device is not None:
            self.failure = 'changed_device'
        self.device, self.cell = device, device.cell
        self.insertion = device.insert
        self.x = self.cell.x
        station = self.cell.station
        key = digest([self.seed, points])
        obj = dict(id=key, geometry=digest(geometry_key(station)),
                   instance=instance_id(key, device.insert))
        self.actual = _address(station.session, station.track, device.body, device.instrument, obj)

    def drive(self, device, forces):
        if (not self.open or device is not self.device or device.cell is not self.cell
                or device.profile != BODIES.get(device.body) or device.body != self.actual['body']
                or device.instrument != self.actual['channel'] or device.insert != self.insertion
                or self.forces is not None):
            self.failure = 'drive'
        self.forces = list(forces)
        self.pending = device.cell.material

    def contact(self, cell, material, normal, shear, light):
        # Входы уравнения контакта после фактического расчёта. Номера команды здесь нет.
        if (not self.open or cell is not self.cell or material != self.pending
                or cell.station != self.station or cell.x != self.x
                or len(self.applied) + 1 != len(self.requested)):
            self.failure = 'contact'
        self.applied.append([cell.seq, normal, shear, light, self.forces])

    def deliver(self, device, packet):
        if (not self.open or device is not self.device or self.packet is not None
                or len(self.applied) != len(self.requested)):
            self.failure = 'delivery'
        self.packet = encode(asdict(packet))

    def finish(self, record):
        trace = dict(schema=SCHEMA, expected=self.expected, actual=self.actual,
                     requested=self.requested, applied=self.applied, failure=self.failure)
        # Не удерживаем в наблюдателе ячейку, её облако и материал после окончания серии.
        self.sensor = self.device = self.cell = self.pending = self.insertion = self.x = None
        return dict(trace, binding=_binding(record, trace))


def _check(record):
    trace = record.get('execution')
    if trace is None:
        return 'missing'
    if (type(trace) is not dict or set(trace) !=
            {'schema', 'expected', 'actual', 'requested', 'applied', 'failure', 'binding'}
            or trace['schema'] != SCHEMA):
        return 'contradicted'
    raw = {k: v for k, v in trace.items() if k != 'binding'}
    if _binding(record, raw) != trace['binding']:
        return 'contradicted'
    asked, done = trace['requested'], trace['applied']
    if type(asked) is not list or type(done) is not list:
        return 'contradicted'
    if not done:
        return 'missing'
    if trace['failure'] is not None or len(done) != TICKS or len(asked) != TICKS:
        return 'contradicted'
    obj = record['subject']
    channel, body = record['channel'], record['body']
    expected = trace['expected']
    if (type(channel) is not int or channel not in (0, 1) or body not in BODIES
            or record['id'] != obj['geometry']
            or not all(type(obj[k]) is str and len(obj[k]) == 64 for k in ('geometry', 'id', 'instance'))
            or not all(type(expected[k]) is str and expected[k].isascii() and expected[k].isalnum()
                       and len(expected[k]) <= 64 for k in ('session', 'track'))):
        return 'contradicted'
    address = _address(expected['session'], expected['track'], body, channel, obj)
    if encode(address) != encode(expected) or encode(trace['actual']) != encode(address):
        return 'contradicted'
    shares = BODIES[body].shares
    for i, (request, step) in enumerate(zip(asked, done), 1):
        if type(request) is not list or type(step) is not list:
            return 'contradicted'
        tick, action = request
        actual_tick, normal, shear, light, forces = step
        if (type(tick) is not int or type(actual_tick) is not int or tick != i or actual_tick != i
                or type(action) is not int or action not in ((0, 2) if i <= 8 else (2, 3))
                or (normal, shear, light) != settings(action)
                or type(forces) is not list or len(forces) != len(shares)
                or not all(type(f) is float and isfinite(f) and isclose(f, normal*w, rel_tol=1e-12)
                           for f, w in zip(forces, shares))):
            return 'contradicted'
    # Сначала четыре пары слабых проб, затем четыре пары с сильным сжатием.
    # Каждый порядок в пределах одной фазы должен встретиться ровно два раза.
    for start, lower in ((0, 0), (8, 2)):
        actions = [step[1] for step in asked[start:start+8]]
        if actions[::2].count(lower) != 2 or any(a == b for a, b in zip(actions[::2], actions[1::2])):
            return 'contradicted'
    return 'confirmed'


def verify_record(record):
    """Проверка записи стенда. Даже confirmed не даёт разрешения на движение."""
    try:
        return _check(record)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, OverflowError, RecursionError):
        return 'contradicted'
