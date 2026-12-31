# SPDX-License-Identifier: AGPL-3.0-only
"""Уточнение условий задачи. Ответ действует только внутри текущего разбора."""
import re

from information_memory import Information


NAME = r'[«"]([^»"]{1,80})[»"]'
NEED = re.compile(r'(?:какой информации (?:тебе )?не хватает|что (?:еще )?нужно (?:узнать|уточнить)|что (?:тебе )?нужно знать) (?:для решения задачи|для задачи|в задаче) '+NAME+r'(?:,? если (.+))?')
COMPARE = re.compile(r'как (?:можно )?(?:различить|отличить) '+NAME+' (?:и|от) '+NAME+' в задаче '+NAME)
PARTIAL = re.compile(r'в задаче '+NAME+r'[:,]? (.+)')
VALUE = re.compile(r'([\w][\w -]{0,47}?)(?:\s*=\s*|\s+)(да|нет)')


def word(v):
    return 'да' if v else 'нет'


def describe(report):
    status = report['status']
    if status=='contrast':
        a,b = report['tests']
        return ('Проверю обе версии без изменений. ' if report['context']=='□' else
                'Подставлю каждый вариант вместо □ в «'+report['context']+'». ')+(
                'По изученному правилу ожидаю для «'+a['expression']+'» ответ «'+word(a['expected'])+
                '», для «'+b['expression']+'» — «'+word(b['expected'])+'». Это прогноз.')
    if status=='ask':
        return (f"Уточни условие «{report['question']}». Оно выполняется? "
                'Ответь «Уточнение — да» или «Уточнение — нет».')
    if status=='resolved':
        return 'По имеющимся примерам ответ «'+word(report['answer'])+'». Других уточнений не нужно.'
    if status=='missing_example':
        field = ', '.join(k+' = '+word(v) for k,v in report['missing'].items())
        return 'Не хватает результата для такого примера — '+field+'.'
    return {
        'unknown':'У меня пока нет примеров этой задачи.',
        'unsupported':'Для такого уточнения нужны условия со значениями «да» и «нет».',
        'wrong_fields':'Такого условия нет в примерах задачи.',
        'conflict':'В примерах противоречие. Сначала нужно его разрешить.',
        'unverified':'Пока нет проверенного правила для сочетаний в этой задаче.',
        'unknown_part':'В этих выражениях есть незнакомые части.',
        'same_state':'В изученном правиле эти части ведут себя одинаково. Нужен пример, где они различаются.',
        'length':'Проверка выходит за изученную длину выражений.',
        'search_limit':'Поиск достиг лимита. Достаточность сведений пока не установлена.',
    }.get(status,'Доступных сведений пока недостаточно.')


def answer(conversation,text,command,prior):
    api = Information(conversation.memory)

    def present(name,report):
        if report['status']=='ask':
            conversation.clarification = (name,report)
        return describe(report)

    follow = re.fullmatch(r'уточнение\s*[—–-]?\s*(да|нет)',text)
    if follow:
        if not prior or not command:
            return 'Сейчас нет открытого уточнения. Укажи задачу и её условия.'
        name,old = prior
        known = dict(old['given'])
        known[old['question']] = follow[1]=='да'
        report = api.missing(name,known)
        if old['basis']!=report.get('basis'):
            return 'Примеры изменились. Нужно заново уточнить условия задачи.'
        return present(name,report)
    pair = COMPARE.fullmatch(text)
    if pair:
        return describe(api.contrast(pair[3],pair[1],pair[2]))
    need = NEED.fullmatch(text)
    partial = not need and not command
    if partial:
        need = PARTIAL.fullmatch(text)
    if not need:
        return None
    known = {}
    if need[2]:
        for part in need[2].split(','):
            match = VALUE.fullmatch(part.strip())
            if not match or match[1] in known:
                if partial:
                    return None
                return 'Перечисли разные условия через запятую, у каждого укажи «да» или «нет».'
            known[match[1]] = match[2]=='да'
    report = api.missing(need[1],known)
    if partial and len(report.get('remaining',()))<=1:
        return None
    return present(need[1],report)
