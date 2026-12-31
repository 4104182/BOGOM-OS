# SPDX-License-Identifier: AGPL-3.0-only
"""Отдельный канал контроля на копиях виртуальной механики. Работы с приводами здесь нет."""
from copy import deepcopy
from dataclasses import replace
from secrets import SystemRandom

from world_model import ZERO, scale
from world_fixture import WorldCell


def trials(signal, factors):
    """План от известного до движения сигнала. Вторая пара направлений проверяет перенос."""
    return [('idle',ZERO,True), ('free',signal,False), ('rest',ZERO,False),
            ('forward',scale(signal,factors[0]),True), ('reverse',scale(signal,factors[1]),True)]


def capture(cell):
    """Чтение выполняется отдельно от пакета камеры и энкодера."""
    try:
        return deepcopy(cell.markers())
    except OSError as exc:
        if isinstance(exc, InterruptedError):
            raise
        return None


def read_floor(cell):
    try:
        tape=cell.read_floor()
    except InterruptedError:
        raise
    except OSError:
        return None
    if (type(tape) is not list or len(tape)>6 or
            not all(type(turn) is list and len(turn)==2 and
                    all(type(x) is int and abs(x)<=146 for x in turn) for turn in tape)):
        return None
    return deepcopy(tape)


class Stand:
    def __init__(self,scope,sensor):
        owner=getattr(sensor,'__self__',None)
        self.cell=owner if isinstance(owner,WorldCell) and owner.scope==scope else None
        self.scope=scope
        self.random=SystemRandom()
        # Отдельная ветвь от самого начала. Пропуск только последней команды
        # отвечает на другой вопрос и не служит проверкой всей доставки.
        self.passive=deepcopy(self.cell)

    def sample(self):
        return capture(self.cell) if self.cell and self.cell.scope==self.scope else None

    def prepare(self,q,axis):
        # Замораживаем исходный мир, включая состояние генератора помех.
        # Ни одна ветвь не вызывает внешний датчик или команду реального устройства.
        origin=self.cell
        origin.arm_floor(axis)
        factors=[self.random.randrange(450,851)/1000,-self.random.randrange(450,851)/1000]
        controls=[]
        for name,signal,connected in trials(q.signal,factors):
            branch=deepcopy(origin)
            branch.seq=q.sequence
            if not connected:
                branch.coupled=False
            branch.advance(replace(q,signal=signal))
            branch.moves+=1
            controls.append(dict(name=name,signal=list(signal),marker=capture(branch),
                                 floor=read_floor(branch)))
        self.passive.seq=q.sequence
        self.passive.advance(replace(q,signal=ZERO))
        self.passive.moves+=1
        return dict(axis=axis,factors=factors,controls=controls,passive=capture(self.passive))
