# SPDX-License-Identifier: AGPL-3.0-only
"""Связи между словами, геометрией и проверяемыми источниками опыта."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / path) for path in (
    'BOGOM-CORE/v2', 'BOGOM-INTELLIGENCE', 'BOGOM-INTELLIGENCE/gpu/text3d', 'BOGOM-MOTION')]
from desktop_dialogue import Dialogue
from semantic_dialogue import Conversation, MISSING, UNVERIFIED
from semantic_memory import Meanings
import semantic_grounding as ground
from world_fixture import WorldCell
from world_memory import Worlds


class Semantics(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.store = Meanings(self.folder)
        self.restart()

    def restart(self):
        self.chat = Conversation(self.folder)
        self.d = Dialogue()
        self.d.storage = self.folder/'shapes'
        self.d.intelligence = SimpleNamespace(semantics=self.chat)
        self.seq = 0

    def ask(self, text, **kw):
        self.seq += 1
        return self.chat.handle(self.d, dict(id=self.seq, text=text, **kw))

    def show(self, text):
        reply = self.ask(text)
        self.assertIn('program', reply)
        self.ask(text, ready=reply['id'])
        self.assertEqual(self.d.program, reply['program'])
        return self.d.program

    def test_word_before_perception_and_later_correction(self):
        self.ask('Запомни слово Лиро — посланник с неба')
        self.assertIn('посланник', self.ask('Что значит Лиро?')['answer'])
        self.assertNotIn('generate', self.ask('Покажи Лиро из памяти'))
        self.restart()
        shape = self.show('Стань роботом с крыльями')
        self.assertIn('Связал', self.ask('Назови это Лиро')['answer'])
        self.restart()
        self.assertEqual(self.show('Покажи по описанию посланник с неба'), shape)
        self.ask('Исправь значение слова Лиро — проводник')
        self.assertIn('проводник', self.ask('Что ты помнишь о Лиро?')['answer'])
        self.assertNotIn('посланник', self.ask('Вспомни Лиро')['answer'])
        self.assertNotIn('generate', self.ask('Покажи по описанию посланник с неба'))
        self.assertEqual(self.show('Покажи по описанию проводник'), shape)

    def test_many_unlabelled_copies_do_not_evict_names(self):
        self.show('Покажи робота')
        self.ask('Назови это Рин')
        for _ in range(8):
            self.restart()
            self.show('Покажи робота')
        self.assertIn('Рин', self.ask('Как мы называли эту форму?')['answer'])

    def test_paired_sources_cannot_be_truncated(self):
        from plan_evidence import aligned
        self.assertEqual(list(aligned([0, None], iter((1, 2)))), [(0, 1), (None, 2)])
        for lengths in ((0, 1), (1, 0), (1, 2, 1), (3, 3, 4)):
            with self.assertRaises(ValueError):
                list(aligned(*(range(n) for n in lengths)))

    def test_only_confirmed_ready_creates_experience(self):
        p = self.ask('Покажи робота')
        self.assertIn('program', p)
        self.assertFalse(self.store.path.exists())
        self.ask('Покажи робота', ready=False)
        self.ask('Покажи робота', ready=201)
        self.assertFalse(self.store.path.exists())
        self.ask('Покажи робота', ready=p['id'])
        saved = self.chat.focus
        self.assertTrue(saved)
        self.chat.handle(self.d, dict(id=self.seq, text='Повтор', ready=p['id']))
        self.assertEqual(self.chat.focus, saved)
        self.assertEqual(len(self.store.find(self.d.subject, 'origin')), 1)
        p = self.ask('Покажи кота')
        self.assertEqual(self.ask('Назови это Зета')['answer'], MISSING)
        self.ask('Покажи кота', ready=p['id'])
        self.assertFalse(self.store.find('Зета'))

    def test_free_label_report_recall_and_search_by_description(self):
        program = self.show('Стань роботом с крыльями')
        self.ask('Назови это Ирис 9')
        self.ask('Запомни, что Ирис 9 — подарок другу')
        self.restart()
        self.assertIn('подарок другу', self.ask('Вспомни Ирис 9')['answer'])
        self.assertIn('сетк', self.ask('Откуда ты это знаешь?')['answer'])
        self.assertEqual(self.show('Покажи по описанию подарок другу'), program)
        self.assertIn('по памяти — 1', self.ask('Что мы с ним делали?')['answer'])
        self.assertEqual(self.show('Превратись в Ирис 9'), program)
        self.assertIn('по памяти — 2', self.ask('Что мы делали с Ирис 9?')['answer'])
        self.assertFalse(Meanings(self.folder/'other').find('ирис 9'))

    def test_no_actions_from_notes_or_questions(self):
        self.show('Стань роботом')
        self.ask('Назови это Ирис?')
        self.ask('«Назови это Ирис»')
        self.assertFalse(self.store.find('ирис'))
        self.show('Покажи робота')
        self.ask('Назови это Рин')
        self.ask('Запомни про Рин, что Покажи кота')
        for q in ('Вспомни Рин', '«Покажи Рин»', 'Не показывай Рин', 'Покажи Рин?'):
            self.assertNotIn('generate', self.ask(q))
        self.assertEqual(len(self.store.find('Рин')[0].active('view')), 0)

    def test_same_mesh_two_objects_two_profiles_and_ambiguity(self):
        self.show('Покажи робота')
        self.ask('Назови это Вега')
        self.ask('Запомни про Вега, что это пробный экземпляр')
        old = self.chat.focus
        self.restart()
        self.show('Покажи робота')
        self.assertNotEqual(old, self.chat.focus)
        self.assertIn('Вега', self.ask('Ты уже видел такую форму?')['answer'])
        self.assertNotIn('пробный', self.ask('Что ты помнишь о ней?')['answer'])
        self.ask('Назови это Вега')
        self.assertIn('несколько', self.ask('Вспомни Вега')['answer'])
        self.assertIn('пробный', self.ask('второй')['answer'])
        self.assertNotIn('generate', self.ask('Покажи Вега'))
        self.assertIn('program', self.ask('первый'))

    def test_edit_preserves_earlier_version(self):
        self.show('Стань роботом')
        self.ask('Назови это Арго')
        base = self.chat.focus
        self.show('Добавь два крыла')
        self.assertEqual(self.store.get(self.chat.focus).origin['parent'], base)
        self.assertIn('Арго', self.ask('Что ты помнишь об этом?')['answer'])

    def test_no_revision_by_another_object_and_no_stale_search_hit(self):
        self.show('Стань роботом')
        self.ask('Назови это Рэй')
        self.ask('Запомни про Рэй, что старая деталь')
        item = self.store.get(self.chat.focus)
        old = item.active('note')[0].number
        self.show('Покажи робота')
        with self.assertRaises(ValueError):
            self.store.add(self.chat.focus, 'note', dict(text='новая'), replaces=old)
        self.ask('Исправь запись про Рэй — новая деталь')
        self.restart()
        self.assertFalse(self.store.find('старая', 'note'))
        self.assertIn('старая', self.ask('История изменений Рэй')['answer'])
        self.assertNotIn('старая', self.ask('Вспомни Рэй')['answer'])
        with self.assertRaises(ValueError):
            self.store.add(item.identity, 'withdraw', {}, replaces=old)

    def test_projection_change_and_corruption_withhold_display(self):
        self.show('Стань роботом')
        self.ask('Назови это Рэй')
        with patch('solids.mesh', return_value=([(0,0,0),(1,1,1)], [])):
            self.assertEqual(self.ask('Покажи Рэй')['answer'], UNVERIFIED)
        with closing(sqlite3.connect(self.store.path)) as db, db:
            db.execute("UPDATE meanings SET payload='{}' WHERE kind='origin'")
        self.assertEqual(self.ask('Вспомни Рэй')['answer'], UNVERIFIED)
        self.assertEqual(self.ask('Покажи Рэй')['answer'], UNVERIFIED)

    def test_source_idempotent_and_conflict_is_rejected(self):
        src = dict(kind='display', attempt='trial')
        identifier = self.store.remember(src, 'снимок')
        self.assertEqual(self.store.remember(src, 'снимок'), identifier)
        with self.assertRaises(ValueError):
            self.store.remember(src, 'другой снимок')
        self.assertEqual(len(self.store.get(identifier).events), 1)

    def test_world_recall_is_pinned_to_record_even_after_newer_events(self):
        world = Worlds(self.folder)
        first = None
        for n in range(6):
            cell = WorldCell('parallel', 'trial'+str(n), 444, noise=n)
            saved = world.study(cell.scope, cell.sample)
            if not n:
                first = saved
        self.assertEqual(world.recall('trial0'), first)
        self.assertEqual(world.latest(), saved)
        self.assertIsNone(world.recall('absent'))
        identity = self.store.remember(ground.world_source(first), 'опыт движения')
        self.store.add(identity, 'name', dict(text='Орион'))
        self.assertIn('виртуальном стенде', self.ask('Вспомни Орион')['answer'])
        self.assertNotIn('generate', self.ask('Покажи Орион'))
        with closing(world.connect()) as db, db:
            db.execute("UPDATE runs SET record='{}' WHERE session='trial0'")
        self.assertEqual(self.ask('Вспомни Орион')['answer'], UNVERIFIED)
