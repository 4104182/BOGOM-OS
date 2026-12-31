# SPDX-License-Identifier: AGPL-3.0-only
"""Геометрические пробы на копии сетки. Вход не содержит названий и меток классов."""
from collections import deque
from hashlib import sha256
from heapq import heappop, heappush
from itertools import chain
import math
import struct

VERSION = 'square-paths/2'
WIDTHS = (10, 20, 40)  # Проценты максимального габарита, ориентация модели сохранена.
ACTIONS = ('retain', 'rest', 'through')
VOID = -2.0
LIP = .06
LEVEL = .006


def _top(vertices, triangles, resolution):
    """Первая встреча вертикального луча с треугольником, включая открытые полости."""
    low = [min(col) for col in zip(*vertices)]
    high = [max(col) for col in zip(*vertices)]
    width = max(b-a for a, b in zip(low, high))
    if width <= 0 or not math.isfinite(width) or any(b <= a for a, b in zip(low, high)):
        raise ValueError('invalid mesh')
    cx, cy, cz = [(b+a)*.5 for a, b in zip(low, high)]
    side = resolution + 3
    c = side//2
    pts = [((x-cx)*resolution/width+c, (z-cz)*resolution/width+c, (y-cy)/width)
           for x, y, z in vertices]
    data = [[VOID]*side for _ in range(side)]
    work = 0
    for i, j, k in triangles:
        x, z, y = pts[i]
        u, v, w = pts[j]
        a, b, d = pts[k]
        det = (u-x)*(b-z) - (a-x)*(v-z)
        if abs(det) < 1e-10:
            continue
        left, right = math.ceil(min(x,u,a)-1e-9), math.floor(max(x,u,a)+1e-9)
        start, stop = math.ceil(min(z,v,b)-1e-9), math.floor(max(z,v,b)+1e-9)
        work += (right-left+1)*(stop-start+1)
        if work > 1_000_000:
            raise ValueError('projection budget')
        for r in range(start, stop+1):
            row = data[r]
            for t in range(left, right+1):
                f = ((t-x)*(b-z) - (a-x)*(r-z))/det
                g = ((u-x)*(r-z) - (t-x)*(v-z))/det
                if f >= -1e-8 and g >= -1e-8 and f+g <= 1+1e-8:
                    row[t] = max(row[t], y+f*(w-y)+g*(d-y))
    if max(map(max, data)) == VOID:
        raise ValueError('surface not sampled')
    return data


def _window(rows, radius):
    """Максимум вдоль каждой оси. За границей модели пусто."""
    def scan(line):
        q = deque()
        for i, x in enumerate(chain([VOID]*radius, line, [VOID]*radius)):
            while q and q[0][0] < i-2*radius:
                q.popleft()
            while q and q[-1][1] <= x:
                q.pop()
            q.append((i,x))
            if i >= 2*radius:
                yield q[0][1]
    across = [list(scan(row)) for row in rows]
    return list(chain.from_iterable(zip(*(list(scan(col)) for col in zip(*across)))))


def _paths(roof, n):
    """Минимальная высота подъёма на пути к краю или к сквозному отверстию."""
    level = [math.inf]*len(roof)
    queue = []
    border = set(range(n)) | set(range(n*(n-1), n*n))
    border.update(range(0,n*n,n))
    border.update(range(n-1,n*n,n))
    for i in border:
        level[i] = roof[i]
        heappush(queue, (roof[i],i))
    # Сначала только пустые пути до края. Замкнутые пустые области — проходы.
    steps = (-n-1,-n,-n+1,-1,1,n-1,n,n+1)
    def neighbors(i):
        if i not in border:
            return (i+step for step in steps)
        y,x = divmod(i,n)
        return (a*n+b for a in range(max(y-1,0),min(y+2,n))
                for b in range(max(x-1,0),min(x+2,n)) if a*n+b != i)

    def drain(limit):
        while queue and queue[0][0] <= limit:
            h, i = heappop(queue)
            if h != level[i]:
                continue
            for j in neighbors(i):
                if level[j] > max(h, roof[j]):
                    level[j] = max(h, roof[j])
                    heappush(queue, (level[j],j))
    drain(VOID)
    openings = [i for i,h in enumerate(roof) if h == VOID and level[i] > VOID]
    for i in openings:
        level[i] = VOID
        heappush(queue, (VOID,i))
    drain(math.inf)
    return level, openings


def _side_openings(heights, n, radius):
    # Свободный квадрат должен находиться в замкнутой области проекции.
    # Открытый вырез в краю модели не считается отверстием.
    empty = {i for i,h in enumerate(_window(heights, radius)) if h == VOID}
    edge = [i for i in empty if i < n or i >= n*(n-1) or i%n in (0,n-1)]
    empty.difference_update(edge)
    while edge:
        i = edge.pop()
        for step in (-n-1,-n,-n+1,-1,1,n-1,n,n+1):
            j = i+step
            if j in empty:
                empty.remove(j)
                edge.append(j)
    return sorted(empty)


