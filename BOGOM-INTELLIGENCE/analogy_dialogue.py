# SPDX-License-Identifier: AGPL-3.0-only
"""Короткие примеры и вопросы о переносе. Разбор не знает ни названий задач, ни правил."""
import re

import abstraction_dialogue as layers
import concept_gap_dialogue as gaps

from analogy_memory import Analogies, same_basis


TITLE = r'[«"]([^»"]{1,80})[»"]'
METHOD = re.compile(r'(?:как ты изменил способ решения задачи|почему ты изменил способ решения задачи|как ты научился решать задачу|найди новый способ (?:решить задачу|для задачи)) '+TITLE)
RETEST = re.compile(r'перепроверь (?:понятие|правило) (?:для задачи|в задаче) '+TITLE)
NEED = re.compile(r'(?:какого понятия (?:тебе )?не хватает (?:для решения задачи|для задачи|в задаче)|чего (?:тебе )?не хватает (?:для решения задачи|для задачи|в задаче)|как проверить новое понятие в задаче) '+TITLE)
DISCOVERED = re.compile(r'(?:какие (?:понятия|правила) ты (?:выделил|вывел) из задачи) '+TITLE)
QUERY = re.compile(r'(?:из чего состоит решение задачи|как ты объединил знания для задачи|какая аналогия у задачи|найди аналогию для задачи|как проверить аналогию (?:для задачи|в задаче)) '+TITLE)
EXAMPLE = re.compile(r'(?:(исправь) (?:пример )?)?(?:в задаче|задача|пример) '+TITLE+r'[:,]? (.+)')
FIELD = re.compile(r'([\w][\w -]{0,47}?)(?:\s*=\s*|\s+)(да|нет|-?[0-9]{1,9})')
HELP = 'Укажи от двух до шести разных полей. Можно сочетать «да» и «нет» с двумя или более целыми числами. В конце примера добавь «— да» или «— нет».'
REVIEW = {
    'corrected':'Исправил этот пример. Прежняя запись осталась в истории.',
    'conflict':'Раньше для этих условий был другой ответ. Выводы по задаче отложил. Для уточнения начни с «Исправь пример».',
    'repeat':'Такой пример уже есть.',
    'missing':'У меня нет такого примера для исправления.',
    'added':'Запомнил пример.',
    'confirmed':'В этом примере прогноз по аналогии подтвердился. Запомнил результат.',
    'refuted':'Мой прогноз по аналогии оказался ошибочным. Запомнил результат и пересмотрю связь.',
    'outdated':'Запомнил результат. После прогноза его основания изменились.',
}


def word(v):
    return ('да' if v else 'нет') if type(v) is bool else str(v)


def describe(report):
    rules = report['rules']
    names = report['fields']
    if not rules:
        return ''
    origins = {o['source'] for r in rules for o in r['origins']}
    titles = [report['sources'][i]['title'] for i in sorted(origins)]
    connection = 'Похоже на ' + ', '.join('«'+t+'»' for t in titles[:3])
    if len(titles)>3:
        connection += ' и ещё '+str(len(titles)-3)+' задач'
    if len(origins)==1:
        orders = {tuple(map(tuple,p)) for r in rules for o in r['origins'] for p in o['orders']}
        old = report['sources'][next(iter(origins))]['fields']
        if len(orders)==1:
            connection += '. Роли совпадают так — ' + ', '.join(
                a+' ↔ '+' + '.join(names[i] for i in group) for a,group in zip(old,next(iter(orders))))
        else:
            connection += '. Однозначно сопоставить все роли пока нельзя'
    eqs = {tuple(r['values']) for r in rules}
    if report['mode']=='numbers' and len(eqs)==1:
        coefficients = next(iter(eqs))
        def side(sign):
            return ' + '.join(('2 × ' if abs(k)==2 else '')+name
                              for k,name in zip(coefficients,names) if k*sign>0)
        op = '>' if rules[0]['kind']=='gt' or len(rules)>1 else '≥'
        connection += '. Ожидаю «да», если ' + side(1)+' '+op+' '+side(-1)
        if len(rules)>1:
            connection += '. Что происходит при равенстве, пока не знаю'
        elif all(o['alternate'] for o in rules[0]['origins']):
            connection += '. Здесь при равенстве ответ другой, чем в исходной задаче'
    if report['mode']=='bits' and len(eqs)==1:
        table = next(iter(eqs))
        if sum(table)==1 and table[-1]:
            connection += '. Для «да» нужны все условия вместе'
        elif not table[0] and all(table[1:]):
            connection += '. Достаточно одного из условий'
    return connection+'. '


def check_question(report):
    if not report['question']:
        return ''
    if report['mode']=='expression':
        return ' Какой ответ у схемы «'+report['question']['схема']+'»?'
    fields = ', '.join(k+' = '+word(v) for k,v in report['question'].items())
    if 'gap' in report and any(type(v) is int and v<0 for v in report['question'].values()):
        return ' Если отрицательные значения допустимы, какой будет результат, если '+fields+'?'
    return ' Какой будет результат, если '+fields+'?'


