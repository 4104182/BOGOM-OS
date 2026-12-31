# SPDX-License-Identifier: AGPL-3.0-only
"""Объяснения по примерам, на которых понадобилось новое различие."""


def word(value):
    return 'да' if value else 'нет'


def describe(rule,fields,flags):
    if rule['kind']=='composition':
        operations = ', '.join(sorted(rule['join']))
        noun = 'состояния' if 2<=len(rule['answers'])<=4 else 'состояний'
        return (f"различаю {len(rule['answers'])} {noun} при сочетании частей "
                f"через «{operations}». Проверял схемы длиной до {rule['horizon']} элементов")
    from concept_gap_dialogue import feature
    names = [name for name,flag in zip(fields,flags) if flag]
    states = []
    for lo,hi,k in rule['ranges']:
        row = rule['profiles'][k]
        section = str(lo) if lo==hi else f'от {lo} до {hi}'
        if all(row) or not any(row):
            condition = word(row[0])
        elif len(names)==1:
            condition = 'да при «'+names[0]+' = '+word(row[1])+'»'
        else:
            from abstraction_dialogue import logic
            condition = 'да, если '+logic(row,names)[1:-1]
        states.append(section+' → '+condition)
    return 'для «'+feature(rule,fields,flags)+'» получил '+', '.join(states)


def explain(details):
    if details['method']=='regions':
        if 'intervals' in details:
            return (f"Один порог не подошёл. Получилось диапазонов — {details['intervals']}, "
                    f"разных вариантов ответа при смене условий — {details['sizes'][-1]}. ")
        return 'Один порог не объясняет все примеры. '
    if details['distinctions']:
        diff = details['distinctions'][0]
        a,b = diff['parts']
        x,y = diff['wholes']
        return (f"Для «{a}» и «{b}» ответ одинаковый. Но «{x}» даёт «{word(diff['after'][0])}», "
                f"а «{y}» — «{word(diff['after'][1])}». Поэтому эти части нужно различать. ")
    return ''


def reply(report,flags):
    gap = report['gap']
    details = gap['expansion']
    stage = gap['stage']
    scheme = details['method']=='composition'
    prefix = 'Прежнее правило отозвал. ' if gap.get('withdrawn') else ''
    if stage=='verified':
        rule = describe(gap['rule'],report['fields'],flags)
        if report['prediction'] is not None:
            return 'Предполагаю «'+word(report['prediction'])+'». Я '+rule+'.'
        return (explain(details)+f"Новые проверки пройдены ({gap['required']}). Я "+rule+'.')
    if stage=='test':
        passed = len(gap['evidence'])
        if passed:
            return f"Прогноз подтвердился. Совпало {passed} из {gap['required']}. Продолжу проверку."
        if gap.get('previous'):
            prefix = 'Приостановил прежнее правило. '
        return prefix+explain(details)+f"Заранее записал прогнозы для новых проверок ({gap['required']})."
    if stage=='out_of_scope':
        return ('Эта схема длиннее проверенных или содержит незнакомые части. Нужен её результат.'
                if scheme else 'Значение вне изученного диапазона. Нужен пример с известным ответом.')
    if stage=='state_limit':
        return prefix+('Различил больше шести состояний. Я пока могу хранить в правиле до шести.'
                       if scheme else 'Нужно больше шести диапазонов. Вывод отложил.')
    if stage=='distinguish':
        return prefix+('Проверяю, какие части взаимозаменяемы.' if scheme else
                                         'Проверю, где меняется результат.')
    return prefix+{
        'contrast':'Дай примеры сочетания частей с разными результатами.',
        'no_test':'Мне не удалось подобрать достаточную проверку. Вывод отложил.',
        'budget':'Достиг лимита поиска. Пока не знаю, достаточно ли этих данных.',
        'outside':'Варианты сравнения противоречат примерам. Нужны дополнительные условия.',
        'length':'Для различения нужна более длинная схема, чем могу проверить.',
        'disagreement':'Два способа дают разные прогнозы. Нужна проверка именно этого случая.',
        'scope':'Поддерживаю до шести видов элементов и трёх операций в одной задаче.',
    }.get(stage,'Вывод отложил.')
