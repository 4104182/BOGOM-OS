# SPDX-License-Identifier: AGPL-3.0-only
"""Проекция действующих примеров в понятия и проверяемые составные гипотезы."""
from dataclasses import dataclass

import abstraction_rules as model
from semantic_memory import digest


POLICY = 'composition/1'


def operation(rule):
    return dict(kind=rule.kind,values=list(rule.values))


def program(plan,fields,x=None):
    """Промежуточные значения — вычисления, ни одно не является наблюдением."""
    steps = []

    def node(part):
        if not part.rule:
            i, = part.fields
            return dict(field=fields[i]), x[i] if x is not None else None
        if part.children:
            args = [node(child) for child in part.children]
        else:
            args = [(dict(field=fields[i]),x[i] if x is not None else None) for i in part.fields]
        value = part.rule.apply(tuple(v for _,v in args)) if x is not None else None
        number = len(steps)+1
        steps.append(dict(number=number,level=part.depth,rule=operation(part.rule),
                          concept=digest(operation(part.origin)),args=[a for a,_ in args],value=value))
        return dict(step=number),value

    _,value = node(plan)
    return dict(depth=plan.depth,steps=steps,value=value)


@dataclass
class Library:
    """Каталог пересобирается по номерам фактов. Снимок прогноза остаётся в журнале."""
    bank: dict

    @classmethod
    def from_lessons(cls,lessons):
        bank = {}
        for mode,title,fields,facts,evidence in lessons:
            for op,path,order in model.extract(mode,len(fields),facts):
                source = dict(title=title,fields=fields,evidence=evidence,
                              path=[[side,list(indices)] for side,indices in path],order=list(order))
                bank.setdefault(op,[]).append(source)
        return cls(bank)

    def describe(self,keys=None):
        rows = []
        for op,origins in self.bank.items():
            rule = operation(op)
            identity = digest(rule)
            if keys is None or identity in keys:
                rows.append(dict(concept=identity,rule=rule,origins=sorted(origins,key=digest)))
        return sorted(rows,key=lambda r:r['concept'])

    def infer(self,names,flags,facts,x):
        result = model.solve(flags,facts,self.bank,x)
        options = result.pop('options',{})
        q = result.pop('question',None)
        # При расхождении сохраняются оба объяснения вместе с различающим вопросом.
        distinct = {}
        for sig,plan in options.items():
            k = sig.apply(q) if q else None
            if k not in distinct:
                distinct[k] = program(plan,names,q)
            if len(distinct)==2 or not q:
                break
        example = None
        if result['status'] in ('hypothesis','mapped'):
            plan = next(iter(options.values()))
            example = program(plan,names,x)
            if result['status']=='hypothesis' and example['value']!=result['prediction']:
                raise ValueError('inconsistent program')
        origins = set()
        visited = set()

        def trace(plan):
            if plan.origin and id(plan) not in visited:
                visited.add(id(plan))
                origins.add(plan.origin)
                for child in plan.children:
                    trace(child)

        for plan in options.values():
            trace(plan)
        used = {digest(operation(op)) for op in origins}
        return dict(result,policy=POLICY,variants=len(options),concepts=self.describe(used),
                    compound=any(p.children for p in options.values()),
                    program=example,alternatives=list(distinct.values()) if q else [],
                    question=dict(zip(names,q)) if q else None,executable=False)
