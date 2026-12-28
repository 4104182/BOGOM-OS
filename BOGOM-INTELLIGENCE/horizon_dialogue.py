# SPDX-License-Identifier: AGPL-3.0-only
"""Ответы по журналу долгосрочных целей. Сравнение только в виртуальной ячейке."""
import secrets

from learning_goals import NAMES,ERRORS
from long_term import FILE,Horizon,identity
from skill_composition import dependencies

ASK=('какая у тебя долгосрочная цель','какие у тебя долгосрочные цели','покажи долгосрочную цель',
     'покажи долгосрочный план','покажи подзадачи','зачем тебе эта цель','какая твоя долгосрочная цель')
SKILLS=('какие навыки ты объединил','как ты объединяешь навыки','что дал долгосрочный план',
        'как идет долгосрочное обучение')
COMPARE=('сравни два предмета на виртуальном стенде','проверь объединение навыков')
FOCUS={'balanced':'Одинаково учитываю обе величины.', 'compression':'Сейчас важнее сжатие.',
       'shift':'Сейчас важнее боковой сдвиг.'}


def describe(s):
    goal=s['goal']
    milestone=s['milestones']
    need=goal['criteria']['cycles']
    intro=('Моя долгосрочная цель — научиться выбирать из двух предметов тот, который под нагрузкой '
           'меньше меняет форму и смещается на разных виртуальных захватах. '+FOCUS[goal['target']]+
           f" Хочу сэкономить не меньше {100*goal['criteria']['saving']:.1f}% действий без новых ошибок "
           f"от сокращения проверок. Подтверждений после обновления опыта — {milestone} из {need}.")
    if s['status']=='deferred':
        message={'budget':'Исчерпал бюджет проверок.', 'shared_source':'Обнаружил общий источник данных.',
                 'changed_response':'Отклик изменился.', 'missing_skill':'Не хватает проверенного прогноза.',
                 'no_gain':'Пока не нашёл достаточно выгодного сочетания.',
                 'regression':'На новых предметах сочетание не прошло проверку.'}
        return intro+' '+message[s['reason']]+' Отложил выбор до новых данных.'
    if s['status']=='working':
        tasks=[]
        for item in dependencies(s):
            name=item['name']
            if name.startswith('probe/'):
                tasks.append('проверить прогнозы для механизма «'+NAMES[name[6:]]+'»')
            else:
                tasks.append({'compose':'выбрать порядок измерений','check':'проверить новые пары',
                              'transfer':'изменить важность свойств и повторить проверку'}[name])
        return intro+' Осталось '+', затем '.join(tasks)+'.'
    note='Цель подтверждена.' if milestone>=need else 'Жду новых наблюдений для повторной проверки.'
    return intro+' '+note


def result(s):
    if s['status']!='verified':
        return describe(s)
    route=s['route']
    first=', '.join(NAMES[b] for b in route['order'][:route['prefix']])
    tests=[s['validation'],s['transfer']]
    def count(k):
        return sum(t[k] for t in tests)
    return ('Объединил прогнозы сжатия и сдвига. Сначала проверяю '+first+
            f". Если результат неоднозначен, подключаю остальные захваты. На {count('pairs')} парах "
            f"верных выборов — {count('correct')}, ошибок — {count('wrong')}, отказов — {count('deferred')}. "
            f"Понадобилось бы {count('actions')} действий вместо {count('baseline')}. "
            f"На построение и проверку плана потратил {s['total']} виртуальных действий.")


def respond_horizon(brain,raw,normalized):
    text=normalized.replace('ё','е')
    if text not in ASK+SKILLS+COMPARE or any(c in raw for c in '«»"“”'):
        return None
    if text in COMPARE and '?' in raw:
        return 'Для проверки на стенде нужна прямая команда без вопросительного знака.'
    try:
        if not (brain.folder/FILE).exists():
            return 'Сначала нужны результаты учебных целей. Скажи «Запусти самостоятельное обучение».'
        journal=Horizon(brain.folder)
        state=journal.read()
        course=journal.course.read()
        if not state or course['queue'] or state['source']!=identity(course):
            return 'Опыт меняется. Пересмотрю зависимые подзадачи после текущего раунда.'
        if text in COMPARE:
            if course['paused'] or not brain.goals.allowed() or state['status']!='verified':
                return 'Сравнение пока недоступно. Проверь долгосрочный план и состояние обучения.'
            report=journal.compare(10**9+secrets.randbelow(10**9))
            if report['choice'] is None:
                return 'На виртуальном стенде не смог уверенно различить два предмета. Выбор отложил.'
            pick=('первый','второй')[report['choice']]
            check='Выбор подтвердился.' if report['verified'] else 'Контроль не подтвердил прогноз.'
            return (f"На виртуальном стенде выбрал {pick} предмет. {check} Для прогноза использовал "
                    f"{report['actions']} действий, вместе с проверкой — {report['total_with_checks']}.")
        prefix='Обучение на паузе. ' if course['paused'] else ''
        return prefix+(result(state) if text in SKILLS else describe(state))
    except ERRORS:
        return 'Не смог проверить основания долгосрочного плана. Решение отложено.'
