# SPDX-License-Identifier: AGPL-3.0-only
"""Связь задач с примерами, опытами на форме и проверяемыми прогнозами."""
import concept_learning as gaps
from semantic_memory import digest, encode, key
from analogy_rules import learn, reason, fits
from abstraction_memory import Library
from abstraction_rules import MAX_INPUTS, extract, variants

VERSION = 'analogies/1'
POLICY = 'roles/3'


def task(name):
    if not isinstance(name,str) or not 1 <= len(key(name)) <= 80:
        raise ValueError('invalid task')
    return dict(kind='problem',task=key(name))


def sample(values):
    if isinstance(values,dict) and set(values)=={'схема'}:
        from state_search import parse, show
        if not isinstance(values['схема'],str):
            raise ValueError('invalid expression')
        return ['схема'],'expression',(show(parse(key(values['схема']))),)
    if not isinstance(values,dict) or not 2 <= len(values) <= MAX_INPUTS:
        raise ValueError('two to six fields required')
    fields = {}
    for name,value in values.items():
        if not isinstance(name,str) or not 1 <= len(key(name)) <= 48 or key(name) in fields:
            raise ValueError('invalid role')
        fields[key(name)] = value
    names = sorted(fields)
    x = tuple(fields[k] for k in names)
    if all(type(v) is bool for v in x):
        return names,'bits',x
    if all(type(v) is int and abs(v)<=10**9 for v in x):
        return names,'numbers',x
    if (sum(type(v) is int for v in x)>=2
            and all(type(v) is bool or (type(v) is int and abs(v)<=10**9) for v in x)):
        return names,'mixed/'+''.join('b' if type(v) is bool else 'n' for v in x),x
    raise ValueError('mixed or invalid values')


def examples(item):
    return [e for e in item.active('analog_fact') if e.term==VERSION] if item else []


def rows(events):
    facts = {tuple(e.data['inputs']):e.data['outcome'] for e in events}
    if len(facts)!=len(events):
        raise ValueError('duplicate current observation')
    return facts


def support(memory):
    """Связать два прежних опыта по идентификатору одной формы."""
    from facet_memory import Notebook
    from facet_programs import bounds, BASE
    from shape_trials import WIDTHS
    facts,refs = {},[]
    for row in Notebook(memory).rows:
        lo,hi = bounds(row['scan']['+y'])
        used = False
        for size in WIDTHS:
            result = row['old']['rest/'+str(size)]
            if result is None or lo<=size<=hi:
                continue
            x = (round(50*(lo+hi)),100*size)
            if x in facts and facts[x]!=result:
                return
            facts[x] = result
            used = True
        if used:
            item = row['item']
            trial, = (e for e in item.active('shape_trial') if e.term==BASE)
            refs.append([item.identity,row['number'],trial.number])
    if len(refs)>=2:
        yield 'опора на модели',['площадка','деталь'],facts,refs


def passages(memory):
    """Восстановить таблицу опыта с двумя преградами, сохранив остальную форму."""
    from cause_memory import route
    from shape_causes import VERSION as cause_version
    term = cause_version+'/route/20'
    for item in memory.find(term,'cause_result',limit=24):
        event, = (e for e in item.active('cause_result') if e.term==term)
        recorded = event.data['observation']
        if recorded['status']!='joint' or len(recorded['blockers'])!=2:
            continue
        report = route(memory,item.identity,replay=True)
        blockers = report['blockers']
        facts = {}
        for step in report['trace']:
            if step['phase'] not in ('confirm','restore_one','restore_all'):
                continue
            if step['inner']!=step['outer']:
                continue
            x = tuple(i not in step['keep'] for i in blockers)
            facts[x] = not step['inner']
        yield 'проход на модели',['убрана часть '+str(i+1) for i in blockers],facts,[[item.identity,event.number]]


def same_basis(left,right):
    # Цена перебора и число отброшенных вариантов не являются основаниями ответа.
    def relevant(report):
        return {k:v for k,v in report.items() if k not in ('total','spent')}
    return relevant(left)==relevant(right)


def projected_pair(lessons,facts):
    """Неполная или посторонняя таблица не меняет прежний перенос на два поля."""
    for mode,_,fields,observations,_ in lessons:
        if len(fields)>2:
            for op,_,_ in extract(mode,len(fields),observations):
                if len(op.values)==4 and any(fits(r,facts) for r,_ in variants(op)):
                    return True
    return False


