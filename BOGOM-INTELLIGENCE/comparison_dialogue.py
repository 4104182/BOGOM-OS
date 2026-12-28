# SPDX-License-Identifier: AGPL-3.0-only
"""Уточнение цели и объяснение вывода на тех же виртуальных образцах."""
import secrets

from comparison_language import parse
from learning_goals import ERRORS
from transfer_library import FILE

ORDINAL=('первый','второй','третий')
LABELS={'compression':'сжатию','shift':'боковому сдвигу','balanced':'обоим свойствам',
        'planned':'критерию учебного плана'}
REASONS={'binding':'Не удалось сопоставить замер с образцом.',
         'uncertain':'Показания слишком близки или захваты дают разный порядок.',
         'contradiction':'Контрольный замер вышел за пределы ошибки прогноза.',
         'mismatch':'При повторной проверке порядок изменился.',
         'skill_conflict':'Предварительный отбор исключил победителя.',
         'disagreement':'Приборы расходятся в показаниях.',
         'common_source':'У измерений есть общий источник.',
         'unknown_source':'Не удалось подтвердить все источники измерений.',
         'invalid_measurement':'Есть пропуск или ошибка в показаниях.'}


def geometry(objects,feature):
    if feature=='sizes':
        rows=[' × '.join(f'{v:.2f}' for v in x['size_mm']) for x in objects]
        return 'Ширина, глубина и высота в мм. '+', '.join(
            f'{i+1}) {r}' for i,r in enumerate(rows))+'.'
    axis=2 if feature in ('tallest','shortest') else 0
    values=[round(x['size_mm'][axis],3) for x in objects]
    v=(max if feature in ('tallest','widest') else min)(values)
    if values.count(v)>1:
        return 'При этой точности несколько образцов имеют одинаковый размер.'
    label={'tallest':'Самый высокий','shortest':'Самый низкий',
           'widest':'Самый широкий','narrowest':'Самый узкий'}[feature]
    return f'{label} — {ORDINAL[values.index(v)]} образец, {v:.3f} мм.'


def describe(report,detail=False):
    axis=report['criterion']
    n=len(report['objects'])
    phrase='два образца' if n==2 else 'три образца'
    text=f'На виртуальном стенде сравнил {phrase} по {LABELS[axis]}. '
    if report['choice'] is None:
        return text+REASONS.get(report['reason'],'Не хватает надёжных измерений.')+' Выбор отложил.'
    i=report['choice']
    text+=('Меньше сжался ' if axis=='compression' else
           'Меньше сместился ' if axis=='shift' else 'Меньше изменился ')+ORDINAL[i]+'.'
    if detail:
        text+=' Сначала сделал прогноз. Два прибора на каждом из трёх захватов подтвердили выбор.'
        if report['intervals_mm']:
            text+=' Диапазоны замеров по порядку, мм — '+', '.join(
                f'{a:.3f}–{b:.3f}' for a,b in report['intervals_mm'])+'.'
        if report['skill_checked']:
            text+=' Проверил также предварительный отбор.'
    return text


def answer(brain,raw):
    previous=getattr(brain,'comparison_context',None)
    pending=getattr(brain,'comparison_pending',None)
    brain.comparison_context=brain.comparison_pending=None
    goal=parse(raw,pending=bool(pending),context=bool(previous))
    if not goal:
        return None
    kind=goal['action']
    if kind=='cancel':
        return 'Отменил сравнение.'
    if kind=='compare':
        if pending:
            for field in ('criterion','count'):
                if not goal[field]:
                    goal[field]=pending.get(field)
        if not goal['criterion'] or not goal['count']:
            brain.comparison_pending=goal
            return ('Сравнить два или три виртуальных образца?' if not goal['count'] else
                    'Что сравнить на виртуальном стенде — сжатие, боковой сдвиг или оба свойства?')
    if not (brain.folder/FILE).exists():
        return 'На стенде ещё нет проверенных правил для сравнения.'
    try:
        session=brain.comparisons(brain.folder,enabled=brain.goals.allowed)
        if kind=='compare':
            report=session.run(10**9+secrets.randbelow(10**9),goal['count'],goal['criterion'])
        elif not previous:
            report=session.latest()
            if not report:
                return 'Сохранённых сравнений пока нет.'
        else:
            series,prior=previous
            axis=goal['criterion'] if kind=='refine' else prior
            report=session.revisit(series,axis,historical=kind in ('why','recall','geometry'))
        brain.comparison_context=(report['series'],report['criterion'])
        if kind=='geometry':
            return geometry(report['objects'],goal['criterion'])
        prefix={'recall':'По записи последнего сравнения. ',
                'repeat':'Перепроверил сохранённые замеры без новых проб. ',
                'refine':'На тех же образцах. '}.get(kind,'')
        return prefix+describe(report,kind in ('why','recall'))
    except InterruptedError:
        return 'Обучение на паузе. Пробы не запускаю.'
    except ERRORS:
        return 'Не могу подтвердить условия этого сравнения. Выбор отложил.'
