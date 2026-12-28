# SPDX-License-Identifier: AGPL-3.0-only
"""Одна цель, сцена и история решений для нескольких виртуальных механизмов."""
from contextlib import closing
import json
from pathlib import Path

from comparison_bench import Bench
from experiment_memory import encode
from plan_evidence import digest
from reasoning_bench import UNITS,CHANGE
from reasoning_memory import Reasoning
from skill_composition import bind,distance,LIMIT
from skill_library import Skills,ready,scope
from skill_synthesis import consensus

SCHEMA='bogom.comparison/1'
FIELDS={'planned':CHANGE,'balanced':CHANGE,'compression':('compression',),'shift':('shift',)}


def rank(matrix,criterion,weights):
    if criterion in ('balanced','planned'):
        scores=[[distance([r[k] for k in CHANGE],weights) for r in rows] for rows in matrix]
    else:
        scores=[[abs(r[criterion])/UNITS[criterion] for r in rows] for rows in matrix]
    return consensus(scores,LIMIT)


def evaluate(event,criterion):
    """Смена вопроса пересчитывает вывод на тех же показаниях, без нового голоса."""
    frozen=event['preview']
    order=frozen['order']
    forecast=[[r['values'] for r in frozen['models'][b]] for b in order]
    weights=frozen['weights'] if criterion=='planned' else [1,1]
    use_skill=(criterion in ('balanced','planned') and weights==frozen['weights']
               and frozen['shortlist'] is not None)
    candidate=rank(forecast,criterion,weights)
    facts=event['facts']
    reason=event['reason']
    measured=None
    errors=[]
    if not reason:
        checks=[[[pair[j]['values'] for pair in facts[b]] for b in order] for j in (0,1)]
        for i,b in enumerate(order):
            for n,x in enumerate(forecast[i]):
                for k in FIELDS[criterion]:
                    if any(abs(x[k]-v[i][n][k])>UNITS[k] for v in checks):
                        errors.append([b,n,k])
        choices=[rank(v,criterion,weights) for v in checks]
        measured=choices[0] if choices[0]==choices[1] else None
        if errors:
            reason='contradiction'
        elif candidate is None or measured is None:
            reason='uncertain'
        elif measured!=candidate:
            reason='mismatch'
        elif use_skill and candidate not in frozen['shortlist']:
            reason='skill_conflict'
    details=[]
    if facts and not reason and len(FIELDS[criterion])==1:
        for i in range(len(frozen['objects'])):
            values=[abs(row[i][criterion]) for v in checks for row in v]
            details.append([min(values),max(values)])
    return dict(status='defer' if reason else 'verified',criterion=criterion,
                choice=None if reason else candidate,proposal=candidate,reason=reason,
                errors=errors,objects=frozen['objects'],forecast=event['forecast'],
                forecast_cost=frozen['cost'],check_cost=event['check_cost'],
                response='untrusted' if event['reason'] else 'measured',
                state='not_inferred',command_ready=False,hardware=False,
                bodies=order,series=event['series'],observed=measured,
                skill_checked=use_skill,intervals_mm=details)