class Analogies:
    """Прогноз никогда не участвует в подборе в качестве наблюдения."""
    def __init__(self,memory):
        self.memory = memory

    def _lessons(self,identity,*,numbers,bits):
        for item in self.memory.find(VERSION,'analog_fact',limit=None):
            events = examples(item)
            if not events or item.identity==identity or any(e.data.get('review')=='conflict' for e in events):
                continue
            schema = events[0].data
            mode = schema['mode']
            if item.active('concept_trial'):
                entry = gaps.source(item,events)
                if not entry:
                    # Нельзя обойти приостановку повторным чтением той же таблицы.
                    continue
                if bits:
                    yield from gaps.logical_lesson(entry,tuple(type(v) is bool for v in schema['inputs']))
                if entry['rule']['kind'] in ('composition','regions'):
                    continue
            if (mode=='numbers' and numbers) or (bits and (mode=='bits' or mode.startswith('mixed/'))):
                yield (mode,item.origin['title'],schema['fields'],rows(events),
                       [[item.identity,e.number] for e in events])
        if numbers:
            for source in support(self.memory):
                yield ('numbers',*source)
        if bits:
            for source in passages(self.memory):
                yield ('bits',*source)

    def concepts(self):
        """Выделенные отношения и пути их получения, только по действующим свидетельствам."""
        old = Library.from_lessons(self._lessons(None,numbers=True,bits=True)).describe()
        return old+list(self._verified())

    def _verified(self,exclude=None):
        for item in self.memory.find(VERSION,'analog_fact',limit=None):
            if item.identity!=exclude and item.active('concept_trial'):
                entry = gaps.source(item,examples(item))
                if entry:
                    yield entry

    def diagnose(self,name,*,record=True):
        return gaps.diagnosis(self.predict(name,record=record))

    def recheck(self,name):
        """Приостановить прежнюю версию и поставить новые проверки."""
        item = self.memory.get(digest(task(name)))
        events = examples(item)
        if not events:
            return dict(status='unknown',prediction=None,executable=False)
        review = gaps.current(item,events)
        if review and review['stage']=='verified':
            return gaps.renew(self.memory,item,events,self._transfer(item,events,None),review)
        return self.predict(name)

    def _infer(self,item,events,x,*,record=False):
        old = self._transfer(item,events,x)
        if old['status'] in ('observed','conflict','budget'):
            return old
        review = gaps.current(item,events)
        if review and review['stage'] in ('test','verified'):
            return gaps.overlay(old,review,x)
        if old['status'] not in gaps.UNRESOLVED:
            if not review:
                return old
            # После отзыва подтверждение требуется заново и при наличии другой аналогии.
            old = dict(old,status='rejected',prediction=None)
        bank = (None if old['mode']=='expression' else
                Library.from_lessons(self._lessons(item.identity,numbers=True,bits=True)))
        gap = gaps.diagnosed(self.memory,item,events,old,bank,self._verified(item.identity),record)
        if review and review['stage']=='withdrawn' and gap['stage']!='test':
            gap['withdrawn'] = review['trial']
            if 'refutation' in review:
                gap['refutation'] = review['refutation']
        return gaps.overlay(old,gap,x)

    def _transfer(self,item,events,x):
        schema = events[0].data
        names,mode = schema['fields'],schema['mode']
        inputs = list(x) if x is not None else None
        base = dict(version=VERSION,fields=names,mode=mode,executable=False,
                    inputs=inputs,target=[e.number for e in events])
        disputed = [e for e in events if e.data.get('review')=='conflict']
        if disputed:
            return dict(base,status='conflict',prediction=None,
                        conflicts=[e.number for e in disputed],
                        witnesses=[dict(events=[e.replaces,e.number],
                                        outcomes=[e.data['outcome'],e.data['disputed']],
                                        fields=dict(zip(names,e.data['inputs']))) for e in disputed],
                        question=dict(zip(names,disputed[0].data['inputs'])))
        if mode=='expression':
            facts = rows(events)
            if x in facts:
                return dict(base,status='observed',prediction=facts[x])
            return dict(base,status='no_source',prediction=None)
        flags = tuple(type(v) is bool for v in schema['inputs'])
        layers = mode.startswith('mixed/') or (mode=='bits' and len(names)>=3) or len(names)>=4
        lessons = list(self._lessons(item.identity,numbers=not all(flags),bits=layers or mode=='bits'))
        if layers or (mode=='bits' and projected_pair(lessons,rows(events))):
            result = Library.from_lessons(lessons).infer(names,flags,rows(events),x)
            # На четырёх числах возможны как две отдельные проверки, так и
            # одно сравнение сумм. Во втором случае сохраняем проверку запаса.
            if (mode!='numbers' or len(names)!=4 or result['compound']
                    or result['status']=='budget'):
                return dict(base,**result)
        sources,labels = [],[]
        for kind,title,fields,facts,refs in lessons:
            if kind!=mode or len(fields)>len(names):
                continue
            learned = learn(mode,len(fields),facts)
            if learned:
                sources.append(learned)
                labels.append(dict(title=title,fields=fields,evidence=refs))
        result = reason(mode,len(names),rows(events),sources,x)
        mappings = []
        for rule,origins in result.pop('matches',{}).items():
            mappings.append(dict(kind=rule.kind,values=list(rule.values),origins=[
                dict(source=i,alternate=not any(r.kind==rule.kind for r in sources[i]),
                     orders=[[list(g) for g in o] for o in orders]) for i,orders in origins.items()]))
        question = result.pop('question',None)
        return dict(result,**base,policy=POLICY,
                    sources=labels,rules=mappings,question=dict(zip(names,question)) if question else None)

    def predict(self,name,values=None,*,record=True):
        item = self.memory.get(digest(task(name)))
        events = examples(item)
        if not events:
            return dict(status='unknown',prediction=None,executable=False)
        x = None
        if values is not None:
            fields,mode,x = sample(values)
            if (fields,mode)!=(events[0].data['fields'],events[0].data['mode']):
                raise ValueError('different task schema')
        report = self._infer(item,events,x,record=record)
        if record and x is not None and report['status'] not in ('observed','conflict'):
            self.memory.add(item.identity,'analog_guess',report)
        return report

    def investigate(self,name,observe,*,source,limit=8,review=None,review_source=None):
        """Выбирать проверки в пределах квоты. Наблюдателю передаётся только новый вход."""
        from information_memory import Information, Need
        if (not callable(observe) or not isinstance(source,str) or not 1<=len(source.strip())<=100
                or type(limit) is not int or not 0<=limit<=512
                or (review is None)!=(review_source is None)
                or (review is not None and (not callable(review) or not isinstance(review_source,str)
                                            or not 1<=len(review_source.strip())<=100))):
            raise ValueError('invalid observation contract')
        log = []
        while True:
            d = self.diagnose(name)
            q = d.get('question')
            if not q or d['stage'] not in ('contrast','distinguish','distinguish_known','test'):
                stop = d['stage']
                break
            if len(log)>=limit:
                stop = 'budget'
                break
            control = d['stage']=='test' and review is not None
            reader,label = (review,review_source) if control else (observe,source)
            outcome = reader(dict(q))
            log.append(dict(question=q,stage=d['stage'],trial=d.get('trial')))
            acquisition = None
            if isinstance(outcome,Need):
                if encode(q)!=encode(outcome.question) or d!=self.diagnose(name,record=False):
                    stop = 'changed'
                    break
                result = Information(self.memory).run(
                    outcome.model,outcome.scope,outcome.read,budget=outcome.budget,
                    blocked=outcome.blocked,observed=outcome.observed,parent=digest(task(name)),question=q)
                log[-1].update(acquisition=result,source=label)
                if result['status']!='resolved' or not result['spent']:
                    stop = result['status'] if result['status']!='resolved' else 'unmeasured'
                    break
                acquisition = result['episode']
                outcome = result['answer']
            if review is not None or 'expansion' in d:
                log[-1]['source'] = label
            if outcome is None:
                stop = 'unavailable'
                break
            if type(outcome) is frozenset:
                # Совместимость с нормой сама по себе не означает успех.
                if any(type(y) is not bool for y in outcome):
                    raise ValueError('invalid alternatives')
                log[-1].update(source=label,compatible=sorted(outcome))
                if len(outcome)!=1:
                    stop = 'indistinguishable' if outcome else 'incompatible'
                    break
                outcome, = outcome
            if type(outcome) is not bool:
                raise ValueError('invalid observation')
            if d!=self.diagnose(name,record=False):
                stop = 'changed'
                break
            self.teach(name,q,outcome,source=label,basis=d['target'],acquisition=acquisition)
        return dict(stop=stop,spent=len(log),log=log,diagnosis=self.diagnose(name,record=False),
                    executable=False)

    def teach(self,name,values,outcome,*,correct=False,source='user',basis=None,acquisition=None):
        if not isinstance(source,str) or not 1<=len(source.strip())<=100:
            raise ValueError('invalid source')
        if type(outcome) is not bool:
            raise ValueError('expected binary result')
        fields,mode,x = sample(values)
        origin = task(name)
        item = self.memory.get(digest(origin))
        events = examples(item)
        if events and (fields,mode)!=(events[0].data['fields'],events[0].data['mode']):
            raise ValueError('different task schema')
        if basis is not None and [e.number for e in events]!=basis:
            raise ValueError('changed example basis')
        old = next((e for e in events if e.data['inputs']==list(x)),None)
        if old and old.data.get('review')=='conflict':
            if not correct:
                return 'conflict'
        elif old and old.data['outcome']==outcome:
            return 'repeat'
        elif old and not correct:
            # Ни порядок поступления, ни повтор не разрешают несовместимость.
            self.memory.add(item.identity,'analog_fact',
                            dict(old.data,review='conflict',disputed=outcome,disputed_source=source),
                            replaces=old.number,basis=basis)
            return 'conflict'
        if not old and correct:
            return 'missing'
        prior = None
        if item and not old:
            prior = next((e for e in reversed(item.active('analog_guess'))
                          if e.term==VERSION and e.data['inputs']==list(x)),None)
        status = 'corrected' if old else 'added'
        if prior and prior.data['status']=='hypothesis':
            if not same_basis(self._infer(item,events,x),prior.data):
                status = 'outdated'
            else:
                status = 'confirmed' if prior.data['prediction']==outcome else 'refuted'
        data = dict(version=VERSION,fields=fields,mode=mode,inputs=list(x),outcome=outcome,
                    source=source,forecast=prior.number if prior else None,review=status)
        if acquisition is not None:
            data['acquisition'] = acquisition
        identity = item.identity if item else self.memory.remember(origin,name.strip())
        self.memory.add(identity,'analog_fact',data,replaces=old.number if old else None,basis=basis)
        return status
