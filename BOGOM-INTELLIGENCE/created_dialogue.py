# SPDX-License-Identifier: AGPL-3.0-only
"""Доступ к проверенным программам без отправки команд устройствам."""
import secrets

from horizon_dialogue import COMPARE
from learning_goals import ERRORS,NAMES
from skill_library import Skills,FILE,RUNNING,scope

ASK=('какие навыки ты создал','какой навык ты создал','покажи созданные навыки',
     'чему ты научился сам','как ты создал этот навык','покажи новый навык')
TRIPLE=('сравни три предмета на виртуальном стенде','выбери из трех предметов на виртуальном стенде')
UNDO=('отмени последний созданный навык','отмени новый навык')
ACTIONS={'p':'прижать','s':'сдвинуть','r':'разгрузить'}


def explain(s):
    if s['stage'] in RUNNING:
        return {'proposed':'Составил варианты проверки, сравниваю их на новых предметах.',
                'frozen':'Зафиксировал выбранный способ. Проверяю его на парах предметов.',
                'checked':'Проверка на парах завершена. Теперь проверяю выбор из трёх.'}[s['stage']]
    if not s['active']:
        return {'withdrawn':'Вернулся к предыдущему способу. История проверок сохранена.',
                'rejected':'Новый способ не прошёл контроль. Сохранил прежний.',
                'unresolved':'Пока не нашёл способа лучше прежнего.',
                'deferred':'Недостаточно независимых данных или бюджета. Проверку отложил.'}[s['stage']]
    active=s['active']
    checks=active['results']
    words=[' → '.join(ACTIONS[k] for k in w) for w in active['program']['rule']['words']]
    total=sum(r['cases'] for r in checks)
    early=sum(r['solved'] for r in checks)
    errors=sum(r['wrong'] for r in checks)
    refusals=sum(r['abstained'] for r in checks)
    return ('Научился предварительно отбирать предметы перед подробной проверкой. '
            f"Первый механизм — {NAMES[active['body']]}. Пробы — "+', '.join(words)+'. '
            f"Из {total} задач на виртуальном стенде сразу решил {early}. "
            f"За всю проверку ошибок — {errors}, отказов — {refusals}. "
            "При сомнении сравниваю оставшиеся предметы прежним способом.")


def answer_skills(brain,raw,normalized):
    text=normalized.replace('ё','е')
    if text not in ASK+TRIPLE+UNDO+COMPARE or any(ch in raw for ch in '«»"“”'):
        return None
    if text not in ASK and '?' in raw:
        return 'Для изменения навыка или проверки нужна прямая команда без вопросительного знака.'
    try:
        if not (brain.folder/FILE).exists():
            if text in COMPARE:
                return None
            return 'Жду проверки долгосрочного плана. Новых навыков в журнале пока нет.'
        j=Skills(brain.folder)
        if text in UNDO:
            return ('Отменил последний созданный навык. История сохранена.' if j.undo()
                    else 'Нет активного навыка для отмены.')
        s=j.read()
        plan=j.horizon.read()
        if text in ASK:
            if not s or not plan or s['scope']!=scope(plan):
                return 'Условия изменились. Прежний навык требует повторной проверки.'
            return explain(s)
        if text in COMPARE and not (s and s['active']):
            return None
        if not brain.goals.allowed() or j.horizon.course.read()['paused']:
            return 'Самостоятельное обучение на паузе. Пробы не запускаю.'
        r=j.compare(10**9+secrets.randbelow(10**9),3 if text in TRIPLE else 2)
        if r['status']=='conflict':
            return 'На виртуальном стенде новый отбор подвёл. Отозвал его и сохранил результат проверки.'
        if r['status']=='defer' or r['choice'] is None:
            return 'На виртуальном стенде не хватило оснований для уверенного выбора. Отложил решение.'
        which=('первый','второй','третий')[r['choice']]
        verdict='Выбор подтвердился.' if r['verified'] else 'Контроль не подтвердил прогноз.'
        return (f"На виртуальном стенде выбрал {which} предмет. {verdict} "
                f"Действий для прогноза — {r['actions']}, вместе с контролем — {r['checked_cost']}.")
    except ERRORS:
        return 'Не смог проверить навык или его условия. Применение отложил.'
