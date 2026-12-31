# SPDX-License-Identifier: AGPL-3.0-only
"""Контроль причины на копии, включая альтернативную причину и повтор без действия."""
from contextlib import closing
from copy import deepcopy
from itertools import permutations
from pathlib import Path
import sqlite3
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/path) for path in (
    'BOGOM-CORE/v2','BOGOM-INTELLIGENCE','BOGOM-INTELLIGENCE/gpu/text3d','BOGOM-MOTION')]
from test_affordances import frame, box
from test_facet_discovery import block
from intelligence import Intelligence
from semantic_memory import Meanings, encode
import cause_dialogue
import cause_memory
import semantic_grounding as ground
from semantic_dialogue import Conversation
import shape_causes as model
import solids


def bar(x=0, y=0):
    return box(x,y,0,.001,.04,.6)


def measure(parts, size=20, budget=model.LIMIT):
    return model.passage(parts,model.route_plan(parts,size,budget))


class Interventions(TestCase):
    def test_control_single_and_joint(self):
        clean = frame()
        one = clean+[bar(.01)]
        two = one+[bar(.02,.2)]
        old = deepcopy(two)
        self.assertEqual(measure(clean)['status'],'clear')
        self.assertEqual(measure(one)['blockers'],[4])
        report = measure(two)
        self.assertEqual(report['status'],'joint')
        self.assertEqual(report['blockers'],[4,5])
        self.assertFalse(report['executable'])
        for index in (4,5):
            self.assertEqual(measure(two[:index]+two[index+1:])['status'],'single')
        self.assertEqual(two,old)

    def test_fixed_frame_orders_and_scale(self):
        # Далёкая деталь задаёт единицу длины. Удаление других частей её не меняет.
        parts = [bar(.09),bar(.15),box(0,0,.95,1,.1,.05)]
        for order in permutations(parts):
            expected=[i for i,p in enumerate(order) if p[1]!=0]
            self.assertEqual(measure(list(order),10)['blockers'],[order.index(parts[0])])
            scaled=[[p[0],*(v*7 for v in p[1:7]),0,0,0] for p in order]
            self.assertEqual(measure(scaled,20)['blockers'],expected)
            self.assertEqual(measure(scaled,10)['status'],'single')

    def test_ring_and_empty_model_are_not_positive_repairs(self):
        self.assertEqual(measure([['ring',0,0,0,1,.3,1,0,0,0]])['status'],'clear')
        report = measure([bar()])
        self.assertEqual(report['status'],'no_remainder')
        self.assertTrue(all(c['keep'] for c in report['trace']))

    def test_unknown_boundary_no_spurious_negative(self):
        self.assertEqual(measure(frame()+[bar(.201)])['status'],'boundary')
        self.assertEqual(measure(frame()+[bar(.2009)])['status'],'single')
        self.assertEqual(measure(frame()+[bar(.2011)])['status'],'clear')
        report=measure(frame()+[bar()],budget=2)
        self.assertEqual(report['status'],'budget')
        self.assertFalse(report['blockers'])

    def test_conflicting_confirmation_or_changed_object(self):
        parts=frame()+[bar()]
        with patch.object(model,'_clip',return_value=False):
            report=measure(parts)
            self.assertEqual(report['status'],'inconsistent')
            self.assertFalse(report['blockers'])
        with self.assertRaises(ValueError):
            model.passage(frame(),model.route_plan(parts,20))
        with self.assertRaises(ValueError):
            measure(parts,25)

    def test_fixed_units_and_common_dimension(self):
        link=dict(source=dict(axes=['+x'],cut=60),target=dict(axes=['-x'],cut=60),same=True)
        mesh=solids.mesh([box(0,0,0,1,1,1)])
        old=deepcopy(mesh)
        report=model.contrast(mesh,model.link_plan(mesh,link))
        self.assertEqual(report['status'],'cochange')
        self.assertEqual(report['baseline'],report['restored'])
        self.assertEqual(mesh,old)
        self.assertFalse(report['executable'])
        long=solids.mesh([box(0,0,0,2,1,1)])
        self.assertNotIn('x',model.link_plan(long,link)['axes'])

    def test_one_way_and_hidden_changes(self):
        self.assertTrue(model._holds(dict(source=False,target=True),dict(same=False)))
        self.assertFalse(model._holds(dict(source=False,target=True),dict(same=True)))
        self.assertIsNone(model._holds(dict(source=None,target=True),dict(same=False)))
        mesh=solids.mesh([box(0,0,0,1,1,1)])
        link=dict(source=dict(axes=['+x'],cut=60),target=dict(axes=['+y'],cut=60),same=True)
        values=[dict(source=True,target=True),dict(source=False,target=True),dict(source=False,target=False)]
        with patch.object(model,'_probe',side_effect=values):
            self.assertEqual(model.contrast(mesh,model.link_plan(mesh,link))['status'],'unstable')


