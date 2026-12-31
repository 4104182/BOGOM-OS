# SPDX-License-Identifier: AGPL-3.0-only
"""Короткие занятия до поручения. Смена первого действия имеет заданную цену."""
from functools import lru_cache

from inner_memory import hold
from inner_model import path
from inner_practice import commit, prepare, price
from inner_return import waiting
from inner_study import Study, candidates, partition, proposal, signatures

VERSION = 'world-session/1'
LIMIT = 12


def previous_topic(api,episode):
    """Тема последнего проверенного упражнения в этой цепочке, включая обязательное."""
    while episode:
        record = api.memory.get(episode)
        practice = record.active('inner_result')[0].data.get('practice')
        if practice and practice['checked']:
            return practice['word'][0]
        episode = record.active('inner_start')[0].data['previous']
    return None


def shortlist(rows,known,horizon,programs):
    """Одинаковое разделение версий с тем же началом достаточно купить один раз."""
    table = next(iter(rows.values()))
    ordered = table if programs is None else sorted(programs,key=lambda w:(len(w),w))
    choices = {}
    seen = set()
    for word in ordered:
        if len(word)>=horizon or word in known:
            continue
        groups = tuple(map(tuple,partition(rows,word)))
        key = word[0],groups
        if key in seen or len(groups)==1:
            continue
        seen.add(key)
        choices.setdefault(word[0],[]).append(word)
    # При большом меню дать место разным началам. Оптимум только внутри списка.
    words = [items[i] for i in range(max(map(len,choices.values()),default=0))
             for items in choices.values() if i<len(items)]
    return words[:LIMIT],len(words)


def compare(rows,disputed,words,previous,budget,switch_cost,steps=LIMIT):
    """Точный перебор наборов. Для каждой возможной версии считаем спорные исходы."""
    if len(words)>LIMIT:
        raise ValueError('too many session options')
    keys = list(rows)
    index = {x:i for i,x in enumerate(keys)}
    # Маска продолжений, на которых две версии расходятся хотя бы в одном поле.
    differences = [[sum(1<<i for i,w in enumerate(disputed) if a[w]!=b[w])
                    for b in rows.values()] for a in rows.values()]

    @lru_cache(None)
    def remaining(group):
        # У всех версий данной ветви один полный журнал оплаченных наблюдений.
        i = (group & -group).bit_length()-1
        mask = 0
        for j,bits in enumerate(differences[i]):
            if group & (1<<j):
                mask |= bits
        return bin(mask).count('1')

    def gain(groups):
        return len(disputed)-max(map(remaining,groups))

    splits = {w:tuple(sum(1<<index[k] for k in g) for g in partition(rows,w)) for w in words}
    immediate = {w:gain(groups) for w,groups in splits.items()}
    ranked = sorted(words,key=lambda w:(-immediate[w],price(w),w))
    best = {}
    starts = set()
    least = None

    def consider(label,resolved,frames,switches,selected):
        cost = frames + switches*(0 if label=='free' else switch_cost)
        if cost>budget:
            return
        rank = resolved,-cost,-switches,-len(selected)
        if label=='plan' and (label not in best or rank>=best[label][0]):
            if label not in best or rank>best[label][0]:
                starts.clear()
            # Весь набор можно начать с любого блока. Если в нём есть предыдущая
            # тема, ровно её блок первым даёт минимальное число смен.
            topics = {w[0] for w in selected}
            starts.update({previous} if previous in topics else topics)
        if label not in best or rank>best[label][0]:
            best[label] = rank,selected,frames,switches

    def visit(i,groups,selected,frames,topics):
        nonlocal least
        if selected:
            switches = len(topics)-1+int(previous is not None and previous not in topics)
            resolved = gain(groups)
            if resolved:
                cost = frames+switch_cost*switches
                least = cost if least is None else min(least,cost)
                consider('plan',resolved,frames,switches,selected)
                consider('free',resolved,frames,switches,selected)
                if switches==0:
                    consider('stay',resolved,frames,switches,selected)
                if len(selected)==1:
                    consider('single',resolved,frames,switches,selected)
            if resolved==len(disputed) or len(selected)==steps:
                return
        for j in range(i,len(ranked)):
            w = ranked[j]
            split = tuple(a&b for a in groups for b in splits[w] if a&b)
            if len(split)>len(groups):
                visit(j+1,split,selected+(w,),frames+price(w),topics|{w[0]})

    visit(0,((1<<len(rows))-1,),(),0,set())
    if 'plan' not in best:
        return hold('budget',needed=least) if least is not None else hold('no_separator')

    def summary(label):
        if label not in best:
            return dict(selected=[],resolved=0,cost=0,frames=0,switches=0)
        rank,selection,frames,switches = best[label]
        # При фиксированном наборе блоки одинаковых начал дают минимум переключений.
        blocks = {}
        for word in selection:
            blocks.setdefault(word[0],[]).append(list(word))
        order = blocks.pop(previous,[])
        for block in blocks.values():
            order.extend(block)
        return dict(selected=order,resolved=rank[0],cost=-rank[1],frames=frames,switches=switches)

    return hold('planned',starts=sorted(starts),
                **{k:summary(k) for k in ('plan','single','stay','free')})


