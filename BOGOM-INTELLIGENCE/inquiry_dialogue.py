# SPDX-License-Identifier: AGPL-3.0-only
"""Объяснение найденных проб по журналу виртуальных захватов."""
import secrets
import sqlite3

from experiment_dialogue import ru
from inquiry_fixture import ContactCell,examples
from inquiry_memory import Inquiries
from knowledge_search import CONFIRM,WORDS

START={'найди пробелы в знаниях':'normal','выясни чего тебе не хватает':'normal',
       'придумай способ проверки':'normal',
       'проверь перенос на другой поверхности':'surface',
       'проверь прежнюю поверхность':'normal','проверь третью поверхность':'third'}
GAPS=('каких знаний тебе не хватает','чего тебе не хватает для прогноза','чего ты пока не знаешь')
HOW=('как ты это выяснил','как ты получил новые знания','какую проверку ты придумал',
     'что дала новая проба','чему ты научился на захвате')
WHY=('почему ты пересмотрел прогноз','как изменился отклик захвата','что показала проверка переноса')
LABELS=('сжатие','боковой сдвиг')
ACTIONS=dict(p='прижать',s='сдвинуть',r='разгрузить')


def method_text(book,r=None):
    if r and r.get('policy') and r['forecast']['words']:
        words=[' → '.join(ACTIONS[k] for k in w) for w in r['forecast']['words']]
        return ('В этом прогнозе использовал проверенный вариант для данного захвата. '
                'Последовательности действий — '+', '.join(words)+'.')
    result=[]
    for name,q in zip(LABELS,book.channels):
        if q['status']=='discovered':
            program=' → '.join(ACTIONS[k] for k in q['model']['word'])
            result.append(f"Для величины «{name}» выбрал «{program}». Средняя ошибка на {CONFIRM} других образцах "
                          f"снизилась с {ru(q['old_mae'],4)} до {ru(q['candidate_mae'],4)} мм.")
        elif q['status']=='sufficient':
            result.append(f'Для величины «{name}» исходных наблюдений хватило в этом опыте.')
        else:
            result.append(f'Для величины «{name}» надёжную дополнительную пробу пока не нашёл.')
    return ' '.join(result)


def explain(r):
    status=r['decision']['status']
    if status=='defer':
        return 'На виртуальном стенде мне не хватило независимых свидетельств. Отложил вывод и заблокировал прежнюю оценку для этой пары предмета и захвата.'
    return 'На виртуальном стенде '+{
        'initial':'проверил прогноз под нагрузкой и сохранил первый измеренный отклик.',
        'confirmed':'ещё раз проверил отклик. Он согласуется с предыдущим опытом.',
        'revised':'заметил расхождение под нагрузкой. Повторил проверку другим комплектом датчиков и сохранил новую версию. Прежняя осталась в памяти.',
        'restored':'заново проверил старый отклик независимой пробой. Он подтвердился, поэтому вернулся к прежней версии.'
    }[status]


def answer_inquiry(brain,raw,normalized):
    text=normalized.replace('ё','е')
    launch=START.get(text)
    if not (launch or text in GAPS+HOW+WHY) or any(c in raw for c in '«»"“”'):
        return None
    if launch and '?' in raw:
        return 'Для новой серии нужна прямая команда без вопросительного знака.'
    if launch and (not brain.enabled or brain.phase in ('disabled','paused','waiting_core','error')):
        return 'Сейчас обучение приостановлено. Пробы не запускаю.'
    try:
        if not launch and not (brain.folder/'inquiry-v1.sqlite3').exists():
            return 'Я ещё не проверял, каких измерений не хватает. Скажи «Найди пробелы в знаниях».'
        db=Inquiries(brain.folder)
        if launch:
            book=brain.discover_measurement('hand',examples('hand',102000),journal=db)
            cell=ContactCell('hand',381227,secrets.token_hex(10),noise=secrets.randbits(42),regime=launch)
            r=brain.inquire(book,cell.station,secrets.randbits(42),cell.read,journal=db)
        else:
            r=db.latest()
            if not r:
                return 'Скажи «Найди пробелы в знаниях», чтобы начать проверку.'
            book=db.knowledge(r['body'])
        if text in GAPS:
            needed=[name for name,q in zip(LABELS,book.channels) if q['status']!='sufficient']
            if not needed:
                return 'Для этих двух прогнозов в условиях стенда исходных измерений хватило.'
            return ('По слабому контакту трудно предсказать '+ ' и '.join(needed)+
                    ' под нагрузкой. '+method_text(book)+
                    ' Если поверхность изменится, этот прогноз придётся проверять снова.')
        if text in HOW and r.get('policy'):
            return method_text(book,r) if r['forecast']['words'] else 'Для этого прогноза дополнительных проб не потребовалось.'
        if text in HOW:
            return f'На виртуальном стенде рассмотрел до {len(WORDS)} последовательностей. '+method_text(book)
        return explain(r)+(' '+method_text(book,r) if launch and r['forecast']['words'] else '')
    except (ValueError,TypeError,KeyError,IndexError,OverflowError,OSError,RecursionError,sqlite3.Error):
        return 'Не смог проверить измерения или журнал поиска. Перенос опыта отложил.'
