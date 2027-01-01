# SPDX-License-Identifier: AGPL-3.0-only
"""Опыт перехода между виртуальными установками. Разовые факты и версии модели."""
from contextlib import closing
from math import dist
import json
import time

from deliberation import Deliberation
from experiment_memory import encode
from plan_evidence import digest
from world_memory import Worlds, replay_world, retain
from world_reference import Lane, REASONS, alike, issue, parse, select, serial
from world_model import GOAL_TOLERANCE


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")

SCHEMA = 'bogom.virtual-journey/1'


def proposals(lessons, frame):
    """Только гипотезы. Геометрия не гарантирует одинаковый материал и контакт."""
    here = frame['scope']
    bank = [row for row in reversed(lessons) if row['eligible'] and all(
        row['frame']['scope'][k] == here[k] for k in ('tool', 'calibration'))]
    local = [row for row in bank if row['frame']['scope']['body'] == here['body']]
    if not local:
        return []
    contacts = [r for r in bank if alike(r['frame'], frame)]
    contacts.sort(key=lambda r: serial(r['frame']) != serial(frame))
    results = []
    # Память предыдущей установки не подменяет настройку местного привода.
    # Последнее местное решение проверяем первым на тех же свежих отсчётах.
    for arm in local[:2]:
        for contact in [arm, *contacts[:3]]:
            model = dict(arm=arm['model']['arm'], contact=contact['model']['contact'])
            if any(r['model'] == model for r in results):
                continue
            inputs = dict(arm=arm['session'], contact=contact['session'])
            results.append(dict(model=model, inputs=inputs, origin='join:'+digest(inputs),
                                screen='paired-axes'))
            if len(results) == 4:
                return results
    return results


def confirmed(before, after, record):
    a = record['influence']
    if (a.get('rail',{}).get('token') != before['token']
            or encode(before['scope']) != encode(record['scope']) or before['scope'] != after['scope']
            or before['marker'] != a['initial'] or before['token'] == after['token']):
        return 'changed'
    if a['status'] != 'supported':
        return a['reason'] or a['status']
    problem = issue(after, len(record['steps']))
    if problem:
        return problem
    if (not alike(before, after) or before['rail']['roots'] != after['rail']['roots']
            or after['marker'] != a['checks'][-1]['settled']):
        return 'changed'
    # Одна и та же скрытая опора может появиться в другом канале посреди опыта.
    for event in record['events']:
        sources = event['reading'].get('uncertainty') or {}
        if set(sources.get('dependencies', ())) & set(after['rail']['roots']):
            return 'shared_origin'
    return None


def verdict(event, report):
    before = event['frames'][event['index']]
    after = event['after']
    reason = confirmed(before, after, report)
    influence = report['influence']
    reached = influence['reached_by_action'] and reason is None
    if reached and dist(after['rail']['samples'][0][1], report['scope']['goal'])+.009 > GOAL_TOLERANCE:
        reached = False
        reason = 'goal_margin'
    versions = report['versions']
    used = {v['origin'] for v in versions if v['reused']}
    sources = [r['inputs'] for r in report['history'] if r['origin'] in used]
    # Для переноса нужна однородная серия с подтверждённым конечным эффектом.
    learn = bool(reached and len(versions) == 1 and retain([], report))
    return dict(session=report['scope']['session'], frame=before,
                status='confirmed' if reached else 'deferred', reason=reason or influence['goal_reason'],
                effect=bool(influence['confirmed_steps']) if not reason else None,
                delivered=reached, eligible=learn, inputs=sources,
                model=versions[0]['model'] if learn else None,
                version=digest(versions), evidence=influence['evidence'],
                calibration=sum(r['role'] in ('drive_disconnected','contact_disconnected',
                    'check_prior','independent_test','identify') for r in report['events']),
                observations=len(report['events']), branches=influence['branches'],
                floor_readings=influence['floor_comparisons'])


def present(row):
    """Проверка из архива ничего не удостоверяет в новом такте."""
    return dict(session=row['session'], then=row['effect'], delivered_then=row['delivered'],
                now=None, control_now=None, reason=row['reason'], inputs=row['inputs'],
                reusable=row['eligible'], invalidated_by=row['invalidated_by'],
                command_ready=False, hardware=False)


def apply(rows, event):
    if event['kind'] == 'withdraw':
        target = event['session']
        if target not in rows or rows[target]['withdrawn']:
            raise ValueError('unknown or already withdrawn experience')
        for key, row in rows.items():
            direct = key == target
            depends = any(rows[s]['invalidated_by'] for pair in row['inputs'] for s in pair.values())
            ref = row['reference']
            lost_ref = ref and rows[ref]['withdrawn']
            if direct or depends or lost_ref:
                row['eligible'] = False
                row['invalidated_by'] = row['invalidated_by'] or target
            # Отзыв прогноза не отменяет отдельно наблюдавшееся движение.
            if direct or lost_ref:
                row.update(withdrawn=True, effect=None, delivered=None, reason='withdrawn')
    elif event['kind'] == 'visit':
        item = event['result']
        rows[item['session']] = dict(item, reference=event['reference'], withdrawn=False,
                                     invalidated_by=None)
    elif event['kind'] != 'defer':
        raise ValueError('unknown journey event')