def plan(api,episode,scope,**options):
    return _plan(api,episode,scope,False,**options)


def explain(api,episode,scope,**options):
    """Проверить чувствительность выбора, не запрашивая опыт и не меняя память."""
    return _plan(api,episode,scope,True,**options)


def _plan(api,episode,scope,diagnose,*,budget=32,switch_cost=0,steps=4,horizon=3,programs=None,examples=None):
    if (type(horizon) is not int or not 2<=horizon<=4 or
            type(switch_cost) is not int or not 0<=switch_cost<=8192 or
            type(steps) is not int or not 1<=steps<=LIMIT):
        raise ValueError('invalid session price or horizon')
    guard = prepare(api,episode,scope,programs=[],budget=budget)
    if guard['status']!='covered':
        return guard
    if waiting(api,episode)[0]:
        return hold('task_pending')
    current,_,samples = api._load(episode,scope,current=True)
    if current['status']!='model':
        return hold(current['status'])
    if programs is not None:
        if type(programs) not in (tuple,list) or len(programs)>LIMIT:
            raise ValueError('invalid session menu')
        programs = [path(current['model']['actions'],w) for w in programs]
        if len(set(programs))!=len(programs) or any(not 0<len(w)<horizon for w in programs):
            raise ValueError('invalid session program')
    models = candidates(api,episode,current,samples,examples)
    if models is None:
        return hold('example_unavailable')
    rows = signatures(models,horizon)
    if len(rows)<2:
        return hold('no_alternative')
    table = next(iter(rows.values()))
    disputed = [w for w in table if len(w)==horizon and w not in samples and
                len({row[w] for row in rows.values()})>1]
    if not disputed:
        return hold('no_dispute')
    options,count = shortlist(rows,samples,horizon,programs)
    previous = previous_topic(api,episode)
    result = compare(rows,disputed,options,previous,budget,switch_cost,steps)
    if result['status']!='planned':
        return dict(result,disputed=len(disputed),considered=len(options),available=count)
    word = tuple(result['plan']['selected'][0])
    fee = switch_cost if previous is not None and word[0]!=previous else 0
    groups = partition(rows,word)
    left = [sum(len({rows[k][w] for k in g})>1 for w in disputed) for g in groups]
    # В журнал попадает полный расчёт, к наблюдателю уходит только первая проба.
    p = proposal(models,rows,samples,horizon,disputed,word,groups,left)
    p.update(version=VERSION,horizon=horizon,observed=False,localised=False,
             menu_source='automatic' if programs is None and examples is None else 'restricted',
             scope=guard['scope'],episode=episode,model=guard['model'],paused=None,required=None,
             budget=budget-fee,programs=list(map(list,options)),available=count,
             previous=previous,switch_cost=switch_cost,fee=fee,limit=budget,steps=steps,comparison=result)
    if diagnose:
        log = api.practice_history(episode,scope)
        if log['status']!='history':
            return hold(log['status'])
        if not log['latest']:
            return hold('superseded')
        p['explanation'] = explain_choice(p,rows,disputed,options,log)
    return p


