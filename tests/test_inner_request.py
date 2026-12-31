# SPDX-License-Identifier: AGPL-3.0-only
"""Просьба, адресат и отдельный выбор модели."""
from dataclasses import fields, replace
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
from semantic_dialogue import Conversation

from inner_request import RequestOrigin, RequestWitness

S=Scope('плата','рама','стол','схема','шкала','старт','такт')
ROOTS=('проекция','срез')

def slider(q):
    i=0
    frames=[dict(x=0)]
    for action in q.actions:
        i=max(0,min(i+(1 if action=='плюс' else -1),6))
        frames.append(dict(x=i))
    return Trace(q.ticket,q.scope,q.root,q.ticks,tuple(frames),reset=True,linked=True,at_outcome=True,same_path=True)

def line(a):
    d=a.learn('Ряд',S,('плюс','минус'),slider,roots=ROOTS)
    assert d['status']=='model'
    return d['episode']
def example(e):
    src = RequestOrigin('м1','Ира','Лев','первый','сообщение',True)
    check = RequestWitness(e,S,'м1','Ира','Лев','первый','сообщение',{'x':1},'пост',True,True,True)
    return src,check

class Requests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.api=Intelligence.inner_world(self.folder)
        self.e=line(self.api)
        self.o,self.w=example(self.e)

    def save(self,goal=1,**change):
        row=self.api.record_request(self.e,S,dict(x=goal),replace(self.o,**change))
        self.assertEqual(row['status'],'recorded')
        return row['request']

    def review(self,token,**values):
        return self.api.review_request(self.e,S,token,actor='Лев',witness=replace(self.w,**values))

    def test_choice_is_unchanged(self):
        prior=self.api.choose_goal(self.e,S)
        self.assertEqual(prior['chosen']['goal'],dict(x=3))
        for n,i in enumerate((1,3,7)):
            token=self.save(i,message=str(n))
            snap=self.api.memory.get(self.e)
            d=self.review(token,message=str(n),goal={'x':i})
            self.assertEqual(d['status'],'addressed')
            self.assertIs(d['comparison']['same_actions'],[False,True,None][n])
            self.assertEqual(d['comparison']['free']['goal'],prior['chosen']['goal'])
            self.assertEqual(d['proposal'] is None,i==7)
            if d['proposal']:
                self.assertEqual(d['proposal']['actions'],['плюс']*i)
            self.assertIsNone(d['interest'])
            self.assertFalse(d['executable'] or d['adopted'] or d['observed'] or d['spent'])
            self.assertEqual(snap,self.api.memory.get(self.e))
            self.assertEqual(prior,self.api.choose_goal(self.e,S))
            self.assertEqual(self.api.plan_return(self.e,S)['status'],'empty')

    def test_copies_and_conflicting_replay(self):
        token=self.save()
        snap=self.api.memory.get(self.e)
        same=self.api.record_request(self.e,S,dict(x=1),self.o)
        self.assertEqual((same['status'],same['request']),('already_recorded',token))
        for prop,value in [('author','Вера'),('recipient','Глеб'),('conversation','другой'),('linked',False)]:
            conflict=self.api.record_request(self.e,S,dict(x=1),replace(self.o,**{prop:value}))
            self.assertEqual(conflict['status'],'message_conflict')
        self.assertEqual(self.api.record_request(self.e,S,dict(x=3),self.o)['status'],'message_conflict')
        self.assertEqual(snap,self.api.memory.get(self.e))
        another=self.save(author='Вера',message='м2')
        channel=self.save(source='второй')
        self.assertEqual(len({token,another,channel}),3)
        self.assertEqual(self.review(channel)['status'],'wrong_event')
        self.assertEqual(self.review(channel,source='второй')['status'],'addressed')
        self.assertEqual(len(self.api.request_history(self.e,S)['requests']),3)

    def test_binding_of_all_fields(self):
        token=self.save()
        bad=[dict(scope=replace(S,**{f.name:'подмена'})) for f in fields(S)]
        bad+=[dict(episode='подмена'),dict(message='подмена'),dict(author='подмена'),
              dict(recipient='подмена'),dict(conversation='подмена'),dict(goal=dict(x=2)),
              dict(goal=dict(x=True)),dict(source='подмена')]
        for wrong in bad:
            d=self.review(token,**wrong)
            self.assertEqual(d['status'],'wrong_event')
            self.assertFalse(d['addressed'])
            self.assertIsNone(d['proposal'])
        self.assertEqual(self.api.review_request(self.e,S,token)['status'],'unverified')
        self.assertEqual(self.api.review_request(self.e,S,token,actor='Ира',witness=self.w)['status'],'other_recipient')
        for data,status in [(dict(current=False),'stale'),(dict(present=1),'absent'),
                            (dict(independent=False),'shared_source'),(dict(root='СООБЩЕНИЕ'),'shared_source'),
                            (dict(root=ROOTS[0]),'shared_source'),(dict(goal=None),'invalid')]:
            self.assertEqual(self.review(token,**data)['status'],status)
        self.assertEqual(self.review(token)['status'],'addressed')

    def test_cannot_infer_a_person_from_a_message(self):
        token=self.save(linked=False)
        self.assertEqual(self.review(token)['status'],'unbound')
        self.assertFalse(self.review(token)['attributed'])
        self.assertEqual(self.api.record_request(self.e,S,dict(x=1),self.o)['status'],'message_conflict')
        self.assertNotIn('Ира',Conversation(self.folder).intent('Чья просьба в модели «Ряд»?'))

    def test_selective_withdrawal(self):
        one=self.save()
        two=self.save(message='м2',author='Вера')
        snap=self.api.memory.get(self.e)
        def cancel(author='Ира',conversation='первый'):
            return self.api.withdraw_request(self.e,S,one,author=author,conversation=conversation)['status']
        self.assertEqual(cancel(author='Вера'),'wrong_origin')
        self.assertEqual(cancel(conversation='второй'),'wrong_origin')
        self.assertEqual(self.api.memory.get(self.e),snap)
        self.assertEqual(cancel(),'cancelled')
        self.assertEqual(cancel(),'already_cancelled')
        self.assertEqual(self.review(one)['status'],'cancelled')
        self.assertEqual(self.review(two,author='Вера',message='м2')['status'],'addressed')
        api=Intelligence.inner_world(self.folder)
        self.assertEqual(api.memory.get(self.e).events[:len(snap.events)],snap.events)
        self.assertEqual(api.review_request(self.e,S,one,actor='Лев',witness=self.w)['status'],'cancelled')
        self.assertEqual(api.record_request(self.e,S,dict(x=1),self.o)['state'],'cancelled')

    def test_exit_in_both_roles_and_separate_return(self):
        one=self.save()
        two=self.save(author='Яна',recipient='Ира',message='м2')
        three=self.save(author='Вера',message='м3')
        self.assertEqual(self.api.leave_conversation(self.e,S,'Ира','первый')['status'],'departed')
        self.assertEqual(self.api.leave_conversation(self.e,S,'Ира','первый')['status'],'already_departed')
        self.assertEqual(self.review(one)['status'],'departed')
        self.assertEqual(self.review(two)['status'],'departed')
        self.assertEqual(self.review(three,author='Вера',message='м3')['status'],'addressed')
        self.assertEqual(self.api.record_request(self.e,S,dict(x=2),replace(self.o,message='м4'))['status'],'departed')
        four=self.save(conversation='второй',message='м4')
        self.assertEqual(self.review(four,conversation='второй',message='м4')['status'],'addressed')
        self.assertEqual(self.review(one)['status'],'departed')

    def test_prior_snapshot_and_explicit_withdrawal(self):
        one=self.save()
        frozen=self.api.request_history(self.e,S)['requests']
        next_e=line(self.api)
        self.assertEqual(self.review(one)['status'],'superseded')
        self.assertEqual(self.api.review_request(next_e,S,one)['status'],'unknown_request')
        self.assertEqual(self.api.record_request(next_e,S,dict(x=1),self.o)['status'],'message_conflict')
        self.assertEqual(self.api.request_history(self.e,S)['requests'],frozen)
        self.api.withdraw(self.e,'утрата основания')
        prior=self.api.request_history(self.e,S)
        self.assertEqual(prior['basis'],'withdrawn')
        self.assertEqual(prior['requests'],frozen)
        self.assertEqual(self.review(one)['status'],'withdrawn')

    def test_invalid_input_and_unknown_scope(self):
        before=self.api.memory.get(self.e)
        for kwargs in [dict(author='ЛЕВ'),dict(message=''),dict(linked=1),dict(conversation='а\nб')]:
            with self.assertRaises(ValueError):
                self.save(**kwargs)
        with self.assertRaises(ValueError):
            self.api.record_request(self.e,S,dict(z=5),self.o)
        self.assertEqual(self.api.record_request(self.e,replace(S,body='Б'),dict(x=1),self.o)['status'],'changed')
        self.assertEqual(self.api.record_request('нет',S,dict(x=1),self.o)['status'],'unknown')
        self.assertEqual(self.api.withdraw_request(self.e,S,None,author='Ира',conversation='первый')['status'],'unknown_request')
        self.assertEqual(before,self.api.memory.get(self.e))

    def test_dialogue_preserves_history(self):
        c=Conversation(self.folder)
        self.assertIn('нет записанных просьб',c.intent('Чья просьба в модели «Ряд»?'))
        one=self.save()
        self.save(3,author='Лада',message='м2')
        snap=self.api.memory.get(self.e)
        self.assertIn('Уточните номер',c.intent('Чья просьба в модели «Ряд»?'))
        self.assertIn('автор — «Ира»',c.intent('Чья просьба 1 в модели «Ряд»?'))
        self.assertIn('Программы различаются',c.intent('Что меняет просьба 1 в модели «Ряд»?'))
        self.assertIn('Программы совпадают',c.intent('Что меняет просьба 2 в модели «Ряд»?'))
        self.assertEqual(snap,self.api.memory.get(self.e))
        self.api.withdraw_request(self.e,S,one,author='Ира',conversation='первый')
        self.assertIn('отозвана',Conversation(self.folder).intent('Чья просьба 1 в модели «Ряд»?'))
