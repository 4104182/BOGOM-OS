# SPDX-License-Identifier: AGPL-3.0-only
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'BOGOM-INTELLIGENCE'))
from comparison_language import parse


class ComparisonLanguage(unittest.TestCase):
    def assertIntent(self, raw, action, count=None, criterion=None, **context):
        self.assertEqual(parse(raw, **context),
                         dict(action=action, count=count, criterion=criterion), raw)

    def test_questions(self):
        for text, count, axis in (
            ('Какой из трёх образцов меньше сожмётся?', 3, 'compression'),
            ('Какая из двух деталей сдвинется меньше всего?', 2, 'shift'),
            ('Какой из двух предметов меньше изменится под нагрузкой?', 2, 'balanced'),
            ('Какой образец из трех под нагрузкой слабее сжимается?', 3, 'compression'),
            ('Что из 2 образцов смещается меньше?', 2, 'shift'),
            ('У какой из двух деталей при нагрузке меньше сжатие?', 2, 'compression'),
            ('У какого из трёх предметов минимальный сдвиг?', 3, 'shift'),
            ('Какая из деталей сожмётся меньше?', None, 'compression'),
        ):
            self.assertIntent(text, 'compare', count, axis)

    def test_combine_properties_and_objects(self):
        for group, n in [('две детали', 2), ('3 образца', 3), ('три предмета', 3)]:
            for field, mode in [
                ('по сжатию', 'compression'), ('на сжимаемость', 'compression'),
                ('по боковому сдвигу', 'shift'), ('по смещению', 'shift'),
                ('по сжатию и боковому сдвигу', 'balanced'),
                ('по сдвигу и по сжимаемости', 'balanced'),
                ('по обоим критериям', 'balanced'),
            ]:
                self.assertIntent(f'Сравни {group} {field}', 'compare', n, mode)

    def test_incomplete(self):
        self.assertIntent('Сравни три образца', 'compare', 3)
        self.assertIntent('Сравните образцы по сжатию', 'compare', None, 'compression')
        self.assertIntent('BOGOM, сравни три образца', 'compare', 3)
        self.assertIntent('Ядро, сравни, пожалуйста, 2 образца', 'compare', 2)
        self.assertIntent('Можешь сравнить две виртуальные детали по сдвигу?',
                          'compare', 2, 'shift')
        self.assertIntent('На виртуальном стенде сравни 3 образца по сжатию',
                          'compare', 3, 'compression')

    def test_pending(self):
        for text, n, axis in (
            ('по сжатию', None, 'compression'), ('сдвиг', None, 'shift'),
            ('оба', None, 'balanced'), ('три', 3, None), ('две детали', 2, None),
            ('3 образца по смещению', 3, 'shift'),
        ):
            self.assertIsNone(parse(text))
            self.assertIntent(text, 'compare', n, axis, pending=True)
        self.assertIntent('отмена', 'cancel', pending=True)
        self.assertIntent('по сжатию', 'compare', None, 'compression', pending=True, context=True)
        self.assertIsNone(parse('отмена', context=True))

    def test_followups(self):
        for question, action, field in (
            ('А по сдвигу?', 'refine', 'shift'), ('А теперь по сжатию?', 'refine', 'compression'),
            ('Почему?', 'why', None), ('Как проверил?', 'recall', None),
            ('Что ты сравнивал?', 'recall', None), ('Проверь ещё раз', 'repeat', None),
            ('Какой из них выше?', 'geometry', 'tallest'),
            ('Какой из них самый высокий?', 'geometry', 'tallest'),
            ('А какой шире?', 'geometry', 'widest'), ('Какой самый узкий?', 'geometry', 'narrowest'),
            ('Какая из них ниже?', 'geometry', 'shortest'), ('Какие у них размеры?', 'geometry', 'sizes')
        ):
            self.assertIsNone(parse(question), question)
            self.assertIntent(question, action, criterion=field, context=True)
        self.assertIntent('Вспомни последнее сравнение образцов', 'recall')

    def test_leave_old_dialogues_alone(self):
        for text in (
            'Сравни два предмета на виртуальном стенде',
            'Сравни три предмета на виртуальном стенде?',
            'Выбери из трёх предметов на виртуальном стенде', 'Проверь объединение навыков',
            'Сравни варианты движения', 'Сравни их', 'Сравни процессор и видеокарту',
            'Почему небо голубое?', 'Превратись во что-нибудь', 'Почему ты остановился?',
            'Стань той которая выше', 'А по сдвигу времени?', 'Какой из них быстрее?',
        ):
            self.assertIsNone(parse(text, context=True, pending=True), text)

    def assertInspect(self, text, selector, criterion):
        self.assertIsNone(parse(text), text)
        self.assertIsNone(parse(text, pending=True), text)
        self.assertEqual(parse(text, context=True),
                         dict(action='inspect', count=None, criterion=criterion, selector=selector), text)

    def test_change_in_one_sample(self):
        for sample, selector in (('самый высокий', 'tallest'), ('второй', 'second'),
                                 ('самый узкий предмет', 'narrowest'), ('он', 'it')):
            for verb, axis in (('сжался', 'compression'), ('сдвинулся', 'shift'),
                               ('сместился', 'shift')):
                for phrase in (f'Насколько {verb} {sample}?', f'Насколько {sample} {verb}?',
                               f'А {sample} насколько {verb}?'):
                    self.assertInspect(phrase, selector, axis)
        self.assertInspect('На сколько миллиметров сжалась первая деталь?', 'first', 'compression')
        self.assertInspect('На сколько она сдвинулась?', 'it', 'shift')
        self.assertInspect('А теперь третий образец насколько сместился?', 'third', 'shift')

    def test_feature_of_one_sample(self):
        for text, selector, axis in (
            ('А у него какая высота?', 'it', 'height'),
            ('Какая ширина у самого узкого?', 'narrowest', 'width'),
            ('Какова у самого низкого образца глубина?', 'shortest', 'depth'),
            ('Его размеры?', 'it', 'sizes'), ('А её ширина?', 'it', 'width'),
            ('Какие у неё размеры?', 'it', 'sizes'), ('Высота второго?', 'second', 'height'),
            ('Каковы размеры третьей детали?', 'third', 'sizes'),
            ('Какой боковой сдвиг у первого предмета?', 'first', 'shift'),
            ('Какое сжатие у самого широкого?', 'widest', 'compression'),
            ('У самой высокой детали какое смещение?', 'tallest', 'shift'),
            ('BOGOM, а у него какая глубина?', 'it', 'depth'),
        ):
            self.assertInspect(text, selector, axis)

    def test_missing_fields_are_not_guesses(self):
        for text, selector, axis in (
            ('А он?', 'it', None), ('А она?', 'it', None), ('А у неё?', 'it', None),
            ('А первый?', 'first', None), ('А второй?', 'second', None),
            ('А третий образец?', 'third', None), ('У самого широкого?', 'widest', None),
            ('А самая низкая деталь?', 'shortest', None),
            ('Какая высота?', None, 'height'), ('Насколько сжался?', None, 'compression'),
            ('Какой из них?', None, None), ('А какая из них?', None, None),
        ):
            self.assertInspect(text, selector, axis)

    def test_no_inspection_from_a_statement_or_another_request(self):
        for text in (
            'Он сжался.', 'Сдвинулся второй', 'Первая деталь сжалась', 'Насколько он устал?',
            'Какой из них твой?', 'А он почему?', 'А он сдвинулся?', 'А он высокий?',
            'Насколько сожмётся второй?', 'Какая ширина у самой высокой башни?',
            'Какая высота у первого робота?', 'Первый и второй?', 'Высота второго и третьего?',
            'Глубина и ширина второго?', 'Насколько сжался четвёртый?', 'А у пятого?',
            'Насколько сжался первый или второй?', 'Насколько второй сдвинулся третий?',
            'Насколько не сжался второй?', 'Сожми первый', 'Сдвинь его',
            'Если он сжался', 'Если можешь, его размеры?', '«Насколько он сжался?»',
            'Объясни что значит его размеры', 'А он? Подними его', 'А он и включи мотор',
            'Второй сдвиг', 'Его робот', 'Третий этаж', 'А у него какая зарплата?',
        ):
            self.assertIsNone(parse(text, context=True), text)

    def test_cannot_invent_missing_referents_or_reverse_goal(self):
        for text in (
            'Сравни эти детали по сжатию', 'Сравни три детали из моей мастерской',
            'Сравни две детали А и Б по сжатию', 'Сравни два яблока по сжатию',
            'Сравни мои два образца', 'Сравни 4 образца по сдвигу',
            'Какой из двух предметов сожмётся сильнее?', 'Сравни два образца по весу',
            'Какая из двух деталей сдвинется больше?', 'Сравни три детали по сжатию и массе',
            'Какая из них шире на самом деле?', 'Сравни две детали на роботе',
            'Включи захват и сравни 2 детали', 'Не сравнивай два предмета по сдвигу',
            'Если скажу «сравни две детали»', 'Что значит сравни две детали?',
            '"Сравни два предмета по сжатию"', 'Если можешь, сравни три образца',
            'Сравни два предмета. Запусти робота', 'Проверь ещё раз, если есть время',
            'Ни по сжатию ни по сдвигу', '2 или 3 образца', '3' * 10000, None, ''
        ):
            self.assertIsNone(parse(text, context=True, pending=True), text)
