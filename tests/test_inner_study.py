# SPDX-License-Identifier: AGPL-3.0-only
"""Выбор опыта до поручения и проверка пользы в новых продолжениях."""
from dataclasses import replace
from itertools import product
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

S=Scope('плата','рама','стол','схема','шкала','старт','такт')
KEYS=tuple('абв')
ROOTS=('проекция','срез')
def board(pair,mark=1,once=False):
    def read(q):
        y=[dict(x=0)]
        for i in range(len(q.ticks)):
            on=(i>=1 and q.ticks[i-1:i+1]==pair)
            y.append(dict(x=mark if on else 0 if once else y[-1]['x']))
        return Trace(q.ticket,q.scope,q.root,q.ticks,tuple(y),reset=True,linked=True,at_outcome=True,same_path=True)
    return read
def start(api,title,rig,scope=S,depth=0):
    d=api.learn(title,scope,KEYS,rig,roots=ROOTS,depth=depth,budget=4096)
    assert d['status']=='model',d['status']
    return d['episode']


class Study(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.api = Intelligence.inner_world(self.root)
        self.signal = ('в','б')
        self.rig = board(self.signal)
        self.old = start(self.api,'Архив',self.rig,replace(S,body='А'),1)
        self.now = start(self.api,'Пульт',self.rig)

    def test_decide_and_freeze_before_goal(self):
        before = self.api.memory.get(self.now)
        p = self.api.plan_study(self.now,S,budget=512)
        self.assertEqual(p['selected'],[list(self.signal)])
        self.assertEqual((p['disputed'],p['resolved'],p['cost']),(6,6,6))
        self.assertEqual(self.api.memory.get(self.now),before)
        calls = []
        def check(q):
            intent = self.api.memory.get(q.episode).active('inner_intention')[0].data
            self.assertEqual(intent['proposal'],p)
            self.assertFalse(hasattr(q,'proposal') or hasattr(q,'future'))
            calls.append(len(q.ticks)+1)
            return self.rig(q)
        d = self.api.study(self.now,S,check,budget=512)
        self.assertEqual(d['status'],'revised')
        self.assertEqual(d['practice']['matched'],[self.old])
        self.assertFalse(d['executable'] or d['localised'])
        self.assertEqual(d['spent'],sum(calls))
        self.assertGreater(d['spent'],p['cost'])
        self.assertEqual(self.api.practice_history(d['episode'],S)['records'][0]['role'],'study')
        other = Intelligence.inner_world(self.root)
        task = other.solve_task(d['episode'],S,dict(x=1),self.rig)
        self.assertEqual(task['proposal']['ticks'],list(self.signal))
        self.assertEqual(task['status'],'verified_on_copy')

    def test_unseen_answer_is_not_forced_into_bank(self):
        d = self.api.study(self.now,S,board(self.signal,9),budget=1024)
        self.assertTrue(d['practice']['unexpected'])
        self.assertEqual(d['practice']['matched'],[])
        self.assertEqual(self.api.predict(d['episode'],S,self.signal)['steps'][-1]['frame']['x'],9)
        self.assertIsNone(d['practice']['utility'])

    def test_copies_have_no_votes(self):
        two = start(self.api,'Второе имя',self.rig,replace(S,body='Б'),1)
        plan = self.api.plan_study(self.now,S,examples=[self.old,two])
        self.assertEqual(plan['sources'],[self.now,self.old])
        self.assertEqual(plan['resolved'],6)
        self.assertEqual(self.api.plan_study(self.now,S,examples=[])['status'],'no_alternative')

    def test_budget_and_current_binding(self):
        p = self.api.study(self.now,S,self.fail,budget=5)
        self.assertEqual((p['status'],p['needed'],p['spent']),('budget',6,0))
        self.assertEqual(self.api.study(self.now,replace(S,event='разрыв'),self.fail)['status'],'changed')
        self.assertEqual(self.api.plan_study(self.now,S,horizon=2)['status'],'no_separator')
        self.api.withdraw(self.old,'смена опоры')
        self.assertEqual(self.api.plan_study(self.now,S,examples=[self.old])['status'],'example_unavailable')
        self.assertEqual(self.api.plan_study(self.now,S)['status'],'no_alternative')
        self.assertEqual(self.api.latest('Пульт')['episode'],self.now)

    def test_reject_incompatible_answers(self):
        other = start(self.api,'Новая',board(self.signal,7),depth=1)
        self.assertEqual(self.api.plan_study(other,S,examples=[self.old])['status'],'no_alternative')
        self.assertEqual(self.api.plan_study(self.now,S,examples=['нет'])['status'],'example_unavailable')

    def test_no_change_still_records_check(self):
        d = self.api.study(self.now,S,board(None),budget=6)
        self.assertEqual((d['status'],d['spent']),('checked',6))
        self.assertEqual(d['practice']['matched'],[self.now])
        self.assertEqual(self.api.plan_study(d['episode'],S)['status'],'no_alternative')

    def test_same_source_and_disagreement_do_not_license_transfer(self):
        def read(q):
            return board(self.signal,1 if q.root==ROOTS[0] else 2)(q)
        d = self.api.study(self.now,S,read)
        self.assertEqual(d['status'],'disagreement')
        self.assertNotIn('matched',d['practice'])
        self.assertFalse(d['executable'])

    def test_does_not_replace_paused_programs(self):
        menu = [('а',)*4,('б',)*3]
        first = self.api.practice(self.now,S,self.rig,programs=menu,budget=18)
        d = self.api.study(first['episode'],S,self.rig,budget=1024)
        new = self.api.plan_practice(d['episode'],S)
        self.assertEqual(new['programs'],[list(w) for w in menu])
        self.assertEqual(new['paused'],list(menu[1]))

    def test_mission_has_priority(self):
        d = self.api.solve_task(self.now,S,dict(x=1),self.rig,simultaneous=KEYS,checks=1)
        self.assertEqual(self.api.study(d['episode'],S,self.fail)['status'],'task_pending')

    def test_validation(self):
        for args in (dict(horizon=0),dict(horizon=5),dict(horizon=True),dict(budget=-1),
                     dict(examples=[self.old]*2),dict(examples='один')):
            with self.assertRaises(ValueError):
                self.api.plan_study(self.now,S,**args)

    def test_preview_in_dialogue_and_reopening(self):
        c = Conversation(self.root)
        answer = c.intent('Что стоит изучить в модели «Пульт»?')
        self.assertIn('в, затем б',answer)
        self.assertIn('прогнозов на три шага — 6',answer)
        self.assertIsNone(c.intent('Проверь выбранное занятие в модели «Пульт»?'))
        self.assertEqual(self.api.latest('Пульт')['episode'],self.now)
        self.api.study(self.now,S,self.rig,budget=512)
        self.assertIn('есть совпадение',Conversation(self.root).intent('Что показало занятие в модели «Пульт»?'))

    def lesson(self):
        return self.api.study(self.now,S,self.rig,budget=512)['episode']

    def test_reserved_questions_are_never_training_examples(self):
        episode = self.lesson()
        row,_,samples = self.api._load(episode,S)
        self.assertIn('отдельная проверка',Conversation(self.root).intent('Что дало занятие в модели «Пульт»?'))
        costs = []
        def check(q):
            costs.append(len(q.ticks)+1)
            item = self.api.memory.get(q.episode)
            plan = item.active('inner_intention')[0].data['proposal']
            self.assertEqual(plan['source'],episode)
            self.assertTrue(all(tuple(e['actions']) not in samples for e in plan['checks']))
            return self.rig(q)
        d = self.api.assess_study(episode,S,check,reference=Reference(
            'контроль',lambda q:check(q),True,True,True))
        self.assertEqual((d['status'],d['spent']),('assessed',sum(costs)))
        final,_,paid = self.api._load(d['episode'],S)
        self.assertEqual(row['model'],final['model'])
        self.assertEqual(samples,paid)
        report = d['progress']
        self.assertTrue(report['repeated'] and report['observed'])
        self.assertEqual(report['score']['outcome'],'improved')
        self.assertEqual(report['score']['gained'],2)
        self.assertEqual(report['score']['lost'],0)
        reserved = row['practice']['proposal']['challenges']
        self.assertEqual(len(report['proposal']['omitted'])+report['score']['count'],len(reserved))
        self.assertTrue(report['proposal']['omitted'])
        twice = Intelligence.inner_world(self.root).assess_study(d['episode'],S,self.fail)
        self.assertEqual((twice['status'],twice['spent']),('already_checked',0))
        self.assertIn('Исправлено — 2',Conversation(self.root).intent('Что дало занятие в модели «Пульт»?'))

    def test_full_surprise_can_be_harmful(self):
        def different(q):
            r = self.rig(q)
            if q.ticks in (('а','в','б'),('б','в','б')):
                return replace(r,frames=r.frames[:-1]+(dict(x=0),))
            return r
        row = self.api.assess_study(self.lesson(),S,self.rig,
                                    reference=Reference('контроль',different,True,True,True))
        score = row['progress']['score']
        self.assertEqual((score['outcome'],score['lost'],score['gained']),('worse',2,0))
        self.assertTrue(row['progress']['proposal']['surprise'])
        self.assertFalse(row['executable'])

    def test_equal_totals_can_hide_a_loss(self):
        def mixed(q):
            r = self.rig(q)
            return replace(r,frames=r.frames[:-1]+(dict(x=0),)) if q.ticks==('а','в','б') else r
        row = self.api.assess_study(self.lesson(),S,self.rig,
                                    reference=Reference('контроль',mixed,True,True,True))
        score = row['progress']['score']
        self.assertEqual((score['outcome'],score['lost'],score['gained']),('mixed',1,1))
        self.assertEqual(score['before'],score['after'])

    def test_unstable_control_no_score_or_current_model(self):
        visits = set()
        def bad(q):
            r = self.rig(q)
            if q.ticks in visits:
                return replace(r,frames=r.frames[:-1]+(dict(x=9),))
            visits.add(q.ticks)
            return r
        episode = self.lesson()
        d = self.api.assess_study(episode,S,self.rig,reference=Reference('контроль',bad,True,True,True))
        self.assertEqual(d['status'],'unstable_control')
        self.assertIsNone(d['progress']['score'])
        self.assertEqual(self.api.predict(d['episode'],S,self.signal)['status'],'unstable_control')
        self.assertEqual(self.api.recall(episode)['status'],'model')

    def test_same_probe_conflicts_with_past(self):
        episode = self.lesson()
        ref = Reference('контроль',board(self.signal),True,True,True)
        d = self.api.assess_study(episode,S,board(None),reference=ref)
        self.assertEqual(d['status'],'inconsistent')
        self.assertIsNone(d['progress']['score'])

    def test_stale_reference_or_budget_no_calls(self):
        episode = self.lesson()
        ref = Reference('контроль',board(self.signal),True,True,True)
        for wrong in [None,replace(ref,root=ROOTS[0]),replace(ref,current=False),
                      replace(ref,independent=False),replace(ref,paired=False)]:
            held = self.api.assess_study(episode,S,self.fail,reference=wrong)
            self.assertEqual((held['status'],held['spent']),('reference_unverified',0))
        d = self.api.assess_study(episode,S,self.fail,reference=ref,budget=3)
        self.assertEqual((d['status'],d['spent']),('budget',0))
        self.assertGreater(d['needed'],3)
        self.assertEqual(self.api.latest('Пульт')['episode'],episode)
        d = self.api.assess_study(episode,S,self.rig,reference=replace(ref,read=board(None)))
        self.assertEqual(d['status'],'reference_conflict')
        self.assertIsNone(d['progress']['score'])

    def test_equal_hit_count_without_surprise(self):
        d = self.api.study(self.now,S,board(None))
        report = self.api.assess_study(d['episode'],S,board(None),
                                      reference=Reference('контроль',board(None),True,True,True))
        self.assertEqual(report['progress']['score']['outcome'],'unchanged')
        self.assertFalse(report['progress']['proposal']['surprise'])

    def defer_two(self):
        slow = self.api.defer_task(self.now,S,dict(x=1),after=('а',))['request']
        fast = self.api.defer_task(self.now,S,dict(x=1))['request']
        return slow,fast

    def test_return_when_path_found_and_close_only_selected(self):
        slow,fast = self.defer_two()
        duplicate = self.api.defer_task(self.now,S,dict(x=1))
        self.assertEqual((duplicate['status'],duplicate['request']),('already_deferred',fast))
        wait = self.api.return_to_task(self.now,S,self.fail)
        self.assertEqual((wait['status'],wait['spent']),('waiting',0))
        episode = self.lesson()
        api = Intelligence.inner_world(self.root)
        p = api.plan_return(episode,S)
        self.assertEqual((p['selected']['request'],p['selected']['cost']),(fast,6))
        d = api.return_to_task(episode,S,self.rig)
        self.assertEqual((d['status'],d['spent']),('verified_on_copy',6))
        self.assertFalse(d['executable'])
        self.assertEqual(d['attempts'][0]['returned'],fast)
        p = api.plan_return(d['episode'],S)
        self.assertEqual((len(p['requests']),p['selected']['request']),(1,slow))
        last = api.return_to_task(d['episode'],S,self.rig)
        self.assertEqual(last['spent'],8)
        self.assertEqual(api.plan_return(last['episode'],S)['status'],'empty')
        self.assertEqual(api.return_to_task(last['episode'],S,self.fail,required=fast)['status'],
                         'unknown_request')

    def test_required_has_priority_without_substitution(self):
        slow,fast = self.defer_two()
        episode = self.lesson()
        d = self.api.return_to_task(episode,S,self.fail,budget=6,required=slow)
        self.assertEqual((d['status'],d['spent']),('required_pending',0))
        self.assertEqual(self.api.latest('Пульт')['episode'],episode)
        d = self.api.return_to_task(episode,S,self.rig,budget=8,required=slow)
        self.assertEqual(d['decision']['selected']['request'],slow)
        self.assertEqual(self.api.plan_return(d['episode'],S)['selected']['request'],fast)

    def test_do_not_retry_an_unsupported_goal(self):
        self.api.defer_task(self.now,S,dict(x=2))
        episode = self.lesson()
        d = self.api.return_to_task(episode,S,self.fail)
        self.assertEqual(d['status'],'waiting')
        self.assertEqual(self.api.defer_task(episode,S,dict(x=1))['status'],'ready_now')
        self.assertEqual(self.api.plan_return(self.now,S)['status'],'superseded')
        self.assertEqual(self.api.plan_return(episode,replace(S,body='другое'))['status'],'changed')
        self.api.withdraw(self.now,'изменение начала')
        self.assertEqual(self.api.return_to_task(episode,S,self.fail)['status'],'withdrawn')

    def test_conflicting_control_blocks_only_affected_path(self):
        slow,fast = self.defer_two()
        def changed(q):
            r = self.rig(q)
            if q.ticks==('а','в','б'):
                return replace(r,frames=r.frames[:-1]+(dict(x=0),))
            return r
        row = self.api.assess_study(self.lesson(),S,self.rig,
                                    reference=Reference('контроль',changed,True,True,True))
        p = self.api.plan_return(row['episode'],S)
        self.assertEqual(p['selected']['request'],fast)
        self.assertEqual(p['requests'][0]['status'],'control_conflict')
        held = self.api.return_to_task(row['episode'],S,self.fail,required=slow)
        self.assertEqual(held['status'],'required_pending')

    def test_required_source_must_be_present_and_paid(self):
        req = self.api.defer_task(self.now,S,dict(x=1),reference_root='пост')['request']
        episode = self.lesson()
        d = self.api.return_to_task(episode,S,self.fail)
        self.assertEqual(d['requests'][0]['status'],'missing_reference')
        ref = Reference('пост',board(self.signal),True,True,True)
        d = self.api.return_to_task(episode,S,self.fail,budget=6,reference=ref)
        self.assertEqual(d['requests'][0]['cost'],9)
        d = self.api.return_to_task(episode,S,self.rig,budget=9,reference=ref)
        self.assertEqual((d['spent'],d['external']),(9,'matched'))
        self.assertEqual(d['attempts'][0]['returned'],req)

    def test_unverified_return_never_marks_done(self):
        self.defer_two()
        episode = self.lesson()
        d = self.api.return_to_task(episode,S,self.rig,
                                    reference=Reference('пост',board(None),True,True,True))
        self.assertEqual(d['status'],'reference_conflict')
        self.assertFalse(self.api.memory.get(d['episode']).active('inner_returned'))
        self.assertEqual(self.api.plan_return(d['episode'],S)['status'],'task_pending')
        last = self.api.continue_task(d['episode'],S,self.rig,
                                      reference=Reference('пост',board(self.signal),True,True,True))
        self.assertEqual(last['status'],'verified_on_copy')
        self.assertEqual(len(self.api.plan_return(last['episode'],S)['requests']),1)
        self.assertEqual(self.api.continue_task(last['episode'],S,self.fail)['status'],'already_checked')

    def test_dialogue_preserves_intent_before_and_after_study(self):
        c = Conversation(self.root)
        self.assertIsNone(c.intent('Отложи задачу в модели «Пульт» x = 1?'))
        self.assertIn('Отложил',c.intent('Отложи задачу в модели «Пульт» x = 1'))
        self.assertIn('Пока нет',c.intent('К какой задаче ты вернёшься в модели «Пульт»?'))
        self.lesson()
        c = Conversation(self.root)
        self.assertIn('к цели «x = 1»',c.intent('К какой задаче вернёшься в модели «Пульт»?'))
        self.assertIn('доступ',c.intent('Вернись к задаче в модели «Пульт»'))

    def test_question_follows_a_specific_unsolved_goal(self):
        token = self.api.defer_task(self.now,S,dict(x=1))['request']
        plan = self.api.plan_inquiry(self.now,S)
        self.assertEqual((plan['selected'],plan['cost']),([list(self.signal)],6))
        self.assertEqual(plan['reason']['request'],token)
        self.assertEqual((plan['reason']['current'],plan['reason']['alternative']),(0,1))
        self.assertIn('свойство «x»',Conversation(self.root).intent('Что тебе нужно выяснить в модели «Пульт»?'))
        costs = []
        def check(q):
            costs.append(len(q.ticks)+1)
            if len(costs)==1:
                first = self.api.memory.get(q.episode).active('inner_intention')[0].data
                self.assertEqual(first['proposal'],plan)
            return self.rig(q)
        d = self.api.learn_for_tasks(self.now,S,check)
        self.assertEqual((d['status'],d['completed']),('resolved',[token]))
        self.assertEqual([x['role'] for x in d['steps']],['question','verification'])
        self.assertEqual(sum(costs),d['spent'])
        self.assertEqual(self.api.learn_for_tasks(d['episode'],S,self.fail)['status'],'empty')
        self.assertFalse(d['executable'])

    def test_abstain_when_dispute_does_not_change_goal(self):
        token = self.api.defer_task(self.now,S,dict(x=2))['request']
        self.assertEqual(self.api.plan_study(self.now,S)['status'],'planned')
        self.assertEqual(self.api.learn_for_tasks(self.now,S,self.fail)['status'],'no_question')
        self.api.defer_task(self.now,S,dict(x=1))
        hold = self.api.learn_for_tasks(self.now,S,self.fail,required=token)
        self.assertEqual((hold['status'],hold['spent']),('no_question',0))
        self.assertEqual(self.api.latest('Пульт')['episode'],self.now)

    def test_no_repeat_when_former_mechanism_disappears(self):
        self.defer_two()
        run = self.api.learn_for_tasks(self.now,S,board(None))
        self.assertEqual((run['status'],run['spent'],len(run['steps'])),('no_question',6,1))
        self.assertEqual(run['completed'],[])
        again = Intelligence.inner_world(self.root).learn_for_tasks(run['episode'],S,self.fail)
        self.assertEqual((again['status'],again['spent']),('no_question',0))

    def test_hard_caps_and_reopening(self):
        slow,fast = self.defer_two()
        small = self.api.learn_for_tasks(self.now,S,self.fail,budget=5)
        self.assertEqual((small['status'],small['spent']),('budget',0))
        one = self.api.learn_for_tasks(self.now,S,self.rig,steps=1)
        self.assertEqual((one['status'],one['completed']),('step_limit',[]))
        api = Intelligence.inner_world(self.root)
        two = api.learn_for_tasks(one['episode'],S,self.rig,required=slow)
        self.assertEqual(two['completed'],[slow])
        self.assertEqual(api.plan_return(two['episode'],S)['selected']['request'],fast)
        for limit in [True,0,17]:
            with self.assertRaises(ValueError):
                api.learn_for_tasks(two['episode'],S,self.fail,steps=limit)

    def test_reference_requirement_propagates_through_inquiry(self):
        token = self.api.defer_task(self.now,S,dict(x=1),reference_root='пост')['request']
        self.assertEqual(self.api.learn_for_tasks(self.now,S,self.fail)['status'],'missing_reference')
        fake = Reference('пост',self.rig,True,True,True)
        d = self.api.learn_for_tasks(self.now,S,self.rig,reference=fake)
        self.assertEqual((d['status'],d['spent']),('reference_unverified',0))
        good = replace(fake,read=board(self.signal))
        done = self.api.learn_for_tasks(self.now,S,self.rig,reference=good)
        self.assertEqual(done['completed'],[token])
        self.assertEqual(done['steps'][-1]['spent'],9)
        self.assertEqual(self.api.skill(done['episode'])['skill']['external'],'matched')

    def test_no_information_when_the_only_explanatory_record_is_withdrawn(self):
        self.defer_two()
        self.api.withdraw(self.old,'отзыв')
        self.assertEqual(self.api.learn_for_tasks(self.now,S,self.fail)['status'],'no_question')
        self.assertEqual(self.api.learn_for_tasks(self.now,S,self.fail,examples=[self.old])['status'],
                         'example_unavailable')
