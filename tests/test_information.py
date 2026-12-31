# SPDX-License-Identifier: AGPL-3.0-only
"""Отличать две причины одного показания, не приписывая наблюдение другой попытке."""
from dataclasses import replace
from itertools import product
from pathlib import Path
import sys
import tempfile
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/path) for path in (
    'BOGOM-CORE/v2','BOGOM-INTELLIGENCE','BOGOM-INTELLIGENCE/gpu/text3d','BOGOM-MOTION')]

from intelligence import Intelligence
from information_memory import Known, Need, Reading, Scope
from information_search import Model, Step, Channel, plan
from semantic_dialogue import Conversation
from semantic_memory import Meanings, digest
from analogy_memory import task


S = Scope('sample','bench','holder','line','zero','attempt','t0')
SCOPE_FIELDS = ('subject','body','mount','configuration','calibration','event','window')


def sensor(name,values,**options):
    return Channel(name,name,tuple((x,x) for x in values),**options)


def reply(request,value):
    return Reading(request.ticket,request.scope,request.root,value,True)


def delayed():
    # Только первый разряд виден сразу. Цель зависит от последнего.
    # Каждая примитивная операция меняет доступ лишь к соседним местам.
    rows = list(product(range(2),repeat=3))
    def swap(i):
        return tuple(rows.index(x[:i]+(x[i+1],x[i])+x[i+2:]) for x in rows)
    return Model('последний',tuple(bool(x[2]) for x in rows),
                 (sensor('окно',[x[0] for x in rows]),),
                 (Step('первый',swap(0)),Step('второй',swap(1))),depth=2)


class Design(TestCase):
    def test_synthesizes_non_commuting_steps(self):
        m = delayed()
        self.assertEqual(plan(replace(m,depth=1))['status'],'indistinguishable')
        r = plan(m)
        self.assertEqual(r['program']['steps'],['второй','первый'])
        self.assertEqual(r['worst'],3)
        self.assertEqual([x[0] for x in r['forecast']],[0,1]*4)
        self.assertIsNone(r['answer'])
        self.assertFalse(r['executable'])

    def test_proposal_remains_unavailable(self):
        m = delayed()
        old = replace(m,steps=(m.steps[0],replace(m.steps[1],available=False)))
        r = plan(old)
        self.assertEqual(r['status'],'indistinguishable')
        self.assertNotIn('program',r)
        self.assertEqual(r['proposal']['steps'],['второй','первый'])
        self.assertNotEqual(*r['predicted'])
        self.assertEqual(r['witness'],[0,1])

    def test_price_depth_and_usable_shortcut(self):
        m = delayed()
        c = sensor('прямо',[0,1]*4,cost=4)
        self.assertEqual(plan(replace(m,channels=m.channels+(c,)))['worst'],3)
        c = replace(c,cost=2)
        r = plan(replace(m,channels=m.channels+(c,)))
        self.assertEqual(r['program']['channel'],'прямо')
        self.assertEqual(r['program']['steps'],[])

    def test_closed_intervals_and_indistinguishability(self):
        c = Channel('a','line',((0,2),(2,5)))
        m = Model('x',(False,True),(c,replace(c,name='copy')),loss=(10000,0))
        r = plan(m)
        self.assertEqual(r['status'],'indistinguishable')
        self.assertEqual(r['hidden_loss_bound'],10000)
        self.assertEqual(plan(m,remaining=[1])['hidden_loss_bound'],0)
        self.assertEqual(plan(m,remaining=[])['status'],'incompatible')
        self.assertEqual(plan(replace(m,channels=(replace(c,intervals=((0,1),(2,5))),)))['worst'],1)

    def test_partial_decision_can_still_be_useful(self):
        m = Model('x',(True,False,True),(sensor('A',[0,0,1]),))
        self.assertEqual(plan(m)['status'],'ask')
        self.assertIs(plan(m,remaining=[2])['answer'],True)
        self.assertEqual(plan(m,remaining=[0,1])['status'],'indistinguishable')

    def test_invalid_is_not_an_answer(self):
        m = delayed()
        for change in (dict(answers=(True,1)),dict(depth=True),dict(depth=16),
                       dict(steps=(Step('bad',(-1,)*8),)),dict(channels=m.channels*2),
                       dict(loss=(10001,)*8),dict(channels=(sensor('n',[True]*8),)),
                       dict(channels=(sensor('n',[0]*8,cost=0),))):
            with self.assertRaises(ValueError):
                replace(m,**change)
        with self.assertRaises(ValueError):
            plan(m,budget=True)
        with self.assertRaises(ValueError):
            plan(m,remaining=[True])
        with self.assertRaises(ValueError):
            replace(S,window=' ')

    def test_expansion_limit(self):
        steps = tuple(Step(str(i),tuple(j if i!=j else 0 for j in range(16))) for i in range(1,16))
        m = Model('x',(False,)+(True,)*15,(sensor('c',range(16)),),steps,depth=6)
        self.assertEqual(plan(m)['status'],'search_limit')


