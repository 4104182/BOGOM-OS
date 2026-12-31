# SPDX-License-Identifier: AGPL-3.0-only
"""Уточнение цели и объяснение вывода на тех же виртуальных образцах."""
from __future__ import annotations
import secrets
from dataclasses import dataclass, replace

from comparison_cycle import SceneChanged
from comparison_language import parse
from learning_goals import ERRORS, NAMES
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
         'possible_copy':'Все показания совпали до последнего знака. Возможно, один прибор повторяет другой.',
         'unknown_source':'Не удалось подтвердить все источники измерений.',
         'execution_missing':'Выполнение пробы не подтверждено. Не хватает записи о контакте.',
         'execution_contradicted':'Запись о контакте противоречит условиям пробы. Выполнение не подтверждено.',
         'invalid_measurement':'Есть пропуск или ошибка в показаниях.'}
ALTERNATIVE=('Могу подобрать другой способ проверки на сохранённой виртуальной копии. '
             'По откликам на разные усилия можно сверить, с каким образцом был контакт '
             'и как менялась нагрузка по шагам. Для этого не нужно повторять опыт.')
REVIEW_REASONS={
    'no_independent_path':'Не нашёл независимого способа проверить запись.',
    'budget':'Для полной проверки не хватило бюджета.',
    'incomplete':'Часть данных о контакте отсутствует.',
    'conflict':'Наблюдения противоречат друг другу.',
    'ambiguous':'Не удалось надёжно различить варианты контакта по отклику на контрольные усилия.',
}


@dataclass(frozen=True)
class Focus:
    series: int
    forecast: str
    criterion: str
    subject: str | None = None
    property: str | None = None
    explanation: str | None = None
    by_choice: bool = False
    checking: str | None = None


DIMENSIONS={'width':(0,'ширина'),'depth':(1,'глубина'),'height':(2,'высота')}
EXTREMES={'tallest':('height',max,'Самый высокий'),'shortest':('height',min,'Самый низкий'),
          'widest':('width',max,'Самый широкий'),'narrowest':('width',min,'Самый узкий')}
POSITIONS=('first','second','third')
SIZE_SOURCE='Использую размеры по трём осям из сохранённого трёхмерного снимка.'


def focus(report,index,field=None,explanation=None,*,by_choice=False):
    item=report['objects'][index]['id'] if index is not None else None
    return Focus(report['series'],report['forecast'],report['criterion'],item,field,explanation,
                 by_choice=by_choice)


def execution(report,detail=False):
    status=report['execution']
    if status=='confirmed':
        text='На виртуальном стенде выполнение пробы подтверждено.'
        if detail:
            text+=(' Сверил команды с записью фактического контакта для каждого захвата'
                   ' и проверил показания двух приборов на тех же образцах.')
        if report['choice'] is None:
            text+=' Этого недостаточно, чтобы выбрать один образец.'
    else:
        reason=REASONS['execution_'+status]
        text='На виртуальном стенде '+reason[0].lower()+reason[1:]
        if report['reason'] in REASONS and not report['reason'].startswith('execution_'):
            text+=' '+REASONS[report['reason']]
        if report['revision']:
            text+=' Прежние выводы по этим пробам больше не использую.'
        if detail:
            if status=='contradicted' and len(report.get('disputed',()))==1:
                body,index,channel=report['disputed'][0]
                text+=f' Спорная проба — {ORDINAL[index]} образец, {NAMES[body]}, {ORDINAL[channel]} прибор.'
            if report.get('unread'):
                text+=' Часть записей наблюдателя ещё предстоит сверить.'
            text+=' Даже совпадения показаний двух приборов недостаточно без проверки контакта.'
    surface=report.get('surface')
    if surface and surface['conflicts']:
        step=surface['conflicts'][0]['ticks'][0]
        text+=f' След на самом образце расходится с заданием на шаге №{step}.'
    elif surface and surface['unavailable']:
        text+=' Не удалось проверить след на самом образце.'
    elif surface and detail and surface['confirmed']:
        text+=' Отдельно проверил след на поверхности образца.'
    extra=report.get('independent')
    if extra and status!='confirmed':
        if extra['status']=='supported':
            text+=' На копии я отдельно сверил контакт и нагрузку. Они согласуются с заданием в проверенной части опыта.'
        elif extra['status']=='contradicted':
            text+=' Дополнительная проверка на копии обнаружила расхождение.'
        else:
            text+=' '+REVIEW_REASONS.get(extra['reason'],'Проверка на копии не дала однозначного ответа.')
    return text


