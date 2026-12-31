# SPDX-License-Identifier: AGPL-3.0-only
"""Анонимные формы, ложные сходства, прогноз до большой пробы и пересмотр."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/path) for path in (
    'BOGOM-CORE/v2','BOGOM-INTELLIGENCE','BOGOM-INTELLIGENCE/gpu/text3d','BOGOM-MOTION')]
import affordances
from affordances import Example, Experience, discover, predict
from desktop_dialogue import Dialogue
from intelligence import Intelligence
from semantic_dialogue import Conversation, UNVERIFIED
from semantic_memory import Meanings
import shape_trials
import solids


def box(x, y, z, w, h, d):
    return ['box', x, y, z, w, h, d, 0, 0, 0]


def frame(opening=.7):
    size = (1-opening)/2
    return [b for sign in (-1, 1) for b in (
        box(sign*(1-size),0,0,size,.6,1), box(0,0,sign*(1-size),opening,.6,size))]


def tray(opening=.7):
    return frame(opening) + [box(0,-.55,0,1,.05,1)]


def probe(parts):
    return shape_trials.examine(*solids.mesh(parts))['outcomes']


class Probes(unittest.TestCase):
    def test_equal_bounding_boxes_different_actions(self):
        for parts, field in ((frame(), 'through'), (tray(), 'retain'),
                             ([box(0,0,0,1,.6,1)], 'rest')):
            result = probe(parts)
            self.assertTrue(result[field+'/40'])
            for action in set(shape_trials.ACTIONS) - {field}:
                self.assertFalse(result[action+'/40'])

    def test_side_hole_slot_and_flip(self):
        self.assertTrue(probe([['ring',0,0,0,1,.3,1,90,0,0]])['through/40'])
        self.assertFalse(probe(frame()[:-1])['through/10'])
        self.assertFalse(probe(tray()[:-2] + [tray()[-1]])['retain/10'])
        inverted = frame()+[box(0,.55,0,1,.05,1)]
        self.assertFalse(probe(inverted)['retain/10'])
        self.assertTrue(probe(inverted)['rest/40'])

    def test_payload_size_and_equivalent_scale(self):
        parts = tray(.30)
        scaled = [[p[0],*(v*2 for v in p[1:7]),0,0,0] for p in parts]
        outcome = probe(parts)
        self.assertTrue(outcome['retain/20'])
        self.assertFalse(outcome['retain/40'])
        self.assertEqual(outcome, probe(scaled))

    def test_thin_bar_between_both_rasters_requires_a_path_check(self):
        bare = frame(.62)
        trap = bare + [box(.01, 0, 0, .001, .1, 1)]
        self.assertTrue(probe(bare)['through/40'])
        result = shape_trials.examine(*solids.mesh(trap))
        for view in result['scans']:
            candidates, confirmed, attempts = view['trials']['40']['through']['y']
            self.assertGreater(candidates, 0)
            self.assertGreater(attempts, 0)
            self.assertIsNone(confirmed)
        self.assertIsNone(result['outcomes']['through/40'])
        self.assertTrue(result['outcomes']['through/20'])

    def test_use_stays_bound_to_the_actual_trial_with_equal_projections(self):
        def row(name, parts, uses):
            result = shape_trials.examine(*solids.mesh(parts))
            return Example(name, affordances.projection(result['scans']),
                           result['outcomes'], (), uses)
        bare = row('bare', frame(.62), {})
        trap = row('trap', frame(.62)+[box(.01, 0, 0, .001, .1, 1)], {'large': True})
        self.assertEqual(bare.shape, trap.shape)
        other = row('other', frame(.74), {'large': True})
        small = row('small', frame(.32), {'large': False})
        target = row('target', frame(.86), {})
        # Полезное свойство есть у копии без отзыва. У самого примера проход не доказан.
        for pair in ([bare,trap],[trap,bare]):
            result = predict(pair+[other,small], target, 'large')
            self.assertEqual(result['status'], 'unresolved')
            self.assertEqual(result['positive'], 2)

    def test_partial_readings_and_order(self):
        order = []
        def check(partial):
            for row in partial:
                self.assertEqual(set(row['trials']), {'10','20'})
            order.append('forecast')
            return {'recorded': True}
        result = shape_trials.examine(*solids.mesh(tray()), anticipate=check)
        self.assertEqual(order, ['forecast'])
        self.assertTrue(result['forecast']['recorded'])
        with self.assertRaises(ValueError):
            shape_trials.outcomes(result['scans'][:1])
        result['scans'][0]['trials']['20']['retain'][0] = 0.
        self.assertIsNone(shape_trials.outcomes(result['scans'])['retain/20'])
        for scan, axis in zip(result['scans'], ('x','y')):
            scan['trials']['20']['through'][axis] = [1,26]
        self.assertIsNone(shape_trials.outcomes(result['scans'])['through/20'])

    def test_closed_concepts_allow_multiple_memberships(self):
        rows = [Example(str(i), str(i), {k:True for k in s}, (), {}) for i,s in enumerate(
            ('ab', 'ab', 'ac', 'bc'))]
        groups = discover(rows)
        self.assertEqual({frozenset(x) for x in ('a','b','c','ab')}, {g.properties for g in groups})
        self.assertEqual(discover(rows[::-1]+[rows[0]]), groups)
        self.assertEqual(discover(rows[:1]*10), [])

    def test_new_use_requires_contrasts_and_consistent_alternatives(self):
        def row(i, a, b, goal):
            return Example(i,i,dict(a=a,b=b),(),{17:goal})
        good = [row('u',True,True,True),row('v',True,True,True)]
        new = row('x',True,True,False)
        self.assertEqual(predict(good, new, 17)['status'], 'few')
        both = good+[row('w',False,False,False)]
        self.assertEqual(predict(both, new, 17)['status'],'hypothesis')
        self.assertEqual(predict(both, row('x',True,None,True), 17)['status'],'defer')
        self.assertEqual(predict(both+[row('z',True,True,False)],new,17)['status'],'unresolved')
        self.assertEqual(predict(both+[row('u',True,True,False)],new,17)['status'],'conflict')
        self.assertEqual(predict(both,good[0],17)['status'],'few')


class FunctionalMemory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.restart()

    def restart(self):
        self.chat = Conversation(self.folder)
        self.d = Dialogue()
        self.d.intelligence = SimpleNamespace(semantics=self.chat)
        self.d.storage = self.folder/'shapes'
        self.seq = 0

    def turn(self, text, **kw):
        self.seq += 1
        return self.chat.handle(self.d,dict(id=self.seq,text=text,**kw)) or {}

    def ask(self, text):
        result = self.turn(text)
        self.assertNotIn('generate', result)
        return result.get('answer') or ''

    def show(self, text, alias):
        event = self.turn('Покажи '+text)
        self.assertIn('program',event)
        self.turn('Покажи '+text,ready=event['id'])
        self.assertIn('Запомнил',self.ask('Назови это '+alias))
        return self.chat.focus

    def test_new_category_copies_and_isolation(self):
        self.show('куб','Зум')
        self.restart()
        self.show('куб','Рам')
        self.assertFalse(Intelligence.functional_concepts(self.folder).concepts)
        self.show('тарелку','Мар')
        self.assertIn('площадку',self.ask('Для чего это нужно?'))
        self.assertIn('опора',self.ask('Что общего у Зум и Мар?'))
        self.assertIn('опора',self.ask('Какие понятия ты сформировал?'))
        self.assertIn('площадку',self.ask('Для чего нужна Мар?'))
        self.assertFalse(Intelligence.functional_concepts(self.folder/'guest').concepts)
        self.assertFalse(Meanings(self.folder/'guest').path.exists())

    def test_automatic_hypothesis_counterexample_and_revision(self):
        self.show('куб','Зум')
        self.show('тарелку','Мар')
        self.show('шар','Сфера')
        self.show('цилиндр','Плюс')
        self.assertIn('подтвердила',self.ask('Прогноз подтвердился?'))
        parent = self.show('узкую башню','Узел')
        self.assertIn('ошибся',self.ask('Прогноз подтвердился?'))
        self.restart()
        item = self.chat.memory.get(parent)
        self.assertTrue(affordances.read(item).effects['rest/20'])
        self.assertFalse(affordances.read(item).effects['rest/40'])
        raw = item.active('shape_trial')[0]
        self.show('стол','Совет')
        book = Intelligence.functional_concepts(self.folder)
        subset = [g for g in book.concepts if 'rest/40' in g.properties]
        self.assertTrue(subset)
        self.assertTrue(all(affordances.read(item).shape not in c.shapes for c in subset))
        self.assertEqual(raw, self.chat.memory.get(parent).active('shape_trial')[0])

    def test_arbitrary_goal_no_leakage_revision_and_replay(self):
        for word, label in [('куб','Зум'), ('тарелку','Мар'), ('шар','Хир')]:
            self.show(word,label)
        self.ask('Я проверил, Зум подходит для игры в зори')
        self.ask('Я проверил, Мар подходит для игры в зори')
        self.ask('Я проверил, Хир не подходит для игры в зори')
        self.restart()
        target = self.show('цилиндр','Айс')
        self.assertIn('Предполагаю',self.ask('Подойдёт ли Айс для игры в зори?'))
        self.assertFalse(self.chat.memory.get(target).active('purpose'))
        self.assertIn('опроверг',self.ask('Я проверил, Айс не подходит для игры в зори'))
        self.assertIn('Повторный',self.ask('Я проверил, Айс не подходит для игры в зори'))
        self.restart()
        self.assertIn('не подходит',self.ask('Подойдёт ли Айс для игры в зори?'))
        self.ask('Я проверил, Айс подходит для игры в зори')
        record = self.chat.memory.get(target)
        self.assertEqual(len(record.active('purpose')),1)
        self.assertEqual(len([r for r in record.events if r.kind=='purpose']),2)

    def test_unverified_wrong_version_and_false_evidence(self):
        token = self.turn('Покажи куб')['id']
        self.turn('Покажи куб',ready=token+200)
        self.assertFalse(Intelligence.functional_concepts(self.folder).examples)
        self.turn('Покажи куб',ready=token)
        identity = self.chat.focus
        self.ask('Назови это Зум')
        self.ask('Я проверил, Зум подходит для обеда?')
        self.assertFalse(self.chat.memory.get(identity).active('purpose'))
        with patch('solids.mesh',return_value=([(0,0,0),(1,1,1)], [])):
            self.assertEqual(self.ask('Для чего нужен Зум?'),UNVERIFIED)
        with closing(sqlite3.connect(self.chat.memory.path)) as db,db:
            db.execute("UPDATE meanings SET payload='{}' WHERE kind='shape_trial'")
        self.assertEqual(self.ask('Для чего нужен Зум?'), UNVERIFIED)

    def test_no_properties_from_label_or_bounding_box(self):
        self.ask('Запомни слово Колба — сосуд для воды')
        self.assertFalse(Intelligence.functional_concepts(self.folder).examples)
        fake = self.chat.memory.remember(dict(kind='comparison', series=1),'ложная колба',
                                         visual=dict(geometry='wrong',program='not mesh'))
        self.assertIsNone(affordances.record(self.chat.memory,fake))
        self.show('шар','Колба')
        self.assertIn('не подсказали',self.ask('Для чего нужна Колба?'))
