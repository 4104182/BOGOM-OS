# SPDX-License-Identifier: AGPL-3.0-only
"""Объяснение найденных отношений. Слова не участвуют в выборе решения."""
from itertools import combinations

from abstraction_rules import bits, split
from semantic_memory import key


def logic(table,args):
    n = len(args)
    if sum(table)==1 and table[-1]:
        return '('+' и '.join(args)+')'
    if not table[0] and all(table[1:]):
        return '('+' или '.join(args)+')'
    if n==2 and table[1]==table[2] and table[0]==table[3] and table[0]!=table[1]:
        return '('+args[0]+(' ≠ ' if table[1] else ' = ')+args[1]+')'
    for k in range(2,n):
        for g in combinations(range(n),k):
            pair = split(table,g)
            if pair:
                part = logic(pair[0],[args[i] for i in g])
                return logic(pair[1],[part]+[a for i,a in enumerate(args) if i not in g])
    # Для произвольной функции показываем более короткую из двух точных таблиц.
    state = sum(table)<=len(table)//2
    cases = [''.join(str(int(v)) for v in x) for x,y in zip(bits(n),table) if y==state]
    return ('(' + ', '.join(args) + (' входит в ' if state else ' вне ') +
            '{'+', '.join(cases)+'})')


def numeric(weights,args,op):
    def side(sign):
        return ' + '.join(('2 × ' if abs(k)==2 else '')+a
                          for k,a in zip(weights,args) if sign*k>0)
    return '('+side(1)+' '+op+' '+side(-1)+')'


def expression(plan):
    steps = {}
    for step in plan['steps']:
        rule = step['rule']
        args = [a['field'] if 'field' in a else steps[a['step']] for a in step['args']]
        if rule['kind']=='table':
            text = logic(rule['values'],args)
        else:
            text = numeric(rule['values'],args,'≥' if rule['kind']=='ge' else '>')
        steps[step['number']] = text
    return steps[len(steps)][1:-1]


def inventory(api,subject):
    # Привязка по названию нужна только для объяснения уже найденного понятия.
    details = []
    for entry in api.concepts():
        for origin in entry['origins']:
            if key(origin['title'])!=key(subject):
                continue
            fields = origin['fields']
            if 'controls' in origin:
                from concept_gap_dialogue import describe
                details.append((-1,describe(entry['rule'],fields,origin['flags'])))
                continue
            for side,group in origin['path']:
                inside = [fields[i] for i in group]
                outside = [a for i,a in enumerate(fields) if i not in group]
                fields = ['результат группы',*outside] if side=='outer' else inside
            ordered = [fields[origin['order'].index(i)] for i in range(len(fields))]
            rule = entry['rule']
            if rule['kind']=='table':
                text = logic(rule['values'],ordered)
            else:
                text = numeric(rule['values'],ordered,'по сравнению с')
            details.append((len(origin['path']),text[1:-1]))
    if not details:
        return 'Из этих примеров пока не удалось выделить отдельное правило.'
    return 'Нашёл такие связи в задаче «'+subject+'» — '+', '.join(
        text for _,text in sorted(set(details))[:6])+'.'


def reply(report):
    status = report['status']
    if status=='budget':
        return 'Не успел перебрать все варианты в пределах бюджета. Вывод отложил.'
    if status=='rejected':
        return 'Ни один из проверенных способов объединить правила не объясняет все примеры.'
    if status=='no_source':
        return 'Пока не нашёл в памяти правил, из которых можно собрать решение.'
    count = report['variants']
    if status=='ambiguous':
        text = f'Осталось несколько вариантов ({count}). Пока отложу вывод.'
        if not report.get('question'):
            text += ' На доступных примерах мне пока не удалось их разделить.'
    elif status=='hypothesis':
        text = 'По аналогии предполагаю «'+('да' if report['prediction'] else 'нет')+'».'
    else:
        text = 'Нашёл подходящее правило.'
    if status!='ambiguous':
        plan = report['program']
        ids = {step['concept'] for step in plan['steps']}
        sources = sorted({o['title'] for c in report['concepts'] if c['concept'] in ids
                          for o in c['origins']})
        text += (' Один из вариантов для «да» — ' if count>1 else ' Условие для «да» — ')+expression(plan)+'.'
        text += ' Основания — '+', '.join('«'+s+'»' for s in sources[:4])+'.'
        if count>1:
            text += ' Другие подходящие правила дают здесь тот же ответ.'
        if any(s['rule']['kind']!='table' for s in plan['steps']):
            text += ' Предполагаю, что дополнительный запас не требуется.'
    if status=='hypothesis':
        text += ' Это предположение нужно проверить.'
    return text
