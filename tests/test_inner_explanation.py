# SPDX-License-Identifier: AGPL-3.0-only
"""Сверка записанного прогноза по первым действиям трёх раздельных ветвей."""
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

from unittest.mock import patch
import shutil
import inner_schedule
from inner_request import RequestOrigin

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

def rig(path,sticky=(False,True)):
    api=Intelligence.inner_world(path)
    for i,word in enumerate((tuple('аб'),tuple('ба'))):
        start(api,'Пример '+str(i),board(word,1,sticky[i]),replace(S,body="Б"),1)
    e=start(api,'Пульт',board(None))
    for k in 'аб':
        d=api.practice(e,S,board(None),required=(k,),programs=[],budget=4)
        assert d['status']=='checked'
        e=d['episode']
    return api,e

def trials(seed,e,prices=(2,0,2),authors=('Ира','Ира','Вера')):
    result=[]
    for i,(fee,who) in enumerate(zip(prices,authors)):
        path=seed.parent/('ветвь'+str(i))
        shutil.copytree(seed,path)
        api=Intelligence.inner_world(path)
        message=RequestOrigin('слово',who,'Лев','площадка','реплика',True)
        api.record_request(e,S,dict(x=1),message)
        api.run_session(e,S,board(None),budget=6,switch_cost=fee)
        result.append(api)
    return result

