# SPDX-License-Identifier: AGPL-3.0-only
"""Один предмет обсуждения для слов, трёхмерных форм и результатов опытов."""
from __future__ import annotations
import re
import secrets
import sqlite3

from semantic_memory import Meanings, key
import semantic_grounding as ground
import affordance_dialogue
import analogy_dialogue
import information_dialogue
import hypothesis_dialogue
import inner_dialogue
from affordances import record


ERRORS = (OSError, sqlite3.Error, ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError)
MISSING = 'Пока неясно, о каком предмете речь. Укажи имя или выбери предмет.'
UNVERIFIED = 'Не удалось сверить запись с её источником. Вывод отложил.'
PRONOUNS = {'это', 'его', 'ее', 'ее снова', 'него', 'ней', 'нем', 'ним', 'этом', 'нем самом', 'этот предмет',
            'эту форму', 'этот образец', 'им', 'ей', 'ней снова', 'этой модели'}
ORDINAL = ('первый', 'второй', 'третий', 'четвертый', 'пятый', 'шестой')
QUESTIONS = {
    'recall': r'(?:что (?:ты )?(?:помнишь|знаешь) (?:об?|про)|расскажи (?:мне )?(?:об?|про)|вспомни) (.+)',
    'source': r'(?:откуда (?:ты )?(?:это знаешь|об этом знаешь|знаешь об этом|это узнал)|почему ты так решил)',
    'actions': r'что (?:мы|ты) (?:(?:делал[аи]?|сделал[аи]?) (?:с|со) (.+)|(?:с|со) (.+) (?:делал[аи]?|сделал[аи]?))',
    'shape': r'(?:как выглядит|какая форма у|какие размеры у|опиши форму) (.+)',
    'history': r'(?:история изменений|что изменилось в записи) (?:о |об |про )?(.+)',
}


def clean(name):
    return name.strip().strip('«»"“”').strip()


def state(d):
    return (d.cloud, d.program, d.angle, getattr(d, 'pitch', 0), getattr(d, 'object_state', None))


