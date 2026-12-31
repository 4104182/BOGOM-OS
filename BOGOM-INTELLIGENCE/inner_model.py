# SPDX-License-Identifier: AGPL-3.0-only
"""Модель последовательностей по наблюдаемым последствиям действий на копии."""
from collections import deque
from itertools import product

from information_search import label
from semantic_memory import encode

MAX_STATES = 24
MAX_PATH = 32


class Pause(Exception):
    """Проверка прервана с указанием конкретного недостающего опыта."""


def frame(raw):
    """Совместное наблюдение. Раздельные частоты полей не заменяют снимок."""
    if (type(raw) is not dict or not 1<=len(raw)<=16 or
            not all(label(k) and (type(v) is bool or
                type(v) is int and abs(v)<=10**9 or label(v)) for k,v in raw.items())):
        raise ValueError('invalid observation')
    return dict(sorted(raw.items()))


def alphabet(actions):
    if (type(actions) not in (tuple,list) or not 1<=len(actions)<=6 or
            not all(label(a) for a in actions) or len(set(actions))!=len(actions)):
        raise ValueError('invalid actions')
    return tuple(actions)


def path(actions,word):
    if (type(word) not in (list,tuple) or len(word)>MAX_PATH or
            any(a not in actions for a in word)):
        raise ValueError('invalid action sequence')
    return tuple(word)


def simulate(model,word):
    """Всё продолжение рассчитывается без доступа к наблюдателю."""
    i = 0
    yield i,model['frames'][i]
    for a in path(model['actions'],word):
        i = model['edges'][i][a]
        yield i,model['frames'][i]


def forecast(model,word,samples):
    return [dict(step=k,state=i,frame=y,seen=tuple(word[:k]) in samples)
            for k,(i,y) in enumerate(simulate(model,word))]


def paths(model,initial,limit):
    queue = deque([(initial,())])
    seen = {initial}
    while queue:
        i,w = queue.popleft()
        yield i,w
        if len(w)<limit:
            for a in model['actions']:
                j = model['edges'][i][a]
                if j not in seen:
                    queue.append((j,w+(a,)))
                    seen.add(j)


def route(model,goal,start,limit):
    goal = frame(goal)
    if type(limit) is not int or not 0<=limit<=MAX_PATH-len(start):
        raise ValueError('invalid horizon')
    initial = list(simulate(model,start))[-1][0]
    if not set(goal)<=set(model['frames'][0]):
        raise ValueError('unknown goal')
    for i,w in paths(model,initial,limit):
        if all(encode(model['frames'][i][k])==encode(v) for k,v in goal.items()):
            return w
    return None


