# SPDX-License-Identifier: AGPL-3.0-only
"""Цена одного повтора в модели мира и границы её интерпретации."""
from dataclasses import replace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/path) for path in (
    'BOGOM-CORE/v2','BOGOM-INTELLIGENCE','BOGOM-INTELLIGENCE/gpu/text3d','BOGOM-MOTION')]

from intelligence import Intelligence
from information_memory import Scope
from inner_memory import Trace
from inner_schedule import price_profile
from semantic_dialogue import Conversation

S = Scope('плата','рама','стол','схема','шкала','старт','такт')


def panel(pair=None):
    def read(q):
        frames = [dict(x=0)]
        for i in range(len(q.ticks)):
            found = i>0 and q.ticks[i-1:i+1]==pair
            frames.append(dict(x=1 if found else frames[-1]['x']))
        return Trace(q.ticket,q.scope,q.root,q.ticks,tuple(frames),True,True,True,True)
    return read


def offer(word,gain):
    return dict(word=list(word),frames=2*(len(word)+1),resolved=gain)


class Tariff(TestCase):
    def test_shorter_repeat_can_outlive_longer_one(self):
        menu = [offer('баа',5),offer('бб',4),offer('аб',4)]
        p = price_profile(menu,'б',10,3,3)
        self.assertEqual(p['baseline']['word'],list('баа'))
        self.assertEqual(p['choice']['word'],list('бб'))
        self.assertEqual((p['threshold'],p['reason']),(4,'price'))
        self.assertEqual(price_profile(menu,'б',10,3,4)['choice']['word'],list('аб'))

    def test_more_gain_until_unaffordable(self):
        menu = [offer('аб',3),offer('баа',4)]
        p = price_profile(menu,'б',10,0,2)
        self.assertEqual((p['threshold'],p['reason']),(3,'budget'))
        self.assertEqual(p['choice']['word'],list('баа'))
        self.assertEqual(price_profile(menu,'б',10,0,3)['choice']['word'],list('аб'))

    def test_choice_already_changed(self):
        p = price_profile([offer('аб',5),offer('ба',4)],'б',10,2,0)
        self.assertEqual((p['threshold'],p['reason']),(0,'already_changed'))

    def test_other_topic_ties_use_names(self):
        menu = [offer('вб',2),offer('ба',2),offer('аб',2)]
        p = price_profile(menu,'в',12,0,1)
        self.assertEqual(p['baseline']['word'],list('вб'))
        self.assertEqual(p['choice']['word'],list('аб'))


class NextLesson(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.api = Intelligence.inner_world(self.folder)
        def learn(title,scope,pair=None):
            d = self.api.learn(title,scope,tuple('абв'),panel(pair),roots=('вид','след'),
                               depth=int(pair is not None),budget=4096)
            self.assertEqual(d['status'],'model')
            return d['episode']
        self.bank = [learn(w,replace(S,body='Б'),tuple(w)) for w in ('аб','ба')]
        self.first = learn('Кнопки',S)
        self.assertEqual(self.api.price_choice(self.first,S)['status'],'no_previous')
        self.ep = self.api.practice(self.first,S,panel(),required=('б',),budget=4)['episode']

    def test_equal_utility_against_one_step_plan(self):
        for fee in (0,1,2):
            p = self.api.plan_session(self.ep,S,budget=10,switch_cost=fee,steps=1)
            for extra in (fee,fee+1):
                d = self.api.price_choice(self.ep,S,budget=10,switch_cost=fee,repeat_cost=extra)
                self.assertEqual(d['status'],'priced')
                self.assertEqual(d['baseline']['word'],p['selected'][0])
                self.assertEqual(d['choice']['word'][0],'б' if fee==extra else 'а')
                self.assertEqual(d['threshold'],fee+1)
                self.assertEqual(d['previous_source'],'required')
                self.assertIsNone(d['interest'])
                self.assertFalse(d['observed'] or d['executable'])

    def test_budget_is_not_a_change_of_topic(self):
        d = self.api.price_choice(self.ep,S,budget=6,switch_cost=1,repeat_cost=1)
        self.assertEqual((d['reason'],d['stop']),('switch_budget',1))
        self.assertIsNone(d['threshold'])
        self.assertIsNone(d['choice'])
        self.assertEqual(self.api.price_choice(self.ep,S,budget=5)['status'],'budget')

    def test_missing_topic_is_not_a_preference(self):
        for word,reason in [('аб','no_repeat'),('ба','no_switch')]:
            d = self.api.price_choice(self.ep,S,programs=[tuple(word)])
            self.assertEqual(d['reason'],reason)
            self.assertIsNone(d['threshold'])
            self.assertEqual(d['menu_source'],'restricted')

    def test_invalid_tariffs(self):
        for option in ('budget','repeat_cost','switch_cost'):
            for value in (True,-1,0.5,8193):
                with self.assertRaises(ValueError):
                    self.api.price_choice(self.ep,S,**{option:value})

    def test_scope_and_basis(self):
        self.assertEqual(self.api.price_choice(self.first,S)['status'],'superseded')
        self.assertEqual(self.api.price_choice(self.ep,replace(S,body='В'))['status'],'changed')
        self.api.withdraw(self.bank[0],'отзыв архива')
        self.assertEqual(self.api.price_choice(self.ep,S,examples=self.bank)['status'],'example_unavailable')
        self.api.defer_task(self.ep,S,dict(x=1))
        self.assertEqual(self.api.price_choice(self.ep,S)['status'],'task_pending')
        self.api.withdraw(self.ep,'отзыв текущей версии')
        self.assertEqual(self.api.price_choice(self.ep,S)['status'],'withdrawn')

    def test_dialogue_and_restart_leave_experience_unchanged(self):
        c = Conversation(self.folder)
        before = self.api.memory.get(self.ep)
        p = self.api.price_choice(self.ep,S)
        q = 'При какой доплате сменишь тему в модели «Кнопки», бюджет 10, смена 2?'
        answer = c.intent(q)
        self.assertIn('от 3 ед.',answer)
        self.assertIn('обязательным',answer)
        self.assertIn('остановиться',c.intent(q.replace('10','6')))
        self.assertEqual(before,self.api.memory.get(self.ep))
        restored = Intelligence.inner_world(self.folder)
        self.assertEqual(p,restored.price_choice(self.ep,S))
