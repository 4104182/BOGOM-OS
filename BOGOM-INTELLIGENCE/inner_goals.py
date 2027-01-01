# SPDX-License-Identifier: AGPL-3.0-only
"""Выбор промежуточной цели до следующего поручения и проверка на копии."""
from collections import deque
from dataclasses import dataclass, asdict
import json


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")

from information_memory import Scope
from information_search import label
from inner_memory import accept, hold
from inner_model import MAX_PATH, frame, path
from semantic_memory import encode, key

VERSION = 'world-goal/1'


def paths(model,origin,limit,allowed):
    """По одному кратчайшему пути до каждого допустимого внутреннего состояния."""
    reached = {origin:()}
    todo = deque([origin])
    while todo:
        i = todo.popleft()
        if len(reached[i]) >= limit:
            continue
        for a in model['actions']:
            j = model['edges'][i][a]
            if j in allowed and j not in reached:
                todo.append(j)
                reached[j] = reached[i]+(a,)
    return reached


def choose(model,*,after=(),prepare=3,horizon=3,recovery=6,preserve=None,
           request=None,cost=0,keep_deadlines=False):
    """Подготовка до поручения и срок после него учитываются отдельно."""
    after = path(model['actions'],after)
    if (type(keep_deadlines) is not bool
            or any(type(n) is not int or n<0 for n in (prepare,horizon,recovery,cost))
            or not horizon or len(after)+prepare+horizon+recovery>MAX_PATH or cost>10**6):
        raise ValueError('invalid goal horizon or price')
    frames = model['frames']

    def condition(raw):
        if raw is None:
            return {}
        required = frame(raw)
        for k,v in required.items():
            if k not in frames[0] or type(frames[0][k]) is not type(v):
                raise ValueError('unknown property or type')
        return required

    locks,urgent = condition(preserve),condition(request)
    def matches(i,values):
        return all(frames[i][k]==v for k,v in values.items())

    start = 0
    for action in after:
        start = model['edges'][start][action]
    allowed = {i for i in range(len(frames)) if matches(i,locks)}
    if start not in allowed:
        return hold('constraint_unmet')
    # Возврат в то же состояние по модели. Совпадения текущего кадра мало.
    back = {}
    for i in sorted(allowed):
        route = paths(model,i,recovery,allowed).get(start)
        if route is not None:
            back[i] = route
    candidates = paths(model,start,prepare,allowed)

    def outcomes(row,t):
        return {encode(x['frame']) for x in row['options'] if len(x['actions'])<=t}

    def evaluate(i):
        # Подсчитываем совместные наблюдаемые исходы. Несколько путей и
        # скрытых состояний с одним кадром не дают дополнительных голосов.
        by_frame = {}
        for j,word in paths(model,i,horizon,allowed).items():
            if j not in back:
                continue
            token = encode(frames[j])
            old = by_frame.get(token)
            if old and (len(old['actions']),len(old['return'])) <= (len(word),len(back[j])):
                continue
            by_frame[token] = {'frame':frames[j],'state':j,'actions':list(word),'return':list(back[j])}
        counts = [sum(len(o['actions'])<=t for o in by_frame.values()) for t in range(1,horizon+1)]
        length = len(candidates[i])
        shared = [sum(len(o['actions'])+length<=t for o in by_frame.values()) for t in range(1,horizon+1)]
        return dict(state=i,goal=frames[i],actions=list(candidates[i]),recovery=list(back[i]),
                    counts=counts,shared_clock=shared,score=sum(counts)-cost*length,options=list(by_frame.values()))

    baseline = evaluate(start)
    choices = [evaluate(i) for i in candidates if i in back and matches(i,urgent)]
    if not choices:
        return hold('no_plan',reason='no_reversible_request')
    # Сравниваем множества отдельно для каждого срока. Равные количества
    # могут скрывать потерю ранее доступного ответа и появление другого.
    before = [outcomes(baseline,t) for t in range(1,horizon+1)]
    for row in choices:
        now = [outcomes(row,t) for t in range(1,horizon+1)]
        row['wins'] = [len(y-x) for x,y in zip(before,now)]
        row['losses'] = [len(x-y) for x,y in zip(before,now)]
    eligible = [r for r in choices if not keep_deadlines or not any(r['losses'])]
    if not eligible:
        return hold('no_plan',reason='protected_deadline')
    # При явной просьбе сначала кратчайшее достижение. Без просьбы
    # остаёмся на месте при равном выигрыше. Обход стабилен по порядку действий.
    def rank(row):
        length = len(row['actions'])
        return ((-length if urgent else 0),row['score'],-length,-len(row['recovery']))

    chosen = max(eligible,key=rank)
    def distance(row):
        return {encode(x['frame']):len(x['actions']) for x in row['options']}
    old,new = distance(baseline),distance(chosen)
    changes = {k:[] for k in ('gained','lost','earlier','later')}
    for k in sorted(old.keys() | new.keys()):
        if k not in old:
            changes['gained'].append(json.loads(k, parse_constant=_reject_json_constant))
        elif k not in new:
            changes['lost'].append(json.loads(k, parse_constant=_reject_json_constant))
        elif old[k]!=new[k]:
            changes['earlier' if new[k]<old[k] else 'later'].append(json.loads(k, parse_constant=_reject_json_constant))
    parameters = dict(after=list(after),prepare=prepare,horizon=horizon,recovery=recovery,
                      preserve=locks or None,request=urgent or None,cost=cost,keep_deadlines=keep_deadlines)
    summaries = [{k:v for k,v in row.items() if k!='options'} for row in choices]
    mode = 'request' if urgent else 'prepare' if chosen['actions'] else 'stay'
    return hold('proposed',mode=mode,parameters=parameters,baseline=baseline,chosen=chosen,
                alternatives=summaries,changes=changes,version=VERSION,
                excluded=[i for i in candidates if i not in back])


