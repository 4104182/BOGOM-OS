# SPDX-License-Identifier: AGPL-3.0-only
"""Синтез короткой виртуальной пробы на взаимодействие двух нагрузок.

В пределах блока z = a + b*t + c*x + d*y + g*x*y + e. При drift=0 b=0.
Предполагаются равноотстоящие такты, постоянные коэффициенты и |e| <= noise
в каждом отсчёте. Факт исполнения и грубые сбои проверяются отдельно.
"""
from fractions import Fraction
from itertools import combinations, permutations
from math import gcd, isfinite


def _number(value):
    # Границы и измерения трактуются как десятичные числа из JSON.
    if type(value) is int:
        return Fraction(value)
    if type(value) is float and isfinite(value):
        return Fraction(str(value))
    raise ValueError('invalid contrast value')


def _bounds(noise, minimum, drift):
    radius, lower = _number(noise), _number(minimum)
    if radius < 0 or lower <= 0 or type(drift) is not int or drift not in (0, 1):
        raise ValueError('invalid contrast bounds')
    return radius, lower


def _modes(rows):
    if (type(rows) not in (list, tuple) or not 3 <= len(rows) <= 6
            or any(type(p) not in (list, tuple) or len(p) != 2 or
                   any(type(v) is not int or not 0 <= v <= 3 for v in p) for p in rows)):
        raise ValueError('invalid contact modes')
    return tuple(map(tuple, rows))


def _minor(points):
    if len(points) == 2:
        # На вертикали xy уже выражается через y, полезной тройки там нет.
        return points[1][0] - points[0][0]
    (x, y), (a, b), (c, d) = points
    return (a-x)*(d-y) - (b-y)*(c-x)


def _gain(steps, weights):
    if (sum(weights) or sum(w*x for w, (x, _) in zip(weights, steps))
            or sum(w*y for w, (_, y) in zip(weights, steps))):
        return 0
    return sum(w*x*y for w, (x, y) in zip(weights, steps))


def _moment(weights):
    return sum(t*w for t, w in enumerate(weights))


def _schedule(steps, weights, drift):
    moment = _moment(weights) if drift else 0
    if moment:
        # Разделим первый вес между началом и концом без изменения его знака.
        # После умножения всего ряда на n последний вес равен -moment.
        n = len(steps)
        first, last = n*weights[0] + moment, -moment
        if first*last <= 0:
            return None
        steps += steps[:1]
        weights = (first,) + tuple(n*w for w in weights[1:]) + (last,)
    divisor = gcd(*weights)
    return steps, tuple(w // divisor for w in weights)


def synthesize(modes, *, noise, minimum, drift=1, separation=2):
    """Минимум тактов, затем максимум разделения на единицу суммы модулей весов.

    После сложения весов одинаковых режимов сумма модулей не увеличивается.
    Для подавления 1, x, y достаточно искать минимальные линейные зависимости
    на 3–4 режимах. При единичной сумме модулей экстремум линейного отклика
    достигается в вершине, где вместе с нормировкой не более четырёх опор.

    Для подавления t проверяем все порядки. Если нужен ещё один такт, можно
    разделить вес единственного представителя одного знака вокруг остальных.
    При двух парах знаков делим больший положительный вес, второй ставим
    в середину, отрицательные по сторонам. При этом запас не уменьшается.
    """
    try:
        menu = tuple(sorted(_modes(modes)))
        radius, lower = _bounds(noise, minimum, drift)
    except ValueError:
        return None
    if type(separation) is not int or separation < 2 or len(set(menu)) != len(menu):
        return None
    best = None
    cost = 0
    for n in (3, 4):
        if best and best[0] < n:
            break
        for points in combinations(menu, n):
            cost += 1
            relation = tuple((-1)**i * _minor(points[:i] + points[i+1:]) for i in range(n))
            gain = _gain(points, relation)
            norm = sum(map(abs, relation))
            if not all(relation) or abs(gain)*lower <= separation*radius*norm:
                continue
            if gain < 0:
                relation = tuple(-w for w in relation)
            orders = permutations(range(n)) if drift else (range(n),)
            for order in orders:
                cost += 1
                candidate = _schedule(tuple(points[i] for i in order),
                                      tuple(relation[i] for i in order), drift)
                if candidate is None:
                    continue
                steps, weights = candidate
                score = (len(steps), -Fraction(abs(gain), norm), sum(map(abs, weights)),
                         max(map(abs, weights)), steps, weights)
                if best is None or score < best:
                    best = score
    if best is None:
        return None
    steps, weights = best[-2:]
    return dict(steps=list(map(list, steps)), weights=list(weights), noise=noise,
                minimum=minimum, drift=drift, gain=_gain(steps, weights),
                weight_sum=sum(map(abs, weights)), search_cost=cost)


def classify(plan, readings):
    """Один блок без голосования. Промежуток между допустимыми областями оставляем открытым."""
    try:
        steps = _modes(plan['steps'])
        weights = plan['weights']
        drift = plan['drift']
        radius, lower = _bounds(plan['noise'], plan['minimum'], drift)
        if (type(weights) is not list or type(readings) not in (list, tuple)
                or not len(steps) == len(weights) == len(readings) <= 4 + drift
                or any(type(w) is not int or not w for w in weights)
                or (drift and _moment(weights))):
            return 'unknown'
        gain = _gain(steps, weights)
        norm = sum(map(abs, weights))
        if (gain != plan['gain'] or norm != plan['weight_sum']
                or gain*lower <= 2*radius*norm):
            return 'unknown'
        magnitude = abs(sum(w*_number(v) for w, v in zip(weights, readings)))
        if magnitude <= radius*norm:
            return 'different'
        if magnitude >= gain*lower - radius*norm:
            return 'same'
    except (ValueError, KeyError, TypeError, OverflowError):
        return 'unknown'
    return 'unknown'
