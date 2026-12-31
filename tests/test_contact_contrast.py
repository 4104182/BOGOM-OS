# SPDX-License-Identifier: AGPL-3.0-only
"""Контроль синтеза и границ решения отдельного виртуального блока."""
from functools import lru_cache
from itertools import combinations, permutations, product
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "BOGOM-INTELLIGENCE"))
from contact_contrast import classify, synthesize


SQUARE = [[0, 0], [1, 0], [0, 1], [1, 1]]
DIAGONAL = [[1, 3], [2, 2], [3, 1]]
UNEVEN = [[0, 0], [1, 1], [3, 3]]
SKEW = [[0, 0], [1, 0], [0, 1], [2, 2]]


def samples(plan, g, errors):
    return [13 - 7*t*plan["drift"] + 17*x - 3*y + g*x*y + error
            for t, ((x, y), error) in enumerate(zip(plan["steps"], errors))]


def rank(rows):
    """Независимая точная проверка методом исключения без деления."""
    i = next((i for i, row in enumerate(rows) if any(row)), None)
    if i is None:
        return 0
    pivot = rows[i]
    j = next(j for j, value in enumerate(pivot) if value)
    return 1 + rank([[pivot[j]*a - row[j]*b for a, b in zip(row, pivot)]
                     for k, row in enumerate(rows) if k != i])


def observable(steps, drift):
    nuisance = [[1, x, y, t*drift] for t, (x, y) in enumerate(steps)]
    return rank([row + [x*y] for row, (x, y) in zip(nuisance, steps)]) > rank(nuisance)


class ContactContrast(unittest.TestCase):
    def check_plan(self, modes, drift, length):
        plan = synthesize(modes, noise=1, minimum=12, drift=drift)
        self.assertIsNotNone(plan)
        self.assertEqual(json.loads(json.dumps(plan, allow_nan=False)), plan)
        self.assertEqual(plan, synthesize(modes[::-1], noise=1, minimum=12, drift=drift))
        steps, weights = plan["steps"], plan["weights"]
        self.assertEqual(len(steps), length)
        self.assertEqual(len(weights), length)
        self.assertTrue(all(step in modes for step in steps))
        self.assertTrue(all(type(w) is int and w for w in weights))
        self.assertGreater(plan["search_cost"], 0)
        self.assertEqual(sum(weights), 0)
        for axis in (0, 1):
            self.assertEqual(sum(w*p[axis] for w, p in zip(weights, steps)), 0)
        if drift:
            self.assertEqual(sum(t*w for t, w in enumerate(weights)), 0)
        gain = sum(x*y*w for (x, y), w in zip(steps, weights))
        self.assertEqual(plan["gain"], gain)
        self.assertEqual(plan["weight_sum"], sum(map(abs, weights)))
        self.assertGreater(plan["minimum"]*gain, 2*plan["noise"]*plan["weight_sum"])
        # Все вершины допустимого шума, оба знака и произвольная смена нуля.
        for errors in product((-1, 1), repeat=length):
            for g, label in ((0, "different"), (-12, "same"), (12, "same")):
                self.assertEqual(classify(plan, samples(plan, g, errors)), label)
        return plan

    def test_three_levels_on_one_line(self):
        self.check_plan(DIAGONAL, 1, 3)
        self.check_plan(UNEVEN, 0, 3)
        self.check_plan(UNEVEN, 1, 4)

    def test_four_distinct_levels_can_require_an_extra_tick(self):
        self.check_plan(SQUARE, 1, 4)
        self.check_plan(SKEW, 0, 4)
        # Для этой четвёрки единственная зависимость с точностью до множителя.
        self.assertFalse(any(sum(i*w for i, w in enumerate(ws)) == 0
                             for ws in permutations((3, -2, -2, 1))))
        self.check_plan(SKEW, 1, 5)

    def test_shortest_noiseless_block_against_independent_rank(self):
        @lru_cache(None)
        def direct(points):
            return any(observable(seq, 1) for seq in permutations(points))

        for n in (3, 4):
            for modes in combinations(product(range(4), repeat=2), n):
                plan = synthesize(modes, noise=0, minimum=1)
                self.assertEqual(bool(plan), observable(modes, 0), modes)
                if plan is None:
                    continue
                # Для блока короче пяти тактов перебираем и повторы режимов.
                length = next((k for k in (3, 4)
                               if any(direct(s) for s in combinations(modes, k))), None)
                if length is None:
                    repeat = any(direct(tuple(sorted((*s, p))))
                                 for s in combinations(modes, 3) for p in s)
                    length = 4 if repeat else 5
                self.assertEqual(len(plan["steps"]), length, modes)
                z = samples(plan, -1, [0]*length)
                self.assertEqual(classify(plan, z), "same", modes)

    def test_selects_largest_gap_among_short_plans(self):
        menu = SQUARE + [[3, 0], [3, 1]]
        plan = self.check_plan(menu, 1, 4)
        self.assertEqual({x for x, _ in plan["steps"]}, {0, 3})
        self.assertEqual(4*plan["gain"], 3*plan["weight_sum"])
        menu = DIAGONAL + [[0, 1], [0, 3]]
        self.check_plan(menu, 1, 3)

    def test_unit_changes_and_strict_gap(self):
        self.assertIsNone(synthesize(SQUARE, noise=1, minimum=8))
        self.assertIsNone(synthesize(SQUARE, noise=.1, minimum=.8))
        for scale in (.01, 1, 100):
            # Меняем диапазоны обоих пробников и единицы результирующего канала.
            modes = [[1 + 2*x, 3*y] for x, y in SQUARE]
            plan = synthesize(modes, noise=scale, minimum=2*scale)
            self.assertEqual(plan["gain"], 6)
            for g, label in ((0, "different"), (-2, "same"), (2, "same")):
                z = [scale*(7 - 2*t + x + 3*y + g*x*y) for t, (x, y) in enumerate(plan["steps"])]
                self.assertEqual(classify(plan, z), label)

    def test_incompatible_observations_and_unobservable_menus(self):
        for menu in (SQUARE[:2], SQUARE[:3], [[0, 0], [0, 1], [0, 2], [0, 3]],
                     [[0, 0], [0, 1], [1, 0], [2, 0], [0, 3]]):
            self.assertIsNone(synthesize(menu, noise=0, minimum=1))
        plan = synthesize(SQUARE, noise=1, minimum=10)
        for value, label in ((4, "different"), (5, "unknown"), (6, "same")):
            self.assertEqual(classify(plan, [value, 0, 0, 0]), label)

    def test_invalid_inputs(self):
        for menu in (None, SQUARE*2, SQUARE + [[0, 0]], SQUARE + [[4, 1]], SQUARE + [[True, 1]]):
            self.assertIsNone(synthesize(menu, noise=0, minimum=1))
        for noise, minimum, drift in ((-1, 1, 0), (0, 0, 1), (0, 1, 2), (float("nan"), 1, 1)):
            self.assertIsNone(synthesize(SQUARE, noise=noise, minimum=minimum, drift=drift))
        plan = synthesize(SQUARE, noise=0, minimum=1)
        for readings in ([], [0]*5, [0, 0, 0, False], [0, 0, 0, float("inf")]):
            self.assertEqual(classify(plan, readings), "unknown")
        for invalid in (None, {}, dict(plan, gain=0), dict(plan, weights=[1]*4),
                        dict(plan, weights=[1, 1, -1, -1])):
            self.assertEqual(classify(invalid, [0]*4), "unknown")
