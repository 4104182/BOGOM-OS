# SPDX-License-Identifier: AGPL-3.0-only
"""Объяснение результата по конкретному мысленному опыту."""
import re

import affordances
import cause_memory
import shape_trials
from facet_memory import Notebook

DIMS = {'x':'ширину', 'y':'высоту', 'z':'глубину'}


def alternative(item, size):
    # Один и тот же экземпляр, исходная конфигурация и размер детали.
    known = affordances.read(item)
    if not known or known.effects['through/'+str(size)] is not True:
        return ''
    record, = [e for e in item.active('shape_trial') if e.term==shape_trials.VERSION]
    routes = [shape_trials.decision('through', scan['trials'][str(size)]['through'])
              for scan in record.data['scans']]
    common = set.intersection(*routes)
    for axis, direction in [('x','слева направо'),('z','спереди назад'),('y','по вертикали со смещением')]:
        if axis in common:
            return (' У той же детали есть другой путь — ' + direction +
                    '. Он прошёл проверку на исходной модели без удаления частей.')
    return ''


def explain_path(item, size, report, remove=None):
    status = report['status']
    ids = [i+1 for i in report['blockers']]
    count = len(report['trace'][0]['keep'])
    start = (f'«{item.title}». Проверил на копии прямой путь сверху вниз через центр. '
             f'Сторона квадратной детали — {size} % исходного габарита. ')
    if status not in ('clear','single','joint','no_remainder'):
        reason = {'budget':'Не хватило проб, чтобы выделить все препятствия.',
                  'boundary':'Деталь проходит у самой границы. Не хватает точности.'}
        return start + reason.get(status,'Проверки разошлись. Вывод откладываю.')
    if remove is not None:
        if not 1<=remove<=count:
            return f'В этой модели частей — {count}. Уточни номер.'
        if count==1:
            return start + 'После удаления единственной части не останется модели для сравнения.'
        if status=='clear':
            return start + 'Путь уже свободен.'
        if ids==[remove]:
            return start + f'Без части №{remove} путь открылся. После её возврата он снова закрылся.'
        return start + 'Путь останется закрытым. Его перекрывает часть №' + str(next(i for i in ids if i!=remove)) + '.'
    if status=='clear':
        return start + 'Путь свободен. Прочность и движение в реальности я не проверял.'
    if status=='single':
        return start + (f'Мешает часть №{ids[0]}. Без неё путь открылся. '
                        'Вернул её на место, и проход снова закрылся.')
    if status=='no_remainder':
        if count==1:
            return start + 'Центральный путь перекрыт единственной частью модели.'
        return start + ('Путь закрыт. Каждая часть перекрывает его сама по себе. '
                        'Если убрать все, от модели ничего не останется.')
    labels = ', '.join('№'+str(i) for i in ids)
    return start + (f'Мешают части {labels}. Убрал их вместе, и путь открылся. '
                    'Возврат любой из них снова закрывает проход.')


def explain_link(book, run=True):
    rows = [r for r in book.rows if r['plan']['link']]
    if not rows:
        return 'У меня пока нет связи, которую можно проверить изменением формы.' if run else ''
    owner = rows[-1]['item']
    recorded = any(e.term == cause_memory.model.VERSION+'/link/0' for e in owner.active('cause_result'))
    if not run and (not recorded or not book.link):
        return ''
    report = cause_memory.relation(book.memory, owner.identity)
    if not report:
        return ''
    status = report['status']
    if not book.link and run:
        return 'Эта связь уже опровергнута на исходных моделях. Я сохранил ход проверки.'
    if status=='unstable':
        return 'Не удалось воспроизвести начальное состояние. Вывод отложил.'
    prefix = 'На копии проверил, сохраняется ли связь при изменении одного размера. '
    if status=='counterexample':
        trial = report['trials'][-1]
        change = trial['changed']
        fact = ('Первое свойство изменилось, а второе сохранилось.' if change==['source']
                else 'Второе свойство изменилось, а первое сохранилось.')
        return (f'Уменьшил {DIMS[trial["axis"]]} копии вдвое. ' + fact
                + ' После возврата получил исходный результат. Для изменённой формы это правило не годится.')
    if status=='cochange':
        return prefix + 'Оба свойства изменились вместе. Причиной обоих могло быть само изменение размера.'
    if status=='separated':
        return prefix + 'Один признак изменился отдельно. Это не опровергает одностороннее правило.'
    return prefix + 'Не смог получить однозначное различие. Причина пока не установлена.'


def answer(chat, text, candidates):
    if text in ('это причина или совпадение', 'это причинная связь', 'проверь причину',
                'что будет если изменить форму', 'проверь эту связь на копии',
                'что изменилось на копии', 'как ты проверил причину'):
        return explain_link(Notebook(chat.memory))
    query = re.fullmatch(r'(?:что мешает пройти насквозь|что мешает проходу|какая часть мешает проходу|что перекрывает проход|'
                         r'почему деталь не проходит|свободен ли проход|проверь проход)'
                         r'(?: (?:у|через|в) (.+?))?(?: (?:для детали )?(10|20|40) ?%)?', text)
    edit = re.fullmatch(r'что (?:будет|изменится),? если убрать часть №?(\d{1,3})(?: у (.+))?',text)
    if not query and not edit:
        return None
    label = query[1] if query else edit[2]
    items = candidates(label or '')
    if len(items)!=1:
        return 'Уточни, какую из сохранённых моделей проверить.'
    item = items[0]
    if item.origin['source']['kind'] not in ('display','scene'):
        return 'Для такой проверки нужна сохранённая поверхность предмета.'
    size = int(query[2]) if query and query[2] else 20
    report = cause_memory.route(chat.memory,item.identity,size)
    chat.focus = item.identity
    message = explain_path(item,size,report,int(edit[1]) if edit else None)
    if not edit and report['status'] in ('single','joint','no_remainder'):
        message += alternative(item,size)
    return message
