# SPDX-License-Identifier: AGPL-3.0-only
"""Объяснение найденных свойств, проверок и опровержений на языке наблюдений."""
from facet_memory import Notebook

SIDES = {'+x': 'правая', '-x': 'левая', '+y': 'верхняя', '-y': 'нижняя',
         '+z': 'передняя', '-z': 'задняя'}
SCALE = 'Размеры считаю в процентах от наибольшего габарита модели.'


VIEWS = {'+x': 'справа', '-x': 'слева', '+y': 'сверху', '-y': 'снизу',
         '+z': 'спереди', '-z': 'сзади'}


def describe(method):
    a, *rest = method['axes']
    cut = method['cut']
    value = f'{abs(cut):g}'.replace('.', ',')
    if not rest:
        return f'ровная квадратная площадка {VIEWS[a]} шире {value} % габарита'
    b, = rest
    comparison = 'больше'
    if cut < 0:
        a, b = b, a
        comparison = 'меньше'
    return (f'разность ширин площадок ({VIEWS[a]} минус {VIEWS[b]}) '
            f'{comparison} {value} % габарита')


def new_property(book):
    found = book.plan and book.plan['feature']
    if not found:
        return 'Пока не нашёл устойчивого нового различия. Мне нужны формы с разными результатами проб.'
    if book.plan['challenge']['status'] != 'matched':
        return 'Нашёл возможное различие, но на более мелкой сетке не смог подтвердить его у границы.'
    items = {r['item'].identity:r['item'].title for r in book.rows}
    ids = book.plan['examples']
    names = [items[i] for i in ids]
    yes = found['yes']
    pos = ', '.join('«'+names[i]+'»' for i in yes[:4])
    neg = ', '.join('«'+names[i]+'»' for i in [i for i in range(len(ids)) if i not in yes][:4])
    sentence = ('Нашёл различие. У одних моделей ' + describe(found['method'])
                + '. Примеры — ' + pos + '. У других это не так — ' + neg + '. ')
    if found['witness']:
        i,j = found['witness']
        sentence += f'Все девять исходных проб у «{names[i]}» и «{names[j]}» совпали. '
    return sentence + 'Перепроверил два пограничных примера на более мелкой сетке. ' + SCALE


def relation(book):
    parts = []
    if book.errors:
        last = book.errors[-1]
        item = last['item'].title
        target = describe(last['before']['link']['target'])
        expected = 'выполнится' if last['before']['forecast'] else 'не выполнится'
        parts.append(f'Ожидал, что на модели «{item}» условие «{target}» {expected}. '
                     'Проверка показала обратное. Прежнюю связь отозвал.')
    if book.link:
        a, b = [describe(book.link[k]) for k in ('source', 'target')]
        parts.append(f'Моя гипотеза — если {a}, то {b}.')
        if book.link['same']:
            parts.append('Предполагаю и обратную связь.')
        else:
            parts.append('Для обратного вывода уже есть контрпример.')
        n = sum(r['trial']['status']=='matched' for r in book.checks)
        parts.append(f'Совпадений на новых моделях — {n}, без вывода — {len(book.checks)-n}.')
        parts.append('Это наблюдение о формах, причину я не установил. ' + SCALE)
        from cause_dialogue import explain_link
        extra = explain_link(book, run=False)
        if extra:
            parts.append(extra)
    return ' '.join(parts) or 'Пока мало разных примеров для связи. Ищу повторение на двух разных сторонах.'


def experiment(book):
    if not book.link and not book.errors:
        return new_property(book)
    link = book.link or book.errors[-1]['before']['link']
    order = [', '.join(SIDES[a] for a in link[k]['axes']) for k in ('source','target')]
    if not book.link:
        return (f'Сначала измерил площадки на одних сторонах ({order[0]}) и записал прогноз. '
                f'Затем проверил его на других ({order[1]}). ' + relation(book))
    return (f'На копии следующей формы сначала поверну вверх выбранные стороны ({order[0]}). '
            'Измерю наибольшую ровную квадратную площадку и запишу прогноз. '
            f'Затем повторю измерение отдельно ({order[1]}). Если прогноз разойдётся с проверкой, '
            'отзову связь. Пограничный результат оставлю без вывода.')


def specific(memory, item):
    book = Notebook(memory)
    relevant = next((r for r in book.rows if r['item'].identity == item.identity), None)
    if not relevant:
        return 'Для этой модели у меня нет отдельной серии поворотов.'
    if relevant['trial']:
        before, trial = relevant['before'], relevant['trial']
        status = {'defer':'Однозначного ответа нет.', 'matched':'Прогноз совпал с проверкой.',
                  'refuted':'Проверка опровергла прогноз. Эту связь я отозвал.'}[trial['status']]
        return ('Проверял, можно ли по одному свойству предсказать другое. Первое условие — '
                + describe(before['link']['source']) + '. Второе — ' + describe(before['link']['target'])
                + '. ' + status + ' ' + SCALE)
    feature = book.plan['feature']
    if not feature or book.plan['challenge']['status'] != 'matched':
        return 'Для этой модели пока нет подтверждённого различия.'
    slot = book.plan['examples'].index(item.identity)
    result = 'выполняется' if slot in feature['yes'] else 'не выполняется'
    return ('Для «' + item.title + '» условие ' + result + ' — ' + describe(feature['method']) + '. ' + SCALE)


def answer(memory, text):
    if text in ('что нового ты открыл', 'какие новые свойства ты нашел',
                'какие свойства ты открыл', 'что ты открыл', 'найди новые свойства предметов'):
        return new_property(Notebook(memory))
    if text in ('какие связи ты нашел', 'как связаны эти свойства', 'какие связи ты обнаружил',
                'как связаны понятия', 'какие связи между понятиями ты нашел', 'что опровергло твою догадку'):
        return relation(Notebook(memory))
    if text in ('как ты это проверишь', 'как ты проверишь эту связь', 'какую проверку ты придумал',
                'как ты это проверял', 'какую проверку ты выбрал'):
        return experiment(Notebook(memory))
    return None


def learned(term, forecast):
    result = forecast.get('discovery')
    if not result:
        return None
    if result['status'] in ('withdrawn','outdated'):
        return 'После изменения примеров прежний прогноз требует новой проверки.'
    if forecast['status']=='defer':
        return 'Мои проверки не дают согласованного ответа. Пока воздержусь от вывода.'
    verdict = 'подойдёт' if result['prediction'] else 'не подойдёт'
    test = result['choices'][0]
    outcome = 'выполнилось' if result['prediction'] != test['invert'] else 'не выполнилось'
    return (f'Предполагаю, что для {term} {verdict}. Проверил условие — ' + describe(test)
            + f'. Оно {outcome}. ' + SCALE + ' Связь с назначением ещё нужно проверить на этом предмете.')