def _intersects(a, b, c, x, z, r):
    """Треугольник и квадрат. Касание границы препятствует подтверждению."""
    if (max(a[0],b[0],c[0]) < x-r or min(a[0],b[0],c[0]) > x+r
            or max(a[1],b[1],c[1]) < z-r or min(a[1],b[1],c[1]) > z+r):
        return False
    for p, q, third in ((a,b,c),(b,c,a),(c,a,b)):
        u,v = q[1]-p[1], p[0]-q[0]
        offset = (p[0]-x)*u + (p[1]-z)*v
        far = (third[0]-x)*u + (third[1]-z)*v
        extent = r * (abs(u)+abs(v))
        if min(offset, far) > extent or max(offset, far) < -extent:
            return False
    return True


def _clearance(points, faces, axis, indices, resolution, percent):
    """Проверяем весь прямой путь квадрата. Выбор нескольких центров неполон."""
    if not indices:
        return [0, None, 0]
    n = resolution+3
    i,j = {'y':(0,2), 'x':(1,2), 'z':(0,1)}[axis]
    c = n//2
    lows = [min(col) for col in zip(*points)]
    highs = [max(col) for col in zip(*points)]
    span = max(b-a for a,b in zip(lows,highs))
    mid = [(a+b)*.5 for a,b in zip(lows,highs)]
    projected = [((p[i]-mid[i])/span, (p[j]-mid[j])/span) for p in points]
    r = percent/200 + 1e-10
    # Начинаем около середины. Крайние кандидаты важны при перекрытии центра.
    k = min(indices, key=lambda a: (a%n-c)**2 + (a//n-c)**2)
    tries = 0
    for slot in dict.fromkeys([k, indices[0], indices[-1],
                               min(indices,key=lambda a:a%n), max(indices,key=lambda a:a%n)]):
        tries += 1
        x,z = (slot%n-c)/resolution, (slot//n-c)/resolution
        if not any(_intersects(projected[a],projected[b],projected[d],x,z,r) for a,b,d in faces):
            return [len(indices),slot,tries]
    return [len(indices),None,tries]


def _scan(points, faces, resolution):
    heights = _top(points, faces, resolution)
    n = len(heights)
    top = max(map(max, heights))
    sides = {axis: _top([(p[i],p[j],p[k]) for p in points], faces, resolution)
             for axis,i,j,k in [('x',1,0,2), ('z',0,2,1)]}
    negative = [[-x for x in row] for row in heights]
    stamp = sha256(b''.join(struct.pack('>q', round(1e8*x)) for plane in [heights,*sides.values()]
                            for row in plane for x in row)).hexdigest()
    traces = {}
    for percent in WIDTHS:
        radius = resolution * percent // 200
        roof = _window(heights, radius)
        low = _window(negative, radius)
        # За краем нельзя считать опору полной.
        interior = [a*n+b for a in range(radius,n-radius) for b in range(radius,n-radius)
                    if heights[a][b] != VOID]
        level, openings = _paths(roof, n)
        depth, bottom = max(((level[i]-roof[i], i) for i in interior), default=(0.,None))
        gap, table = min(((top+low[i], i) for i in interior if low[i] < -VOID),
                         default=(None,None))
        slots = dict(y=openings, **{axis:_side_openings(h,n,radius) for axis,h in sides.items()})
        traces[str(percent)] = dict(
            retain=[round(depth,8),bottom],
            rest=[round(gap,8) if gap is not None else None, table],
            through={axis:_clearance(points,faces,axis,candidates,resolution,percent)
                     for axis,candidates in slots.items()})
        yield dict(resolution=resolution, projection=stamp, trials=dict(traces))


def decision(action, value):
    if action == 'retain':
        return value >= LIP
    if action == 'rest':
        return value is not None and value <= LEVEL
    if action == 'through':
        return {axis for axis,pair in value.items() if pair[0] > 0 and pair[1] is not None}
    raise ValueError('unknown test')


def outcomes(scans, widths=WIDTHS):
    """Два разрешения одной сетки — контроль дискретизации, один источник."""
    if [v['resolution'] for v in scans] != [40,60]:
        raise ValueError('incomplete scan')
    result = {}
    for action in ACTIONS:
        for size in widths:
            readings = [v['trials'][str(size)][action] for v in scans]
            if action == 'through':
                a, b = [decision(action, r) for r in readings]
                possible = any(pair[0] for r in readings for pair in r.values())
                verdict = True if a & b else (None if possible else False)
            else:
                a, b = [decision(action, r[0]) for r in readings]
                verdict = a if a == b else None
            result[action+'/'+str(size)] = verdict
    return result


def examine(points, faces, anticipate=None):
    if len(points) > 80000 or len(faces) > 160000 or not faces:
        raise ValueError('mesh budget')
    streams = [_scan(points, faces, n) for n in (40,60)]
    for _ in WIDTHS[:-1]:
        partial = [next(stream) for stream in streams]
    # Сначала замораживаем предположение. До вызова next большая проба не посчитана.
    forecast = anticipate(partial) if anticipate else {}
    scans = [next(stream) for stream in streams]
    return dict(version=VERSION, scans=scans, outcomes=outcomes(scans), forecast=forecast)
