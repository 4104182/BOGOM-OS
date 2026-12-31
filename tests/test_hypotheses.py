# SPDX-License-Identifier: AGPL-3.0-only
"""Причины на фиксированных копиях. Истина доступна только создателю копий."""
from dataclasses import replace
from itertools import product
from pathlib import Path
import sys
import tempfile
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/path) for path in (
    'BOGOM-CORE/v2','BOGOM-INTELLIGENCE','BOGOM-INTELLIGENCE/gpu/text3d','BOGOM-MOTION')]

from intelligence import Intelligence
from semantic_dialogue import Conversation
from semantic_memory import Meanings, digest, encode
from semantic_grounding import visual
from analogy_memory import task
from information_memory import Scope, Reading
from hypothesis_memory import Effect
import hypothesis_search as engine


S = Scope('A','tool','base','settings','scale','event','snapshot')
ROOTS = ('first','second')


def emit(q,v):
    return Effect(Reading(q.ticket,q.scope,q.root,int(v),True),q.values,isolated=True,at_outcome=True)


class Search(TestCase):
    def test_all_boolean_tables_on_three_inputs(self):
        for table in range(256):
            data = {x:bool((table>>x)&1) for x in range(8)}
            self.assertEqual(engine.interpolate(3,data)[0],table)
            base = dict(a=False,b=False,c=False)
            r = engine.assess(base,{0:data[0]},data,range(1,8),'effects')
            expected = []
            for x in range(1,8):
                if data[x]!=data[0] and all(data[j]==data[0] for j in range(1,x) if j&x==j):
                    expected.append([k for i,k in enumerate(base) if x>>i&1])
            self.assertEqual(r['minimal'],expected)

    def test_alternatives_fit_every_actual_control(self):
        for n in range(2,7):
            base = dict.fromkeys('abcdef'[:n],False)
            archive = {0:False,(1<<n)-1:True}
            measured = {0:False}
            while len(measured)<(1<<n):
                r = engine.assess(base,archive,measured,range(1,1<<n),'effects')
                self.assertEqual({False,True},{t['expected'] for t in r['alternatives']})
                self.assertNotIn(r['index'],measured)
                for t in r['versions']:
                    self.assertTrue(all(engine.bit(t['table'],x)==y for x,y in measured.items()))
                    self.assertEqual(engine.bit(t['table'],r['index']),t['expected'])
                measured[r['index']] = r['index']%5==1

    def test_joint_effect_needs_all_smaller_experiments(self):
        r = engine.assess(dict(x=False,y=False),{0:False},{0:False,3:True},[1,2,3],'minimal')
        self.assertEqual((r['minimal'],r['interactions']),([],[]))
        self.assertEqual(r['status'],'test')

    def test_minimal_never_buys_a_superset_before_its_parts(self):
        for rule in range(256):
            d={0:bool(rule&1)}
            while True:
                r=engine.assess(dict.fromkeys('abc',False),{0:d[0],7:bool(rule&128)},d,
                                range(1,8),'minimal')
                if r['status']!='test':
                    break
                i=r['index']
                self.assertTrue(all(d[k]==d[0] for k in range(i) if k&i==k))
                d[i]=bool(rule&(1<<i))