def explain_choice(p,rows,disputed,options,log):
    """Контрольные пересчёты на одних и тех же доступных программах и прогнозах."""
    previous,fee = p['previous'],p['switch_cost']
    first = tuple(p['selected'][0])
    chosen = first[0]
    original = p['comparison']

    def rerun(words=options,last=previous,charge=fee):
        test = compare(rows,disputed,words,last,p['limit'],charge,p['steps'])
        if test['status']!='planned':
            return dict(status=test['status'],first=None,resolved=0,starts=[])
        return describe(test)

    def describe(test):
        selected = test['plan']
        return dict(status='planned',first=selected['selected'][0][0],
                    resolved=selected['resolved'],cost=selected['cost'],starts=test['starts'])

    actual = describe(original)
    forget = rerun(last=None) if previous is not None else actual
    free = rerun(charge=0) if fee else actual
    neutral = forget if not fee else free
    if previous is not None and fee:
        neutral = rerun(last=None,charge=0)
    omitted = rerun([w for w in options if w[0]!=chosen])
    # Меняем только точку отсчёта переключений в мысленном сравнении.
    # Снимки всех упражнений остаются в таблице, фактический план не заменяется.
    trials = [r for r in log['records'] if r['selection']!='mission']
    auto = next((r['topic'] for r in reversed(trials) if r['selection']=='automatic'),None)
    if auto==previous:
        independent = actual
    elif auto is None:
        independent = forget
    else:
        independent = rerun(last=auto)

    # Поменять порядок имён, оставив переходы и кадры на своих местах.
    # Достаточно переименовать входы в таблице, не перестраивая саму модель.
    names = sorted({a for w in next(iter(rows.values())) for a in w})
    rename = dict(zip(names,reversed(names)))

    def swap(w):
        return tuple(rename[a] for a in w)

    table = {k:{swap(w):y for w,y in r.items()} for k,r in rows.items()}
    flipped = compare(table,list(map(swap,disputed)),list(map(swap,options)),
                      rename.get(previous),p['limit'],fee,p['steps'])
    renamed = rename[flipped['plan']['selected'][0][0]]

    # Оценка одного шага. В цене учитываются и варианты иной длины.
    peers = {}
    offers = []
    for w in options:
        if len(w)!=len(first) and p['steps']!=1:
            continue
        left = max(sum(len({rows[k][q] for k in block})>1 for q in disputed)
                   for block in partition(rows,w))
        gain = len(disputed)-left
        if len(w)==len(first):
            peers[w[0]] = max(peers.get(w[0],0),gain)
        if p['steps']==1 and gain:
            offers.append(dict(word=list(w),resolved=gain,frames=price(w)))
    return dict(topic=chosen,actual=actual,no_previous=forget,free=free,neutral=neutral,
                selections=log['selections'],previous_source=trials[-1]['selection'] if trials else None,
                automatic_topic=auto,from_automatic=independent,
                without_topic=omitted,relabelled=renamed,equal_length=peers,offers=offers,
                order_sensitive=forget['first']!=chosen,price_sensitive=free['first']!=chosen,
                name_sensitive=renamed!=chosen,limited=p['available']>len(options),
                interest=None,observed=False,executable=False)


