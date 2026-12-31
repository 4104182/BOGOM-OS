# SPDX-License-Identifier: AGPL-3.0-only
"""Совместный сбой датчиков, независимая виртуальная опора и сохранность решений."""
from contextlib import closing
from copy import copy, deepcopy
from dataclasses import replace
from pathlib import Path
import json
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tools"))
from compare_samples import prepare
from causal_study import settings
from comparison_bench import Bench, CHANNELS
from comparison_cycle import Comparison, SceneChanged
from comparison_dialogue import answer
from execution_trace import Observation
from execution_memory import check_trace
from experiment_fixture import Cell
from independent_probe import decide, design, options
from intelligence import Intelligence
from terminal_fixture import Plate, instruments

PAIR = 1_975_010_150
SHARED = dict(CHANNELS, gaugeB=CHANNELS['gaugeA'])


class TestIndependentProbe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.trained = Path(temp.name) / 'prepared'
        prepare(cls.trained)

    def setUp(self):
        self.loc = self.trained.parent / self._testMethodName
        shutil.copytree(self.trained, self.loc)

    def trial(self, *, shared=True, **kwargs):
        bench = Bench(channels=SHARED if shared else CHANNELS, **kwargs)
        session = Comparison(self.loc, bench=bench)
        report = session.run(PAIR, 2, 'compression')
        self.assertFalse(report['hardware'] or report['command_ready'])
        return session, report

    def test_synthesis_enforces_load_separation_during_search(self):
        device = dict(instruments()[0], modes=[[0,0],[1,1],[2,2],[0,2],[2,0]], minimum=8)
        strategy = design(options([device], CHANNELS, [], 48))[0]
        self.assertEqual(len(strategy[3]['steps']), 4)
        self.assertGreater(strategy[3]['gain']*8, 7*strategy[3]['weight_sum'])

    def test_shared_source_triggers_automatic_probe_without_crediting_the_ranking(self):
        session, report = self.trial()
        self.assertEqual(report['reason'], 'common_source')
        self.assertIsNone(report['choice'])
        result = report['independent']
        self.assertEqual((result['status'], result['checked'], result['total']), ('supported',2,2))
        self.assertEqual((result['blocks'], result['cost']), (4,16))
        self.assertEqual(result['methods'][0]['name'], 'pad')
        with patch.object(Plate, 'read', side_effect=AssertionError('reread')):
            self.assertEqual(Comparison(self.loc).latest(), report)
            self.assertEqual(session.history(1), [dict(report,historical=True)])
            self.assertEqual(session.revisit(1,'shift')['independent'], result)

    def test_skips_cheapest_if_it_shares_a_cause_and_finds_another_program(self):
        pad, frame = instruments()
        pad['causes'].append('loadA')
        _, report = self.trial(plates=[pad,frame])
        check = report['independent']
        self.assertEqual(check['status'], 'supported')
        self.assertEqual(check['methods'][0]['name'],'frame')
        self.assertEqual(check['cost'],32)
        self.assertNotEqual(check['methods'][0]['weights'], [1,-1,-1,1])

    def test_rejects_untrusted_link_missing_assumptions_and_uninformative_modes(self):
        original = instruments()[0]
        for field in ('attached', 'trusted', 'stable', 'reference'):
            omitted = dict(original)
            del omitted[field]
            for bad in (omitted, dict(original, **{field:False})):
                self.assertEqual(design(options([bad], CHANNELS, [], 50)), [])
        blocked = [dict(original, name='tap', stage='report'),
                   dict(original, name='alias', causes=['loadA']),
                   dict(original, name='onlyOne', modes=[[0,0],[1,0],[2,0]])]
        with patch.object(Plate, 'read', side_effect=AssertionError('untrusted')):
            _, report = self.trial(plates=blocked)
        self.assertEqual(report['independent']['reason'], 'no_independent_path')
        self.assertEqual(report['independent']['cost'], 0)
        self.assertIsNone(report['choice'])

    def test_explicit_check_uses_only_recorded_copy(self):
        session, initial = self.trial(shared=False)
        self.assertNotIn('independent', initial)
        self.assertEqual(initial['choice'], 0)
        brain = Intelligence.__new__(Intelligence)
        brain.folder = self.loc
        brain.goals = SimpleNamespace(allowed=lambda:True)
        with patch.object(Cell, 'sample', side_effect=AssertionError('new contact')):
            answer(brain,'Вспомни последнее сравнение образцов')
            self.assertIn('согласуется',answer(brain,'Проверь действие независимым способом'))
            self.assertIn('усилия',answer(brain,'Как ты это проверил?'))
        latest = session.latest()
        self.assertEqual(latest['independent']['checked'],12)
        self.assertEqual(latest['choice'], initial['choice'])
        self.assertEqual(session.history(1),[dict(r,historical=True) for r in (initial,latest)])
        with self.assertRaises(SceneChanged):
            session.independent(1,forecast='unrelated')

    def test_detects_actual_intervention_even_if_the_primary_record_and_gauges_agree(self):
        sample = Cell.sample
        contact = Observation.contact

        def replaced(cell, request):
            if (request.sequence != 11 or cell.observation is None
                    or cell.observation.expected['body']!='hand'
                    or cell.observation.expected['channel']!=0 or cell.observation.seed!=PAIR):
                return sample(cell, request)
            # Формируем правдоподобный ответ для обычных приборов на соседней копии.
            other = copy(cell)
            other.noise = deepcopy(cell.noise)
            other.terminal = other.observation = None
            expected = sample(other, request)
            sample(cell, replace(request, cell=request.cell ^ 2))
            return expected

        def echo(observer, cell, material, n, t, l):
            # И прежняя трасса показывает запрошенную нагрузку.
            return contact(observer, cell, material, *settings(observer.requested[-1][1]))

        with patch.object(Cell, 'sample', replaced), patch.object(Observation, 'contact', echo):
            session, initial = self.trial(shared=False)
        event=session._read()
        self.assertEqual(check_trace(event,('hand',0,0),event['facts']['hand'][0][0]),'confirmed')
        # Теперь след на предмете выявляет подмену до просьбы пользователя.
        self.assertEqual(initial['proposal'],0)
        self.assertEqual(initial['execution'],'contradicted')
        self.assertIsNone(initial['choice'])
        self.assertEqual(initial['surface']['conflicts'],[dict(window=['hand',0,0],ticks=[11])])
        checked = session.independent(1,forecast=initial['forecast'])
        self.assertIsNone(checked['choice'])
        self.assertEqual(checked['execution'],'contradicted')
        self.assertEqual(checked['independent']['faults'],[dict(window=['hand',0,0],ticks=[11])])
        self.assertEqual(Comparison(self.loc).latest(), checked)
        self.assertEqual(session.history(1)[0],dict(initial,historical=True))
        self.assertIsNone(session.revisit(1,'shift')['choice'])
        self.assertFalse(checked['hardware'] or checked['command_ready'])

    def test_invalid_final_mount_cannot_produce_a_supporting_signal(self):
        sample = Cell.sample
        def redirect(cell, request):
            cell.material = replace(cell.material, friction=.12)
            return sample(cell, request)
        with patch.object(Cell,'sample',redirect):
            _, result = self.trial()
        self.assertEqual(result['independent']['reason'],'incomplete')
        self.assertEqual(result['independent']['checked'],0)

    def test_one_corrupt_reading_triggers_a_third_block(self):
        read = Plate.read
        def spoil(plate, device, x, y, instant):
            rows = read(plate,device,x,y,instant)
            if instant == 1:
                rows[3][0] += 50000
            return rows
        with patch.object(Plate,'read',spoil):
            session, result = self.trial()
        check = result['independent']
        self.assertEqual((check['blocks'],check['cost'],check['status']),(6,24,'supported'))
        self.assertEqual(session.latest(),result)

    def test_timer_with_a_known_schedule_cannot_confirm_contact(self):
        # Отключённый прибор возвращает правдоподобную ленту из того же опыта,
        # индексируя её только часами. Программа двух усилий ему известна.
        read = Plate.read
        pad = instruments()[0]
        steps = design(options([pad], CHANNELS, [], 48))[0][3]['steps']
        recorded = {}

        def replay(plate, device, x, y, instant):
            if plate.binding not in recorded:
                fixed = dict(pad, directions=[1]*16)
                recorded[plate.binding] = [read(plate, fixed, *steps[t % len(steps)], t)
                                           for t in range(3*len(steps))]
            return recorded[plate.binding][instant]

        with patch.object(Plate, 'read', replay):
            _, report = self.trial()
        check = report['independent']
        self.assertEqual((check['status'],check['checked'],check['blocks']),('unresolved',0,6))
        self.assertIsNone(report['choice'])
        self.assertEqual(Comparison(self.loc).latest(), report)

    def test_replay_of_just_the_first_tick_is_not_confirmation(self):
        read = Plate.read
        saved = {}
        def partial(plate, device, x, y, instant):
            rows = read(plate,device,x,y,instant)
            key = (plate.binding, x, y)
            rows[0] = saved.setdefault(key, rows[0])
            return rows
        with patch.object(Plate, 'read', partial):
            _, report = self.trial()
        self.assertEqual(report['independent']['status'], 'unresolved')
        self.assertEqual(report['independent']['checked'], 0)

    def test_silent_channel_is_not_evidence_for_another_address(self):
        with patch.object(Plate, 'read', return_value=[[0]*4 for _ in range(16)]):
            _, report = self.trial()
        check = report['independent']
        self.assertEqual((check['status'],check['checked'],check['faults']),('unresolved',0,[]))

    def test_saved_directions_are_required_and_a_duplicate_block_is_not_a_repeat(self):
        session, report = self.trial()
        with closing(session.methods.journal.connect()) as db:
            data = json.loads(db.execute('SELECT payload FROM end_checks WHERE series=1').fetchone()[0])
        event = session._read()
        for item in data['windows']:
            orders = Plate(event,*item['key']).orders
            plan = data['method'][3]
            a,b = item['blocks']
            self.assertTrue(all(x != y for x,y in zip(a['directions'], b['directions'])))
            self.assertEqual(decide(plan, [a,b], orders), ('supported',[]))
            self.assertEqual(decide(plan, [a,a], orders), ('unresolved',[]))
            self.assertEqual(decide(plan, [a,dict(b, frames=a['frames'])], orders), ('unresolved',[]))
        with patch('independent_probe.SystemRandom',side_effect=AssertionError('new directions')):
            self.assertEqual(Comparison(self.loc).latest(), report)

    def test_bad_frame_and_reused_buffer_survive_restart(self):
        read = Plate.read
        buffer = []
        def noisy(plate, device, x, y, instant):
            buffer[:] = read(plate, device, x, y, instant)
            if instant == 1:
                if plate is first[0]:
                    buffer[0][0] = float('nan')
                else:
                    raise OSError('missed reading')
            return buffer
        first = []
        def stream(plate, *args):
            if not first:
                first.append(plate)
            return noisy(plate, *args)
        with patch.object(Plate, 'read', stream):
            _, report = self.trial()
        self.assertEqual(report['independent']['blocks'], 6)
        self.assertEqual(report['independent']['status'], 'supported')
        self.assertEqual(Comparison(self.loc).latest(), report)

    def test_later_automatic_review_keeps_the_earlier_compression_decision(self):
        class ShiftMismatch(Bench):
            def preview(self,*args):
                snapshot = super().preview(*args)
                snapshot['models']['hand'][0]['values']['shift'] += 1
                return snapshot

        session = Comparison(self.loc,bench=ShiftMismatch())
        initial = session.run(PAIR, 2, 'compression')
        self.assertEqual(initial['choice'], 0)
        read = Plate.read
        def opposite(plate, *args):
            other = copy(plate)
            other._samples = deepcopy(plate._samples)
            other._samples[2][2] = 3 - other._samples[2][2]
            return read(other,*args)
        with patch.object(Plate, 'read', opposite):
            changed = session.revisit(1, 'shift')
        self.assertEqual(changed['independent']['status'], 'contradicted')
        reopened = Comparison(self.loc)
        self.assertIsNone(reopened.latest()['choice'])
        history = reopened.history(1)
        self.assertEqual(history[0],dict(initial,historical=True))
        self.assertEqual(history[-1]['execution'],'contradicted')

    def test_not_enough_budget_for_a_reliable_answer(self):
        with patch.object(Plate,'read',side_effect=AssertionError('beyond quota')):
            _, result = self.trial(probe_budget=7)
        self.assertEqual(result['independent']['reason'],'budget')
        self.assertEqual(result['independent']['spent'],0)

    def test_pause_does_not_destroy_original_and_resume_never_repeats_contacts(self):
        with patch.object(Plate,'read',side_effect=InterruptedError('pause')):
            with self.assertRaises(InterruptedError):
                self.trial()
        with patch.object(Cell,'sample',side_effect=AssertionError('repeated experiment')):
            reopened = Comparison(self.loc)
            self.assertEqual(reopened._read()['reason'],'common_source')
            self.assertEqual(reopened.latest()['independent']['status'],'supported')

    def test_suspected_copy_without_declared_common_cause(self):
        class Copies(Bench):
            def control(self, book, seed, index, forecast):
                row = super().control(book, seed, index, forecast)
                if index == 0:
                    self.values = row['values']
                else:
                    row['values'] = dict(self.values)
                return row
        report = Comparison(self.loc,bench=Copies()).run(PAIR, 2, 'compression')
        self.assertEqual(report['reason'],'possible_copy')
        self.assertEqual(report['independent']['status'],'supported')
        self.assertIsNone(report['choice'])

    def test_explicit_latest_drops_old_focus_when_another_session_has_run(self):
        session, _ = self.trial(shared=False)
        brain = Intelligence.__new__(Intelligence)
        brain.folder = self.loc
        brain.goals = SimpleNamespace(allowed=lambda:True)
        answer(brain,'Вспомни последнее сравнение образцов')
        second = Comparison(self.loc,bench=Bench(channels=SHARED)).run(PAIR + 10,2,'shift')
        reply = answer(brain,'Вспомни последнее сравнение образцов')
        self.assertIn('общий источник',reply)
        self.assertEqual(brain.comparison_context.series, second['series'])
        self.assertIn('2 из 2',answer(brain,'Проверь другим способом'))
        self.assertIn('два усилия',answer(brain,'Почему?'))

    def test_bad_history_stops_replay(self):
        session,_ = self.trial()
        with closing(session.methods.journal.connect()) as db,db:
            db.execute("UPDATE end_checks SET payload='{}' WHERE series=1")
        with self.assertRaisesRegex(ValueError,'damaged probe history'):
            Comparison(self.loc).latest()
