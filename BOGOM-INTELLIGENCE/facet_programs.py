# SPDX-License-Identifier: AGPL-3.0-only
"""Поиск различающих опытов над одной моделью. Вход — сетка без имён предметов."""
from itertools import combinations

from shape_trials import _top, LEVEL, VERSION as BASE

VERSION = BASE + '/facets/1'
FACES = ('+y', '-y', '+x', '-x', '+z', '-z')
SCOUT = (32, 48)
CHECK = (80, 120)


def turn(points, face):
    """Поворот, при котором нормаль выбранной стороны смотрит вверх."""
    axis = 'xyz'.index(face[1])
    i, j = ((2, 1), (0, 2), (1, 0))[axis]
    s = 1 if face[0] == '+' else -1
    return [(v[i], s*v[axis], s*v[j]) for v in points]


def platform(rows):
    """Сторона самого большого квадрата у вершины. Все узлы квадрата должны пройти."""
    peak = max(map(max, rows))
    previous = [0]*(len(rows)+1)
    best = (0, 0, 0)
    for z, line in enumerate(rows):
        current = [0]
        for x, height in enumerate(line):
            n = 0
            if peak-height <= LEVEL:
                n = 1+min(current[-1], previous[x], previous[x+1])
                if n > best[0]:
                    best = (n, x-n+1, z-n+1)
            current.append(n)
        previous = current
    return list(best)


def measure(mesh, faces=FACES, grids=SCOUT):
    vertices, triangles = mesh
    if len(vertices) > 80000 or not 1 <= len(triangles) <= 160000:
        raise ValueError('mesh budget')
    result = {}
    for face in dict.fromkeys(faces):
        if face not in FACES:
            raise ValueError('orientation')
        samples = []
        points = turn(vertices, face)
        for n in grids:
            heights = _top(points, triangles, n)
            size, x, z = platform(heights)
            samples.append([n, size, x, z])
        result[face] = samples
    return result


def bounds(samples):
    # Полоса на один интервал по обе стороны каждого результата.
    # Эвристика для отсева пограничных ответов, не граница ошибки поверхности.
    return (min(100*max(0,k-2)/n for n,k,_,_ in samples),
            max(100*k/n for n,k,_,_ in samples))


def interval(data, axes):
    lo, hi = bounds(data[axes[0]])
    if len(axes) == 2:
        low, high = bounds(data[axes[1]])
        lo, hi = lo-high, hi-low
    return lo, hi


def evaluate(method, data):
    lo, hi = interval(data, method['axes'])
    return True if lo > method['cut'] else False if hi < method['cut'] else None


def programs(rows, width=2):
    """Синтезировать пороги между непересекающимися наблюдениями, без готовой шкалы."""
    for size in range(1, width+1):
        for axes in combinations(FACES, size):
            ordered = sorted((*interval(row['scan'], axes), i) for i,row in enumerate(rows))
            high = float('-inf')
            for pos, (_, upper, _) in enumerate(ordered[:-1]):
                high = max(high, upper)
                low = ordered[pos+1][0]
                cut = round((low+high)/2, 2)
                if high < cut < low:
                    yield (dict(axes=list(axes), cut=cut, gap=round(low-high, 4)),
                           frozenset(i for _,_,i in ordered[pos+1:]))


def select(rows):
    """Отобрать новое различие и связь между непересекающимися программами."""
    count = len(rows)
    all_ids = frozenset(range(count))
    collisions = [(i,j) for i,j in combinations(range(count), 2)
                  if rows[i]['old'] == rows[j]['old']]
    base = set()
    for field in rows[0]['old'] if rows else ():
        values = [row['old'][field] for row in rows]
        if None not in values:
            yes = frozenset(i for i,v in enumerate(values) if v)
            base.update((yes, all_ids-yes))
    splits = []
    attempted = 0
    for method, yes in programs(rows):
        attempted += 1
        if yes in base:
            continue
        witnesses = [(i,j) for i,j in collisions if (i in yes) != (j in yes)]
        balance = min(len(yes), count-len(yes))
        rank = (len(witnesses), balance, -len(method['axes']), method['gap'])
        splits.append((rank, method, yes, witnesses))
    splits.sort(key=lambda t: t[0], reverse=True)
    feature = link = None
    if splits:
        rank, method, yes, witnesses = splits[0]
        feature = dict(method=method, yes=sorted(yes), pairs=len(witnesses),
                       witness=list(witnesses[0]) if witnesses else None)
    # Ищем направленную связь с примерами и контролями. Одна и та же
    # ориентация не может участвовать по обе стороны вывода.
    valid = [s for s in splits if s[0][1] >= 2]
    best = None
    for a, first, left, _ in valid:
        for b, second, right, _ in valid:
            if not left <= right or not set(first['axes']).isdisjoint(second['axes']):
                continue
            score = (a[0]+b[0], len(left)+count-len(right), min(a[1],b[1]),
                     a[2]+b[2], min(a[3],b[3]))
            if best is None or score > best:
                best = score
                link = dict(source=first, target=second, same=left==right,
                            positive=sorted(left), control=sorted(all_ids-right),
                            reverse=sorted(right-left))
    return dict(feature=feature, link=link, considered=attempted)


def fit_goal(rows, width=2):
    """Неизвестная задача задана только исходами прошлых попыток."""
    yes = frozenset(i for i,row in enumerate(rows) if row['success'])
    no = frozenset(range(len(rows)))-yes
    if min(len(yes),len(no)) < 2:
        return None
    choices = []
    for method, passed in programs(rows, width):
        if passed == yes or passed == no:
            choices.append(dict(method, invert=passed == no))
    if not choices:
        return None
    choices.sort(key=lambda p: (len(p['axes']),-p['gap']))
    return choices


def predict_goal(choices, data):
    votes = set()
    for method in choices:
        outcome = evaluate(method, data)
        if outcome is None:
            return None
        votes.add(outcome != method['invert'])
    return votes.pop() if len(votes)==1 else None
