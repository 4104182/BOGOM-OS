# SPDX-License-Identifier: AGPL-3.0-only
"""Ответы выводятся из профилей проб. Названия служат только для адресации."""
import re

import facet_dialogue
import cause_dialogue

from affordances import Experience
from shape_trials import ACTIONS, VERSION, WIDTHS

MISSING = 'Нужна конкретная 3D-модель. Покажи её или назови сохранённый предмет.'
UNBOUND = 'По одному названию или габаритам назначение не установить. Нужна сама форма.'
TITLES = {'retain': 'углубление с бортиком', 'rest': 'ровная опора сверху',
          'through': 'сквозной проход'}
USES = {'retain': 'удержать небольшую деталь в углублении',
        'rest': 'поставить деталь на ровную площадку',
        'through': 'пропустить деталь насквозь'}
PRONOUNS = {'это','она','он','оно','такой предмет','эта форма','этот предмет','эта модель','этого предмета','этой модели','его','ее','им','ей','него','нее'}
SCALE = 'Размер детали указан в процентах от наибольшего габарита модели.'


def list_names(words):
    return ', '.join('«'+word+'»' for word in words[:5]) + (' и другие' if len(words)>5 else '')


def features(effects, uses=False):
    descriptions = []
    for action in ACTIONS:
        sizes = [str(n) for n in WIDTHS if action+'/'+str(n) in effects]
        if sizes:
            text = (USES if uses else TITLES)[action]
            descriptions.append(text + ' (' + ', '.join(sizes) + ' %)')
    return ', '.join(descriptions)


def overview(book):
    if not book.concepts:
        return ('Пока нет двух разных форм с общей удачной пробой. '
                'Я проверяю углубления, площадки и проходы.')
    rows = []
    for group in book.concepts[:6]:
        description = features(group.properties)
        rows.append(f'{description[0].upper()+description[1:]} — {list_names(book.labels(group))}.')
    return ' '.join(rows) + ' ' + SCALE


def common(book, ids):
    examples = [book.examples[i] for i in ids]
    if len({e.shape for e in examples}) == 1:
        return ('Проекции форм совпадают. Не буду считать их независимыми примерами '
                'или переносить сведения об одном экземпляре на другой.')
    group = frozenset.intersection(*(e.successes for e in examples))
    labels = [book.items[i].title for i in ids]
    parts = ['Сравнил модели ' + list_names(labels) + '.']
    if group:
        parts.append('Общие свойства — ' + features(group) + '.')
        parts.append('Можно попробовать ' + features(group, True) + '.')
    else:
        parts.append('Общей удачной пробы пока нет.')
    axes = ('ширина', 'высота', 'глубина')
    for axis, sizes in zip(axes, zip(*(e.proportions for e in examples))):
        if max(sizes) <= 35:
            parts.append('У всех малая ' + axis + ' относительно других размеров.')
    for action in ACTIONS:
        for size in reversed(WIDTHS):
            field = action+'/'+str(size)
            success = [book.items[e.identity].title for e in examples if e.effects[field] is True]
            failure = [book.items[e.identity].title for e in examples if e.effects[field] is False]
            if success and failure:
                parts.append(f'Различие при {size} % — {TITLES[action]}. '
                             f'Проба удалась у {list_names(success)}, не удалась у {list_names(failure)}.')
                break
    if group:
        parts.append(SCALE)
    return ' '.join(parts)


def explanation(book, identity):
    item = book.items[identity]
    sample = book.examples[identity]
    bits = ['«' + item.title + '».']
    if sample.successes:
        bits.append('На копии формы удалось ' + features(sample.successes, True) + '.')
        bits.append(SCALE)
    else:
        bits.append('Пробы на удержание, опору и сквозной проход пока не подсказали назначения.')
    if any(v is None for v in sample.effects.values()):
        bits.append('Часть проб не дала однозначного результата. Я их не засчитал.')
    if any(x.startswith('retain/') for x in sample.successes):
        bits.append('Удержание жидкости этим не проверено.')
    bits.append('Это свойства модели. Материал и допустимую нагрузку я не измерял.')
    for event in item.active('received')[-2:]:
        guest = book.memory.get(event.data['guest'])
        if guest and event.data['placement']['parent'] == item.origin['source']['slot']:
            bits.append(f'По записи виртуальной сцены внутрь уже помещали «{guest.title}».')
    for purpose, value in list(sample.uses.items())[-3:]:
        bits.append('По твоим словам, для ' + purpose + (' подходит.' if value else ' не подходит.'))
    for purpose in sorted({p for e in book.examples.values() for p in e.uses} - set(sample.uses)):
        if book.forecast(identity, purpose)['status'] == 'hypothesis':
            bits.append('По сходству проб предполагаю, что подойдёт для ' + purpose + '. Это нужно проверить.')
            break
    return ' '.join(bits)


