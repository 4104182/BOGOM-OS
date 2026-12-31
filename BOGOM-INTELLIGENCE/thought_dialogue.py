# SPDX-License-Identifier: AGPL-3.0-only
"""Различаем расчёт на сохранённой сцене, объяснение и новую серию проб."""
import re
import secrets
import sqlite3

from risk_fixture import RiskCell
from world_memory import Worlds

TRIALS={'проверь свой план':'near','проверь план на стенде':'near',
        'проверь узкий проход':'channel','проверь риск в узком проходе':'channel',
        'проверь неопределенность':'doubt','проверь решение при плохой видимости':'haze'}
THINK=('проведи мысленный эксперимент','проведи мысленные эксперименты','выбери лучший путь',
       'сравни планы','оцени риски','как лучше достичь цели','что будет если пойти прямо')
WHY=('что могло пойти не так','почему ты выбрал этот способ','как ты оценил риск','какие риски ты учел',
     'зачем ты уточнил измерение','почему ты остановился','как ты проверил свой план')
TARGET=re.compile(r'мысленно перенеси предмет в точку\s+([-+]?\d{1,2})\s+([-+]?\d{1,2})\s+([-+]?\d{1,2})[.!?]?')


def describe(thought):
    plan=thought['comparison']
    xyz=' / '.join(f'{v:.1f}'.replace('.',',') for v in thought['goal'])
    lead=f'Мысленно проверил путь к точке ({xyz}) мм на сохранённой сцене. '
    if plan['decision']=='arrived':
        return lead+'Предмет уже в пределах допуска. Двигаться незачем.'
    direct=plan['options'][0]
    count=len(plan['options'])
    if direct['rejected']=='budget':
        reason='Прямой путь не укладывается в число доступных шагов. '
    elif direct['rejected'] and direct['estimated_clear']:
        reason='По первой оценке прямой путь свободен, но возможное положение преграды оставляет слишком мало места. '
    elif direct['rejected']:
        part='кисти' if direct['rejected']=='body' else 'предмета'
        reason=f'На прямом пути для {part} недостаточно места. '
    elif direct['full_step_risk']:
        reason='При длинном шаге возможен слишком большой боковой ход. '
    else:
        reason='У прямого пути хватает запаса в проверенных условиях. '
    message=lead+f'Вариантов пути — {count}. '+reason
    if plan['decision']=='inspect':
        return message+'Я бы уточнил положение препятствий, затем повторил расчёт. Пока двигаться не буду.'
    if plan['decision']=='stop':
        return message+'Подходящего плана не нашёл. Остался бы на месте.'
    selected=plan['selected']
    route='прямой путь' if selected['via']=='direct' else 'обход'
    pace=' с короткими шагами' if selected['shorter_steps'] else ''
    return message+f"Выбрал бы {route}{pace}. Ожидаемое число шагов до цели — {selected['steps']}."


def explain_choice(r):
    if r.get('reason')=='unverified influence' or (r['status']=='reached' and
            not r.get('influence',{}).get('reached_by_action')):
        from world_dialogue import influence
        return influence(r)
    if not r.get('decisions'):
        return 'В этой серии нет записи о сравнении рисков. Могу провести мысленный эксперимент.'
    checked=any(d['decision']=='inspect' for d in r['decisions'])
    lead='На виртуальном стенде '
    if r['reason']=='unresolved evidence':
        return ('На виртуальном стенде измерения противоречат друг другу. Остановился.'
                if r['reviews'][-1]['status']=='inconsistent' else
                'Два измерения зависят от общего источника. Подтверждения нет, поэтому остановился.')
    if checked:
        lead+='я запросил повторное измерение, потому что погрешность могла изменить выбор пути. '
    if r['status']!='reached':
        return lead+('После проверки не нашёл пути с достаточным запасом. Остановился до первого шага.'
                     if not r['steps'] else 'До цели не дошёл. Остановился и сохранил наблюдения.')
    choices=[e['plan']['selected'] for e in r['events'] if 'plan' in e]
    route='обход' if any(s['via']!='direct' for s in choices) else 'прямой путь'
    reduced=any(s['shorter_steps'] for s in choices)
    lead+=('Выбрал ' if checked else 'я выбрал ')+route+'. '
    if reduced:
        lead+='Укоротил шаг, чтобы учесть отклонение между концами движения. '
    return lead+f"Доставил предмет к цели за {len(r['steps'])} шагов."


def answer_thought(brain,raw,normalized):
    text=normalized.replace('ё','е')
    launch=TRIALS.get(text)
    targeted=text.startswith('мысленно перенеси предмет в точку')
    if not (launch or targeted or text in THINK or text in WHY):
        return None
    if any(c in raw for c in '«»"“”'):
        return None
    target=None
    if targeted:
        match=TARGET.fullmatch(raw.strip().casefold())
        if match:
            target=tuple(map(int,match.groups()))
        if not target or max(map(abs,target))>46:
            return 'Укажи три целых координаты от −46 до 46 мм через пробел. Например, «Мысленно перенеси предмет в точку 25 8 0».'
    if launch and '?' in raw:
        return 'Для новой проверки на виртуальном стенде нужна прямая команда.'
    if launch and (not brain.enabled or brain.phase in ('disabled','paused','waiting_core','error')):
        return 'Сейчас обучение приостановлено. Пробы не запускаю.'
    try:
        if launch:
            cell=RiskCell('parallel',secrets.token_hex(10),444,layout=launch,noise=secrets.randbits(62))
            return explain_choice(brain.imagine(cell.scope,cell.sample,journal=Worlds(brain.folder)))
        last=Worlds(brain.folder).latest() if (brain.folder/'world-v1.sqlite3').exists() else None
        if not last:
            return 'Сохранённой сцены пока нет. Скажи «Проверь свой план».'
        if text=='что могло пойти не так' and last.get('reviews'):
            example=last['reviews'][0]['alternative']
            if example:
                offset=max(abs(x-y) for x,y in zip(example['estimated_center'],example['possible_center']))
                distance=f'{offset:.1f}'.replace('.',',')
                return (f'В одном из допустимых вариантов преграда была на {distance} мм ближе к пути. '
                        'Тогда предмету не хватало зазора. Это мысленный расчёт. '+explain_choice(last))
        if text in WHY:
            return explain_choice(last)
        return describe(brain.think(last,target))
    except (ValueError,TypeError,KeyError,IndexError,OverflowError,OSError,RecursionError,sqlite3.Error):
        return 'Данных для проверки плана недостаточно. Движение не предлагаю.'
