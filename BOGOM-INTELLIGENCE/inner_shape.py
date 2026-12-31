# SPDX-License-Identifier: AGPL-3.0-only
"""Обратимые сдвиги групп деталей на изолированной копии сохранённой геометрии."""
from cause_memory import _inputs
from hypothesis_shape import VERSION as SHAPE_VERSION
from information_memory import Scope
from inner_memory import Trace
from shape_causes import _screen, _hit, EPS

ROOTS = ('projection','clipping')
SIZES = (10,20,40)


def name(identity):
    return 'копия '+identity


def context(owner):
    i = owner.identity
    return Scope(i,'virtual','fixed-frame',owner.origin['visual']['geometry'],
                 SHAPE_VERSION,i,'shifts/1')


def groups(n):
    count = min(n,3)
    return {str(i+1):list(range(i,n,count)) for i in range(count)}


def observer(memory,owner):
    parts,_ = _inputs(memory,owner)
    scope = context(owner)
    divisions = groups(len(parts))
    screens = _screen(parts)
    readings = {}

    def measure(index,away,clip):
        tag = (index,away,clip)
        if tag not in readings:
            points,faces = screens[index]
            # Весь предмет помещается в единичный квадрат. При сдвиге
            # на ширину квадрата центр и масштаб исходной сборки фиксированы.
            if away:
                points = [(x+1,z) for x,z in points]
            readings[tag] = tuple(_hit((points,faces),s/200+d,clip)
                                  for s in SIZES for d in (-EPS,EPS))
        return readings[tag]

    def snapshot(offset,clip):
        rows = [measure(i,i in offset,clip) for i in range(len(parts))]
        hits = [any(col) for col in zip(*rows)]
        if hits[::2]!=hits[1::2]:
            return None
        return {str(s):not blocked for s,blocked in zip(SIZES,hits[::2])}

    def read(q):
        if q.scope!=scope or q.root not in ROOTS:
            return None
        offset = set()
        frames = [snapshot(offset,q.root==ROOTS[1])]
        for action in q.actions:
            offset.symmetric_difference_update(divisions[action])
            frames.append(snapshot(offset,q.root==ROOTS[1]))
        if any(f is None for f in frames):
            return None
        # Обе процедуры работают с тем же неизменяемым снимком, без датчиков.
        return Trace(q.ticket,scope,q.root,q.actions,tuple(frames),reset=True,
                     linked=True,at_outcome=True,same_path=True)
    return tuple(divisions),read


def study(api,identity,budget):
    item = api.memory.get(identity)
    actions,read = observer(api.memory,item)
    return api._run(name(identity),context(item),actions,read,ROOTS,budget,1,parent=identity)
