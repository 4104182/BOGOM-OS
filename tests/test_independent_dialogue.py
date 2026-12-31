# SPDX-License-Identifier: AGPL-3.0-only
"""Независимая сверка виртуальной записи через диалог без повтора опыта."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'BOGOM-INTELLIGENCE'))
from comparison_dialogue import FILE, answer, focus
from comparison_cycle import SceneChanged


class IndependentDialogue(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        folder = Path(work.name)
        (folder / FILE).touch()
        self.check = dict(status='supported', reason=None, checked=2, total=2, cost=7,
                          methods=[dict(steps=[[1, 0], [1, 1], [0, 1]], weights=[1, -2, 1])],
                          scope='snapshot')
        self.record = dict(series=13, forecast='bound-scene', criterion='compression',
                           objects=[dict(id='A', size_mm=[1, 2, 3]), dict(id='B', size_mm=[4, 5, 6])],
                           execution='confirmed', revision=0, choice=0, reason=None,
                           independent=self.check)
        self.session = Mock()
        self.session.run.side_effect = self.session.retest.side_effect = AssertionError('Новая проба')
        self.session.independent.return_value = self.session.revisit.return_value = self.record
        self.brain = SimpleNamespace(folder=folder, goals=SimpleNamespace(allowed=lambda: True),
                                     comparisons=Mock(return_value=self.session))
        self.begin()

    def begin(self):
        self.brain.comparison_context = focus(self.record, 0, 'compression', by_choice=True)

    def say(self, text):
        return answer(self.brain, text)

    def test_capability_is_not_a_command(self):
        for text in ('Как ещё ты можешь проверить?', 'А как ты ещё можешь это проверить?',
                     'Как ещё можно проверить действие?'):
            reply = self.say(text)
            self.assertIn('Могу', reply)
            self.assertIn('виртуальной копии', reply)
            self.assertNotIn('2 из 2', reply)
        self.brain.comparisons.assert_not_called()
        self.assertIn('согласуется', self.say('Проверь другим способом'))
        self.session.independent.assert_called_once_with(13, forecast='bound-scene')

    def test_scope_and_method_survive_followups_without_rerunning(self):
        text = self.say('BOGOM, проверь действие независимым способом')
        self.assertIn('виртуальной копии', text)
        self.assertIn('2 из 2', text)
        self.assertIn('только к этой виртуальной пробе', text)
        self.assertNotIn('Меньше сжался', text)
        for question in ('Почему?', 'Как проверил?', 'Как ты это проверил?'):
            text = self.say(question)
            self.assertIn('согласуется', text)
            self.assertIn('два усилия', text)
            self.assertIn('попарно', text)
            self.assertIn('фона', text)
            self.assertIn('место контакта', text)
            self.assertIn('нагруз', text)
            self.assertIn('7', text)
            self.session.revisit.assert_called_with(13, 'compression', forecast='bound-scene',
                                                   historical=True)
        self.session.independent.assert_called_once_with(13, forecast='bound-scene')
        self.assertIn('подтверждено', self.say('Действие действительно выполнено?'))
        self.assertIn('двух приборов', self.say('Как ты это проверил?'))
        self.assertIn('Первый образец', self.say('Его размеры?'))

    def test_incomplete_results_never_become_confirmation(self):
        for reason, clue in (('no_independent_path', 'Не нашёл'), ('budget', 'бюджета'),
                             ('incomplete', 'отсутствует'), ('conflict', 'противоречат'),
                             ('ambiguous', 'контрольные усилия')):
            with self.subTest(reason=reason):
                self.check.update(status='unresolved', checked=0, methods=[], reason=reason)
                for phrase in ('Проверь независимым способом', 'Почему?'):
                    reply = self.say(phrase)
                    self.assertIn('0 из 2', reply)
                    self.assertIn(clue, reply)
                    self.assertNotRegex(reply, 'согласуется|два усилия|подтверждено')
        self.assertEqual(self.session.independent.call_count, 5)

    def test_explanation_uses_latest_decision(self):
        self.say('Проверь другим способом')
        self.record.update(revision=1, execution='contradicted', choice=None,
                           reason='execution_contradicted')
        self.check.update(status='contradicted', reason='conflict', checked=1)
        for text in ('Как проверил?', 'Почему?'):
            reply = self.say(text)
            self.assertIn('противоречие', reply)
            self.assertIn('1 из 2', reply)
            self.assertNotIn('согласуется', reply)
        self.assertIsNone(self.brain.comparison_context.subject)
        self.assertNotIn('мм', self.say('Его размеры?'))
        self.assertIn('мм', self.say('Ширина первого?'))
        self.session.independent.assert_called_once()

    def test_absent_or_foreign_result_is_not_a_success(self):
        for result in (None, dict(self.check, scope='other')):
            self.record['independent'] = result
            self.assertIn('нет результата', self.say('Проверь другим способом'))
            self.assertIn('нет результата', self.say('Почему?'))
        self.session.independent.side_effect = SceneChanged()
        self.assertIn('Сцена изменилась', self.say('Проверь другим способом'))
        self.assertIsNone(self.say('Проверь другим способом'))

    def test_no_context_quotes_other_tasks_or_device_commands(self):
        self.brain.comparison_context = None
        for text in ('Проверь другим способом', 'Проверь действие независимым способом',
                     'Как ещё ты можешь проверить?'):
            self.assertIsNone(self.say(text))
        for text in ('Проверь другим способом мой код', '«Проверь другим способом»',
                     'Проверь действие независимым способом на роботе', 'Не проверь другим способом',
                     'Проверь другим способом и повтори опыт', 'Как ещё ты можешь проверить сайт?',
                     'Если можешь, проверь другим способом', 'Как дела?'):
            self.begin()
            self.assertIsNone(self.say(text))
            self.assertIsNone(self.say('Проверь другим способом'))
        self.brain.comparisons.assert_not_called()
