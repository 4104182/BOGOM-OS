# SPDX-License-Identifier: AGPL-3.0-only
"""Поиск нового совместного воздействия в явном меню виртуальной копии."""
from itertools import combinations

from inner_memory import add
from inner_model import simulate, MAX_PATH
from semantic_memory import digest, encode


def combinations_of(actions,lines,groups):
    """Сначала общий такт. Одиночный нулевой эффект не исключает участия."""
    if len(actions)>=6:
        return []
    used = {frozenset(g) for g in groups.values()}
    controls = tuple(a for a in actions if a in lines)
    sizes = sorted(range(2,len(controls)+1),key=lambda n:(n!=len(controls),abs(3-n),n))
    menu = []
    for n in sizes:
        for inputs in combinations(controls,n):
            if frozenset(inputs) in used:
                continue
            tag = '@'+'+'.join(str(actions.index(a)+1) for a in inputs)
            while tag in actions:
                tag = '@'+tag
            menu.append((tag,inputs))
    return menu


def recipes(model,origins,menu,horizon,paired_steps=False,hints=()):
    """Чередуем места пробы. Сложные продолжения проверяем после прямого отклика."""
    tails = [] if paired_steps else [()]
    tails.extend((a,) for a in model['actions'])
    tails += [tuple(s) for s in model['tests'] if len(s)>1]
    order = [(tuple(origin),tag,inputs) for tag,inputs in menu for origin in origins]
    if hints:
        priority = {(tuple(h['origin']),frozenset(h['inputs'])):i for i,h in enumerate(hints)}
        order.sort(key=lambda t:priority.get((t[0],frozenset(t[2])),len(priority)))
    for suffix in tails:
        for origin,tag,inputs in order:
            if len(origin)+1+len(suffix)<=min(MAX_PATH,horizon):
                yield origin,tag,inputs,suffix


def same_response(model,origin,suffix):
    """Нулевая гипотеза — те же последствия, что у паузы или одной знакомой команды."""
    i = list(simulate(model,origin))[-1][0]
    def outcome(j):
        frames = [model['frames'][j]]
        for a in suffix:
            j = model['edges'][j][a]
            frames.append(model['frames'][j])
        return frames
    return [outcome(i)]+[outcome(model['edges'][i][a]) for a in model['actions']]


class Survey:
    slot = 'mission'

    def __init__(self,proposal,menu,checks,previous=None):
        self.proposal,self.menu,self.checks = proposal,menu,checks
        self.previous = previous
        self.report = dict(kind='joint_search',proposal=proposal,tested=[],selected=None,reused=0,
                           observed=False,external='not_requested',localised=False,executable=False)

    def inspect(self,study):
        spec = self.proposal['task']
        horizon = len(spec['after'])+spec['limit']
        origins = self.proposal['origins']
        model = study.current
        groups = study.setup.get('groups',{})
        self.report['model'] = digest(model)
        saved = []
        # При одном состоянии одиночные сигналы ничего не различают. Если
        # отдельные короткие пробы вытеснят часть продолжений, снимем и
        # прямой ответ, и ответ после следующего сигнала за один опыт.
        # Сначала резервируем цену полного первого прохода в лимите проб.
        first = len(origins[0])
        prefix_cost = 0 if tuple(origins[0]) in study.samples else 2*(first+1)
        paired = (len(model['frames'])==1 and first+2<=horizon
                  and self.checks<len(self.menu)*(1+len(model['actions']))
                  and prefix_cost+2*(first+3)*min(self.checks,len(self.menu))<=study.setup['budget'])
        if self.previous and self.previous.get('model')==self.report['model']:
            saved = self.previous['tested']
            paired = self.previous.get('paired_steps',False)
        self.report['paired_steps'] = paired
        hints = self.proposal.get('suggestions',[])
        study.record('inner_joint_search',dict(task=spec,origins=origins,menu=self.menu,
                     checks=self.checks,paired_steps=paired,suggestions=hints))
        # Отдельные таблицы не позволяют невыбранным пробам попасть в граф.
        trial,compatible = {},{}
        for origin,tag,inputs,suffix in recipes(model,origins,self.menu,horizon,paired,hints):
            index = len(self.report['tested'])
            cost = 2*(len(origin)+len(suffix)+2)
            if origin not in study.samples:
                cost += 2*(len(origin)+1)
            # Лимит относится к новым опытам за вызов. Сохранённые ответы
            # восстанавливают конкурирующие объяснения без повторной оплаты.
            if index>=len(saved)+self.checks:
                self.report.update(limited=True,needed=cost)
                return
            if index>=len(saved) and study.spent+cost>study.setup['budget']:
                self.report.update(interrupted=True,needed=cost)
                return
            if origin not in study.samples:
                study.observe(origin,'review')
                if study.review['differences']:
                    self.report['refuted_prefix'] = list(origin)
                    return
            candidate = origin+(tag,)+suffix
            forecasts = same_response(model,origin,suffix)
            alternatives = compatible.setdefault((origin,tag),set(range(len(forecasts))))
            plan = dict(controls=inputs,origin=origin,suffix=suffix,alternatives=sorted(alternatives),
                        predictions=forecasts)
            if index<len(saved):
                old = saved[index]
                if (old['tag']!=tag or old['inputs']!=list(inputs) or old['origin']!=list(origin)
                        or old['suffix']!=list(suffix)):
                    raise ValueError('changed joint search')
                frames = tuple(study.samples[origin[:k]] for k in range(len(origin)+1))+tuple(old['tail'])
                self.report['reused'] += 1
            else:
                frames = study.collect(candidate,'joint',plan,{**groups,tag:inputs})
                study.trials += 1
            table = trial.setdefault(tag,{})
            for k in range(len(origin)+1):
                table[origin[:k]] = study.samples[origin[:k]]
            add(table,candidate,frames)
            actual = encode(frames[len(origin)+1:])
            alternatives.intersection_update(k for k,y in enumerate(forecasts) if encode(y)==actual)
            record = dict(tag=tag,inputs=list(inputs),origin=list(origin),suffix=list(suffix),
                          tail=list(frames[len(origin)+1:]),remaining=sorted(alternatives))
            if index>=len(saved):
                study.record('inner_joint_test',record)
            self.report['tested'].append(record)
            study.pending = study.reason = None
            if alternatives:
                continue
            # По всем проверенным продолжениям не осталось одной прежней
            # команды с такими же ответами. Для вывода о причине этого мало.
            recipe = dict(tag=tag,inputs=list(inputs),origin=list(origin),suffix=list(suffix))
            for h in hints:
                if tuple(h['origin'])==origin and set(h['inputs'])==set(inputs):
                    recipe['suggested_by'] = h['source']
                    break
            self.report['selected'] = recipe
            study.record('inner_extension',recipe)
            study.setup['groups'] = {**groups,tag:list(inputs)}
            study.setup['actions'] = tuple(model['actions'])+(tag,)
            study.current = None
            # Для выбранной операции сохранить все её опыты с разными началами.
            for word in sorted(table,key=len,reverse=True):
                if word not in study.samples:
                    rows = tuple(table[word[:i]] for i in range(len(word)+1))
                    add(study.samples,word,rows)
                    study.record('inner_sample',dict(word=word,frames=rows,differences=[]))
            return
