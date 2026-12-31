# SPDX-License-Identifier: AGPL-3.0-only
"""Первый самостоятельный выбор в новой сцене и последующая сверка."""
from dataclasses import replace
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/path) for path in (
    'BOGOM-CORE/v2','BOGOM-INTELLIGENCE','BOGOM-INTELLIGENCE/gpu/text3d','BOGOM-MOTION')]

from intelligence import Intelligence
from information_memory import Scope
from inner_memory import Trace
from inner_scene import by_effect
from semantic_dialogue import Conversation
from semantic_memory import encode
KEYS=tuple('абв')
ROOTS=('проекция','срез')
S=Scope('плата','рама','стол','схема','шкала','старт','такт')

def board(tags,pattern=None):
    def read(q):
        frames=[dict(lamp=0,x=0)]
        for i,k in enumerate(q.ticks):
            hit=(i>=2 and q.ticks[i-2:i+1]==pattern)
            frames.append(dict(lamp=tags[k],x=1 if hit else frames[-1]['x']))
        return Trace(q.ticket,q.scope,q.root,q.ticks,tuple(frames),True,True,True,True)
    return read

def picture(api,setup,tagmap,pattern,archive):
    d=api.learn(setup.subject,setup,KEYS,board(tagmap,pattern),roots=ROOTS,
                depth=1 if archive else 0,budget=4096)
    return d['episode']

def scene(folder,tags,first,title):
    api=Intelligence.inner_world(folder)
    setup=replace(S,subject=title,event='пуск '+title,body='тело '+title)
    archive=replace(setup,subject=title+' банк',event='калибровка '+title)
    tagmap=dict(zip(KEYS,tags))
    path=(first,KEYS[(KEYS.index(first)+1)%3],first)
    picture(api,archive,tagmap,path,True)
    ep=picture(api,setup,tagmap,None,False)
    return api,setup,ep,board(tagmap)


def paired(folder,trigger='в',tags=(2,1,3)):
    api,one,e,read=scene(folder,(1,2,3),'а','Альфа')
    d=api.run_session(e,one,read,budget=8,horizon=4,steps=1)
    assert d['status']=='step_limit'
    past=d['episode']
    api,two,ep,read=scene(folder,tags,trigger,'Бета')
    return api,past,ep,two,read
kw=dict(budget=8,horizon=4,steps=1)