def independent(report,detail=False):
    check=report.get('independent')
    if not check or check.get('scope')!='snapshot':
        return 'Для сохранённой виртуальной копии нет результата независимой проверки.'
    status=check['status']
    checked,total=check['checked'],check['total']
    if status=='supported' and checked==total and total>0 and not check.get('reason'):
        text=('Независимая проверка согласуется с заданием. '
              'Совпали образец, место контакта и нагрузка на каждом шаге.')
    elif status=='contradicted':
        text='Независимая проверка выявила противоречие в записи контакта.'
    else:
        text='Независимая проверка не дала однозначного ответа.'
    reason=REVIEW_REASONS.get(check.get('reason'))
    if reason:
        text+=' '+reason
    text+=f' На сохранённой виртуальной копии проверено {checked} из {total} фрагментов записи.'
    if detail:
        methods=check.get('methods')
        if methods:
            lengths=[len(method['steps']) for method in methods]
            steps=str(min(lengths)) if min(lengths)==max(lengths) else f'от {min(lengths)} до {max(lengths)}'
            text+=(f' Число шагов проверки — {steps}. На каждом шаге задаю два усилия. '
                   'Сравниваю показания попарно и подбираю их веса, чтобы уменьшить влияние фона. '
                   'Меняю направления и проверяю, откликается ли опора на эти изменения. '
                   'Так можно сверить образец, место контакта и последовательность нагрузок.')
        text+=f' Расход бюджета — {check["cost"]}.'
    if report['execution']=='contradicted' and status!='contradicted':
        text+=' Противоречие в данных о выполнении сохраняется.'
    if report['execution']=='missing' and status=='supported':
        text+=' Для подтверждения выполнения всё ещё не хватает записи о контакте.'
    return text+(' Вывод относится только к этой виртуальной пробе. Свойства образца, итог сравнения, '
                 'текущее положение и реальные действия требуют отдельной проверки.')


def refresh(previous,report):
    """При отзыве теряем зависимые ссылки. Номер и геометрия известны до контакта."""
    if report['execution']=='confirmed':
        return previous
    if previous.by_choice:
        return replace(previous,subject=None,by_choice=False,explanation=None)
    if previous.property in ('compression','shift'):
        return replace(previous,explanation=None)
    return previous


def resolve(objects,selector,subject=None):
    if selector in POSITIONS:
        index=POSITIONS.index(selector)
        return index if index<len(objects) else None
    if selector in EXTREMES:
        field,extreme,_=EXTREMES[selector]
        axis,_=DIMENSIONS[field]
        values=[round(x['size_mm'][axis],3) for x in objects]
        candidates=[i for i,v in enumerate(values) if v==extreme(values)]
    else:
        candidates=[i for i,obj in enumerate(objects) if obj['id']==subject]
    return candidates[0] if len(candidates)==1 else None


def number(value):
    return f'{value:.3f}'.replace('.',',')


def sizes(obj):
    return ' × '.join(number(v) for v in obj['size_mm'])


