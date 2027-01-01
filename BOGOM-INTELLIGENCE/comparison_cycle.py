# SPDX-License-Identifier: AGPL-3.0-only
"""Одна цель, сцена и история решений для нескольких виртуальных механизмов."""
from contextlib import closing
import json


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")
import secrets
from pathlib import Path

from comparison_bench import Bench
from experiment_memory import encode
import execution_memory as execution
import probe_ledger
import surface_trace
from independent_probe import options
from terminal_fixture import recording
from plan_evidence import digest
from reasoning_bench import UNITS,CHANGE
from reasoning_memory import Reasoning
from skill_composition import bind,distance,LIMIT
from skill_library import Skills,ready,scope
from skill_synthesis import consensus

SCHEMA='bogom.comparison/1'
FIELDS={'planned':CHANGE,'balanced':CHANGE,'compression':('compression',),'shift':('shift',)}


class SceneChanged(ValueError):
    """Ссылка из реплики не соответствует текущему снимку."""


def rank(matrix,criterion,weights):
    if criterion in ('balanced','planned'):
        scores=[[distance([r[k] for k in CHANGE],weights) for r in rows] for rows in matrix]
    else:
        scores=[[abs(r[criterion])/UNITS[criterion] for r in rows] for rows in matrix]
    return consensus(scores,LIMIT)


def evaluate(event,criterion):
    """Начальный вывод, до поступления более поздних свидетельств."""
    return _evaluate(event,criterion,execution.Review(event).state())


def _evaluate(event,criterion,audit,*,legacy=False):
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
    if not reason and not legacy and audit['execution']!='confirmed':
        reason='execution_'+audit['execution']
        facts=None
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
    # Измеренный диапазон и обоснованность сравнения — разные утверждения.
    # При малом отрыве можно прочесть измерения, но нельзя назначить победителя.
    if facts and reason in (None,'uncertain') and len(FIELDS[criterion])==1:
        for i in range(len(frozen['objects'])):
            values=[abs(row[i][criterion]) for v in checks for row in v]
            details.append([min(values),max(values)])
    return dict(status='defer' if reason else 'verified',criterion=criterion,
                choice=None if reason else candidate,proposal=candidate,reason=reason,
                errors=errors,objects=frozen['objects'],forecast=event['forecast'],
                forecast_cost=frozen['cost'],check_cost=event['check_cost'],
                response='untrusted' if event['reason'] or not facts else 'measured',
                state='not_inferred',command_ready=False,hardware=False,
                measurement_scope='tested_contacts',whole_surface_checked=False,
                bodies=order,series=event['series'],observed=measured,
                skill_checked=use_skill,intervals_mm=details if not reason else [],
                measured_ranges_mm=details,retry_of=event.get('retry_of'),**audit)


