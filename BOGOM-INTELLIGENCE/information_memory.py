# SPDX-License-Identifier: AGPL-3.0-only
"""Опыты на копиях одного события. Сохраняем план до запроса показания."""
from dataclasses import asdict, dataclass
from secrets import token_hex

from information_search import Model, integer, label, plan

VERSION = 'information/1'


@dataclass(frozen=True)
class Scope:
    subject: str
    body: str
    mount: str
    configuration: str
    calibration: str
    event: str
    window: str

    def __post_init__(self):
        if not all(label(s) for s in asdict(self).values()):
            raise ValueError('incomplete scope')


@dataclass(frozen=True)
class Request:
    episode: str
    ticket: str
    scope: Scope
    steps: tuple
    channel: str
    root: str


@dataclass(frozen=True)
class Reading:
    ticket: str
    scope: Scope
    root: str
    value: int
    # Внешнее основание привязки и применимости калибровки во время действия.
    # Его нельзя вывести из совпадения имени или числа.
    linked: bool = False


@dataclass(frozen=True)
class Known:
    """Первичное показание до выбора новых операций."""
    scope: Scope
    channel: str
    root: str
    value: int
    linked: bool = False


@dataclass(frozen=True)
class Need:
    """Наблюдатель задачи предлагает ядру выбрать опыт для текущего вопроса."""
    question: dict
    model: Model
    scope: Scope
    read: object
    budget: int
    blocked: tuple = ()
    observed: tuple = ()


def initial(model,scope,budget,blocked,observed):
    """Фильтр по фактам одного окна. Отдельно проверяем принадлежность каждого."""
    if type(observed) is not tuple or len(observed)>64:
        raise ValueError('invalid observations')
    channels = {c.name:c for c in model.channels}
    keep = list(range(len(model.answers)))
    reject = None
    for row in observed:
        if (type(row) is not Known or type(row.scope) is not Scope
                or not label(row.channel) or not label(row.root)
                or type(row.linked) is not bool or not integer(row.value)):
            raise ValueError('invalid observation')
        c = channels.get(row.channel)
        if row.scope!=scope:
            reject = 'changed'
        elif not row.linked:
            reject = 'unbound'
        elif not c or not c.available or c.root!=row.root or row.root in blocked:
            reject = 'wrong_source'
        else:
            keep = [i for i in keep if c.intervals[i][0]<=row.value<=c.intervals[i][1]]
    if reject:
        return dict(goal=model.goal,status=reject,answer=None,executable=False)
    return plan(model,remaining=keep,budget=budget,blocked=blocked)


def check(request,response):
    if response is None:
        return 'unavailable'
    if (type(response) is not Reading or type(response.scope) is not Scope
            or not label(response.ticket) or not label(response.root)
            or not integer(response.value) or type(response.linked) is not bool):
        raise ValueError('invalid reading')
    if response.ticket!=request.ticket:
        return 'wrong_request'
    if response.scope!=request.scope:
        return 'changed'
    if response.root!=request.root:
        return 'wrong_source'
    if not response.linked:
        return 'unbound'
    return 'accepted'


class Information:
    def __init__(self,memory):
        self.memory = memory

    def missing(self,name,known,*,costs=None,budget=10000):
        from information_tasks import missing
        return missing(self.memory,name,known,costs,budget)

    def contrast(self,name,left,right,*,budget=10000):
        from information_tasks import contrast
        return contrast(self.memory,name,left,right,budget)

    def _record(self,identity,kind,data):
        with self.memory.transaction(True) as db:
            item,previous = self.memory._read(db,identity)
            if item.active('revocation'):
                return False
            self.memory._append(db,identity,previous,kind,VERSION,data)
            return True

    def run(self,model,scope,read,*,budget,blocked=(),observed=(),parent=None,question=None):
        """Выбираем сами, наблюдатель видит только запрос без прогноза и ключей."""
        if type(model) is not Model or type(scope) is not Scope or not callable(read):
            raise ValueError('invalid experiment')
        if (parent is None)!=(question is None):
            raise ValueError('missing task binding')
        report = initial(model,scope,budget,blocked,observed)
        identity = self.memory.remember(dict(kind='information',run=token_hex(16)),
                                        model.goal,parent=parent)
        self._record(identity,'design',dict(model=asdict(model),scope=asdict(scope),
                                            budget=budget,blocked=blocked,question=question,
                                            observed=[asdict(x) for x in observed]))
        spent = 0
        while report['status']=='ask':
            p = report['program']
            request = Request(identity,token_hex(16),scope,tuple(p['steps']),p['channel'],p['root'])
            if not self._record(identity,'question',dict(request=asdict(request),plan=report)):
                return self.recall(identity,scope)
            response = read(request)
            spent += p['cost']
            status = check(request,response)
            raw = asdict(response) if response is not None else None
            if not self._record(identity,'sample',dict(raw=raw,status=status,spent=spent)):
                return self.recall(identity,scope)
            if status!='accepted':
                report = dict(goal=model.goal,status=status,answer=None,executable=False)
                break
            keep = [i for i,(lo,hi) in zip(report['remaining'],report['forecast'])
                    if lo<=response.value<=hi]
            report = plan(model,remaining=keep,budget=budget-spent,blocked=blocked)
        result = dict(report,episode=identity,spent=spent)
        if not self._record(identity,'finding',result):
            return self.recall(identity,scope)
        return result

    def recall(self,identity,scope):
        """Воспроизведение вывода о заданном прошлом событии. Срок не продлевается."""
        item = self.memory.get(identity)
        if not item or item.origin['source']['kind']!='information' or type(scope) is not Scope:
            raise ValueError('unknown experiment')
        last = item.finding
        if item.active('revocation'):
            status = 'withdrawn'
        elif not last or last.term!=VERSION:
            status = 'unfinished'
        elif item.active('design')[0].data['scope']!=asdict(scope):
            status = 'changed'
        else:
            return last.data
        return dict(status=status,episode=identity,answer=None,executable=False)

    def withdraw(self,identity,reason):
        """Снять свидетельство и только зависящий от него пример в одной транзакции."""
        with self.memory.transaction(True) as db:
            item,previous = self.memory._read(db,identity)
            if (not item.events or item.origin['source']['kind']!='information' or not label(reason)):
                raise ValueError('unknown experiment or reason')
            if item.active('revocation'):
                return False
            self.memory._append(db,identity,previous,'revocation',VERSION,dict(reason=reason))
            parent = item.origin['parent']
            if parent:
                task,chain = self.memory._read(db,parent)
                for fact in task.active('analog_fact'):
                    if fact.data.get('acquisition')==identity:
                        chain = self.memory._append(db,parent,chain,'withdraw','',
                                                    dict(acquisition=identity),fact.number)
            return True
