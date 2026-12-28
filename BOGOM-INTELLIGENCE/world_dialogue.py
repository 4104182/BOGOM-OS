# SPDX-License-Identifier: AGPL-3.0-only
"""Ответы по измерениям рабочего стола и отдельным опытам в виртуальной ячейке."""
import secrets
import sqlite3

from experiment_dialogue import ru
from world_fixture import WorldCell
from world_memory import Worlds

START={'построй модель мира и тела':('motor','wall'),
       'построй модель мира':('motor','wall'),
       'проверь модель мира':('compensated','arriving'),
       'проверь прогноз движения':('contact','tall')}
EMPTY='Пока нет сохранённого опыта. Скажи «Построй модель мира и тела».'


def summary(r):
    if r['status']!='reached':
        return 'На виртуальном стенде остановился до цели. Сохранил наблюдения для проверки.'
    verified=' Заново проверил сохранённую модель.' if r['versions'][0]['reused'] else ''
    repairs=sum(bool(change['replaced']) for change in r['changes'])
    return (f"На виртуальном стенде я оценил, как команда двигает кисть и как кисть двигает предмет.{verified} "
            f"Доставил предмет к цели за {len(r['steps'])} шагов. "
            f"Отклонение от цели — {ru(r['distance_mm'])} мм. Исправлений модели — {repairs}.")


def explain(r):
    if not r['changes']:
        return 'На виртуальном стенде мне не пришлось менять модель после первых проверок.'
    change=r['changes'][-1]
    if not change['replaced']:
        return 'На виртуальном стенде повторные пробы не подтвердили устойчивого изменения. Сохранил прежнюю модель.'
    text=' и '.join({'body':'отклик кисти на команду','contact':'отклик предмета на ход кисти'}[part]
                     for part in change['replaced'])
    return (f"На виртуальном стенде после шага №{change['after_steps']} я перепроверил и исправил {text}. "
            f"На трёх новых пробах максимальная ошибка прогноза снизилась с {ru(change['old_max_mm'])} "
            f"до {ru(change['new_max_mm'])} мм.")


def routes(r):
    if r['status']!='reached':
        return summary(r)
    for event in r['events']:
        if 'plan' not in event:
            continue
        options=event['plan']['options']
        if not options[0]['rejected']:
            continue
        moved=' Заметил изменение сцены и пересчитал путь.' if r['scene_updates'] else ''
        what='кисти' if options[0]['rejected']=='body' else 'предмета'
        count=sum(not o['rejected'] for o in options)
        return (f'На виртуальном стенде прямой путь для {what} проходил слишком близко к препятствию.{moved} '
                f'Сравнил маршруты. Всего вариантов — {len(options)}, из них с достаточным зазором — {count}. '
                'Выбрал обход с учётом длины хода кисти, величины команд и числа шагов. После каждого шага сверял прогноз с измерениями.')
    if not r['steps']:
        return 'На виртуальном стенде не сделал ни одного шага.'
    return 'На виртуальном стенде прямой путь был свободен. После каждого шага я проверял положение кисти и предмета.'


def answer_world(brain,raw,normalized):
    text=normalized.replace('ё','е')
    if any(c in raw for c in '«»"“”'):
        return None
    if text in ('куда движется твое тело','что ты видишь в своей модели мира','где ты будешь через четверть секунды'):
        live=getattr(brain,'desktop_model',None)
        return live.describe() if live else 'Сейчас нет свежего измерения моего тела на экране.'
    launch=START.get(text)
    if launch or text in ('покажи модель мира','покажи модель мира и тела','что ты знаешь о модели мира'):
        show=summary
    elif text in ('какую ошибку ты исправил','как ты исправил ошибку','что ты исправил в модели мира'):
        show=explain
    elif text in ('как ты выбрал маршрут','почему ты выбрал этот путь','сравни варианты движения'):
        show=routes
    else:
        return None
    if launch and '?' in raw:
        return 'Для запуска дай прямую команду без вопросительного знака.'
    if launch and (not brain.enabled or brain.phase in ('disabled','paused','waiting_core','error')):
        return 'Сейчас обучение приостановлено. Пробы не запускаю.'
    try:
        if launch:
            change,layout=launch
            cell=WorldCell('parallel',secrets.token_hex(10),444,change=change,layout=layout,
                           noise=secrets.randbits(62))
            result=brain.imagine(cell.scope,cell.sample,journal=Worlds(brain.folder))
        elif (brain.folder/'world-v1.sqlite3').exists():
            result=Worlds(brain.folder).latest()
        else:
            return EMPTY
        return show(result) if result else EMPTY
    except (ValueError,TypeError,KeyError,IndexError,OverflowError,OSError,RecursionError,sqlite3.Error):
        return 'Не смог проверить измерения или журнал модели мира. Вывод отложил.'
