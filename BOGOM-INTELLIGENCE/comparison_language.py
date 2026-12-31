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
_REFERENCES = {
    'first': ('первый', 'первая', 'первого', 'первой'),
    'second': ('второй', 'вторая', 'второго', 'второй'),
    'third': ('третий', 'третья', 'третьего', 'третьей'),
    'tallest': ('самый высокий', 'самая высокая', 'самого высокого', 'самой высокой'),
    'shortest': ('самый низкий', 'самая низкая', 'самого низкого', 'самой низкой'),
    'widest': ('самый широкий', 'самая широкая', 'самого широкого', 'самой широкой'),
    'narrowest': ('самый узкий', 'самая узкая', 'самого узкого', 'самой узкой'),
}
_SUBJECT = {'он': 'it', 'она': 'it'}
_GENITIVE = {}
for _key, (_m, _f, _mg, _fg) in _REFERENCES.items():
    for _suffix in ('', ' образец', ' предмет'):
        _SUBJECT[_m+_suffix] = _key
    for _suffix in ('', ' образца', ' предмета'):
        _GENITIVE[_mg+_suffix] = _key
    _SUBJECT[_f] = _SUBJECT[_f+' деталь'] = _key
    _GENITIVE[_fg] = _GENITIVE[_fg+' детали'] = _key
_OWNER = {'у '+name: key for name, key in _GENITIVE.items()}
_OWNER.update({'у него': 'it', 'у нее': 'it', 'его': 'it', 'ее': 'it'})
_AFTER_MEASURE = {**_OWNER, **_GENITIVE}
_AMOUNT = r'(?:насколько|на сколько(?: миллиметров| мм)?)'
_MEASURES = (
    ('compression', _AMOUNT, r'сжал(?:ся|ась)'),
    ('shift', _AMOUNT, r'(?:сдвинул|сместил)(?:ся|ась)'),
    ('compression', r'какое|каково', r'сжатие'),
    ('shift', r'какой|каков', r'(?:боковой )?сдвиг'),
    ('shift', r'какое|каково', r'(?:боковое )?смещение'),
    ('height', r'какая|какова', 'высота'),
    ('width', r'какая|какова', 'ширина'),
    ('depth', r'какая|какова', 'глубина'),
    ('sizes', r'какие|каковы', 'размеры'),
)


def _intent(action, count=None, criterion=None):
    return dict(action=action, count=count, criterion=criterion)


def _inspect(text):
    """Разрешение ссылки и выбор пропущенного свойства остаются за диалогом."""
    def goal(selector=None, criterion=None):
        return dict(_intent('inspect', criterion=criterion), selector=selector)

    if text in ('какой из них', 'какая из них'):
        return goal()
    if text in _SUBJECT:
        return goal(_SUBJECT[text])
    if text.startswith('у ') and text in _OWNER:
        return goal(_OWNER[text])
    for axis, question, measure in _MEASURES:
        verb = question == _AMOUNT
        references = _SUBJECT if verb else _OWNER
        # У глагола вопрос обязателен. «Он сжался» может быть репликой пользователя.
        ask = rf'(?:{question})'
        phrase = rf'{ask} {measure}' if verb else rf'(?:{ask} )?{measure}'
        if re.fullmatch(phrase, text):
            return goal(criterion=axis)
        # «Второй насколько сжался», «насколько второй сжался», «насколько сжался второй».
        # Родительный без «у» допустим после свойства, например «ширина второго».
        for pattern, forms in ((rf'(.+?) {phrase}', references),
                               (rf'{ask} (.+) {measure}', references),
                               (rf'{phrase} (.+)', _SUBJECT if verb else _AFTER_MEASURE)):
            match = re.fullmatch(pattern, text)
            if match and match[1] in forms:
                return goal(forms[match[1]], axis)
    return None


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


def parse(raw, *, pending=False, context=False, reviewing=False):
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
        return _intent('latest' if context else 'recall')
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
    if re.fullmatch(r'проверь(?: (?:это|действие|выполнение действия|факт контакта))? '
                    r'(?:другим|независимым) способом', short):
        return _intent('independent')
    if re.fullmatch(r'как (?:еще (?:ты )?можешь|ты еще можешь|еще можно) '
                    r'(?:(?:это|действие) проверить|проверить(?: (?:это|действие))?)', short):
        return _intent('alternative')
    if reviewing and re.fullmatch(r'как (?:ты )?проверил', short):
        return _intent('verification')
    if re.fullmatch(r'(?:(?:действительно ли )?(?:действие|действие на стенде) '
                    r'(?:(?:действительно|точно) )?(?:было )?выполнено|'
                    r'выполнено ли действие|было ли выполнено действие|'
                    r'ты (?:действительно |точно )?выполнил действие|'
                    r'был ли контакт(?: с образцом)?|подтверждено ли выполнение действия)', short):
        return _intent('execution')
    if re.fullmatch(r'как (?:ты )?это проверил', short):
        return _intent('verification')
    if re.fullmatch(r'как (?:ты )?проверил (?:выполнение действия|факт контакта)', short):
        return _intent('verification', criterion='execution')
    if short in ('проведи опыт заново', 'повтори опыт заново'):
        return _intent('retest')
    if short in ('почему', 'почему именно он', 'почему такой выбор', 'объясни выбор'):
        return _intent('why')
    if re.fullmatch(r'(?:как (?:ты )?проверил|что (?:ты )?сравнивал|'
                    r'что (?:ты )?сравнил|напомни результат сравнения)', short):
        return _intent('recall')
    if short in ('проверь еще раз', 'перепроверь еще раз', 'повтори сравнение', 'перепроверь сравнение'):
        return _intent('repeat')
    if short in ('какие у них размеры', 'какие размеры у образцов', 'каковы их размеры'):
        return _intent('geometry', criterion='sizes')
    for key, pattern in _DIMENSIONS.items():
        if re.fullmatch(rf'(?:какой|какая)(?: из них)? (?:{pattern})', short):
            return _intent('geometry', criterion=key)
    criterion = _criterion(short)
    if criterion:
        return _intent('refine', criterion=criterion)
    return _inspect(short)