def geometry(report,feature):
    objects=report['objects']
    if feature=='sizes':
        rows=', '.join(f'{i+1}) {sizes(obj)}' for i,obj in enumerate(objects))
        return focus(report,None,'sizes',SIZE_SOURCE),'Ширина, глубина и высота в мм. '+rows+'.'
    index=resolve(objects,feature)
    field,_,label=EXTREMES[feature]
    if index is None:
        return focus(report,None,field),'Размеры совпадают после округления. Уточните номер образца.'
    axis,name=DIMENSIONS[field]
    value=objects[index]['size_mm'][axis]
    why=f'Сравнил размеры трёхмерных образцов. Их {name} по порядку, мм — '+', '.join(
        number(x['size_mm'][axis]) for x in objects)+'.'
    return focus(report,index,field,why),f'{label} — {ORDINAL[index]} образец, {number(value)} мм.'


def inspect(report,goal,previous):
    objects=report['objects']
    selector=goal['selector']
    by_choice=previous.by_choice and selector in ('it',None)
    field=goal['criterion'] or previous.property
    if not selector and not goal['criterion']:
        if previous.subject:
            index=resolve(objects,'it',previous.subject)
            if index is not None:
                return previous,ORDINAL[index].capitalize()+' образец.'
        return previous,'Уточните, какой образец вас интересует.'
    index=resolve(objects,selector,previous.subject)
    if report['execution']!='confirmed' and field in ('compression','shift'):
        return focus(report,index,field),execution(report)
    if index is None:
        if selector in ('it',None) and report['execution']!='confirmed':
            return focus(report,None,field),'Уточните номер образца.'
        choices='первый или второй' if len(objects)==2 else 'первый, второй или третий'
        if selector in EXTREMES:
            prefix='У нескольких образцов одинаковый размер. '
        elif selector in POSITIONS:
            prefix='В этом сравнении только два образца. '
        else:
            prefix=''
        return focus(report,None,field),prefix+f'Какой образец вы имеете в виду — {choices}?'
    name=ORDINAL[index].capitalize()+' образец'
    obj=objects[index]
    why=SIZE_SOURCE
    if field=='sizes':
        text=f'{name}. Ширина, глубина и высота — {sizes(obj)} мм.'
    elif field in DIMENSIONS:
        axis,label=DIMENSIONS[field]
        text=f'{name}. {label.capitalize()} — {number(obj["size_mm"][axis])} мм.'
    elif field in ('compression','shift'):
        ranges=report['measured_ranges_mm']
        if not ranges:
            text=REASONS.get(report['reason'],'Не удалось проверить измерение.')
            return focus(report,index,field,text,by_choice=by_choice),text
        lo,hi=ranges[index]
        span=f'от {number(lo)} до {number(hi)} мм'
        if number(lo)==number(hi):
            span='меньше 0,001 мм' if hi<.0005 else f'около {number(lo)} мм'
        label='Сжатие' if field=='compression' else 'Боковой сдвиг'
        text=f'{name}. {label} в месте контакта на стенде — {span}.'
        why='Это диапазон показаний двух приборов для трёх захватов в том же опыте.'
        if report['choice'] is None:
            text+=' Общего победителя определить не удалось.'
            why+=' '+REASONS[report['reason']]
    else:
        return focus(report,index,by_choice=by_choice),name+'. Что уточнить — размеры, сжатие или сдвиг?'
    return focus(report,index,field,why,by_choice=by_choice),text


def describe(report,detail=False):
    if report['execution']!='confirmed':
        return execution(report,detail)+' Выбор отложил.'
    axis=report['criterion']
    n=len(report['objects'])
    phrase='два образца' if n==2 else 'три образца'
    text=f'На виртуальном стенде сравнил {phrase} по {LABELS[axis]} в местах контакта. '
    if report['choice'] is None:
        return text+REASONS.get(report['reason'],'Не хватает надёжных измерений.')+' Выбор отложил.'
    i=report['choice']
    text+=('Меньше сжался ' if axis=='compression' else
           'Меньше сместился ' if axis=='shift' else 'Меньше изменился ')+ORDINAL[i]+'.'
    if detail:
        text+=(' Сначала сделал прогноз. Сверил команды с записью контакта.'
               ' Два прибора на каждом из трёх захватов подтвердили выбор.')
        if report['intervals_mm']:
            text+=' Диапазоны замеров по порядку, мм — '+', '.join(
                f'{number(a)}–{number(b)}' for a,b in report['intervals_mm'])+'.'
        if report['skill_checked']:
            text+=' Проверил также предварительный отбор.'
    return text


