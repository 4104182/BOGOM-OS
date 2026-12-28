# SPDX-License-Identifier: AGPL-3.0-only
"""Русские запросы к сравнению анонимных образцов. Контекст хранит вызывающий код."""
import re


_COUNTS = {'2': 2, 'два': 2, 'две': 2, 'двух': 2, 'пару': 2,
           '3': 3, 'три': 3, 'трех': 3}
_NUMBER = '|'.join(_COUNTS)
_OBJECTS = r'(?:образца|образцов|образцы|детали|деталей|предмета|предметов|предметы)'
_ONE = r'(?:образец|деталь|предмет)'
_GROUP = re.compile(rf'(?:(?P<n>{_NUMBER}) )?(?:виртуальных |виртуальные )?{_OBJECTS}(?: (?P<tail>.+))?')
_REQUEST = re.compile(r'(?:сравни(?:те)?|сопоставь(?:те)?|(?:давай(?:те)? )?сравним|'
                      r'(?:можешь|можете|можно) (?:ли )?сравнить|выбери(?:те)? из) (.+)')
_QUESTION = re.compile(r'(?:какой|какая|который|которая|что|у какого|у какой) из (.+)')
_NAMED_CLASS = re.compile(rf'(?:какой|какая) {_ONE} из ({_NUMBER}) (.+)')
_STAND = 'на виртуальном стенде'
# Эти обращения уже обрабатывают диалоги навыка и долгосрочного плана.
_EXISTING = {'сравни два предмета '+_STAND, 'сравни три предмета '+_STAND,
             'выбери из трех предметов '+_STAND}
_AXES = {
    'planned': r'(?:учебному плану|плану обучения|критерию учебного плана)',
    'compression': r'(?:сжати[ею]|сжимаемост[ьи]|степени сжатия)',
    'shift': r'(?:(?:боковому |боковой )?сдвигу?|(?:боковому |боковое )?смещени[ею])',
    'balanced': r'(?:оба|оба критерия|обоим (?:критериям|параметрам|показателям))',
}
_CHANGES = {'compression': r'(?:сожмется|сжимается)',
            'shift': r'(?:сдвинется|сдвигается|сместится|смещается)',
            'balanced': r'(?:изменится|изменяется|деформируется)'}
_DIMENSIONS = {
    'tallest': r'выше|самый высокий|самая высокая',
    'shortest': r'ниже|самый низкий|самая низкая',
    'widest': r'шире|самый широкий|самая широкая',
    'narrowest': r'уже|самый узкий|самая узкая',
}


def _intent(action, count=None, criterion=None):
    return dict(action=action, count=count, criterion=criterion)


def _axis(part):
    name = re.sub(r'^(?:по |на )', '', part)
    return next((axis for axis, pattern in _AXES.items() if re.fullmatch(pattern, name)), None)


def _criterion(text):
    """Одно свойство, сочетание двух либо вопрос о минимальном изменении."""
    text = re.sub(r'^(?:под нагрузкой|при нагрузке) | (?:под нагрузкой|при нагрузке)$', '', text)
    text = re.sub(r'^(?:какой|какая|что)(?: из них)? ', '', text)
    less = r'(?:меньше(?: всего)?|слабее)'
    text = re.sub(r'^(?:меньше|минимальное|минимальный) (?=сжатие|сдвиг|смещение)', '', text)
    parts = text.removeprefix('и ').split(' и ')
    if len(parts) == 2 and {_axis(part) for part in parts} == {'compression', 'shift'}:
        return 'balanced'
    axis = _axis(text)
    if axis:
        return axis
    for key, verb in _CHANGES.items():
        if re.fullmatch(rf'(?:{less} {verb}|{verb} {less})', text):
            return key
    return None


def _comparison(text, *, question=False):
    """Сначала связываем число с классом образцов, затем читаем весь остаток."""
    match = _GROUP.fullmatch(text)
    if not match:
        return None
    count, tail = _COUNTS.get(match['n']), match['tail']
    if not tail:
        return None if question or not count else _intent('compare', count)
    criterion = _criterion(tail)
    if criterion:
        return _intent('compare', count, criterion)
    return None


def parse(raw, *, pending=False, context=False):
    """None оставляет фразу обычному чату. Незаполненные поля требуют уточнения."""
    if not isinstance(raw, str) or not raw or len(raw) > 400:
        return None
    text = ' '.join(raw.casefold().replace('ё', 'е').split()).rstrip(' .!?…')
    # Не вырезаем цитаты, отрицания, имена объектов или части сложного поручения.
    text = re.sub(r'^(?:bogom|ядро)[,: ]+', '', text)
    if not re.fullmatch(r'[а-я0-9 ,:—]+', text):
        return None
    text = ' '.join(re.sub('[,:—]', ' ', text).split())
    text = text.removeprefix('пожалуйста ').removesuffix(' пожалуйста')
    text = text.replace(' пожалуйста ', ' ')
    if text in _EXISTING:
        return None
    if text == 'вспомни последнее сравнение образцов':
        return _intent('recall')
    request = text.removeprefix(_STAND+' ').removesuffix(' '+_STAND)
    match = _REQUEST.fullmatch(request)
    if match:
        return _comparison(match[1])
    match = _NAMED_CLASS.fullmatch(request)
    if match:
        criterion = _criterion(match[2])
        if criterion:
            return _intent('compare', _COUNTS[match[1]], criterion)
    match = _QUESTION.fullmatch(request)
    if match:
        result = _comparison(match[1], question=True)
        if result:
            return result
    short = text.removeprefix('а ').removeprefix('теперь ')
    if pending:
        if short in ('отмена', 'отмени сравнение', 'отбой'):
            return _intent('cancel')
        if short in _COUNTS:
            return _intent('compare', _COUNTS[short])
        group = _comparison(short)
        if group:
            return group
        criterion = _criterion(short)
        if criterion:
            return _intent('compare', criterion=criterion)
    if not context:
        return None
    if short in ('почему', 'почему именно он', 'почему такой выбор', 'объясни выбор'):
        return _intent('why')
    if re.fullmatch(r'(?:как (?:ты )?(?:это )?проверил|что (?:ты )?сравнивал|'
                    r'что (?:ты )?сравнил|напомни результат сравнения)', short):
        return _intent('recall')
    if short in ('проверь еще раз', 'повтори сравнение', 'перепроверь сравнение'):
        return _intent('repeat')
    if short in ('какие у них размеры', 'какие размеры у образцов', 'каковы их размеры'):
        return _intent('geometry', criterion='sizes')
    for key, pattern in _DIMENSIONS.items():
        if re.fullmatch(rf'(?:какой|какая)(?: из них)? (?:{pattern})', short):
            return _intent('geometry', criterion=key)
    criterion = _criterion(short)
    if criterion:
        return _intent('refine', criterion=criterion)
    return None
