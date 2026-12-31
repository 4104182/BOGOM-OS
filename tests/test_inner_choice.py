# SPDX-License-Identifier: AGPL-3.0-only
"""Что меняет выбор первого действия при одинаковых наблюдениях."""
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
from inner_goals import Reference
from inner_memory import Trace
from inner_schedule import compare
from semantic_dialogue import Conversation

S = Scope('плата','рама','стол','схема','шкала','старт','такт')
B = replace(S,body='Б')
PAIRS = tuple(map(tuple,('аа','аб','ба','вб')))


def board(pair=(),mark=1):
    def read(q):
        frames = [dict(x=0)]
        for i in range(len(q.ticks)):
            on = i>0 and q.ticks[i-1:i+1]==pair
            frames.append(dict(x=mark if on else frames[-1]['x']))
        return Trace(q.ticket,q.scope,q.root,q.ticks,tuple(frames),True,True,True,True)
    return read



class Explanation(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.api = Intelligence.inner_world(self.root)
        self.pair = [self.learn('Банк '+''.join(p),B,board(p),1) for p in PAIRS]
        self.sym = self.pair[1:3]
        self.ep = self.learn('Щит',S,board(),0)

    def learn(self,title,scope,rig,depth):
        return self.api.learn(title,scope,tuple('абв'),rig,roots=('срез','проекция'),
                              depth=depth,budget=4096)['episode']

    def order(self,ep,letters):
        for a in letters:
            d = self.api.practice(ep,S,board(),required=(a,),budget=4)
            self.assertEqual(d['status'],'checked')
            ep = d['episode']
        return ep

    def explain(self,episode=None,**kw):
        return self.api.explain_session(episode or self.ep,S,**kw)['explanation']

    def test_equal_records_different_order(self):
        other = self.learn('Второй',S,board(),0)
        x,y = self.order(self.ep,'аб'),self.order(other,'ба')
        self.assertEqual(self.api._load(x,S)[2],self.api._load(y,S)[2])
        a,b = (self.explain(ep,examples=self.sym,budget=6) for ep in (x,y))
        self.assertEqual((a['topic'],b['topic']),('б','а'))
        self.assertTrue(a['order_sensitive'])
        self.assertFalse(a['price_sensitive'])
        self.assertEqual(a['neutral'],b['neutral'])
        self.assertEqual(a['equal_length'],{'а':4,'б':4})
        x,y = self.order(x,'в'),self.order(y,'в')
        a,b = (self.explain(ep,examples=self.sym,budget=6) for ep in (x,y))
        self.assertEqual(a,b)
        self.assertIsNone(a['interest'])

    def test_tied_by_name_with_same_value(self):
        info = self.explain(examples=self.sym,budget=6)
        self.assertEqual(info['actual']['starts'],['а','б'])
        self.assertEqual((info['topic'],info['relabelled']),('а','б'))
        self.assertTrue(info['name_sensitive'])
        self.assertEqual(info['without_topic']['resolved'],info['actual']['resolved'])
        self.assertFalse(info['order_sensitive'] or info['observed'] or info['executable'])

    def test_removed_alternative(self):
        info = self.explain(examples=self.sym,budget=6,programs=[tuple('ба')])
        self.assertEqual(info['actual']['starts'],['б'])
        self.assertFalse(info['name_sensitive'])
        self.assertEqual(info['without_topic']['status'],'no_separator')
        self.assertEqual(info['equal_length'],{'б':4})
        self.assertIsNone(info['interest'])

    def test_cost_can_beat_higher_gain(self):
        ep = self.order(self.ep,'б')
        e = self.explain(ep,budget=6,switch_cost=1)
        self.assertTrue(e['order_sensitive'] and e['price_sensitive'])
        self.assertEqual(e['topic'],'б')
        self.assertEqual(e['free']['first'],'в')
        self.assertEqual(e['without_topic']['status'],'budget')
        self.assertEqual(e['equal_length'],{'а':3,'б':2,'в':5})

    def test_best_plan_differs_from_single(self):
        e = self.explain(budget=12,switch_cost=4)
        self.assertEqual((e['actual']['resolved'],e['without_topic']['resolved']),(7,5))
        self.assertEqual((e['topic'],e['free']['first']),('а','в'))
        self.assertTrue(e['price_sensitive'])
        self.assertFalse(e['order_sensitive'] or e['name_sensitive'])

    def test_plan_and_journal_are_unchanged(self):
        before = self.api.memory.get(self.ep)
        p = self.api.plan_session(self.ep,S)
        result = self.api.explain_session(self.ep,S)
        info = result.pop('explanation')
        self.assertEqual(p,result)
        self.assertEqual(before,self.api.memory.get(self.ep))
        restored = Intelligence.inner_world(self.root)
        self.assertEqual(info,restored.explain_session(self.ep,S)['explanation'])
        self.assertEqual(sorted(info['actual']['starts']),['а','б','в'])

    def test_do_not_infer_from_changed_or_withdrawn_basis(self):
        self.assertEqual(self.api.explain_session(self.ep,B)['status'],'changed')
        self.api.withdraw(self.sym[0],'ошибка')
        self.assertEqual(self.api.explain_session(self.ep,S,examples=self.sym)['status'],
                         'example_unavailable')
        self.api.defer_task(self.ep,S,dict(x=1))
        self.assertEqual(self.api.explain_session(self.ep,S)['status'],'task_pending')
        self.api.withdraw(self.ep,'отзыв текущего')
        self.assertEqual(self.api.explain_session(self.ep,S)['status'],'withdrawn')

    def test_dialogue_requires_no_probe(self):
        c = Conversation(self.root)
        before = self.api.memory.get(self.ep)
        answer = c.intent('Почему выбрал эту тему в модели «Щит», бюджет 12, смена 4?')
        self.assertIn('минимум 7',answer)
        self.assertIn('При бесплатной смене',answer)
        self.assertIn('нельзя установить устойчивый интерес',answer)
        self.assertEqual(before,self.api.memory.get(self.ep))

    def test_all_orders_with_equal_cost_are_visible(self):
        a,b = ('а',),('б',)
        target = ('ц','ц')
        rows = {str(i):{a:i//2,b:i%2,target:int(i in (1,2))} for i in range(4)}
        for prior,expected in [(None,['а','б']),('а',['а']),('б',['б']),('в',['а','б'])]:
            p = compare(rows,[target],[a,b],prior,16,1)
            self.assertEqual(p['starts'],expected)
