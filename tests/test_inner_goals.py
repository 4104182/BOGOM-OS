# SPDX-License-Identifier: AGPL-3.0-only
"""Цели на виртуальных копиях. Истинное состояние знает только проверяющий."""
from dataclasses import replace
from pathlib import Path
import sys
import tempfile
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/path) for path in (
    'BOGOM-CORE/v2','BOGOM-INTELLIGENCE','BOGOM-INTELLIGENCE/gpu/text3d','BOGOM-MOTION')]

from intelligence import Intelligence
from semantic_dialogue import Conversation
from semantic_grounding import visual
from semantic_memory import encode
from information_memory import Scope
from inner_memory import Trace
from inner_goals import choose, branches, Reference

S = Scope('пульт','стенд','гнездо','схема','версия','старт','окно')
R, L = 'вправо','влево'
ROOTS = ('положение','копия')


def track(q,barrier=10):
    i = 0
    blocked = False
    frames = [dict(ряд=i)]
    for action in q.actions:
        i = max(int(blocked),min(i+(1 if action==R else -1),6))
        blocked |= i>=barrier
        frames.append(dict(ряд=i))
    return Trace(q.ticket,q.scope,q.root,q.actions,tuple(frames),
                 reset=True,linked=True,at_outcome=True,same_path=True)


def latch(q):
    return track(q,3)


def independent(q):
    total = 0
    frames = [dict(ряд=0)]
    for action in q.actions:
        if action==R and total<6:
            total += 1
        if action==L and total>0:
            total -= 1
        frames.append(dict(ряд=total))
    return Trace(q.ticket,q.scope,q.root,q.actions,tuple(frames),
                 reset=True,linked=True,at_outcome=True,same_path=True)


REF = Reference('сравнение',independent,independent=True,paired=True,current=True)