class Comparison:
    def __init__(self,folder,*,bench=None,enabled=lambda:True):
        self.folder=Path(folder)
        self.skills=Skills(folder)
        self.methods=Reasoning(folder)
        self.bench=bench or Bench()
        self.enabled=enabled
        with closing(self.methods.journal.connect()) as db,db:
            db.execute('CREATE TABLE IF NOT EXISTS comparisons('
                       'id INTEGER PRIMARY KEY,parent TEXT, seed INTEGER UNIQUE,'
                       'payload TEXT, checksum TEXT)')

    def _read(self,seed=None):
        with closing(self.methods.journal.connect()) as db:
            row=None
            link=SCHEMA
            for index,entry in enumerate(db.execute('SELECT * FROM comparisons ORDER BY id'),1):
                n,parent,where,raw,key=entry
                if (index!=n or parent!=link or digest([n,parent,where,raw])!=key):
                    raise ValueError('damaged comparison journal')
                link=key
                if seed is None or seed==where:
                    row=entry
            if row is None:
                return None
            n,parent,seed,raw,key=row
            event=json.loads(raw)
            if (event['series']!=n or event['seed']!=seed or event['schema']!=SCHEMA or
                    self._freeze(event)!=event['forecast']):
                raise ValueError('invalid comparison')
            return event

    def latest(self):
        event=self._read()
        return evaluate(event,event['criterion']) if event else None

    @staticmethod
    def _freeze(event):
        return digest([event[k] for k in ('schema','seed','series','versions','criterion','preview')])

    def _sources(self):
        plan_id,plan=self.skills.horizon.head()
        lesson_id,course=self.skills.horizon.course.head()
        skill_id,skill=self.skills.head()
        _,states,_=self.methods.history()
        versions=digest([plan_id,lesson_id,skill_id,
                         {k:[v['archive'],v['active']] for k,v in states.items()},
                         self.bench.channels])
        return versions,plan,course,skill,states

    def _check(self,versions):
        if not self.enabled():
            raise InterruptedError('paused')
        if self._sources()[0]!=versions:
            raise ValueError('changed conditions')

    def run(self,seed,count,criterion):
        if (type(seed) is not int or not 10**9<=seed<2*10**9 or
                type(count) is not int or count not in (2,3) or criterion not in FIELDS):
            raise ValueError('invalid task')
        versions,plan,course,skill,states=self._sources()
        if not self.enabled() or course['paused']:
            raise InterruptedError('paused')
        if not ready(plan,course):
            raise ValueError('unverified plan')
        if self._read(seed):
            raise ValueError('duplicate event')
        last=self._read()
        n=1 if not last else last['series']+1
        books=self.skills.horizon.course.books()
        order=plan['route']['order']
        if (set(order)!=set(books) or len(order)!=len(books) or len(order)<2 or
                bind(books,course)!=plan['bindings']):
            raise ValueError('unbound plan')
        models={}
        for body in order:
            state=states.get(body)
            if (not state or state['archive']!=books[body].key or
                    not all(k in state['active'] for k in FIELDS[criterion])):
                raise ValueError('missing or withdrawn method')
            models[body]=state['active']
        # У отборочного навыка свой критерий. Для другого веса его совет неприменим.
        active=skill.get('active') if skill and skill['scope']==scope(plan) else None
        program=None
        if active and active['scope']==scope(plan) and active['body']==order[0]:
            program=active['program']
        preview=self.bench.preview(books,models,order,program,seed,count,self.enabled)
        preview['weights']=plan['goal']['weights']
        for body in order:
            if ([r['object'] for r in preview['models'][body]]!=[o['id'] for o in preview['objects']]
                    or len(preview['objects'])!=count):
                raise ValueError('unknown subject')
        event=dict(schema=SCHEMA,seed=seed,series=n,versions=versions,criterion=criterion,
                   preview=preview,fields=sorted(set.intersection(*(set(m) for m in models.values()))))
        stamp=self._freeze(event)
        facts,spent,reason=self.bench.verify(books,stamp,preview,seed,self.enabled)
        if stamp!=self._freeze(event):
            raise ValueError('forecast changed during verification')
        if not reason:
            if not facts or set(facts)!=set(order):
                raise ValueError('incomplete control')
            for body in order:
                if len(facts[body])!=count:
                    raise ValueError('incomplete control')
                for obj,pair in zip(preview['objects'],facts[body]):
                    if self.bench.check(books[body],obj,pair,stamp):
                        raise ValueError('invalid binding')
        event.update(forecast=stamp,facts=facts,check_cost=spent,reason=reason)
        report=evaluate(event,criterion)
        raw=encode(event)
        if len(raw)>250000:
            raise ValueError('comparison too large')
        self._check(versions)
        with closing(self.methods.journal.connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            index,parent=db.execute('SELECT id,checksum FROM comparisons ORDER BY id DESC LIMIT 1').fetchone() or (0,SCHEMA)
            if index!=n-1 or not self.enabled():
                raise ValueError('stale comparison')
            db.execute('INSERT INTO comparisons VALUES(?,?,?,?,?)',
                       (n,parent,seed,raw,digest([n,parent,seed,raw])))
        return report

    def revisit(self,series,criterion,*,historical=False):
        event=self._read()
        if not event or series!=event['series'] or criterion not in FIELDS:
            raise ValueError('unknown comparison')
        if not historical:
            self._check(event['versions'])
        if not set(FIELDS[criterion])<=set(event['fields']):
            raise ValueError('missing forecast')
        return evaluate(event,criterion)
