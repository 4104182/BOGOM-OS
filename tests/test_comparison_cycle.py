# SPDX-License-Identifier: AGPL-3.0-only
"""Один и тот же виртуальный предмет от прогноза до пересмотра решения."""
from contextlib import closing
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tools"))
from compare_samples import prepare
from comparison_bench import Bench, CHANNELS, subject
from comparison_cycle import Comparison
from inquiry_fixture import ContactCell
from reasoning_memory import BODIES


PAIR = 1_975_010_150


class SwapAfterControl(Bench):
    """Два целых пакета меняются местами уже после проверки отдельных приборов."""
    def verify(self, books, forecast, snapshot, seed, enabled):
        facts, spent, reason = super().verify(books, forecast, snapshot, seed, enabled)
        for rows in facts.values():
            rows.reverse()
        return facts, spent, reason


class ComparisonCycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.original = Path(tmp.name) / "prepared"
        prepare(cls.original)

    def setUp(self):
        self.folder = self.original.parent / self._testMethodName
        shutil.copytree(self.original, self.folder)

    def assert_virtual(self, report):
        self.assertIs(report["command_ready"], False)
        self.assertIs(report["hardware"], False)
        self.assertEqual(report["state"], "not_inferred")
        self.assertCountEqual(report["bodies"], BODIES)
        if report["status"] == "verified":
            self.assertIsNone(report["reason"])
            self.assertEqual(report["choice"], report["observed"])
            self.assertEqual(report["proposal"], report["observed"])
            self.assertIn(report["choice"], range(len(report["objects"])))
        else:
            self.assertEqual(report["status"], "defer")
            self.assertIsNone(report["choice"])
            self.assertTrue(report["reason"])

    def test_same_objects_across_mechanisms_and_reopened_journal(self):
        session = Comparison(self.folder)
        self.assertIsNone(session.latest())
        report = session.run(PAIR, 3, "balanced")
        self.assert_virtual(report)
        self.assertEqual(report["check_cost"], 32 * 3 * len(BODIES))
        self.assertGreater(report["forecast_cost"], 0)
        self.assertEqual(len(report["objects"]), 3)
        for body in report["bodies"]:
            for i, obj in enumerate(report["objects"]):
                cell = ContactCell(body, PAIR + i, "independent")
                self.assertEqual(obj, subject(cell, PAIR + i))
        self.assertEqual(Comparison(self.folder).latest(), report)
        self.assertIsNone(Comparison(self.original).latest())

    def test_permuting_the_scene_reverses_the_verified_choice(self):
        # Обмен до прогноза допустим, если за ним следуют все наблюдения.
        def reverse(body, seed, session):
            return ContactCell(body, seed ^ 1, session)

        left = Comparison(self.folder).run(PAIR, 2, "compression")
        other = self.folder.parent / "other_order"
        shutil.copytree(self.original, other)
        right = Comparison(other, bench=Bench(reverse)).run(PAIR, 2, "compression")
        for r in (left, right):
            self.assert_virtual(r)
            self.assertEqual(r["status"], "verified")
        self.assertEqual([o["geometry"] for o in left["objects"]],
                         [o["geometry"] for o in reversed(right["objects"])])
        self.assertEqual(right["choice"], 1 - left["choice"])

    def test_choice_agrees_with_each_mechanisms_raw_measurements(self):
        readings = {}

        class Capture(Bench):
            def control(self, book, seed, index, forecast):
                point = super().control(book, seed, index, forecast)
                readings[book.body, index, seed - PAIR] = abs(point["values"]["compression"])
                return point

        report = Comparison(self.folder, bench=Capture()).run(PAIR, 2, "compression")
        self.assert_virtual(report)
        self.assertEqual(report["status"], "verified")
        winner = report["choice"]
        for body in BODIES:
            for gauge in (0, 1):
                self.assertLess(readings[body, gauge, winner], readings[body, gauge, 1 - winner])
        for position, limits in enumerate(report["intervals_mm"]):
            values = [value for (_, _, i), value in readings.items() if i == position]
            self.assertEqual(limits, [min(values), max(values)])

    def test_swap_during_measurement_is_rejected(self):
        class Swapped(Bench):
            def control(self, book, seed, index, forecast):
                return super().control(book, seed ^ 1, index, forecast)
        report = Comparison(self.folder, bench=Swapped()).run(PAIR, 2, "compression")
        self.assert_virtual(report)
        self.assertEqual(report["reason"], "binding")
        self.assertIsNone(report["observed"])

    def test_swap_after_measurement_cannot_relabel_the_forecast(self):
        session = Comparison(self.folder, bench=SwapAfterControl())
        with self.assertRaises(ValueError):
            session.run(PAIR, 2, "compression")
        self.assertIsNone(session.latest())

    def test_different_subject_on_one_mechanism(self):
        def substitute(body, seed, session):
            return ContactCell(body, seed + int(body == BODIES[0]), session)
        session = Comparison(self.folder, bench=Bench(substitute))
        with self.assertRaises(ValueError):
            session.run(PAIR, 2, "shift")
        self.assertIsNone(session.latest())

    def test_common_source_missing_channel_and_disagreement(self):
        class Conflict(Bench):
            def control(self, book, seed, index, forecast):
                point = super().control(book, seed, index, forecast)
                if index:
                    point["values"]["compression"] += .25
                return point
        missing = dict(CHANNELS)
        del missing["cameraB"]
        common = dict(CHANNELS, gaugeB=CHANNELS["gaugeA"])
        cases = [(Bench(channels=common), "common_source"),
                 (Bench(channels=missing), "unknown_source"),
                 (Conflict(), "disagreement")]
        for i, (bench, reason) in enumerate(cases):
            with self.subTest(reason=reason):
                report = Comparison(self.folder, bench=bench).run(PAIR + 10*i, 2, "compression")
                self.assert_virtual(report)
                self.assertEqual(report["reason"], reason)
                self.assertEqual(report["response"], "untrusted")
                self.assertIsNone(report["observed"])
                self.assertEqual(report["errors"], [])

    def test_incomplete_or_duplicate_sources_in_one_instrument(self):
        # Паспорт полон, меняется только перечень источников в полученном пакете.
        class BadSources(Bench):
            def control(self, book, seed, index, forecast):
                point = super().control(book, seed, index, forecast)
                if index == 1:
                    point["sources"] = list(self.sources)
                return point

        bench = BadSources()
        session = Comparison(self.folder, bench=bench)
        cases = [("cameraB",), ("cameraB", "cameraB"), ("cameraB", "gaugeB", "gaugeB")]
        for i, sources in enumerate(cases):
            with self.subTest(sources=sources):
                bench.sources = sources
                report = session.run(PAIR + 10*i, 2, "compression")
                self.assert_virtual(report)
                self.assertEqual(report["reason"], "unknown_source")
                self.assertEqual(report["response"], "untrusted")
                self.assertIsNone(report["observed"])
                self.assertEqual(Comparison(self.folder).latest(), report)

    def test_hidden_change_under_load(self):
        def changed(body, seed, session):
            return ContactCell(body, seed, session, regime="surface")
        r = Comparison(self.folder, bench=Bench(changed)).run(PAIR, 2, "compression")
        self.assert_virtual(r)
        self.assertEqual(r["response"], "measured")
        self.assertEqual(r["reason"], "contradiction")
        self.assertTrue(r["errors"])

    def test_incomplete_or_nonfinite_control_does_not_count_as_evidence(self):
        class Incomplete(Bench):
            def control(self, book, seed, index, forecast):
                point = super().control(book, seed, index, forecast)
                if index:
                    if seed == PAIR:
                        del point["values"]["compression"]
                    else:
                        point["values"]["compression"] = float("nan")
                return point

        session = Comparison(self.folder, bench=Incomplete())
        for seed in (PAIR, PAIR + 10):
            with self.subTest(seed=seed):
                report = session.run(seed, 2, "compression")
                self.assert_virtual(report)
                self.assertEqual(report["reason"], "invalid_measurement")
                self.assertEqual(report["response"], "untrusted")
                self.assertEqual(Comparison(self.folder).latest(), report)

    def test_preview_mutation_during_verification(self):
        class Rewrite(Bench):
            def verify(self, books, forecast, snapshot, seed, enabled):
                reply = super().verify(books, forecast, snapshot, seed, enabled)
                snapshot["models"][snapshot["order"][0]][0]["values"]["shift"] += 1
                return reply
        session = Comparison(self.folder, bench=Rewrite())
        with self.assertRaises(ValueError):
            session.run(PAIR, 2, "compression")
        self.assertIsNone(session.latest())

    def test_pause_and_cancellation_during_control(self):
        session = Comparison(self.folder)
        session.skills.horizon.course.change("pause")
        with self.assertRaises(InterruptedError):
            session.run(PAIR, 2, "compression")
        session.skills.horizon.course.change("resume")
        class Pause(Bench):
            def control(self, *args):
                session.enabled = lambda: False
                return super().control(*args)
        session.bench = Pause()
        with self.assertRaises(InterruptedError):
            session.run(PAIR, 2, "compression")
        self.assertIsNone(session.latest())

    def test_revisit_does_not_repeat_or_rewrite_evidence(self):
        class RecordedOnly(Bench):
            def control(self, *args):
                raise AssertionError("unexpected new measurement")
        first = Comparison(self.folder).run(PAIR, 2, "compression")
        session = Comparison(self.folder, bench=RecordedOnly())
        for criterion in ("shift", "balanced", "compression"):
            result = session.revisit(first["series"], criterion)
            self.assert_virtual(result)
            self.assertEqual(result["criterion"], criterion)
            self.assertEqual(result["forecast"], first["forecast"])
            self.assertEqual(result["objects"], first["objects"])
            if criterion == first["criterion"]:
                self.assertEqual(result, first)
            if criterion != "balanced":
                self.assertFalse(result["skill_checked"])
        with self.assertRaises(ValueError):
            session.run(PAIR, 2, "shift")
        self.assertEqual(Comparison(self.folder).latest(), first)

    def test_changed_channel_origin_blocks_reuse(self):
        first = Comparison(self.folder).run(PAIR, 2, "compression")
        changed = Bench(channels=dict(CHANNELS, gaugeB=CHANNELS["gaugeA"]))
        session = Comparison(self.folder, bench=changed)
        with self.assertRaises(ValueError):
            session.revisit(first["series"], "shift")
        self.assertEqual(session.latest(), first)

    def test_dependent_decision_withdrawn_while_history_survives(self):
        session = Comparison(self.folder)
        first = session.run(PAIR, 2, "compression")
        self.assertTrue(session.methods.undo(BODIES[0]))
        reopened = Comparison(self.folder)
        with self.assertRaises(ValueError):
            reopened.revisit(first["series"], "compression")
        with self.assertRaises(ValueError):
            reopened.run(PAIR + 10, 2, "compression")
        self.assertEqual(reopened.revisit(first["series"], "compression", historical=True), first)
        self.assertEqual(reopened.latest(), first)

    def test_source_change_after_forecast_prevents_commit(self):
        session = Comparison(self.folder)
        class Changed(Bench):
            def verify(self, *args):
                result = super().verify(*args)
                session.skills.undo()
                return result
        session.bench = Changed()
        with self.assertRaises(ValueError):
            session.run(PAIR, 2, "balanced")
        self.assertIsNone(session.latest())

    def test_old_payload_damage_invalidates_later_entries(self):
        session = Comparison(self.folder)
        session.run(PAIR, 2, "compression")
        second = session.run(PAIR + 10, 3, "shift")
        self.assertEqual(second["series"], 2)
        with closing(session.methods.journal.connect()) as db, db:
            db.execute("UPDATE comparisons SET payload='{}' WHERE id=1")
        with self.assertRaises(ValueError):
            Comparison(self.folder).latest()

    def _start_dialogue(self):
        from types import SimpleNamespace
        from intelligence import Intelligence
        brain = Intelligence.__new__(Intelligence)
        brain.folder = self.folder
        brain.goals = SimpleNamespace(allowed=lambda: True)
        return brain

    def _compare_three(self):
        talk = self._start_dialogue().comparison_dialogue
        with patch("comparison_dialogue.secrets.randbelow", return_value=1_872_708_020 - 10**9):
            talk("Сравни три образца по сжатию")
        scene = Comparison(self.folder).latest()
        self.assertEqual(scene["criterion"], "compression")
        self.assertEqual(len(scene["objects"]), 3)
        return talk, scene

    def test_dialogue_tracks_object_and_attribute_without_new_measurements(self):
        talk, scene = self._compare_three()
        with patch.object(Bench, "verify", side_effect=AssertionError("unexpected new test")):
            for question, ordinal in (("Какой из них выше?", "первый"),
                                      ("Насколько он сжался?", "первый"),
                                      ("А второй?", "второй"),
                                      ("А у него какая высота?", "второй")):
                with self.subTest(question=question):
                    reply = talk(question)
                    self.assertIsInstance(reply, str)
                    self.assertIn(ordinal, reply.casefold())
                    self.assertIn("мм", reply.casefold())
        self.assertEqual(Comparison(self.folder).latest(), scene)

    def test_dialogue_drops_object_reference_at_topic_change(self):
        talk, scene = self._compare_three()
        with patch.object(Bench, "verify", side_effect=AssertionError("unexpected new test")):
            self.assertIn("первый", talk("Какой из них выше?").casefold())
            self.assertIsNone(talk("Как твои дела?"))
            self.assertIsNone(talk("Насколько он сжался?"))
        self.assertEqual(Comparison(self.folder).latest(), scene)

    def test_dialogue_rejects_reference_after_another_scene_was_recorded(self):
        talk, scene = self._compare_three()
        with patch.object(Bench, "verify", side_effect=AssertionError("unexpected new test")):
            self.assertIn("первый", talk("Какой из них выше?").casefold())
        other = Comparison(self.folder).run(PAIR, 2, "compression")
        self.assertNotEqual(other["series"], scene["series"])
        self.assertEqual(other["status"], "verified")
        with patch.object(Bench, "verify", side_effect=AssertionError("unexpected new test")):
            reply = talk("Насколько он сжался?")
            self.assertIsInstance(reply, str)
            self.assertRegex(reply.casefold(), "другая сцена|изменилась")
            self.assertNotRegex(reply.casefold(), r"\d|мм")
        self.assertEqual(Comparison(self.folder).latest(), other)

    def test_dialogue_reuses_the_scene_and_remembers_only_completed_comparisons(self):
        brain = self._start_dialogue()
        talk = brain.comparison_dialogue
        self.assertIsNone(talk("Почему?"))
        self.assertIn("Что сравнить", talk("Сравни два образца"))
        self.assertIsNone(Comparison(self.folder).latest())
        with patch("comparison_dialogue.secrets.randbelow", return_value=PAIR-10**9):
            self.assertIn("по сжатию", talk("По сжатию"))
        prior = Comparison(self.folder).latest()
        with patch.object(Bench, "verify", side_effect=AssertionError("unexpected new test")):
            self.assertIn("На тех же образцах", talk("А по сдвигу?"))
            self.assertIn("по боковому сдвигу", talk("Почему?"))
            self.assertIn("высота", talk("Какие у них размеры?"))
            self.assertIsNone(talk("Как твои дела?"))
            self.assertIsNone(talk("Почему?"))
            restarted = self._start_dialogue()
            self.assertIn("по сжатию", restarted.comparison_dialogue("Вспомни последнее сравнение образцов"))
            restarted.goals.allowed = lambda: False
            self.assertIn("на паузе", restarted.comparison_dialogue("Сравни три образца по учебному плану"))
        self.assertEqual(prior, Comparison(self.folder).latest())

    def test_ambiguous_leader_keeps_raw_response_but_requires_a_subject(self):
        talk = self._start_dialogue().comparison_dialogue
        with patch("comparison_dialogue.secrets.randbelow", return_value=872706000):
            talk("Сравни три образца по сдвигу")
        state = Comparison(self.folder).latest()
        self.assertEqual(state["reason"], "uncertain")
        self.assertIsNone(state["choice"])
        self.assertEqual(state["intervals_mm"], [])
        self.assertEqual(len(state["measured_ranges_mm"]), 3)
        question = talk("Насколько он сдвинулся?")
        self.assertIn("имеете в виду", question)
        self.assertNotIn("мм", question)
        reply = talk("Второй")
        self.assertIn("Второй образец", reply)
        self.assertIn("сдвиг", reply)
        self.assertIn("мм", reply)
        self.assertIn("не удалось", reply)
        self.assertIn("показаний", talk("Почему?"))
        self.assertEqual(state, Comparison(self.folder).latest())

    def test_context_survives_attribute_switch_but_never_switches_subject_implicitly(self):
        talk, report = self._compare_three()
        for question, dim in (("Ширина второго?", 0), ("А у него какая высота?", 2)):
            answer = talk(question)
            expected = report["objects"][1]["size_mm"][dim]
            self.assertIn(f"{expected:.3f}".replace(".", ","), answer)
        answer = talk("Насколько сжался самый высокий?")
        tall = max(range(3),key=lambda j: report["objects"][j]["size_mm"][2])
        for v in report["measured_ranges_mm"][tall]:
            self.assertIn(f"{v:.3f}".replace(".", ","), answer)
        self.assertEqual(report, Comparison(self.folder).latest())

    def test_other_journal_with_reused_series_number_invalidates_pronoun(self):
        talk, first = self._compare_three()
        target = self.folder.parent / "second-profile"
        shutil.copytree(self.original, target)
        second = Comparison(target).run(PAIR, 2, "compression")
        self.assertEqual(first["series"], second["series"])
        self.assertNotEqual(first["forecast"], second["forecast"])
        brain = self._start_dialogue()
        brain.comparison_dialogue("Вспомни последнее сравнение образцов")
        brain.folder = target
        self.assertIn("изменилась", brain.comparison_dialogue("А второй?"))
        self.assertIsNone(brain.comparison_dialogue("Его размеры?"))

    def test_same_size_or_absent_object_requires_clarification(self):
        from comparison_dialogue import resolve
        objs = [{"id":"a","size_mm":[2.,3.,1.0001]},
                {"id":"b","size_mm":[4.,1.,1.0002]}]
        self.assertIsNone(resolve(objs, "tallest"))
        self.assertIsNone(resolve(objs, "third"))
        self.assertIsNone(resolve(objs, "it", "absent"))
        self.assertEqual(resolve(objs, "widest"), 1)
        self.assertEqual(resolve(objs[::-1], "it", "b"), 0)
