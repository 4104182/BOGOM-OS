# SPDX-License-Identifier: AGPL-3.0-only
"""Многоуровневые связи без разметки промежуточных шагов. Только временные профили."""
from contextlib import closing
from itertools import product, permutations
from pathlib import Path
import sqlite3
import sys
import tempfile
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/path) for path in (
    'BOGOM-CORE/v2','BOGOM-INTELLIGENCE','BOGOM-INTELLIGENCE/gpu/text3d','BOGOM-MOTION')]
from test_affordances import box, frame
from intelligence import Intelligence
from semantic_dialogue import Conversation
from semantic_memory import Meanings, digest, encode
import semantic_grounding as ground
from analogy_memory import task
from analogy_rules import Rule
from abstraction_rules import (Search, bits, extract, solve, split)
from abstraction_memory import Library, program


def source():
    return {x:(x[0] or x[1]) and x[2] for x in bits(3)}


def numeric():
    return {(3,4):False,(1,1):True,(2,1):True,(2,3):False}


def operations():
    return [op for kind,n,data in (('numbers',2,numeric()),('bits',3,source()))
            for op,_,_ in extract(kind,n,data)]


def target(путь,время,билет,гость,открыто):
    return время>путь and открыто and (билет or гость)


def example(positive=True):
    return dict(время=40 if positive else 20,путь=30,билет=not positive,гость=positive,открыто=True)


def museum():
    return dict(время=45,путь=23,билет=True,гость=False,открыто=True)


class Synthesis(TestCase):
    def test_find_hidden_groups_and_counterexample(self):
        full = tuple(source().values())
        self.assertEqual(split(full,(0,1)),((False,True,True,True),(False,False,False,True)))
        # При продолжении по полю 1 оказывается, что нужны три разных ответа-профиля.
        self.assertIsNone(split(full,(0,2)))
        self.assertEqual(len(list(extract('bits',3,source()))),3)
        data = source()
        data.pop((True,True,True))
        self.assertFalse(list(extract('bits',3,data)))

    def test_canonical_identity_and_order(self):
        keys = {r for r,_,_ in extract('bits',3,source())}
        for order in permutations(range(3)):
            cases = {tuple(x[i] for i in order):v for x,v in source().items()}
            self.assertEqual({r for r,_,_ in extract('bits',3,cases)},keys)

    def test_every_compiled_function_replays_on_raw_inputs(self):
        flags = (True,False,True,False)
        plans = Search(flags,operations()).build(tuple(range(4)))
        self.assertGreater(len(plans),4)
        for sig,plan in plans.items():
            for x in product((False,True),(-3,0,9),(False,True),(0,9)):
                trace = program(plan,list('abcd'),x)
                self.assertEqual(sig.apply(x),trace['value'])
                fields = [a['field'] for step in trace['steps'] for a in step['args'] if 'field' in a]
                self.assertEqual(sorted(fields),list('abcd'))

    def test_exhaustion_is_never_an_answer(self):
        data = {(False,)*5:False,(True,)*5:True}
        for limit in (0,1,25,200):
            result = solve([True]*5,data,operations(),(True,True,False,False,True),limit=limit)
            self.assertEqual((result['status'],result['spent']),('budget',limit))
            self.assertIsNone(result['prediction'])
            self.assertNotIn('options',result)

    def test_no_single_rule_shortcut(self):
        facts = {(1,2,False,False):False,(3,1,True,True):True}
        flags = (False,False,True,True)
        ops = operations()
        for group in ([op for op in ops if op.kind=='table'],[op for op in ops if op.kind=='direction']):
            self.assertEqual(solve(flags,facts,group)['status'],'no_source')
        both = solve(flags,facts,ops)
        self.assertGreater(len(both['options']),1)
        self.assertEqual({s.apply(both['question']) for s in both['options']},{True,False})
        copy = solve(flags,facts,ops*8)
        self.assertEqual(both['spent'],copy['spent'])
        self.assertEqual(both['question'],copy['question'])

    def test_direction_equality_and_alternative_proofs(self):
        flags = (False,False,True)
        ops = [Rule('direction',(-1,1)),Rule('table',(False,False,False,True))]
        data = {(2,1,True):True,(1,2,True):False}
        q = (20,20,True)
        self.assertIsNone(solve(flags,data,ops,q)['prediction'])
        data[(1,1,True)] = False
        self.assertIs(solve(flags,data,ops,q)['prediction'],False)

    def test_two_destinations_do_not_merge_on_current_labels(self):
        flags = (True,)*4
        seen = {(False,)*4:False,(True,)*4:True}
        plans = solve(flags,seen,operations())
        self.assertGreater(len(plans['options']),1)
        for _ in range(14):
            if plans['status']=='mapped':
                break
            a,b,c,d = plans['question']
            self.assertNotIn((a,b,c,d),seen)
            seen[a,b,c,d] = (a or b) and (c or d)
            plans = solve(flags,seen,operations())
        self.assertEqual(plans['status'],'mapped')
        s, = plans['options']
        for a,b,c,d in bits(4):
            self.assertEqual(s.apply((a,b,c,d)),(a or b) and (c or d))

    def test_mixed_context_without_pseudo_labels(self):
        cases = {(i,j,a,b):i>j and (a or b) for i,j in ((5,2),(2,5)) for a,b in bits(2)}
        rule, = list(extract('mixed/nnbb',4,cases))
        self.assertEqual(rule[0],Rule('table',(False,True,True,True)))
        incomplete = cases.copy()
        del incomplete[5,2,True,True]
        self.assertFalse(list(extract('mixed/nnbb',4,incomplete)))
        cases[2,5,False,True] = True
        self.assertFalse(list(extract('mixed/nnbb',4,cases)))


