# SPDX-License-Identifier: AGPL-3.0-only
"""Аналогии на новых примерах и переход от двух прежних опытов к новой задаче."""
from contextlib import closing
from itertools import permutations, product
from pathlib import Path
import sqlite3
import sys
import tempfile
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/path) for path in (
    'BOGOM-CORE/v2','BOGOM-INTELLIGENCE','BOGOM-INTELLIGENCE/gpu/text3d','BOGOM-MOTION')]
from test_affordances import box, frame
from analogy_memory import task
from analogy_rules import Rule, learn, reason
from intelligence import Intelligence
from semantic_dialogue import Conversation
from semantic_memory import Meanings, digest, encode
import semantic_grounding as ground


SUM = {(2,3,5):True,(2,3,4):False,(4,2,6):True,(4,2,5):False}
TRAIN = {(6,1,1):True,(2,3,1):False}
YES = dict(бюджет=9, вода=4, свет=4)


class Relations(TestCase):
    def test_alignment_preserves_all_examples(self):
        old = learn('numbers',3,SUM)
        self.assertEqual(old,(Rule('ge',(-1,-1,1)),))
        result = reason('numbers',3,TRAIN,[old],(9,4,4))
        self.assertTrue(result['prediction'])
        self.assertIsNone(result['local'])
        self.assertIsNone(reason('numbers',3,TRAIN,[old],(9,4,4),fixed=True)['prediction'])
        self.assertEqual(reason('numbers',3,TRAIN,[old,old],(9,4,4))['prediction'],True)
        self.assertEqual(reason('numbers',3,TRAIN,[],(9,4,4))['status'],'no_source')
        self.assertEqual(reason('numbers',3,{(2,2,8):True},[old],(3,3,11))['status'],'need_contrast')

    def test_boolean_role_order_and_unseen_cases(self):
        inputs = list(product((False,True),repeat=3))
        facts = {(a,b,c): (a and not b) or c for a,b,c in inputs}
        old = learn('bits',3,facts)
        self.assertFalse(learn('bits',3,dict(list(facts.items())[:-1])))
        for order in permutations(range(3)):
            truth = {tuple(x[i] for i in order):v for x,v in facts.items()}
            seen = {inputs[0]:False,inputs[-1]:True}
            while True:
                result = reason('bits',3,seen,[old])
                if result['status']=='mapped':
                    break
                x = result['question']
                self.assertNotIn(x,seen)
                self.assertEqual({r.apply(x) for r in result['matches']},{True,False})
                seen[x] = truth[x]
            for x in inputs:
                self.assertEqual(reason('bits',3,seen,[old],x)['prediction'],truth[x])

    def test_conflicting_analogies_ask_before_prediction(self):
        yes = (True,True)
        no = (False,False)
        both = (Rule('table',(False,False,False,True)),)
        either = (Rule('table',(False,True,True,True)),)
        seen = {yes:True,no:False}
        report = reason('bits',2,seen,[both]*12+[either],(True,False))
        self.assertIsNone(report['prediction'])
        self.assertEqual(len(report['matches']),2)
        self.assertIn(report['question'],((True,False),(False,True)))
        seen[report['question']] = True
        self.assertEqual(reason('bits',2,seen,[both])['status'],'rejected')
        self.assertEqual(reason('bits',2,seen,[both,either])['status'],'mapped')

    def test_transferred_grouping_uses_every_field_once(self):
        source = (Rule('ge',(1,-1)),)
        data = {(8,1,2,3):True,(4,2,2,2):False}
        result = reason('numbers',4,data,[source],(8,3,2,2))
        self.assertTrue(result['prediction'])
        for rule,origins in result['matches'].items():
            for groups in origins[0]:
                self.assertEqual(sorted(i for g in groups for i in g),list(range(4)))
                for x in data:
                    self.assertEqual(rule.apply(x),source[0].apply([sum(x[i] for i in g) for g in groups]))

    def test_local_inconsistency_is_not_a_proof(self):
        result = reason('numbers',2,{(1,2):True,(2,4):False},[],(3,4))
        self.assertEqual(result['status'],'inconsistent')
        self.assertIsNone(result['prediction'])


