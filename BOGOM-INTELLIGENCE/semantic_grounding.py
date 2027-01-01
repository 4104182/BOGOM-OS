# SPDX-License-Identifier: AGPL-3.0-only
"""Связь слов с геометрией, проверками контакта и последствиями виртуальных действий."""
import hashlib
import json
import math
import struct

from semantic_memory import Meanings, digest, encode


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")


def visual(program):
    """Отпечаток строим по вершинам и граням, а не по названию модели."""
    import solids
    if not isinstance(program, str) or len(program) > 40000:
        raise ValueError('bad program')
    doc = json.loads(program, parse_constant=_reject_json_constant)
    parts = doc['parts']
    if not 1 <= len(parts) <= 96 or type(doc['seed']) is not int:
        raise ValueError('bad shape')
    for row in parts:
        if (len(row) != 10 or not isinstance(row[0], str)
                or any(type(v) not in (int, float) or not abs(v) < 10000 for v in row[1:])):
            raise ValueError('bad part')
    points, faces = solids.mesh(parts)
    lengths = [max(col) - min(col) for col in zip(*points)]
    if len(lengths) != 3 or not all(math.isfinite(x) and x >= 0 for x in lengths) or not max(lengths):
        raise ValueError('invalid extent')
    finger = hashlib.sha256(struct.pack('>II', len(points), len(faces)))
    for point in points:
        finger.update(struct.pack('>ddd', *point))
    for face in faces:
        finger.update(struct.pack('>III', *face))
    return dict(program=program, geometry=finger.hexdigest(), parts=len(parts),
                proportions=[round(100*x/max(lengths), 2) for x in lengths])


def for_display(item, folder):
    """Доступна только команда визуализации. Записи опыта не порождают команд."""
    image = item.origin['visual']
    if not image:
        return None
    if item.origin['source']['kind'] == 'comparison':
        measure(folder, item)
    if visual(image['program']) != image:
        raise ValueError('the rendered geometry has changed')
    return image['program']


def comparison_source(report, obj):
    return dict(kind='comparison', series=report['series'], forecast=report['forecast'],
                bodies=report['bodies'], subject=obj['id'],
                instance=obj.get('instance'), geometry=obj['geometry'], size_mm=obj['size_mm'])


def sample(memory, report, obj):
    # Это только габаритная модель трёхмерного снимка. Глубина у стенда вторая.
    width, depth, height = obj['size_mm']
    if not all(0 < x < 10000 for x in (width, depth, height)):
        raise ValueError('invalid size')
    box = ['box', 0, 0, 0, width, height, depth, 0, 0, 0]
    identity = memory.remember(comparison_source(report, obj),
                               'образец №' + str(report['objects'].index(obj)+1),
                               visual=visual(encode(dict(parts=[box], seed=0))))
    # Вопрос о другом свойстве в том же опыте не создаёт ещё один предмет.
    memory.add(identity, 'measurement', dict(criterion=report['criterion']))
    return identity


def world_source(record):
    return dict(kind='world', scope=record['scope'], version=record['schema'], record=digest(record))


def measure(folder, item):
    """Пересчитываем по последней ревизии именно этой серии, без повторного опыта."""
    from comparison_cycle import Comparison
    from comparison_dialogue import execution, number, sizes
    from transfer_library import FILE
    src = item.origin['source']
    if not (folder / FILE).is_file():
        raise ValueError('missing comparisons')
    bench = Comparison(folder)
    axes = item.active('measurement')
    if not axes:
        raise ValueError('incomplete sample')
    text = ''
    for axis in axes:
        field = axis.term
        revisions = bench.history(src['series'], field)
        report = revisions[-1]
        matches = [(i, o) for i, o in enumerate(report['objects']) if o['id'] == src['subject']]
        if len(matches) != 1 or comparison_source(report, matches[0][1]) != src:
            raise ValueError('unbound comparison')
        i, obj = matches[0]
        if not text:
            text = (f"Виртуальный стенд, серия {src['series']}. Ширина, глубина и высота по снимку — "
                    + sizes(obj) + ' мм. ')
            if report['execution'] != 'confirmed':
                if any(r['execution'] == 'confirmed' for r in revisions[:-1]):
                    text += 'Прежнее подтверждение отозвано. '
                return text + execution(report)
            text += 'Запись подтверждает контакт. '
        if report['execution'] != 'confirmed':
            return execution(report)
        if report['measured_ranges_mm'] and field in ('compression', 'shift'):
            lo, hi = report['measured_ranges_mm'][i]
            label = 'Сжатие' if field == 'compression' else 'Боковой сдвиг'
            text += f'{label} на проверенных участках — от {number(lo)} до {number(hi)} мм. '
    if len(axes) > 1:
        return text.strip()
    if report['choice'] is None:
        text += 'Общего победителя определить не удалось.'
    elif i == report['choice']:
        text += 'В этом сравнении выбран именно этот образец.'
    return text.strip()


