# SPDX-License-Identifier: AGPL-3.0-only
"""Решение на момент пробы и пересмотр на основании более поздних фактов."""
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tools"))
from compare_samples import prepare
from comparison_bench import Bench
from comparison_cycle import Comparison, SceneChanged, SCHEMA
from experiment_memory import encode
from plan_evidence import digest

SEED = 1_975_010_150


class Inbox:
    """Синтетический архив. Возвращает первичные замеры, а не решение."""
    def __init__(self):
        self.windows = []
        self.packet = None

    def __call__(self, address):
        self.windows.append(address)
        if self.packet and address['channel'] == 0 and address['position'] == 0 and address['body'] == 'hand':
            return self.packet


class Revision(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.trained = Path(temp.name) / "prepared"
        prepare(cls.trained)

    def setUp(self):
        self.loc = self.trained.parent / self._testMethodName
        shutil.copytree(self.trained, self.loc)
        self.inbox = Inbox()
        self.session = Comparison(self.loc, witnesses={'observer': self.inbox})

    def raw(self, n=1):
        with closing(self.session.methods.journal.connect()) as db:
            return db.execute('SELECT payload, checksum FROM comparisons WHERE id=?', (n,)).fetchone()

    def begin(self):
        initial = self.session.run(SEED, 2, 'compression')
        self.assertEqual(initial['execution'], 'confirmed')
        self.assertEqual(initial['contacts_verified'], 192)
        self.assertEqual(initial['choice'], 0)
        self.assertEqual(len(self.inbox.windows), 12)
        event = json.loads(self.raw()[0])
        entry = event['facts']['hand'][0][0]
        scope = next(a for a in self.inbox.windows if
                     a['body'] == 'hand' and a['position'] == 0 and a['channel'] == 0)
        tape = [[t, entry['subject']['instance'], n, s, l]
                for t, n, s, l, _ in entry['execution']['applied']]
        self.agree = dict(scope=scope, readings=tape)
        self.disagree = deepcopy(self.agree)
        self.disagree['readings'][-1][1] = initial['objects'][1]['instance']
        return initial

    def assert_revoked(self, report):
        self.assertEqual(report['status'], 'defer')
        self.assertEqual(report['reason'], 'execution_contradicted')
        self.assertEqual(report['execution_by_channel']['hand'][0][0], 'contradicted')
        self.assertEqual(report['contacts_verified'], 0 if report['unread'] else 176)
        self.assertEqual(report['physical_binding'], 'unverified')
        self.assertEqual(report['disputed'], [['hand', 0, 0]])
        self.assertIsNone(report['choice'])
        self.assertIsNone(report['observed'])
        self.assertFalse(report['command_ready'] or report['hardware'])
        self.assertFalse(report['intervals_mm'] or report['measured_ranges_mm'])

    def test_linked_sample_uses_latest_review_and_keeps_unrelated_facts(self):
        sys.path.insert(0, str(root/'BOGOM-INTELLIGENCE/gpu/text3d'))
        self.addCleanup(sys.path.remove, sys.path[0])
        from semantic_memory import Meanings
        from semantic_grounding import sample, measure
        original = self.begin()
        store = Meanings(self.loc)
        address = sample(store, original, original['objects'][0])
        store.add(address, 'name', dict(text='Образец Р'))
        view = self.session.revisit(1, 'shift', forecast=original['forecast'])
        for _ in range(2):
            self.assertEqual(address, sample(store, view, view['objects'][0]))
        item = store.get(address)
        self.assertEqual(len(item.active('measurement')), 2)
        text = measure(self.loc, item)
        self.assertIn('Сжатие', text)
        self.assertIn('Боковой сдвиг', text)
        preserved = self.raw()
        self.inbox.packet = self.disagree
        self.assert_revoked(self.session.latest())
        (saved,) = Meanings(self.loc).find('Образец Р')
        checked = measure(self.loc, saved)
        self.assertIn('отозвано', checked)
        self.assertIn('высота', checked)
        self.assertNotIn('Сжатие', checked)
        self.assertNotIn('Боковой сдвиг', checked)
        self.assertEqual(self.raw(), preserved)

    def test_partial_conflict_retracts_dependent_answers_only_and_preserves_input(self):
        first = self.begin()
        raw = self.raw()
        self.inbox.packet = self.disagree
        revised = self.session.latest()
        self.assert_revoked(revised)
        self.assertEqual(self.session.latest(), revised)
        self.assertEqual(Comparison(self.loc).latest(), revised)
        for criterion in ('compression', 'shift', 'balanced', 'planned'):
            self.assert_revoked(self.session.revisit(1, criterion, historical=True))
            self.assert_revoked(self.session.revisit(1, criterion))
        self.inbox.packet = self.agree
        self.assert_revoked(self.session.review(1))
        saved = Comparison(self.loc).history(1)
        self.assertEqual([r['revision'] for r in saved], [0, 1, 2])
        self.assertEqual(saved[0], dict(first, historical=True))
        self.assert_revoked(saved[-1])
        self.assertEqual(self.raw(), raw)
        self.assertEqual(first['objects'], revised['objects'])
        self.assertEqual(first['proposal'], revised['proposal'])
        # Адаптер намеренно отдаёт пакет первого опыта при запросе второго.
        # Непроверенным остаётся одно окно из 18, остальные 17 по 16 контактов.
        stale = self.session.run(SEED + 10, 3, 'shift')
        self.assertEqual(stale['execution'], 'missing')
        self.assertEqual(stale['unread'], [['observer', ['hand', 0, 0]]])
        self.assertEqual(stale['contacts_verified'], 17 * 16)
        self.assertEqual(Comparison(self.loc).latest(), stale)
        self.inbox.packet = None
        next_trial = self.session.run(SEED + 20, 3, 'shift')
        self.assertEqual(next_trial['execution'], 'confirmed')
        self.assertEqual(next_trial['contacts_verified'], 288)
        self.assert_revoked(self.session.review(1))
        self.assertEqual(self.session.review(2), stale)
        self.assertEqual(Comparison(self.loc).latest(), next_trial)

    def test_successful_late_reading_does_not_authorize_hardware_or_count_twice(self):
        first = self.begin()
        self.inbox.packet = self.agree
        for _ in range(3):
            self.assertEqual(self.session.review(1), dict(first, revision=1))
        self.inbox.packet = deepcopy(self.agree)
        self.inbox.packet['readings'][7][3] += .005
        self.assert_revoked(self.session.latest())
        self.assertEqual(len(Comparison(self.loc).history(1)), 3)

    def test_wrong_window_is_not_an_observation_and_pending_survives_restart(self):
        first = self.begin()
        for field in self.agree['scope']:
            with self.subTest(field=field):
                self.inbox.packet = deepcopy(self.disagree)
                self.inbox.packet['scope'][field] = 'foreign'
                report = self.session.latest()
                self.assertEqual(report['execution'], 'missing')
                self.assertIsNone(report['choice'])
                self.assertTrue(report['unread'])
                self.assertEqual(Comparison(self.loc).latest(), report)
                self.assertEqual(report['revision'], 1)
        for bad in (True, {'executed': True}, {'scope': self.agree['scope'], 'readings': []}):
            self.inbox.packet = bad
            self.assertIsNone(self.session.latest()['choice'])
        self.assertEqual(len(self.session.history(1)), 2)
        self.inbox.packet = self.agree
        self.assertEqual(self.session.latest(), dict(first, revision=2))
        self.assertEqual(Comparison(self.loc).latest(), dict(first, revision=2))

    def test_lost_adapter_response_cannot_discard_prior_contradiction(self):
        self.begin()
        bad = deepcopy(self.disagree)
        def fail_second(request):
            if request == bad['scope']:
                return bad
            raise OSError('simulated outage')
        reopened = Comparison(self.loc, witnesses={'observer': fail_second})
        report = reopened.latest()
        self.assertEqual(len(report['unread']), 11)
        self.assert_revoked(report)
        self.assert_revoked(Comparison(self.loc).latest())

    def test_only_predeclared_sources_can_contribute(self):
        first = self.begin()
        self.inbox.packet = self.disagree
        for same in ('loadA', 'cameraB', 'drive', 'cell'):
            with self.assertRaises(ValueError):
                Comparison(self.loc, witnesses={same: self.inbox})
        with self.assertRaises(ValueError):
            Comparison(self.loc, witnesses={'left': self.inbox, 'right': self.inbox})
        self.assertEqual(Comparison(self.loc, witnesses={'new': self.inbox}).latest(), first)

    def test_identical_seed_in_other_profile_or_retry_is_a_different_execution(self):
        first = self.begin()
        self.inbox.packet = self.disagree
        self.assert_revoked(self.session.latest())
        new_loc = self.loc.parent / 'other'
        shutil.copytree(self.trained, new_loc)
        other = Comparison(new_loc, witnesses={'observer': self.inbox}).run(SEED, 2, 'compression')
        self.assertNotEqual(first['forecast'], other['forecast'])
        self.assertEqual(other['execution'], 'missing')
        self.assertEqual(other['revision'], 1)
        self.assertEqual(Comparison(new_loc).latest(), other)
        self.inbox.packet = None
        new = self.session.retest(1, forecast=first['forecast'])
        self.assertEqual(new['retry_of'], 1)
        self.assertEqual(new['choice'], first['choice'])
        self.assertEqual(new['objects'], first['objects'])
        self.assertNotEqual(new['forecast'], first['forecast'])
        self.assertNotEqual(self.inbox.windows[-12]['session'], self.inbox.windows[0]['session'])
        self.assertEqual(Comparison(self.loc).latest(), new)
        self.assert_revoked(Comparison(self.loc).review(1))
        with self.assertRaises(SceneChanged):
            self.session.retest(1, forecast=first['forecast'])
        with self.assertRaises(ValueError):
            self.session.run(SEED, 2, 'compression')

    def test_no_stale_result_if_another_trial_commits_during_review(self):
        initial = self.begin()
        def move(address):
            if address == self.agree['scope']:
                Comparison(self.loc).run(SEED + 20, 2, 'shift')
                return self.disagree
        reopened = Comparison(self.loc, witnesses={'observer': move})
        with self.assertRaises(SceneChanged):
            reopened.revisit(1, 'shift', forecast=initial['forecast'])
        self.assert_revoked(Comparison(self.loc).review(1))
        self.assertEqual(reopened.latest()['series'], 2)

    def test_old_journal_keeps_its_choice_only_in_archive(self):
        first = self.begin()
        event = json.loads(self.raw()[0])
        event['schema'] = SCHEMA
        for key in ('episode', 'retry_of', 'witnesses'):
            del event[key]
        for obj in event['preview']['objects']:
            del obj['instance']
        event['forecast'] = Comparison._freeze(event)
        for group in event['facts'].values():
            for pair in group:
                for r in pair:
                    del r['execution'], r['subject']['instance']
                    r['forecast'] = event['forecast']
        raw = encode(event)
        key = digest([1, SCHEMA, SEED, raw])
        with closing(self.session.methods.journal.connect()) as db, db:
            db.execute('DROP TABLE contact_heads')
            db.execute('DROP TABLE contact_reviews')
            db.execute('UPDATE comparisons SET payload=?,checksum=?', (raw,key))
        session = Comparison(self.loc)
        self.assertEqual(session.latest()['execution'], 'missing')
        self.assertIsNone(session.latest()['choice'])
        self.assertEqual(session.history(1)[0]['legacy_choice'], first['choice'])
        session.retest(1, forecast=event['forecast'])
        self.assertEqual(self.raw(), (raw, key))
        self.assertEqual(session.latest()['execution'], 'confirmed')

    def test_lost_tail_does_not_reactivate_withdrawn_evidence(self):
        self.begin()
        self.inbox.packet = self.disagree
        self.assert_revoked(self.session.latest())
        with closing(self.session.methods.journal.connect()) as db, db:
            db.execute('DELETE FROM contact_reviews')
        with self.assertRaisesRegex(ValueError, 'incomplete execution history'):
            Comparison(self.loc).latest()

    def test_valid_measurement_without_observer_is_not_a_proof(self):
        class Missing(Bench):
            def control(self, *args):
                record = super().control(*args)
                record.pop('execution')
                return record
        report = Comparison(self.loc, bench=Missing()).run(SEED, 2, 'compression')
        self.assertEqual(report['execution'], 'missing')
        self.assertEqual(report['proposal'], 0)
        self.assertIsNone(report['choice'])
        self.assertEqual(Comparison(self.loc).latest(), report)