def limits(result):
    bounds = []
    for axis, lo, hi in result.get('ranges', ()):
        name = ('ширина', 'высота', 'глубина')[axis]
        values = f'{lo:g}–{hi:g}' if lo != hi else f'{lo:g}'
        bounds.append(f'{name} {values} %')
    if not bounds:
        return ''
    return (' После контрпримера учитываю ещё и пропорции удачных моделей — '
            + ', '.join(bounds) + ' от самого большого габарита.')


def assess(book, identity, purpose):
    result = book.forecast(identity, purpose)
    extra = facet_dialogue.learned(purpose, result)
    if extra is not None:
        return extra
    state = result['status']
    if state == 'reported':
        verdict = 'подходит' if result['success'] else 'не подходит'
        return f'По твоим словам, для {purpose} {verdict}. Это сообщение о конкретном экземпляре.'
    if state == 'hypothesis':
        rules = set().union(*result['rules'])
        return (f'Предполагаю, что подойдёт для {purpose}. Удачных примеров — {result["positive"]}, '
                f'неудачных — {result["negative"]}. Их различают свойства модели — {features(rules)}. '
                'Нужна проверка на этом предмете.' + limits(result))
    reason = {'few': 'Для обобщения нужны хотя бы два разных удачных примера и один неудачный.',
              'conflict': 'У геометрически неразличимых примеров разные результаты.',
              'unresolved': 'Доступные свойства не отделяют удачные примеры от неудачных.',
              'defer': 'Эта форма не удовлетворяет всем объяснениям прошлых результатов.'}[state]
    return 'Пока не знаю, подойдёт ли для ' + purpose + '. ' + reason + limits(result)


def find(book, purpose):
    known, possible = [], []
    for identity, item in book.items.items():
        result = book.forecast(identity, purpose)
        if result.get('success'):
            known.append(item.title)
        elif (result['status'] == 'hypothesis'
              or (result['status']=='facet_hypothesis' and result['discovery']['prediction'])):
            possible.append(item.title)
    parts = []
    if known:
        parts.append('По твоим сообщениям подходят ' + list_names(known) + '.')
    if possible:
        parts.append('Предлагаю проверить ' + list_names(possible) + '. Это предположение по сходству проб.')
    return ' '.join(parts) or 'Пока не нашёл достаточно оснований, чтобы предложить предмет.'