def explore(model,start,limit,samples):
    """Может ли прогнозируемый возврат скрывать накопление эффекта?
    Проверяем циклы самой модели. Предпочитаем ветвь с большим числом новых префиксов.
    """
    initial = list(simulate(model,start))[-1][0]
    best,count = (),0
    for i,prefix in paths(model,initial,limit):
        remaining = limit-len(prefix)
        if not remaining:
            continue
        cycles = []
        for action in model['actions']:
            j = model['edges'][i][action]
            back = next((w for k,w in paths(model,j,remaining-1) if k==i),None)
            if back is not None:
                cycles.append((action,)+back)
        # Отдельные возвраты не исключают эффекта их порядка. Проверяем
        # также два разных цикла подряд, сохраняя оба возможных порядка.
        joint = [a+b for a in cycles for b in cycles if a!=b and len(a+b)<=remaining]
        for cycle in cycles+joint:
            w = prefix+(cycle*(remaining//len(cycle)+1))[:remaining]
            new = sum(start+w[:k] not in samples for k in range(1,len(w)+1))
            if new>count:
                best,count = w,new
    return best or novel_sequence(model['actions'],start,limit,samples)


def novel_sequence(actions,start,limit,samples):
    """Если возвраты уже испытаны, искать незнакомые сочетания в истории
    действий. Сначала покрывать короткие слова, затем их продолжения.
    """
    if limit<1 or len(actions)<2:
        return ()
    depth = min(8,len(start)+limit)
    # В журнале хранятся все префиксы, значит, достаточно взять их окончания.
    known = {w[-n:] for w in samples for n in range(1,min(len(w),depth)+1)}
    beam = [((),frozenset(),(0,)*depth)]
    for _ in range(limit):
        branches = []
        for w,added,score in beam:
            for a in actions:
                tail = w+(a,)
                word = start+tail
                extra = set()
                gain = list(score)
                for n in range(1,min(depth,len(word))+1):
                    suffix = word[-n:]
                    if suffix not in known and suffix not in added:
                        gain[n-1] += 1
                        extra.add(suffix)
                branches.append((tail,added|extra,tuple(gain)))
        beam = sorted(branches,key=lambda branch:branch[2],reverse=True)[:16]
    return beam[0][0] if beam[0][1] else ()


def build(actions,tests,ask):
    """Замкнуть граф по одинаковым ответам на проверочные продолжения."""
    identifiers,access,frames,edges = {},[],[],[]

    def register(prefix):
        signature = tuple(encode(ask(prefix+suffix)) for suffix in tests)
        if signature not in identifiers:
            if len(access)>=MAX_STATES:
                raise Pause('state_limit')
            identifiers[signature] = len(access)
            access.append(prefix)
            frames.append(ask(prefix))
        return identifiers[signature]

    register(())
    # Новые состояния добавляются в конец очереди в порядке длины пути.
    while len(edges)<len(access):
        origin = access[len(edges)]
        edges.append({a:register(origin+(a,)) for a in actions})
    return dict(actions=actions,access=access,edges=edges,frames=frames,tests=tuple(tests))


def mismatch(model,samples):
    for w in sorted(samples,key=lambda w:(len(w),w)):
        if encode(list(simulate(model,w))[-1][1])!=encode(samples[w]):
            return w
    return None


def distinguish(model,w,ask):
    """Подменяем префиксы их представителями до первого изменения ответа."""
    before = ask(w)
    i = 0
    for k,a in enumerate(w):
        left = tuple(model['access'][i])+(a,)
        i = model['edges'][i][a]
        right = tuple(model['access'][i])
        suffix = w[k+1:]
        after = ask(right+suffix)
        if encode(before)!=encode(after):
            # Короткая версия склеила два одинаковых снимка, но одно и то же
            # продолжение даёт разные наблюдения. Сохраняем обе истории.
            if not suffix or suffix in model['tests'] or encode(ask(left))!=encode(ask(right)):
                raise ValueError('inconsistent state split')
            return dict(left=left,right=right,visible=ask(right),continuation=suffix,
                        first=before,second=after,counterexample=w)
        before = after
    raise ValueError('missing counterexample')


def challenges(model,depth):
    """Проверить слияния состояний ещё на нескольких шагах. В конце
    использовать уже найденные различающие продолжения, в том числе длинные.
    """
    # Взаимодействие может не проявляться ни на одном одиночном ходе.
    if depth and len(model['actions'])>2:
        yield tuple(model['actions'])
        yield tuple(reversed(model['actions']))
    for suffix in model['tests']:
        for n in range(1,depth+1):
            for prefix in model['access']:
                for tail in product(model['actions'],repeat=n+1):
                    yield prefix+tail+suffix


def learn(actions,samples,read,save,depth):
    """read добавляет результаты с начала ветки. save фиксирует версию до контроля."""
    tests = [()]
    witnesses = []

    def ask(w):
        if len(w)>MAX_PATH:
            raise Pause('length_limit')
        if w not in samples:
            read(w,'identify')
        return samples[w]

    while True:
        model = build(actions,tests,ask)
        # Не платим повторно за известные префиксы. При новом наблюдении
        # сначала сравниваем прогноз всей ветки, включая промежуточные кадры.
        conflict = mismatch(model,samples)
        if conflict is None:
            save(model)
            for w in challenges(model,depth):
                if len(w)>MAX_PATH:
                    raise Pause('length_limit')
                if w not in samples:
                    read(w,'challenge')
                    conflict = next((w[:k] for k,(_,y) in enumerate(simulate(model,w))
                                     if encode(y)!=encode(samples[w[:k]])),None)
                if conflict is not None:
                    break
        if conflict is None:
            return dict(model=model,witnesses=witnesses)
        split = distinguish(model,conflict,ask)
        witnesses.append(split)
        tests.append(split['continuation'])
        if len(tests)>MAX_STATES:
            raise Pause('state_limit')


def motion(record,signals,step=0):
    """Мысленное продолжение из конкретной точки прежнего опыта. В миллиметрах."""
    import math
    from dataclasses import asdict
    from deliberation import before_choice
    from mental_trials import hazard, MAX_STEPS
    from world_model import add, STEP, ZERO, vector
    if (type(step) is not int or type(signals) not in (list,tuple)
            or not 1<=len(signals)<=MAX_STEPS-step
            or not all(vector(u) and math.dist(ZERO,u)<=STEP for u in signals)):
        raise ValueError('invalid motion sequence')
    session,bounds = before_choice(record,step)
    scene = bounds.enlarge(session.scene)
    start = (scene.hand.center,scene.item.center)
    result = dict(status='forecast',source='imagined',executable=False,command_ready=False,
                  scope=asdict(session.scope),observations=len(session.events),after_steps=step,
                  version=len(session.versions),bounds=asdict(bounds),
                  initial=dict(hand=start[0],item=start[1]),steps=[])
    for i,signal in enumerate(signals):
        delta = session.model.forward(signal)
        end = tuple(add(x,d) for x,d in zip(start,delta))
        blocked = hazard(scene,(signal,start,end),bounds,1,i)
        if blocked:
            result.update(status='obstacle',risk=blocked,stopped_before=i+1)
            break
        result['steps'].append(dict(signal=tuple(signal),hand=end[0],item=end[1],
                                    error_margin=tuple((i+1)*v for v in bounds.error)))
        start = end
    return result