class Memory(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.api = Intelligence.analogies(self.folder)
        self.chat = Conversation(self.folder)
        self.memory = Meanings(self.folder)

    def item(self,name):
        return self.memory.get(digest(task(name)))

    def seed(self):
        for x,y in source().items():
            self.api.teach('Сцена',dict(zip(('пульт','инструмент','свет'),x)),y)
        for x,y in numeric().items():
            self.api.teach('Место',dict(zip(('место','груз'),x)),y)

    def settle(self):
        for q in (example(False),example(True)):
            self.api.teach('Музей',q,target(**q))
        for _ in range(14):
            r = self.api.predict('Музей')
            if r['status']=='mapped':
                return r
            self.assertEqual(r['status'],'ambiguous')
            self.assertIsNone(r['program'])
            self.assertEqual({a['value'] for a in r['alternatives']},{False,True})
            q = r['question']
            self.api.teach('Музей',q,target(**q))
        self.fail('no converging set of questions')

    def test_three_levels_forecast_then_reopen(self):
        self.seed()
        self.settle()
        r = self.api.predict('Музей',museum())
        self.assertEqual(r['status'],'hypothesis')
        self.assertIs(r['prediction'],True)
        self.assertGreaterEqual(r['program']['depth'],2)
        self.assertGreaterEqual(len(r['program']['steps']),3)
        self.assertFalse(r['executable'])
        self.assertEqual({s['title'] for c in r['concepts'] for s in c['origins']},{'Место','Сцена'})
        old = self.item('Сцена')
        resumed = Intelligence.analogies(self.folder)
        self.assertEqual(resumed.predict('Музей',museum()),r)
        first, = self.item('Музей').active('analog_guess')
        self.assertEqual(resumed.teach('Музей',museum(),True),'confirmed')
        fact = self.item('Музей').active('analog_fact')[-1]
        self.assertEqual(fact.data['forecast'],first.number)
        self.assertLess(first.number,fact.number)
        self.assertEqual(self.item('Сцена'),old)
        self.assertFalse(Intelligence.abstractions(self.folder/'guest'))
        self.assertFalse((self.folder/'guest').exists())

    def test_discovered_parts_with_new_top_operation(self):
        self.seed()
        # Корень — «или», его дети — «и». Нет готового такого тернарного правила.
        for x in bits(4):
            if x==(True,True,False,False):
                continue
            self.api.teach('Задача',dict(zip('abcd',x)),(x[0] and x[1]) or (x[2] and x[3]))
        r = self.api.predict('Задача',dict(a=True,b=True,c=False,d=False))
        self.assertTrue(r['prediction'])
        self.assertEqual(r['program']['depth'],2)
        from abstraction_dialogue import reply
        self.assertNotIn('разделить',reply(r))
        self.assertEqual(len(r['program']['steps']),3)
        self.assertTrue(all(c['origins'][0]['path'] for c in r['concepts']))

    def test_conflict_withdrawal_and_new_revision(self):
        self.seed()
        self.settle()
        self.api.predict('Музей',museum())
        previous = self.item('Музей')
        other = self.item('Сцена')
        x = dict(место=1,груз=1)
        self.assertEqual(self.api.teach('Место',x,False),'conflict')
        resume = Intelligence.analogies(self.folder)
        self.assertEqual(resume.predict('Место',x)['status'],'conflict')
        self.assertEqual(resume.predict('Музей')['status'],'no_source')
        self.assertEqual(self.item('Музей'),previous)
        self.assertEqual(resume.teach('Музей',museum(),True),'outdated')
        self.assertEqual(resume.teach('Место',x,True),'conflict')
        self.assertEqual(resume.teach('Место',x,True,correct=True),'corrected')
        restored = resume.predict('Музей',dict(museum(),время=46))
        self.assertTrue(restored['prediction'])
        self.assertEqual(self.item('Сцена'),other)
        self.assertEqual(self.item('Музей').active('analog_guess')[0],previous.events[-1])

    def test_mixed_task_becomes_source(self):
        for i,j in ((5,2),(2,5)):
            for a,b in bits(2):
                self.api.teach('Первая',dict(a=a,b=b,i=i,j=j),i>j and (a or b))
        for v in (False,True):
            self.api.teach('Вторая',dict(x=v,y=v),v)
        r = self.api.predict('Вторая',dict(x=False,y=True))
        self.assertTrue(r['prediction'])
        self.assertEqual(r['concepts'][0]['origins'][0]['path'],[['part',[0,1]]])
        self.assertEqual(r['concepts'][0]['origins'][0]['title'],'Первая')
        self.api.teach('Первая',dict(a=True,b=False,i=2,j=5),True,correct=True)
        self.assertIsNone(self.api.predict('Вторая',dict(x=False,y=True))['prediction'])

    def test_dialogue_and_guarded_clarification(self):
        self.seed()
        ask = self.chat.intent
        self.assertIn('или',ask('Какие понятия ты выделил из задачи «Сцена»?'))
        ask('Пример «Музей»: путь 30, время 20, гость нет, билет да, открыто да — нет')
        self.assertIn('Осталось',ask('Пример «Музей»: путь 30, время 40, гость да, билет нет, открыто да — да'))
        before = self.item('Музей')
        self.assertIn('нет открытой',ask('Ответ на проверку — да?'))
        self.assertEqual(self.item('Музей'),before)
        query = 'Из чего состоит решение задачи «Музей»?'
        for _ in range(15):
            ask(query)
            _,report = self.chat.check_example
            if report['status']=='mapped':
                break
            yes = target(**report['question'])
            text = ask('Ответ на проверку — '+('да' if yes else 'нет'))
            self.assertIn('Запомнил',text)
        forecast = ask('В задаче «Музей» время 45, путь 23, билет да, гость нет, открыто да?')
        self.assertIn('предполагаю «да»',forecast)
        self.assertIn('гость',forecast)
        self.assertIn('Место',forecast)
        self.assertIn('Сцена',forecast)
        self.assertIn('нет открытой',ask('Ответ на проверку — да'))
        ask(query)
        before = self.item('Музей')
        self.api.teach('Место',dict(место=1,груз=1),False)
        self.assertIn('изменились',ask('Ответ на проверку — нет'))
        self.assertEqual(self.item('Музей'),before)

    def test_tampered_parent_and_mixed_types(self):
        self.seed()
        self.settle()
        with self.assertRaises(ValueError):
            self.api.predict('Музей',dict(museum(),время=True,гость=45))
        with closing(sqlite3.connect(self.memory.path)) as db,db:
            db.execute("UPDATE meanings SET payload='{}' WHERE episode=? AND kind='analog_fact'",(self.item('Сцена').identity,))
        with self.assertRaises(ValueError):
            self.api.predict('Музей',museum())

    def test_both_geometric_sources_to_new_task(self):
        parts = [[box(0,0,0,a,1,a)] for a in (.15,.3,.6)]
        parts.append(frame()+[box(x,y,0,.001,.04,.6) for x,y in ((.01,0),(.02,.2))])
        for number,shape in enumerate(parts):
            image = ground.visual(encode(dict(seed=0,parts=shape)))
            self.chat.study(self.memory.remember(dict(kind='display',attempt=number,
                                geometry=image['geometry']),'модель',visual=image))
        for p,q,b in [(6,2,True),(2,5,True),(5,5,True),(6,2,False)]:
            self.api.teach('Поездка',dict(время=p,путь=q,билет=b),p>q and b)
        report = self.api.predict('Поездка',dict(время=45,путь=40,билет=True))
        self.assertTrue(report['prediction'])
        self.assertEqual({s['title'] for c in report['concepts'] for s in c['origins']},
                         {'опора на модели','проход на модели'})

    def test_three_levels_with_two_separate_routes(self):
        self.seed()

        def event(время,путь,билет,ссылка,сеть):
            return (время>путь and билет) or (ссылка and сеть)

        for available in (False,True):
            x = dict(время=60,путь=40,билет=available,ссылка=available,сеть=available)
            self.api.teach('Встреча',x,event(**x))
        for _ in range(24):
            result = self.api.predict('Встреча')
            if result['status']=='mapped':
                break
            q = result['question']
            self.api.teach('Встреча',q,event(**q))
        self.assertEqual(result['program']['depth'],3)
        for t in (39,40,41):
            for a,b,c in bits(3):
                x = dict(время=t,путь=40,билет=a,ссылка=b,сеть=c)
                r = self.api.predict('Встреча',x)
                self.assertIs(r['prediction'],event(**x))
                self.assertFalse(r['executable'])

    def test_both_orders_suspend_the_disputed_example(self):
        for i in (0,1):
            values = dict(ab=1,ac=0,bc=-1)
            name = 'пример '+str(i)
            self.api.teach(name,values,bool(i))
            self.assertEqual(self.api.teach(name,values,not i),'conflict')
            for v in (False,True):
                self.assertEqual(self.api.teach(name,values,v),'conflict')
            resume = Intelligence.analogies(self.folder)
            cut = resume.predict(name,values)
            self.assertEqual(cut['status'],'conflict')
            self.assertIsNone(cut['prediction'])
            self.assertEqual(len(self.item(name).events),3)
            self.assertEqual(resume.teach(name,values,True,correct=True),'corrected')
            self.assertTrue(resume.predict(name,values)['prediction'])

    def test_absence_of_source_does_not_promote_predictions(self):
        self.seed()
        self.settle()
        original = self.api.concepts()
        for i in range(10):
            self.api.predict('Музей',dict(museum(),время=100+i))
        self.assertEqual(self.api.concepts(),original)
        self.assertEqual(len(self.item('Музей').active('analog_guess')),10)

    def test_unrelated_concept_survives_revision(self):
        self.seed()
        another = [(dict(a=a,b=b),a!=b) for a,b in bits(2)]
        for x,y in another:
            self.api.teach('Различие',x,y)
        def select():
            return [r for r in self.api.concepts() if any(o['title']=='Различие' for o in r['origins'])]
        saved = select()
        self.assertEqual(len(saved),1)
        self.api.teach('Место',dict(место=1,груз=1),False)
        self.assertEqual(saved,select())

    def test_partial_unrelated_task_does_not_expire_a_prediction(self):
        for x in bits(2):
            self.api.teach('Основание',dict(zip('ab',x)),all(x))
        for v in (False,True):
            self.api.teach('Цель',dict(x=v,y=v),v)
        q = dict(x=True,y=False)
        before = self.api.predict('Цель',q)
        self.api.teach('Третья',dict(x=True,y=True,z=True),True)
        self.assertEqual(self.api.predict('Цель',q),before)
        self.assertEqual(self.api.teach('Цель',q,False),'confirmed')

    def test_rejected_operation_does_not_undo_previous_proof(self):
        self.seed()
        self.settle()
        q = museum()
        # С тремя истинными флагами «ровно два» исключается при любом направлении сравнения.
        self.api.teach('Музей',dict(q,гость=True),True)
        before = self.api.predict('Музей',q)
        for x in bits(4):
            self.api.teach('Другое',dict(zip('abcd',x)),sum(x)==2)
        after = self.api.predict('Музей',q,record=False)
        self.assertGreater(after['spent'],before['spent'])
        self.assertEqual(before['program'],after['program'])
        self.assertEqual(self.api.teach('Музей',q,True),'confirmed')

    def test_new_competitor_reopens_previous_conclusion(self):
        self.seed()
        self.settle()
        q = museum()
        self.assertEqual(self.api.predict('Музей',q)['variants'],1)
        for x in bits(4):
            self.api.teach('Другое',dict(zip('abcd',x)),sum(x)==2)
        after = self.api.predict('Музей')
        self.assertGreater(after['variants'],1)
        self.assertEqual({p['value'] for p in after['alternatives']},{False,True})
        self.assertEqual(self.api.teach('Музей',q,True),'outdated')

    def test_keep_flat_rule_with_an_irrelevant_field(self):
        for x in bits(3):
            self.api.teach('Старое',dict(zip('abc',x)),x[0] and x[1])
        for x in [(False,True,True),(True,False,True),(True,True,False)]:
            self.api.teach('Новое',dict(zip('xyz',x)),x[0] and x[1])
        r = self.api.predict('Новое',dict(x=True,y=True,z=True))
        self.assertIs(r['prediction'],True)
        self.assertEqual(r['variants'],1)
        self.assertFalse(r['executable'])

    def test_four_numbers_preserve_margin_when_one_flat_rule_remains(self):
        self.seed()
        for v in (6,2):
            for i in range(3):
                x = [1,1,1]
                x[i] = 2
                self.api.teach('Бюджет',dict(zip('abcd',[v]+x)),v==6)
        q = dict(a=7,b=2,c=2,d=2)
        r = self.api.predict('Бюджет',q)
        self.assertIs(r['prediction'],True)
        self.assertFalse(r['margin']['stable'])
        self.assertNotEqual(q,r['question'])
        self.assertEqual(r['question']['a']-sum(r['question'][k] for k in 'bcd'),1)
        self.assertIn('другой запас',self.chat.intent('В задаче «Бюджет» a 7, b 2, c 2, d 2?'))

    def test_four_numbers_can_still_use_two_comparisons(self):
        self.seed()
        for x in product((1,2),repeat=4):
            a,b,c,d=x
            self.api.teach('Два сравнения',dict(zip('abcd',x)),a>b and c>d)
        q = dict(a=70,b=60,c=20,d=10)
        before = self.api.predict('Два сравнения',q)
        self.assertEqual(before['status'],'ambiguous')
        self.assertEqual(before['variants'],2)
        probe = before['question']
        self.api.teach('Два сравнения',probe,probe['a']>probe['b'] and probe['c']>probe['d'])
        r = self.api.predict('Два сравнения',q)
        self.assertIs(r['prediction'],True)
        self.assertEqual(r['program']['depth'],2)
