# SPDX-License-Identifier: AGPL-3.0-only
"""Выбор независимой пробы. Планировщик получает меню воздействий и только сырые отклики."""

from itertools import combinations
from secrets import SystemRandom

from contact_contrast import synthesize, classify
from execution_trace import TICKS

# Виртуальная кассета считывает одновременно четыре плеча на каждом такте.
# Общая контрольная пружина даёт единицу во всех четырёх каналах даже
# при отсутствии контакта. На нужной опоре добавляются плечо и три рычага.
CODES = {code: (2, *(2 + ((code >> i) & 1) for i in range(3))) for code in range(8)}
CODES['elsewhere'] = (1, 1, 1, 1)
REFERENCE = (-2, -1, 1, 2)


def options(plates, channels, archives, budget):
    if type(budget) is not int or not 0 <= budget <= 1024:
        raise ValueError('invalid independent check budget')
    if type(plates) is not list or len(plates) > 8:
        raise ValueError('invalid contact instruments')
    # Не кредитуем ни команду, ни телеметрию, ни её повторное чтение.
    excluded = {'drive', 'cell', 'report', 'command', *channels, *archives}
    for values in channels.values():
        if isinstance(values, (tuple, list)):
            excluded.update(v for v in values if isinstance(v, str))
    return dict(plates=plates, excluded=sorted(excluded), budget=budget)


def design(config):
    """Отсекаем общую причину отказа до выбора цены. Цены заданы на один отсчёт кассеты."""
    eligible = []
    used = set()
    for device in config['plates']:
        if not isinstance(device, dict):
            continue
        name = device.get('name')
        causes = device.get('causes')
        if (type(name) is not str or not name.isalnum() or name in used
                or device.get('stage') != 'terminal' or device.get('attached') is not True
                or device.get('reference') != list(REFERENCE)
                or not all(type(v) is int for v in device['reference'])
                or device.get('stable') is not True or device.get('trusted') is not True
                or type(causes) is not list or not causes
                or not all(type(c) is str and c.isalnum() for c in causes)
                or ('surface' in config and 'surfaceFilm' in [name,*causes])
                or set(config['excluded']).intersection([name, *causes])):
            continue
        used.add(name)
        price = device.get('price')
        if type(price) is not int or not 1 <= price <= 50:
            continue
        plan = synthesize(device.get('modes'), noise=device.get('noise'),
                          minimum=device.get('minimum'), drift=device.get('drift'), separation=7)
        # Два и три плеча разделены зазором 3·52 − 2·70 = 16.
        # При выбранном запасе ошибка меньше 52/7 на единицу усиления.
        if (not plan or plan['noise'] < 1 or plan['minimum'] > 52
                or plan['minimum']*plan['gain'] <= 7*plan['weight_sum']*plan['noise']):
            continue
        eligible.append((price*len(plan['steps']), name, device, plan))
    return sorted(eligible, key=lambda x: x[:2])


def _valid_frame(frame):
    return (type(frame) is list and len(frame) == TICKS and
            all(type(row) is list and len(row) == 4 and
                all(type(v) is int and abs(v) <= 10**9 for v in row) for row in frame))


def block_result(plan, block, orders):
    """Один блок без произвольного выброса. Возвращаем профиль по тактам или неопределённость."""
    frames = block['frames']
    directions = block['directions']
    if type(frames) is not list or len(frames) != len(plan['steps']) or len(orders) != TICKS:
        return None
    if not all(map(_valid_frame, frames)):
        return None
    radius = plan['weight_sum'] * plan['noise']
    # Общий коэффициент остаётся одним во всём блоке. Для точных целых
    # границ умножаем его на НОК(1,2,3,4,6) перед делением на длину плеча.
    low, high = 12*52*plan['gain'], 12*70*plan['gain']
    polarity = None
    result = []
    for tick, (number, wanted) in enumerate(orders):
        if type(number) is not int or number != tick + 1 or type(wanted) is not int or wanted not in CODES:
            return None
        columns = list(zip(*(frame[tick] for frame in frames)))
        if classify(plan, columns[0]) != 'same':
            return None
        arm = abs(directions[tick])
        sign = 1 if directions[tick] > 0 else -1
        signals = [sign*sum(a*b for a,b in zip(plan['weights'], col))
                   for col in columns]
        if polarity is None:
            polarity = 1 if signals[0] > 0 else -1
        signed = [polarity*v for v in signals]
        possible = []
        for code, ratios in CODES.items():
            left = max(low, max((v-radius)*(12//(arm*r)) for v,r in zip(signed, ratios)))
            right = min(high, min((v+radius)*(12//(arm*r)) for v,r in zip(signed, ratios)))
            if left <= right:
                possible.append((code, left, right))
        if len(possible) != 1:
            return None
        code, low, high = possible[0]
        result.append(code)
    return result, polarity, low, high


def decide(plan, blocks, orders):
    """До одного испорченного отсчёта за весь опыт на одной кассете.

    Согласие требуется для последовательности целиком. Нельзя выбросить разные
    блоки у разных тактов и затем объявить собранный профиль достоверным.
    """
    if len(blocks) not in (2, 3):
        return 'unresolved', []
    used = [set() for _ in range(TICKS)]
    for block in blocks:
        if type(block) is not dict or 'frames' not in block:
            return 'unresolved', []
        directions = block.get('directions')
        if type(directions) is not list or len(directions) != TICKS:
            return 'unresolved', []
        for prior, value in zip(used, directions):
            if type(value) is not int or value not in REFERENCE or value in prior:
                return 'unresolved', []
            prior.add(value)
    profiles = [block_result(plan, block, orders) for block in blocks]
    # Согласие должно объясняться одной калибровкой в обоих блоках.
    for a,b in combinations((p for p in profiles if p is not None), 2):
        if a[:2] == b[:2] and max(a[2], b[2]) <= min(a[3], b[3]):
            wrong = [i for (i,want), got in zip(orders, a[0]) if got != want]
            return ('contradicted' if wrong else 'supported'), wrong
    return 'unresolved', []


def experiment(device, plan, sensor, budget, enabled):
    """План фиксируется перед каждым блоком. Третий блок нужен только при расхождении."""
    blocks = []
    unit = len(plan['steps'])*device['price']
    if budget < 2*unit:
        return blocks
    # Даже один замерший участок не должен пройти по совпавшим знакам.
    # Каждая пара блоков различается на каждом из тактов, включая первый.
    random = SystemRandom()
    masks = [random.sample(REFERENCE, 3) for _ in range(TICKS)]
    for n, mask in enumerate(zip(*masks)):
        if (n+1)*unit > budget:
            break
        directions = list(mask)
        block = []
        for i,(x,y) in enumerate(plan['steps']):
            if not enabled():
                raise InterruptedError('paused')
            probe = dict(device, directions=tuple(directions))
            try:
                frame = sensor.read(probe, x, y, n*len(plan['steps']) + i)
            except InterruptedError:
                raise
            except OSError:
                frame = None
            # Замораживаем буфер сразу. Ошибочный отсчёт остаётся пропуском
            # в оплаченном блоке, в том числе после сохранения в JSON.
            block.append([row[:] for row in frame] if _valid_frame(frame) else None)
        blocks.append(dict(directions=directions, frames=block))
        if n and decide(plan, blocks, sensor.orders)[0] != 'unresolved':
            break
    return blocks