class Memory(TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.memory=Meanings(self.folder)

    def add(self, name, program):
        image=ground.visual(program)
        i=self.memory.remember(dict(kind='display',attempt=name,geometry=image['geometry']),name,visual=image)
        self.memory.add(i,'name',dict(text=name))
        return i

    def test_restart_replay_and_scope(self):
        i=self.add('Круг',encode(dict(seed=0,parts=frame()+[bar()])))
        j=self.add('Башня',encode(dict(seed=1,parts=frame())))
        before=self.memory.get(j)
        cause_memory.study(self.memory,i)
        saved=self.memory.get(i)
        self.assertLess(saved.active('cause_plan')[0].number,saved.active('cause_result')[0].number)
        self.assertEqual(Intelligence.passage_test(self.folder,i,replay=True)['blockers'],[4])
        self.assertEqual(self.memory.get(i),saved)
        self.assertEqual(self.memory.get(j),before)
        self.assertEqual(Intelligence.passage_test(self.folder,j)['status'],'clear')
        self.assertEqual(self.memory.get(i),saved)
        with self.assertRaises(ValueError):
            Intelligence.passage_test(self.folder/'guest',i)
        self.assertFalse((self.folder/'guest').exists())

    def test_recovery_and_broken_history(self):
        i=self.add('Шар',encode(dict(seed=0,parts=frame()+[bar()])))
        with patch.object(model,'passage',side_effect=ValueError):
            with self.assertRaises(ValueError):
                cause_memory.route(self.memory,i)
        first=self.memory.get(i).active('cause_plan')
        self.assertEqual(len(first),1)
        with self.assertRaises(ValueError):
            cause_memory.route(self.memory,i,replay=True)
        self.assertEqual(cause_memory.route(self.memory,i)['status'],'single')
        self.assertEqual(self.memory.get(i).active('cause_plan'),first)
        with closing(sqlite3.connect(self.memory.path)) as db,db:
            db.execute("DELETE FROM meanings WHERE episode=? AND kind='cause_plan'",(i,))
        with self.assertRaises(ValueError):
            cause_memory.route(self.memory,i)

    def test_words_or_bounds_do_not_prove_a_path(self):
        word=self.memory.define('Круг','сплошной')
        with self.assertRaises(ValueError):
            cause_memory.route(self.memory,word)
        other=self.memory.remember(dict(kind='comparison',series=1),'Круг',visual=dict(geometry='x'))
        with self.assertRaises(ValueError):
            cause_memory.route(self.memory,other)

    def test_question_identifies_object_and_does_not_issue_actions(self):
        i=self.add('Лад',encode(dict(seed=1,parts=frame()+[bar(.15)])))
        chat=Conversation(self.folder)
        self.assertIn('открылся',chat.intent('Что мешает проходу у Лад?'))
        self.assertEqual(chat.focus,i)
        self.assertIn('свободен',chat.intent('Проверь проход у Лад для детали 10%'))
        self.assertEqual(len(self.memory.get(i).active('cause_result')),2)
        self.assertIn('открылся',chat.intent('Что будет, если убрать часть 5?'))
        self.assertFalse(chat.intent('Убери часть 5'))
        self.assertIn('Уточни',chat.intent('Проверь проход у Незнакомца'))

    def test_standing_ring_has_a_free_horizontal_path(self):
        image = encode(dict(seed=2,parts=[['ring',0,0,0,1,.3,1,90,0,0]]))
        i=self.add('Кольцо',image)
        chat=Conversation(self.folder)
        chat.study(i)
        message=chat.intent('Почему деталь не проходит у Кольцо?')
        self.assertIn('перекрыт',message)
        self.assertIn('другой путь',message)
        self.assertIn('спереди назад',message)
        self.assertEqual(self.memory.get(i).origin['visual']['program'],image)

    def test_automatic_link_and_its_replay(self):
        for k,(a,b) in enumerate([(.2,.3),(.25,.33),(.65,.65),(.7,.74)]):
            i=self.add(str(k),block(a,b))
            Conversation(self.folder).study(i)
        first=self.memory.get(i)
        self.assertEqual(len(first.active('cause_result')),2)
        report=Intelligence.test_relation(self.folder,i,replay=True)
        self.assertEqual(report['status'],'counterexample')
        self.assertEqual(report['trials'][-1]['changed'],['source'])
        self.assertEqual(self.memory.get(i),first)
        book=Intelligence.discoveries(self.folder)
        self.assertTrue(book.link)
        self.assertIn('не годится',cause_dialogue.explain_link(book))
        self.assertFalse(book.checks)
