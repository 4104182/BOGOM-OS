# SPDX-License-Identifier: AGPL-3.0-only
"""Копия сообщает только кадры. Цель и прогноз ей не передаются."""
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
from inner_goals import Reference
from inner_route import route,task


S = Scope('плата','корпус','контакт','схема','версия','сброс','такт')
ROOTS = ('шкала','контроль')
ACT = ('взвести','передать','а','б','в')
GOAL = dict(этап=3)
VIA = [dict(этап=1)]


def trace(q,rows):
    return Trace(q.ticket,q.scope,q.root,q.ticks,tuple(rows),reset=True,
                 linked=True,at_outcome=True,same_path=True)


def plate(q):
    state = 0
    frames = [dict(этап=0)]
    for op in q.ticks:
        if state==0 and op==ACT[0]:
            state = 1
        elif state==1 and op==ACT[2:]:
            state = 2
        elif state==2 and op==ACT[1]:
            state = 3
        frames.append(dict(этап=state))
    return trace(q,frames)


def meter(q):
    state = 0
    needed = ACT[0],ACT[2:],ACT[1]
    y = [dict(этап=0)]
    for signal in q.ticks:
        if state<3 and needed[state]==signal:
            state += 1
        y.append(dict(этап=state))
    return trace(q,y)


def delayed(q):
    y = [dict(lit=False)]
    for k,op in enumerate(q.ticks):
        y.append(dict(lit=bool(k and op=='а' and q.ticks[k-1]==ACT[2:])))
    return trace(q,y)


def line(q):
    i = 0
    rows = [dict(i=0,ok=True)]
    for a in q.ticks:
        i = max(0,min(i+(1 if a=='+' else -1),4))
        rows.append(dict(i=i,ok=i!=3))
    return trace(q,rows)


REF = Reference('внешний',meter,independent=True,current=True,paired=True)


