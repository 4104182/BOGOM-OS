# SPDX-License-Identifier: AGPL-3.0-only
"""Отдельные ветви одной виртуальной ячейки. Выбор программы заморожен до ответа стенда."""
from curriculum import TRAIN,SCREEN,EXAM,models,requested,forecast
from contact_inquiry import contacts
from inquiry_fixture import ContactCell
from knowledge_search import predict
from plan_evidence import digest


def trial(book,seed,policy=None,*,survey=False,skip=False,factory=ContactCell):
    cell=factory(book.body,seed,'case'+str(seed))
    def choose(x,standard):
        estimators=models(book,x,policy)
        words=requested(estimators)
        if survey:
            words=sorted(set(words+requested(models(book,x))))
        if skip:
            words=[]
        def freeze(signals):
            blind=[predict(model,x,{}) for model in book.base]
            return dict(blind=blind,expected=blind if skip else forecast(estimators,x,signals))
        return words,freeze
    row,report,_,frozen=contacts(cell.station,book.body,seed+100,cell.read,book.model,0,choose)
    if row['key'] in book.keys or report['command_ready']:
        raise ValueError('overlap with archive')
    if survey:
        return row
    facts=dict(predicted=frozen['expected'],observed=row['y'],actions=sum(map(len,row['signals'])))
    return row['key'],facts,dict(facts,predicted=frozen['blind']),row['x']


def survey(book,start,policy=None):
    return [trial(book,start+i,policy,survey=True) for i in range(TRAIN+SCREEN)]


def exam(book,start,old,goal,excluded=(),factory=ContactCell):
    if goal['baseline']!=digest(old) or goal['body']!=book.body:
        raise ValueError('stale learning goal')
    for seed in range(start,start+EXAM):
        a,before,_,x=trial(book,seed,old,factory=factory)
        b,after,hidden,y=trial(book,seed,goal['policy'],factory=factory)
        c,skip,_,z=trial(book,seed,skip=True,factory=factory)
        if a!=b or b!=c or a in excluded or x!=y or y!=z:
            raise ValueError('non-independent examination')
        yield dict(key=a,old=before,new=after,hidden=hidden,skip=skip)