class Journeys:
    """Отдельный поток в журнале Worlds. Старые измерения не переименовываются."""

    def __init__(self, folder):
        self.worlds = Worlds(folder)
        with closing(self.worlds.connect()) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS journeys(
                id INTEGER PRIMARY KEY, previous TEXT NOT NULL UNIQUE,
                stamp TEXT NOT NULL UNIQUE, payload TEXT NOT NULL, trial TEXT)''')

    def _load(self, db, *, audit=False):
        rows = {}
        tip = SCHEMA
        for parent, key, payload, raw in db.execute(
                'SELECT previous,stamp,payload,trial FROM journeys ORDER BY id'):
            event = json.loads(payload, parse_constant=_reject_json_constant)
            if (parent != tip or digest([parent,event]) != key
                    or event['trial'] != (digest(raw) if raw else None)):
                raise ValueError('damaged journey')
            if audit and event['kind'] in ('defer','visit'):
                idx, reason = self._choose(rows, event)
                if (idx,reason) != (event['index'],event['reason']):
                    raise ValueError('changed selection')
                if idx is not None:
                    history = proposals(list(rows.values()), event['frames'][idx])
                    if event.get('screen') is None:
                        for item in history:
                            item.pop('screen',None)
                    record = replay_world(json.loads(raw, parse_constant=_reject_json_constant), history)
                    if encode(verdict(event,record)) != encode(event['result']):
                        raise ValueError('changed transfer')
            apply(rows, event)
            tip = key
        return rows, tip

    @staticmethod
    def _choose(rows, event):
        row = rows.get(event['reference'])
        previous = row['frame'] if row and not row['withdrawn'] else None
        return select(event['spec'], event['frames'], previous)

    @staticmethod
    def _save(db, tip, event, record=None):
        raw = encode(record) if record is not None else None
        event.update(trial=digest(raw) if raw else None, at_ns=time.time_ns())
        key = digest([tip,event])
        db.execute('INSERT INTO journeys(previous,stamp,payload,trial) VALUES(?,?,?,?)',
                   (tip,key,encode(event),raw))
        return key

    def audit(self):
        with closing(self.worlds.connect()) as db:
            rows, head = self._load(db, audit=True)
            return dict(head=head, visits=[present(r) for r in rows.values()])

    def withdraw(self, session, reason):
        if not isinstance(reason, str) or not reason.strip() or len(reason)>256:
            raise ValueError('missing reason')
        with closing(self.worlds.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            rows, tip = self._load(db)
            event = dict(kind='withdraw',session=session,reason=reason)
            apply(rows, event)
            return self._save(db, tip, event)

    def recall(self, session):
        with closing(self.worlds.connect()) as db:
            rows, _ = self._load(db)
            return present(rows[session]) if session in rows else None

    @staticmethod
    def _frames(lanes):
        if not 1 <= len(lanes) <= 3 or not all(isinstance(s,Lane) for s in lanes):
            raise ValueError('virtual lanes required')
        if len({s.cell.scope.session for s in lanes}) != len(lanes):
            raise ValueError('duplicate attempt')
        return [s.snapshot() for s in lanes]

    def inspect(self, session, lanes):
        """Пассивно найти прежний экземпляр. Для управляемости нужна новая проба."""
        with closing(self.worlds.connect()) as db:
            rows, _ = self._load(db)
        row = rows[session]
        answer = present(row)
        frames = self._frames(lanes)
        idx, reason = select(parse('тот же'),frames,None if row['withdrawn'] else row['frame'],passive=True)
        if idx is not None:
            frame = frames[idx]
            position = frame['rail']['samples'][0][1]
            gap = dist(position,row['frame']['scope']['goal'])
            at_goal = None if abs(gap-GOAL_TOLERANCE) <= .009 else gap < GOAL_TOLERANCE
            answer['now'] = dict(index=idx, position=position, at_old_goal=at_goal,
                                 scope=frame['scope'], at_ns=frame['at_ns'], evidence=digest(frame))
        answer['now_reason'] = reason
        return answer

    def run(self, request, lanes, *, reference=None):
        """Явный опыт на виртуальных дорожках в текущем порядке слева направо."""
        spec = parse(request)
        with closing(self.worlds.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            rows, tip = self._load(db)
            frames = self._frames(lanes)
            if any(f['scope']['session'] in rows for f in frames):
                raise ValueError('stale attempt')
            event = dict(kind='defer', frames=frames, spec=spec,
                         reference=reference if spec and spec['kind'] != 'order' else None)
            idx, reason = self._choose(rows,event)
            event.update(index=idx, reason=reason)
            if reason:
                return dict(status='deferred', reason=reason, index=None, command_ready=False,
                            hardware=False, control_now=None, evidence=self._save(db,tip,event),
                            clarification=REASONS.get(reason,REASONS['changed']))
            cell = lanes[idx].cell
            history = proposals(list(rows.values()), frames[idx])
            trial = Deliberation(cell.scope,history,lane=lanes[idx],opening=frames[idx])
            result = trial.run(cell.sample)
            report = replay_world(result,history)
            event.update(kind='visit',after=lanes[idx].snapshot(),screen='paired-axes')
            event['result'] = verdict(event,report)
            key = self._save(db,tip,event,report)
            row = event['result']
            return dict(**row, index=idx, stamp=key, command_ready=False, hardware=False,
                        control_now=row['effect'], report=report,
                        clarification=None if row['delivered'] else REASONS.get(row['reason'],REASONS['changed']))
