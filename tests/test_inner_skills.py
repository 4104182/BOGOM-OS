# SPDX-License-Identifier: AGPL-3.0-only
"""Навык в смысловой памяти. Задачи на смену среды, команды и основания."""
from dataclasses import replace
from pathlib import Path
import sys
import tempfile
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/path) for path in (
    'BOGOM-CORE/v2','BOGOM-INTELLIGENCE','BOGOM-INTELLIGENCE/gpu/text3d','BOGOM-MOTION')]

from intelligence import Intelligence
from information_memory import Scope
from inner_goals import Reference
from inner_memory import Trace
from semantic_dialogue import Conversation
from semantic_grounding import visual
from semantic_memory import encode

S = Scope('плата','корпус','контакт','схема','версия','сброс','такт')
B = replace(S,subject='шлюз',body='новое',calibration='другая')
ROOTS = ('шкала','замер')
ACT = tuple('абвгд')


def panel(sequence,initial=0,*,alias=False,extra=False):
    def read(q):
        pos = initial
        def snapshot():
            return dict(этап=pos,готов=pos==4) if extra else dict(этап=pos)
        rows = [snapshot()]
        for op in q.ticks:
            if pos<len(sequence) and (op==sequence[pos] or (alias and pos==0 and op=='y')):
                pos += 1
            rows.append(snapshot())
        return Trace(q.ticket,q.scope,q.root,q.ticks,tuple(rows),reset=True,linked=True,
                     at_outcome=True,same_path=True)
    return read


