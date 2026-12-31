# SPDX-License-Identifier: AGPL-3.0-only
"""Переоценка задачи без выдачи новых наблюдений."""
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
from inner_goals import Reference
from semantic_dialogue import Conversation

S = Scope('плата','рама','стол','схема','шкала','старт','такт')



KEYS = tuple('абв')
SWITCH = 'режим'
RATES = [(0,0),(1,0),(2,1)]


def read(q):
    mode = False
    frames = [dict(mode=False,item=0)]
    for a in q.ticks:
        if a==SWITCH:
            mode = not mode
        key = ('ба' if mode else 'аб').find(a)
        frames.append(dict(mode=mode,item=key+1))
    return Trace(q.ticket,q.scope,q.root,q.ticks,tuple(frames),True,True,True,True)


def check(q):
    states = []
    for end in range(len(q.ticks)+1):
        m = bool(q.ticks[:end].count(SWITCH)%2)
        button = q.ticks[end-1] if end else None
        number = ({'а':2,'б':1} if m else {'а':1,'б':2}).get(button,0)
        states.append(dict(mode=m,item=number))
    return Trace(q.ticket,q.scope,q.root,q.ticks,tuple(states),True,True,True,True)


class NewValues(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = TemporaryDirectory()
        a = Intelligence.inner_world(Path(cls.base.name))
        r = a.learn('Выдача',S,KEYS+(SWITCH,),read,roots=('срез','проекция'),depth=1,budget=4096)
        cls.seed = r['episode']

    @classmethod
    def tearDownClass(cls):
        cls.base.cleanup()

    def setUp(self):
        from shutil import copytree
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/'профиль'
        copytree(self.base.name,self.root)
        self.api = Intelligence.inner_world(self.root)
        self.ref = Reference('контроль',check,True,True,True)

    def verify(self,ref=True,**kw):
        d = self.api.solve_task(self.seed,S,dict(item=1),read,limit=2,
                                reference=self.ref if ref else None,skills=[],**kw)
        self.assertEqual(d['status'],'verified_on_copy')
        return d['episode']

    def test_only_value_changes(self):
        p = self.api.revalue_skill(self.verify(),S,RATES)
        self.assertEqual(p['verdict'],'choose')
        self.assertEqual(p['choices'][0]['actions'],['б'])
        self.assertEqual(p['keep_goal'][0]['actions'],['а'])
        self.assertFalse(p['repeat_optimal'] or p['goal_optimal'])
        self.assertFalse(p['observed'] or p['localised'] or p['executable'])

    def test_only_route_changes(self):
        d = self.api.revalue_skill(self.verify(),S,[(0,0),(1,2),(2,1)],after=[SWITCH])
        self.assertEqual(d['choices'],d['keep_goal'])
        self.assertEqual(d['repeat']['outcome'],2)
        self.assertTrue(d['goal_optimal'])
        self.assertFalse(d['same_action_new_outcome'] or d['repeat_optimal'])

    def test_both_changes_can_restore_same_button(self):
        d = self.api.revalue_skill(self.verify(),S,RATES,after=[SWITCH])
        self.assertEqual(d['choices'],[d['repeat']])
        self.assertTrue(d['same_action_new_outcome'])
        self.assertFalse(d['goal_optimal'])
        self.assertEqual(d['original']['outcome'],1)
        self.assertEqual(d['choices'][0]['outcome'],2)

    def test_equal_best_stop_and_already_obtained(self):
        e = self.verify()
        d = self.api.revalue_skill(e,S,[(0,0),(1,1),(2,1)],limit=3)
        self.assertEqual(d['verdict'],'tie')
        self.assertEqual(sorted(p['actions'] for p in d['choices']),[['а'],['б']])
        self.assertEqual(d['evaluated'],84)
        d = self.api.revalue_skill(e,S,RATES,after=['б'])
        self.assertEqual((d['verdict'],d['best_value']),('stop',1))
        d = self.api.revalue_skill(e,S,[(0,0),(1,-1),(2,0)])
        self.assertEqual((d['verdict'],d['choices']),('stop',[]))

    def test_unknown_is_not_free(self):
        d = self.api.revalue_skill(self.verify(),S,[(1,2)])
        self.assertEqual((d['status'],d['missing']),('missing_values',[0,2]))
        self.assertNotIn('choices',d)

    def test_longer_new_path_and_old_horizon(self):
        # Второй результат требует сначала перевести механизм в другое положение.
        def delayed(q):
            trace = check(q)
            rows = tuple(dict(m,item=0) if not m['mode'] and m['item']==2 else m
                         for m in trace.frames)
            return replace(trace,frames=rows)
        def separate(q):
            trace = read(q)
            rows = tuple(dict(m,item=0) if not m['mode'] and m['item']==2 else m
                         for m in trace.frames)
            return replace(trace,frames=rows)
        api = self.api
        seed = api.learn('Рычаг',S,KEYS+(SWITCH,),delayed,roots=('срез','проекция'),
                         depth=1,budget=4096)['episode']
        ref = Reference('контроль',separate,True,True,True)
        e = api.solve_task(seed,S,dict(item=1),delayed,reference=ref,skills=[],limit=2)['episode']
        self.assertEqual(api.revalue_skill(e,S,RATES)['verdict'],'stop')
        d = api.revalue_skill(e,S,RATES,limit=2)
        self.assertEqual([x['actions'] for x in d['choices']],[[SWITCH,'а']])
        f = api.solve_task(e,S,dict(item=2),delayed,reference=ref,skills=[],limit=2)['episode']
        self.assertEqual(api.revalue_skill(f,S,RATES)['status'],'short_horizon')
        self.assertTrue(api.revalue_skill(f,S,RATES,limit=2)['repeat_optimal'])

    def test_conflicting_or_wrong_types(self):
        e = self.verify()
        for v in ([],[(1,True)],[(1,0),(1,1)],[(True,1)],[(2,0.1)],[(2,10**9+1)],['12']):
            with self.assertRaises(ValueError):
                self.api.revalue_skill(e,S,v)
        for opts in (dict(limit=0),dict(limit=5),dict(limit=True),dict(after=['чужое'])):
            with self.assertRaises(ValueError):
                self.api.revalue_skill(e,S,RATES,**opts)

    def test_verified_task_required(self):
        self.assertEqual(self.api.revalue_skill(self.seed,S,RATES)['status'],'unverified_task')
        self.assertEqual(self.api.revalue_skill(self.verify(False),S,RATES)['status'],'unverified_task')

    def test_constraints_not_removed(self):
        e = self.verify(preserve={'mode':False})
        self.assertEqual(self.api.revalue_skill(e,S,RATES)['status'],'different_task')

    def test_scope_and_withdrawal(self):
        e = self.verify()
        self.assertEqual(self.api.revalue_skill(e,replace(S,window='позже'),RATES)['status'],'changed')
        self.api.withdraw_skill(e,'причина')
        self.assertEqual(self.api.revalue_skill(e,S,RATES)['status'],'basis_changed')

    def test_priority_and_supersession(self):
        e = self.verify()
        self.assertEqual(self.api.revalue_skill(self.seed,S,RATES)['status'],'superseded')
        self.api.defer_task(e,S,dict(item=9))
        self.assertEqual(self.api.revalue_skill(e,S,RATES)['status'],'task_pending')
        self.api.withdraw(e,'отзыв')
        self.assertEqual(self.api.revalue_skill(e,S,RATES)['status'],'withdrawn')

    def test_dialogue_and_restart(self):
        e = self.verify()
        before = self.api.memory.get(e)
        c = Conversation(self.root)
        q = 'Как изменится выбор в модели «Выдача»'
        prices = ', если оценки 0 = 0, 1 = 0, 2 = 1?'
        self.assertIn('«б» даёт 2',c.intent(q+prices))
        self.assertIn('другой результат',c.intent(q+' после «режим»'+prices))
        self.assertIn('не выигрывает',c.intent(q+prices.replace('2 = 1','2 = 0')))
        self.assertIn('одинаковая оценка',c.intent(q+prices.replace('1 = 0','1 = 1')))
        self.assertIn('один раз',c.intent(q+prices.replace('2 = 1','1 = 1')))
        self.assertIn('Не хватает оценок',c.intent(q+', если оценки 1 = 1?'))
        self.assertIn('известное действие',c.intent(q+' после «чужой»'+prices))
        reopened = Intelligence.inner_world(self.root)
        self.assertEqual(reopened.memory.get(e),before)
        self.assertEqual(reopened.skill(e)['status'],'available')
