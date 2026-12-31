# SPDX-License-Identifier: AGPL-3.0-only
"""Одинаковые габариты, одинаковые исходные пробы, разные свойства после поворота."""
from pathlib import Path
import sqlite3
from contextlib import closing
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/path) for path in (
    'BOGOM-CORE/v2','BOGOM-INTELLIGENCE','BOGOM-INTELLIGENCE/gpu/text3d','BOGOM-MOTION')]
import affordances
import affordance_dialogue
import facet_dialogue
import facet_memory
import facet_programs as lab
from intelligence import Intelligence
import semantic_grounding as ground
from semantic_memory import Meanings, encode


def block(a, b):
    parts = [['box',0,0,0,.8,.8,.8,0,0,0]]
    for axis, pos, width in [(0,.9,a),(2,.9,b),(1,.9,.72),(0,-.9,.79),(2,-.9,.79),(1,-.9,.58)]:
        center, widths = [0]*3, [width]*3
        center[axis], widths[axis] = pos, .1
        parts.append(['box',*center,*widths,0,0,0])
    return encode(dict(parts=parts, seed=7))


class Programs(TestCase):
    def test_mixed_and_uncertain(self):
        def span(p):
            return [[100,p+1,0,0],[200,2*p+1,0,0]]
        method = dict(axes=['+x','-y'],cut=0)
        obs = {'+x':span(52),'-y':span(30)}
        self.assertTrue(lab.evaluate(method,obs))
        obs['+x']=span(31)
        self.assertIsNone(lab.evaluate(method,obs))
        obs['+x']=span(12)
        self.assertFalse(lab.evaluate(method,obs))
        self.assertIsNone(lab.predict_goal([dict(method,invert=False),dict(method,invert=True)],obs))

    def test_minimum_support_and_no_relabel(self):
        def row(n):
            return dict(scan={a:[[100,n+1,0,0]] for a in lab.FACES},old={'p':n>40})
        rows = [row(n) for n in [20,20,60,60]]
        self.assertFalse(lab.select(rows)['feature'])
        self.assertFalse(lab.select(rows)['link'])
        self.assertIsNone(lab.fit_goal([dict(r,success=True) for r in rows]))

    def test_asymmetric_link_never_assumes_converse(self):
        rows = [dict(old={}, scan={face:[[100,width+1,0,0]] for face,width in
                         zip(lab.FACES, [x,60,y,60,60,60])})
                for x,y in [(10,10),(10,10),(10,80),(80,80),(80,80)]]
        plan = lab.select(rows)['link']
        self.assertFalse(plan['same'])
        self.assertEqual(plan['reverse'],[2])
        with patch.object(lab,'measure',return_value=rows[2]['scan']):
            self.assertIsNone(facet_memory._predict(None,plan)['forecast'])


