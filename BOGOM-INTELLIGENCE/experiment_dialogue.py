# SPDX-License-Identifier: AGPL-3.0-only
"""Разбор результатов изолированного опыта без изменения позы и команд устройствам."""
import secrets
import sqlite3

from causal_study import settings,FACTORS
from experiment_fixture import anonymous_cloud,scan,Cell,Insert
from experiment_memory import Experiments


def ru(value,n=3):
    return f'{value:.{n}f}'.replace('.',',')


def describe(record,details=False):
    if not record:
        return 'Сохранённых опытов пока нет. Можно сказать «Проведи эксперимент с неизвестным предметом».'
    rows=record['comparisons']
    n=len(record['log'])
    unit='измерения' if n%10 in (2,3,4) and n%100 not in (12,13,14) else 'измерений'
    lead=f'На виртуальном стенде провёл {n} {unit}. '
    if record['hints']:
        lead+='Сначала проверил подсказки из прошлого опыта. '
    if any(q['verdict']=='changed' for q in record['rechecks']):
        lead+='Отклик отличается от прошлого опыта. Дальше я опирался на свежие измерения. '
    if any(v['status']=='inconclusive' for q in rows for v in q['effects'].values()):
        lead+='Часть измерений не дала устойчивого вывода. '
    text=[]
    for axis,kind,label in [('normal_n','compression_mm','усилие сжатия'),
                            ('shear_n','shift_mm','усилие сдвига')]:
        found=[q for q in rows if q['factor']==axis and
               q['effects'][kind]['status'] in ('increase','decrease')]
        if found:
            q=max(found,key=lambda r:abs(r['effects'][kind]['predicted']))
            k=FACTORS.index(axis)
            a,b=settings(q['base']),settings(q['base']|(1<<k))
            effect=q['effects'][kind]
            subject='Деформация' if kind=='compression_mm' else 'Величина сдвига'
            verb='выросла' if effect['status']=='increase' else 'уменьшилась'
            if details:
                text.append(f'Менял только {label} с {ru(a[k])} до {ru(b[k])} Н. '
                            f'Ожидал изменение на {ru(effect["predicted"])} мм. '
                            f'В контрольной паре получил {ru(effect["held_out"])} мм.')
                break
            text.append(f'{subject} {verb} на {ru(abs(effect["held_out"]))} мм, '
                        f'когда увеличил {label} с {ru(a[k])} до {ru(b[k])} Н.')
    if not details:
        for q in rows:
            delta=q['effects']['shift_mm']
            if q['factor']=='normal_n' and delta['status']=='decrease':
                text.append(f"При том же боковом усилии {ru(settings(q['base'])[1])} Н "
                            f"более сильное сжатие уменьшило сдвиг на {ru(-delta['held_out'])} мм.")
                break
    if not text:
        text.append('Данных для подтверждения влияния усилия недостаточно.')
    controls=[v['status'] for q in rows if q['factor']=='light' for v in q['effects'].values()]
    if controls and all(s=='below_resolution' for s in controls):
        text.append('В проверенных условиях влияния освещения на эти измерения не обнаружил.')
    if details:
        text.append('Менял порядок проб и сверял прогноз по трём парам с четвёртой. Вывод относится только к этому образцу.')
    if record['status']=='limited':
        lead+='Бюджет проб исчерпан. Проверены только отдельные условия. '
    return lead+' '.join(text)


def explain_shift(record):
    if not record:
        return 'Сначала нужен виртуальный опыт.'
    found=[]
    for q in record['comparisons']:
        if q['factor']!='normal_n':
            continue
        d=q['effects']['shift_mm']
        if d['status'] in ('decrease','increase','below_resolution'):
            f=settings(q['base'])[1]
            if d['status']=='below_resolution':
                msg='различимого изменения сдвига не обнаружил'
            else:
                sign='уменьшился' if d['status']=='decrease' else 'увеличился'
                msg=f"сдвиг {sign} на {ru(abs(d['held_out']))} мм"
            if f not in [key for key,_ in found]:
                found.append((f,msg))
    if not found:
        return 'Пока нет воспроизводимых данных о влиянии сжатия на сдвиг.'
    return ('На виртуальном образце я изменил сжатие с 0,060 до 0,180 Н. '+
            ' '.join(f'При боковом усилии {ru(f)} Н {msg}.' for f,msg in sorted(found))+
            ' Допустимая сила для реального предмета неизвестна.')


def run_local(brain,db,repeat):
    if not brain.enabled or brain.phase in ('disabled','paused','waiting_core','error'):
        return 'Сейчас обучение приостановлено. Опыт не запускаю.'
    sample=secrets.randbits(62)
    if repeat:
        _,sample=db.lookup()
        if sample is None:
            return 'Последний образец недоступен для повтора на Mac. Можно начать новый виртуальный опыт.'
    cloud=list(anonymous_cloud(sample))
    st=scan(secrets.token_hex(10),secrets.token_hex(8),cloud)
    plant=Cell(st,cloud,Insert.draw(sample^0xAC37),secrets.randbits(62))
    study=brain.experiment(st,secrets.randbits(62),history=db)
    while True:
        action=study.next()
        if action is None:
            break
        study.observe(plant.sample(action))
    evidence=study.result()
    db.save(evidence,local_sample=sample)
    return describe(evidence)


def answer(brain,raw,normalized):
    new=normalized in ('проведи эксперимент с неизвестным предметом','изучи неизвестный предмет',
                       'проведи виртуальный эксперимент','проведи опыт с неизвестным предметом')
    repeat=normalized in ('повтори последний эксперимент','повтори эксперимент на стенде')
    show=normalized in ('что показал эксперимент','покажи последний эксперимент',
                        'какие связи ты проверил','что ты выяснил в эксперименте')
    why=normalized in ('как ты это проверил','как ты проверил связь','почему ты так решил в эксперименте')
    shift=normalized in ('как сжатие влияет на скольжение','как сжатие влияет на сдвиг',
                        'что уменьшает скольжение на стенде')
    if not (new or repeat or show or why or shift) or any(c in raw for c in '«»"“”'):
        return None
    if (new or repeat) and '?' in raw:
        return 'Для запуска дай прямую команду без вопросительного знака.'
    try:
        db=Experiments(brain.folder)
        if new or repeat:
            return run_local(brain,db,repeat)
        last,_=db.lookup()
        if shift:
            return explain_shift(last)
        if why and last is None:
            return None
        return describe(last,why)
    except (ValueError,KeyError,TypeError,OverflowError,OSError,RecursionError,sqlite3.Error):
        return 'Не удалось проверить измерения или журнал. Вывод опыта использовать не буду.'