def branches(model,proposal):
    """Проверяем обещанные пути, ожидание и возвраты. После возврата
    повторяем также известные продолжения, различающие скрытые состояния.
    """
    prefix = tuple(proposal['parameters']['after'])
    words = set()
    for row in (proposal['baseline'],proposal['chosen']):
        prep = prefix+tuple(row['actions'])
        for option in row['options']:
            trip = prep+tuple(option['actions'])+tuple(option['return'])
            for suffix in model['tests']:
                words.add(trip+tuple(suffix))
    # Длинная запись уже включает все промежуточные кадры.
    covered = set()
    result = []
    for w in sorted(words,key=lambda w:(-len(w),w)):
        if w not in covered:
            result.append(w)
            covered.update(w[:j] for j in range(len(w)))
    return result


@dataclass(frozen=True)
class Reference:
    """Основания независимости даёт организатор опыта отдельно от показаний."""
    root: str
    read: object
    independent: bool = False
    paired: bool = False
    current: bool = False


def binding(reference,read,roots):
    if reference is None:
        return 'not_requested'
    if (type(reference) is not Reference or not label(reference.root)
            or not callable(reference.read) or reference.read==read
            or any(key(reference.root)==key(s) for s in roots)):
        return 'shared_source'
    if reference.independent is not True:
        return 'dependent'
    if reference.paired is not True:
        return 'unpaired'
    if reference.current is not True:
        return 'expired'
    return 'pending'


def prediction(episode,model,options):
    # Не менять статусы исходного прогноза при последующей проверке.
    proposal = choose(model,**options)
    proposal.update(episode=episode,observed=False,external='not_requested',localised=False)
    return proposal


def propose(api,episode,scope,**options):
    if type(scope) is not Scope:
        return hold('changed')
    result,_,_ = api._load(episode,scope,current=True)
    if result['status']!='model':
        return hold(result['status'],episode=episode)
    return prediction(episode,result['model'],options)

