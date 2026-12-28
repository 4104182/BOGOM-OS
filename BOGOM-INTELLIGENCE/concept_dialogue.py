# SPDX-License-Identifier: AGPL-3.0-only
"""Практика на разных телах. Запись только по явной команде, без исполнительных каналов."""
import secrets
import sqlite3

from experiment_fixture import anonymous_cloud,scan,Gripper,Insert
from experiment_dialogue import ru

NAMES={'parallel':'двухпальцевый захват','tendon':'трёхпальцевый захват',
       'hand':'четырёхпальцевая кисть'}
FEATURES=('деформация','сдвиг','деформация','сдвиг','изменение деформации','изменение сдвига')
EFFECTS={'compression_mm':'изменение деформации','shift_mm':'изменение сдвига'}


def practice(brain,book,body,count=1):
    if count==1:
        # Два независимых прогноза по одним и тем же первичным отсчётам.
        from dataclasses import asdict
        from contact_transfer import Packet
        from inquiry_fixture import ContactCell,examples
        from inquiry_memory import Inquiries
        notebook=Inquiries(brain.folder)
        skill=brain.discover_measurement(body,examples(body,102000),journal=notebook)
        seed=secrets.randbits(48)
        cell=ContactCell(body,seed,secrets.token_hex(10))
        legacy=brain.transfer(cell.station,body,seed,book.model)
        def read(query):
            primary=query['kind']=='contact' and query['instrument']==0
            if primary and asdict(legacy.next())!=query['request']:
                raise ValueError('incompatible transfer test')
            frame=cell.read(query)
            if primary:
                legacy.observe(Packet(**frame['packet']))
            return frame
        result=brain.inquire(skill,cell.station,seed,read,journal=notebook)
        if result['decision']['status']=='defer':
            raise ValueError('uncertain transfer')
        book.add([legacy.result()])
        return
    records=[]
    for _ in range(count):
        seed=secrets.randbits(62)
        points=list(anonymous_cloud(seed))
        station=scan(secrets.token_hex(10),secrets.token_hex(8),points)
        cell=Gripper(station,points,Insert.draw(secrets.randbits(62)),secrets.randbits(62),body)
        run=brain.transfer(station,body,secrets.randbits(62),book.model)
        while (q:=run.next()) is not None:
            run.observe(cell.sample(q))
        records.append(run.result())
    book.add(records)


def limits(rule):
    """Показываем пересечение границ применимости и найденных условий."""
    for col,lo,hi in rule['limits']:
        for index,cut,lower in rule['path']:
            if index==col:
                if lower:
                    hi=min(hi,cut)
                else:
                    lo=max(lo,cut)
        # Первые четыре признака — величины. Последние два — знаковые разности.
        if col<4:
            lo=max(0.,lo)
        yield col,lo,hi


def explain(model):
    rules=[q for q in model.rules if q['status']=='validated']
    head=(f"На виртуальном стенде я изучил {model.counts['objects']} образцов. "
          f"Нашёл {len(model.rules)} групп отклика. Проверку прошли {len(rules)}. ")
    if not rules:
        return head+'Для поиска закономерностей скажи «Изучи физические свойства разных предметов».'
    q=max(rules,key=lambda r:(r['validation'],r['support']))
    terms=[]
    for col,lo,hi in limits(q):
        context=('при малой боковой нагрузке' if col<2 else
                 'при большой боковой нагрузке' if col<4 else 'при росте боковой нагрузки')
        terms.append(f'{FEATURES[col]} {context} от {ru(lo,4)} до {ru(hi,4)} мм')
    law=q['law']
    condition=' и '.join(terms).capitalize()
    action='увеличиваю сжатие с 0,060 до 0,180 Н при боковой нагрузке 0,092 Н'
    if law['feature'] is None:
        quantity='деформация' if q['outcome']=='compression_mm' else 'сдвиг'
        verb='увеличивается' if law['offset']>0 else 'уменьшается'
        detail=f"{quantity} обычно {verb} примерно на {ru(abs(law['offset']))} мм"
    else:
        variable=law['feature']
        step=law['scale']*.01
        detail=(f"прогнозирую {EFFECTS[q['outcome']]}. В этой группе каждые дополнительные "
                f"0,010 мм по признаку «{FEATURES[variable]}» меняют прогноз на {ru(step)} мм")
    return (head+'Пример группы при слабом сжатии. '+condition+'. Когда я '+action+', '+detail+
            f". На отдельных проверочных образцах средняя ошибка составила {ru(q['mae'])} мм.")


