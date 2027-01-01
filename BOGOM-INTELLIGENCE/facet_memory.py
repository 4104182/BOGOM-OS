# SPDX-License-Identifier: AGPL-3.0-only
"""Опыты с формой. План, прогноз и его последующая проверка хранятся раздельно."""
import json

import affordances
import facet_programs as lab
import semantic_grounding as ground
from semantic_memory import digest, key


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")

WINDOW = 24


def _one(item, kind):
    events = [e for e in item.active(kind) if e.term == lab.VERSION]
    if len(events) > 1:
        raise ValueError('multiple facet records')
    return events[0] if events else None


def _row(item):
    event = _one(item, 'facet_scan')
    if not event:
        return None
    data = event.data
    example = affordances.read(item)
    first = _one(item, 'facet_prediction')
    if (not example or data['version'] != lab.VERSION or data['shape'] != example.shape
            or data['geometry'] != item.origin['visual']['geometry']
            or not first or first.number >= event.number or data['prediction'] != digest(first.data)
            or first.data['geometry'] != data['geometry']):
        raise ValueError('unbound study')
    return dict(item=item, old=example.effects, shape=example.shape, scan=data['scan'],
                plan=data['plan'], trial=data['trial'], number=event.number, before=first.data, user=data['user'])


def _forecasts(rows):
    # Две недавно упомянутые задачи. Никаких собственных прогнозов в разметке.
    goals = {}
    for row in rows:
        item = row['item']
        for event in item.active('purpose'):
            if event.data['version'] == lab.BASE and event.data['shape'] == row['shape']:
                goals.setdefault(event.term, []).append((event, row))
    plans = []
    for term, labeled in sorted(goals.items(), key=lambda pair: -max(e.number for e,r in pair[1]))[:2]:
        inputs = [dict(scan=r['scan'], success=e.data['success']) for e,r in labeled]
        choices = lab.fit_goal(inputs)
        if choices:
            refs = [[r['item'].identity, e.number] for e,r in labeled]
            plans.append(dict(term=term, evidence=refs, choices=choices))
    return plans


def _active(rows):
    for row in reversed(rows):
        if row['trial'] and row['trial']['status'] == 'refuted':
            return None
        if row['plan']['link']:
            # Каждый участник подбора должен оставаться доступен в окне.
            link = row['plan']['link']
            ids = {x['item'].identity for x in rows}
            return link if set(link['examples']) <= ids else None
    return None


def _predict(mesh, link):
    # До фиксации прогноза исполняем только левую часть программы.
    data = lab.measure(mesh, link['source']['axes'] if link else (), lab.CHECK)
    forecast = None
    if link:
        passed = lab.evaluate(link['source'], data)
        forecast = passed if link['same'] or passed is True else None
    return dict(link=link, forecast=forecast, measurements=data)


def _for_user(mesh, goals):
    axes = [a for g in goals for option in g['choices'] for a in option['axes']]
    data = lab.measure(mesh, axes, lab.CHECK)
    for goal in goals:
        goal['prediction'] = lab.predict_goal(goal['choices'], data)
    return dict(goals=goals, measurements=data)


def _verify(mesh, before):
    link = before['link']
    if not link:
        return None
    probe = link['target']
    check = lab.measure(mesh, probe['axes'], lab.CHECK)
    result = lab.evaluate(probe, check)
    expected = before['forecast']
    if expected is None or result is None:
        status = 'defer'
    else:
        status = 'matched' if expected == result else 'refuted'
    return dict(measurements=check, outcome=result, status=status)


def _challenge(rows, feature, folder):
    """Проверить два пограничных примера на более мелкой сетке до выдачи свойства."""
    if not feature:
        return None
    import solids
    method = feature['method']
    samples = []
    for side in (False, True):
        # Ищем наименьший запас среди наблюдавшихся разделённых примеров.
        def margin(i):
            low, high = lab.interval(rows[i]['scan'], method['axes'])
            return low-method['cut'] if side else method['cut']-high
        group = [i for i in range(len(rows)) if (i in feature['yes']) == side]
        index = min(group, key=margin)
        item = rows[index]['item']
        raw = ground.for_display(item, folder)
        mesh = solids.mesh(json.loads(raw, parse_constant=_reject_json_constant)['parts'])
        data = lab.measure(mesh, method['axes'], lab.CHECK)
        actual = lab.evaluate(method, data)
        samples.append(dict(index=index, expected=side, measured=actual, raw=data))
    if any(s['measured'] is not None and s['expected']!=s['measured'] for s in samples):
        verdict = 'refuted'
    elif any(s['measured'] is None for s in samples):
        verdict = 'defer'
    else:
        verdict = 'matched'
    return dict(status=verdict, samples=samples)


