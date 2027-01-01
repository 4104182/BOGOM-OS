# SPDX-License-Identifier: AGPL-3.0-only
"""Понятия как пересечения удачных действий. Ученик не получает словарь предметов."""
from __future__ import annotations
from dataclasses import dataclass
from itertools import combinations
import json

from semantic_memory import digest, key
import semantic_grounding as ground
from shape_trials import VERSION, ACTIONS, WIDTHS, examine, outcomes


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")


@dataclass(frozen=True)
class Example:
    identity: str
    shape: str
    effects: dict
    proportions: tuple
    # В каждой строке только результаты, явно сообщённые для этого экземпляра.
    uses: dict

    @property
    def successes(self):
        return frozenset(k for k, v in self.effects.items() if v is True)


@dataclass(frozen=True)
class Concept:
    properties: frozenset[str]
    shapes: frozenset[str]


def unique(examples):
    """Один голос на геометрию в текущем измерительном пространстве."""
    groups = {}
    for example in examples:
        groups.setdefault(example.shape, []).append(example)
    return groups


def discover(examples):
    """Замкнутые наборы свойств. Вложенность и пересечения разрешены."""
    groups = unique(examples)
    patterns = {k: frozenset.intersection(*(e.successes for e in group))
                for k, group in groups.items()}
    common = set()
    for signature in patterns.values():
        common.update([signature, *(signature & p for p in common)])
    result = []
    for features in common:
        if features:
            members = frozenset(k for k, s in patterns.items() if features <= s)
            if len(members) >= 2:
                result.append(Concept(features, members))
    return sorted(result, key=lambda c: (-len(c.shapes), -len(c.properties), sorted(c.properties)))


def predict(examples, target, purpose):
    """Какие сочетания объясняют все примеры использования, включая неудачи?"""
    # Тестируемый экземпляр и его геометрические копии не участвуют в подборе.
    positive, negative = [], []
    for shape, group in unique(examples).items():
        if shape == target.shape:
            continue
        # Одинаковые проекции дают один голос. На исход действия могут влиять
        # мелкие детали. Учитываем ограничения именно тех форм, о которых сообщили.
        labeled = [e for e in group if purpose in e.uses]
        votes = {e.uses[purpose] for e in labeled}
        if len(votes) > 1:
            return dict(status='conflict')
        if votes:
            (positive if True in votes else negative).extend(labeled)
    counts = dict(positive=len(unique(positive)), negative=len(unique(negative)))
    if counts['positive'] < 2 or not negative:
        return dict(status='few', **counts)
    common = frozenset.intersection(*(e.successes for e in positive))
    if not common:
        return dict(status='unresolved', **counts)
    # Отдельный контрпример не отменяет другие свойства. Пытаемся отличить
    # его по одному измеренному габариту, сохраняя все удачные примеры.
    unresolved = [e for e in negative if not any(e.effects.get(k) is False for k in common)]
    ranges = []
    if unresolved:
        if not all(len(e.proportions) == 3 for e in [target, *positive, *negative]):
            return dict(status='unresolved', **counts)
        for axis in range(3):
            values = [e.proportions[axis] for e in positive]
            lo, hi = min(values), max(values)
            if all(not lo <= e.proportions[axis] <= hi for e in unresolved):
                ranges.append((axis, lo, hi))
        if not ranges:
            return dict(status='unresolved', **counts)
    # Неопределённое показание не засчитывается в пользу различения.
    rules = []
    separate = [e for e in negative if e not in unresolved]
    for size in range(1, len(common)+1):
        for subset in combinations(sorted(common), size):
            if any(set(rule).issubset(subset) for rule in rules):
                continue
            if all(any(e.effects.get(k) is False for k in subset) for e in separate):
                rules.append(subset)
    # Все минимальные объяснения и ограничивающие их диапазоны должны согласиться.
    agrees = (all(set(rule) <= target.successes for rule in rules)
              and all(lo <= target.proportions[i] <= hi for i,lo,hi in ranges))
    return dict(status='hypothesis' if agrees else 'defer', rules=rules, ranges=ranges, **counts)


def projection(scans):
    return digest([VERSION, *(s['projection'] for s in scans)])


