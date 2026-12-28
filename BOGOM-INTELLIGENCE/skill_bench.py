# SPDX-License-Identifier: AGPL-3.0-only
"""Получение свидетельств на виртуальных захватах. Без интерфейса к приводам."""
from causal_study import ERROR,RESOLUTION
from contact_inquiry import contacts
from curriculum import forecast,models,requested
from inquiry_fixture import ContactCell
from plan_evidence import digest
from skill_composition import BATCH,decide,agree,contrast


def sample(book,policy,seed,factory=ContactCell):
    cell=factory(book.body,seed,'skill'+str(seed))
    def choose(x,standard):
        estimators=models(book,x,policy)
        words=requested(estimators)
        def freeze(signals):
            return dict(values=forecast(estimators,x,signals),after=8,words=words)
        return words,freeze
    a,report,src,frozen=contacts(cell.station,book.body,seed+100,cell.read,book.model,0,choose)
    # Отдельный прибор в исходном состоянии без дополнительных воздействий.
    other=factory(book.body,seed,'control'+str(seed))
    b,second,deps,_=contacts(other.station,book.body,seed+101,other.read,book.model,1,
                            lambda x,p:([],lambda signals:None))
    if (a['key']!=b['key'] or a['key'] in book.keys or report['command_ready']
            or second['command_ready']):
        raise ValueError('invalid skill sample')
    independent=not set(src).intersection(deps)
    consistent=all(abs(u-v)<=4*e for u,v,e in zip(a['y'],b['y'],ERROR))
    return dict(key=a['key'],predicted=frozen['values'],observed=list(b['y']),
                primary=list(a['y']),actions=sum(map(len,frozen['words'])),
                sources=[src,deps],independent=independent,consistent=consistent,
                trace=digest([frozen,report,second]),command_ready=False)


def collect(book,policy,start,excluded=(),factory=ContactCell,n=BATCH):
    rows=[sample(book,policy,i,factory) for i in range(start,start+2*n)]
    keys={r['key'] for r in rows}
    if len(keys)!=2*n or keys.intersection(excluded):
        raise ValueError('overlap between skill sets')
    reason=None
    if not all(r['independent'] for r in rows):
        reason='shared_source'
    elif not all(r['consistent'] for r in rows):
        reason='changed_response'
    elif any(None in r['predicted'] for r in rows):
        reason='missing_skill'
    failures=sum(any(p is None or abs(p-t)>e for p,t,e in
                 zip(r['predicted'],r['observed'],RESOLUTION)) for r in rows)
    return dict(body=book.body,rows=rows,trusted=reason is None,reason=reason,
                failures=failures,spent=sum(32+r['actions'] for r in rows))


def demonstrate(books,policies,route,weights,seed):
    """Исполняем только выбранные виртуальные пробы, проверяем на остальных отдельно."""
    visited={}
    def read(b):
        if b not in visited:
            proof=collect(books[b],policies.get(b),seed,n=1)
            if not proof['trusted']:
                raise ValueError('untrusted demonstration')
            visited[b]=proof
        return visited[b]['rows']
    report=decide(route,read,weights)
    truth=agree([contrast(read(b),'observed',weights) for b in books],1.)
    return dict(report,observed=truth,verified=truth is not None and report['choice']==truth,
                total_with_checks=sum(p['spent'] for p in visited.values()))
