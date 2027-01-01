# SPDX-License-Identifier: AGPL-3.0-only
"""Отдельный журнал проверок конечного контакта на копии виртуального опыта."""
import json

import execution_memory
from experiment_memory import encode
from execution_trace import TICKS
from independent_probe import decide, design, experiment
from plan_evidence import digest
from terminal_fixture import Plate


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")


def install(db):
    db.execute('CREATE TABLE IF NOT EXISTS end_checks('
               'series INTEGER, step INTEGER, parent TEXT, payload TEXT, checksum TEXT,'
               'PRIMARY KEY(series,step))')
    db.execute('CREATE TABLE IF NOT EXISTS end_heads('
               'series INTEGER PRIMARY KEY, step INTEGER, checksum TEXT)')


def start(db, series, key):
    db.execute('INSERT INTO end_heads VALUES(?,0,?)', (series, key))


def targets(event, report, manual):
    rows = [k for k, _ in execution_memory.records(event)]
    affected = {tuple(k) for k in report['disputed']}
    affected.update(tuple(k) for _, k in report['unread'])
    if event['reason']:
        # На первом нарушении сравнение останавливается после пары приборов.
        affected.update(rows[-2:])
    for body, index, _ in report['errors']:
        affected.update((body, index, c) for c in (0, 1))
    requested = [k for k in rows if k in affected]
    if manual:
        requested.extend(k for k in rows if k not in affected)
    return requested


def _judge(sensor, strategy, blocks, budget):
    if not sensor.available:
        if blocks:
            raise ValueError('no terminal contact')
        return 'incomplete', [], 0
    if not strategy:
        if blocks:
            raise ValueError('unbound instrument')
        return 'no_independent_path', [], 0
    unit, _, _, plan = strategy
    if budget < 2 * unit:
        if blocks:
            raise ValueError('unauthorized probe cost')
        return 'budget', [], 0
    if len(blocks) not in (2, 3) or unit * len(blocks) > budget:
        raise ValueError('invalid probe length')
    result, wrong = decide(plan, blocks[:2], sensor.orders)
    needs_more = result == 'unresolved' and budget >= 3 * unit
    if (len(blocks) == 3) != needs_more:
        raise ValueError('inconsistent stop')
    if needs_more:
        result, wrong = decide(plan, blocks, sensor.orders)
    if result == 'unresolved':
        result = 'ambiguous' if needs_more else 'budget'
    return result, wrong, unit * len(blocks)