class Profile(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.book = Meanings(self.folder)
        self.api = Intelligence.information(self.folder)
        self.train = Intelligence.analogies(self.folder)

    def test_frozen_plan_and_restart(self):
        def read(q):
            event = self.book.get(q.episode).events[-1]
            self.assertEqual(event.kind,'question')
            self.assertEqual(event.data['request']['ticket'],q.ticket)
            self.assertNotIn('forecast',vars(q))
            self.assertEqual(event.data['plan']['forecast'][5],[1,1])
            return reply(q,1)
        result = self.api.run(delayed(),S,read,budget=3)
        self.assertTrue(result['answer'])
        self.assertEqual(result['spent'],3)
        identity = result['episode']
        again = Intelligence.information(self.folder)
        self.assertEqual(again.recall(identity,S),result)
        for field in SCOPE_FIELDS:
            bad = again.recall(identity,replace(S,**{field:'new'}))
            self.assertEqual((bad['status'],bad['answer']),('changed',None))
        old = self.book.get(identity)
        self.assertTrue(again.withdraw(identity,'перестановка'))
        self.assertEqual(self.api.recall(identity,S)['status'],'withdrawn')
        self.assertEqual(old.events,self.book.get(identity).events[:-1])
        self.assertFalse(self.api.withdraw(identity,'повтор'))

    def test_same_event_later_window_and_mount(self):
        for field in SCOPE_FIELDS:
            other = replace(S,**{field:'new'})
            r = self.api.run(delayed(),S,lambda q:replace(reply(q,1),scope=other),budget=3)
            self.assertEqual((r['status'],r['answer']),('changed',None))
            row = Known(other,'окно','окно',1,True)
            r = self.api.run(delayed(),S,self.fail,budget=3,observed=(row,))
            self.assertEqual(r['status'],'changed')

    def test_discussion_cannot_change_a_finding(self):
        r = self.api.run(delayed(),S,lambda q:reply(q,0),budget=3)
        ident = r['episode']
        self.book.add(ident,'note',dict(text='первый подход'))
        self.assertEqual(self.api.recall(ident,S),r)
        c = Conversation(self.folder)
        self.assertIn('ответ «нет»',c.intent('Что ты помнишь про последний?'))
        self.assertIn('тому событию',c.intent('Откуда ты это знаешь?'))
        self.api.withdraw(ident,'смена')
        self.book.add(ident,'note',dict(text='проверить ещё раз'))
        self.assertEqual(self.api.recall(ident,S)['status'],'withdrawn')
        self.assertIn('отозван',c.intent('Что ты помнишь про последний?'))
        self.table()
        self.assertIn('Примеров в задаче — 8',c.intent('Что ты помнишь про Сбор?'))

    def test_missing_and_contradictory_evidence(self):
        for reader,status in [(lambda q:None,'unavailable'),(lambda q:reply(q,42),'incompatible'),
                              (lambda q:replace(reply(q,1),linked=False),'unbound'),
                              (lambda q:replace(reply(q,1),root='other'),'wrong_source'),
                              (lambda q:replace(reply(q,1),ticket='previous'),'wrong_request')]:
            r = self.api.run(delayed(),S,reader,budget=3)
            self.assertEqual((r['status'],r['answer'],r['spent']),(status,None,3))
        with self.assertRaises(ValueError):
            self.api.run(delayed(),S,lambda q:reply(q,True),budget=3)

    def test_prior_is_checked_before_acquisition(self):
        a,b = sensor('A',[0,0,1,1]),sensor('B',[0,1,0,1])
        m = Model('цель',(False,False,False,True),(a,b))
        row = Known(S,'A','A',0,True)
        r = self.api.run(m,S,self.fail,observed=(row,row),budget=0)
        self.assertIs(r['answer'],False)
        self.assertEqual(r['spent'],0)
        for prior,status in [((row,replace(row,value=1)),'incompatible'),
                             ((replace(row,linked=False),),'unbound'),
                             ((replace(row,root='B'),),'wrong_source')]:
            r = self.api.run(m,S,self.fail,observed=prior,budget=2)
            self.assertEqual(r['status'],status)
        p = self.api.run(m,S,lambda q:reply(q,1),observed=(replace(row,value=1),),budget=1)
        self.assertTrue(p['answer'])
        self.assertEqual(p['spent'],1)

    def test_two_aliases_one_path(self):
        m = delayed()
        m = replace(m,channels=m.channels+(replace(m.channels[0],name='другой'),))
        r = self.api.run(m,S,self.fail,budget=5,blocked=('окно',))
        self.assertEqual(r['status'],'indistinguishable')
        self.assertEqual(self.api.run(m,S,self.fail,budget=2)['status'],'budget')

    def test_abort_during_measurement(self):
        def revoke(q):
            self.api.withdraw(q.episode,'сбой')
            return reply(q,1)
        r = self.api.run(delayed(),S,revoke,budget=3)
        self.assertEqual((r['status'],r['answer']),('withdrawn',None))
        ids = []
        def crash(q):
            ids.append(q.episode)
            raise RuntimeError
        with self.assertRaises(RuntimeError):
            self.api.run(delayed(),S,crash,budget=3)
        self.assertEqual(self.api.recall(ids[0],S)['status'],'unfinished')

    def test_adaptive_branching(self):
        # Если выбран вход Б, значение А уже не важно, и наоборот.
        for mode,a,b in product([0,1],repeat=3):
            rows = list(product([0,1],repeat=3))
            channels = tuple(sensor(k,x) for k,x in zip('MAB',zip(*rows)))
            model = Model('маршрут',tuple(bool(y if m else x) for m,x,y in rows),channels)
            log = []
            def read(q):
                log.append(q.channel)
                return reply(q,dict(M=mode,A=a,B=b)[q.channel])
            r = self.api.run(model,S,read,budget=2)
            self.assertIs(r['answer'],bool(b if mode else a))
            self.assertEqual(log,['M','B' if mode else 'A'])

    def table(self):
        for a,b,c in product((False,True),repeat=3):
            self.train.teach('Сбор',dict(билет=a,запас=b,паспорт=c),a and c)

    def test_real_task_fields_and_user_clarification(self):
        self.table()
        before = self.book.get(digest(task('Сбор')))
        chat = Conversation(self.folder)
        self.assertIn('«билет»',chat.intent('Какой информации тебе не хватает для задачи «Сбор»?'))
        self.assertIn('«паспорт»',chat.intent('Уточнение — да'))
        self.assertIn('ответ «нет»',chat.intent('Уточнение — нет'))
        self.assertIn('ответ «нет»',chat.intent('Что нужно узнать для задачи «Сбор», если билет нет?'))
        self.assertIn('нет открытого',chat.intent('Уточнение — да'))
        self.assertIn('«паспорт»',chat.intent('В задаче «Сбор» билет да?'))
        self.assertIn('ответ «да»',chat.intent('Уточнение — да'))
        self.assertEqual(before,self.book.get(before.identity))
        self.assertEqual(self.api.missing('Сбор',{},costs={'запас':None})['worst'],2)
        r = self.api.missing('Сбор',{'паспорт':True},costs={'билет':None})
        self.assertEqual(r['status'],'indistinguishable')
        self.assertEqual(r['proposal']['channel'],'билет')
        self.assertEqual({e['result'] for e in r['examples']},{False,True})

    def test_clarification_expires(self):
        self.table()
        c = Conversation(self.folder)
        ask = 'Что нужно узнать для задачи «Сбор»?'
        c.intent(ask)
        self.assertIsNone(c.intent('Обсудим музыку?'))
        self.assertIn('нет открытого',c.intent('Уточнение — нет'))
        c.intent(ask)
        self.train.teach('Сбор',dict(билет=False,запас=True,паспорт=True),True,correct=True)
        self.assertIn('изменились',c.intent('Уточнение — нет'))
        c.intent(ask)
        self.assertIn('нет открытого',c.intent('Уточнение — да?'))

    def test_incomplete_table_and_conflict(self):
        self.train.teach('Код',dict(x=True,y=False),False)
        r = self.api.missing('Код',{'x':False})
        self.assertEqual(r['status'],'missing_example')
        self.assertIsNone(r['answer'])
        self.assertEqual(self.api.missing('Код',{})['status'],'ask')
        self.train.teach('Код',dict(x=True,y=False),True)
        self.assertEqual(self.api.missing('Код',{})['status'],'conflict')
        self.assertEqual(self.api.missing('Новая',{})['status'],'unknown')

    @staticmethod
    def goal(q):
        s = q['схема']
        return (s.count('юг')-s.count('север'))%4==0

    def begin(self):
        for s in ('юг','север','центр','(юг плюс север)'):
            q = dict(схема=s)
            self.train.teach('Путь',q,self.goal(q))

    def test_context_from_learned_rule(self):
        self.begin()
        self.assertEqual(self.api.contrast('Путь','юг','север')['status'],'unverified')
        r = Intelligence.expand_reasoning(self.folder,'Путь',self.goal,source='учитель',limit=96)
        self.assertEqual(r['stop'],'verified')
        c = Intelligence.information(self.folder).contrast('Путь','юг','север')
        self.assertEqual(c['before'],[False,False])
        self.assertEqual({x['expected'] for x in c['tests']},{True,False})
        for row in c['tests']:
            self.assertIs(self.goal({'схема':row['expression']}),row['expected'])
        text = Conversation(self.folder).intent('Как различить «юг» и «север» в задаче «Путь»?')
        self.assertIn(c['context'],text)
        self.assertEqual(self.api.contrast('Путь','юг','юг')['status'],'same_state')
        self.assertEqual(self.api.contrast('Путь','юг','вверх')['status'],'unknown_part')
        self.train.recheck('Путь')
        self.assertEqual(self.api.contrast('Путь','юг','север')['status'],'unverified')

    def test_acquisition_is_in_learning_loop_and_can_be_retracted(self):
        self.begin()
        def investigate(q):
            def read(req):
                self.assertEqual(req.steps,('второй','первый'))
                return reply(req,int(self.goal(q)))
            return Need(q,delayed(),S,read,3)
        result = Intelligence.expand_reasoning(self.folder,'Путь',investigate,source='стенд',limit=1)
        self.assertEqual(result['stop'],'budget')
        identity = result['log'][0]['acquisition']['episode']
        item = self.book.get(digest(task('Путь')))
        self.assertEqual(item.active('analog_fact')[-1].data['acquisition'],identity)
        self.assertEqual(self.book.get(identity).origin['parent'],item.identity)
        self.assertTrue(self.api.withdraw(identity,'общая ошибка'))
        after = self.book.get(item.identity)
        self.assertEqual(after.active('analog_fact'),item.active('analog_fact')[:-1])
        self.assertEqual(after.events[:-1],item.events)

    def test_cannot_teach_from_different_or_unmeasured_input(self):
        self.begin()
        for observe,stop in [(lambda q:Need({},delayed(),S,self.fail,3),'changed'),
                             (lambda q:Need(q,delayed(),S,self.fail,2),'budget'),
                             (lambda q:Need(q,delayed(),S,self.fail,3,('окно',)),'indistinguishable'),
                             (lambda q:Need(q,Model('y',(True,),()),S,self.fail,0),'unmeasured')]:
            result = Intelligence.expand_reasoning(self.folder,'Путь',observe,limit=1,source='test')
            self.assertEqual(result['stop'],stop)
            self.assertEqual(len(self.book.get(digest(task('Путь'))).active('analog_fact')),4)
