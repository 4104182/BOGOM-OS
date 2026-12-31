# SPDX-License-Identifier: AGPL-3.0-only
"""От первого прогноза до независимой проверки. Только виртуальные контакты."""
from dataclasses import asdict
from causal_study import Station,OUTPUTS,ERROR,RESOLUTION,finite
from contact_transfer import (BODIES,CALIBRATION,Packet,Transfer,features,geometry_key,
                              observation)
from experiment_memory import encode
from knowledge_search import SIZE,FIT,SELECT,WORDS,propose,confirm,programs,predict,gaps,fit
from physical_concepts import Concepts
from plan_evidence import digest

VERSION='bogom.inquiry/1'
METHODS=('active','fixed','standard','simple','nearest')


def station_of(data):
    return Station(**dict(data,geometry=tuple(data['geometry'])))


def context(station,body):
    return digest([CALIBRATION,body,station.track,geometry_key(station)])


def envelope(station,body,**values):
    return dict(session=station.session,body=body,**values)


def exchange(sensor,q):
    identity=encode(q)
    reply=sensor(q)
    if type(reply) is not dict or encode(reply.get('request'))!=identity or encode(q)!=identity:
        raise ValueError('wrong knowledge response')
    return reply


def contacts(station,body,seed,sensor,model,instrument,choose):
    from terminal_fixture import dispatch
    t=Transfer(station,body,seed,model)
    sources=None
    signals={}
    while (q:=t.next()) is not None:
        dispatch(body,instrument,q)
        packet=exchange(sensor,envelope(station,body,kind='contact',instrument=instrument,request=asdict(q)))
        deps=packet.get('dependencies')
        if (type(deps) is not list or not deps or len(deps)>8 or
                not all(type(v) is str and v.isascii() and v.isalnum() and len(v)<=48 for v in deps)
                or sources is not None and sources!=deps):
            raise ValueError('ambiguous instrument')
        sources=deps
        t.observe(Packet(**packet['packet']))
        if len(t.log)==8:
            x=features(t.log)
            requested,freeze=choose(x,t.prediction)
            if requested:
                req=envelope(station,body,kind='pulse',words=list(requested))
                answer=exchange(sensor,req)
                signals=answer.get('signals')
                if (answer.get('reset') is not True or type(signals) is not dict
                        or set(signals)!=set(requested) or any(type(pair) is not list or len(pair)!=2
                        or not all(finite(v) and 0<=v<=3 for v in pair) for pair in signals.values())):
                    raise ValueError('invalid reversible probe')
            forecast=freeze(signals)
    report=t.result()
    row=observation(station,t.log,body)
    row['signals']=signals
    return row,report,sources,forecast


def calibrate(body,examples):
    """Фиксация до предъявления первой формы контрольной группы."""
    if body not in BODIES:
        raise ValueError('unknown calibration body')
    rows=[]
    empty=Concepts()
    seen=set()
    subjects=[]
    for i in range(SIZE):
        if i==FIT+SELECT:
            # Решение о поиске принимается до запроса дополнительных измерений.
            if any(gaps(rows)):
                for row,(sample,read) in zip(rows,subjects):
                    order=envelope(sample,body,kind='survey',words=list(WORDS))
                    evidence=exchange(read,order)
                    if evidence.get('reset') is not True:
                        raise ValueError('no return after survey')
                    row['signals']=evidence['signals']
            plan=propose(rows)
            shortlist=programs(plan)
        words=() if i<FIT+SELECT else shortlist
        station,seed,sensor=examples(i)
        if station.session in seen:
            raise ValueError('duplicate example')
        seen.add(station.session)
        subjects.append((station,sensor))
        row,trace,sources,_=contacts(station,body,seed,sensor,empty,0,
                          lambda x,p:(words,lambda measurements:None))
        row.update(trace=trace,dependencies=sources)
        rows.append(row)
    learned=confirm(plan,rows[FIT+SELECT:])
    return dict(schema=VERSION,body=body,calibration=CALIBRATION,rows=rows,skill=learned)


