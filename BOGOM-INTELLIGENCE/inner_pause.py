# SPDX-License-Identifier: AGPL-3.0-only
"""Запомнить выбор до перерыва. Проверить возврат по свежим ветвям на копии."""
import time

from information_memory import Scope
from inner_goals import binding
from inner_memory import hold, term
from inner_model import Pause, forecast
from inner_progress import Examination
from inner_skills import Index
from inner_study import Study
from semantic_memory import digest, encode

VERSION = 'world-pause/1'


def bookmark(api,episode,scope,**options):
    plan = api.explain_session(episode,scope,**options)
    if plan['status']!='planned':
        return plan
    # Важно сохранить и способ составления списка. При автоматическом поиске
    # новая версия банка после перерыва может дать совсем другое начало.
    data = dict(version=VERSION,source=episode,options=options,plan=plan)
    token = digest(data)
    with api.memory.transaction(True) as db:
        item,head = api.memory._read(db,episode)
        newest = db.execute('SELECT episode FROM meanings WHERE kind=? AND term=? ORDER BY id DESC LIMIT 1',
                            ('inner_start',term(item.origin['title']))).fetchone()
        index = Index(api.memory,db)
        if newest!=(episode,) or not all(index.basis(i) for i in plan['sources']):
            return hold('basis_changed')
        rows = item.active('inner_pause')
        if rows and rows[-1].term==token:
            return hold('already_saved',bookmark=token,episode=episode,plan=plan)
        api.memory._append(db,episode,head,'inner_pause',token,data)
    return hold('saved',bookmark=token,episode=episode,plan=plan)


def latest(api,episode):
    """Ищем по предкам этой модели. Успешный возврат закрывает закладку."""
    intervening = 0
    while episode:
        item = api.memory.get(episode)
        rows = item.active('inner_pause')
        if rows:
            return rows[-1],intervening
        practice = item.active('inner_result')[0].data.get('practice')
        if practice and practice.get('checked'):
            if 'pause' in practice['proposal']:
                return None,0
            intervening += 1
        episode = item.active('inner_start')[0].data['previous']
    return None,0


def cover(samples,word):
    """Префиксы проверяются по длинной ветви. Новая проба тоже покрывает своё начало."""
    parents = {w[:-1] for w in samples if w}
    parents.update(word[:i] for i in range(len(word)))
    return sorted(set(samples)-parents,key=lambda w:(len(w),w))


def review(api,episode,scope):
    if type(scope) is not Scope:
        return hold('changed')
    current,_,samples = api._load(episode,scope,current=True)
    if current['status']!='model':
        return hold(current['status'])
    saved,intervening = latest(api,episode)
    if saved is None:
        return hold('no_bookmark')
    data = saved.data
    if data['version']!=VERSION or saved.term!=digest(data):
        return hold('basis_changed')
    old = data['plan']
    with api.memory.transaction() as db:
        index = Index(api.memory,db)
        if not all(index.basis(i) for i in old['sources']):
            return hold('basis_changed')
    now = api.explain_session(episode,scope,**data['options'])
    recalled = False
    # У ограниченного поиска могли закончиться примеры, хотя исходные
    # записи ещё доступны. Нельзя брать старый ответ или обходить запрет.
    if now['status']=='no_alternative' and data['options'].get('examples') is None:
        examples = old['sources'][1:]
        if any(api._load(i,current=True)[0]['status']!='model' for i in examples):
            return hold('basis_changed')
        opts = dict(data['options'],examples=examples)
        now = api.explain_session(episode,scope,**opts)
        recalled = True
    if now['status']!='planned':
        return now
    before,after = old['selected'][0],now['selected'][0]
    elapsed = time.time_ns()-saved.when
    # Время локальных часов описывает перерыв, но не подтверждает срок действия.
    checks = cover(samples,tuple(after))
    frames = 3*sum(1+len(w) for w in checks+[after])
    return hold('review',bookmark=saved.term,source=data['source'],episode=episode,
                elapsed_ns=elapsed if elapsed>=0 else None,intervening=intervening,recalled=recalled,
                before=before,after=after,same_topic=before[0]==after[0],same_word=before==after,
                same_examples=set(old['sources'][1:])==set(now['sources'][1:]),
                same_model=old['model']==now['model'],plan=now,interest=None,observed=False,
                checks=list(map(list,checks)),frames=frames,minimum=frames+now['fee'])


