# SPDX-License-Identifier: AGPL-3.0-only
"""Фоновый выбор учебных целей виртуального стенда и диалог о результате."""
import sqlite3
import threading
import time

from curriculum_memory import Curriculum,FILE,initial

NAMES={'parallel':'параллельный захват','hand':'кисть','tendon':'сухожильный захват'}
OUTCOMES=('сжатие','боковой сдвиг')
AIMS={'precision':'уменьшить среднюю ошибку','reliability':'сократить число промахов',
      'economy':'обойтись меньшим числом проб'}
QUESTIONS=('какая у тебя цель обучения','чему ты учишься','покажи очередь обучения',
           'что ты сейчас изучаешь','почему ты выбрал эту цель','какие у тебя цели обучения')
REVIEWS=('что дало самостоятельное обучение','покажи результаты самостоятельного обучения',
         'как ты оцениваешь результат обучения','чему ты научился самостоятельно')
COMMANDS={'запусти самостоятельное обучение':'start','продолжи самостоятельное обучение':'resume',
          'приостанови самостоятельное обучение':'pause','отмени последнее самостоятельное улучшение':'undo'}
ERRORS=(ValueError,TypeError,KeyError,IndexError,ArithmeticError,OSError,RecursionError,sqlite3.Error)


class Scheduler:
    """Не более одного рабочего потока и одного шага. При простое ждём новых контактов."""
    def __init__(self,brain):
        self.brain=brain
        self.worker=None
        self.enabled=bool(brain.core)
        self.next_check=0.
        self.failed=False
        self.closed=False

    def close(self):
        """Сначала запретить следующий шаг, затем дождаться конца текущей записи."""
        self.closed=True
        if self.worker and self.worker is not threading.current_thread():
            self.worker.join()

    def allowed(self):
        return (not self.closed and self.enabled and self.brain.enabled and
                self.brain.phase=='learning' and not self.brain.error)

    def tick(self,force=False):
        if (not self.allowed() or (self.worker and self.worker.is_alive()) or
                (not force and time.monotonic()<self.next_check)):
            return
        def run():
            try:
                state=Curriculum(self.brain.folder).step(force=force,allowed=self.allowed)
                pending=bool(state['queue'])
                if not pending and not state['paused'] and self.allowed():
                    from long_term import Horizon
                    plan=Horizon(self.brain.folder).step(allowed=self.allowed)
                    pending=bool(plan and plan['status']=='working')
                    if plan and plan['status']=='verified' and self.allowed():
                        from skill_library import Skills,RUNNING
                        skill=Skills(self.brain.folder).step(allowed=self.allowed)
                        pending=bool(skill and skill['stage'] in RUNNING)
                    if plan and plan['status']=='verified' and not pending and self.allowed():
                        from transfer_library import Transfer
                        from transfer_bench import advance
                        journal=Transfer(self.brain.folder)
                        pending=advance(journal,self.allowed)
                        if not pending and self.allowed():
                            from probe_bench import advance as check_sensors
                            pending=check_sensors(journal,self.allowed)
                        if not pending and self.allowed():
                            from fresh_bench import advance as check_freshness
                            pending=check_freshness(journal,self.allowed)
                        if not pending and self.allowed():
                            from revision_bench import advance as review_knowledge
                            pending=review_knowledge(journal,self.allowed)
                        if not pending and self.allowed():
                            from intelligence import Intelligence
                            pending=Intelligence.reasoning_methods(self.brain.folder).step(self.allowed)
                delay=.8 if pending and not state['paused'] else 60.
                self.failed=False
            except ERRORS:
                delay=120.
                self.failed=True
            self.next_check=time.monotonic()+delay
        self.worker=threading.Thread(target=run,name='BOGOM curriculum',daemon=True)
        self.worker.start()


def describe(goal):
    return f"{NAMES[goal['body']]}, {OUTCOMES[goal['axis']]} — {AIMS[goal['aim']]}"


def review(state):
    attempts=state['attempts']
    if not attempts:
        return 'Законченных проверок в этом раунде пока нет.'
    passed=[a for a in attempts if a['result']['status']=='accepted']
    applied={v['trial'] for v in state['versions'] if v['cycle']==state['cycle']}
    deferred=sum(a['result']['status']=='defer' for a in attempts)
    item=attempts[max(applied)] if applied else attempts[-1]
    result=item['result']
    a,b=(result['comparison'][k] for k in ('old','new'))
    note=('Применил' if applied else 'Проверил без применения')
    rejected=len(attempts)-len(passed)-deferred
    return (f"На виртуальном стенде проверено целей — {len(attempts)}. "
            f"Применено — {len(applied)}, отклонено — {rejected}, отложено — {deferred}. "
            f"{note} вариант «{describe(item['goal'])}». "
            f"На {a['count']} новых предметах промахов было {a['failed']}, стало {b['failed']}. "
            f"Дополнительных действий было {a['actions']}, стало {b['actions']}. "
            f"На поиск и проверку в этом раунде потратил {state['spent']} виртуальных действий.")


def explain(state):
    queue=state['queue']
    prefix='Самостоятельное обучение на паузе. ' if state['paused'] else ''
    if not queue:
        if state['cycle']:
            return prefix+'Очередь пуста. Жду новых наблюдений. '+review(state)
        return prefix+'Пока выбираю цели для виртуальных захватов.'
    first=queue[0]
    comparison=first['evidence']
    old,new=comparison['old'],comparison['new']
    gain=first['history']
    past=(f"Похожий способ прошёл {gain[0]} из {gain[1]} прошлых проверок. " if gain[1] else '')
    reason=(f"Подтверждённых расхождений в недавних опытах — {first['conflicts']}. "
            if first['conflicts'] else '')
    return (prefix+'Очередь обучения на виртуальном стенде. '+
            '. '.join(f'{i}. {describe(g)}' for i,g in enumerate(queue,1))+
            f". На отборочных примерах у первой цели промахов {old['failed']} → {new['failed']}, "
            f"дополнительных действий {old['actions']} → {new['actions']}. "
            f"{past}{reason}Проверю это на новых предметах, прежде чем менять прогноз.")


def answer_goals(brain,raw,normalized):
    text=normalized.replace('ё','е')
    cmd=COMMANDS.get(text)
    if not (cmd or text in QUESTIONS+REVIEWS) or any(c in raw for c in '«»"“”'):
        return None
    if cmd and '?' in raw:
        return 'Чтобы изменить очередь, нужна прямая команда без вопросительного знака.'
    if cmd in ('start','resume') and (not brain.enabled or brain.phase!='learning' or brain.error):
        return 'Обучение сейчас недоступно. Новые проверки не запускаю.'
    try:
        if not cmd:
            if brain.goals.failed:
                return 'Не смог проверить журнал учебных целей. Отложил выбор следующего шага.'
            state=Curriculum(brain.folder).read() if (brain.folder/FILE).exists() else initial()
            return review(state) if text in REVIEWS else explain(state)
        journal=Curriculum(brain.folder)
        if cmd in ('pause','undo'):
            if cmd=='undo' and not journal.read()['versions']:
                return 'Применённых улучшений в журнале пока нет.'
            journal.change(cmd)
            brain.goals.enabled=False
            return ('Вернул прежний прогноз. ' if cmd=='undo' else '')+'Самостоятельное обучение на паузе.'
        journal.change('resume')
        brain.goals.enabled=True
        brain.goals.next_check=0.
        brain.goals.tick(force=cmd=='start')
        return 'Продолжаю самостоятельное обучение на виртуальном стенде.'
    except ERRORS:
        return 'Не смог подтвердить состояние очереди. Решение отложено.'
