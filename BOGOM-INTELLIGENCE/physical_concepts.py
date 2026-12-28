# SPDX-License-Identifier: AGPL-3.0-only
"""Индукция проверяемых понятий из отклика. Никаких классов объектов и материалов."""
from hashlib import sha256
from statistics import median, mean

from causal_study import OUTPUTS, RESOLUTION, ERROR
from experiment_memory import encode

# Сначала абсолютные измерения, затем их разности при росте боковой нагрузки.
EPS = (*ERROR,*ERROR,2*ERROR[0],2*ERROR[1])
MIN_GROUP = 7


def digest(value):
    return sha256(encode(value).encode()).hexdigest()


def independent(rows,*,legacy=False):
    """Каждая форма даёт один голос. Противоречивые повторы не усредняем."""
    groups = {}
    for sample in rows:
        groups.setdefault(sample['key'],[]).append(sample)
    for group in groups.values():
        spread = [max(col)-min(col) for col in zip(*(q['x']+q['y'] for q in group))]
        if any(v>4*e+r for v,e,r in zip(spread,(*EPS,*ERROR),RESOLUTION*4)):
            continue
        if legacy or len(group)==1:
            yield group[-1]
            continue
        # Один реальный представитель рядом с медианой. Номер записи не признак.
        centers=list(map(median,zip(*(q['x']+q['y'] for q in group))))
        def distance(q):
            vector=q['x']+q['y']
            return sum(abs(x-c)/e for x,c,e in zip(vector,centers,(*EPS,*ERROR))),vector,q['body']
        yield min(group,key=distance)


def partition(group, outcome, depth=0, path=()):
    """Ищем разрез с максимальным уменьшением суммы квадратов ошибок."""
    y = [s['y'][outcome] for s in group]
    total = sum(y)
    n = len(y)
    loss = sum((v-total/n)**2 for v in y)
    best = None
    if depth<4 and n>=2*MIN_GROUP and loss/n>RESOLUTION[outcome]**2:
        for index,e in enumerate(EPS):
            ordered = sorted(group,key=lambda s:s['x'][index])
            left = 0.
            for k in range(1,n):
                left += ordered[k-1]['y'][outcome]
                if min(k,n-k)<MIN_GROUP:
                    continue
                a,b = (q['x'][index] for q in ordered[k-1:k+1])
                diff = abs(left/k-(total-left)/(n-k))
                gain = diff*diff*k*(n-k)/n
                if b-a < .2*e or diff<2*RESOLUTION[outcome] or gain < .3*loss:
                    continue
                if best is None or gain>best[0]:
                    best = gain,index,(a+b)/2,ordered,k
    if best is None:
        if path:
            yield path,group
        return
    _,index,cut,ordered,k = best
    for smaller,part in ((True,ordered[:k]),(False,ordered[k:])):
        yield from partition(part,outcome,depth+1,(*path,(index,cut,smaller)))


def applies(path,x):
    return all((x[col]<=cut)==lower for col,cut,lower in path)


def bounds(group,path):
    # Не допускаем экстраполяции по признакам, на которых построено разделение.
    limits = []
    for col in sorted({i for i,_,_ in path}):
        values = [s['x'][col] for s in group]
        limits.append((col,min(values)-2*EPS[col],max(values)+2*EPS[col]))
    return tuple(limits)


def inside(limits,x):
    return all(lo<=x[col]<=hi for col,lo,hi in limits)


def local_law(group,i,path):
    """Проверяем, переносится ли внутри группы зависимость лучше константы.

    Ошибка прямой при исключении каждой точки вычислена через её рычаг.
    Слабое изменение входа в пределах шума не задаёт надёжный наклон.
    """
    y = [s['y'][i] for s in group]
    center = median(y)
    best = mean(abs(v-center) for v in y)
    law = dict(offset=center,scale=0.,feature=None)
    n = len(y)
    for col in sorted({i for i,_,_ in path}):
        x = [s['x'][col] for s in group]
        mx,my = mean(x),mean(y)
        var = sum((v-mx)**2 for v in x)
        if var/n < (2*EPS[col])**2:
            continue
        scale = sum((a-mx)*(b-my) for a,b in zip(x,y))/var
        offset = my-scale*mx
        leverages = [1/n+(a-mx)**2/var for a in x]
        if max(leverages)>.85:
            continue
        loss = mean(abs(b-offset-a*scale)/(1-h) for a,b,h in zip(x,y,leverages))
        if loss < .85*best:
            best = loss
            law = dict(offset=offset,scale=scale,feature=col)
    return law


def apply_law(law,x):
    if law['feature'] is None:
        return law['offset']
    return law['offset']+x[law['feature']]*law['scale']