class Knowledge:
    def __init__(self,archive):
        if (archive['schema']!=VERSION or archive['calibration']!=CALIBRATION
                or archive['body'] not in BODIES or len(archive['rows'])!=SIZE):
            raise ValueError('invalid learning archive')
        rows=archive['rows']
        if any(r['body']!=archive['body'] for r in rows):
            raise ValueError('mixed mechanisms')
        from concept_memory import verify
        empty=Concepts()
        for row in rows:
            data=verify(row['trace'],empty)
            if encode(data)!=encode({k:row[k] for k in data}):
                raise ValueError('corrupt calibration trial')
        plan=propose(rows[:FIT+SELECT])
        learned=confirm(plan,rows[FIT+SELECT:])
        if encode(learned)!=encode(archive['skill']):
            raise ValueError('unverified measurement')
        self.body=archive['body']
        self.key=digest(archive)
        self.channels=learned['channels']
        self.base=[q['base'] for q in plan['proposals']]
        # Простой контроль получает столько же действий, порядок фиксирован заранее.
        self.fixed=[]
        for i,q in enumerate(learned['channels']):
            word=q['model']['word'] if q['status']=='discovered' else None
            self.fixed.append(fit(rows[:FIT],i,('s' if i else 'p')*len(word)) if word else self.base[i])
        self.references=rows[:FIT]
        self.pilot=rows[:FIT+SELECT]
        self.model=Concepts(rows[:FIT+SELECT])
        self.keys={row['key'] for row in rows}


def known(x,prior):
    if not prior or prior['blocked']:
        return None
    candidate=prior['versions'][prior['active']]
    if any(abs(a-b)>2*ERROR[i%2] for i,(a,b) in enumerate(zip(candidate['weak'],x[:4]))):
        return None
    return candidate


def compatible(a,b):
    return all(abs(x-y)<=4*e for x,y,e in zip(a,b,ERROR))


def advance(previous,r):
    """Контекст локален для одной геометрии, механизма и калибровки."""
    if (r.get('source')!='virtual' or r.get('schema')!=VERSION or r.get('method')!='active'
            or r.get('command_ready') is not False or r.get('authorship') is not None
            or r.get('previous')!=(previous['head'] if previous else None)
            or (previous and (previous['context']!=r['context'] or previous['knowledge']!=r['knowledge']))):
        raise ValueError('invalid revision source')
    versions=list(previous['versions']) if previous else []
    active=None
    decision=r['decision']
    if decision['status']!='defer':
        active=decision['index']
        if active==len(versions):
            versions.append(dict(weak=r['weak'][:4],values=decision['values'],session=r['session']))
        if type(active) is not int or not 0<=active<len(versions):
            raise ValueError('bad contact revision')
    return dict(versions=versions,active=active,blocked=active is None,head=digest(r),
                context=r['context'],knowledge=r['knowledge'])


