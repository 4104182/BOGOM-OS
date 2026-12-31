# SPDX-License-Identifier: AGPL-3.0-only
"""Гипотезы, проспективные проверки и отзыв в общей смысловой памяти."""
from dataclasses import dataclass, asdict
from secrets import token_hex

from analogy_memory import examples, sample, task
from hypothesis_search import assess, bit, difference
from information_memory import Scope, Reading, check
from information_search import label
from semantic_memory import digest, encode

VERSION = 'hypotheses/1'


@dataclass(frozen=True)
class Intervention:
    episode: str
    ticket: str
    scope: Scope
    root: str
    values: tuple


@dataclass(frozen=True)
class Effect:
    reading: Reading
    applied: tuple
    isolated: bool = False   # фактический возврат и сохранение остального контекста
    at_outcome: bool = False  # измерены последствия, а не промежуточный сигнал


def stop(status,**data):
    return dict(status=status,executable=False,**data)


def case(memory,name,values,*,paired=False):
    owner = memory.get(digest(task(name)))
    facts = examples(owner)
    if not facts:
        return None,stop('unknown')
    if not paired and any(f.data['review']=='conflict' for f in facts):
        return None,stop('conflict')
    fields = facts[0].data['fields']
    if facts[0].data['mode']!='bits':
        return None,stop('unsupported')
    if values is None:
        x = facts[-1].data['inputs']
    else:
        names,mode,x = sample(values)
        if names!=fields or mode!='bits':
            return None,stop('wrong_fields')
    base = dict(zip(fields,x))
    archive = {difference(base,dict(zip(fields,f.data['inputs']))):f.data['outcome'] for f in facts}
    if 0 not in archive:
        return None,stop('unknown_event')
    return owner,dict(base=base,archive=archive,basis=[f.number for f in facts])


def design(data,locked,goal):
    fields = list(data['base'])
    if (type(locked) is not tuple or not set(locked)<=set(fields)
            or goal not in ('effects','minimal')):
        raise ValueError('invalid intervention set')
    fixed = sum(1<<fields.index(k) for k in set(locked))
    return dict(data,allowed=[i for i in range(1,1<<len(fields)) if not i&fixed],goal=goal)


def report(data,results):
    archive = {int(k):v for k,v in data['archive'].items()}
    measured = {0:archive[0],**results}
    return assess(data['base'],archive,measured,data['allowed'],data['goal'])


def assess_reading(request,effect):
    if effect is None:
        return 'unavailable'
    if type(effect) is not Effect:
        raise ValueError('invalid intervention measurement')
    status = check(request,effect.reading)
    if status!='accepted':
        return status
    if effect.reading.value not in (0,1):
        raise ValueError('binary outcome required')
    if effect.isolated is not True:
        return 'uncontrolled'
    if effect.at_outcome is not True:
        return 'proxy'
    if encode(effect.applied)!=encode(request.values):
        return 'wrong_action'
    return 'accepted'


def requests(identity,scope,roots,base,question):
    # AB и BA. Обе линии проверяют и исходный режим, и изменение.
    return [Intervention(identity,token_hex(16),scope,r,tuple(x.items()))
            for r,x in ((roots[0],base),(roots[0],question),(roots[1],question),(roots[1],base))]


def contrast(batch,read,expected):
    records = []
    observed = []
    for req in batch:
        effect = read(req)
        state = assess_reading(req,effect)
        records.append(dict(response=asdict(effect) if effect else None,status=state))
        if state!='accepted':
            return records,state,None
        observed.append(bool(effect.reading.value))
        if len(observed)==1 and expected is not None and observed[0]!=expected:
            return records,'changed_baseline',None
    if observed[-1]!=observed[0]:
        return records,'failed_return',None
    if observed[1]!=observed[2]:
        return records,'disagreement',None
    return records,'accepted',observed[:2] if expected is None else observed[1]


def active_basis(owner):
    if owner.origin['source']['kind']=='problem':
        return [f.number for f in examples(owner)]
    return [owner.events[0].number]


def trace(plan,answer):
    # Различаем отвержение одного объяснения и опровержение всей исходной семьи.
    # Добавленная для контроля версия исключения не входит в исходную семью.
    bank = plan['versions']
    original = bank[:-1] if plan['policy']=='exception' else bank
    removed = [r['table'] for r in bank if bit(r['table'],plan['index'])!=answer]
    return dict(index=plan['index'],change=plan['change'],outcome=answer,
                rejected=removed,surprise=all(r['table'] in removed for r in original))