class Audit:
    """Сначала фиксируются выбор и сравнение с ожиданием. Оценщик не видит готового ответа."""
    def __init__(self,proposal,words,reference):
        self.words = words
        self.reference = reference
        self.report = dict(proposal=proposal,checked=0,required=len(words),observed=False,
                           external='not_requested' if reference is None else 'pending',
                           localised=False,refuted=False,external_checked=0,executable=False)

    def inspect(self,study):
        ref = self.reference
        report = self.report
        study.record('inner_intention',dict(proposal=report['proposal'],branches=self.words,
                     reference=None if ref is None else dict(root=ref.root,independent=ref.independent,
                                                            current=ref.current,paired=ref.paired)))
        for w in self.words:
            study.observe(w,'review')
            report['checked'] += 1
            if study.review['differences']:
                report.update(refuted=True,word=list(w),differences=study.review['differences'])
                return
        report['observed'] = True
        if ref is None:
            return
        # Внешний канал только сверяет замороженные предсказания. Его отсчёты
        # не участвуют ни в подборе внутренних переходов, ни в уточнении модели.
        for w in self.words:
            q = study.probe(w,ref.root)
            study.record('inner_reference_plan',dict(request=asdict(q),cost=len(w)+1))
            answer = ref.read(q)
            study.spent += len(w)+1
            status = accept(q,answer)
            raw = None if answer is None else asdict(answer)
            if status=='accepted':
                report['external_checked'] += 1
                errors = [k for k,y in enumerate(raw['frames'])
                          if encode(study.samples[w[:k]])!=encode(y)]
                if errors:
                    status = 'conflict'
                    report.update(external_word=list(w),external_differences=errors)
            study.record('inner_reference',dict(status=status,response=raw))
            if status!='accepted':
                report['external'] = status
                return
        report['external'] = 'matched'


def verify(api,episode,scope,read,reference,budget,attempts,options):
    if (type(budget) is not int or not 0<=budget<=8192 or not callable(read)
            or type(attempts) is not int or not 1<=attempts<=8):
        raise ValueError('invalid goal audit')
    log = []
    spent = 0

    def stop(status,**details):
        return hold(status,episode=episode,attempts=log,spent=spent,localised=False,**details)

    if type(scope) is not Scope:
        return stop('changed')
    for _ in range(attempts):
        result,setup,samples = api._load(episode,scope,current=True)
        if result['status']!='model':
            return stop(result['status'])
        model = result['model']
        proposal = prediction(episode,model,options)
        if proposal['status']!='proposed':
            if 'reason' in proposal:
                return stop(proposal['status'],reason=proposal['reason'])
            return stop(proposal['status'])
        options = proposal['parameters']
        roots = tuple(setup['roots'])
        check = binding(reference,read,roots)
        if check not in ('not_requested','pending'):
            return stop('reference_unverified',external=check)
        words = branches(model,proposal)
        if any(len(w)>MAX_PATH for w in words):
            return stop('length_limit')
        price = sum(len(w)+1 for w in words)*(2 if reference is None else 3)
        if price>budget-spent:
            return stop('budget',needed=price)
        audit = Audit(proposal,words,reference)
        name = api.memory.get(episode).origin['title']
        new = api._run(name,scope,setup['actions'],read,roots,budget-spent,setup['depth'],
                       prior=(episode,model,samples),audit=audit)
        episode = new['episode']
        spent += new.get('spent',0)
        if 'assessment' in new:
            log.append(dict(episode=episode,**new['assessment']))
        if new['status']!='model':
            return stop(new['status'])
        assessment = new['assessment']
        if assessment['refuted']:
            continue
        outside = assessment['external']
        if outside not in ('not_requested','matched'):
            return stop('reference_conflict' if outside=='conflict' else 'reference_unverified',
                        external=outside,observed=assessment['observed'])
        if encode(new['model'])!=encode(model):
            # Новая граница между состояниями может поменять список целей,
            # даже если все уже проверенные продолжения совпали.
            continue
        return stop('verified_on_copy',observed=True,external=outside,proposal=proposal)
    return stop('attempt_limit')
