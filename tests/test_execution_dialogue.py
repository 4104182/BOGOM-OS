# SPDX-License-Identifier: AGPL-3.0-only
"""Контекст разговора после позднего подтверждения или отзыва виртуального контакта."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from compare_samples import prepare
from comparison_bench import Bench
from comparison_cycle import Comparison
from intelligence import Intelligence
from comparison_dialogue import FILE, answer


class ExecutionDialogue(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        folder = Path(work.name)
        (folder / FILE).touch()
        self.report = dict(
            criterion='compression', series=1, forecast='before', choice=0,
            objects=[dict(id='A', size_mm=[1, 2, 3]), dict(id='B', size_mm=[4, 5, 6])],
            intervals_mm=[[.01, .02], [.2, .3]], measured_ranges_mm=[[.01, .02], [.2, .3]],
            execution='confirmed', revision=0, skill_checked=False, reason=None)
        self.session = Mock()
        self.session.latest.side_effect = lambda: dict(self.report)
        self.session.revisit.side_effect = self.revisit
        self.session.run.side_effect = AssertionError('Вопрос запустил новую сцену')
        self.session.retest.side_effect = AssertionError('Незапрошенная повторная проба')
        self.brain = SimpleNamespace(folder=folder, goals=SimpleNamespace(allowed=lambda: True),
                                     comparisons=lambda *a, **k: self.session)

    def revisit(self, series, criterion, *, forecast, historical):
        self.assertEqual((series, forecast), (self.report['series'], self.report['forecast']))
        return dict(self.report, criterion=criterion)

    def say(self, text):
        return answer(self.brain, text)

    def begin(self):
        self.assertIn('Меньше сжался первый', self.say('Вспомни последнее сравнение образцов'))

    def withdraw(self, status='contradicted'):
        self.report.update(revision=self.report['revision'] + 1, execution=status,
                           reason='execution_'+status, choice=None, intervals_mm=[], measured_ranges_mm=[])

    def test_virtual_execution_and_what_was_checked(self):
        self.begin()
        status = self.say('Действие действительно выполнено?')
        self.assertIn('виртуальном стенде', status)
        self.assertIn('подтверждено', status)
        for question in ('Как ты это проверил?', 'Почему?', 'Как проверил факт контакта?'):
            text = self.say(question)
            self.assertIn('контакта', text)
            self.assertIn('двух приборов', text)
        self.assertEqual(self.session.revisit.call_count, 4)
        self.assertIn('Первый образец', self.say('Его размеры?'))

    def test_confirmation_does_not_make_an_ambiguous_choice_certain(self):
        self.report.update(choice=None, reason='uncertain', intervals_mm=[])
        self.say('Вспомни последнее сравнение образцов')
        text = self.say('Действительно ли действие выполнено?')
        self.assertIn('подтверждено', text)
        self.assertIn('недостаточно', text)
        self.assertNotIn('мм', self.say('Насколько он сжался?'))

    def test_late_contradiction_invalidates_explanation_and_pronoun(self):
        self.begin()
        self.assertIn('0,010', self.say('Насколько он сжался?'))
        self.assertIn('диапазон показаний', self.say('Почему?'))
        self.withdraw()
        for question in ('Почему?', 'Действие действительно выполнено?', 'Как ты это проверил?',
                         'Перепроверь ещё раз', 'А по сдвигу?', 'Насколько он сжался?'):
            text = self.say(question)
            self.assertIn('противоречит', text)
            self.assertNotRegex(text, 'диапазон показаний|[0-9]|мм|[Пп]ервый')
        self.assertIsNone(self.brain.comparison_context.subject)
        self.assertIn('Уточните', self.say('Его размеры?'))
        self.assertIn('Уточните', self.say('Какой из них?'))

    def test_measurement_explanation_revoked_but_explicit_reference_survives(self):
        self.begin()
        self.assertIn('Второй образец', self.say('Насколько сжался второй?'))
        self.withdraw('missing')
        self.assertIn('Не хватает', self.say('Почему?'))
        self.assertIn('Второй образец', self.say('А у него какая высота?'))
        self.assertIn('6,000', self.say('Его размеры?'))
        self.assertIn('Не хватает', self.say('Насколько он сдвинулся?'))

    def test_independent_geometry_and_implicit_winner_have_different_dependencies(self):
        self.begin()
        self.assertIn('3,000', self.say('А у него какая высота?'))
        self.withdraw()
        self.assertNotIn('мм', self.say('Его размеры?'))
        self.assertIn('второй', self.say('Какой из них выше?'))
        self.report['revision'] += 1
        self.assertIn('Сравнил размеры', self.say('Почему?'))
        self.assertIn('Сравнил размеры', self.say('Как ты это проверил?'))
        self.assertIn('противоречит', self.say('Как ты проверил факт контакта?'))
        self.assertIn('противоречит', self.say('Действие выполнено?'))
        self.assertIn('6,000', self.say('Его размеры?'))
        self.assertIn('высота', self.say('Какие у них размеры?'))
        self.assertIn('трёхмерного снимка', self.say('Как ты это проверил?'))

    def test_existing_reason_is_preserved_if_no_usable_record(self):
        self.report.update(execution='missing', reason='common_source', choice=None)
        self.assertIn('общий источник', self.say('Вспомни последнее сравнение образцов'))
        self.assertNotIn('мм', self.say('Сжатие первого?'))

    def test_agreeing_update_keeps_reference(self):
        self.begin()
        self.assertIn('0,010', self.say('Насколько он сжался?'))
        self.report['revision'] += 1
        self.assertIn('диапазон показаний', self.say('Почему?'))
        self.assertIn('Первый образец', self.say('Его размеры?'))

    def test_only_direct_request_retests_and_switches_series(self):
        self.begin()
        for question in ('Проверь ещё раз', 'Перепроверь ещё раз', 'Повтори сравнение'):
            self.assertIn('без новых проб', self.say(question))
        self.session.retest.assert_not_called()
        for new_series, request in enumerate(('Проведи опыт заново', 'Повтори опыт заново'), 2):
            old_forecast = self.report['forecast']
            self.report.update(series=new_series, forecast=str(new_series), revision=0, choice=1)
            self.session.retest.side_effect = None
            self.session.retest.return_value = dict(self.report)
            self.assertIn('новый опыт', self.say(request))
            self.session.retest.assert_called_with(new_series-1, forecast=old_forecast)
            self.assertIn('Второй образец', self.say('Его размеры?'))
        self.assertEqual(self.session.retest.call_count, 2)

    def test_no_interception_outside_context_or_on_real_hardware(self):
        for text in ('Действие действительно выполнено?', 'Как ты это проверил?', 'Проведи опыт заново'):
            self.assertIsNone(self.say(text))
        self.assertEqual(self.session.mock_calls, [])
        for text in ('Не проводи опыт заново', '«Проведи опыт заново»',
                     'Проведи опыт заново на роботе', 'Действие выполнено на настоящем захвате?',
                     'Как ты это проверил в интернете?', 'Если действие выполнено, напиши мне',
                     'Как ты?', 'Что значит «действие выполнено»?'):
            self.begin()
            self.assertIsNone(self.say(text))
            self.assertIsNone(self.say('Действие действительно выполнено?'))
        self.session.revisit.assert_not_called()


class ExecutionJournalDialogue(unittest.TestCase):
    def test_late_facts_survive_reopening_and_only_explicit_retest_starts_new_series(self):
        late = False

        def witness(scope):
            if (late and scope['series']==1 and scope['body']=='hand'
                    and scope['position']==0 and scope['channel']==0):
                # В журнал поступило наблюдение контакта с другим экземпляром.
                return dict(scope=scope, readings=[[t, '0'*64, 0, 0, 0]
                                                  for t in range(scope['first'], scope['last']+1)])

        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            prepare(folder)
            brain = Intelligence.__new__(Intelligence)
            brain.folder = folder
            brain.goals = SimpleNamespace(allowed=lambda: True)
            brain.comparison_witnesses = {'observer': witness}
            first = brain.comparisons(folder, witnesses=brain.comparison_witnesses).run(
                1_975_010_150, 2, 'compression')
            self.assertEqual(first['status'], 'verified')
            with patch.object(Bench, 'verify', side_effect=AssertionError('Незапрошенная проба')):
                answer(brain, 'Вспомни последнее сравнение образцов')
                self.assertIn('мм', answer(brain, 'Насколько он сжался?'))
                self.assertIn('диапазон показаний', answer(brain, 'Почему?'))
                late = True
                self.assertIn('противоречит', answer(brain, 'Почему?'))
                self.assertIsNone(brain.comparison_context.subject)
                self.assertNotIn('мм', answer(brain, 'Его размеры?'))
                self.assertIn('мм', answer(brain, 'Ширина второго?'))
                self.assertIn('противоречит', answer(brain, 'Перепроверь ещё раз'))
                self.assertIn('не подтверждено', answer(brain, 'Действие действительно выполнено?'))
                revised = Comparison(folder).latest()
                self.assertEqual((revised['series'], revised['revision'], revised['execution']),
                                 (1, 1, 'contradicted'))
            self.assertIn('новый опыт', answer(brain, 'Проведи опыт заново'))
            second = Comparison(folder).latest()
            self.assertEqual(second['retry_of'], first['series'])
            self.assertEqual(second['objects'], first['objects'])
            self.assertNotEqual(second['forecast'], first['forecast'])
            self.assertEqual((second['series'], second['revision'], second['execution']),
                             (2, 0, 'confirmed'))
            self.assertIn('Перв', answer(brain, 'Размеры первого?'))
            self.assertEqual(Comparison(folder).review(1), revised)