def price_profile(offers,previous,budget,switch_cost,repeat_cost):
    """Порог для всех проб прежней темы при одной следующей покупке."""
    stay = [o for o in offers if o['word'][0]==previous]
    leave = [o for o in offers if o['word'][0]!=previous]

    def best(group,fee):
        ready = [dict(o,cost=o['frames']+fee) for o in group if o['frames']+fee<=budget]
        return min(ready,key=lambda o:(-o['resolved'],o['cost'],o['word']),default=None)

    alternative = best(leave,switch_cost)

    def pick(extra):
        old = best(stay,extra)
        if old is None or alternative is None:
            return old or alternative
        # При равенстве выигрыша и цены планировщик минимизирует число смен.
        if (old['resolved'],-old['cost'])>=(alternative['resolved'],-alternative['cost']):
            return old
        return alternative

    # С удорожанием повтора его лучший доступный выигрыш только убывает.
    # Учитываем и короткие запасные пробы, когда первая уже недоступна.
    threshold = stop = reason = None
    if not stay:
        reason = 'no_repeat'
    elif not alternative:
        reason = 'switch_budget' if leave else 'no_switch'
        stop = max(0,budget-min(o['frames'] for o in stay)+1)
    else:
        limits = []
        for o in stay:
            if o['resolved']>=alternative['resolved']:
                cap = budget if o['resolved']>alternative['resolved'] else alternative['cost']
                limits.append(cap-o['frames'])
        threshold = max(0,max(limits,default=-1)+1)
        if threshold==0:
            reason = 'already_changed'
        else:
            prior = pick(threshold-1)
            reason = 'budget' if prior['cost']==budget else 'price'
    return dict(baseline=pick(0),choice=pick(repeat_cost),alternative=alternative,
                threshold=threshold,stop=stop,reason=reason)


def price_choice(api,episode,scope,*,repeat_cost=0,budget=32,switch_cost=0,
                 horizon=3,programs=None,examples=None):
    """Мысленный расчёт без повторного запуска упражнения или записи опыта."""
    if type(repeat_cost) is not int or not 0<=repeat_cost<=8192:
        raise ValueError('invalid repeat cost')
    p = explain(api,episode,scope,steps=1,budget=budget,switch_cost=switch_cost,
                horizon=horizon,programs=programs,examples=examples)
    if p['status']!='planned':
        return p
    if p['previous'] is None:
        return hold('no_previous')
    info = p['explanation']
    report = price_profile(info['offers'],p['previous'],budget,switch_cost,repeat_cost)
    baseline = report['baseline']
    if not baseline or (baseline['word'],baseline['resolved'],baseline['cost'])!=(
            p['selected'][0],p['resolved'],p['cost']+p['fee']):
        return hold('inconsistent')
    return hold('priced',episode=episode,scope=p['scope'],sources=p['sources'],
                previous=p['previous'],previous_source=info['previous_source'],
                budget=budget,repeat_cost=repeat_cost,switch_cost=switch_cost,
                offers=info['offers'],limited=info['limited'],menu_source=p['menu_source'],
                observed=False,interest=None,conditional=True,**report)


def run(api,episode,scope,read,*,budget=32,steps=4,**options):
    if (type(steps) is not int or not 1<=steps<=LIMIT or not callable(read)
            or type(budget) is not int or not 0<=budget<=8192):
        raise ValueError('invalid session limits')
    spent = fees = 0
    history = []

    def stop(status,**details):
        return hold(status,episode=episode,spent=spent,fees=fees,cost=spent+fees,
                    steps=history,localised=False,**details)

    for remaining in range(steps,0,-1):
        p = plan(api,episode,scope,budget=budget-spent-fees,steps=remaining,**options)
        if p['status']!='planned':
            return stop(p['status'],next_plan=p)
        d = commit(api,episode,scope,read,p,Study)
        spent += d['spent']
        fee = p['fee'] if d['spent'] else 0
        fees += fee
        episode = d.get('episode',episode)
        history.append(dict(episode=episode,word=p['selected'][0],spent=d['spent'],
                            fee=fee,status=d['status']))
        if d['status'] not in ('checked','revised'):
            return stop(d['status'])
        if d['practice']['unexpected']:
            return stop('unexpected')
    return stop('step_limit')