class Journal(TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)
        self.m = Meanings(self.folder)

    def add(self, a, b, label):
        image = ground.visual(block(a,b))
        i = self.m.remember(dict(kind='display',attempt=label,geometry=image['geometry']),
                            label,visual=image)
        item = affordances.record(self.m,i)
        facet_memory.observe(self.m,item)
        return self.m.get(i)

    def first(self):
        return [self.add(a,b,str(i)) for i,(a,b) in enumerate(
            [(.2,.3),(.25,.33),(.65,.65),(.7,.74)])]

    def test_search_recheck_and_copies(self):
        first=self.first()
        self.add(.2,.3,'copy')
        book=Intelligence.discoveries(self.folder)
        self.assertEqual(len(book.rows),4)
        self.assertEqual(book.plan['feature']['pairs'],4)
        self.assertEqual(book.plan['challenge']['status'],'matched')
        self.assertTrue(all(s['raw'] for s in book.plan['challenge']['samples']))
        self.assertSetEqual(set(book.link['examples']),{e.identity for e in first})
        self.assertIn('девять',facet_dialogue.new_property(book))
        self.assertIn('прогноз',facet_dialogue.experiment(book))
        self.assertFalse(Intelligence.discoveries(self.folder/'guest').rows)
        self.assertFalse(Meanings(self.folder/'guest').path.exists())

    def test_prediction_before_check_and_counterexample_after_restart(self):
        self.first()
        for a,b in [(.22,.25),(.71,.64)]:
            item=self.add(a,b,str(a))
            before,=item.active('facet_prediction')
            after,=item.active('facet_scan')
            link=before.data['link']
            self.assertLess(before.number,after.number)
            self.assertNotIn(item.identity,link['examples'])
            self.assertTrue(set(link['target']['axes']).isdisjoint(before.data['measurements']))
            self.assertEqual(after.data['trial']['status'],'matched')
        saved=item.events
        self.assertEqual(len(Intelligence.discoveries(self.folder).checks),2)
        counter=self.add(.72,.19,'Контрпример')
        revised=Intelligence.discoveries(self.folder)
        self.assertFalse(revised.link)
        self.assertEqual(revised.errors[0]['item'].identity,counter.identity)
        self.assertIn('отозвал',facet_dialogue.relation(revised))
        self.assertEqual(saved, self.m.get(item.identity).events)
        later=self.add(.73,.18,'Дальше')
        self.assertIsNone(later.active('facet_prediction')[0].data['link'])

    def test_same_old_projections_but_different_hidden_side(self):
        for k in (.2,.7):
            def box(x,y,z,w,h,d):
                return ['box',x,y,z,w,h,d,0,0,0]
            parts=[box(0,.1,0,1,.9,1),box(.96,-.9,0,.04,.1,1),
                   box(0,-.9,.96,1,.1,.04),box(0,-.9,0,k,.1,k)]
            image=ground.visual(encode(dict(parts=parts, seed=1)))
            i=self.m.remember(dict(kind='display',geometry=image['geometry']),str(k),visual=image)
            facet_memory.observe(self.m,affordances.record(self.m,i))
        book=Intelligence.discoveries(self.folder)
        self.assertEqual(len(book.rows),2)
        self.assertEqual(book.rows[0]['shape'],book.rows[1]['shape'])
        self.assertEqual(book.plan['feature']['method']['axes'],['-y'])
        self.assertEqual(book.plan['challenge']['status'],'matched')

    def test_interruption_does_not_run_a_new_prediction(self):
        self.first()
        with patch.object(facet_memory,'_verify',side_effect=ValueError):
            with self.assertRaises(ValueError):
                self.add(.22,.29,'Стоп')
        interrupted=self.m.find(lab.VERSION,'facet_prediction')[0]
        self.assertFalse(interrupted.active('facet_scan'))
        before=interrupted.active('facet_prediction')[0]
        with patch.object(facet_memory,'_predict',side_effect=AssertionError):
            facet_memory.observe(self.m,interrupted)
        recovered=self.m.get(interrupted.identity)
        self.assertEqual(recovered.active('facet_prediction'),[before])
        self.assertEqual(recovered.active('facet_scan')[0].data['trial']['status'],'matched')

    def test_lost_evidence(self):
        item=self.add(.2,.3,'А')
        with closing(sqlite3.connect(self.m.path)) as db,db:
            db.execute("DELETE FROM meanings WHERE episode=? AND kind='facet_prediction'",(item.identity,))
        with self.assertRaises(ValueError):
            Intelligence.discoveries(self.folder)

    def test_feedback_needs_a_difference_and_is_reversible(self):
        term='игры в зумы'
        ids=[]
        for a,b in [(.76,.49),(.48,.2),(.2,.48),(.49,.76)]:
            item=self.add(a,b,str(a))
            ids.append(item.identity)
            affordances.Experience(self.m).report(item.identity,term,a>b)
        record=self.add(.64,.3,'Пятый')
        book=Intelligence.functional_concepts(self.folder)
        result=book.forecast(record.identity,term)
        self.assertEqual(result['status'],'facet_hypothesis')
        self.assertTrue(result['discovery']['prediction'])
        self.assertEqual(result['previous']['status'],'unresolved')
        self.assertTrue(all(len(p['axes'])==2 for p in result['discovery']['choices']))
        self.assertIn('разность',affordance_dialogue.assess(book,record.identity,term))
        self.assertIn('Пятый',affordance_dialogue.find(book,term))
        self.assertFalse(record.active('purpose'))
        book.report(ids[0],term,False)
        book=Intelligence.functional_concepts(self.folder)
        new=book.forecast(record.identity,term)
        self.assertEqual(new['discovery']['status'],'withdrawn')
        self.assertNotIn('Пятый',affordance_dialogue.find(book,term))
        self.assertEqual(self.m.get(record.identity).events,record.events)
