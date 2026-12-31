# SPDX-License-Identifier: AGPL-3.0-only
"""Два источника задач для одного поиска. Вопросы не добавляют примеры."""
from itertools import product

from analogy_memory import examples, rows, task
from concept_learning import current
from information_search import Channel, Model, Step, plan
from semantic_memory import digest, key
from state_search import length, parse, show, state


def issue(status):
    return dict(status=status,answer=None,executable=False)


def basis(memory,name):
    item = memory.get(digest(task(name)))
    facts = examples(item)
    if not facts:
        return None,issue('unknown')
    if any(e.data['review']=='conflict' for e in facts):
        return None,issue('conflict')
    return item,facts


def missing(memory,name,known,costs,budget):
    """Перебираем и невстреченные комбинации. Пропущенная строка не означает «нет»."""
    item,facts = basis(memory,name)
    if not item:
        return facts
    schema = facts[0].data
    if schema['mode']!='bits':
        return issue('unsupported')
    fields = schema['fields']
    prices = {} if costs is None else costs
    if (type(known) is not dict or type(prices) is not dict or
            any(type(x) is not bool for x in known.values()) or
            any(type(k) is not str for k in known)):
        raise ValueError('invalid conditions')
    given = {key(k):v for k,v in known.items()}
    if len(given)!=len(known) or not set(given).union(prices)<=set(fields):
        return issue('wrong_fields')
    table = rows(facts)
    cases = list(product(*[(given[k],) if k in given else (False,True) for k in fields]))
    channels = tuple(Channel(k,k,tuple((int(x[j]),)*2 for x in cases),
                             1 if prices.get(k) is None else prices[k],prices.get(k,1) is not None)
                     for j,k in enumerate(fields) if k not in given)
    model = Model(item.origin['source']['task'],tuple(table.get(x) for x in cases),channels)
    report = plan(model,budget=budget)
    def example(i):
        return dict(values=dict(zip(fields,cases[i])),result=model.answers[i])
    report.update(basis=[e.number for e in facts],given=given,
                  examples=[example(i) for i in report.get('witness',[])])
    if report['status']=='ask':
        report['question'] = report['program']['channel']
    if report['status']=='missing_example':
        report['missing'] = example(0)['values']
    return report


def contrast(memory,name,left,right,budget):
    """Составить различающий контекст из самой выученной таблицы переходов."""
    item,facts = basis(memory,name)
    if not item:
        return facts
    review = current(item,facts)
    if not review or review['stage']!='verified' or review['rule']['kind']!='composition':
        return issue('unverified')
    rule = review['rule']
    try:
        parts = [parse(key(x)) for x in (left,right)]
        a,b = (state(rule,x) for x in parts)
    except (ValueError,KeyError):
        return issue('unknown_part')
    room = rule['horizon']-max(map(length,parts))
    if room<0:
        return issue('length')
    if a==b:
        return issue('same_state')
    channel = Channel('ответ','правило',tuple((int(y),)*2 for y in rule['answers']))
    steps,attachments = [],{}
    for op,t in sorted(rule['join'].items()):
        for j,expr in enumerate(rule['examples']):
            other = parse(expr)
            for side,next_ids in [('слева',tuple(t[j])),('справа',tuple(row[j] for row in t))]:
                code = f'{side} {op} {j}'
                steps.append(Step(code,next_ids,length(other)))
                attachments[code] = (op,other,side)
    model = Model(item.origin['source']['task'],tuple(i==b for i in range(len(rule['answers']))),
                  (channel,),tuple(steps),depth=len(rule['answers'])-1)
    report = plan(model,remaining=sorted([a,b]),budget=budget)
    if report['status']!='ask':
        return report
    if report['worst']>room+1:
        return issue('length')
    context = None
    tests = []
    for code in report['program']['steps']:
        op,other,side = attachments[code]
        def extend(x):
            return (op,other,x) if side=='слева' else (op,x,other)
        context = extend(context)
        parts = [extend(x) for x in parts]
    for x in parts:
        tests.append(dict(expression=show(x),expected=rule['answers'][state(rule,x)]))
    return dict(status='contrast',basis=[e.number for e in facts],trial=review['trial'],
                before=[rule['answers'][a],rule['answers'][b]],context=show(context),
                tests=tests,per_case=report['worst'],answer=None,executable=False)
