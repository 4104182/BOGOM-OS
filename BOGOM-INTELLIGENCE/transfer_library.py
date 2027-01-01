# SPDX-License-Identifier: AGPL-3.0-only
"""Журнал переносимых правил, локальных проверок и опровержений. Только симуляция."""
from contextlib import closing
import json


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")
from pathlib import Path
import sqlite3

from experiment_memory import encode
from plan_evidence import digest
from portable_policy import calibrate,confirmed,grade,learn,predict,rank,require,split_keys

FILE='transfer-v1.sqlite3'
VERSION='bogom.transfer/1'


def active(events,key):
    binding=None
    for event in reversed(events):
        if event['key']!=key:
            continue
        if 'mapping' in event:
            here=event['mapping']['binding']
            if binding is not None and binding!=here:
                return None
            binding=here
        if event['stage'] in ('accepted','blocked','withdrawn'):
            return event if event['stage']=='accepted' else None


def scope(task,body):
    return digest([task,body['name']])


def event_at(events,i,stage):
    require(type(i) is int and 0<i<=len(events) and events[i-1]['stage']==stage,'invalid revision')
    return events[i-1]


def current(events,i):
    event=event_at(events,i,'accepted')
    require(active(events,event['key'])==event,'obsolete revision')
    return event


def common_keys(events,task):
    return {k for e in events if e['task']==task for k in e.get('keys',[])}


def prepare(events,data):
    task,body,lessons,source=(data[k] for k in ('task','body','lessons','source'))
    mapping=calibrate(task,body)
    keys=split_keys(task,lessons)
    require(not keys.intersection(common_keys(events,task)),'lesson overlaps known data')
    local=learn(task,mapping,lessons)
    origin=None
    if source is not None:
        src=current(events,source)
        require(src['task']==task and src['key']!=scope(task,body),'different contract or same body')
        origin=src['program']
    return dict(stage='frozen',key=scope(task,body),task=task,mapping=mapping,
                source=source,imported=origin,local=local,keys=sorted(keys),
                observations=len(lessons)*len(mapping['traces']))


def decide(events,data):
    frozen=event_at(events,data['trial'],'frozen')
    require(not any(e['key']==frozen['key'] for e in events[data['trial']:]),'closed trial')
    task=frozen['task']
    body=frozen['mapping']
    rows=data['exam']
    keys=split_keys(task,rows)
    require(len(keys)>=12 and not keys.intersection(common_keys(events,task)),'invalid holdout')
    require(digest(data['body'])==body['binding'],'body changed')
    if frozen['source'] is not None:
        current(events,frozen['source'])
    report=dict(task=task,key=frozen['key'],trial=data['trial'],keys=sorted(keys),
                source=frozen['source'],mapping=body,observations=len(rows)*len(body['traces']))
    # Оба способа уже заморожены. Проверяем каждый на одних и тех же новых ситуациях.
    methods={'local':frozen['local']}
    if frozen['imported']:
        methods['transfer']=frozen['imported']
    prior=active(events,frozen['key'])
    if prior and prior['mapping']==body:
        methods['prior']=prior['program']
    results={k:grade(task,body,p,rows) for k,p in methods.items()}
    report['results']=results
    witnesses=data['witnesses']
    try:
        trusted=(type(witnesses) is dict and witnesses.keys()==body['traces'].keys() and
                 all(confirmed(task,body,k,v) for k,v in witnesses.items()))
    except (ValueError,TypeError,KeyError):
        trusted=False
    if not trusted:
        return dict(report,stage='blocked',reason='unverified_effect')
    best=min(results,key=lambda k:(rank(results[k]),['prior','transfer','local'].index(k)))
    r=results[best]
    safe=not r['wrong'] and 4*r['correct']>=3*r['n']
    if 'prior' in results:
        old=results['prior']
        safe=safe and best!='prior' and all(a!='ok' or b=='ok'
                    for a,b in zip(old['decisions'],r['decisions']))
    if not safe:
        return dict(report,stage='rejected',method=best)
    return dict(report,stage='accepted',method=best,program=methods[best])


def verify_trace(events,data):
    chosen=current(events,data['version'])
    t,m=chosen['task'],chosen['mapping']
    p=predict(t,m,chosen['program'],data['context'])
    require(p['choice'] is not None,'ambiguous decision')
    require(p['choice']==data['choice'],'observation for another option')
    try:
        ok=confirmed(t,m,p['choice'],data['trace'])
    except (ValueError,TypeError,KeyError):
        ok=False
    scores=data['scores']
    reason='unverified_effect' if not ok else None
    if ok and scores is not None:
        from portable_policy import vector
        values=vector(scores,m['traces'])
        if max(values)-scores[p['choice']]>t['tolerance']:
            reason='contradicted'
            ok=False
    return dict(task=t,key=chosen['key'],version=chosen['id'],prediction=p,
                stage='confirmed' if ok else 'blocked',reason=reason)