class Conversation:
    def __init__(self, folder):
        self.memory = Meanings(folder)
        self.focus = self.pending = self.report = None
        self.candidates = ()
        self.clouds = {}
        self.language = None
        self.check_example = None
        self.clarification = None
        self.hypothesis = None
        self.scene_session = secrets.token_hex(16)

    def select(self, text):
        word = key(clean(text))
        if word in PRONOUNS or not word:
            item = self.memory.get(self.focus) if self.focus else None
            return [item] if item else []
        return self.memory.find(word)

    def recall(self, word):
        matches = self.select(word)
        if matches or not word or word in PRONOUNS:
            return matches
        # Название может быть известно словарю восприятия в другом падеже.
        concept = self.language(clean(word)) if self.language else clean(word)
        return self.memory.find(concept, 'origin')

    def choose(self, items, request):
        if not items:
            return MISSING
        if len(items) == 1:
            self.focus = items[0].identity
            return items[0]
        self.focus = None
        self.candidates = ([x.identity for x in items], request)
        choices = ', '.join(f"{n}) {x.origin['title']}" for n, x in enumerate(items, 1))
        return 'Есть несколько совпадений, начиная с последнего. ' + choices + '. Уточни номер.'

    def discuss(self, item, question):
        if isinstance(item, str):
            return item
        return '«' + item.title + '». ' + ground.describe(item, self.memory.path.parent, question)

    def intent(self, raw):
        text = key(raw.rstrip(' .!?'))
        # Вопрос или цитата не дают ни записи, ни показа.
        command = '?' not in raw and not raw.startswith(('«', '"', '“'))
        example, self.check_example = self.check_example, None
        prior, self.clarification = self.clarification, None
        contrast, self.hypothesis = self.hypothesis, None
        options, self.candidates = self.candidates, ()
        if command and options:
            match = re.fullmatch(r'(?:вариант |номер )?([1-6]|' + '|'.join(ORDINAL) + ')', text)
            if match:
                word = match[1]
                pos = int(word)-1 if word.isdigit() else ORDINAL.index(word)
                if pos < len(options[0]):
                    item = self.memory.get(options[0][pos])
                    if item:
                        self.focus = item.identity
                        return item if options[1] in ('show', 'become') else self.discuss(item, options[1])
                return MISSING
        branch = inner_dialogue.answer(self,text,command)
        if branch is not None:
            return branch
        cause = hypothesis_dialogue.answer(self,text,command,contrast)
        if cause is not None:
            return cause
        info = information_dialogue.answer(self,text,command,prior)
        if info is not None:
            return info
        analogy = analogy_dialogue.answer(self.memory, text, command, self, example)
        if analogy is not None:
            return analogy
        concept = affordance_dialogue.answer(self, text, command)
        if concept is not None:
            return concept
        definition = re.fullmatch(r'(?:что (?:значит|означает)|как ты понимаешь) (?:слово )?(.+)', text)
        if definition:
            word = self.memory.word(clean(definition[1]))
            if word:
                self.focus = word.identity
                return self.discuss(word, 'recall')
        if command:
            term = re.fullmatch(r'(запомни слово|исправь значение слова) (.+?)\s+(?:[—–-]|значит|означает)\s+(.+)',
                                raw.rstrip(' .!'), re.I)
            if term:
                label = clean(term[2])
                if not re.fullmatch(r'[\w][\w -]{0,59}', label) or key(label) in PRONOUNS:
                    return 'Укажи короткое название.'
                self.focus = self.memory.define(label, term[3], revise=key(term[1]).startswith('исправь'))
                if not self.focus:
                    return 'У меня ещё нет такого определения.'
                return 'Сохранил твоё объяснение слова «' + label + '».'
            name = re.fullmatch(r'(?:назови (?:это|его|ее|её|этот предмет|этот образец|эту форму)|'
                                r'запомни (?:это|его|её|ее|этот предмет|этот образец) как|'
                                r'(?:пусть это будет|будем называть это))\s+(.+)', raw.rstrip(' .!'), re.I)
            if name:
                label = clean(name[1])
                if not re.fullmatch(r'[\w][\w -]{0,59}', label) or key(label) in PRONOUNS:
                    return 'Укажи короткое имя без знаков препинания.'
                selected = self.memory.get(self.focus) if self.focus else None
                if not selected or selected.origin['source']['kind'] == 'word':
                    return MISSING
                self.memory.add(self.focus, 'name', dict(text=label))
                if len(self.memory.find(label)) > 1:
                    return 'Имя «' + label + '» встречалось раньше. Сохраню предметы отдельно.'
                message = 'Запомнил имя «' + label + '».'
                if self.memory.word(label):
                    message += ' Связал его с твоим объяснением этого слова.'
                return message
            note = re.fullmatch(r'(запомни|исправь)(?: запись)? (?:про|об?) (.+?)(?:,?\s+что\s+|\s+[—–-]\s+|:\s*)(.+)',
                                raw.rstrip(' .!'), re.I)
            legacy = not note
            if legacy:
                note = re.fullmatch(r'(запомни|исправь),?\s+что\s+(.+?)\s+[—–-]\s+(.+)',
                                    raw.rstrip(' .!'), re.I)
            if note:
                items = self.select(note[2])
                if not items and legacy:
                    return None
                if len(items) != 1:
                    return 'Для записи нужно однозначно выбрать предмет.'
                item = items[0]
                previous = item.active('note')
                replace = key(note[1]) == 'исправь'
                if replace and not previous:
                    return 'У этого предмета нет твоих заметок для исправления.'
                if len(note[3]) > 500:
                    return 'Сократи заметку до 500 знаков.'
                self.focus = item.identity
                self.memory.add(item.identity, 'note', dict(text=note[3]),
                                replaces=previous[-1].number if replace else None)
                return ('Исправил последнюю заметку' if replace else 'Запомнил с твоих слов') + ' про «' + item.title + '».'
            find = re.fullmatch(r'(найди|покажи) по (?:описанию|заметке) (.+)', text)
            if find:
                related = {}
                for hit in self.memory.find(clean(find[2]), 'note'):
                    objects = self.memory.find(hit.title) if hit.origin['source']['kind'] == 'word' else []
                    for obj in objects or [hit]:
                        related[obj.identity] = obj
                items = list(related.values())[:6]
                if find[1] == 'покажи':
                    return self.choose(items, 'show')
                item = self.choose(items, 'recall')
                return self.discuss(item, 'recall')
            show = re.fullmatch(r'(покажи|стань|превратись в) (?:мне )?(?:снова )?(.+?)( из памяти| снова)?', text)
            if show:
                target = clean(show[2])
                if not show[3] and target in PRONOUNS:
                    return None
                if not show[3] and target in ('модель мира', 'модель мира и тела', 'опыт', 'прогресс', 'скелет'):
                    return None
                items = self.recall(target) if show[3] == ' из памяти' else self.select(target)
                if items or show[3] == ' из памяти':
                    return self.choose(items, 'show' if show[1] == 'покажи' else 'become')
        # Обратный поиск по типу следа. Итог опыта заново читает describe.
        traces = {'клали в коробку': ('change', 'placed'), 'перемещали': ('change', 'moved'),
                  'поворачивали': ('turn', ''), 'показывали повторно': ('view', ''),
                  'проверяли на сжатие': ('measurement', 'compression'),
                  'проверяли на сдвиг': ('measurement', 'shift')}
        action = re.fullmatch(r'(?:что|какой предмет|какую форму) мы (.+)', text)
        if action and action[1] in traces:
            kind, term = traces[action[1]]
            item = self.choose(self.memory.find(term, kind), 'actions')
            return self.discuss(item, 'actions')
        if text in ('как мы называли эту форму', 'как я называл эту форму', 'как я назвал эту форму',
                    'ты уже видел такую форму', 'на что это похоже из памяти'):
            item = self.memory.get(self.focus) if self.focus else None
            if not item or not item.origin['visual']:
                return MISSING
            peers = self.memory.find(item.origin['visual']['geometry'], 'mesh')
            names = list(dict.fromkeys(r.data['text'] for x in peers for r in x.active('name')))
            if not names:
                return 'Не нашёл имени для такой сетки.'
            return 'Такая же геометрия была у «' + '», «'.join(names) + '». Это ещё не доказывает тождество предметов.'
        for question, pattern in QUESTIONS.items():
            match = re.fullmatch(pattern, text)
            if match:
                word = next((x for x in match.groups() if x), '')
                items = self.recall(word) if question == 'recall' else self.select(word)
                if items:
                    return self.discuss(self.choose(items, question), question)
        return None

    def begin(self, d, turn, item, mode):
        program = ground.for_display(item, self.memory.path.parent)
        if not program:
            return 'В этом опыте нет сохранённой 3D-формы.'
        # Через обычный протокол сборки. Новое событие только после ready.
        token = turn['id']
        d.pending = (token, item.title)
        d.building = program
        d.append = False
        d.temporary = mode
        d.next_history = []
        d.last = token
        if hasattr(d, 'waiting'):
            d.waiting = (token, mode)
            home = d.home()
        else:
            home = d.home if d.preview else {'cloud': d.cloud}
        d.reply = dict(id=token, answer=None, form=d.form, subject=d.subject,
                       generate=item.title, program=program)
        if home.get('cloud') is not None and (mode or hasattr(d, 'waiting')):
            d.reply['retainCloud'] = home['cloud']
        self.pending = (token, program, item.identity, None)
        self.focus = None
        return d.reply

    def confirmed(self, d, ready, planned):
        token, program, recalled, parent = planned
        if (type(ready) is not int or token != ready or d.pending or d.cloud != ready
                or d.form != 'generated' or d.program != program):
            return
        image = ground.visual(program)
        if recalled:
            item = self.memory.get(recalled)
            if not item or item.origin['visual'] != image:
                raise ValueError('stale image')
            self.memory.add(recalled, 'view', dict(preview=d.preview, attempt=secrets.token_hex(16)))
            self.focus = recalled
            if item.origin['source']['kind'] == 'comparison':
                d.reply['answer'] += ' Это модель габаритов по снимку, без деталей поверхности.'
        else:
            src = dict(kind='display', attempt=secrets.token_hex(16), token=token,
                       preview=d.preview, renderer='mesh/1', geometry=image['geometry'])
            title = self.language(d.subject) if self.language else d.subject
            self.focus = self.memory.remember(src, title, visual=image, parent=parent)
        self.clouds[d.cloud] = (program, self.focus)
        self.study(self.focus)
        while len(self.clouds) > 16:
            del self.clouds[next(iter(self.clouds))]

    def study(self, identity):
        # Непригодная проекция не отменяет состоявшийся показ.
        try:
            from facet_memory import observe
            observe(self.memory, record(self.memory, identity))
            from cause_memory import study
            study(self.memory, identity)
        except ERRORS:
            return

    def observed(self, d, before, turn, result):
        if result and result.get('generate') and d.pending:
            parent = self.clouds.get(before[0]) if getattr(d, 'append', False) or getattr(d, 'edit', None) else None
            self.pending = (turn['id'], d.building, None, parent[1] if parent and parent[0] == before[1] else None)
            self.focus = None
            return
        if self.report:
            kind, report = self.report
            self.focus = None
            if kind == 'world':
                self.focus = self.memory.remember(ground.world_source(report), 'предмет из опыта с движением')
            else:
                target = getattr(d.intelligence.comparison_context, 'subject', None)
                for obj in report['objects']:
                    identity = ground.sample(self.memory, report, obj)
                    if obj['id'] == target:
                        self.focus = identity
            return
        after = state(d)
        screen = self.clouds.get(d.cloud)
        self.focus = None
        if not screen or screen[0] != d.program or d.form != 'generated' or before[:2] != after[:2]:
            return
        identity = screen[1]
        if before[2:4] != after[2:4]:
            self.memory.add(identity, 'turn', dict(yaw=d.angle, pitch=after[3]))
            self.focus = identity
        if before[4] != after[4]:
            old = self.memory.get(identity).active('state')
            previous = old[-1].number if old else None
            if getattr(after[4], 'source', None) == 'reported':
                self.memory.add(identity, 'state', dict(contents=after[4].contents, upright=after[4].upright),
                                replaces=previous)
            elif old:
                self.memory.add(identity, 'withdraw', {}, replaces=previous)
            self.focus = identity
        # Сохраняем совместимость с прежним локальным словарём Text3D.
        name = re.fullmatch(r'запомни (?:эту )?(?:форму|модель|объект) как (.+)', key(turn['text']))
        if name and (result.get('answer') or '').startswith('Запомнил форму'):
            self.memory.add(identity, 'name', dict(text=name[1]))
            self.focus = identity

    def scene(self, world, before, title):
        """Снимок ПОСЛЕ ответа симулятора. Не управляет сценой и не повторяет запрос."""
        self.focus = self.pending = None
        self.candidates = ()
        previous = {row['id']: row for row in before}
        current = {row['id']: row for row in world.items}
        changed = []
        try:
            for n in sorted(set(previous) | set(current)):
                a, b = previous.get(n), current.get(n)
                if a == b:
                    continue
                row = b or a
                if a and b and (a['k'], a.get('semantic_id')) != (b['k'], b.get('semantic_id')):
                    raise ValueError('replaced scene instance')
                # У старых сцен без сквозной метки связь гарантирована лишь внутри процесса.
                instance = row.get('semantic_id') or self.scene_session
                source = dict(kind='scene', instance=instance, slot=n, concept=row['k'])
                ident = ground.digest(source)
                if not self.memory.get(ident):
                    if not b:
                        continue
                    label = world.data.get('custom', {}).get(row['k'], {}).get('word') or title(row['k'])
                    image = ground.visual(world.program(row['k']))
                    self.memory.remember(source, label, visual=image)
                    self.study(ident)
                if not b:
                    action = 'removed'
                elif not a:
                    action = 'created'
                elif a['parent'] != b['parent'] and b['parent']:
                    action = 'placed'
                elif a['p'] != b['p']:
                    action = 'moved'
                elif (a['yaw'], a['pitch']) != (b['yaw'], b['pitch']):
                    action = 'rotated'
                else:
                    continue
                self.memory.add(ident, 'change', dict(action=action, before=a, after=b))
                if action == 'placed':
                    host = current.get(b['parent'])
                    if host and host.get('semantic_id') and host['id'] != n:
                        holder = ground.digest(dict(kind='scene', instance=host['semantic_id'],
                                                    slot=host['id'], concept=host['k']))
                        if self.memory.get(holder):
                            self.memory.add(holder, 'received', dict(guest=ident, placement=b))
                changed.append(ident)
        except ERRORS:
            return False
        if len(changed) == 1:
            self.focus = changed[0]
        return True

    def handle(self, d, turn):
        if (not isinstance(turn, dict) or type(turn.get('id')) is not int or turn['id'] == d.last
                or not isinstance(turn.get('text'), str) or not 1 <= len(turn['text']) <= 2000):
            return d.handle(turn)
        if d.preview and d.now >= d.until:
            (d.restore_pose if hasattr(d, 'restore_pose') else d.restore)()
        if hasattr(d, 'label') and hasattr(d, 'pose'):
            self.language = lambda word: d.label(dict(form='generated', subject=word))
        planned, self.pending = self.pending, None
        self.report = None
        if 'ready' in turn:
            self.clarification = None
            self.hypothesis = None
        if 'ready' not in turn:
            raw = turn['text'].strip()
            try:
                reply = self.intent(raw)
                if reply is not None and not isinstance(reply, str):
                    reply = self.begin(d, turn, reply, key(raw).startswith('покажи '))
            except ERRORS:
                self.focus, self.candidates = None, ()
                reply = UNVERIFIED
            if reply is not None:
                d.intelligence.comparison_context = d.intelligence.comparison_pending = None
                if isinstance(reply, str):
                    d.pending = None
                    if hasattr(d, 'waiting'):
                        d.waiting = None
                    d.last = turn['id']
                    d.reply = dict(id=d.last, subject=d.subject, form=d.form, answer=reply)
                return d.reply
        before = state(d)
        result = d.handle(turn)
        # В переносимом варианте общий собеседник может отсутствовать.
        if (result and not result.get('answer') and not result.get('generate')
                and 'ready' not in turn and re.fullmatch(QUESTIONS['recall'], key(raw.rstrip(' .!?')))):
            result['answer'] = 'В этом профиле я пока не нашёл связанного воспоминания.'
        try:
            if 'ready' in turn:
                # Чужая квитанция не закрывает настоящую ожидаемую сборку.
                if planned and d.pending and d.pending[0] == planned[0]:
                    self.pending = planned
                elif planned:
                    self.confirmed(d, turn['ready'], planned)
                elif d.pending is None:
                    self.focus = None
            else:
                self.observed(d, before, turn, result)
        except ERRORS:
            self.focus = None
            if result and result.get('answer'):
                result['answer'] += ' Не удалось сохранить связь с опытом.'
        finally:
            self.report = None
        return result