class Comparison:
    def __init__(self,folder,*,bench=None,enabled=lambda:True,witnesses=None):
        self.folder=Path(folder)
        self.skills=Skills(folder)
        self.methods=Reasoning(folder)
        self.bench=bench or Bench()
        self.enabled=enabled
        self.witnesses=dict(witnesses or {})
        execution.roots(self.witnesses,self.bench.channels)
        with closing(self.methods.journal.connect()) as db,db:
            db.execute('CREATE TABLE IF NOT EXISTS comparisons('
                       'id INTEGER PRIMARY KEY,parent TEXT, seed INTEGER UNIQUE,'
                       'payload TEXT, checksum TEXT)')
            execution.install(db)
            probe_ledger.install(db)

    def _read(self,seed=None):
        """Первичный опыт для воспроизведения. Пересмотр читается через review и history."""
        with closing(self.methods.journal.connect()) as db:
            return self._find(db,seed=seed)[0]

    def _find(self,db,*,series=None,seed=None):
        row=None
        link=SCHEMA
        for index,entry in enumerate(db.execute('SELECT * FROM comparisons ORDER BY id'),1):
            n,parent,where,raw,key=entry
            if (index!=n or parent!=link or digest([n,parent,where,raw])!=key):
                raise ValueError('damaged comparison journal')
            link=key
            if (series is None or series==n) and (seed is None or seed==where):
                row=entry
        if row is None:
            return None,None
        n,parent,seed,raw,key=row
        event=json.loads(raw, parse_constant=_reject_json_constant)
        retry=event.get('retry_of')
        if (event['series']!=n or event['schema'] not in (SCHEMA,execution.VERSION)
                or self._freeze(event)!=event['forecast']
                or (retry is None and event['seed']!=seed)
                or (retry is not None and (seed is not None or retry!=n-1 or retry<1))):
            raise ValueError('invalid comparison')
        return event,key

    @staticmethod
    def _freeze(event):
        fields=['schema','seed','series','versions','criterion','preview']
        if event['schema']==execution.VERSION:
            fields+=['episode','fields','witnesses','retry_of']
            if 'probe_profile' in event:
                fields.append('probe_profile')
        return digest([event[k] for k in fields])

    def _report(self,event,key,criterion,*,current=True,active=False,manual=False):
        # Адаптер читает архив без блокировки БД. Изменяемые объекты ему не передаём.
        reader=execution.Review(event)
        incoming=reader.collect(self.witnesses)
        with closing(self.methods.journal.connect()) as db,db:
            db.execute('BEGIN IMMEDIATE' if incoming else 'BEGIN')
            # Пока читали свидетельство, другой сеанс мог дополнить журнал.
            if event['schema']==execution.VERSION:
                audit=execution.Review(event)
                parent=audit.replay(db,key)
                fresh=[(root,item) for root,item in incoming if audit.accept(root,item)]
                audit.append(db,parent,fresh)
            else:
                audit=reader
            if current:
                last=db.execute('SELECT checksum FROM comparisons ORDER BY id DESC LIMIT 1').fetchone()
        # Опровержение уже записано, даже если ответ по старой сцене выдавать нельзя.
        if current and last!=(key,):
            raise SceneChanged('comparison context has changed')
        if active:
            self._check(event['versions'])
        report=_evaluate(event,criterion,audit.state())
        return self._attach(event,key,report,current=current,manual=manual)

    def _attach(self,event,key,report,*,current=True,manual=False):
        with closing(self.methods.journal.connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            if current and db.execute('SELECT checksum FROM comparisons ORDER BY id DESC LIMIT 1').fetchone()!=(key,):
                raise SceneChanged('comparison context has changed')
            if event['schema']==execution.VERSION:
                head=db.execute('SELECT revision FROM contact_heads WHERE series=?',(event['series'],)).fetchone()
                if head!=(report['revision'],):
                    raise SceneChanged('comparison has been revised')
            return probe_ledger.attach(db,event,key,report,manual=manual,enabled=self.enabled)

    def independent(self,series,*,forecast):
        """Независимая проба только на сохранённой виртуальной копии данной серии."""
        with closing(self.methods.journal.connect()) as db:
            event,key=self._find(db)
        if not event or event['series']!=series or event['forecast']!=forecast:
            raise SceneChanged('comparison context has changed')
        if not self.enabled():
            raise InterruptedError('paused')
        return self._report(event,key,event['criterion'],manual=True)

    def latest(self):
        with closing(self.methods.journal.connect()) as db:
            event,key=self._find(db)
        return self._report(event,key,event['criterion']) if event else None

    def review(self,series):
        """Принять запоздавшие факты и пересчитать в том числе уже прошедшую серию."""
        with closing(self.methods.journal.connect()) as db:
            event,key=self._find(db,series=series)
        if not event:
            raise SceneChanged('unknown comparison')
        return self._report(event,key,event['criterion'],current=False)

    def history(self,series,criterion=None):
        """Вывод на каждом шаге пересмотра. Архив не участвует в выборе."""
        with closing(self.methods.journal.connect()) as db,db:
            db.execute('BEGIN')
            event,key=self._find(db,series=series)
            if not event:
                raise SceneChanged('unknown comparison')
            criterion=criterion or event['criterion']
            if criterion not in FIELDS or not set(FIELDS[criterion])<=set(event['fields']):
                raise ValueError('missing forecast')
            audit=execution.Review(event)
            states=[audit.state()]
            if event['schema']==execution.VERSION:
                audit.replay(db,key,states)
            reports=[]
            steps=probe_ledger.revision_steps(db,series,event['criterion'])
            for state in states:
                for before in [*steps.get(state['revision'],()),None]:
                    report=_evaluate(event,criterion,json.loads(encode(state), parse_constant=_reject_json_constant))
                    reports.append(dict(probe_ledger.attach(db,event,key,report,before=before),
                                        historical=True))
            if event['schema']==SCHEMA:
                # Только воспроизведение старого правила сравнения. В действующем
                # выводе всегда остаётся missing, пока нет нового опыта.
                archived=_evaluate(event,criterion,states[0],legacy=True)
                reports[0]['legacy_choice']=archived['choice']
            return reports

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
        return self._run(seed,count,criterion,None)

    def retest(self,series,*,forecast):
        '''Отдельный прогон виртуальной сцены. Прежняя попытка остаётся в журнале.'''
        with closing(self.methods.journal.connect()) as db:
            event,key=self._find(db)
        if not event or event['series']!=series or event['forecast']!=forecast:
            raise SceneChanged('comparison context has changed')
        self._report(event,key,event['criterion'])
        return self._run(event['seed'],len(event['preview']['objects']),event['criterion'],event)

    def _run(self,seed,count,criterion,prior):
        if (type(seed) is not int or not 10**9<=seed<2*10**9 or
                type(count) is not int or count not in (2,3) or criterion not in FIELDS):
            raise ValueError('invalid task')
        versions,plan,course,skill,states=self._sources()
        if not self.enabled() or course['paused']:
            raise InterruptedError('paused')
        if not ready(plan,course):
            raise ValueError('unverified plan')
        with closing(self.methods.journal.connect()) as db:
            if prior is None and self._find(db,seed=seed)[0]:
                raise ValueError('duplicate event')
            last,_=self._find(db)
        if prior and (not last or last['forecast']!=prior['forecast']):
            raise SceneChanged('comparison context has changed')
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
        if prior:
            for a,b in zip(prior['preview']['objects'],preview['objects']):
                if any(b.get(k)!=v for k,v in a.items()):
                    raise SceneChanged('different objects')
        event=dict(schema=execution.VERSION,seed=seed,series=n,versions=versions,criterion=criterion,
                   episode=secrets.token_hex(16),retry_of=prior['series'] if prior else None,
                   witnesses=execution.roots(self.witnesses,self.bench.channels),
                   preview=preview,fields=sorted(set.intersection(*(set(m) for m in models.values()))))
        event['probe_profile']=json.loads(encode(options(self.bench.plates,self.bench.channels,
                                                      event['witnesses'],self.bench.probe_budget)), parse_constant=_reject_json_constant)
        event['probe_profile']['surface']=surface_trace.VERSION
        stamp=self._freeze(event)
        with recording() as endpoints:
            facts,spent,reason=self.bench.verify(books,stamp,preview,seed,self.enabled)
        event['endpoints']=endpoints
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
        audit=execution.Review(event)
        packet=audit.collect(self.witnesses)
        raw=encode(event)
        if len(raw)>250000:
            raise ValueError('comparison too large')
        self._check(versions)
        with closing(self.methods.journal.connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            index,parent=db.execute('SELECT id,checksum FROM comparisons ORDER BY id DESC LIMIT 1').fetchone() or (0,SCHEMA)
            if index!=n-1 or not self.enabled():
                raise ValueError('stale comparison')
            # Только первая попытка владеет уникальным seed. У повтора своя серия,
            # в её содержимом остаются исходный seed и ссылка на прежний опыт.
            identity=None if prior else seed
            key=digest([n,parent,identity,raw])
            db.execute('INSERT INTO comparisons VALUES(?,?,?,?,?)',(n,parent,identity,raw,key))
            execution.start(db,n,key)
            audit.append(db,key,packet)
            probe_ledger.start(db,n,key)
        # Отмена дополнительной пробы не должна откатывать основной опыт.
        report=_evaluate(event,criterion,audit.state())
        return self._attach(event,key,report)

    def revisit(self,series,criterion,*,historical=False,forecast=None):
        with closing(self.methods.journal.connect()) as db:
            event,key=self._find(db)
        if not event or series!=event['series'] or (forecast is not None and forecast!=event['forecast']):
            raise SceneChanged('comparison context has changed')
        if criterion not in FIELDS:
            raise ValueError('unknown comparison')
        if not set(FIELDS[criterion])<=set(event['fields']):
            raise ValueError('missing forecast')
        return self._report(event,key,criterion,active=not historical)
