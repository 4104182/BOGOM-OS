# SPDX-License-Identifier: AGPL-3.0-only
"""Подлинная команда в виртуальной ячейке и её имитация готовым пакетом."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "BOGOM-INTELLIGENCE"))
from comparison_bench import Bench, subject
from contact_transfer import BODIES
from execution_trace import verify_record
from experiment_fixture import Cell
from experiment_memory import encode
from inquiry_fixture import ContactCell
from physical_concepts import Concepts
from plan_evidence import digest


SEED = 1_872_708_020
FORECAST = digest("virtual comparison")


def book(body):
    return SimpleNamespace(body=body, key=digest(body), model=Concepts())


def control(factory=ContactCell, *, body="hand", channel=0, seed=SEED):
    return Bench(factory).control(book(body), seed, channel, FORECAST)


class ExecutionTrace(unittest.TestCase):
    def test_virtual_contact_survives_json_roundtrip(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "comparison.json"
            for body in BODIES:
                for channel in (0, 1):
                    with self.subTest(body=body, channel=channel):
                        record = control(body=body, channel=channel)
                        self.assertEqual(verify_record(record), "confirmed")
                        self.assertLess(len(encode(record).encode()), 5 * 1024)
                        path.write_text(encode(record), encoding="utf-8")
                        raw = path.read_text(encoding="utf-8")
                        self.assertEqual(verify_record(json.loads(raw)), "confirmed")
                        for private in ("stiffness", "friction", "compliance", "curvature"):
                            self.assertNotIn(private, raw)
                        trace = record["execution"]
                        self.assertEqual(len(trace["applied"]), 16)
                        self.assertEqual([row[0] for row in trace["requested"]], list(range(1, 17)))
                        self.assertEqual(trace["actual"]["body"], body)
                        self.assertEqual(trace["actual"]["channel"], channel)
                        self.assertEqual(trace["actual"]["instance"], record["subject"]["instance"])

    def test_same_appearance_different_material(self):
        a = ContactCell("hand", SEED, "a")
        b = ContactCell("hand", SEED, "b", material=replace(a.material, friction=.19))
        first, second = subject(a, SEED), subject(b, SEED)
        self.assertEqual(first["geometry"], second["geometry"])
        self.assertNotEqual(first["instance"], second["instance"])

    def test_permutation_before_forecast_is_allowed(self):
        def reverse(body, seed, session):
            return ContactCell(body, seed ^ 1, session)
        report = control(reverse)
        self.assertEqual(report["subject"], subject(reverse("hand", SEED, "preview"), SEED))
        self.assertEqual(verify_record(report), "confirmed")

    def test_perfect_recording_cannot_replace_the_contact(self):
        tape = []

        class Capture(ContactCell):
            def read(self, message):
                reply = super().read(message)
                tape.append(deepcopy(reply))
                return reply

        class Replay(ContactCell):
            def read(self, message):
                return deepcopy(tape[message["request"]["sequence"] - 1])

        class WrongCommand(Replay):
            def read(self, message):
                q = deepcopy(message)
                q["request"]["cell"] ^= 2
                ContactCell.read(self, q)
                return super().read(message)

        honest = control(Capture)
        self.assertEqual(verify_record(honest), "confirmed")
        for factory, status in ((Replay, "missing"), (WrongCommand, "contradicted")):
            with self.subTest(factory=factory):
                record = control(factory)
                for k in ("values", "subject", "sources", "body", "forecast", "channel"):
                    self.assertEqual(record[k], honest[k])
                self.assertEqual(record["execution"]["requested"], honest["execution"]["requested"])
                self.assertNotEqual(record["execution"]["applied"], honest["execution"]["applied"])
                self.assertEqual(verify_record(record), status)
                # Приборы согласны даже тогда, когда оснований подтвердить действие нет.
                self.assertIsNone(Bench().check(book("hand"), honest["subject"],
                                                [record, control(channel=1)], FORECAST))

    def test_new_insert_after_dispatch_is_not_the_forecast_object(self):
        class Substitute(ContactCell):
            def read(self, message):
                if message["request"]["sequence"] == 1:
                    self.material = replace(self.material, friction=.21)
                return super().read(message)
        record = control(Substitute)
        trace = record["execution"]
        self.assertEqual(trace["expected"]["geometry"], trace["actual"]["geometry"])
        self.assertNotEqual(trace["expected"]["instance"], trace["actual"]["instance"])
        self.assertEqual(verify_record(record), "contradicted")

    def test_correct_gripper_packet_does_not_prove_the_cell_executed_the_request(self):
        sample = Cell.sample
        tape = []

        def capture(cell, request):
            reading = sample(cell, request)
            tape.append(reading)
            return reading

        def silently_redirect(cell, request):
            sample(cell, replace(request, cell=request.cell ^ 2))
            return tape[request.sequence - 1]

        with patch.object(Cell, "sample", capture):
            original = control()
        with patch.object(Cell, "sample", silently_redirect):
            changed = control()
        self.assertEqual(original["values"], changed["values"])
        self.assertIsNone(changed["execution"]["failure"])
        self.assertEqual(original["execution"]["requested"], changed["execution"]["requested"])
        self.assertNotEqual(original["execution"]["applied"], changed["execution"]["applied"])
        self.assertEqual(verify_record(changed), "contradicted")

    def test_switch_during_strong_contact_is_detected(self):
        def change(body, seed, session):
            return ContactCell(body, seed, session, regime="third")
        self.assertEqual(verify_record(control(change)), "contradicted")

    def test_foreign_or_broken_record_is_not_evidence(self):
        original = control()
        for other in (control(body="tendon"), control(channel=1), control(seed=SEED + 1)):
            other["execution"] = original["execution"]
            self.assertEqual(verify_record(other), "contradicted")
        legacy = dict(original)
        del legacy["execution"]
        self.assertEqual(verify_record(legacy), "missing")
        for value in (None, {}, "confirmed", False, float("nan"), [1, 2]):
            self.assertNotEqual(verify_record(dict(original, execution=value)), "confirmed")
        for key in original["execution"]:
            broken = deepcopy(original)
            del broken["execution"][key]
            self.assertNotEqual(verify_record(broken), "confirmed")
        for key in ("requested", "applied"):
            broken = deepcopy(original)
            broken["execution"][key].reverse()
            self.assertEqual(verify_record(broken), "contradicted")
