# SPDX-License-Identifier: AGPL-3.0-only
"""Вопросы о последнем примере. Допущения собеседника не становятся измерениями."""
import re

from hypothesis_memory import Hypotheses, case, design, report


TITLE = r'[«"]([^»"]{1,80})[»"]'
WHY = re.compile(r'(?:почему (?:так получилось|получился такой результат)|какие (?:у тебя )?гипотезы|что (?:стало причиной|повлияло на результат)|как проверить (?:причину|гипотезу)|найди (?:скрытые )?причины|проверь гипотезы) (?:в задаче|для задачи) '+TITLE)
SHAPE = re.compile(r'проверь причины на копии (?:модели )?'+TITLE)
ASSUME = re.compile(r'(?:допустим|предположим),? (?:что )?после изменения (?:ответ )?(да|нет)')
IF = re.compile(r'что (?:было бы|изменилось бы|будет) в задаче '+TITLE+r',? если (.+)')


def word(v):
    return 'да' if v else 'нет'


def names(group):
    return ' и '.join('«'+s+'»' for s in group)


def hypothesis(p):
    terms = p['changes']
    if not terms:
        return 'результат не меняется ни при одном сочетании этих условий'
    if len(terms)==1:
        return ('влияет только ' if len(terms[0])==1 else 'важно совместное изменение ')+names(terms[0])
    return 'ответ меняется при нечётном числе сработавших сочетаний из этого списка — '+', '.join(
        names(t) for t in terms)


def describe(r,*,conditional=False):
    stage = r['status']
    if 'base' not in r:
        return {
            'unknown':'У меня пока нет примеров этой задачи.',
            'unsupported':'Для такой проверки нужны примеры с условиями «да» и «нет».',
            'conflict':'Один и тот же пример получил разные ответы. Сначала нужно прояснить это расхождение.',
            'stale':'Исходные примеры изменились. Прежнее объяснение нужно перепроверить.',
            'unfinished':'Опыт прервался. Вывод отложил.',
            'changed_baseline':'Не удалось воспроизвести исходное событие.',
            'failed_return':'После возврата условий исходный ответ изменился. Вывод отложил.',
            'proxy':'Есть только промежуточное показание. Нужно проверить сам результат.',
            'disagreement':'Повторная проверка дала другой ответ. Причину установить не удалось.',
            'size_limit':'Для этой проверки нужна копия из двух–шести частей.',
            'boundary':'Край детали совпадает с границей прохода. Надёжного вывода нет.',
        }.get(stage,'Условия опыта не подтверждены. Вывод отложил.')
    text = []
    if conditional:
        text.append('При таком допущении вывод остаётся условным.')
    if r.get('episode'):
        text.append('На копии этого события проверок — '+str(r['tested'])+'.')
    if 'local_pattern' in r:
        text.append({
            'subject':'На двух опорах ответ менялся вместе с предметом.',
            'mount':'При смене предмета ответ сохранялся, а при смене опоры менялся.',
            'interaction':'Для результата важно сочетание предмета и опоры.',
            'not_reproduced':'После повторной установки различие не воспроизвелось.',
        }[r['local_pattern']])
        text.append({'refuted':'На новой опоре прогноз опровергнут.',
                     'withdrawn':'Проверка на третьей опоре отозвана.',
                     'proxy':'На третьей опоре получено только промежуточное показание.',
                     'repeated':'На третьей опоре оба прогноза подтвердились.'}.get(
                         r['transfer'],'Перенос на другое крепление не подтверждён.'))
        return ' '.join(text)
    if r.get('withdrawn'):
        text.append('Часть проверок отозвана.')
    if r['minimal']:
        groups = ' или '.join(names(g) for g in r['minimal'][:4])
        text.append('Ответ с «'+word(r['outcome'])+'» на «'+word(not r['outcome'])+
                    '» меняется, если переключить '+groups+'.')
        if any(len(g)>1 for g in r['minimal'][:4]):
            text.append('В каждой указанной группе нужны все изменения вместе.')
        if len(r['minimal'])>4:
            text.append('Есть и другие сочетания.')
    if stage=='unexplained':
        text.append('В примерах результат менялся, но на этой копии ни одно сочетание условий его не изменило. '
                    'Возможно, различалось что-то ещё. Конкретная причина неизвестна.')
    if stage=='unchanged':
        text.append('Переключение доступных условий не изменило ответ в этом случае.')
    if stage=='restricted':
        text.append('Не все нужные изменения доступны. Полного объяснения нет.')
    if stage=='budget':
        text.append('Лимит проверок исчерпан.')
    if r.get('counterexamples') and stage!='unexplained':
        text.append('При одинаковых видимых условиях есть расхождение с прежним наблюдением.')
    if 'question' in r:
        if not r['tested'] and not r.get('episode'):
            text.append('В последнем примере ответ «'+word(r['outcome'])+'».')
        if r['policy']=='exception':
            text.append('Проверю, нет ли исключения при новом сочетании условий.')
        else:
            a,b = r['alternatives']
            if len(a['changes'])<=2 and len(b['changes'])<=2:
                text.append('Первая версия — '+hypothesis(a)+'. Вторая — '+hypothesis(b)+'.')
                text.append('При следующей проверке первая версия даёт «нет», вторая — «да».')
            else:
                text.append('При следующей проверке две гипотезы дают разные ответы.')
        settings = ', '.join('«'+s+'» = '+word(r['question'][s]) for s in r['change'])
        text.append('Для проверки нужно изменить только '+settings+'. Остальные условия должны сохраниться.')
        if not r.get('episode'):
            text.append('Можно продолжить мысленно, например «Допустим, после изменения нет».')
    return ' '.join(text)