class Tasks(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.api = Intelligence.inner_world(self.folder)
        self.book = self.api.memory

    def start(self,actions=ACT,observer=plate):
        r = self.api.learn('Плата',S,actions,observer,roots=ROOTS)
        self.assertEqual(r['status'],'model')
        return r['episode']

    def run_plate(self,row,read=plate,**options):
        return self.api.solve_task(row,S,GOAL,read,via=VIA,simultaneous=ACT,**options)

    def test_planner_tracks_history_across_same_state(self):
        row = self.start(('+','-'),line)
        before = self.book.get(row)
        opts = dict(via=[dict(i=2),dict(i=1)],after=['+','+','-'])
        d = self.api.plan_task(row,S,dict(i=4),**opts)
        self.assertEqual(d['actions'],['+']*3)
        self.assertEqual([x['step'] for x in d['milestones']],[2,3])
        self.assertTrue(all(x['history'] for x in d['milestones']))
        self.assertEqual([x['frame']['i'] for x in d['necessary']],[2,3])
        self.assertEqual(self.book.get(row),before)
        checked = self.api.solve_task(row,S,dict(i=4),line,**opts)
        self.assertEqual(checked['proposal'],d)
        self.assertEqual(checked['spent'],14)
        self.assertEqual(checked['status'],'verified_on_copy')
        self.assertFalse(checked['executable'])

    def test_contiguous_milestones_and_limit(self):
        row = self.start(('+','-'),line)
        opts = dict(via=[dict(i=2),dict(i=1)])
        d = self.api.plan_task(row,S,dict(i=4),ordered=False,**opts)
        self.assertEqual([m['index'] for m in d['milestones']],[1,0])
        self.assertEqual(len(d['actions']),4)
        self.assertEqual(self.api.plan_task(row,S,dict(i=4),limit=5,**opts)['status'],'no_plan')
        d = self.api.plan_task(row,S,dict(i=4),**opts)
        self.assertEqual(len(d['actions']),6)
        both = self.api.plan_task(row,S,dict(i=1),via=[dict(i=1),dict(i=1)])
        self.assertEqual(len(both['actions']),3)

    def test_no_greedy_trap_or_optional_bottleneck(self):
        # Короткий путь к первому условию ведёт в тупик.
        m = dict(actions=['a','b'],frames=[dict(x=v) for v in (0,1,2,1,3)],
                 edges=[dict(a=a,b=b) for a,b in [(1,2),(1,1),(3,3),(4,4),(4,4)]])
        spec = task(m,{},dict(x=3),via=[dict(x=1)])
        d = route(m,{}, {},spec)
        self.assertEqual(d['actions'],['b','a','a'])
        self.assertEqual([x['state'] for x in d['necessary']],[2,3])
        m['edges'][1]['a'] = 3
        d = route(m,{}, {},spec)
        self.assertEqual([x['state'] for x in d['necessary']],[3])

    def test_constraints_and_unknown_property(self):
        row = self.start(('+','-'),line)
        d = self.api.plan_task(row,S,dict(i=4),preserve=dict(ok=True))
        self.assertEqual(d['status'],'no_plan')
        self.assertEqual(self.api.plan_task(row,S,dict(i=4),preserve=dict(ok=True),
                                            after=['+']*4)['status'],'constraint_unmet')
        unknown = self.api.solve_task(row,S,dict(масса=1),self.fail)
        self.assertEqual(unknown['status'],'missing_observation')
        self.assertEqual(unknown['proposal']['fields'],['масса'])
        for opts in (dict(limit=-1),dict(ordered=1),dict(after=['+']*22),dict(checks=0),
                     dict(via=[dict(i=1)]*9),dict(via=[dict(i=1)]*2,ordered=False),
                     dict(simultaneous=['+','+']),dict(simultaneous=['+','?'])):
            with self.assertRaises(ValueError):
                self.api.plan_task(row,S,dict(i=1),**opts)
        with self.assertRaises(ValueError):
            self.api.plan_task(row,S,dict(i=False))

    def test_new_operation_and_separate_final_probe(self):
        row = self.start()
        self.assertEqual(self.api.plan_task(row,S,GOAL)['missing'],[GOAL])
        paid = []
        def read(q):
            self.assertFalse(hasattr(q,'goal') or hasattr(q,'forecast'))
            paid.append(1+len(q.ticks))
            first = self.book.get(q.episode) if len(paid)==1 else None
            if first:
                self.assertTrue(first.active('inner_joint_search'))
                self.assertIn('predictions',first.active('inner_plan')[0].data['forecast'])
            return plate(q)
        d = self.run_plate(row,read)
        self.assertEqual(sum(paid),d['spent'])
        self.assertEqual(d['status'],'verified_on_copy')
        explore,confirm = d['attempts']
        self.assertEqual(explore['selected']['inputs'],list(ACT[2:]))
        self.assertFalse(explore['observed'])
        self.assertTrue(confirm['observed'])
        self.assertNotEqual(confirm['episode'],explore['episode'])
        self.assertEqual(d['proposal']['ticks'],[ACT[0],list(ACT[2:]),ACT[1]])
        self.assertEqual([x['step'] for x in d['proposal']['necessary']],[1,2])
        self.assertFalse(d['localised'] or d['executable'])
        self.assertEqual(d['external'],'not_requested')
        self.assertEqual(self.api.plan_task(row,S,GOAL)['status'],'superseded')
        self.assertNotIn('groups',self.api.recall(row))
        self.assertEqual(self.api.recall(d['episode'])['groups'],{'@3+4+5':list(ACT[2:])})

    def test_no_automatic_use_after_discovery(self):
        d = self.run_plate(self.start(),attempts=1)
        self.assertEqual(d['status'],'attempt_limit')
        self.assertNotIn('proposal',d)
        r = Intelligence.inner_world(self.folder).continue_task(d['episode'],S,plate)
        self.assertEqual(r['status'],'verified_on_copy')
        self.assertEqual(r['spent'],8)
        self.assertEqual(r['joint_checks'],0)
        self.assertTrue(self.api.verify_goal(r['episode'],S,plate)['observed'])

    def test_several_small_budgets_reuse_completed_probes(self):
        row = self.start()
        calls = []
        def read(q):
            calls.append((q.root,q.ticks))
            return plate(q)
        d = self.run_plate(row,read,budget=30)
        self.assertEqual(d['status'],'budget')
        self.assertEqual(d['joint_checks'],6)
        e = Intelligence.inner_world(self.folder).continue_task(d['episode'],S,read,budget=30)
        self.assertEqual(e['attempts'][0]['reused'],6)
        self.assertEqual(e['joint_checks'],6)
        self.assertEqual(len(calls),len(set(calls)))
        f = self.api.continue_task(e['episode'],S,read)
        self.assertEqual(f['attempts'][0]['reused'],12)
        self.assertEqual(f['status'],'verified_on_copy')
        self.assertEqual(d['spent']+e['spent']+f['spent'],sum(len(w)+1 for _,w in calls))

    def test_resume_learning_extended_alphabet(self):
        row = self.start()
        d = self.run_plate(row,budget=128)
        self.assertEqual(d['status'],'budget')
        self.assertTrue(self.api.recall(d['episode'])['groups'])
        result = self.api.continue_task(d['episode'],S,plate,budget=10)
        self.assertEqual(result['status'],'budget')
        result = self.api.continue_task(result['episode'],S,plate)
        self.assertEqual(result['status'],'verified_on_copy')
        self.assertEqual(result['joint_checks'],0)
        self.assertGreater(result['relearning'],0)

    def test_joint_effect_can_be_delayed(self):
        row = self.start(ACT[2:],delayed)
        d = self.api.solve_task(row,S,dict(lit=True),delayed,simultaneous=ACT[2:])
        self.assertEqual(d['status'],'verified_on_copy')
        self.assertEqual(d['proposal']['ticks'],[list(ACT[2:]),'а'])
        scan = d['attempts'][0]
        self.assertEqual(scan['selected']['suffix'],['а'])
        self.assertTrue(scan['tested'][0]['remaining'])

    def test_short_scan_sees_both_ticks_without_leaking_readout(self):
        def late(q):
            rows = [dict(on=False)]
            for k,op in enumerate(q.ticks):
                rows.append(dict(on=bool(k and op==ACT[0] and q.ticks[k-1]==ACT[2:])))
            return trace(q,rows)
        row = self.start(ACT,late)
        d = self.api.solve_task(row,S,dict(on=True),late,simultaneous=ACT,checks=11,limit=2)
        self.assertEqual(d['status'],'verified_on_copy')
        self.assertEqual(d['proposal']['ticks'],[list(ACT[2:]),ACT[0]])
        report = d['attempts'][0]
        self.assertTrue(report['paired_steps'])
        self.assertEqual(len(report['tested']),11)
        self.assertEqual(report['tested'][-1]['tail'],[dict(on=False),dict(on=True)])

    def test_short_scan_keeps_the_first_frame_even_if_effect_disappears(self):
        def flash(q):
            return trace(q,[dict(on=False)]+[dict(on=op==ACT) for op in q.ticks])
        row = self.start(ACT,flash)
        d = self.api.solve_task(row,S,dict(on=True),flash,simultaneous=ACT,checks=1,limit=2)
        self.assertEqual(d['status'],'verified_on_copy')
        self.assertEqual(d['proposal']['ticks'],[list(ACT)])
        self.assertEqual(d['attempts'][0]['tested'][0]['tail'],[dict(on=True),dict(on=False)])

    def test_short_scan_respects_horizon_and_resumes_same_order(self):
        def dark(q):
            return trace(q,[dict(on=False)]*(len(q.ticks)+1))
        for horizon,price,paired,n in ((1,4,False,1),(2,8,False,2),(2,156,True,26)):
            with self.subTest(horizon=horizon,price=price):
                row = self.start(ACT,dark)
                d = self.api.solve_task(row,S,dict(on=True),dark,simultaneous=ACT,
                                        checks=32,limit=horizon,budget=price)
                self.assertEqual((d['status'],d['spent'],d['joint_checks']),('budget',price,n))
                self.assertEqual(d['attempts'][0]['paired_steps'],paired)
                api = Intelligence.inner_world(self.folder)
                retry = api.continue_task(d['episode'],S,dark,attempts=1)
                self.assertEqual(retry['attempts'][0]['paired_steps'],paired)
                self.assertEqual(retry['attempts'][0]['reused'],n)
                self.assertIsNone(retry['attempts'][0]['selected'])

    def test_singles_alone_do_not_certify_completeness(self):
        visited = []
        def read(q):
            visited.extend(q.ticks)
            return plate(q)
        d = self.api.solve_task(self.start(),S,GOAL,read,attempts=2)
        self.assertNotEqual(d['status'],'verified_on_copy')
        self.assertEqual(d['joint_checks'],0)
        self.assertTrue(visited and all(type(x) is str for x in visited))

    def test_known_combinations_only_and_strict_cap(self):
        calls = []
        def limited(q):
            calls.extend(x for x in q.ticks if type(x) is tuple)
            return plate(q)
        d = self.api.solve_task(self.start(),S,GOAL,limited,simultaneous=ACT[:3],
                                checks=2,attempts=1)
        self.assertEqual(d['status'],'attempt_limit')
        self.assertEqual(d['joint_checks'],2)
        self.assertTrue(all(set(t)<=set(ACT[:3]) for t in calls))
        self.assertNotIn('groups',self.api.recall(d['episode']))

    def test_cap_then_budget_then_cap_reuses_joint_evidence(self):
        requests = []
        def late(q):
            requests.append((q.root,q.ticks))
            y = [dict(on=False)]
            for k,op in enumerate(q.ticks):
                y.append(dict(on=bool(k and op==ACT[1] and q.ticks[k-1]==ACT)))
            return trace(q,y)
        row = self.start(ACT,late)
        requests.clear()
        d = self.api.solve_task(row,S,dict(on=True),late,simultaneous=ACT,checks=12,limit=2)
        self.assertEqual((d['reason'],d['joint_checks'],d['needed']),('joint_check_limit',12,6))
        self.assertIn('Поиск не завершён',Conversation(self.folder).intent(
            'Что показала проверка задачи в модели «Плата»?'))
        for price,n,used,reason in ((12,2,12,'budget'),(400,12,14,'attempt_limit')):
            d = Intelligence.inner_world(self.folder).continue_task(d['episode'],S,late,budget=price)
            self.assertEqual((d['status'],d['joint_checks']),(reason,n))
            self.assertEqual(d['attempts'][0]['reused'],used)
        self.assertEqual(len(requests),52)
        self.assertEqual(len(set(requests)),52)
        self.assertEqual(self.api.continue_task(d['episode'],S,self.fail,budget=5)['status'],'budget')
        done = self.api.continue_task(d['episode'],S,late)
        self.assertEqual(done['status'],'verified_on_copy')
        self.assertEqual(done['joint_checks'],1)
        self.assertEqual(done['attempts'][0]['reused'],26)
        self.assertEqual(done['proposal']['ticks'],[list(ACT),ACT[1]])

    def test_execution_receipt_cannot_replace_actual_simultaneous_inputs(self):
        def wrong(q):
            return replace(plate(q),applied=q.actions)
        d = self.run_plate(self.start(),wrong)
        self.assertEqual(d['status'],'wrong_action')
        self.assertFalse(d['attempts'][0]['observed'])

    def test_two_paths_and_scope_binding(self):
        for mutate,expected in [(lambda q:replace(plate(q),same_path=False),'path_unverified'),
                                (lambda q:replace(plate(q),ticket='old'),'wrong_request'),
                                (lambda q:replace(plate(q),scope=replace(S,body='новое')),'changed'),
                                (lambda q:replace(plate(q),at_outcome=False),'proxy')]:
            self.assertEqual(self.run_plate(self.start(),mutate)['status'],expected)
        def modified(q):
            z = plate(q)
            if q.root==ROOTS[0]:
                return z
            return replace(z,frames=z.frames[:-1]+(GOAL,))
        self.assertEqual(self.run_plate(self.start(),modified)['status'],'disagreement')

    def test_only_external_feedback_does_not_change_the_model(self):
        def unlinked(q):
            return trace(q,[dict(этап=0)]*(len(q.ticks)+1))
        d = self.run_plate(self.start(),reference=replace(REF,read=unlinked))
        self.assertEqual(d['status'],'reference_conflict')
        self.assertTrue(d['observed'])
        self.assertFalse(d['localised'] or d['executable'])
        self.assertNotIn('proposal',d)
        self.assertEqual(self.api.plan_task(d['episode'],S,GOAL)['status'],'plan')
        self.assertIn('не подтвердило',Conversation(self.folder).intent('Что показала проверка задачи в модели «Плата»?'))

    def test_no_silent_downgrade_and_revocation(self):
        row = self.start()
        denied = self.run_plate(row,reference=replace(REF,independent=False))
        self.assertEqual(denied['status'],'reference_unverified')
        self.assertEqual(denied['spent'],0)
        trial = self.run_plate(row,attempts=1,reference=REF)
        e = trial['episode']
        self.assertEqual(self.api.continue_task(e,S,self.fail)['status'],'reference_unverified')
        self.assertEqual(self.api.continue_task(e,replace(S,event='новое'),self.fail)['status'],'changed')
        d = self.api.continue_task(e,S,plate,reference=REF)
        self.assertEqual(d['external'],'matched')
        self.assertFalse(d['localised'])
        self.assertTrue(self.api.withdraw(row,'замена'))
        self.assertEqual(self.api.continue_task(d['episode'],S,self.fail)['status'],'withdrawn')

    def test_already_in_goal_and_unsatisfied_limits(self):
        row = self.start()
        d = self.api.solve_task(row,S,dict(этап=0),self.fail,limit=0,budget=0)
        self.assertEqual((d['needed'],d['spent']),(2,0))
        self.assertEqual(self.api.continue_task(row,S,self.fail)['status'],'no_task')
        d = self.api.solve_task(row,S,dict(этап=0),plate,limit=0)
        self.assertEqual(d['status'],'verified_on_copy')
        self.assertEqual(d['proposal']['actions'],[])

    def test_hidden_delay_changes_proposed_plan(self):
        def button(q):
            frames = [dict(on=False)]
            for k,op in enumerate(q.ticks):
                frames.append(dict(on=op=='p' and q.ticks[max(k-3,0):k]!=('w',)*3))
            return trace(q,frames)
        row = self.start(('p','w'),button)
        d = self.api.solve_task(row,S,dict(on=True),button,after=('w',)*3,via=[dict(on=False)])
        self.assertEqual(d['status'],'verified_on_copy')
        first,second = d['attempts']
        self.assertEqual(first['differences'],[4])
        self.assertEqual(second['proposal']['actions'],['p','p'])
        self.assertTrue(second['proposal']['milestones'][0]['history'])

    def test_chat_plan_and_geometry(self):
        image = visual(encode(dict(seed=0,parts=[
            ['box',x,0,0,.03,.35,.55,0,0,0] for x in (-1,1,0,0)])))
        subject = self.book.remember(dict(kind='display',attempt='A',geometry=image['geometry']),'Лад',visual=image)
        self.book.add(subject,'name',dict(text='Лад'))
        saved = self.book.get(subject)
        c = Conversation(self.folder)
        self.assertIn('Сначала',c.intent('Как открыть и закрыть проход в «Лад»?'))
        self.assertIn('различаю',c.intent('Изучи поведение «Лад»'))
        self.assertIsNone(c.intent('Проверь, как открыть и закрыть проход в «Лад»?'))
        self.assertIn('после шага 2',c.intent('Как открыть и снова закрыть проход в «Лад»?'))
        self.assertIn('Проверил всю',c.intent('Проверь, как открыть и закрыть проход в «Лад»'))
        self.assertIn('Внешнего подтверждения нет',Conversation(self.folder).intent(
            'Что показала проверка задачи для «Лад»?'))
        self.assertEqual(self.book.get(subject),saved)
        self.run_plate(self.start())
        text = Conversation(self.folder).intent('Как в модели «Плата» получить этап = 3?')
        self.assertIn('одновременно (а, б, в)',text)