class Trials(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.memory = Meanings(self.folder)
        self.api = Intelligence.hypotheses(self.folder)
        self.learn = Intelligence.analogies(self.folder)
        self.name = 'Код'
        self.base = dict(a=False,b=False)
        self.learn.teach(self.name,dict(a=True,b=True),True)
        self.learn.teach(self.name,self.base,False)

    def compare(self,read,**kwargs):
        return self.api.investigate(self.name,S,read,roots=ROOTS,**kwargs)

    def observe(self,fn,**kwargs):
        return self.compare(lambda q:emit(q,fn(**dict(q.values))),**kwargs)

    def test_correlation_does_not_choose_the_cause(self):
        preview = self.api.preview(self.name)
        self.assertEqual(preview['status'],'test')
        self.assertEqual({tuple(t['changes'][0]) for t in preview['alternatives']},{('a',),('b',)})
        for fn,expected in [(lambda a,b:a,[['a']]),(lambda a,b:b,[['b']]),
                            (lambda a,b:a and b,[['a','b']]),(lambda a,b:a or b,[['a'],['b']])]:
            r = self.observe(fn)
            self.assertEqual(r['minimal'],expected)
            self.assertFalse(r['executable'])
            self.assertEqual((r['tested'],r['spent']),(3,12))
            self.assertEqual(self.api.latest(self.name),r)

    def test_same_history_hidden_common_factor(self):
        r = self.observe(lambda a,b:False)
        self.assertEqual(r['status'],'unexplained')
        self.assertEqual(r['counterexamples'][0]['values'],dict(a=True,b=True))
        self.assertFalse(r['minimal'])
        self.assertIs(self.learn.predict(self.name,dict(a=True,b=True))['prediction'],True)
        self.assertFalse(self.api.counterfactual(self.name,dict(a=True,b=True))['after'])

    def test_nonlinear_exception_revises_rule(self):
        self.learn.teach('Сбой',dict.fromkeys('abcd',False),False)
        r = self.api.investigate('Сбой',S,lambda q:emit(q,all(dict(q.values).values())),roots=ROOTS)
        self.assertEqual(r['interactions'],[list('abcd')])
        self.assertEqual(r['minimal'],[list('abcd')])
        self.assertTrue(any(x['surprise'] for x in r['log']))

    def test_minimal_scope_does_not_declare_complete_law(self):
        r = self.observe(lambda a,b:a or b,goal='minimal')
        self.assertEqual((r['tested'],r['goal']),(2,'minimal'))
        self.assertEqual(self.api.counterfactual(self.name,dict(a=True,b=True))['status'],'untested')
        d = self.observe(lambda a,b:a or b)
        self.assertEqual(d['interactions'],[['a','b']])

    def test_scope_and_budget(self):
        r = self.observe(lambda a,b:a and b,locked=('a',))
        self.assertEqual(r['status'],'restricted')
        self.assertIn(['a'],r['unresolved'])
        self.assertEqual(self.compare(self.fail,budget=3)['status'],'budget')
        r = self.observe(lambda a,b:b,budget=5)
        self.assertEqual((r['spent'],r['status']),(4,'budget'))
        self.assertEqual(self.api.preview(self.name,dict(a=False,b=True))['status'],'unknown_event')
        with self.assertRaises(ValueError):
            self.compare(self.fail,locked=('unknown',))
        with self.assertRaises(ValueError):
            self.compare(self.fail,budget=True)

    def test_freeze_before_read_and_return(self):
        calls = []
        def read(q):
            event = self.memory.get(q.episode).events[-1]
            self.assertEqual(event.kind,'hypothesis_plan')
            self.assertIn(q.ticket,[p['ticket'] for p in event.data['requests']])
            self.assertNotIn('expected',vars(q))
            calls.append(q)
            return emit(q,dict(q.values)['b'])
        r = self.compare(read)
        self.assertEqual(len({q.ticket for q in calls}),12)
        for k in range(0,12,4):
            a,b,c,d = calls[k:k+4]
            self.assertEqual(a.values,d.values)
            self.assertEqual(b.values,c.values)
            self.assertEqual(a.root,b.root)
            self.assertNotEqual(b.root,c.root)
        self.assertEqual(len(self.memory.get(r['episode']).active('hypothesis_trial')),3)

    def test_conflict_after_success_and_interrupted_experiment(self):
        old = self.observe(lambda a,b:b)
        self.assertEqual(old['status'],'effects')
        def crash(q):
            raise RuntimeError('interrupted')
        with self.assertRaises(RuntimeError):
            self.compare(crash)
        self.assertEqual(self.api.latest(self.name)['status'],'unfinished')
        r = self.observe(lambda a,b:b)
        self.learn.teach(self.name,self.base,True)
        self.assertEqual(self.api.recall(r['episode'])['status'],'stale')
        self.assertEqual(self.api.latest(self.name)['status'],'conflict')
        self.assertEqual(self.api.counterfactual(self.name,dict(b=True))['status'],'conflict')

    def test_new_observation_during_experiment(self):
        def read(q):
            self.learn.teach(self.name,dict(a=True,b=False),True)
            return emit(q,False)
        r = self.compare(read)
        self.assertEqual(r['status'],'stale')
        self.assertEqual(r['spent'],4)
        self.assertNotIn('minimal',r)

    def test_raw_binding_and_controls(self):
        self.assertEqual(self.api.investigate(self.name,S,self.fail,roots=('r','r'))['status'],'shared_source')
        scenarios = [('unavailable',lambda q,e:None),
                     ('wrong_action',lambda q,e:replace(e,applied=(('x',True),))),
                     ('uncontrolled',lambda q,e:replace(e,isolated=False))]
        for attr,v,reason in [('linked',False,'unbound'),('root','new','wrong_source'),
                              ('ticket','old','wrong_request')]:
            scenarios.append((reason,lambda q,e,k=attr,y=v:replace(e,reading=replace(e.reading,**{k:y}))))
        for attr in vars(S):
            scenarios.append(('changed',lambda q,e,k=attr:replace(e,reading=replace(e.reading,scope=replace(S,**{k:'new'})))))
        for reason,modify in scenarios:
            result = self.compare(lambda q:modify(q,emit(q,False)))
            self.assertEqual(result['status'],reason)
            self.assertNotIn('minimal',result)
        for vals,reason in [([1],'changed_baseline'),([0,1,1,1],'failed_return'),([0,0,1,0],'disagreement')]:
            outcomes=iter(vals)
            self.assertEqual(self.compare(lambda q:emit(q,next(outcomes)))['status'],reason)
        with self.assertRaises(ValueError):
            self.compare(lambda q:emit(q,5))

    def test_no_claim_after_incomplete_retest(self):
        calls=[]
        def read(q):
            calls.append(q)
            if len(calls)==6:
                return None
            return emit(q,any(dict(q.values).values()))
        r=self.compare(read)
        self.assertEqual((r['spent'],r['status']),(6,'unavailable'))
        self.assertNotIn('minimal',r)
        self.assertEqual(self.api.counterfactual(self.name,dict(a=True))['status'],'unavailable')

    def test_restart_and_withdrawal(self):
        r=self.observe(lambda a,b:a and b)
        other=self.memory.get(digest(task(self.name)))
        episode=r['episode']
        earlier=self.memory.get(episode)
        again=Intelligence.hypotheses(self.folder)
        self.assertEqual(again.recall(episode,S),r)
        self.assertEqual(again.recall(episode,replace(S,window='later'))['status'],'changed')
        self.assertTrue(again.withdraw(episode,1,'один из источников отозван'))
        self.assertFalse(self.api.withdraw(episode,1,'повтор'))
        d=self.api.latest(self.name)
        self.assertEqual(d['status'],'test')
        self.assertFalse(d['minimal'])
        self.assertEqual(d['change'],['a'])
        self.assertEqual(self.memory.get(episode).events[:-1],earlier.events)
        self.assertEqual(other,self.memory.get(other.identity))
        self.assertEqual(self.api.counterfactual(self.name,dict(a=True))['status'],'untested')
        self.assertIs(self.api.counterfactual(self.name,dict(a=True,b=True))['after'],True)

    def test_interactive_supposition_creates_no_fact(self):
        c=Conversation(self.folder)
        before=self.memory.get(digest(task(self.name)))
        text=c.intent('Почему так получилось в задаче «Код»?')
        self.assertIn('Первая версия',text)
        self.assertIn('условным',c.intent('Допустим, после изменения нет'))
        self.assertIsNone(c.intent('Привет'))
        self.assertIn('нет открытого',c.intent('Допустим, после изменения да'))
        self.assertEqual(before,self.memory.get(before.identity))
        self.assertFalse(self.memory.find('проверка код','origin'))
        self.observe(lambda a,b:b)
        self.assertIn('«b»',c.intent('Что повлияло на результат в задаче «Код»?'))
        self.assertIn('после — «да»',c.intent('Что было бы в задаче «Код», если b да?'))

    def test_identical_source_can_fool_both(self):
        # Если подтверждения подменены вместе, внешний статус связи ложен.
        r=self.observe(lambda a,b:b)
        self.assertEqual(r['minimal'],[['b']])
        self.assertNotEqual(r['minimal'],[['a']])

    def pair(self):
        def observation(i,s,bit):
            return Effect(Reading(i,s,'archive',bit,True),tuple(self.base.items()),at_outcome=True)
        return observation('first',S,0),observation('second',replace(S,subject='B',mount='other'),1)

    def test_discover_uses_journal_and_tracks_both_sources(self):
        reader=lambda q:emit(q,q.scope.mount=='other')
        self.assertEqual(self.api.discover(self.name,self.fail,roots=ROOTS)['status'],'no_observations')
        a=self.compare(reader,budget=4)
        self.assertEqual(self.api.discover(self.name,self.fail,roots=ROOTS)['status'],'no_contrast')
        b=self.api.investigate(self.name,replace(S,subject='B',mount='other'),reader,roots=ROOTS)
        self.assertEqual(b['status'],'changed_baseline')
        api=Intelligence.hypotheses(self.folder)
        r=api.discover(self.name,reader,roots=ROOTS)
        self.assertEqual(r['local_pattern'],'mount')
        self.assertEqual(api.explain(self.name),r)
        self.assertIn('опоры',Conversation(self.folder).intent('Почему так получилось в задаче «Код»?'))
        self.assertEqual(api.counterfactual(self.name,dict(a=True))['status'],'changed_baseline')
        self.assertTrue(api.withdraw(b['episode'],1,'нет привязки'))
        self.assertEqual(api.explain(self.name)['status'],'stale')
        self.assertEqual(api.discover(self.name,self.fail,roots=ROOTS)['status'],'no_observations')
        self.assertEqual(api.recall(a['episode']),a)

    def test_autonomous_change_of_question_is_charged(self):
        visits=[]
        def observer(q):
            visits.append(q.ticket)
            return emit(q,q.scope.subject=='B' and q.scope.mount!='new')
        explain=Intelligence.explain_event
        primary=explain(self.folder,self.name,S,observer,roots=ROOTS)
        self.assertIsNone(primary['origin'])
        self.assertEqual(primary['spent'],12)
        other=replace(S,subject='B',mount='other')
        for cost,status in ((13,'untested'),(16,'untested'),(17,'refuted')):
            visits.clear()
            r=explain(self.folder,self.name,other,observer,roots=ROOTS,budget=cost,extra_mount='new')
            self.assertEqual(r['observation']['status'],'changed_baseline')
            self.assertEqual((r['origin']['local_pattern'],r['origin']['transfer']),('subject',status))
            self.assertEqual(r['spent'],len(visits))
            self.assertLessEqual(len(visits),cost)
            self.assertEqual(self.api.explain(self.name),r['origin'])
        visits.clear()
        def unstable(q):
            visits.append(q)
            return emit(q,len(visits)==5)
        r=explain(self.folder,self.name,S,unstable,roots=ROOTS)
        self.assertIsNone(r['origin'])
        self.assertEqual((r['observation']['status'],r['spent']),('changed_baseline',5))
        self.assertEqual(self.api.discover(self.name,self.fail,roots=ROOTS)['status'],'no_observations')

    def test_journal_needs_a_matched_contrast_with_latest_event(self):
        self.observe(lambda a,b:b)
        s=replace(S,subject='other',mount='another',event='later')
        self.api.investigate(self.name,s,lambda q:emit(q,1),roots=ROOTS)
        self.assertEqual(self.api.discover(self.name,self.fail,roots=ROOTS)['status'],'unmatched')
        s=replace(s,event=S.event)
        self.api.investigate(self.name,s,lambda q:emit(q,1),roots=ROOTS)
        self.assertEqual(self.api.discover(self.name,lambda q:emit(q,q.scope==s),
                                           roots=ROOTS)['local_pattern'],'interaction')
        self.compare(lambda q:None)
        self.assertEqual(self.api.discover(self.name,self.fail,roots=ROOTS)['status'],'no_observations')

    def test_proxy_does_not_confirm_the_effect(self):
        a,b=self.pair()
        def partial(q):
            return replace(emit(q,q.scope.subject=='B'),at_outcome=q.scope.mount!='new')
        r=self.api.separate(self.name,a,b,partial,roots=ROOTS,extra_mount='new')
        self.assertEqual((r['local_pattern'],r['transfer']),('subject','proxy'))
        self.assertEqual(self.api.separate(self.name,a,replace(b,at_outcome=False),self.fail,
                                           roots=ROOTS)['status'],'proxy')
        self.assertEqual(self.compare(lambda q:replace(emit(q,0),at_outcome=False))['status'],'proxy')

    def separate(self,fn,extra='new'):
        return self.api.separate(self.name,*self.pair(),lambda q:emit(q,fn(q.scope)),roots=ROOTS,extra_mount=extra)

    def test_crossed_subject_and_mount(self):
        for law,pattern,transfer in [
            (lambda s:s.subject=='B','subject','repeated'),
            (lambda s:s.mount=='other','mount','untested'),
            (lambda s:s.subject=='B' and s.mount=='other','interaction','untested'),
            (lambda s:False,'not_reproduced','untested')]:
            r=self.separate(law)
            self.assertEqual((r['local_pattern'],r['transfer']),(pattern,transfer))
            self.assertFalse(r['executable'])

    def test_unobservable_interaction_and_new_mount(self):
        a,b=[self.separate(f) for f in (lambda s:s.subject=='B',lambda s:s.subject=='B' and s.mount!='new')]
        self.assertEqual(a['log'],b['log'])
        self.assertEqual([x['transfer'] for x in (a,b)],['repeated','refuted'])
        item=self.memory.get(b['episode'])
        self.assertLess(item.active('origin_plan')[0].number,item.active('origin_check')[0].number)
        self.assertEqual(self.separate(lambda s:s.subject=='B',None)['transfer'],'untested')
        self.api.withdraw(b['episode'],1,'отозван контакт')
        self.assertNotIn('transfer',self.api.recall(b['episode']))

    def test_withdraw_only_the_last_test(self):
        r=self.separate(lambda s:s.subject=='B')
        self.assertTrue(self.api.withdraw(r['episode'],0,'сменилось последнее звено'))
        self.assertEqual(self.api.explain(self.name),dict(r,transfer='withdrawn',withdrawn=[0]))
        self.assertFalse(self.api.withdraw(r['episode'],0,'повтор'))
        with self.assertRaises(ValueError):
            self.api.withdraw(self.observe(lambda a,b:b)['episode'],0,'нет переноса')

    def test_matched_pair_can_study_a_disputed_fact(self):
        self.learn.teach(self.name,self.base,True)
        self.assertEqual(self.api.preview(self.name)['status'],'conflict')
        r=self.separate(lambda s:s.mount=='other')
        self.assertEqual(r['local_pattern'],'mount')
        self.assertEqual(self.api.preview(self.name)['status'],'conflict')

    def test_wrong_pair_and_old_mount(self):
        a,b=self.pair()
        for bad,status in [(replace(b,applied=a.applied[:1]),'wrong_action'),
                (replace(b,reading=replace(b.reading,linked=False)),'unbound'),
                (replace(b,reading=replace(b.reading,scope=S)),'unmatched'),
                (replace(b,reading=replace(b.reading,value=0)),'no_contrast')]:
            self.assertEqual(self.api.separate(self.name,a,bad,self.fail,roots=ROOTS)['status'],status)
        with self.assertRaises(ValueError):
            self.separate(lambda s:False,S.mount)

    def test_shape_uses_the_same_search(self):
        from test_affordances import frame
        from test_shape_causes import bar
        raw=encode(dict(seed=0,parts=frame()+[bar(.01),bar(.02,.2)]))
        image=visual(raw)
        ident=self.memory.remember(dict(kind='display',attempt='check',geometry=image['geometry']),'Лад',visual=image)
        self.memory.add(ident,'name',dict(text='Лад'))
        before=self.memory.get(ident)
        r=self.api.passage(ident)
        self.assertEqual(r['minimal'],[['часть 5','часть 6']])
        self.assertIsNone(Conversation(self.folder).intent('Проверь причины на копии «Лад»?'))
        text=Conversation(self.folder).intent('Проверь причины на копии «Лад»')
        self.assertIn('«часть 5» и «часть 6»',text)
        self.assertEqual(self.memory.get(ident),before)