def answer(conversation,text,command,prior):
    api = Hypotheses(conversation.memory)
    query = IF.fullmatch(text)
    if query:
        changes = {}
        for field in query[2].split(','):
            value = re.fullmatch(r'([\w][\w -]{0,47}?)\s*(?:=| )\s*(да|нет)',field.strip())
            if not value or value[1] in changes:
                return 'Нужны разные условия и их новые значения «да» или «нет».'
            changes[value[1]] = value[2]=='да'
        result = api.counterfactual(query[1],changes)
        if result['status']=='measured':
            return ('На копии того события до изменения ответ был «'+word(result['before'])+
                    '», после — «'+word(result['after'])+'».')
        if result['status']=='no_change':
            return 'Эти условия уже были в исходном примере.'
        return 'Для такого изменения у меня нет подтверждённого опыта.'
    shape = SHAPE.fullmatch(text)
    if shape and command:
        found = conversation.select(shape[1])
        if len(found)!=1 or found[0].origin['source']['kind'] not in ('scene','display'):
            return 'Нужна одна сохранённая модель с таким именем.'
        r = api.passage(found[0].identity)
        if r.get('minimal'):
            sets = ' или '.join(names(g) for g in r['minimal'][:4])
            prefix = 'На копии для изменения проходимости достаточно убрать '+sets+'.'
            if r['status']!='effects':
                prefix += ' Остальные варианты проверены не полностью.'
            return prefix
        return describe(r)
    why = WHY.fullmatch(text)
    assume = ASSUME.fullmatch(text)
    if why:
        name = why[1]
        r = api.explain(name)
        if r['status']=='test' and not r.get('episode'):
            conversation.hypothesis = name,r,{}
        return describe(r)
    if not assume:
        return None
    if not command or not prior:
        return 'Сейчас нет открытого сравнения гипотез.'
    name,old,values = prior
    owner,data = case(conversation.memory,name,None)
    if not owner or old['basis']!=data['basis']:
        return 'Примеры изменились. Начнём проверку заново.'
    values = dict(values)
    values[old['index']] = assume[1]=='да'
    r = report(design(data,(),'effects'),values)
    if r['status']=='test':
        conversation.hypothesis = name,dict(r,basis=data['basis']),values
    return describe(r,conditional=True)
