# SPDX-License-Identifier: AGPL-3.0-only
"""Парные опыты на неизменяемой сетке. Никаких команд сцене или приводам."""
from math import isclose

import facet_programs as lab
from shape_trials import WIDTHS, _intersects
from semantic_memory import digest

VERSION = lab.VERSION + '/interventions/1'
EPS = 1e-9
LIMIT = 32


class Uncertain(Exception):
    """Результат не различает варианты или нарушены условия сравнения."""


def _bounds(points):
    return [(min(axis), max(axis)) for axis in zip(*points)]


def _clip(triangle, radius):
    """Повторная проверка пересечения отсечением четырьмя полуплоскостями."""
    poly = list(triangle)
    for axis, sign in ((0,1), (0,-1), (1,1), (1,-1)):
        if not poly:
            return False
        out = []
        last = poly[-1]
        a = sign*last[axis]-radius
        for vertex in poly:
            b = sign*vertex[axis]-radius
            if (a > 0) != (b > 0):
                t = a/(a-b)
                out.append(tuple(x+t*(y-x) for x,y in zip(last,vertex)))
            if b <= 0:
                out.append(vertex)
            last,a = vertex,b
        poly = out
    return bool(poly)


def _screen(parts):
    """Общая система отсчёта по исходной сборке. После удаления не центрировать."""
    import solids
    meshes = [solids.build([part]) for part in parts]
    bounds = _bounds([p for points,_ in meshes for p in points])
    span = max(b-a for a,b in bounds)
    if span <= 0 or len(meshes) > 96:
        raise ValueError('invalid assembly')
    cx,_,cz = [(a+b)/2 for a,b in bounds]
    result = []
    for points,faces in meshes:
        flat = [((x-cx)/span,(z-cz)/span) for x,y,z in points]
        result.append((flat,faces))
    return result


def _hit(mesh, r, confirm):
    vertices, faces = mesh
    for i,j,k in faces:
        tri = (vertices[i],vertices[j],vertices[k])
        hit = _clip(tri,r) if confirm else _intersects(*tri,0,0,r)
        if hit:
            return True
    return False


def route_plan(parts, size, budget=LIMIT):
    if size not in WIDTHS or type(size) is not int or type(budget) is not int or not 1<=budget<=LIMIT:
        raise ValueError('invalid passage experiment')
    candidates = []
    for index,(points,_) in enumerate(_screen(parts)):
        if all(lo <= size/200+EPS and hi >= -size/200-EPS for lo,hi in _bounds(points)):
            candidates.append(index)
    return dict(kind='route', size=size, candidates=candidates, budget=budget,
                prediction='blocked' if candidates else 'clear', parts=digest(parts))


def passage(parts, plan):
    """Делить подозрительные группы. Подтвердить ответ возвратом каждого препятствия."""
    if plan != route_plan(parts, plan['size'], plan['budget']):
        raise ValueError('changed experiment')
    screens = _screen(parts)
    all_ids = frozenset(range(len(screens)))
    radius = plan['size']/200
    trace = []
    found = set()

    def blocked(keep, phase, confirm=False):
        if not keep:
            raise Uncertain('empty')
        if len(trace) >= plan['budget']:
            raise Uncertain('budget')
        ids = sorted(keep)
        compact = any(_hit(screens[i],radius-EPS,confirm) for i in ids)
        wide = any(_hit(screens[i],radius+EPS,confirm) for i in ids)
        trace.append(dict(phase=phase, keep=ids, clip=confirm, inner=compact, outer=wide))
        if compact != wide:
            raise Uncertain('boundary')
        return compact

    def isolate(group):
        if not group or not blocked(group,'split'):
            return
        if len(group) == 1:
            found.update(group)
        else:
            mid = len(group)//2
            isolate(group[:mid])
            isolate(group[mid:])

    status = 'clear'
    try:
        baseline = blocked(all_ids,'before')
        if baseline:
            isolate(plan['candidates'])
            if not found:
                raise Uncertain('inconsistent')
            left = all_ids-found
            if not left:
                # Пустую сборку нельзя зачесть как исправленный предмет.
                status = 'no_remainder'
            else:
                if blocked(left,'without') or blocked(left,'confirm',True):
                    raise Uncertain('inconsistent')
                status = 'single' if len(found)==1 else 'joint'
            for i in sorted(found):
                if not blocked(left|{i},'restore_one',True):
                    raise Uncertain('inconsistent')
        if blocked(all_ids,'restore_all',True) != baseline:
            raise Uncertain('inconsistent')
    except Uncertain as exc:
        status = str(exc)
        found.clear()
    return dict(status=status, blockers=sorted(found), trace=trace, executable=False)


def link_plan(mesh, relation):
    """Зафиксировать порядок вмешательств до проверки на изменённой форме."""
    extent = [b-a for a,b in _bounds(mesh[0])]
    span = max(extent)
    source = {s[1] for s in relation['source']['axes']}
    target = {s[1] for s in relation['target']['axes']}
    # Уменьшение размера вдоль нормали одной площадки может изменить другую.
    priority = sorted('xyz',key=lambda a:(a not in target-source, a not in source-target, a))
    tests = []
    for axis in priority:
        i = 'xyz'.index(axis)
        if max(x for j,x in enumerate(extent) if j!=i) == span:
            tests.append(axis)
    return dict(kind='link', axes=tests, factor=.5, link=relation, mesh=digest(mesh))


def squeeze(mesh, axis, factor):
    points, faces = mesh
    index = 'xyz'.index(axis)
    low,high = _bounds(points)[index]
    mid = (low+high)*.5
    changed = [tuple(mid+(v-mid)*factor if i==index else v for i,v in enumerate(p)) for p in points]
    return changed,faces


def _probe(mesh, link):
    a,b = link['source'],link['target']
    views = list(dict.fromkeys(a['axes']+b['axes']))
    data = lab.measure(mesh,views,lab.SCOUT+lab.CHECK)
    return dict(source=lab.evaluate(a,data), target=lab.evaluate(b,data), raw=data)


def _holds(row, link):
    x,y = row['source'],row['target']
    if x is None or y is None:
        return None
    return x==y if link['same'] else (not x or y)


def contrast(mesh, plan):
    """Проверяется перенос на копию. Изменяем размер, а не само значение признака."""
    link = plan['link']
    if plan != link_plan(mesh,link):
        raise ValueError('unbound mesh')
    saved = digest(mesh)
    baseline = _probe(mesh,link)
    trials = []
    status = 'unresolved'
    if _holds(baseline,link) is True:
        original = max(b-a for a,b in _bounds(mesh[0]))
        for axis in plan['axes']:
            altered = squeeze(mesh,axis,plan['factor'])
            if not isclose(max(b-a for a,b in _bounds(altered[0])), original, rel_tol=1e-12):
                status = 'scale_changed'
                break
            result = _probe(altered,link)
            changed = [k for k in ('source','target') if result[k] != baseline[k]]
            holds = _holds(result, link)
            trials.append(dict(axis=axis, reading=result, holds=holds,
                               changed=changed if holds is not None else None))
            if holds is False:
                status = 'counterexample'
                break
            if holds and changed:
                status = 'cochange' if len(changed)==2 else 'separated'
    restored = _probe(mesh,link)
    if restored != baseline or digest(mesh)!=saved:
        status = 'unstable'
    return dict(status=status, baseline=baseline, trials=trials, restored=restored, executable=False)