def investigate(book,station,seed,sensor,prior=None,method='active',policy=None):
    if (method not in METHODS or type(station) is not Station or
            geometry_key(station) in book.keys or type(seed) is not int or not 0<=seed<2**62):
        raise ValueError('invalid inquiry context')
    body=book.body
    scope=context(station,body)
    if prior and (prior['context']!=scope or prior['knowledge']!=book.key):
        raise ValueError('wrong prior context')
    if method!='active' and (prior or policy is not None):
        raise ValueError('control must stay frozen')
    report=dict(schema=VERSION,session=station.session,station=asdict(station),body=body,
                context=scope,knowledge=book.key,seed=seed,method=method,source='virtual',
                command_ready=False,authorship=None,previous=prior['head'] if prior else None)
    if policy is not None:
        report['policy']=policy
    def choose(x,standard):
        estimators=[c['model'] for c in book.channels]
        if policy is not None:
            from curriculum import models
            estimators=models(book,x,policy)
        cached=known(x,prior)
        report['weak']=list(x)
        selected=[]
        if method in ('active','nearest') and not cached and not (prior and prior['blocked']):
            selected=sorted({m['word'] for m in estimators if m and m['word']})
        if method=='fixed':
            selected=list(dict.fromkeys(q['word'] for q in book.fixed if q['word']))
        def freeze(signals):
            result=[]
            for i,ch in enumerate(book.channels):
                model=estimators[i]
                if method=='nearest':
                    # Контроль с теми же измерениями, без регрессии по их сочетаниям.
                    def distance(row):
                        pairs=[(x,row['x'])]+[(signals[w],row['signals'][w]) for w in selected]
                        return sum(((a-b)/ERROR[k%2])**2 for u,v in pairs for k,(a,b) in enumerate(zip(u,v)))
                    closest=sorted(book.references,key=distance)[:3]
                    pred=sum(q['y'][i] for q in closest)/3
                elif method=='standard':
                    pred=standard[i].get('estimate')
                elif method=='fixed':
                    pred=predict(book.fixed[i],x,signals)
                elif method=='simple':
                    pred=predict(book.base[i],x,{})
                elif prior and prior['blocked']:
                    pred=None
                elif cached:
                    pred=cached['values'][i]
                else:
                    pred=predict(model,x,signals) if model else None
                result.append(pred)
            report['forecast']=dict(after_contacts=8,words=selected,values=result,
                                    prior_version=prior['active'] if cached else None)
            return tuple(result)
        return selected,freeze

    row,first,source,pred=contacts(station,body,seed,sensor,book.model,0,choose)
    expected=tuple(4*e if prior else max(res,4*e) for res,e in zip(RESOLUTION,ERROR))
    y=row['y']
    conflicts=[name for name,a,b,d in zip(OUTPUTS,pred,y,expected) if a is not None and abs(a-b)>d]
    missing=[name for name,a in zip(OUTPUTS,pred) if a is None]
    report.update(primary=first,dependencies=source,signals=row['signals'],conflicts=conflicts,missing=missing)
    versions=prior['versions'] if prior else []
    recheck=bool(conflicts or missing or (prior and (prior['blocked'] or not known(row['x'],prior))))
    report['requires_check']=recheck
    independent=False
    if recheck and method=='active':
        # Запрос уточнения фиксируется до получения следующего наблюдения.
        report['pending']=digest(report)
        second,check,deps,_=contacts(station,body,seed+1,sensor,book.model,1,
                                     lambda x,p:((),lambda signals:None))
        report.update(secondary=check,second_dependencies=deps)
        independent=(not set(source).intersection(deps) and
                     encode(first['packets'])!=encode(check['packets']))
        if (not independent or not compatible(y,second['y']) or
                not compatible(row['x'][:2],second['x'][:2]) or
                not compatible(row['x'][2:4],second['x'][2:4])):
            report['decision']=dict(status='defer',reason='dependent' if not independent else 'disagreement')
            return report
        y=tuple((a+b)/2 for a,b in zip(y,second['y']))
    elif recheck:
        report['decision']=dict(status='defer',reason='frozen control')
        return report
    match=[i for i,v in enumerate(versions) if compatible(v['values'],y)
           and compatible(v['weak'][:2],row['x'][:2]) and compatible(v['weak'][2:],row['x'][2:4])]
    if len(match)>1:
        report['decision']=dict(status='defer',reason='ambiguous return')
        return report
    index=match[0] if match else len(versions)
    status=('initial' if not versions else 'revised' if not match else
            'confirmed' if prior['active']==index else 'restored')
    if status in ('restored','revised') and not independent:
        report['decision']=dict(status='defer',reason='independent check needed')
    else:
        report['decision']=dict(status=status,index=index,values=list(y),independent=independent)
    return report