class Skills(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.api = Intelligence.inner_world(self.folder)

    def start(self,name,read,s=S,actions=ACT):
        row = self.api.learn(name,s,actions,read,roots=ROOTS,depth=0)
        self.assertEqual(row['status'],'model')
        return row['episode']

    def solve(self,name,sequence,*,pos=0,s=S,actions=ACT,**options):
        rig = panel(sequence,pos)
        first = self.start(name,rig,s,actions)
        d = self.api.solve_task(first,s,dict(этап=len(sequence)),rig,**options)
        self.assertEqual(d['status'],'verified_on_copy')
        self.assertEqual(d['skill'],d['episode'])
        return d

    def pair(self):
        left = self.solve('Вход','аб')
        right = self.solve('Выход','абвг',pos=2)
        return left['skill'],right['skill']

    def test_from_observed_path_to_skill_to_new_task(self):
        ids = self.pair()
        rig = panel('абвг',extra=True)
        first = self.start('Сборка',rig,B)
        new = Intelligence.inner_world(self.folder)
        route = new.plan_task(first,B,dict(готов=True),via=[dict(этап=1)])
        self.assertEqual([x['source'] for x in route['parts']],list(ids))
        self.assertEqual((route['transferred'],route['reused']),(4,4))
        self.assertFalse(route['observed'] or route['executable'])
        self.assertEqual(new.skill(first)['status'],'no_skill')
        receipts = []
        def check(q):
            rec = new.memory.get(q.episode).active('inner_intention')[0]
            self.assertEqual(rec.data['proposal']['parts'],route['parts'])
            self.assertFalse(hasattr(q,'goal') or hasattr(q,'parts'))
            receipts.append((q.root,q.ticks))
            return rig(q)
        d = new.solve_task(first,B,dict(готов=True),check,via=[dict(этап=1)])
        self.assertEqual(d['proposal'],route)
        self.assertEqual(receipts,[(r,ACT[:4]) for r in ROOTS])
        self.assertEqual(d['spent'],10)
        skill = new.skill(d['episode'])['skill']
        self.assertEqual(skill['dependencies'],list(ids))
        self.assertEqual(skill['scope']['body'],B.body)
        self.assertEqual(skill['frames'][-1],dict(этап=4,готов=True))
        self.assertFalse(skill['executable'] or skill['localised'])

    def test_A_B_A_keeps_two_versions_and_replaces_only_the_middle(self):
        a = self.solve('Узел','абвг')
        b = self.solve('Узел','адвг',s=B)
        self.assertEqual(b['proposal']['repair']['changes'],[
            dict(step=2,previous='б',current='д',reason='different_effect')])
        self.assertEqual(b['proposal']['reused'],3)
        self.assertEqual([p['kind'] for p in b['proposal']['parts']],['skill','local','skill'])
        self.assertEqual(b['proposal']['parts'][2]['offset'],2)
        back = self.solve('Узел','абвг')
        self.assertEqual(back['proposal']['parts'][0]['source'],a['episode'])
        self.assertEqual(back['proposal']['transferred'],0)
        self.assertEqual(self.api.skill(b['episode'])['skill']['ticks'],list('адвг'))

    def test_binding_a_new_command_by_visible_effect(self):
        a = self.solve('Узел','аб')
        b = self.solve('Новый','xy',s=B,actions=tuple('xyz'))
        self.assertEqual(b['proposal']['parts'][0]['source'],a['skill'])
        self.assertEqual(b['proposal']['parts'][0]['by_effect'],[1,2])
        self.assertEqual(b['proposal']['ticks'],['x','y'])
        self.assertEqual(b['proposal']['by_effect'],2)
        self.assertEqual(b['external'],'not_requested')

    def test_ambiguous_binding_is_left_local(self):
        a = self.solve('Узел','аб')
        first = self.start('Новый',panel('xz',alias=True),B,tuple('xyz'))
        p = self.api.plan_task(first,B,dict(этап=2),skills=[a['skill']])
        self.assertEqual(p['parts'][0],dict(begin=0,end=1,kind='local'))
        self.assertEqual((p['reused'],p['by_effect']),(1,1))

    def test_no_longer_route_to_claim_reuse(self):
        a = self.solve('Узел','аб')
        def fast(q):
            if q.ticks[:1]!=('в',):
                return panel('аб')(q)
            return replace(panel('аб')(q),frames=tuple([dict(этап=0)]+[dict(этап=2)]*len(q.ticks)))
        first = self.start('Быстрый',fast,B)
        p = self.api.plan_task(first,B,dict(этап=2),skills=[a['skill']])
        self.assertEqual(p['ticks'],['в'])
        self.assertNotIn('parts',p)
        self.assertEqual(self.api.plan_task(first,B,dict(этап=2),via=[dict(этап=1)])['ticks'],['а','б'])

    def test_equal_length_paths_can_change_due_to_experience(self):
        a = self.solve('Узел','ба')
        def symmetric(q):
            return panel('ба' if q.ticks[:1]==('б',) else 'аб')(q)
        row = self.api.learn('Второй',B,ACT,symmetric,roots=ROOTS,depth=1,budget=4096)['episode']
        one = self.api.plan_task(row,B,dict(этап=2),skills=())
        two = self.api.plan_task(row,B,dict(этап=2),skills=[a['skill']])
        self.assertEqual(one['ticks'],['а','б'])
        self.assertEqual(two['ticks'],['б','а'])
        self.assertEqual(two['reused'],2)
        self.assertEqual(self.api.plan_task(row,B,dict(этап=2),preserve=dict(этап=0))['status'],'no_plan')

    def test_incomplete_model_revises_then_records_only_full_success(self):
        self.solve('Узел','ба')
        def hidden(q):
            return panel('ба' if q.ticks[:1]==('б',) else 'аб')(q)
        # При глубине 0 два состояния после разных первых действий пока слиты.
        row = self.start('Второй',hidden,B)
        d = self.api.solve_task(row,B,dict(этап=2),hidden)
        first,last = d['attempts']
        self.assertEqual(first['differences'],[2])
        self.assertEqual(first['proposal']['ticks'],['б','б'])
        self.assertEqual(self.api.skill(first['episode'])['status'],'no_skill')
        self.assertEqual(last['proposal']['ticks'],['б','а'])
        self.assertEqual(self.api.skill(d['episode'])['skill']['ticks'],['б','а'])

    def test_zero_step_and_exploration_do_not_teach_a_skill(self):
        rig = panel('аб')
        row = self.start('Узел',rig)
        d = self.api.solve_task(row,S,dict(этап=0),rig)
        self.assertIsNone(d['skill'])
        self.assertEqual(self.api.skill(d['episode'])['status'],'no_skill')
        d = self.api.solve_task(d['episode'],S,dict(этап=4),rig,limit=3,attempts=1)
        self.assertEqual(self.api.skill(d['episode'])['status'],'no_skill')

    def test_milestones_before_recorded_skill_are_not_free_commands(self):
        a = self.solve('Узел','абвг',after=['а','б'],via=[dict(этап=1)])
        s = self.api.skill(a['skill'])['skill']
        self.assertEqual(s['ticks'],['в','г'])
        self.assertEqual(s['frames'][0],dict(этап=2))
        d = self.solve('Новый','абвг',s=B)
        self.assertEqual(d['proposal']['reused'],2)
        self.assertEqual(d['proposal']['parts'][0],dict(begin=0,end=2,kind='local'))

    def test_revoke_dependency_after_restart(self):
        a,b = self.pair()
        c = self.solve('Общий','абвг',s=B)
        d = self.solve('Возврат','абвг',skills=[c['skill']])
        self.assertTrue(self.api.withdraw_skill(a,'изменение'))
        api = Intelligence.inner_world(self.folder)
        self.assertFalse(api.withdraw_skill(a,'повтор'))
        for identity in (a,c['skill'],d['skill']):
            r = api.skill(identity)
            self.assertEqual(r['status'],'withdrawn')
            self.assertTrue(r['skill']['ticks'])
        self.assertEqual(api.skill(b)['status'],'available')
        self.assertEqual(api.recall(a)['status'],'model')
        self.assertEqual(api.solve_task(b,S,dict(этап=4),self.fail,skills=[c['skill']])['status'],
                         'skill_unavailable')

    def test_withdraw_originating_world_invalidates_dependants(self):
        parent = self.start('Опыт',panel('аб'))
        a = self.api.solve_task(parent,S,dict(этап=2),panel('аб'))
        other = self.solve('Ещё','аб',s=B)
        self.assertTrue(self.api.withdraw(parent,'смена датчика'))
        self.assertEqual(self.api.skill(a['skill'])['status'],'withdrawn')
        self.assertEqual(self.api.skill(other['skill'])['status'],'withdrawn')

    def test_withdraw_during_verification(self):
        a = self.solve('Узел','аб')
        rig = panel('аб')
        row = self.start('Повтор',rig,B)
        def removing(q):
            self.api.withdraw_skill(a['skill'],'новые данные')
            return rig(q)
        d = self.api.solve_task(row,B,dict(этап=2),removing)
        self.assertEqual(d['status'],'basis_changed')
        self.assertEqual(self.api.skill(d['episode'])['status'],'no_skill')

    def test_budget_and_wrong_measurement_do_not_activate(self):
        self.solve('А','аб')
        row = self.start('Б',panel('аб'),B)
        d = self.api.solve_task(row,B,dict(этап=2),self.fail,budget=5)
        self.assertEqual((d['status'],d['spent']),('budget',0))
        def wrong(q):
            return replace(panel('аб')(q),scope=S)
        d = self.api.solve_task(row,B,dict(этап=2),wrong)
        self.assertEqual(d['status'],'changed')
        self.assertEqual(self.api.skill(d['episode'])['status'],'no_skill')

    def test_external_confirmation_cannot_follow_the_skill(self):
        witness = Reference('внешний',panel('аб'),independent=True,current=True,paired=True)
        a = self.solve('А','аб',reference=witness)
        self.assertEqual(a['external'],'matched')
        other = self.solve('Б','аб',s=B)
        self.assertEqual(other['external'],'not_requested')
        self.assertTrue(other['proposal']['reused'])
        new = self.start('В',panel('аб'),B)
        d = self.api.solve_task(new,B,dict(этап=2),panel('аб'),reference=replace(witness,read=panel('ав')))
        self.assertEqual(d['status'],'reference_conflict')
        self.assertEqual(self.api.skill(d['episode'])['status'],'no_skill')

    def test_old_suggestion_first_requires_local_discovery(self):
        seq = ('а',('в','г','д'),'б')
        rig = panel(seq)
        a = self.solve('А',seq,simultaneous=ACT)
        source = a['skill']
        self.assertGreater(a['joint_checks'],1)
        other = self.start('Б',rig,B,ACT[::-1])
        self.assertEqual(self.api.plan_task(other,B,dict(этап=3))['status'],'no_plan')
        def reversed_ports(q):
            converted = tuple(tuple(reversed(t)) if type(t) is tuple else t for t in q.ticks)
            return replace(rig(replace(q,actions=converted,groups=())),applied=q.ticks)
        d = self.api.solve_task(other,B,dict(этап=3),reversed_ports,simultaneous=ACT[::-1],checks=1)
        self.assertEqual(d['status'],'verified_on_copy')
        self.assertEqual(d['joint_checks'],1)
        self.assertEqual(d['attempts'][0]['selected']['suggested_by'],source)
        self.assertEqual(d['proposal']['ticks'],['а',['д','г','в'],'б'])
        self.assertEqual(d['proposal']['reused'],3)
        self.assertEqual(self.api.skill(d['episode'])['skill']['dependencies'],[source])

    def test_hint_never_enables_a_disabled_group(self):
        seq = ('а',('в','г','д'),'б')
        self.solve('А',seq,simultaneous=ACT)
        visits = []
        def observe(q):
            visits.extend(t for t in q.ticks if type(t) is tuple)
            return panel(seq)(q)
        for enabled in ((),ACT[:3]):
            row = self.start('Б',observe,B)
            p = self.api.plan_task(row,B,dict(этап=3),simultaneous=enabled)
            self.assertFalse(p['suggestions'])
            d = self.api.solve_task(row,B,dict(этап=3),observe,simultaneous=enabled,attempts=1,limit=3)
            self.assertNotEqual(d['status'],'verified_on_copy')
            self.assertTrue(all(set(t)<=set(enabled) for t in visits))

    def test_false_hint_limited_then_revoked(self):
        seq = ('а',('в','г','д'),'б')
        a = self.solve('А',seq,simultaneous=ACT)
        rig = panel(('а',ACT,'б'))
        row = self.start('Б',rig,B)
        d = self.api.solve_task(row,B,dict(этап=3),rig,simultaneous=ACT,checks=1)
        self.assertEqual(d.get('reason'),'joint_check_limit')
        self.assertIsNone(d['attempts'][0]['selected'])
        self.assertTrue(self.api.withdraw_skill(a['skill'],'неактуально'))
        no = self.api.continue_task(d['episode'],B,self.fail)
        self.assertEqual(no['status'],'skill_unavailable')
        self.assertEqual(no['spent'],0)

    def test_unrelated_withdrawal_cannot_block_a_pending_survey(self):
        a = self.solve('А','аб')
        rig = panel(('а',('в','г','д'),'б'))
        row = self.start('Б',rig,B)
        d = self.api.solve_task(row,B,dict(этап=3),rig,simultaneous=ACT,budget=30,via=[dict(этап=1)])
        self.assertEqual(d['status'],'budget')
        self.api.withdraw_skill(a['skill'],'другая задача')
        self.solve('Позднее',('а',('в','г','д'),'б'),simultaneous=ACT)
        new = self.api.continue_task(d['episode'],B,rig)
        self.assertEqual(new['status'],'verified_on_copy')
        self.assertEqual(new['attempts'][0]['reused'],6)
        self.assertNotIn('suggested_by',new['attempts'][0]['selected'])

    def test_request_validation_and_no_silent_fallback(self):
        row = self.start('Узел',panel('а'))
        self.assertEqual(self.api.solve_task(row,S,dict(этап=1),self.fail,skills=['нет'])['status'],
                         'skill_unavailable')
        for bad in (4,'id',[1],['x','x'],['']):
            with self.assertRaises(ValueError):
                self.api.plan_task(row,S,dict(этап=1),skills=bad)

    def test_dialogue_and_original_shape(self):
        book = self.api.memory
        image = visual(encode(dict(seed=0,parts=[
            ['box',x,0,0,.03,.35,.55,0,0,0] for x in (-1,1,0,0)])))
        subject = book.remember(dict(kind='display',attempt='A',geometry=image['geometry']),'Лад',visual=image)
        book.add(subject,'name',dict(text='Лад'))
        saved = book.get(subject)
        c = Conversation(self.folder)
        self.assertIn('различаю',c.intent('Изучи поведение «Лад»'))
        self.assertIn('пока нет навыка',c.intent('Какой навык ты запомнил для «Лад»?'))
        self.assertIn('Проверил всю',c.intent('Проверь, как открыть и закрыть проход в «Лад»'))
        self.assertIn('Проверенный путь',c.intent('Какой навык ты запомнил для «Лад»?'))
        self.assertIsNone(c.intent('Проверь навык на копии «Лад»?'))
        self.assertIn('весь путь',c.intent('Проверь навык на копии «Лад»'))
        self.assertIn('Прежних навыков',c.intent('Из чего состоит навык для «Лад»?'))
        self.assertIsNone(c.intent('Отзови навык для «Лад»?'))
        self.assertIn('сохранил',c.intent('Отзови навык для «Лад»'))
        self.assertIn('Отозван',Conversation(self.folder).intent('Какой навык ты запомнил для «Лад»?'))
        self.assertEqual(book.get(subject),saved)