class Prediction(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = TemporaryDirectory()
        cls.base = Path(cls.fixture.name)/'base'
        _,cls.old,cls.ep,cls.scope,_ = paired(cls.base)

    @classmethod
    def tearDownClass(cls):
        cls.fixture.cleanup()

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)/'profile'
        shutil.copytree(self.base,self.folder)
        self.api = Intelligence.inner_world(self.folder)
        self.read = board(dict(zip(KEYS,(2,1,3))))

    def predict(self,**params):
        return self.api.predict_choice(self.ep,self.scope,self.old,**dict(kw,**params))

    def test_preview_and_observed_decision_are_separate(self):
        before = self.api.memory.get(self.ep)
        p = self.predict()
        self.assertEqual(p['predictions'],dict(name='а',effect='б',calculated='в'))
        self.assertFalse(p['observed'] or p['executable'])
        self.assertEqual(before,self.api.memory.get(self.ep))
        self.assertEqual(self.api.choice_result(self.ep,self.scope)['status'],'no_prediction')
        self.assertEqual(self.predict(save=True)['status'],'recorded')
        self.assertEqual(self.api.choice_result(self.ep,self.scope)['status'],'pending')
        self.assertEqual(self.predict(save=True)['status'],'recorded')
        self.assertEqual(self.predict(save=True,budget=9)['status'],'already_predicted')
        self.assertEqual(len(self.api.memory.get(self.ep).active('inner_choice')),1)

    def test_predicting_does_not_change_action_or_cost(self):
        other = self.folder.parent/'control'
        shutil.copytree(self.folder,other)
        self.predict(save=True)
        a = self.api.run_session(self.ep,self.scope,self.read,**kw)
        b = Intelligence.inner_world(other).run_session(self.ep,self.scope,self.read,**kw)
        self.assertEqual((a['cost'],a['steps'][0]['word']),(b['cost'],b['steps'][0]['word']))
        self.assertEqual(a['cost'],8)
        row = self.api.memory.get(self.ep).active('inner_choice')[0]
        self.assertLess(row.number,self.api.memory.get(a['episode']).active('inner_start')[0].number)
        api = Intelligence.inner_world(self.folder)
        d = api.choice_result(a['episode'],self.scope)
        self.assertEqual(d['score'],dict(name=False,effect=False,calculated=True))
        self.assertFalse(d['outcome_refuted'])
        self.assertIsNone(d['interest'])
        self.assertEqual(self.api.choice_result(self.ep,self.scope)['status'],'superseded')

    def test_unexpected_outcome_still_counts_as_choice(self):
        self.predict(save=True,budget=1024)
        new = board(dict(zip(KEYS,(2,1,3))),tuple('вав'))
        a = self.api.run_session(self.ep,self.scope,new,horizon=4,budget=1024,steps=1)
        self.assertEqual(a['steps'][0]['status'],'revised')
        d = self.api.choice_result(a['episode'],self.scope)
        self.assertEqual(d['status'],'compared')
        self.assertTrue(d['outcome_refuted'])
        self.assertTrue(d['score']['calculated'])

    def test_ambiguous_distinct_and_incomplete(self):
        a,b,c = ('а',),('б',),('в',)
        x = {():dict(x=0),a:dict(x=1),b:dict(x=True),c:dict(x=3)}
        def match(old,new):
            return by_effect('а',old,KEYS,new,KEYS)
        self.assertEqual(match(x,x),('а','unique'))
        self.assertEqual(match(x,{**x,():dict(x=99)}),(None,'different_start'))
        self.assertEqual(match(x,{**x,a:x[b]}),(None,'missing'))
        self.assertEqual(match(x,{**x,c:x[a]}),(None,'ambiguous_target'))
        self.assertEqual(match({**x,c:x[a]},x),(None,'ambiguous_source'))
        self.assertEqual(match(x,{a:x[a]}),(None,'incomplete'))

    def test_new_program_in_same_scene_is_not_transfer(self):
        scene = Scope(**self.api.memory.get(self.old).active('inner_start')[0].data['scope'])
        self.assertEqual(self.api.predict_choice(self.old,scene,self.old)['status'],'same_scene')
        self.assertEqual(self.api.predict_choice(self.ep,self.scope,'нет')['status'],'source_unavailable')
        self.assertEqual(self.api.predict_choice(self.ep,self.scope,self.ep)['status'],'not_free')
        self.assertEqual(self.api.predict_choice(self.ep,replace(self.scope,window='иное'),self.old)['status'],'changed')

    def test_restricted_attempt_cannot_be_skipped(self):
        self.predict(save=True)
        child = self.api.practice(self.ep,self.scope,self.read,required=('б',),budget=4)
        following = self.api.run_session(child['episode'],self.scope,self.read,**kw)
        self.assertEqual(following['status'],'step_limit')
        d = self.api.choice_result(following['episode'],self.scope)
        self.assertEqual(d['status'],'not_free')
        self.assertNotIn('score',d)

    def test_next_attempt_must_use_same_terms(self):
        self.predict(save=True)
        d = self.api.run_session(self.ep,self.scope,self.read,horizon=4,budget=9,steps=1)
        self.assertEqual(self.api.choice_result(d['episode'],self.scope)['status'],'conditions_changed')

    def test_bad_read_does_not_imply_a_match(self):
        self.predict(save=True)
        d = self.api.run_session(self.ep,self.scope,lambda q:replace(self.read(q),reset=False),**kw)
        result = self.api.choice_result(d['episode'],self.scope)
        self.assertEqual(result['status'],'no_reset')
        self.assertNotIn('score',result)
        self.assertEqual(self.predict()['status'],'superseded')

    def test_withdraw_after_scoring(self):
        self.predict(save=True)
        d = self.api.run_session(self.ep,self.scope,self.read,**kw)
        self.assertEqual(self.api.choice_result(d['episode'],self.scope)['status'],'compared')
        self.api.withdraw(self.old,'утрачена проверка')
        self.assertEqual(self.api.choice_result(d['episode'],self.scope)['status'],'basis_changed')
        self.assertEqual(len(self.api.memory.get(self.ep).active('inner_choice')),1)

    def test_invalid_prior_basis(self):
        entry = self.predict(save=True)
        source = entry['prior_sources'][1]
        self.api.withdraw(source,'отозван пример')
        self.assertEqual(self.api.choice_result(self.ep,self.scope)['status'],'basis_changed')
        self.assertEqual(self.predict()['status'],'basis_changed')

    def test_pending_task_takes_priority(self):
        status = self.api.defer_task(self.ep,self.scope,dict(x=1))
        self.assertEqual(status['status'],'deferred')
        self.assertEqual(self.predict(save=True)['status'],'task_pending')
        self.assertFalse(self.api.memory.get(self.ep).active('inner_choice'))

    def test_dialogue_and_noncommand(self):
        c = Conversation(self.folder)
        end = 'Сбылся ли прогноз выбора в модели «Бета»?'
        suffix = ' в модели «Бета» по модели «Альфа», горизонт 4'
        self.assertIn('Предварительное сравнение',c.intent('Какой выбор предскажешь'+suffix+'?'))
        c.intent('Запиши прогноз выбора'+suffix+'?')
        self.assertIn('нет записанного прогноза',c.intent(end))
        self.assertIn('Записал прогноз',c.intent('Запиши прогноз выбора'+suffix))
        self.assertIn('Жду следующего занятия',Conversation(self.folder).intent(end))
        self.api.run_session(self.ep,self.scope,self.read,horizon=4)
        self.assertIn('началось с «в»',Conversation(self.folder).intent(end))