class Checks:
    """Один и тот же опыт не оплачивается повторно при пересмотре и перезапуске."""
    def __init__(self, event, key):
        self.event = event
        self.series = event['series']
        self.parent = key
        self.step = self.spent = 0
        self.results = {}
        self.manual = False
        self.config = event['probe_profile']
        # Если происхождение отказавшего датчика неизвестно, исключить общую
        # неисправность по паспорту нельзя.
        choices = [] if event['reason'] == 'unknown_source' else design(self.config)
        self.strategy = choices[0] if choices else None

    def apply(self, packet):
        for item in packet['windows']:
            k = tuple(item['key'])
            sensor = Plate(self.event, *k)
            if k in self.results or item['binding'] != sensor.binding:
                raise ValueError('misbound probe')
            blocks = item['blocks']
            if item['program'] != digest([self.strategy, sensor.binding]):
                raise ValueError('changed probe program')
            reason, wrong, spent = _judge(sensor, self.strategy, blocks,
                                           self.config['budget'] - self.spent)
            self.spent += spent
            self.results[k] = (reason, wrong, spent, len(blocks))
        self.manual |= packet['manual']

    def replay(self, db, revision, before=None):
        tip = self.parent
        last = 0
        for n,parent,raw,key in db.execute(
                'SELECT step,parent,payload,checksum FROM end_checks WHERE series=? ORDER BY step',
                (self.series,)):
            if (n != last+1 or parent != tip or digest([self.series,n,parent,raw]) != key):
                raise ValueError('damaged probe history')
            data = json.loads(raw, parse_constant=_reject_json_constant)
            if data['revision'] <= revision and (before is None or n < before):
                if encode(data['method']) != encode(self.strategy):
                    raise ValueError('mismatched probe strategy')
                self.apply(data)
            tip,last = key,n
        if db.execute('SELECT step,checksum FROM end_heads WHERE series=?',
                      (self.series,)).fetchone() != (last,tip):
            raise ValueError('incomplete probe history')
        self.parent, self.step = tip,last

    def extend(self, db, requested, revision, manual, enabled, criterion):
        windows = []
        old = self.parent
        for k in requested:
            if k in self.results:
                continue
            sensor = Plate(self.event, *k)
            item = dict(key=list(k), binding=sensor.binding,
                        program=digest([self.strategy, sensor.binding]), blocks=[])
            if self.strategy and sensor.available:
                _, _, device, plan = self.strategy
                item['blocks'] = experiment(device, plan, sensor,
                                            self.config['budget']-self.spent, enabled)
            self.apply(dict(windows=[item], manual=False))
            windows.append(item)
        if not windows and (not manual or self.manual):
            return
        if not enabled():
            raise InterruptedError('paused')
        self.manual |= manual
        raw = encode(dict(manual=manual, revision=revision, criterion=criterion, windows=windows,
                          method=self.strategy))
        n = self.step + 1
        key = digest([self.series,n,old,raw])
        db.execute('INSERT INTO end_checks VALUES(?,?,?,?,?)', (self.series,n,old,raw,key))
        db.execute('UPDATE end_heads SET step=?,checksum=? WHERE series=?', (n,key,self.series))

    def summary(self, keys):
        faults = []
        checked = count = cost = 0
        missing = None
        for k in keys:
            verdict, ticks, spent, blocks = self.results.get(k, ('incomplete', [], 0, 0))
            count += blocks
            cost += spent
            if verdict in ('supported','contradicted'):
                checked += 1
                if ticks:
                    faults.append(dict(window=list(k), ticks=ticks))
            else:
                missing = missing or verdict
        reason = 'conflict' if faults else missing
        status = 'contradicted' if faults else 'unresolved' if missing else 'supported'
        methods = []
        if self.strategy:
            _, name, device, plan = self.strategy
            methods.append(dict(plan, name=name, causes=device['causes']))
        return dict(scope='snapshot', status=status, reason=reason, checked=checked, total=len(keys),
                    cost=cost, spent=self.spent, budget=self.config['budget'], methods=methods,
                    blocks=count, faults=faults)


def revision_steps(db, series, original):
    # Ручная проверка или дополнительная проба по новому критерию
    # может снять прежний вывод без смены редакции архива наблюдателей.
    out = {}
    for step, raw in db.execute('SELECT step,payload FROM end_checks WHERE series=? ORDER BY step',
                               (series,)):
        packet = json.loads(raw, parse_constant=_reject_json_constant)
        if packet['manual'] or packet.get('criterion', original) != original:
            out.setdefault(packet['revision'], []).append(step)
    return out


def attach(db, event, key, report, *, manual=False, enabled=None, before=None):
    """Только опровержение способно снять выбор. Новая опора не заменяет старые измерения."""
    if event['schema'] != execution_memory.VERSION or 'probe_profile' not in event:
        return report
    check = Checks(event, key)
    check.replay(db, report['revision'], before)
    requested = targets(event, report, manual or check.manual)
    if enabled is not None and requested and enabled():
        check.extend(db, requested, report['revision'], manual, enabled, report['criterion'])
    # Отрицательное свидетельство остаётся действующим при смене критерия.
    for k,(state,_,_,_) in check.results.items():
        if state == 'contradicted' and k not in requested:
            requested.append(k)
    if not requested or (enabled is None and not check.results):
        return report
    result = check.summary(requested)
    report['independent'] = result
    if result['status'] == 'contradicted':
        for fault in result['faults']:
            body, i, c = fault['window']
            if fault['window'] not in report['disputed']:
                report['disputed'].append(fault['window'])
            report['execution_by_channel'][body][i][c] = 'contradicted'
        good = sum(s == 'confirmed' for group in report['execution_by_channel'].values()
                   for pair in group for s in pair)
        report.update(execution='contradicted', contacts_verified=good*TICKS, status='defer',
                      reason=report['reason'] or 'execution_contradicted', choice=None, observed=None,
                      response='untrusted', intervals_mm=[], measured_ranges_mm=[])
    return report