class Concepts:
    """Словарь строится заново по фактам. Границы и число групп заранее неизвестны."""
    def __init__(self, examples=(),*,legacy=False):
        rows = list(examples)
        self.legacy=legacy
        if not legacy:
            rows.sort(key=lambda q:q['key'])
        self.raw=rows
        unique = list(independent(rows,legacy=legacy))
        self.samples = unique
        self.seen = {}
        for q in rows:
            self.seen.setdefault(q['key'],set()).add(q['body'])
        self.keys = frozenset(q['key'] for q in unique)
        self.rules = []
        self.baseline = {}
        self.bodies = sorted({q['body'] for q in unique})
        # Разделение по геометрии, независимо от значения отклика и идентификатора сессии.
        train,control = [],[]
        for q in unique:
            (control if int(digest(q['key'])[:8],16)%3==0 else train).append(q)
        self.counts = dict(objects=len(unique),train=len(train),control=len(control))
        validation=[q for q in rows if int(digest(q['key'])[:8],16)%3==0]
        if len(train)<2*MIN_GROUP or len(control)<3:
            return
        for i,name in enumerate(OUTPUTS):
            base = self.baseline[name] = median(q['y'][i] for q in train)
            for path,group in partition(train,i):
                limits = bounds(group,path)
                check = [q for q in control if applies(path,q['x']) and inside(limits,q['x'])]
                law = local_law(group,i,path)
                errors = [abs(q['y'][i]-apply_law(law,q['x'])) for q in check]
                naive = [abs(q['y'][i]-base) for q in check]
                # Предел фиксирован до проверки на отложенных объектах.
                residuals = sorted(abs(q['y'][i]-apply_law(law,q['x'])) for q in group)
                tol = max(RESOLUTION[i], residuals[int(.8*len(group))]+4*ERROR[i])
                qualified = (len(check)>=3 and mean(errors)<.85*mean(naive)
                             and sum(e<=tol for e in errors)>=.67*len(errors))
                # Для отдельного тела плохая проверка имеет право вето, даже
                # когда в архиве преобладают удачные опыты другого захвата.
                blocked = []
                per_body = {}
                if not legacy:
                    # Одну форму считаем раз для каждого тела. Если у формы
                    # были и попадание, и промах, не скрываем худший результат.
                    for q in validation:
                        if applies(path,q['x']) and inside(limits,q['x']):
                            bucket=per_body.setdefault(q['body'],{})
                            err=abs(q['y'][i]-apply_law(law,q['x']))
                            bucket[q['key']]=max(bucket.get(q['key'],0.),err)
                for body in (self.bodies if legacy else sorted(per_body)):
                    local = ([e for q,e in zip(check,errors) if q['body']==body] if legacy
                             else list(per_body[body].values()))
                    if len(local)>=3 and sum(e<=tol for e in local)<.67*len(local):
                        blocked.append(body)
                self.rules.append(dict(blocked=blocked,id=digest((name,path,law))[:12],outcome=name,path=path,
                    limits=limits,support=len(group),validation=len(check),
                    mae=mean(errors) if errors else None,baseline_mae=mean(naive) if naive else None,
                    status='validated' if qualified else 'candidate',
                    law=law,tolerance=tol,
                    origins=sorted({q['body'] for q in group})))

    def predict(self,x,key,body=None):
        if key in self.seen and key not in self.keys:
            return [dict(outcome=name,status='conflicting_history') for name in OUTPUTS]
        if key in self.keys and body is not None and body not in self.seen[key]:
            # Повтор той же формы на новом теле. Удаляем все её результаты
            # и из обучения, и из контрольной выборки до построения прогноза.
            corpus=self.samples if self.legacy else self.raw
            other=Concepts((q for q in corpus if q['key']!=key),legacy=self.legacy)
            return [dict(p,excluded_geometry=True) for p in other.predict(x,key,body)]
        result = []
        for name in OUTPUTS:
            p = dict(outcome=name,status='insufficient')
            if key in self.keys:
                p['status']='known_geometry'
            else:
                for rule in self.rules:
                    if rule['outcome']!=name or not applies(rule['path'],x):
                        continue
                    p['rule']=rule['id']
                    if not inside(rule['limits'],x):
                        p['status']='outside'
                    elif body in rule['blocked']:
                        p['status']='unreliable_body'
                    elif rule['status']=='validated':
                        p.update(status='hypothesis',estimate=apply_law(rule['law'],x),
                                 tolerance=rule['tolerance'],origins=rule['origins'],
                                 support=rule['support'],validation=rule['validation'])
                    break
            result.append(p)
        return result

    def summary(self):
        return dict(**self.counts,bodies=self.bodies,rules=self.rules)