def reply(report):
    status = report['status']
    if status=='unknown':
        return 'Сначала нужны примеры этой задачи с известным результатом.'
    if status=='conflict':
        return REVIEW['conflict']+check_question(report)
    if 'gap' in report:
        return gaps.reply(report)+check_question(report)
    if status not in ('observed','need_contrast') and 'variants' in report:
        return layers.reply(report)+check_question(report)
    if status=='observed':
        return 'В этом примере уже записан ответ «'+word(report['prediction'])+'».'
    if status=='hypothesis':
        guess = 'По аналогии предполагаю «'+word(report['prediction'])+'». '+describe(report)
        margin = report['margin']
        if margin and not margin['stable']:
            return guess+'Если нужен другой запас, ответ может измениться.'+check_question(report)
        return guess+'Это ещё нужно проверить.'
    message = {
        'inconsistent':'Ни одно из моих числовых правил не объясняет все примеры.',
        'no_source':'В памяти пока нет подходящей задачи для переноса.',
        'rejected':'Имеющиеся аналогии расходятся с примерами этой задачи.',
        'need_contrast':'Мне нужны примеры с разными результатами.',
        'ambiguous':'Осталось несколько вариантов. Пока отложу вывод.',
        'mapped':'Нашёл возможное общее правило.',
    }[status]
    if status in ('mapped','ambiguous'):
        message = describe(report)+message
    return message+check_question(report)


def answer(memory,text,command,conversation=None,previous=None):
    api = Analogies(memory)

    def present(name,report):
        result = reply(report)
        if (conversation is not None and report.get('question') and
                ('gap' in report or ('variants' in report and report['status'] in ('ambiguous','mapped')))):
            conversation.check_example = (name,report)
            if report['status']=='ambiguous' or 'gap' in report:
                result += ' Можно ответить «Ответ на проверку — да» или «Ответ на проверку — нет».'
        return result

    def store(name,values,outcome,correct=False):
        result = api.teach(name,values,outcome,correct=correct)
        if result in ('added','corrected','refuted'):
            report = api.predict(name)
            if (report['status'] in ('mapped','ambiguous','budget') or
                    ('gap' in report and (report.get('question') or report['gap'].get('withdrawn')))):
                return REVIEW[result]+' '+present(name,report)
        return REVIEW[result]

    follow = re.fullmatch(r'ответ на проверку\s*[—–-]?\s*(да|нет)',text)
    if follow:
        if not command or not previous:
            return 'Сейчас нет открытой проверки. Укажи задачу и условия примера.'
        name,prior = previous
        values = dict(zip(prior['fields'],prior['inputs'])) if prior['inputs'] else None
        if not same_basis(prior,api.predict(name,values,record=False)):
            return 'Условия проверки изменились. Запроси новый пример для уточнения.'
        return store(name,prior['question'],follow[1]=='да')
    renew = RETEST.fullmatch(text)
    if renew and command:
        return present(renew[1],api.recheck(renew[1]))
    need = NEED.fullmatch(text) or METHOD.fullmatch(text)
    if need:
        report = api.predict(need[1])
        if report['status']=='conflict':
            return (REVIEW['conflict']+' Стоит проверить, каким ещё условием различались эти случаи.'
                    +check_question(report))
        return present(need[1],report)
    details = DISCOVERED.fullmatch(text)
    if details:
        return layers.inventory(api,details[1])
    query = QUERY.fullmatch(text)
    if query:
        return present(query[1],api.predict(query[1]))
    match = EXAMPLE.fullmatch(text)
    if not match:
        return None
    correct,name,rest = match.groups()
    outcome = re.search(r'\s+[—–-]\s*(да|нет)$',rest)
    if outcome and not command:
        return 'Вопрос не запишу как пример. Для прогноза оставь только исходные условия.'
    if outcome:
        rest = rest[:outcome.start()]
    elif correct or command:
        return HELP
    scheme = re.fullmatch(r'схема(?:\s*=\s*|\s+)([^,]+)',rest)
    if scheme:
        values = {'схема':scheme[1]}
        try:
            if outcome:
                return store(name,values,outcome[1]=='да',bool(correct))
            return present(name,api.predict(name,values))
        except ValueError as exc:
            if str(exc)=='different task schema':
                return 'В этой задаче уже были другие поля. Дай новой задаче другое имя.'
            if str(exc) in ('invalid expression','expression too long'):
                return 'Запиши один элемент или сочетание в скобках, например «схема (а затем б)». До 31 элемента.'
            raise
    values = {}
    for part in rest.split(','):
        pair = FIELD.fullmatch(part.strip())
        if not pair or pair[1] in values:
            return HELP
        values[pair[1]] = pair[2]=='да' if pair[2] in ('да','нет') else int(pair[2])
    if not 2<=len(values)<=6 or sum(type(v) is int for v in values.values())==1:
        return HELP
    try:
        if outcome:
            return store(name,values,outcome[1]=='да',bool(correct))
        return present(name,api.predict(name,values))
    except ValueError as exc:
        if str(exc)=='different task schema':
            return 'В этой задаче уже были другие поля или типы значений. Уточни условия либо дай новой задаче другое имя.'
        raise