def report(last):
    if last is None:
        return 'Проверок пока нет. Скажи «Перенеси опыт на другой захват».'
    text=[f"Виртуальный стенд. Тип захвата — {NAMES[last['body']]}.",
          'После восьми слабых проб я увеличил сжатие с 0,060 до 0,180 Н.']
    for p,c in zip(last['prediction'],last['checks']):
        name=EFFECTS[p['outcome']].capitalize()
        if c['status']=='abstained':
            reason={'known_geometry':'Эта форма уже знакома.','outside':'Отклик за пределами изученного диапазона.',
                    'conflicting_history':'Предыдущие измерения этой формы противоречат друг другу.',
                    'unreliable_body':'На этом захвате правило давало слишком много ошибок.'}
            text.append(f"{name} не предсказывал. "+reason.get(p['status'],'Проверенного правила пока нет.'))
            continue
        verdict={'consistent':'Результат в пределах допуска.','contradicted':'Прогноз не подтвердился.',
                 'unresolved':'Измерения не позволяют сделать вывод.'}[c['status']]
        text.append(f"{name} в мм. Прогноз {ru(p['estimate'])}, измерение {ru(c['observed'])}. {verdict}")
    return ' '.join(text)


def why(last):
    if last is None:
        return report(last)
    text=['Я сравнил отклик при слабом сжатии с записями других предметов.']
    if any(p.get('excluded_geometry') for p in last['prediction']):
        text.append('Все прежние измерения этой формы я исключил до прогноза.')
    for p,c in zip(last['prediction'],last['checks']):
        if p['status']!='hypothesis':
            continue
        origins=', '.join(NAMES[b] for b in p['origins'])
        err=ru(abs(p['estimate']-c['observed']))
        text.append(f"{EFFECTS[p['outcome']].capitalize()} я оценивал по группе из {p['support']} примеров. "
                    f"Источник опыта — {origins}. Группу проверил отдельно на {p['validation']} образцах. "
                    f"Ошибка прогноза составила {err} мм при допуске {ru(p['tolerance'])} мм.")
    if not any(p['status']=='hypothesis' for p in last['prediction']):
        text.append('Подходящего проверенного правила для этого захвата не нашёл.')
    return ' '.join(text)


def respond(brain,raw,normalized):
    actions={'изучи физические свойства разных предметов':'learn',
             'найди новые физические понятия':'learn',
             'перенеси опыт на другой захват':'tendon','проверь перенос опыта':'tendon',
             'перенеси опыт на кисть':'hand','перенеси опыт на другой предмет':'parallel'}
    show=normalized in ('какие физические понятия ты открыл','покажи физические понятия',
                        'что ты узнал о физических свойствах')
    last=normalized in ('покажи последний перенос опыта','как прошел перенос опыта',
                        'как прошёл перенос опыта','что показал перенос опыта')
    detail=normalized in ('объясни перенос опыта','как ты перенес опыт','как ты перенёс опыт')
    action=actions.get(normalized)
    if not (show or last or detail or action) or any(c in raw for c in '«»"“”'):
        return None
    if action and '?' in raw:
        return 'Для запуска дай прямую команду без вопросительного знака.'
    if action and (not brain.enabled or brain.phase in ('disabled','paused','waiting_core','error')):
        return 'Сейчас обучение приостановлено. Опыт не запускаю.'
    try:
        book=brain.physical_concepts(brain.folder)
        if detail:
            return why(book.last)
        if action=='learn':
            practice(brain,book,'parallel',96)
        elif action:
            practice(brain,book,action)
        return explain(book.model) if show or action=='learn' else report(book.last)
    except (ValueError,TypeError,KeyError,OverflowError,OSError,RecursionError,sqlite3.Error):
        return 'Не удалось проверить журнал или показания захвата. Перенос не подтверждён.'
