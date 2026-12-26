# SPDX-License-Identifier: AGPL-3.0-only
"""Проверяем локальный протокол без графики и без установленного приложения."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / path) for path in (
    'BOGOM-CORE/v2', 'BOGOM-INTELLIGENCE/gpu/text3d', 'BOGOM-MOTION')]
from desktop_presence import DesktopSession
import solids
import text3d


class DesktopForms(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.session = DesktopSession(memory=Path(tmp.name) / 'test.db')
        self.d = self.session.dialogue
        self.d.storage = Path(tmp.name) / 'shapes'
        self.seq = 0
        self.now = 0

    def step(self, command=None, **data):
        self.seq += 1
        request = dict(sequence=self.seq, screens={})
        if command:
            request['turn'] = dict(id=self.seq, text=command, **data)
        return self.session.present(request, now=self.now)

    def generate(self, command, **data):
        reply = self.step(command)['reply']
        self.assertIn('program', reply)
        self.step(command, ready=reply['id'], **data)
        self.assertEqual(self.d.cloud, reply['id'])
        return reply

    def test_preview_clock_and_body_restoration(self):
        self.step('Стань птицей')
        request = self.step('Покажи робопса')['reply']
        self.now = 30
        self.assertEqual(self.step()['scene']['form'], 'bird')
        self.step('Покажи робопса', ready=request['id'])
        self.now = 41.9
        self.assertTrue(self.step()['scene']['preview'])
        self.now = 42
        self.assertEqual(self.step()['scene']['form'], 'bird')
        self.assertFalse(self.d.preview)

    def test_preview_does_not_replace_motor_or_home(self):
        rig = [[-1, 0, 12], [0, 4, 83]]
        home = self.generate('Стань робопсом', joints=rig)
        self.assertIsNotNone(self.session.motor.body)
        for name in ('роборуку', 'робопса', 'голову робота', 'манипулятор'):
            self.now += 1
            temp = self.generate('Покажи '+name, joints=rig)
            self.assertEqual(temp['retainCloud'], home['id'])
            self.assertIsNone(self.session.motor.body)
        self.step('Спрячь')
        self.assertEqual(self.d.program, home['program'])
        self.assertEqual(self.session.motor.cloud, home['id'])
        self.assertIsNotNone(self.session.motor.body)

    def test_commit_and_followup(self):
        self.step('Покажи птицу')
        self.generate('А теперь робопса')
        self.assertTrue(self.d.preview)
        self.assertEqual(self.d.behavior, 'walk')
        self.step('Останься')
        self.now = 60
        self.assertFalse(self.step()['scene']['preview'])
        self.assertEqual(self.d.form, 'generated')
        self.generate('Стань роботизированной рукой')
        self.assertEqual(self.d.behavior, 'still')
        self.assertEqual(self.step('Вернись')['scene']['form'], 'self')

    def test_edit_and_undo_only_after_acknowledgement(self):
        original = self.generate('Стань роботом')['program']
        changed = self.generate('Сделай его шире')['program']
        self.assertNotEqual(changed, original)
        self.generate('Добавь два крыла')
        self.assertGreater(len(json.loads(self.d.program)['parts']), len(json.loads(changed)['parts']))
        self.step('Отмени последнее изменение')
        self.step('Отмени последнее изменение', ready=-1)
        self.assertEqual(len(self.d.history), 2)
        self.generate('Отмени последнее изменение')
        self.assertEqual(self.d.program, changed)
        self.generate('Верни как было')
        self.assertEqual(self.d.program, original)
        self.assertFalse(self.d.history)

    def test_open_vessel_and_robot_assemblies(self):
        for prompt in ('робопса с двумя крыльями', 'роботизированную руку', 'голову робота',
                       'сосуд с широким дном, узкой талией и широким горлом'):
            with self.subTest(prompt=prompt):
                parts = text3d.assemble(prompt)
                vertices, triangles = solids.build(parts)
                self.assertTrue(vertices and triangles)
                self.assertLess(max(max(t) for t in triangles),len(vertices))
        self.assertTrue(parts[0][0].startswith('open/'))
        with self.assertRaises(ValueError):
            text3d.assemble('сосуд с широким дном и узким дном')