class Explanation(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.path=self.home/'оригинал'
        self.a,self.e=rig(self.path)

    def plan(self,budget=6):
        result=self.a.freeze_explanation(self.e,S,budget=budget,switch_cost=2)
        self.assertEqual(result['status'],'recorded')
        self.assertEqual(self.a.explanation_result(self.e,S)['plan'],result['plan'])
        return result['plan']

    def branch(self,i,fee,author,budget=6,goal=1,advance=True,restrict=None):
        path=self.home/str(i)
        shutil.copytree(self.path,path)
        api=Intelligence.inner_world(path)
        message=RequestOrigin('слово',author,'Лев','площадка','реплика',True)
        api.record_request(self.e,S,dict(x=goal),message)
        if advance:
            args=dict(budget=budget,switch_cost=fee)
            if restrict is None:
                api.run_session(self.e,S,board(None),**args)
            else:
                # На этой копии исполнитель скрыто меняет приоритет между доступными началами.
                original=inner_schedule.compare
                def altered(rows,disputed,words,*args):
                    return original(rows,disputed,[w for w in words if w[0]==restrict],*args)
                with patch.object(inner_schedule,'compare',altered):
                    api.run_session(self.e,S,board(None),**args)
        return api

    def assess(self,branches,expected):
        result=self.a.assess_explanation(self.e,S,*branches)
        self.assertEqual(result['status'],expected)
        self.assertEqual(Intelligence.inner_world(self.path).explanation_result(self.e,S),result)
        self.assertFalse(result['executable'])
        self.assertTrue(result['conditional'])
        self.assertIsNone(result['interest'])
        return result

    def test_precommit_and_history(self):
        self.assertEqual(self.a.explanation_result(self.e,S)['status'],'no_prediction')
        p=self.plan()
        self.assertEqual((p['base'],p['free'],p['change']),('б','а',True))
        self.assertEqual(self.a.freeze_explanation(self.e,S)['status'],'already_recorded')
        b=trials(self.path,self.e)
        row=self.assess(b,'supported')
        self.assertTrue(row['stable'] and row['first_match'] and row['effect'])
        self.assertEqual([r['word'][0] for r in row['trials']],list('баб'))
        for r in row['trials']:
            self.assertEqual(len(r['readings']),2)
            self.assertEqual(r['paid'],6)
        self.assertEqual(self.a.assess_explanation(self.e,S,*b)['status'],'already_assessed')
        self.a.withdraw(p['conditions']['sources'][1],'проверка отзыва')
        self.assertEqual(self.a.explanation_result(self.e,S)['status'],'basis_changed')

    def test_first_disproof_is_retained(self):
        self.plan()
        b=[self.branch(0,2,'Ира'),self.branch(1,0,'Ира',restrict='б'),self.branch(2,2,'Вера')]
        row=self.assess(b,'refuted')
        self.assertTrue(row['observed'] and row['stable'])
        self.assertFalse(row['effect'] or row['effect_match'])
        good=trials(self.path,self.e)
        self.assertEqual(self.a.assess_explanation(self.e,S,*good)['status'],'already_assessed')
        self.assertEqual(self.a.explanation_result(self.e,S),row)

    def test_irrelevant_change_is_not_stable(self):
        p=self.plan(10)
        self.assertFalse(p['change'])
        b=[self.branch(0,2,'Ира',10),self.branch(1,0,'Ира',10),self.branch(2,2,'Вера',10,restrict='б')]
        row=self.assess(b,'unstable_control')
        self.assertFalse(row['stable'])
        self.assertTrue(row['first_match'])

    def test_price_was_not_changed(self):
        self.plan()
        d=self.assess(trials(self.path,self.e,prices=(2,2,2)),'different_conditions')
        self.assertFalse(d['observed'])
        self.assertIsNone(d['effect'])

    def test_author_was_not_changed(self):
        self.plan()
        d=self.assess(trials(self.path,self.e,authors=('Ира',)*3),'different_context')
        self.assertIsNone(d['stable'])

    def test_different_message(self):
        self.plan()
        self.assess([self.branch(0,2,'Ира'),self.branch(1,0,'Ира'),self.branch(2,2,'Вера',goal=2)],
                    'different_context')

    def test_no_repeated_branch(self):
        self.plan()
        b=trials(self.path,self.e)
        self.assess([b[0],b[1],b[0]],'reused_branch')

    def test_other_freeze_or_wrong_world(self):
        path=self.home/'до'
        shutil.copytree(self.path,path)
        other=Intelligence.inner_world(path)
        other.freeze_explanation(self.e,S,budget=6)
        self.plan()
        b=trials(self.path,self.e)
        self.assess([b[0],other,b[2]],'different_snapshot')

    def test_missed_first_attempt(self):
        self.plan()
        b=[self.branch(0,2,'Ира'),self.branch(1,0,'Ира'),self.branch(2,2,'Вера',advance=False)]
        practice=b[2].practice(self.e,S,board(None),programs=[],required=('б',),budget=4)
        b[2].run_session(practice['episode'],S,board(None),budget=6,switch_cost=2)
        self.assess(b,'not_free')

    def test_missing_and_no_second_attempt(self):
        self.plan()
        b=trials(self.path,self.e)
        self.assess([b[0],None,b[2]],'missing')
        self.assertEqual(self.a.assess_explanation(self.e,S,*b)['status'],'already_assessed')

    def test_price_scope_and_priority(self):
        self.assertEqual(self.a.freeze_explanation(self.e,S,switch_cost=0)['status'],'equal_prices')
        self.assertEqual(self.a.freeze_explanation(self.e,replace(S,body='Б'))['status'],'changed')
        self.assertEqual(self.a.freeze_explanation('нет',S)['status'],'unknown')
        self.plan()
        self.a.defer_task(self.e,S,dict(x=1))
        self.assertEqual(self.a.explanation_result(self.e,S)['status'],'task_pending')
        self.assertFalse(self.a.memory.get(self.e).active('inner_explanation_result'))

    def test_phrasing_and_saved_dialogue(self):
        before=self.a.memory.get(self.e)
        c=Conversation(self.path)
        suffix=' в модели «Пульт», бюджет 6, смена 2'
        answers=[c.intent(q+suffix+'?') for q in (
            'Почему выбрал эту тему','Почему ты выбрал эту тему','Почему именно эта тема',
            'Из-за чего выбрал эту тему','Чем объясняется выбор темы')]
        self.assertEqual(len(set(answers)),1)
        self.assertIn('При бесплатной смене',answers[0])
        self.assertIn('План —',c.intent('Почему такой порядок занятий'+suffix+'?'))
        c.intent('Запомни объяснение выбора'+suffix+'?')
        self.assertEqual(self.a.memory.get(self.e),before)
        self.assertIn('Записал прогноз',c.intent('Запомни объяснение выбора'+suffix))
        q='Подтвердилось ли объяснение выбора в модели «Пульт»?'
        self.assertIn('пока нет',c.intent(q))
        self.assess(trials(self.path,self.e),'supported')
        self.assertIn('Прогноз подтвердился',Conversation(self.path).intent(q))
