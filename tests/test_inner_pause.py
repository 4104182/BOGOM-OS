# SPDX-License-Identifier: AGPL-3.0-only
"""История выбора и свежая проверка после возврата."""
from dataclasses import replace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/path) for path in (
    'BOGOM-CORE/v2','BOGOM-INTELLIGENCE','BOGOM-INTELLIGENCE/gpu/text3d','BOGOM-MOTION')]

from intelligence import Intelligence
from information_memory import Scope
from inner_goals import Reference
from inner_memory import Trace
from inner_pause import cover
from semantic_dialogue import Conversation

S = Scope('плата','рама','стол','схема','шкала','старт','такт')


def board(pair=None):
    def read(q):
        frames = [dict(x=0)]
        for i in range(len(q.ticks)):
            effect = i and q.ticks[i-1:i+1]==pair
            frames.append(dict(x=1 if effect else frames[-1]['x']))
        return Trace(q.ticket,q.scope,q.root,q.ticks,tuple(frames),True,True,True,True)
    return read


def control(read=None):
    return Reference('итог',read or board(),True,True,True)


class AfterPause(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.api = Intelligence.inner_world(self.root)
        def learn(title,scope,rig,depth):
            return self.api.learn(title,scope,tuple('абв'),rig,roots=('срез','проекция'),
                                  depth=depth,budget=4096)['episode']
        self.ids = [learn('Архив '+p,replace(S,body='Б'),board(tuple(p)),1) for p in ('аб','ба')]
        start = learn('Пульт',S,board(),0)
        self.ep = self.api.practice(start,S,board(),required=('б',),budget=4)['episode']
        self.kw = dict(examples=self.ids,budget=6)

    def save(self):
        d = self.api.bookmark_session(self.ep,S,**self.kw)
        self.assertEqual(d['status'],'saved')
        return d['bookmark']

    def test_idle_time_is_not_evidence(self):
        self.assertEqual(self.api.review_pause(self.ep,S)['status'],'no_bookmark')
        token = self.save()
        row = self.api.memory.get(self.ep)
        stamp = row.active('inner_pause')[0].when
        self.assertEqual(self.api.bookmark_session(self.ep,S,**self.kw)['status'],'already_saved')
        for ns in [0,1,3650*86400*10**9,-1]:
            with patch('time.time_ns',return_value=stamp+ns):
                d = Intelligence.inner_world(self.root).review_pause(self.ep,S)
                self.assertEqual(d['bookmark'],token)
                self.assertEqual(d['elapsed_ns'],ns if ns>=0 else None)
                self.assertTrue(d['same_topic'] and d['same_word'] and d['same_model'])
                self.assertFalse(d['observed'] or d['executable'])
                self.assertIsNone(d['interest'])
        self.assertEqual(self.api.memory.get(self.ep),row)

    def test_intervening_practice_recalculates(self):
        self.save()
        later = self.api.practice(self.ep,S,board(),required=('а',),budget=4)['episode']
        self.assertEqual(self.api.review_pause(self.ep,S)['status'],'superseded')
        info = self.api.review_pause(later,S)
        self.assertEqual((info['before'],info['after'],info['intervening']),(list('ба'),list('аб'),1))
        self.assertFalse(info['same_topic'])
        self.assertTrue(info['same_examples'] and info['same_model'])
        out = self.api.resume_session(later,S,board(),reference=control(),budget=21)
        self.assertEqual(out['practice']['word'],info['after'])
        self.assertEqual(out['practice']['proposal']['pause']['before'],info['before'])
        self.assertEqual(out['cost'],21)
        log = self.api.practice_history(out['episode'],S)
        self.assertEqual(log['selections'],dict(restricted=1,required=2))
        self.assertFalse(out['executable'])
        self.assertEqual(self.api.resume_session(out['episode'],S,self.fail)['status'],'no_bookmark')

    def test_same_choice_can_require_more_evidence(self):
        self.save()
        ep = self.api.practice(self.ep,S,board(),required=tuple('вв'),budget=6)['episode']
        info = self.api.review_pause(ep,S)
        self.assertEqual(info['minimum'],24)
        self.assertEqual(cover({(),('а',),('а','в'),('б',),('б','в')},tuple('ава')),[('б','в')])
        self.assertEqual(cover({(),('в',)},tuple('ва')),[])

    def test_budget_and_independent_control_before_observation(self):
        self.save()
        read = board()
        original = self.api.memory.get(self.ep)
        for ref,why in [(None,'not_requested'),(control(read),'shared_source'),
                        (replace(control(),root='Срез'),'shared_source'),
                        (replace(control(),independent=False),'dependent'),
                        (replace(control(),paired=False),'unpaired'),(replace(control(),current=False),'expired')]:
            d = self.api.resume_session(self.ep,S,read,reference=ref)
            self.assertEqual((d['external'],d['status'],d['spent']),(why,'reference_unverified',0))
        result = self.api.resume_session(self.ep,S,self.fail,reference=control(),budget=20)
        self.assertEqual((result['status'],result['needed'],result['spent']),('budget',21,0))
        for b in (-1,True,8193):
            with self.assertRaises(ValueError):
                self.api.resume_session(self.ep,S,self.fail,budget=b)
        self.assertEqual(original,self.api.memory.get(self.ep))

    def test_switch_fee(self):
        ep = self.api.practice(self.ep,S,board(),required=('в',),budget=4)['episode']
        self.api.bookmark_session(ep,S,switch_cost=3,budget=9)
        self.assertEqual(self.api.review_pause(ep,S)['minimum'],24)
        self.assertEqual(self.api.resume_session(ep,S,self.fail,reference=control(),budget=23)['status'],'budget')
        d = self.api.resume_session(ep,S,board(),reference=control(),budget=24)
        self.assertEqual((d['spent'],d['fee'],d['cost']),(21,3,24))

    def test_external_check_also_on_unexpected_effect(self):
        self.save()
        calls = []
        def independent(q):
            calls.append(q.actions)
            item = self.api.memory.get(q.episode)
            self.assertIn('inner_intention',[r.kind for r in item.events])
            self.assertEqual(item.events[-1].kind,'inner_reference_plan')
            return board(tuple('ба'))(q)
        d = self.api.resume_session(self.ep,S,board(tuple('ба')),reference=control(independent))
        self.assertEqual(calls,[('а',),('в',),('б','а')])
        self.assertEqual(d['status'],'revised')
        self.assertEqual(d['practice']['external'],'matched')
        self.assertEqual(d['practice']['replayed'],2)
        self.assertGreater(d['spent'],21)
        self.assertEqual(self.api.review_pause(d['episode'],S)['status'],'no_bookmark')

    def test_new_action_conflict_does_not_restore_last_choice(self):
        self.save()
        d = self.api.resume_session(self.ep,S,board(tuple('ба')),reference=control())
        self.assertEqual(d['status'],'reference_conflict')
        self.assertFalse(d['practice']['checked'])
        self.assertEqual(d['spent'],21)
        other = Intelligence.inner_world(self.root)
        self.assertEqual(other.latest('Пульт')['status'],'reference_conflict')
        self.assertEqual(other.resume_session(self.ep,S,self.fail)['status'],'superseded')
        self.assertEqual(other.recall(self.ep,S)['status'],'model')

    def test_prior_effect_changed(self):
        self.save()
        calls = []
        def changed(q):
            calls.append(q.actions)
            r = board()(q)
            return replace(r,frames=({'x':0},{'x':1}))
        d = self.api.resume_session(self.ep,S,changed,reference=control(lambda q:changed(q)))
        self.assertEqual(d['status'],'inconsistent')
        self.assertEqual(d['spent'],6)
        self.assertEqual(calls,[('а',)]*3)

    def test_broken_reset_and_changed_scope(self):
        self.save()
        for attr in S.__dict__:
            d = self.api.resume_session(self.ep,replace(S,**{attr:'другое'}),self.fail)
            self.assertEqual((d['status'],d['spent']),('changed',0))
        d = self.api.resume_session(self.ep,S,lambda q:replace(board()(q),reset=False),reference=control())
        self.assertEqual((d['status'],d['spent']),('no_reset',2))
        self.assertEqual(self.api.review_pause(d['episode'],S)['status'],'no_reset')

    def test_question_first(self):
        self.save()
        self.api.defer_task(self.ep,S,dict(x=1))
        self.assertEqual(self.api.resume_session(self.ep,S,self.fail)['status'],'task_pending')

    def test_old_source_withdrawn_before_or_during_return(self):
        self.save()
        def invalid(q):
            self.api.withdraw(self.ids[1],'спорные сведения')
            return board()(q)
        d = self.api.resume_session(self.ep,S,board(),reference=control(invalid))
        self.assertEqual((d['status'],d['spent']),('basis_changed',6))

    def test_old_source_withdrawn_with_other_options_left(self):
        self.api.bookmark_session(self.ep,S)
        self.api.withdraw(self.ids[1],'источник')
        self.assertEqual(self.api.plan_session(self.ep,S)['status'],'planned')
        self.assertEqual(self.api.resume_session(self.ep,S,self.fail)['status'],'basis_changed')

    def test_dialogue_requires_command(self):
        c = Conversation(self.root)
        cmd = 'Запомни выбор занятия в модели «Пульт», бюджет 6, смена 0'
        ask = 'Что выберешь после перерыва в модели «Пульт»?'
        c.intent(cmd+'?')
        self.assertIn('Нет сохранённого выбора',c.intent(ask))
        self.assertIn('Сохранил выбор',c.intent(cmd))
        self.assertIn('Снова выбрал бы',Conversation(self.root).intent(ask))
        self.assertIn('независимым контролем',c.intent(ask))
        self.assertEqual(self.api.latest('Пульт')['episode'],self.ep)

    def fill_recent(self):
        for i in range(32):
            d = self.api.learn('Чужая задача '+str(i),replace(S,subject='деталь '+str(i)),tuple('абв'),
                               board(),roots=('срез','проекция'),depth=0,budget=128)
            self.assertEqual(d['status'],'model')
        self.assertEqual(self.api.plan_session(self.ep,S)['status'],'no_alternative')

    def test_return_recovers_sources_without_using_the_old_choice(self):
        self.api.bookmark_session(self.ep,S,budget=6)
        self.fill_recent()
        old = self.api.review_pause(self.ep,S)
        self.assertTrue(old['same_word'] and old['recalled'])
        answer = Conversation(self.root).intent('Что выберешь после перерыва в модели «Пульт»?')
        self.assertIn('сохранённым ссылкам',answer)
        ep = self.api.practice(self.ep,S,board(),required=('а',),budget=4)['episode']
        new = self.api.review_pause(ep,S)
        self.assertTrue(new['recalled'])
        self.assertFalse(new['same_word'])
        self.assertEqual(self.api.resume_session(ep,S,self.fail)['status'],'reference_unverified')
        d = self.api.resume_session(ep,S,board(),reference=control(),budget=21)
        self.assertEqual(d['practice']['word'],list('аб'))
        self.assertEqual(self.api.practice_history(d['episode'],S)['records'][-1]['selection'],'restricted')

    def test_superseded_source_during_recovered_check(self):
        self.api.bookmark_session(self.ep,S,budget=6)
        self.fill_recent()
        def replace_example(q):
            self.api.practice(self.ids[0],replace(S,body='Б'),board(tuple('аб')),required=('а',),budget=4)
            return board()(q)
        d = self.api.resume_session(self.ep,S,board(),reference=control(replace_example))
        self.assertEqual((d['status'],d['spent']),('basis_changed',6))

    def test_recalled_sources_must_still_be_current(self):
        self.api.bookmark_session(self.ep,S,budget=6)
        self.api.practice(self.ids[0],replace(S,body='Б'),board(tuple('аб')),required=('а',),budget=4)
        self.fill_recent()
        d = self.api.resume_session(self.ep,S,self.fail)
        self.assertEqual((d['status'],d['spent']),('basis_changed',0))