class Notebook:
    def __init__(self, memory):
        self.memory = memory
        items = memory.find(lab.VERSION, 'facet_scan', limit=WINDOW)
        self.rows = [_row(it) for it in reversed(items)]
        if len({digest([r['shape'],r['scan']]) for r in self.rows}) != len(self.rows):
            raise ValueError('repeated training example')
        self.plan = self.rows[-1]['plan'] if self.rows else None
        self.link = _active(self.rows)
        self.checks = [r for r in self.rows if r['trial'] and r['before']['link'] == self.link]
        self.errors = [r for r in self.rows if r['trial'] and r['trial']['status']=='refuted']

    def observe(self, item):
        import solids
        example = affordances.read(item)
        if not example or _one(item, 'facet_scan'):
            return
        image = item.origin['visual']
        aliases = [r for r in self.rows if r['shape']==example.shape]
        if any(r['item'].origin['visual']['geometry']==image['geometry'] for r in aliases):
            return
        program = ground.for_display(item, self.memory.path.parent)
        mesh = solids.mesh(json.loads(program, parse_constant=_reject_json_constant)['parts'])
        # На старых проекциях не видна обратная сторона. Если ради различения
        # пришлось открыть все шесть видов, это уже не слепой тест связи.
        scan = lab.measure(mesh) if aliases else None
        if any(row['scan']==scan for row in aliases):
            return
        link = None if aliases else self.link
        old = _one(item, 'facet_prediction')
        if old is None:
            data = _predict(mesh, link)
            self.memory.add(item.identity, 'facet_prediction',
                            dict(data, version=lab.VERSION, geometry=image['geometry']))
            old = _one(self.memory.get(item.identity), 'facet_prediction')
        if old.data['link'] != link or old.data['geometry'] != image['geometry']:
            return
        trial = _verify(mesh, old.data)
        user = _for_user(mesh, [] if item.active('purpose') else _forecasts(self.rows))
        scan = scan or lab.measure(mesh)
        rows = self.rows[-(WINDOW-1):] + [dict(scan=scan, old=example.effects, item=item)]
        plan = lab.select(rows)
        ids = [r['item'].identity for r in rows]
        plan['examples'] = ids
        plan['challenge'] = _challenge(rows, plan['feature'], self.memory.path.parent)
        if plan['challenge'] and plan['challenge']['status'] != 'matched':
            plan['link'] = None
        # Сохраняем один заранее выбранный закон на последующие предметы.
        # После опровержения в этой записи замены нет.
        if self.link:
            plan['link'] = None
        elif plan['link']:
            plan['link']['examples'] = ids
        self.memory.add(item.identity, 'facet_scan', dict(
            version=lab.VERSION, geometry=image['geometry'], shape=example.shape,
            prediction=digest(old.data), trial=trial, scan=scan, plan=plan, user=user))


def observe(memory, item):
    if item and not _one(item, 'facet_scan'):
        Notebook(memory).observe(item)


def proposal(memory, item, purpose):
    """После пересмотра опор оставляем старый прогноз только в журнале."""
    term = key(purpose)
    row = _row(item)
    if not row:
        return None
    for goal in row['user']['goals']:
        if goal['term'] != term:
            continue
        evidence = []
        for identity, n in goal['evidence']:
            ref = memory.get(identity)
            if not ref or not any(e.term == term and e.number == n for e in ref.active('purpose')):
                return dict(status='withdrawn')
            evidence.append(n)
        # Более поздний результат может отменить перенос, даже если исходные
        # примеры на месте. Никогда не уточняем старый прогноз задним числом.
        for other in memory.find(term, 'purpose', limit=WINDOW+1):
            if other.identity == item.identity:
                continue
            if any(e.term == term and e.number not in evidence for e in other.active('purpose')):
                return dict(status='outdated')
        return dict(goal, status='proposed' if goal['prediction'] is not None else 'defer')
    return None