def transition(events,kind,data):
    if kind=='prepare':
        result=prepare(events,data)
    elif kind=='decide':
        result=decide(events,data)
    elif kind=='observe':
        # Воспроизведение исходных журналов v1 с их прежней семантикой.
        result=verify_trace(events,data)
    elif kind=='inspect':
        from sensor_session import decision
        result=decision(events,data)
    elif kind=='probes':
        from probe_session import develop
        result=develop(events,data)
    elif kind=='investigate':
        from probe_session import decision
        result=decision(events,data)
    elif kind=='use':
        from freshness import replay
        from knowledge_revision import needs_review
        require(not needs_review(events,data['version'],data['start']),'review required')
        result=replay(events,data)
    elif kind=='review':
        from freshness import replay
        from knowledge_revision import assess
        result=replay(events,data,assess)
    elif kind=='withdraw':
        chosen=current(events,data['version'])
        result=dict(task=chosen['task'],key=chosen['key'],version=chosen['id'],stage='withdrawn')
    else:
        raise ValueError('unknown event')
    return dict(result,id=len(events)+1,command_ready=False,same_cause=None)


class Transfer:
    """События проверяются по цепочке. audit повторяет и обучение, и каждый экзамен."""
    def __init__(self,folder):
        self.path=Path(folder)/FILE
        require(not self.path.parent.is_symlink() and not self.path.is_symlink(),'invalid journal path')
        if not self.path.exists():
            self.path.touch(mode=0o600,exist_ok=True)
        with closing(self.connect()) as db:
            db.execute('CREATE TABLE IF NOT EXISTS transfers('
                       'id INTEGER PRIMARY KEY,parent TEXT,kind TEXT,input TEXT,result TEXT,checksum TEXT)')

    def connect(self):
        return sqlite3.connect(self.path,timeout=1.)

    def history(self,replay=False):
        result=[]
        link=VERSION
        with closing(self.connect()) as db:
            for n,parent,kind,raw,saved,key in db.execute('SELECT * FROM transfers ORDER BY id'):
                require(n==len(result)+1 and parent==link and len(raw)+len(saved)<=2000000 and
                        digest([n,parent,kind,raw,saved])==key,'damaged transfer journal')
                event=json.loads(saved, parse_constant=_reject_json_constant)
                require(event['command_ready'] is False and event['same_cause'] is None and
                        event['id']==n,'invalid decision')
                if replay:
                    require(encode(transition(result,kind,json.loads(raw, parse_constant=_reject_json_constant)))==saved,'inconsistent evidence')
                result.append(event)
                link=key
        return result,link

    def audit(self):
        return self.history(True)[0]

    def append(self,kind,data,allowed=lambda:True):
        events,parent=self.history()
        raw=encode(data)
        require(len(raw)<=1800000,'example budget')
        result=transition(events,kind,json.loads(raw, parse_constant=_reject_json_constant))
        saved=encode(result)
        require(len(raw)+len(saved)<=2000000,'journal budget')
        row=[len(events)+1,parent,kind,raw,saved]
        with closing(self.connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            head=db.execute('SELECT id,checksum FROM transfers ORDER BY id DESC LIMIT 1').fetchone()
            require((head or (0,VERSION))==(len(events),parent),'concurrent change')
            if not allowed():
                return None
            db.execute('INSERT INTO transfers VALUES(?,?,?,?,?,?)',(*row,digest(row)))
        return result

    def propose(self,task,body,lessons,source=None,allowed=lambda:True):
        return self.append('prepare',dict(task=task,body=body,lessons=lessons,source=source),allowed)

    def verify(self,trial,body,exam,witnesses,allowed=lambda:True):
        return self.append('decide',dict(trial=trial,body=body,exam=exam,witnesses=witnesses),allowed)

    def forecast(self,task,body,context,*,stamp=None):
        """Предварительный прогноз. Перед использованием нужен before_use."""
        events,_=self.history()
        previous=active(events,scope(task,body))
        if not previous or previous['mapping']['binding']!=digest(body):
            return dict(choice=None,status='unverified',command_ready=False)
        if stamp is not None:
            from knowledge_revision import forecast
            return forecast(events,previous,context,stamp) or dict(
                choice=None,status='needs_review',command_ready=False)
        p=predict(task,previous['mapping'],previous['program'],context)
        return dict(p,version=previous['id'],status='forecast' if p['choice'] else 'defer')

    def before_use(self,task,body,context,source,**options):
        from freshness import before_use
        return before_use(self,task,body,context,source,**options)

    def learn_probes(self,version,archive,allowed=lambda:True):
        """Отдельная версия измерителя. Обучение использует только калибровочные копии."""
        return self.append('probes',dict(version=version,archive=archive),allowed)

    def investigate(self,version,context,choice,trace,sample,bank,reader,*,snapshot=None,
                    budget=9,extra=192,scores=None,allowed=lambda:True):
        from probe_session import profile
        from sensor_session import inputs,inspect_prediction
        events,_=self.history()
        chosen=current(events,version)
        if not allowed():
            return None
        record=profile(events,chosen)
        require(type(extra) is int and 0<=extra<=10000,'invalid extra budget')
        _,token,_=inputs(chosen,context,choice,sample)
        require(not any(e.get('token')==token for e in events),'duplicate sensor event')
        check=inspect_prediction(chosen,context,choice,sample,trace,bank,reader,budget)
        data=dict(version=version,context=context,choice=choice,trace=trace,sample=sample,
                  inspection=check,scores=scores,extra=extra,connected=snapshot is not None,
                  profile=record['id'] if record else None)
        return self._measure(chosen,record,data,snapshot,allowed)

    def recheck(self,event_id,snapshot,*,extra=192,allowed=lambda:True):
        """Пересмотр по исходной копии. Новая запись сохраняет место факта в истории."""
        from probe_session import profile
        events,_=self.history()
        require(type(event_id) is int and 0<event_id<=len(events) and
                'trust' in events[event_id-1] and callable(snapshot),'invalid observation')
        previous=events[event_id-1]
        first=previous.get('original',event_id)
        require(not any(e.get('original')==first for e in events[event_id:]),'outdated review')
        chosen=current(events,previous['version'])
        record=profile(events,chosen)
        require(record is not None,'missing calibration')
        with closing(self.connect()) as db:
            data=json.loads(db.execute('SELECT input FROM transfers WHERE id=?',(event_id,)).fetchone()[0], parse_constant=_reject_json_constant)
        data.update(replaces=event_id,extra=extra,profile=record['id'],connected=True)
        return self._measure(chosen,record,data,snapshot,allowed)

    def _measure(self,chosen,record,data,snapshot,allowed):
        from probe_session import collect
        if not allowed():
            return None
        try:
            data['packets']=collect(chosen,record,data,snapshot,allowed)
        except InterruptedError:
            if not allowed():
                return None
            raise
        return self.append('investigate',data,allowed)

    def inspect(self,version,context,choice,trace,sample,bank,reader,*,budget=9,
                scores=None,allowed=lambda:True,snapshot=None,extra=192):
        from sensor_session import inspect_prediction
        from probe_session import profile
        events,_=self.history()
        chosen=current(events,version)
        if snapshot is not None or profile(events,chosen):
            return self.investigate(version,context,choice,trace,sample,bank,reader,snapshot=snapshot,
                                    budget=budget,extra=extra,scores=scores,allowed=allowed)
        if not allowed():
            return None
        check=inspect_prediction(chosen,context,choice,sample,trace,bank,reader,budget)
        return self.append('inspect',dict(version=version,context=context,choice=choice,trace=trace,
                           sample=sample,inspection=check,scores=scores),allowed)

    def revise(self,event_id,bank,reader,*,budget=9):
        """Повторная сверка сохранённого события по независимым отсчётам того же образца."""
        from sensor_session import inspect_prediction
        events,_=self.history()
        require(type(event_id) is int and 0<event_id<=len(events) and
                'trust' in events[event_id-1],'invalid observation')
        with closing(self.connect()) as db:
            data=json.loads(db.execute('SELECT input FROM transfers WHERE id=?',(event_id,)).fetchone()[0], parse_constant=_reject_json_constant)
        require('packets' not in data,'cannot replace snapshot with ordinary evidence')
        v=event_at(events,data['version'],'accepted')
        from probe_session import profile
        require(not profile(events,v),'use the frozen snapshot for review')
        data['inspection']=inspect_prediction(v,data['context'],data['choice'],data['sample'],
                                              data['trace'],bank,reader,budget)
        data['replaces']=event_id
        return self.append('inspect',data)

    def correlated_errors(self,version):
        from sensor_trust import shared_failures
        events,_=self.history()
        v=event_at(events,version,'accepted')
        domain=digest([v['key'],v['mapping']['binding']])
        return shared_failures([e for e in events if e.get('domain')==domain],v['key'])

    def reliability(self,version):
        from sensor_session import history_report
        return history_report(self.history()[0],version)

    def observe(self,version,context,choice,trace,scores=None):
        # Обычное совпадение двух приборов ещё не подтверждает отклик.
        identifier='passive-'+str(len(self.history()[0])+1)
        return self.inspect(version,context,choice,trace,identifier,[],None,budget=0,scores=scores)

    def withdraw(self,version):
        return self.append('withdraw',dict(version=version))