def world_record(folder, item):
    from world_memory import Worlds
    src = item.origin['source']
    if not (folder / 'world-v1.sqlite3').is_file():
        raise ValueError('missing world')
    report = Worlds(folder).recall(src['scope']['session'])
    if not report or world_source(report) != src:
        raise ValueError('unbound world')
    return report


def movement(folder, item):
    from world_dialogue import summary
    return summary(world_record(folder,item))


def describe(item, folder, question):
    origin = item.origin
    kind = origin['source']['kind']
    details = []
    image = origin['visual']
    if kind == 'word':
        details.append('Это твоё объяснение слова.')
        linked = Meanings(folder).find(item.title)
        if linked:
            details.append('С ним связаны записи о предметах — ' +
                           ', '.join(x.origin['title'] for x in linked) + '.')
    elif kind == 'display':
        action = 'показывал эту модель' if origin['source']['preview'] else 'принимал эту форму'
        details.append(f"Я {action}. Исходное название — «{origin['title']}».")
    elif kind == 'scene':
        changes = {'created': 'появился', 'removed': 'был убран', 'rotated': 'повернулся',
                   'moved': 'переместился', 'placed': 'оказался в коробке'}
        trace = [changes[r.term] for r in item.active('change')]
        if trace:
            details.append('В виртуальной сцене предмет «' + origin['title'] + '» ' + ', затем '.join(trace[-5:]) + '.')
        else:
            details.append('В памяти осталась только модель предмета из виртуальной сцены.')
    elif kind == 'comparison':
        details.append(measure(folder, item))
    elif kind == 'problem':
        details.append(f"Примеров в задаче — {len(item.active('analog_fact'))}.")
    elif kind == 'inner_world':
        from inner_dialogue import describe as describe_model
        from inner_memory import InnerWorlds
        details.append(describe_model(InnerWorlds(Meanings(folder)).recall(item.identity)))
    elif kind == 'hypothesis':
        from hypothesis_memory import Hypotheses
        from hypothesis_dialogue import describe
        details.append(describe(Hypotheses(Meanings(folder)).recall(item.identity)))
    elif kind == 'information':
        finding = item.finding
        if item.active('revocation'):
            details.append('Вывод по этому опыту отозван.')
        elif not finding:
            details.append('Проверка не завершена.')
        elif finding.data['status']=='resolved':
            result = 'да' if finding.data['answer'] else 'нет'
            details.append(f'Для того случая по условиям модели получился ответ «{result}».')
        else:
            details.append('Вывод по этому опыту отложен.')
    else:
        details.append(movement(folder, item))
    if question == 'source':
        details.append({'word': 'Это определение получено от тебя.',
                        'scene': 'Сравнил запись сцены до и после команды. Текущее положение этим не подтверждается.',
                        'comparison': 'Сверил снимок, идентификатор образца и последнюю версию журнала контактов.',
                        'problem': 'Сверил примеры задачи с учётом исправлений.',
                        'hypothesis': 'Сверил прогнозы и журнал вмешательств на копии.',
                        'information': 'Сверил записи этого опыта. Они относятся только к тому событию.',
                        'world': 'Сверил журнал этой попытки и проверку влияния команд.',
                        'display': 'Приложение подтвердило сборку. Я сохранил программу формы и отпечаток её трёхмерной сетки.'}[kind])
    if image and question in ('recall', 'shape'):
        if kind in ('display', 'scene'):
            dims = ' × '.join(str(round(x)) for x in image['proportions'])
            details.append(f"Число частей — {image['parts']}. Пропорции по ширине, высоте и глубине — {dims}.")
        else:
            details.append('Могу показать габариты, точная поверхность по ним неизвестна.')
    if question in ('recall', 'actions'):
        views = item.active('view')
        if views:
            details.append(f'Повторных показов и превращений по памяти — {len(views)}.')
        turns = item.active('turn')
        if turns:
            details.append('Менял ракурс модели на экране.')
        if origin['parent']:
            earlier = Meanings(folder).get(origin['parent'])
            if earlier:
                if kind in ('information','hypothesis'):
                    details.append(f'Проверка для задачи «{earlier.title}».')
                else:
                    details.append(f'Это изменение более ранней модели «{earlier.title}».')
    if question in ('recall', 'source', 'history'):
        for name in item.active('name'):
            concept = Meanings(folder).word(name.term)
            if concept:
                for note in concept.active('note')[-2:]:
                    details.append('Ты объяснил слово «' + name.data['text'] + '» как «' + note.data['text'] + '».')
        notes = item.active('note')
        for row in notes[-4:]:
            details.append('По твоим словам, «' + row.data['text'] + '».')
        states = item.active('state')
        if states:
            reported = states[-1].data
            content = {'liquid': 'жидкость', 'empty': 'пусто', 'loose': 'сыпучее содержимое'}
            if reported['contents'] in content:
                details.append('При показе ты сообщил, что внутри ' + content[reported['contents']] + '.')
            if reported['upright']:
                details.append('Ты просил держать предмет вертикально.')
        if question == 'history':
            for row in item.events:
                if row.kind == 'note' and row not in notes:
                    details.append('Прежняя запись больше не действует — «' + row.data['text'] + '».')
    return ' '.join(details)
