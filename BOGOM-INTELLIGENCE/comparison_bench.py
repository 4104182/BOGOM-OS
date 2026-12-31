# SPDX-License-Identifier: AGPL-3.0-only
"""Анонимные предметы. Фиксируем весь прогноз до первого контрольного контакта."""
from math import isfinite

from contact_transfer import geometry_key
from execution_trace import Observation, instance_id, window
from inquiry_fixture import ContactCell
from plan_evidence import digest
from reasoning_bench import UNITS, independent, measure
from reasoning_search import infer
from skill_exam import shortlist
from terminal_fixture import plate_tag, instruments

# Это паспорт изолированной ячейки. Общие источники отмечает сторона стенда.
# Совпадение чисел или разные имена не доказывают независимость приборов.
CHANNELS={'cameraA':('opticsA',), 'cameraB':('opticsB',),
          'gaugeA':('loadA',), 'gaugeB':('loadB',)}


def subject(cell, seed):
    axes=zip(*cell.points)
    size=[round(1000*(max(x)-min(x)),6) for x in axes]
    key=digest([seed,cell.points])
    return dict(id=key,geometry=digest(geometry_key(cell.station)),
                instance=instance_id(key,cell.material),size_mm=size,plate=plate_tag(cell))


class Bench:
    """Измерения одного и того же экземпляра на копиях с восстановленным состоянием."""
    def __init__(self, factory=ContactCell, channels=None, *, plates=None, probe_budget=256):
        self.factory=factory
        self.plates=instruments() if plates is None else plates
        self.probe_budget=probe_budget
        self.channels=dict(CHANNELS if channels is None else channels)

    def preview(self, books, methods, order, program, seed, count, enabled):
        objects=[]
        projections={}
        signals=[]
        cost=0
        for b in order:
            projections[b]=[]
            for i in range(count):
                if not enabled():
                    raise InterruptedError('paused')
                key=seed+i
                cell=self.factory(b,key,'forecast'+str(key))
                obj=subject(cell,key)
                if geometry_key(cell.station) in books[b].keys:
                    raise ValueError('training sample')
                if b==order[0]:
                    objects.append(obj)
                elif obj!=objects[i]:
                    raise ValueError('different subject')
                cache={}
                def read(word):
                    if word not in cache:
                        cache[word]=cell.pulse(word)
                    return cache[word]
                result=infer(methods[b],read,32)
                if result['status']!='forecast':
                    raise ValueError('incomplete forecast')
                if b==order[0] and program:
                    signals.append({w:read(w) for w in program['rule']['words']})
                cost+=sum(map(len,cache))
                projections[b].append(dict(object=obj['id'],signals=cache,values=result['values']))
        if len({o['geometry'] for o in objects})!=count:
            raise ValueError('ambiguous binding')
        return dict(objects=objects,models=projections,order=list(order),cost=cost,
                    shortlist=shortlist(program,signals) if program else None)

    def control(self, book, seed, index, forecast):
        # Идентификатор берётся с места измерения, а не из ожидаемой строки.
        captured=[]
        def instrument(body,key,session):
            actual=self.factory(body,key,session)
            obj=subject(actual,key)
            trace=Observation(actual,key,session,body,index,obj)
            if isinstance(actual,ContactCell):
                actual.observation=trace
            captured.append((obj,trace))
            return trace
        record=measure(book,seed,index,instrument,session=window(seed,index,forecast))
        obj,trace=captured[0]
        record.update(subject=obj,forecast=forecast,body=book.body,archive=book.key,channel=index)
        record['execution']=trace.finish(record)
        return record

    def check(self, book, obj, pair, forecast):
        roots=[]
        for channel,r in enumerate(pair):
            if (r['subject']!=obj or r['id']!=obj['geometry'] or r['body']!=book.body
                    or r['forecast']!=forecast or r['archive']!=book.key or r['channel']!=channel):
                return 'binding'
            origins=set()
            if not isinstance(r.get('sources'),list) or not all(type(s) is str for s in r['sources']):
                return 'unknown_source'
            for src in r['sources']:
                declared=self.channels.get(src)
                if not isinstance(declared,(tuple,list)) or not declared or not all(type(v) is str and v for v in declared):
                    return 'unknown_source'
                origins.update(declared)
            roots.append(origins)
            if set(r['values'])!=set(UNITS) or not all(type(x) in (float,int) and isfinite(x) for x in r['values'].values()):
                return 'invalid_measurement'
        if len(roots)!=2 or not all(roots) or roots[0]&roots[1]:
            return 'common_source'
        for packet, expected in zip(pair, (('cameraA','gaugeA'), ('cameraB','gaugeB'))):
            if len(packet['sources'])!=2 or set(packet['sources'])!=set(expected):
                return 'unknown_source'
        # В этой модели оба прибора имеют собственный непрерывный шум.
        # Полное совпадение четырёх чисел требует другой проверки.
        if pair[0]['values']==pair[1]['values']:
            return 'possible_copy'
        if not independent(*pair):
            return 'disagreement'
        return None

    def verify(self, books, forecast, snapshot, seed, enabled):
        facts={}
        spent=0
        for body in snapshot['order']:
            book=books[body]
            facts[body]=[]
            for i,obj in enumerate(snapshot['objects']):
                if not enabled():
                    raise InterruptedError('paused')
                pair=[self.control(book,seed+i,j,forecast) for j in (0,1)]
                spent+=32
                reason=self.check(book,obj,pair,forecast)
                facts[body].append(pair)
                if reason:
                    # Сохраняем ход остановленной попытки, включая неудачный замер.
                    # Нечисловые отсчёты обозначаем явно для строгого JSON.
                    if reason=='invalid_measurement':
                        for record in pair:
                            for field,v in record['values'].items():
                                if type(v) is float and not isfinite(v):
                                    record['values'][field]=str(v)
                    return facts,spent,reason
        return facts,spent,None
