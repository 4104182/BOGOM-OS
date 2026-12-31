# SPDX-License-Identifier: AGPL-3.0-only
"""Выбор экземпляра на виртуальных дорожках и независимое чтение на месте."""
from copy import deepcopy
from dataclasses import asdict
from math import dist
import re
import time
from secrets import token_hex

from world_fixture import WorldCell
from world_influence import DIRECT, fault
from world_intervention import capture
from world_model import Query, ZERO, label, observe, vector


class Lane:
    """Съёмная шкала с шагом 0,01 мм. Крепление задаёт стенд до начала опыта."""

    def __init__(self, cell):
        if not isinstance(cell, WorldCell):
            raise TypeError('virtual lane required')
        self.cell = cell
        self.clips = (cell.payload, cell.neighbor)
        self.sources = ('railScale',)

    def read(self, token):
        if not self.clips:
            return None
        return dict(token=token, roots=list(self.sources), step=self.cell.moves,
                    samples=[[c.serial, [round(x, 2) for x in c.center]] for c in self.clips])

    def snapshot(self):
        token = token_hex(12)
        cell = self.cell
        snapshot = dict(scope=asdict(cell.scope), token=token, at_ns=time.time_ns(),
                        step=cell.moves, marker=capture(cell),
                        shape=None, roots=[], rail=None)
        try:
            snapshot['rail'] = deepcopy(self.read(token))
            # Снимок не расходует такт исходного опыта.
            camera = deepcopy(cell)
            q = Query(cell.scope.session, cell.scope.body, camera.seq+1, 'scan', ZERO, ZERO)
            row = camera.sample(q)
            scene = observe(row, q, cell.scope, None)
            snapshot['shape'] = list(scene.item.half)
            snapshot['position'] = list(scene.item.center)
            if row.uncertainty:
                snapshot['roots'] = row.uncertainty['dependencies']
        except InterruptedError:
            raise
        except (ValueError, OSError):
            snapshot['shape'] = None
        return snapshot


def issue(frame, step=0):
    """Два имени одной опоры не прибавляют свидетельств."""
    if type(frame['step']) is not int or frame['step'] != step:
        return 'stale'
    marker = frame['marker']
    roots = set(frame['roots'])
    problem = fault(marker, None, step, roots)
    if problem:
        return problem
    if not vector(frame['shape']) or dist(frame['position'], marker['target'][1]) > .001:
        return 'no_view'
    return rail_issue(frame['rail'], frame['token'], marker, step, roots)


def rail_issue(read, token, marker, step, roots):
    if (type(read) is not dict or read.get('token') != token
            or type(read.get('step')) is not int or read['step'] != step
            or type(read.get('samples')) is not list or len(read['samples']) != 2):
        return 'missing_endpoint'
    paths = read.get('roots')
    if (type(paths) is not list or not paths or not all(label(s) for s in paths)
            or set(paths) & (DIRECT | roots | set(marker['roots']) | {'floorFilm'})):
        return 'shared_origin'
    for k, point in zip(('target', 'other'), read['samples']):
        # Сумма ошибок округления двух шкал по трём осям меньше 0,01 мм.
        if (type(point) is not list or len(point) != 2 or point[0] != marker[k][0]
                or not vector(point[1]) or dist(point[1], marker[k][1]) > .01):
            return 'endpoint_conflict'
    return None


def serial(frame):
    return frame['marker']['target'][0]


def alike(left, right):
    # Только наблюдаемая форма в этой модели прямоугольных образцов.
    return dist(sorted(left['shape']), sorted(right['shape'])) <= .01


# Грамматика аргумента выбора в опыте. Обычный разговор не запускает движение.
SPEC = re.compile(r'(?:(?:перемести|сдвинь|проверь|выбери) )?'
                  r'(?:(другой) )?(?:(тот же|этот же|прежний|такой же|похожий) )?'
                  r'(?:(первый|второй|третий) )?(?:предмет|образец|экземпляр)?')


def parse(text):
    if not isinstance(text, str) or len(text) > 160:
        return None
    words = ' '.join(text.lower().replace('ё','е').strip(' .!').split())
    any_similar = re.fullmatch(r'(?:(?:перемести|сдвинь|проверь|выбери) )?любой (другой )?такой же(?: предмет| образец| экземпляр)?', words)
    if any_similar:
        return dict(kind='similar',different=bool(any_similar[1]),index=None,any_match=True)
    match = SPEC.fullmatch(words + ' ') or SPEC.fullmatch(words)
    if not match:
        return None
    different, qualifier, ordinal = match.groups()
    kind = ('similar' if qualifier in ('такой же','похожий') else
            'identity' if qualifier else 'order')
    if (different and kind != 'similar') or (kind == 'order' and not ordinal):
        return None
    return dict(kind=kind, different=bool(different),
                index=('первый','второй','третий').index(ordinal) if ordinal else None)


def select(spec, frames, previous, *, passive=False):
    if spec is None:
        return None, 'clarify_request'
    if spec['kind'] != 'order' and previous is None:
        return None, 'missing_reference'
    idx = spec['index']
    if idx is not None and idx >= len(frames):
        return None, 'missing_lane'
    seen = set()
    candidates = []
    uncertain = False
    for i, frame in enumerate(frames):
        problem = issue(frame, frame['step'] if passive else 0)
        if problem:
            if i == idx or len(frames) == 1:
                return None, problem
            uncertain = True
            continue
        tag = serial(frame)
        if tag in seen:
            return None, 'duplicate_tag'
        seen.add(tag)
        if idx is not None and idx != i:
            continue
        if spec['kind'] == 'identity' and serial(previous) != tag:
            continue
        if spec['kind'] == 'similar' and (not alike(previous, frame) or
                                          (spec['different'] and serial(previous) == tag)):
            continue
        candidates.append(i)
    if candidates and spec.get('any_match'):
        return candidates[0], None
    if len(candidates) > 1:
        return None, 'which_lane'
    if not candidates:
        return None, 'occluded' if uncertain else 'no_match'
    if uncertain and idx is None and spec['kind'] != 'identity':
        return None, 'which_lane'
    return candidates[0], None


REASONS = {
    'stale': 'Нужна новая попытка с исходным снимком.',
    'goal_without_input': 'Положение у цели объясняет и движение без команды.',
    'goal_margin': 'Нужно точнее измерить положение у цели.',
    'other_moved': 'Проверь, к какому образцу подключена передача. Двигался сосед.',
    'background_only': 'Предмет так же двигался в отсутствие команды.',
    'no_effect': 'Не удалось измерить эффект команды.',
    'no_action': 'В этой попытке команды на движение не было.',
    'clarify_request': 'Укажи образец по порядку или по отношению к прежнему.',
    'missing_reference': 'Нужен подтверждённый предыдущий выбор.',
    'missing_lane': 'Этой позиции в текущем ряду нет.',
    'missing_endpoint': 'Нужно новое показание шкалы на самом образце.',
    'shared_origin': 'Нужна шкала, независимая от имеющихся измерений.',
    'no_view': 'Нужно снова увидеть образец и его метку вместе.',
    'no_match': 'Среди видимых образцов совпадения нет.',
    'occluded': 'Нужно открыть закрытую метку.',
    'duplicate_tag': 'Одна метка у двух образцов. Нужен другой признак экземпляра.',
    'which_lane': 'Какой по счёту образец в нынешнем ряду?',
    'endpoint_conflict': 'Шкала на образце расходится с измерением на основании.',
    'changed': 'Нужно повторно проверить крепление и метку образца.',
}