class Preparation(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.api = Intelligence.inner_world(self.folder)
        self.memory = self.api.memory

    def model(self,read=track):
        return self.api.learn('Ряд',S,(R,L),read,roots=ROOTS)['episode']


    def test_self_generated_target_and_no_observation(self):
        row = self.model()
        old = self.memory.get(row)
        d = self.api.choose_goal(row,S)
        self.assertEqual(self.memory.get(row),old)
        self.assertFalse(d['observed'] or d['executable'] or d['localised'])
        self.assertEqual(d['mode'],'prepare')
        self.assertEqual(d['baseline']['counts'],[2,3,4])
        self.assertEqual(d['chosen']['counts'],[3,5,7])
        self.assertEqual(d['chosen']['goal'],{'ряд':3})
        self.assertEqual(d['chosen']['actions'],[R]*3)
        self.assertEqual(d['chosen']['recovery'],[L]*3)
        self.assertEqual(d['changes']['gained'],[{'ряд':j} for j in (4,5,6)])
        self.assertEqual(d['changes']['later'],[{'ряд':0},{'ряд':1}])

    def test_protect_each_deadline_and_account_for_travel(self):
        row = self.model()
        free = self.api.choose_goal(row,S)['chosen']
        self.assertEqual(free['shared_clock'],[0,0,1])
        self.assertEqual(free['wins'],[3,3,3])
        self.assertEqual(free['losses'],[2,1,0])
        protected = self.api.choose_goal(row,S,keep_deadlines=True)['chosen']
        self.assertEqual(protected['counts'],[3,4,5])
        self.assertEqual(protected['losses'],[0,0,0])
        self.assertEqual(protected['shared_clock'],[1,3,4])
        with self.assertRaises(ValueError):
            self.api.choose_goal(row,S,keep_deadlines=1)
        refused = self.api.verify_goal(row,S,self.fail,request={'ряд':3},keep_deadlines=True)
        self.assertEqual(refused['reason'],'protected_deadline')
        self.assertEqual(refused['spent'],0)
        checked = self.api.verify_goal(row,S,track,keep_deadlines=True)
        self.assertEqual(protected,checked['proposal']['chosen'])

    def test_nothing_to_gain_when_there_is_no_separate_window(self):
        row = self.model()
        d = self.api.choose_goal(row,S,prepare=0)
        self.assertEqual(d['mode'],'stay')
        self.assertEqual(d['chosen']['shared_clock'],d['baseline']['counts'])
        chat = Conversation(self.folder)
        text = chat.intent('Какую цель ты выберешь в модели «Ряд» без потери сроков?')
        self.assertIn('3, 4, 5',text)
        self.assertIn('1, 3, 4',text)
        self.assertEqual(self.api.latest('Ряд')['episode'],row)

    def test_clock_price_and_preparation(self):
        row = self.model()
        for opts,want in ((dict(horizon=1),1),(dict(cost=3),0),(dict(cost=2),1),
                          (dict(recovery=0),0),(dict(prepare=0),0),(dict(after=(R,R)),1)):
            plan = self.api.choose_goal(row,S,**opts)
            self.assertEqual(plan['chosen']['actions'],[R]*want,opts)
            self.assertEqual(plan['mode'],'prepare' if want else 'stay')

    def test_human_request_supersedes_positioning(self):
        row = self.model()
        d = self.api.choose_goal(row,S,request={'ряд':2},cost=100)
        self.assertEqual(d['mode'],'request')
        self.assertEqual(d['chosen']['actions'],[R,R])
        stop = self.api.choose_goal(row,S,after=(R,R),request={'ряд':2})
        self.assertEqual(stop['chosen']['actions'],[])
        stop = self.api.verify_goal(row,S,self.fail,request={'ряд':5})
        self.assertEqual(stop['status'],'no_plan')
        stop = self.api.choose_goal(row,S,request={'ряд':2},recovery=1)
        self.assertEqual(stop['status'],'no_plan')

    def test_preserve_properties_during_every_transition(self):
        states = dict(actions=['go','back'],frames=[dict(x=i,held=i!=1) for i in range(3)],
                      edges=[{'go':(i+1)%3,'back':i} for i in range(3)])
        self.assertEqual(choose(states,request=dict(x=2))['status'],'proposed')
        d = choose(states,request=dict(x=2),preserve=dict(held=True))
        self.assertEqual(d['status'],'no_plan')
        self.assertEqual(choose(states,preserve=dict(held=False))['status'],'constraint_unmet')
        states['edges'][0]['back'] = 2
        d = choose(states,preserve=dict(held=True))
        self.assertEqual(d['baseline']['counts'],[2]*3)

    def test_hidden_states_are_not_extra_rewards_or_proof_of_return(self):
        hidden = dict(actions=['a','b'],frames=[{'x':0},{'x':0},{'x':1}],
                      edges=[dict(a=1,b=0),dict(a=2,b=1),dict(a=2,b=1)])
        d = choose(hidden)
        self.assertEqual(d['baseline']['counts'],[1]*3)
        self.assertEqual(d['excluded'],[1,2])
        self.assertEqual(d['mode'],'stay')
        hidden['edges'][1]['b'] = 0
        d = choose(hidden)
        self.assertEqual(d['baseline']['counts'],[1,2,2])
        self.assertEqual(d['chosen']['actions'],['a'])
        self.assertEqual(d['chosen']['recovery'],['b'])
        self.assertEqual(d['chosen']['goal'],d['baseline']['goal'])

    def test_invalid_budget_scope_and_request(self):
        row = self.model()
        for opts in (dict(prepare=True),dict(horizon=0),dict(after=(R,)*24),dict(cost=-1),
                     dict(preserve=dict(ряд=False)),dict(request=dict(место=1)),dict(request={})):
            with self.assertRaises(ValueError):
                self.api.choose_goal(row,S,**opts)
        for k in vars(S):
            self.assertEqual(self.api.verify_goal(row,replace(S,**{k:'новое'}),self.fail)['status'],'changed')
        for opts in (dict(budget=True),dict(attempts=0),dict(budget=8193)):
            with self.assertRaises(ValueError):
                self.api.verify_goal(row,S,self.fail,**opts)

    def test_intention_before_any_feedback_and_replay(self):
        row = self.model()
        forecast = self.api.choose_goal(row,S)
        calls = []
        def read(q):
            owner = self.memory.get(q.episode)
            plan, = owner.active('inner_intention')
            self.assertEqual(plan.data['proposal'],forecast)
            self.assertEqual(plan.data['proposal']['chosen']['actions'],[R]*3)
            self.assertIn(list(q.actions),plan.data['branches'])
            self.assertFalse(hasattr(q,'forecast'))
            calls.append(q)
            return track(q)
        d = self.api.verify_goal(row,S,read)
        self.assertEqual(d['proposal'],forecast)
        self.assertEqual(d['status'],'verified_on_copy')
        self.assertEqual(d['spent'],sum(len(q.actions)+1 for q in calls))
        self.assertEqual(d['spent'],96)
        self.assertEqual(len({q.ticket for q in calls}),len(calls))
        self.assertEqual(d['external'],'not_requested')
        self.assertFalse(d['localised'] or d['executable'])
        fresh = Intelligence.inner_world(self.folder)
        self.assertEqual(fresh.recall(d['episode'])['assessment']['proposal'],d['proposal'])
        self.assertEqual(fresh.choose_goal(row,S)['status'],'superseded')
        fresh.withdraw(row,'потерян исходный снимок')
        self.assertEqual(fresh.choose_goal(d['episode'],S)['status'],'withdrawn')

    def test_exact_budget_and_no_partial_confirmation(self):
        row = self.model()
        d = self.api.verify_goal(row,S,self.fail,budget=95)
        self.assertEqual((d['status'],d['needed'],d['spent']),('budget',96,0))
        d = self.api.verify_goal(row,S,self.fail,budget=143,reference=REF)
        self.assertEqual((d['status'],d['needed'],d['spent']),('budget',144,0))
        self.assertEqual(self.api.latest('Ряд')['episode'],row)
        d = self.api.verify_goal(row,S,track,budget=144,reference=REF)
        self.assertEqual((d['spent'],d['external']),(144,'matched'))
        self.assertFalse(d['localised'] or d['executable'])

    def test_new_goal_after_failed_return(self):
        row = self.model(latch)
        proposal = self.api.choose_goal(row,S)
        self.assertEqual(proposal['chosen']['goal'],dict(ряд=3))
        d = self.api.verify_goal(row,S,latch)
        self.assertEqual(d['status'],'verified_on_copy')
        old,new = d['attempts']
        self.assertEqual(old['differences'],[12])
        self.assertTrue(old['refuted'] and not old['observed'])
        self.assertTrue(new['observed'] and not new['refuted'])
        self.assertEqual(d['proposal']['chosen']['actions'],[R])
        self.assertEqual(d['proposal']['chosen']['counts'],[3]*3)
        self.assertEqual(self.api.choose_goal(d['episode'],S,request={'ряд':3})['status'],'no_plan')
        self.assertEqual(sum(self.api.recall(x['episode'])['spent'] for x in d['attempts']),d['spent'])

    def test_stops_after_refutation_before_external_and_on_retest_limit(self):
        row = self.model(latch)
        d = self.api.verify_goal(row,S,latch,attempts=1,reference=replace(REF,read=self.fail))
        self.assertEqual(d['status'],'attempt_limit')
        self.assertTrue(d['attempts'][0]['refuted'])
        self.assertEqual(d['attempts'][0]['external_checked'],0)
        self.assertNotIn('proposal',d)

    def test_reference_requires_separate_origin_and_current_pair(self):
        row = self.model()
        for change,reason in [({'root':'КОПИЯ'},'shared_source'),({'read':self.fail},'shared_source'),
                              ({'paired':False},'unpaired'),({'current':False},'expired'),
                              ({'independent':False},'dependent')]:
            d = self.api.verify_goal(row,S,self.fail,reference=replace(REF,**change))
            self.assertEqual((d['status'],d['external'],d['spent']),('reference_unverified',reason,0))
        wrong = self.api.verify_goal(row,S,track,reference=replace(REF,read=track))
        self.assertEqual(wrong['external'],'shared_source')

    def test_independent_comparison_can_refute_without_rewriting(self):
        row = self.model()
        d = self.api.verify_goal(row,S,track,reference=replace(REF,read=latch))
        self.assertTrue(d['observed'])
        self.assertEqual(d['external'],'conflict')
        self.assertEqual(d['status'],'reference_conflict')
        self.assertFalse(d['localised'] or d['executable'])
        self.assertEqual(d['attempts'][0]['external_differences'],[12])
        self.assertEqual(self.api.recall(row)['model'],self.api.recall(d['episode'])['model'])
        self.assertNotIn('proposal',d)

    def test_no_confidence_from_a_stale_witness(self):
        def old(q):
            return replace(independent(q),scope=replace(S,event='другое'))
        d = self.api.verify_goal(self.model(),S,track,reference=replace(REF,read=old))
        self.assertEqual(d['status'],'reference_unverified')
        self.assertEqual(d['external'],'changed')
        self.assertTrue(d['observed'])
        self.assertFalse(d['localised'])

    def test_copy_disagreement_never_confirms(self):
        def bad(q):
            return track(q) if q.root==ROOTS[0] else latch(q)
        d = self.api.verify_goal(self.model(),S,bad,reference=replace(REF,read=self.fail))
        self.assertEqual(d['status'],'disagreement')
        self.assertFalse(d['attempts'][0]['observed'])
        self.assertNotIn('proposal',d)

    def test_prefix_replay_and_branch_coverage(self):
        row = self.model()
        opts = dict(after=(R,R,L),request=dict(ряд=3))
        guess = self.api.choose_goal(row,S,**opts)
        words = branches(self.api.recall(row)['model'],guess)
        self.assertTrue(all(w[:3]==(R,R,L) for w in words))
        self.assertEqual(guess['chosen']['actions'],[R,R])
        for option in guess['chosen']['options']:
            target = (R,R,L,R,R)+tuple(option['actions']+option['return'])
            self.assertTrue(any(w[:len(target)]==target for w in words))
        self.assertEqual(self.api.verify_goal(row,S,track,**opts)['status'],'verified_on_copy')

    def test_chat_report_survives_restart(self):
        row = self.model()
        c = Conversation(self.folder)
        text = c.intent('Какую цель ты выберешь в модели «Ряд»?')
        self.assertIn('3, 5, 7',text)
        self.assertIn('нужен доступ',c.intent('Проверь выбранную цель в модели «Ряд»'))
        self.assertEqual(self.api.latest('Ряд')['episode'],row)
        self.api.verify_goal(row,S,track,reference=REF)
        c = Conversation(self.folder)
        self.assertIn('Отдельный контроль совпал',c.intent('Что показала проверка цели в модели «Ряд»?'))

    def test_geometry_dialogue_and_question_only(self):
        image = visual(encode(dict(seed=0,parts=[
            ['box',x,0,0,.03,.35,.55,0,0,0] for x in (-1,1,0,0)])))
        subject = self.memory.remember(dict(kind='display',attempt='A',geometry=image['geometry']),'Лад',visual=image)
        self.memory.add(subject,'name',dict(text='Лад'))
        saved = self.memory.get(subject)
        c = Conversation(self.folder)
        self.assertIn('Сначала',c.intent('Выбери цель для «Лад»'))
        self.assertIn('различаю',c.intent('Изучи поведение «Лад»'))
        self.assertIsNone(c.intent('Проверь выбранную цель для «Лад»?'))
        self.assertIn('без подготовки',c.intent('Какую цель выберешь для «Лад»?'))
        self.assertIn('Проверил на копии',c.intent('Проверь выбранную цель для «Лад»'))
        c = Conversation(self.folder)
        self.assertIn('Внешнего подтверждения нет',c.intent('Что показала проверка цели для «Лад»?'))
        self.assertEqual(self.memory.get(subject),saved)
