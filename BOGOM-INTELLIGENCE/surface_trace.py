# SPDX-License-Identifier: AGPL-3.0-only
"""След на поверхности виртуального образца. Свидетельство нагрузки, не перемещения."""
from functools import lru_cache
from itertools import combinations
from random import Random

from causal_study import LEVELS
from execution_trace import TICKS, window
from plan_evidence import digest

VERSION = 'relative-film/1'
EDGES = tuple(combinations(range(4),2))


def response(word,edge):
    a,b=edge
    return ((word>>a)^(word>>b))&1


@lru_cache(maxsize=256)
def candidates(bits):
    # Три пороговые отметки и отдельная нулевая полоса. До одной ошибки
    # в сравнении пары. Любые два слова различаются минимум в трёх парах.
    return tuple(word for word in range(8)
                 if sum(response(word,p)!=bit for p,bit in zip(EDGES,bits))<=1)


def imprint(values,rng):
    # Измеряем относительную высоту. Передаточный коэффициент, знак
    # и смещение могут различаться между дорожками.
    return emboss([v>(a+b)/2 for v,(a,b) in zip(values,LEVELS)],rng)


def emboss(flags,rng):
    slots=[*flags,False]
    tape=[]
    bits=()
    for i,j in EDGES:
        raised=(int(slots[i])+int(slots[j])==1)
        base=rng.randint(-120,120)
        contrast=rng.choice((-1,1))*rng.randint(9,24)
        ref=base+rng.randint(-2,2)
        mark=base+contrast*raised+rng.randint(-2,2)
        tape.append([ref,mark])
        bits+=(abs(ref-mark)>4,)
        if len(candidates(bits))==1:
            break
    return tape


def mount(device, slot, key, tag):
    """Отдельная дорожка на конкретном экземпляре, до показаний основных приборов."""
    rng=Random('surface/'+key)
    film=slot['film']=dict(key=key,tag=tag,attached=True,rows=[])
    station=device.cell.station
    insert=device.insert
    def write(cell,material,normal,shear,light):
        if cell is not device.cell:
            return
        if (cell.station!=station or material is not cell.mounted or device.insert is not insert
                or cell.seq!=len(film['rows'])+1):
            film['attached']=False
            return
        film['rows'].append(imprint((normal,shear,light),rng))
    return write


def decode(row):
    if type(row) is not list or not 1<=len(row)<=len(EDGES):
        return None
    bits=()
    for pair in row:
        if (type(pair) is not list or len(pair)!=2
                or any(type(x) is not int or abs(x)>146 for x in pair)):
            return None
        bits+=(abs(pair[0]-pair[1])>4,)
    possible=candidates(bits)
    return possible[0] if len(possible)==1 else None


def inspect(event, key, record):
    body,index,channel=key
    session=window(event['seed']+index,channel,event['forecast'])
    address=digest([body,session,channel])
    film=event['endpoints'].get(address,{}).get('film')
    profile=event['probe_profile']
    if (profile['surface']!=VERSION or 'surfaceFilm' in profile['excluded']
            or type(film) is not dict or film.get('attached') is not True
            or film.get('key')!=address or type(film.get('rows')) is not list
            or len(film['rows'])!=TICKS):
        return 'missing', [], 0
    if film.get('tag')!=record['subject']['plate']:
        return 'contradicted', list(range(1,TICKS+1)), 0
    values=[decode(row) for row in film['rows']]
    spent=sum(len(row) for row in film['rows'] if type(row) is list)
    wrong=[tick for (tick,wanted),value in zip(record['execution']['requested'],values)
           if value is not None and wanted!=value]
    if wrong:
        return 'contradicted',wrong,spent
    return ('missing' if None in values else 'confirmed'),[],spent