class ReturnCheck(Study):
    """Лишь последняя программа считается новым занятием. Контроль не обучает."""
    def __init__(self,api,plan,reference):
        super().__init__(plan)
        self.api = api
        self.reference = reference
        self.control = Examination(plan,reference)
        self.started = False
        self.report.update(reference=reference.root,external='pending',replayed=0)

    def verify(self,study,w,observed):
        if encode(observed)!=encode(self.control.external(study,w)):
            raise Pause('reference_conflict')
        proposal = self.report['proposal']
        with self.api.memory.transaction() as db:
            index = Index(self.api.memory,db)
            if not active(index,proposal):
                raise Pause('basis_changed')

    def inspect(self,study):
        p = self.report['proposal']
        ref = self.reference
        study.record('inner_intention',dict(proposal=p,reference=dict(root=ref.root,
                     independent=ref.independent,current=ref.current,paired=ref.paired)))
        for branch in p['pause']['checks']:
            w = tuple(branch)
            expected = forecast(study.current,w,study.samples)
            observed = study.collect(w,'replay',expected)
            self.verify(study,w,observed)
            if any(encode(step['frame'])!=encode(y) for step,y in zip(expected,observed)):
                raise Pause('inconsistent')
            study.trials += 1
            study.pending = study.reason = None
            self.report['replayed'] += 1
        w = tuple(self.report['word'])
        self.started = True
        study.observe(w,'review')
        self.verify(study,w,study.review['observed'])
        self.report.update(checked=1,observed=True,external='matched',external_checked=1,
                           refuted=bool(study.review['differences']))
        self.classify(study)


def active(index,plan):
    if not all(index.basis(i) for i in plan['pause']['sources']):
        return False
    if plan['pause']['recalled']:
        for token in plan['sources'][1:]:
            title = index.get(token).origin['title']
            head = index.db.execute('SELECT episode FROM meanings WHERE kind=? AND term=? ORDER BY id DESC LIMIT 1',
                                    ('inner_start',term(title))).fetchone()
            if head!=(token,):
                return False
    return True


def resume(api,episode,scope,read,*,reference=None,budget=512):
    """Испытать только первое действие плана со всей его ветвью и внешней сверкой."""
    if type(budget) is not int or not 0<=budget<=8192 or not callable(read):
        raise ValueError('invalid resumption')
    info = review(api,episode,scope)
    if info['status']!='review':
        return dict(info,spent=0)
    current,setup,samples = api._load(episode,scope,current=True)
    plan = info['plan']
    if current['status']!='model' or digest(current['model'])!=plan['model']:
        return hold('basis_changed',spent=0)
    roots = tuple(setup['roots'])
    status = binding(reference,read,roots)
    if status!='pending':
        return hold('reference_unverified',external=status,spent=0)
    if budget<info['minimum']:
        return hold('budget',needed=info['minimum'],spent=0)
    saved,_ = latest(api,episode)
    if not saved or saved.term!=info['bookmark']:
        return hold('basis_changed',spent=0)
    sources = sorted(set(plan['sources']+saved.data['plan']['sources']))
    pause = dict(info)
    del pause['plan']
    pause.update(version=VERSION,sources=sources,budget=budget)
    audit = ReturnCheck(api,dict(plan,pause=pause),reference)
    own = api.memory.get(episode)
    result = api._run(own.origin['title'],scope,setup['actions'],read,roots,
                      budget-plan['fee'],setup['depth'],prior=(episode,current['model'],samples),
                      audit=audit)
    report = result.get('practice',{})
    status = result['status']
    if status=='model':
        with api.memory.transaction() as db:
            index = Index(api.memory,db)
            if not active(index,audit.report['proposal']):
                status = 'basis_changed'
            else:
                status = 'revised' if report['refuted'] else 'checked'
    fee = plan['fee'] if audit.started else 0
    return hold(status,episode=result['episode'],practice=report,spent=result.get('spent',0),
                fee=fee,cost=result.get('spent',0)+fee,localised=False)