class Hypotheses:
    def __init__(self,memory):
        self.memory = memory

    def preview(self,name,values=None,*,locked=(),goal='effects'):
        owner,data = case(self.memory,name,values)
        if not owner:
            return data
        preview = report(design(data,locked,goal),{})
        return dict(preview,basis=data['basis'])

    def investigate(self,name,scope,read,*,roots,values=None,locked=(),goal='effects',budget=252):
        owner,data = case(self.memory,name,values)
        if not owner:
            return data
        return self._run(owner,design(data,locked,goal),scope,read,roots,budget)

    def passage(self,identity,*,size=20,budget=252):
        from hypothesis_shape import investigate
        return investigate(self,identity,size,budget)

    def separate(self,name,left,right,read,*,roots,values=None,extra_mount=None,budget=16):
        from hypothesis_origin import separate
        return separate(self,name,left,right,read,roots=roots,values=values,
                        extra_mount=extra_mount,budget=budget)

    def discover(self,name,read,*,roots,values=None,extra_mount=None,budget=16):
        """Найти контраст в журнале того же события и проверить его на копиях."""
        from hypothesis_origin import discover
        return discover(self,name,read,roots,values,extra_mount,budget)

    def _run(self,owner,data,scope,read,roots,budget):
        if (type(scope) is not Scope or not callable(read) or type(budget) is not int
                or not 0<=budget<=252 or type(roots) is not tuple or len(roots)!=2
                or not all(label(s) for s in roots)):
            raise ValueError('invalid experiment')
        if roots[0]==roots[1]:
            return stop('shared_source')
        pair = data.get('pair')
        term = (digest([VERSION,owner.identity,pair['conditions'],'origin']) if pair else
                digest([VERSION,owner.identity,data['base'],data.get('size')]))
        identity = self.memory.remember(dict(kind='hypothesis',session=token_hex(16)),
                                        'Проверка '+owner.title,parent=owner.identity)
        with self.memory.transaction(True) as db:
            _,previous = self.memory._read(db,identity)
            previous = self.memory._append(db,identity,previous,'hypothesis_start',term,
                dict(data,scope=asdict(scope),roots=roots,budget=budget,version=VERSION))

        def record(kind,value):
            nonlocal previous
            with self.memory.transaction(True) as db:
                head = db.execute('SELECT checksum FROM meanings WHERE episode=? ORDER BY id DESC LIMIT 1',
                                  (identity,)).fetchone()
                if not head or head[0]!=previous:
                    raise ValueError('concurrent causal study')
                previous = self.memory._append(db,identity,previous,kind,term,value)

        measured,log = {},[]
        spent = 0
        while True:
            if not self._current(owner.identity,data):
                result = stop('stale')
                break
            result = report(data,measured)
            if result['status']!='test':
                break
            if spent+4>budget:
                result['status'] = 'budget'
                break
            batch = requests(identity,scope,roots,data['base'],result['question'])
            if pair:
                from hypothesis_origin import bind,origin
                batch = bind(batch,pair)
            record('hypothesis_plan',dict(requests=[asdict(r) for r in batch],plan=result))
            records,status,y = contrast(batch,read,result['outcome'])
            spent += len(records)
            record('hypothesis_trial',dict(index=result['index'],records=records,status=status,outcome=y))
            if status!='accepted':
                result = stop(status)
                break
            log.append(trace(result,y))
            measured[result['index']] = y
        if pair and result['status']=='effects':
            result['local_pattern'] = origin(measured,result['outcome'])
            result['transfer'] = 'untested'
            if result['local_pattern']=='subject' and pair['extra_mount'] and spent+4<=budget:
                # Прогноз заморожен до первого чтения на неизвестном креплении.
                other = dict(data['base'],предмет=True)
                batch = bind(requests(identity,scope,roots,data['base'],other),pair,extra=True)
                predicted = [result['outcome'],measured[2]]
                record('origin_plan',dict(requests=[asdict(r) for r in batch],expected=predicted))
                records,status,values = contrast(batch,read,None)
                spent += len(records)
                record('origin_check',dict(records=records,status=status,outcome=values))
                result['transfer'] = (status if status!='accepted' else
                                      'repeated' if values==predicted else 'refuted')
        elif pair and result['status']=='unexplained':
            result.update(local_pattern='not_reproduced',transfer='untested')
        result.update(episode=identity,spent=spent,log=log)
        record('hypothesis_result',result)
        # Отзыв основания не отменяет расходы на уже сделанные наблюдения.
        return dict(self.recall(identity,scope),spent=spent)

    def _current(self,parent,start):
        owner = self.memory.get(parent)
        if not owner or active_basis(owner)!=start['basis']:
            return False
        for episode,index in start.get('dependencies',()):
            source = self.memory.get(episode)
            if not source or any(e.data['index']==index for e in source.active('hypothesis_withdraw')):
                return False
        return True

    def explain(self,name,values=None):
        """Последнее исследование события. Его результат ограничен своей областью."""
        owner,data = case(self.memory,name,values,paired=True)
        if not owner:
            return data
        found = [i for kind in (None,'origin')
                 for i in self.memory.find(digest([VERSION,owner.identity,data['base'],kind]),
                                           'hypothesis_start',limit=1)]
        if not found:
            return self.preview(name,values)
        last = max(found,key=lambda i:i.active('hypothesis_start')[0].number)
        return self.recall(last.identity)

    def latest(self,name,values=None):
        owner,data = case(self.memory,name,values)
        if not owner:
            return data
        term = digest([VERSION,owner.identity,data['base'],None])
        matches = self.memory.find(term,'hypothesis_start',limit=1)
        if not matches:
            return self.preview(name,values)
        return self.recall(matches[0].identity)

    def counterfactual(self,name,changes,values=None):
        """Отвечать только по измеренной паре в копии выбранного события."""
        study = self.latest(name,values)
        if 'base' not in study:
            return study
        if (type(changes) is not dict or not changes or not set(changes)<=set(study['base'])
                or any(type(v) is not bool for v in changes.values())):
            return stop('wrong_fields')
        target = dict(study['base'],**changes)
        index = difference(study['base'],target)
        if not index:
            return stop('no_change')
        for row in study.get('log',[]):
            if row['index']==index:
                return stop('measured',episode=study['episode'],before=study['outcome'],
                            after=row['outcome'],values=target)
        return stop('untested',values=target)

    def recall(self,identity,scope=None):
        item = self.memory.get(identity)
        if not item or item.origin['source']['kind']!='hypothesis':
            raise ValueError('unknown study')
        def reject(status):
            return stop(status,episode=identity)
        setup = item.active('hypothesis_start')
        endings = item.active('hypothesis_result')
        if not setup or not endings:
            return reject('unfinished')
        start = setup[0].data
        if scope is not None and (type(scope) is not Scope or start['scope']!=asdict(scope)):
            return reject('changed')
        if start['version']!=VERSION or not self._current(item.origin['parent'],start):
            return reject('stale')
        result = endings[0].data
        retired = {e.data['index'] for e in item.active('hypothesis_withdraw')}
        if not retired or 'base' not in result:
            return result
        if retired=={0}:
            return dict(result,transfer='withdrawn',withdrawn=[0])
        observed = {r['index']:r['outcome'] for r in result['log'] if r['index'] not in retired}
        # Построить заново только то, что следует из сохранившихся пар.
        revised = report(start,observed)
        return dict(revised,episode=identity,withdrawn=sorted(retired),spent=result['spent'],
                    log=[r for r in result['log'] if r['index'] not in retired])

    def withdraw(self,identity,index,reason):
        """Индекс изменения взят из log. Ноль отзывает только проверку переноса."""
        if not label(reason) or type(index) is not int:
            raise ValueError('missing cause of withdrawal')
        with self.memory.transaction(True) as db:
            item,previous = self.memory._read(db,identity)
            if not item.events or item.origin['source']['kind']!='hypothesis':
                raise ValueError('unknown study')
            exists = (any(e.data['status']=='accepted' for e in item.active('origin_check'))
                      if index==0 else any(
                    e.data['index']==index and e.data['status'] in ('accepted','changed_baseline')
                    for e in item.active('hypothesis_trial')))
            if not item.active('hypothesis_result') or not exists:
                raise ValueError('unknown or unfinished trial')
            if any(e.data['index']==index for e in item.active('hypothesis_withdraw')):
                return False
            self.memory._append(db,identity,previous,'hypothesis_withdraw',VERSION,
                                 dict(index=index,reason=reason))
        return True