def answer(brain,raw):
    previous=getattr(brain,'comparison_context',None)
    pending=getattr(brain,'comparison_pending',None)
    brain.comparison_context=brain.comparison_pending=None
    goal=parse(raw,pending=bool(pending),context=bool(previous),
               reviewing=bool(previous and previous.checking=='independent'))
    if not goal:
        return None
    kind=goal['action']
    if kind=='latest':
        # Явная просьба сменить фокус. Обычные уточнения привязаны к прежней серии.
        previous=None
        kind='recall'
    if kind=='alternative':
        brain.comparison_context=previous
        return ALTERNATIVE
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
        options=dict(enabled=brain.goals.allowed)
        if getattr(brain,'comparison_witnesses',None):
            options['witnesses']=brain.comparison_witnesses
        session=brain.comparisons(brain.folder,**options)
        if kind=='compare':
            report=session.run(10**9+secrets.randbelow(10**9),goal['count'],goal['criterion'])
        elif kind=='independent':
            report=session.independent(previous.series,forecast=previous.forecast)
            brain.comparison_context=replace(refresh(previous,report),checking='independent')
            return independent(report)
        elif kind=='retest':
            report=session.retest(previous.series,forecast=previous.forecast)
        elif not previous:
            report=session.latest()
            if not report:
                return 'Сохранённых сравнений пока нет.'
        else:
            axis=goal['criterion'] if kind=='refine' else previous.criterion
            if kind=='inspect':
                field=goal['criterion'] or previous.property
                if field in ('compression','shift'):
                    axis=field
            report=session.revisit(previous.series,axis,forecast=previous.forecast,
                                   historical=kind in ('why','recall','execution','verification'))
            previous=refresh(previous,report)
            if previous.checking=='independent' and (kind=='why' or
                                                     (kind=='verification' and not goal['criterion'])):
                brain.comparison_context=previous
                return independent(report,detail=True)
            if (kind=='verification' and not goal['criterion'] and not previous.checking
                    and previous.explanation and previous.property in (*DIMENSIONS,'sizes')):
                brain.comparison_context=previous
                return previous.explanation
            if kind in ('execution','verification') or (kind=='why' and previous.checking):
                brain.comparison_context=replace(previous,checking='execution')
                return execution(report,kind!='execution')
            if kind=='why' and (previous.explanation or report['execution']!='confirmed'):
                brain.comparison_context=previous
                return previous.explanation or execution(report,detail=True)
        if getattr(brain, 'semantics', None) is not None:
            brain.semantics.report = ('comparison', report)
        if kind=='geometry':
            brain.comparison_context,text=geometry(report,goal['criterion'])
            return text
        if kind=='inspect':
            brain.comparison_context,text=inspect(report,goal,previous)
            return text
        field=report['criterion'] if report['criterion'] in ('compression','shift') else None
        winner=report['choice'] if report['execution']=='confirmed' else None
        brain.comparison_context=focus(report,winner,field,by_choice=winner is not None)
        prefix={'recall':'По записи последнего сравнения. ',
                'repeat':'Перепроверил сохранённые замеры без новых проб. ',
                'retest':'Провёл новый опыт на тех же образцах. ',
                'refine':'На тех же образцах. '}.get(kind,'')
        return prefix+describe(report,kind in ('why','recall'))
    except SceneChanged:
        return 'Сцена изменилась. Уточните, какой образец сравнить в новом опыте.'
    except InterruptedError:
        return 'Обучение на паузе. Пробы не запускаю.'
    except ERRORS:
        return 'Не могу подтвердить условия этого сравнения. Выбор отложил.'
