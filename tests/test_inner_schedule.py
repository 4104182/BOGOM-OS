# SPDX-License-Identifier: AGPL-3.0-only
"""План нескольких вопросов, стоимость изменения начала и пересмотр."""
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
from inner_schedule import compare, shortlist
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


class Session(TestCase):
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

    def test_batch_beats_immediate_gain(self):
        p = self.api.plan_session(self.ep,S,budget=12,switch_cost=4)
        scores = p['comparison']
        self.assertEqual(p['disputed'],18)
        self.assertEqual(scores['plan']['resolved'],7)
        self.assertEqual(scores['single']['resolved'],5)
        self.assertEqual(scores['free']['resolved'],8)
        self.assertEqual(scores['plan']['selected'],[list('аа'),list('аб')])
        self.assertLess(p['resolved'],scores['single']['resolved'])
        self.assertFalse(p['executable'] or p['observed'] or p['localised'])
        self.assertTrue(p['conditional'])

    def test_hard_step_limit_changes_first_question(self):
        p = self.api.plan_session(self.ep,S,budget=12,steps=1,switch_cost=4)
        self.assertEqual(p['selected'],[list('вб')])
        saved = self.api.memory.get(self.ep)
        def check(q):
            proposal = self.api.memory.get(q.episode).active('inner_intention')[0].data['proposal']
            self.assertEqual(proposal,p)
            self.assertEqual(q.ticks,tuple('вб'))
            return board()(q)
        result = self.api.run_session(self.ep,S,check,budget=12,steps=1,switch_cost=4)
        self.assertEqual((result['status'],result['spent']),('step_limit',6))
        self.assertEqual(self.api.memory.get(self.ep),saved)

    def test_pay_for_switch_after_reopening(self):
        a = self.api.run_session(self.ep,S,board(),budget=12,switch_cost=4)
        self.assertEqual([x['word'] for x in a['steps']],[list('аа'),list('аб')])
        reopened = Intelligence.inner_world(self.root)
        d = reopened.run_session(a['episode'],S,self.fail,budget=9,switch_cost=4)
        self.assertEqual((d['status'],d['next_plan']['needed'],d['cost']),('budget',10,0))
        b = reopened.run_session(a['episode'],S,board(),budget=10,switch_cost=4)
        self.assertEqual((b['spent'],b['fees'],b['cost']),(6,4,10))
        proposal = reopened.recall(b['episode'])['practice']['proposal']
        self.assertEqual((proposal['previous'],proposal['budget'],proposal['limit']),('а',6,10))
        self.assertEqual(proposal['comparison']['stay']['resolved'],0)
        self.assertEqual(proposal['comparison']['plan']['resolved'],5)
        self.assertEqual(reopened.plan_session(self.ep,S)['status'],'superseded')

    def test_exhaustion_and_no_replay(self):
        a = self.api.run_session(self.ep,S,board(),budget=32,switch_cost=4,steps=6)
        self.assertEqual((a['status'],a['spent'],a['fees']),('no_alternative',24,8))
        b = self.api.run_session(a['episode'],S,self.fail)
        self.assertEqual((b['steps'],b['cost']),([],0))
        history = self.api.practice_history(a['episode'],S)
        self.assertEqual(history['attempts'],4)
        self.assertTrue(all(r['role']=='study' for r in history['records']))

    def test_revision_and_unexpected_stop(self):
        result = self.api.run_session(self.ep,S,board(tuple('вб'),7),budget=1024)
        self.assertEqual((result['status'],len(result['steps'])),('unexpected',1))
        self.assertGreater(result['spent'],6)
        r = self.api.recall(result['episode'],S)
        self.assertEqual(r['practice']['matched'],[])
        self.assertTrue(r['practice']['refuted'])
        self.assertEqual(self.api.recall(self.ep,S)['model']['frames'],[dict(x=0)])

    def test_expected_change_needs_separate_assessment(self):
        pair = tuple('вб')
        result = self.api.run_session(self.ep,S,board(pair),budget=1024)
        self.assertEqual(result['status'],'no_alternative')
        self.assertEqual(len(result['steps']),1)
        self.assertIsNone(self.api.recall(result['episode'])['practice']['utility'])
        ref = Reference('контроль',board(pair),True,True,True)
        d = self.api.assess_study(result['episode'],S,board(pair),reference=ref)
        self.assertEqual(d['status'],'assessed')
        self.assertGreater(d['progress']['score']['count'],0)
        self.assertFalse(d['executable'])

    def test_overspend_is_not_hidden_by_revision(self):
        a = self.api.practice(self.ep,S,board(),required=tuple('аа'),budget=6)
        b = self.api.run_session(a['episode'],S,board(tuple('вб')),programs=[tuple('вб')],
                                 switch_cost=4,budget=10)
        self.assertEqual((b['status'],b['spent'],b['fees'],b['cost']),('budget',6,4,10))
        self.assertEqual(self.api.recall(b['episode'])['practice']['checked'],1)
        c = self.api.resume(b['episode'],S,board(tuple('вб')),budget=512)
        self.assertEqual(c['status'],'model')

    def test_bad_path_stops_first_reading(self):
        def wrong(q):
            return replace(board()(q),same_path=False)
        d = self.api.run_session(self.ep,S,wrong)
        self.assertEqual((d['status'],d['spent'],len(d['steps'])),('path_unverified',3,1))

    def test_wrong_context_or_withdrawal(self):
        self.assertEqual(self.api.run_session(self.ep,B,self.fail)['status'],'changed')
        self.api.withdraw(self.old[0],'отзыв')
        self.assertEqual(self.api.run_session(self.ep,S,self.fail,examples=self.old)['status'],
                         'example_unavailable')
        self.api.withdraw(self.ep,'отзыв текущего')
        self.assertEqual(self.api.run_session(self.ep,S,self.fail)['status'],'withdrawn')

    def test_no_hypothesis_and_no_admissible_question(self):
        self.assertEqual(self.api.plan_session(self.ep,S,examples=[])['status'],'no_alternative')
        self.assertEqual(self.api.plan_session(self.ep,S,programs=[tuple('бб')])['status'],'no_separator')
        self.assertEqual(self.api.plan_session(self.ep,S,budget=5)['needed'],6)

    def test_same_menu_changes_with_memory(self):
        options = [tuple('аа'),tuple('аб'),tuple('ба')]
        a = self.api.plan_session(self.ep,S,programs=options,budget=12,switch_cost=4)
        d = self.api.practice(self.ep,S,board(),required=tuple('аа'),budget=6)
        b = self.api.plan_session(d['episode'],S,programs=options,budget=12,switch_cost=4)
        self.assertNotEqual(a['selected'],b['selected'])
        self.assertEqual(b['previous'],'а')
        self.assertNotIn(list('аа'),b['programs'])

    def test_pending_question_precedes_free_study(self):
        self.api.defer_task(self.ep,S,dict(x=1))
        self.assertEqual(self.api.run_session(self.ep,S,self.fail)['status'],'task_pending')
        self.assertEqual(self.api.plan_inquiry(self.ep,S)['status'],'planned')

    def test_validation(self):
        for args in [dict(horizon=5),dict(horizon=True),dict(switch_cost=True),
                     dict(switch_cost=-1),dict(switch_cost=8193),dict(steps=0),dict(steps=13),
                     dict(budget=False),dict(programs=[()]),dict(programs=[('я',)]),
                     dict(programs=[tuple('абв')]),dict(programs=['а']),dict(programs=[('а',)]*2)]:
            with self.assertRaises(ValueError):
                self.api.plan_session(self.ep,S,**args)
        with self.assertRaises(ValueError):
            self.api.run_session(self.ep,S,None)

    def test_dialogue_read_only_and_price(self):
        c = Conversation(self.root)
        answer = c.intent('Почему такой порядок занятий в модели «Щит», бюджет 12, смена 4?')
        self.assertIn('а, затем а',answer)
        self.assertIn('7 из 18',answer)
        self.assertIn('до 8192',c.intent('Как спланируешь занятия в модели «Щит», бюджет 9999, смена 0?'))
        self.assertIsNone(c.intent('Проведи занятия в модели «Щит»?'))
        self.assertEqual(self.api.latest('Щит')['episode'],self.ep)


class Choices(TestCase):
    def test_zero_immediate_value_may_require_two_answers(self):
        a,b = ('а',),('б',)
        target = ('ц','ц')
        rows = {str(i):{a:i//2,b:i%2,target:int(i in (1,2))} for i in range(4)}
        self.assertEqual(compare(rows,[target],[a,b],None,8,1)['needed'],9)
        c = compare(rows,[target],[a,b],None,9,1)
        self.assertEqual((c['single']['resolved'],c['plan']['resolved']),(0,1))
        self.assertEqual(c['plan']['switches'],1)

    def test_equivalent_probes_can_have_different_prices(self):
        a,b = ('а',),('б',)
        rows = {'x':{a:1,b:1,a+a:1},'y':{a:0,b:0,a+a:0}}
        w,n = shortlist(rows,set(),3,None)
        self.assertEqual((n,w),(2,[a,b]))
        self.assertEqual(compare(rows,[a+a],w,'б',4,3)['plan']['selected'],[['б']])
