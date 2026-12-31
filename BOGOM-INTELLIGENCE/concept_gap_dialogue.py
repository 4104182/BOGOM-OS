# SPDX-License-Identifier: AGPL-3.0-only
"""Понятные условия, исходные поля и ограничения новой гипотезы."""


def describe(rule,fields,flags):
    if rule['kind'] in ('regions','composition'):
        import state_dialogue
        return state_dialogue.describe(rule,fields,flags)
    if rule['kind']=='count':
        values = ', '.join(str(i) for i,y in enumerate(rule['table']) if y)
        return 'число выполненных условий ('+', '.join(fields)+') входит в набор {'+values+'}'
    a = feature(rule,fields,flags)
    limit = str(rule['threshold'])
    table = rule['table']
    if len(table)==2:
        return a+(' ≤ ' if table[1] else ' > ')+limit
    from abstraction_dialogue import logic
    names = [a+' ≤ '+limit]+[n for n,b in zip(fields,flags) if b]
    return logic(table,names)[1:-1]


def feature(rule,fields,flags):
    if rule.get('kind')=='count':
        return 'число выполненных условий'
    nums = [n for n,b in zip(fields,flags) if not b]
    a = ' + '.join(n for n,v in zip(nums,rule['weights']) if v>0)
    b = ' + '.join(n for n,v in zip(nums,rule['weights']) if v<0)
    if b:
        a += ' − '+('('+b+')' if ' + ' in b else b)
    if rule['absolute']:
        a = '|'+a+'|'
    return a


def reply(report):
    gap = report['gap']
    status = gap['stage']
    fields = report['fields']
    mode = report['mode']
    flags = [mode=='bits']*len(fields) if '/' not in mode else [k=='b' for k in mode.split('/')[1]]
    if gap.get('expansion'):
        import state_dialogue
        return state_dialogue.reply(report,flags)
    if status=='verified':
        rule = describe(gap['rule'],fields,flags)
        if report['prediction'] is not None:
            word = 'да' if report['prediction'] else 'нет'
            return 'По двум проверкам предполагаю «'+word+'». Условие для «да» — '+rule+'.'
        return 'Новое правило прошло две проверки. Условие для «да» — '+rule+'.'
    prefix = ''
    if gap.get('withdrawn'):
        prefix = 'Прежнее правило отозвал. '
    if status=='test':
        if gap['evidence']:
            return prefix+'Первая проверка совпала с прогнозом. Нужен ещё один пример.'
        if gap.get('previous'):
            return 'Приостановил прежнее правило. Записал прогнозы для двух новых примеров.'
        label = feature(gap['rule'],fields,flags)
        ext = gap.get('extensions')
        if ext and not ext['feature'] and not ext['relation']:
            prefix += 'Для этих примеров пришлось изменить и признак, и связь с другими условиями. '
        return prefix+'Проверю, подходит ли признак «'+label+'». Заранее записал два прогноза.'
    if status=='disagreement':
        return 'Прежняя аналогия и новый способ пока не дают единого ответа. Нужно проверить этот случай.'
    if status=='outside':
        return prefix+'Проверенные признаки не объясняют все примеры. Уточни, какие ещё условия менялись.'
    if status=='no_test':
        return prefix+'Мне не удалось подобрать новую проверку. Вывод отложил.'
    if status=='budget':
        return prefix+'Для поиска нового признака превышен лимит примеров. Вывод отложил.'
    if status=='scope':
        return prefix+'Для такого набора полей пока не умею строить новый признак.'
    if status=='contrast':
        return prefix+'Нужны разные результаты при одинаковых условиях и разных числах.'
    if mode=='bits':
        return prefix+'Проверяю, достаточно ли знать число выполненных условий.'
    start = ('Прежние правила расходятся с примерами. ' if gap['prior'] in ('rejected','inconsistent')
             else 'Готового правила пока нет. ')
    features = gap.get('features',[])
    if len(features)==1:
        return prefix+start+'Проверяю границу для «'+feature(features[0],fields,flags)+'».'
    if len(features) in (2,3):
        return prefix+start+'Сравниваю варианты «'+'», «'.join(feature(m,fields,flags) for m in features)+'».'
    return prefix+start+'Уточняю, какая величина важна и где проходит граница.'