class Profile(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.chat = Conversation(self.folder)
        self.memory = Meanings(self.folder)
        self.api = Intelligence.analogies(self.folder)

    def transfer(self):
        for x,y in SUM.items():
            self.api.teach('Сборка',dict(zip('abc',x)),y)
        for x,y in TRAIN.items():
            self.api.teach('Платёж',dict(zip(('бюджет','вода','свет'),x)),y)
        return self.api.predict('платеж',YES)

    def item(self,name):
        return self.memory.get(digest(task(name)))

    def display(self,name,parts):
        image = ground.visual(encode(dict(seed=0,parts=parts)))
        i = self.memory.remember(dict(kind='display',attempt=name,geometry=image['geometry']),name,visual=image)
        self.chat.study(i)
        return i

    def test_forecast_before_feedback_after_restart(self):
        result = self.transfer()
        self.assertTrue(result['prediction'])
        self.assertFalse(result['executable'])
        self.assertIsNone(result['local'])
        other = Intelligence.analogies(self.folder/'guest')
        self.assertEqual(other.predict('Платёж',YES)['status'],'unknown')
        self.assertFalse((self.folder/'guest').exists())
        resumed = Intelligence.analogies(self.folder)
        self.assertEqual(resumed.predict('Платеж',YES),result)
        item = self.item('Платёж')
        self.assertEqual(len(item.active('analog_fact')),2)
        guess, = item.active('analog_guess')
        self.assertEqual(guess.data,result)
        self.assertEqual(resumed.teach('Платёж',YES,True),'confirmed')
        fact = self.item('Платёж').active('analog_fact')[-1]
        self.assertLess(guess.number,fact.number)
        self.assertEqual(fact.data['forecast'],guess.number)
        self.assertEqual(resumed.predict('Платёж',YES)['status'],'observed')

    def test_counterexample_is_local_and_reversible(self):
        self.transfer()
        source = self.item('Сборка')
        self.assertEqual(self.api.teach('Платёж',YES,False),'refuted')
        self.assertEqual(self.api.predict('Платёж')['status'],'rejected')
        self.assertEqual(self.api.teach('Платёж',YES,True),'conflict')
        self.assertEqual(self.api.teach('Платёж',YES,True,correct=True),'corrected')
        self.assertEqual(self.api.predict('Платёж')['status'],'ambiguous')
        self.assertEqual(self.item('Сборка'),source)
        log = self.item('Платёж')
        self.assertEqual(log.events[-1].replaces,log.events[-2].number)
        self.assertFalse(log.events[-2].data['outcome'])
        self.assertTrue(log.events[-1].data['outcome'])

    def test_source_changed_does_not_confirm_old_guess(self):
        self.transfer()
        saved = self.item('Платёж')
        self.api.teach('Сборка',dict(a=2,b=3,c=5),False,correct=True)
        self.assertEqual(self.item('Платёж'),saved)
        self.assertEqual(self.api.predict('Платёж')['status'],'no_source')
        self.assertEqual(Intelligence.analogies(self.folder).teach('Платёж',YES,True),'outdated')

    def test_check_new_boundary_even_when_old_equality_was_known(self):
        self.transfer()
        before = self.item('Сборка')
        tie = dict(бюджет=8, вода=4, свет=4)
        report = self.api.predict('Платёж',tie)
        self.assertIsNone(report['prediction'])
        self.assertEqual(report['status'],'ambiguous')
        q = report['question']
        self.assertEqual(q['бюджет'],q['вода']+q['свет'])
        self.api.teach('Платёж',q,False)
        changed = self.api.predict('Платёж',tie)
        self.assertIs(changed['prediction'],False)
        self.assertTrue(changed['rules'][0]['origins'][0]['alternate'])
        self.assertIn('при равенстве ответ другой',self.chat.intent('Какая аналогия у задачи «Платеж»?'))
        self.assertEqual(self.item('Сборка'),before)
        self.api.teach('Платёж',q,True,correct=True)
        self.assertIs(self.api.predict('Платёж',tie)['prediction'],True)
        self.assertEqual(self.item('Сборка'),before)

    def test_bad_values_and_duplicate_fields(self):
        for values in [dict(a=True,b=1),dict(a=1),{'ёж':1,'еж':2},dict(a=1.2,b=2),dict(a=0,b=10**11)]:
            with self.assertRaises(ValueError):
                self.api.teach('тест',values,True)
        self.assertIsNone(self.item('тест'))
        self.api.teach('тест',dict(a=1,b=2),True)
        self.assertEqual(self.api.teach('тест',dict(b=2,a=1),True),'repeat')
        with self.assertRaises(ValueError):
            self.api.predict('тест',dict(a=True,b=True))
        before = self.item('тест')
        e = before.active('analog_fact')[0]
        with self.assertRaises(ValueError):
            self.memory.add(before.identity,'analog_fact',dict(e.data,inputs=[1,3]),replaces=e.number)
        self.assertEqual(before,self.item('тест'))

    def test_damaged_source_blocks_transfer(self):
        self.transfer()
        i = self.item('Сборка').identity
        with closing(sqlite3.connect(self.memory.path)) as db,db:
            db.execute("UPDATE meanings SET payload='{}' WHERE episode=? AND kind='analog_fact'",(i,))
        with self.assertRaises(ValueError):
            self.api.predict('Платёж',YES)

    def test_questions_quotes_and_ordinary_dialogue(self):
        self.assertIsNone(self.chat.intent('Чем похожи эти две песни?'))
        self.assertIsNone(self.chat.intent('«В задаче «Срок» путь 20, запас 50 — да»'))
        self.chat.intent('В задаче «Срок» путь 20, запас 50 — да?')
        self.chat.intent('В задаче «Срок» путь 20, путь 50 — да')
        self.assertIsNone(self.item('Срок'))
        self.chat.intent('Пример «Срок»: путь=20, запас=50 — да')
        self.assertIn('другой ответ',self.chat.intent('В задаче «Срок» путь 20, запас 50 — нет'))
        self.assertIn('Исправил',self.chat.intent('Исправь пример «Срок» путь 20, запас 50 — нет'))
        self.assertIn('«нет»',self.chat.intent('В задаче «Срок» запас 50, путь 20?'))

    def test_geometry_to_two_durations_in_dialogue(self):
        ids = [self.display(str(a),[box(0,0,0,a,1,a)]) for a in (.15,.3,.6)]
        ask = self.chat.intent
        ask('В задаче «Поездка» дорога 20, встреча 10, запас 60 — да')
        found = ask('В задаче «Поездка» дорога 50, встреча 20, запас 60 — нет')
        self.assertIn('деталь ↔ встреча + дорога',found)
        answer = ask('В задаче «Поездка» дорога 40, встреча 10, запас 60?')
        self.assertIn('предполагаю «да»',answer)
        answer = ask('В задаче «Поездка» дорога 40, встреча 20, запас 60?')
        self.assertIn('отложу',answer)
        report = self.api.predict('Поездка')
        self.assertEqual([e[0] for e in report['sources'][0]['evidence']],ids)
        q = report['question']
        self.assertEqual(q['запас'],q['встреча']+q['дорога'])
        self.api.teach('Поездка',q,False)
        self.assertIn('предполагаю «нет»',ask('В задаче «Поездка» дорога 40, встреча 20, запас 60?'))

    def test_passage_to_logical_task_without_role_identity(self):
        i = self.display('лабиринт',frame()+[box(x,y,0,.001,.04,.6) for x,y in ((.01,0),(.02,.2))])
        old = self.memory.get(i)
        self.chat.intent('Пример «Вход»: ключ да, пароль да — да')
        self.chat.intent('Пример «Вход»: ключ нет, пароль нет — нет')
        answer = self.chat.intent('В задаче «Вход» ключ да, пароль нет?')
        self.assertIn('предполагаю «нет»',answer)
        self.assertIn('нужны все условия',answer)
        self.assertIn('Однозначно сопоставить все роли пока нельзя',answer)
        self.assertEqual(self.memory.get(i),old)
        self.assertIn('ошибочным',self.chat.intent('Пример «Вход»: ключ да, пароль нет — да'))
        self.assertEqual(self.api.predict('Вход')['status'],'rejected')

    def test_identical_histories_do_not_authorize_an_action(self):
        for a,b in product((False,True),repeat=2):
            self.api.teach('Резервирование',dict(a=a,b=b),a and b)
        inputs = dict(p=True,q=False)
        old = self.item('Резервирование')
        for name in ('серия 1','серия 2'):
            for v in (False,True):
                self.api.teach(name,dict(p=v,q=v),v)
            report = self.api.predict(name,inputs)
            self.assertEqual(report['status'],'hypothesis')
            self.assertIs(report['prediction'],False)
            self.assertFalse(report['executable'])
        self.assertEqual(self.api.teach('серия 1',inputs,False),'confirmed')
        self.assertEqual(self.api.teach('серия 2',inputs,True),'refuted')
        self.assertIs(self.api.predict('серия 1',inputs)['prediction'],False)
        self.assertIs(self.api.predict('серия 2',inputs)['prediction'],True)
        self.assertEqual(self.item('Резервирование'),old)

    def test_equal_slack_probe_and_possible_thresholds(self):
        report = self.transfer()
        self.assertFalse(report['margin']['stable'])
        self.assertEqual(report['margin'],dict(value=1,low=-1,high=4,stable=False))
        q = report['question']
        self.assertNotEqual(q,YES)
        self.assertEqual(q['бюджет']-q['вода']-q['свет'],1)
        self.assertIn('другой запас',self.chat.intent('В задаче «Платёж» бюджет 9, вода 4, свет 4?'))
        self.api.teach('Платёж',q,True)
        checked = self.api.predict('Платёж',YES)
        self.assertTrue(checked['margin']['stable'])
        self.assertEqual(checked['margin']['high'],1)
        self.api.teach('Платёж',q,False,correct=True)
        self.assertEqual(self.api.predict('Платёж',YES)['status'],'rejected')
        self.assertIsNone(self.api.predict('Платёж',YES)['prediction'])