def anticipate(examples, scans, proportions):
    """Учимся на уже проведённых крупных пробах других форм. Цель не видна."""
    shape = projection(scans)
    small = outcomes(scans, WIDTHS[:-1])
    target = Example('', shape, small, proportions, {})
    fields = [action+'/'+str(WIDTHS[-1]) for action in ACTIONS]
    rows = [Example(e.identity, e.shape, {k:e.effects[k] for k in small}, e.proportions,
                    {k:e.effects[k] for k in fields if e.effects[k] is not None})
            for e in examples if e.shape != shape]
    return dict(prior=[e.identity for e in rows],
                results={field:predict(rows, target, field) for field in fields})


def record(memory, identity):
    item = memory.get(identity)
    if not item or item.origin['source']['kind'] not in ('display', 'scene'):
        return None
    image = item.origin['visual']
    if not image:
        return None
    prior = [r for r in item.active('shape_trial') if r.term == VERSION]
    if prior:
        return item
    # Храним обе серии и координаты максимума. Программа остаётся у исходного события.
    program = ground.for_display(item, memory.path.parent)
    import solids
    examples = [read(it) for it in memory.find(VERSION, 'shape_trial', limit=128)]
    data = examine(*solids.mesh(json.loads(program, parse_constant=_reject_json_constant)['parts']),
                   anticipate=lambda scans: anticipate(examples, scans, tuple(image['proportions'])))
    memory.add(identity, 'shape_trial', dict(data, geometry=image['geometry']))
    return memory.get(identity)


def read(item):
    if not item or item.origin['source']['kind'] not in ('display', 'scene'):
        return None
    rows = [r for r in item.active('shape_trial') if r.term == VERSION]
    if not rows:
        return None
    data = rows[-1].data
    image = item.origin['visual']
    if (len(rows) != 1 or data['version'] != VERSION or data['geometry'] != image['geometry']
            or data['outcomes'] != outcomes(data['scans'])):
        raise ValueError('unbound trial')
    shape = projection(data['scans'])
    uses = {row.term: row.data['success'] for row in item.active('purpose')
            if row.data['version'] == VERSION and row.data['shape'] == shape}
    return Example(item.identity, shape, data['outcomes'], tuple(image['proportions']), uses)


class Experience:
    """Представление текущего набора. Прогнозы не становятся примерами для обучения."""
    def __init__(self, memory, selected=()):
        self.memory = memory
        self.items = {}
        self.examples = {}
        for item in selected:
            if item:
                current = record(memory, item.identity)
                if current:
                    ground.for_display(current, memory.path.parent)
                    self._join(current)
        for item in memory.find(VERSION, 'shape_trial', limit=128):
            if item.identity not in self.items:
                self._join(item)
        self.groups = unique(self.examples.values())
        self.concepts = discover(self.examples.values())

    def _join(self, item):
        example = read(item)
        if example:
            self.items[item.identity] = item
            self.examples[item.identity] = example

    def labels(self, concept):
        return [self.items[group[0].identity].title for k, group in self.groups.items()
                if k in concept.shapes]

    def forecast(self, identity, purpose):
        target = self.examples[identity]
        term = key(purpose)
        if term in target.uses:
            return dict(status='reported', success=target.uses[term])
        previous = predict(self.examples.values(), target, term)
        if previous['status'] == 'conflict':
            return previous
        from facet_memory import proposal
        extra = proposal(self.memory, self.items[identity], term)
        if not extra:
            return previous
        uncertain = (extra['status'] != 'proposed'
                     or (previous['status']=='hypothesis' and not extra['prediction']))
        return dict(status='defer' if uncertain else 'facet_hypothesis',
                    discovery=extra, previous=previous)

    def report(self, identity, purpose, success):
        term = key(purpose)
        if type(success) is not bool or not 1 <= len(term) <= 120:
            raise ValueError('invalid report')
        target = self.examples[identity]
        previous = [r for r in self.items[identity].active('purpose') if r.term == term]
        if target.uses.get(term) is success:
            return 'repeat'
        forecast = self.forecast(identity, term)
        self.memory.add(identity, 'purpose', dict(
            version=VERSION, purpose=term, success=success, source='user',
            shape=target.shape, forecast=forecast),
            replaces=previous[-1].number if previous else None)
        if ((forecast['status']=='facet_hypothesis' and success != forecast['discovery']['prediction'])
                or (forecast['status']=='hypothesis' and not success)):
            return 'refuted'
        return 'revision' if previous else 'reported'
