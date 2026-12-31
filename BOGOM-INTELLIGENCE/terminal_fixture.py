# SPDX-License-Identifier: AGPL-3.0-only
"""Копия состояния опоры в момент контакта. Доступна только виртуальному стенду."""
from contextlib import contextmanager
from contextvars import ContextVar
from random import Random

from causal_study import LEVELS
from execution_trace import TICKS, instance_id, window
from plan_evidence import aligned, digest
import surface_trace

# В разных сеансах могут одновременно работать разные стенды.
_active = ContextVar('terminal_recorder', default=None)


def instruments():
    """Паспорт виртуальных опор. Условия заданы моделью, не показаниями приборов."""
    return [
        dict(name='pad', causes=['elasticPlate'], stage='terminal', attached=True, stable=True, trusted=True,
             modes=[[0,0],[1,0],[0,2],[1,2]], price=1,
             noise=1, minimum=48, drift=1, reference=[-2, -1, 1, 2]),
        dict(name='frame', causes=['elasticFrame'], stage='terminal', attached=True, stable=True, trusted=True,
             modes=[[0,0],[1,1],[3,3]], price=2,
             noise=1, minimum=48, drift=1, reference=[-2, -1, 1, 2]),
    ]


@contextmanager
def recording():
    ledger = {}
    token = _active.set(ledger)
    try:
        yield ledger
    finally:
        _active.reset(token)


def address(body, session, channel):
    return digest([body, session, channel])


def dispatch(body, channel, request):
    ledger = _active.get()
    if ledger is not None:
        key = address(body, request.session, channel)
        slot = ledger.setdefault(key, dict(orders=[], samples=[]))
        slot['orders'].append([request.sequence, request.cell])


def mount(device, points):
    if _active.get() is None:
        return None
    # Экземпляр берём на стороне устройства. Форму исходного образца или
    # параметры материала сохранять в журнале дополнительной опоры не нужно.
    station = device.cell.station
    key = address(device.body, station.session, device.instrument)
    slot = _active.get().get(key)
    if slot is None:
        return None
    x = tuple(p[0] for p in points)
    tip = digest(points)
    device.cell.imprint=surface_trace.mount(device,slot,key,instance_id(tip,device.insert))
    def remember(cell, material, normal, shear, light):
        if (cell is not device.cell or cell.station != station or cell.x != x
                or material is not cell.mounted
                or key != address(device.body, station.session, device.instrument)):
            slot['lost'] = True
            return
        positions = []
        for pair, force in zip(LEVELS, (normal, shear, light)):
            if force not in pair:
                slot['lost'] = True
                return
            positions.append(1 + pair.index(force))
        # Три двухпозиционных рычага запоминают режим последней нагрузки.
        # Метка посадочного места меняется при смене накладки.
        tag = instance_id(tip, device.insert)
        slot['samples'].append([cell.seq, tag, *positions])
    return remember


def plate_tag(cell):
    return instance_id(digest(cell.points), cell.material)


class Plate:
    """Чтение зафиксированного состояния через взаимодействие двух пробных усилий."""
    def __init__(self, event, body, index, channel):
        session = window(event['seed'] + index, channel, event['forecast'])
        key = address(body, session, channel)
        slot = event['endpoints'].get(key, {})
        target = event['preview']['objects'][index]['plate']
        self._target = target
        self._samples = slot.get('samples', [])
        self.orders = slot.get('orders', [])
        self.binding = digest([event['forecast'], key, target, self.orders, self._samples])
        self.available = (not slot.get('lost') and len(self.orders) == len(self._samples) == TICKS
                          and all(t == order[0] == reading[0] for t, (order, reading)
                                  in enumerate(zip(self.orders, self._samples), 1)))

    def read(self, device, x, y, instant):
        """Суммарный сигнал четырёх плеч. Полярность, ноль и дрейф неизвестны планировщику."""
        if not self.available or [x, y] not in device['modes']:
            raise ValueError('unavailable contact')
        rng = Random(self.binding + device['name'])
        noise = Random(self.binding + device['name'] + str(instant))
        gain = rng.choice((-1, 1)) * rng.randint(52, 70)
        rows = []
        for direction, (_, tag, *positions) in aligned(device['directions'], self._samples):
            if direction not in device['reference']:
                raise ValueError('unsupported reference lever')
            # Смешанная составляющая энергии пары сил на раздельных пружинах.
            # Если опоры разные, произведение на каждой из них равно нулю.
            other = {self._target: y}
            row = []
            for lever in (1, *positions):
                loads = {tag: x * lever}
                joint = sum(force * other.get(pad, 0) for pad, force in loads.items())
                baseline = rng.randrange(-90, 90)
                slope = rng.randint(-7, 7) if device['drift'] else 0
                signal = baseline + instant*slope + rng.randint(-15, 15)*x + rng.randint(-15, 15)*y
                # С каждой рабочей пружиной читается контрольная с известным плечом.
                # Её привод имеет два плеча в каждом направлении.
                response = direction * (x*y + joint)
                row.append(signal + gain*response + noise.choice((-1, 0, 1)))
            rows.append(row)
        return rows
