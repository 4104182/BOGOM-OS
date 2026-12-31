# SPDX-License-Identifier: AGPL-3.0-only
"""Происхождение занятия и доступность прежнего опыта после отказа."""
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
from inner_practice import selection
from semantic_dialogue import Conversation

S = Scope('плата','рама','стол','схема','шкала','старт','такт')
B = replace(S,body='Б')
PAIRS = tuple(map(tuple,('ав','ба')))


def board(pair=(),mark=1):
    def read(q):
        frames = [dict(x=0)]
        for i in range(len(q.ticks)):
            on = i>0 and q.ticks[i-1:i+1]==pair
            frames.append(dict(x=mark if on else frames[-1]['x']))
        return Trace(q.ticket,q.scope,q.root,q.ticks,tuple(frames),True,True,True,True)
    return read



class Selection(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.api = Intelligence.inner_world(self.root)
        def learn(title,scope,rig,depth):
            return self.api.learn(title,scope,tuple('абв'),rig,roots=('срез','проекция'),
                                  depth=depth,budget=4096)['episode']
        self.old = [learn('Опыт '+str(i),B,board(p),1) for i,p in enumerate(PAIRS)]
        self.ep = learn('Щит',S,board(),0)

    def test_incomplete_legacy_is_not_credited(self):
        for proposal in [{},{'choice':'forecast'},{'menu_source':'other'}]:
            self.assertEqual(selection(proposal),'unknown')
        self.assertEqual(selection({'required':['а']}),'required')
        self.assertEqual(selection({'reason':{'request':'задача'}}),'question')

    def test_inherited_restrictions_and_required_check(self):
        ep = self.ep
        for options in [dict(programs=[tuple('аа'),tuple('бб')]),dict(required=('в',)),{}]:
            ep = self.api.practice(ep,S,board(),budget=6,**options)['episode']
        log = Intelligence.inner_world(self.root).practice_history(ep,S)
        self.assertEqual(log['selections'],dict(restricted=2,required=1))
        self.assertEqual([x['topic'] for x in log['records']],list('авб'))
        self.assertTrue(log['latest'])
        self.assertIsNone(self.api.explain_session(ep,S)['explanation']['automatic_topic'])

    def test_actual_plan_distinct_from_reinterpretation(self):
        a = self.api.practice(self.ep,S,board(),budget=8)
        b = self.api.practice(a['episode'],S,board(),required=('б',),budget=4)
        ep = b['episode']
        self.assertFalse(self.api.practice_history(a['episode'],S)['latest'])
        self.assertEqual(self.api.explain_session(a['episode'],S)['status'],'superseded')
        before = self.api.memory.get(ep)
        e = self.api.explain_session(ep,S,budget=6)['explanation']
        self.assertEqual(e['selections'],{'automatic':1,'required':1})
        self.assertEqual((e['topic'],e['previous_source']),('б','required'))
        self.assertEqual((e['from_automatic']['first'],e['automatic_topic']),('а','а'))
        self.assertEqual(e['from_automatic']['resolved'],e['actual']['resolved'])
        self.assertEqual(before,self.api.memory.get(ep))
        d = self.api.run_session(ep,S,board(),budget=6)
        self.assertEqual(d['steps'][0]['word'],list('ба'))
        self.assertEqual(self.api.practice_history(d['episode'],S)['selections'],
                         {'automatic':2,'required':1})

    def test_required_probe_changes_knowledge(self):
        a = self.api.practice(self.ep,S,board(),required=PAIRS[0],budget=6)
        ep = a['episode']
        e = self.api.explain_session(ep,S,budget=6)['explanation']
        self.assertEqual(e['topic'],'б')
        self.assertEqual(e['from_automatic']['first'],'б')
        self.assertNotIn(list(PAIRS[0]),self.api.plan_session(ep,S)['programs'])
        self.assertIsNone(e['automatic_topic'])

    def test_constrained_bank_and_menu(self):
        a = self.api.study(self.ep,S,board(),examples=[self.old[0]])
        b = self.api.run_session(a['episode'],S,board(),programs=[PAIRS[1]])
        log = self.api.practice_history(b['episode'],S)
        self.assertEqual(log['selections'],{'restricted':2})
        self.assertEqual([r['role'] for r in log['records']],['study','study'])

    def test_question_and_verification_have_same_request(self):
        deferred = self.api.defer_task(self.ep,S,dict(x=1))
        d = self.api.learn_for_tasks(self.ep,S,board(PAIRS[0]),examples=[self.old[0]])
        self.assertEqual(d['status'],'resolved')
        records = self.api.practice_history(d['episode'],S)['records']
        self.assertEqual([r['selection'] for r in records],['question','mission'])
        self.assertEqual([r['request'] for r in records],[deferred['request']]*2)
        self.assertEqual(records[0]['topic'],'а')

    def test_no_reset_does_not_restore_last_choice(self):
        prior = self.api.practice(self.ep,S,board(),required=('а',),budget=4)['episode']
        def bad(q):
            return replace(board()(q),reset=False)
        failed = self.api.run_session(prior,S,bad)
        self.assertEqual(failed['status'],'no_reset')
        reopened = Intelligence.inner_world(self.root)
        self.assertFalse(reopened.practice_history(prior,S)['latest'])
        self.assertEqual(reopened.explain_session(prior,S)['status'],'superseded')
        current = reopened.latest('Щит')
        self.assertEqual(current['status'],'no_reset')
        self.assertNotIn('explanation',reopened.explain_session(current['episode'],S))
        self.assertNotIn('selections',reopened.practice_history(current['episode'],S))
        self.assertEqual(reopened.run_session(current['episode'],S,self.fail)['spent'],0)

    def test_dialogue_after_new_episode(self):
        a = self.api.practice(self.ep,S,board(),budget=8)
        b = self.api.practice(a['episode'],S,board(),required=('б',),budget=4)
        c = Conversation(self.root)
        summary = c.intent('Кто выбирал занятия в модели «Щит»?')
        self.assertIn('собственному списку — 1',summary)
        self.assertIn('обязательных упражнений — 1',summary)
        detail = c.intent('Почему выбрал эту тему в модели «Щит», бюджет 6, смена 0?')
        self.assertIn('обязательным',detail)
        self.assertIn('начал бы с «а»',detail)
        self.assertEqual(self.api.latest('Щит')['episode'],b['episode'])
