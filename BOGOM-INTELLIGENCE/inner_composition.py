# SPDX-License-Identifier: AGPL-3.0-only
"""Составление путей из наблюдавшихся переходов и местных действий."""
from collections import defaultdict, deque
from functools import lru_cache

from inner_model import simulate


def matches(expected,actual):
    return all(k in actual and type(actual[k]) is type(v) and actual[k]==v for k,v in expected.items())


def translate(model,groups,tick):
    # Внутренний номер составной команды зависит от порядка локальных входов.
    if type(tick) is list:
        return next((tag for tag,inputs in groups.items() if set(inputs)==set(tick)),None)
    return tick if tick in model['actions'] and tick not in groups else None


def by_effect(model,groups,i,before,after):
    """Локальное соответствие по наблюдаемому изменению. У паузы его нет."""
    if matches(after,before):
        return None
    candidates = [a for a,j in model['edges'][i].items()
                  if a not in groups and matches(after,model['frames'][j])]
    return candidates[0] if len(candidates)==1 else None


def suggestions(model,groups,origins,spec,lessons):
    """Старые воздействия задают очерёдность опытов только внутри разрешённого меню."""
    allowed = set(spec['simultaneous'])
    if len(allowed)<2 or len(model['actions'])>=6:
        return []
    hints = {}
    points = [(word,list(simulate(model,word))[-1][1]) for word in origins]
    for lesson in lessons:
        for i,tick in enumerate(lesson['ticks']):
            if type(tick) is not list or not set(tick)<=allowed or translate(model,groups,tick):
                continue
            for origin,y in points:
                if matches(lesson['frames'][i],y):
                    index = (tuple(origin),frozenset(tick))
                    hints.setdefault(index,dict(source=lesson['episode'],offset=i,origin=origin,inputs=tick))
    return list(hints.values())


def fragments(model,groups,lessons,scope):
    """Для каждого входного состояния проверить и все промежуточные кадры отрезка."""
    starts = defaultdict(list)
    for lesson in lessons:
        program = [translate(model,groups,t) for t in lesson['ticks']]
        for i,y in enumerate(model['frames']):
            for offset,expected in enumerate(lesson['frames'][:-1]):
                if not matches(expected,y):
                    continue
                j,word,renamed = i,[],[]
                for n in range(offset,len(program)):
                    a = program[n]
                    tick = lesson['ticks'][n]
                    if a is None and type(tick) is str and tick not in model['actions']:
                        a = by_effect(model,groups,j,lesson['frames'][n],lesson['frames'][n+1])
                        # Такое соответствие относится к одному переходу в этой модели.
                        # Не подставлять его в другое состояние или совместный такт.
                        if a is not None:
                            renamed.append(n-offset)
                    if a is None:
                        break
                    j = model['edges'][j][a]
                    if not matches(lesson['frames'][n+1],model['frames'][j]):
                        break
                    word.append(a)
                    starts[i].append((tuple(word),lesson['episode'],offset,lesson['scope']==scope,tuple(renamed)))
    # При совпадении входа и действий эффект в одной модели одинаков.
    # Достаточно одного основания. Сначала свой контекст, затем порядок библиотеки.
    result = {}
    for i,rows in starts.items():
        by_word = {}
        for r in sorted(rows,key=lambda x:(len(x[4]),not x[3])):
            by_word.setdefault(r[0],r)
        result[i] = list(by_word.values())
    return result


def compose(model,groups,lessons,scope,start,exits,advance,full,targets,length):
    """Среди кратчайших решений покрыть наибольшее число шагов прежним опытом."""
    pieces = fragments(model,groups,lessons,scope)
    if not pieces:
        return None
    depth,edges,queue = {start:0},{},deque([start])
    while queue:
        node = queue.popleft()
        i,m = node
        level = depth[node]+1
        edges[node] = {}
        if level>length:
            continue
        for a,j in exits[i]:
            nxt = j,advance(j,m)
            if nxt not in depth:
                depth[nxt] = level
                queue.append(nxt)
            if depth[nxt]==level:
                edges[node][a] = nxt

    @lru_cache(maxsize=None)
    def best(node):
        i,m = node
        if depth[node]==length:
            return ((0,0,0,0),(),()) if m==full and i in targets else None
        found = None
        # Один локальный шаг может соединить две части разных навыков.
        options = [((a,),None,0,False,()) for a in edges[node]]
        for word,source,offset,same,renamed in pieces.get(i,[])+options:
            nxt = node
            for a in word:
                nxt = edges[nxt].get(a)
                if nxt is None:
                    break
            if nxt is None:
                continue
            tail = best(nxt)
            if tail is None:
                continue
            score,rest,parts = tail
            rank = (score[0]+(len(word) if source else 0),score[1]-len(renamed),
                    score[2]+len(word)*same,score[3]-1)
            if found is None or rank>found[0]:
                part = dict(begin=depth[node],end=depth[nxt],kind='local')
                if source:
                    part.update(kind='skill',source=source,offset=offset,transfer=not same)
                    if renamed:
                        part['by_effect'] = [depth[node]+n+1 for n in renamed]
                found = rank,word+rest,(part,)+parts
        return found

    winner = best(start)
    if not winner or not winner[0][0]:
        return None
    score,word,parts = winner
    compact = []
    for part in parts:
        if compact and part['kind']==compact[-1]['kind']=='local':
            compact[-1]['end'] = part['end']
        else:
            compact.append(dict(part))
    return word,dict(parts=compact,reused=score[0],transferred=score[0]-score[2],by_effect=-score[1])


def changes(model,groups,lessons,steps,answer):
    """Если кадры совпали по тактам, показать, где старая команда теряет эффект."""
    proposals = []
    for lesson in lessons:
        if len(lesson['ticks'])!=len(answer) or not all(
                matches(y,s['frame']) for y,s in zip(lesson['frames'],steps)):
            continue
        rows = []
        for j,tick in enumerate(lesson['ticks']):
            a = translate(model,groups,tick)
            if a==answer[j]:
                continue
            if a is None:
                reason = 'unknown_action'
            else:
                k = model['edges'][steps[j]['state']][a]
                if matches(lesson['frames'][j+1],model['frames'][k]):
                    continue
                reason = 'different_effect'
            rows.append(dict(step=j+1,previous=tick,current=groups.get(answer[j],answer[j]),reason=reason))
        if 0<len(rows)<len(answer):
            proposals.append(dict(source=lesson['episode'],changes=rows))
    return min(proposals,key=lambda x:len(x['changes']),default=None)