def answer(chat, text, command):
    discovery = facet_dialogue.answer(chat.memory, text)
    if discovery is not None:
        return discovery

    def candidates(name):
        return chat.recall('' if name in PRONOUNS else name)

    causal = cause_dialogue.answer(chat, text, candidates)
    if causal is not None:
        return causal

    trial = re.fullmatch(r'(?:что нового ты узнал о|что ты проверил у|что ты выяснил о) (.+)', text)
    if trial:
        items = candidates(trial[1])
        if len(items) == 1:
            return facet_dialogue.specific(chat.memory, items[0])
        if items:
            return 'Уточни имя модели.'

    if text in ('что ты предположил до проверки', 'прогноз подтвердился',
                'ты правильно угадал назначение', 'ты ошибся в назначении'):
        current = candidates('')
        if not current:
            return None
        trials = [r for r in current[0].active('shape_trial') if r.term == VERSION]
        if not trials:
            return None
        saved = trials[-1].data
        sentences = []
        for field, decision in saved['forecast']['results'].items():
            if decision['status'] != 'hypothesis':
                continue
            action = field.split('/')[0]
            text = {True: 'Проба это подтвердила.', False: 'Я ошибся. Большая проба не удалась.',
                    None: 'Итог оказался неоднозначным.'}[saved['outcomes'][field]]
            sentences.append(f'По меньшим пробам я предположил, что удастся {USES[action]} '
                             f'при размере 40 %. {text}' + limits(decision))
        return ' '.join(sentences) or 'До большой пробы у меня не было достаточных оснований для прогноза.'
    if text in ('какие понятия ты сформировал', 'какие группы предметов ты нашел',
                'какие общие свойства ты нашел', 'как ты сгруппировал предметы'):
        return overview(Experience(chat.memory))
    if text in ('что у них общего', 'что общего у них', 'чем они похожи', 'что между ними общего'):
        recent = chat.memory.find(VERSION, 'shape_trial', limit=2)
        if len(recent) < 2:
            return 'Для сравнения мне нужны две сохранённые модели.'
        return common(Experience(chat.memory, recent), [r.identity for r in recent])
    pair = re.fullmatch(r'(?:что общего (?:у|между)|чем похожи|чем отличаются) (.+)', text)
    if pair:
        words = re.split(r'\s*,\s*| и ', pair[1])
        if not 2 <= len(words) <= 5:
            return None
        options = [candidates(x) for x in words]
        if all(not hits for hits in options):
            return None
        if not all(len(hits) == 1 for hits in options):
            return 'Уточни названия. Для сравнения нужна одна сохранённая модель на каждое имя.'
        items = [hits[0] for hits in options]
        ids = [x.identity for x in items]
        book = Experience(chat.memory, items)
        if any(i not in book.examples for i in ids):
            return UNBOUND
        chat.focus = None
        return common(book, ids)
    function = re.fullmatch(r'что (?:можно использовать как|может служить) '
                            r'(опору|опорой|емкость|емкостью|подставку|подставкой)', text)
    if function:
        action = 'retain' if function[1].startswith('емкост') else 'rest'
        book = Experience(chat.memory)
        found = [book.items[group[0].identity].title for group in book.groups.values()
                 if group[0].effects[action+'/10'] is True]
        if not found:
            return 'В проверенных моделях подходящего примера пока нет.'
        result = 'На копиях удалось ' + USES[action] + '. Примеры — ' + list_names(found) + '.'
        return result + (' Жидкости я не проверял.' if action == 'retain' else '')
    reverse = re.fullmatch(r'(?:что подойдет|что подходит|какой предмет подойдет) для (.+)', text)
    if reverse:
        book = Experience(chat.memory)
        if any(reverse[1] in x.uses for x in book.examples.values()):
            return find(book, reverse[1])
        return None
    goal = re.fullmatch(r'(?:подойдет ли|подходит ли) (.+?) для (.+)', text)
    report = re.fullmatch(r'(?:я проверил[а]?,? |запомни результат,? )(.+?) (не )?подходит для (.+)', text)
    text = re.sub(r'^для чего (он|она|оно|это) (?:нужен|нужна|нужно|подходит)$', r'для чего \1', text)
    question = re.fullmatch(r'(?:(?:для чего|зачем) (?:нужен |нужна |нужно |пригоден |пригодна |подходит )?|'
                            r'какое назначение у |как (?:можно )?использовать |какие свойства у )(.+)', text)
    if not (goal or report or question) or (report and not command):
        return None
    name = (goal or report or question)[1]
    matches = candidates(name)
    if not matches:
        return MISSING if report or goal else None
    if len(matches) != 1:
        return 'Знаю несколько таких предметов. Уточни имя экземпляра.'
    item = matches[0]
    book = Experience(chat.memory, [item])
    if item.identity not in book.examples:
        return UNBOUND
    chat.focus = item.identity
    if report:
        changed = book.report(item.identity, report[3], not report[2])
        return {'refuted': 'Твой результат опроверг моё предположение. Сохранил оба и пересчитаю обобщение.',
                'repeat': 'Этот результат уже записан. Повторный голос не добавляю.',
                'revision': 'Исправил результат для этого предмета. Старая запись осталась в истории.',
                'reported': 'Запомнил результат с твоих слов. Учту его при сравнении других предметов.'}[changed]
    if goal:
        return assess(book, item.identity, goal[2])
    return explanation(book, item.identity)
