# SPDX-License-Identifier: AGPL-3.0-only
"""Память двух подтверждённых сборок. Сравнение по вершинам отображаемой сетки."""
import json
import re
from functools import lru_cache

import text3d


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")

AXES = (('шире', 'уже'), ('выше', 'ниже'), ('глубже', 'тоньше'))
NOUNS = ('ширина', 'высота', 'глубина')
CHOICE = {word:(axis,sign) for axis,pair in enumerate(AXES) for word,sign in zip(pair,(1,-1))}
WORDS = '|'.join(CHOICE)
COMPARE = re.compile(r'(?:(?:а )?(?:кто|что|какое|какой|какая|какая форма|какая модель|какой предмет)(?: из (?:них|этих двух))? |а )(' + WORDS + ')')
SELECT = re.compile(r'(?:(?:а )?теперь )?(покажи|стань|превратись в) (?:мне )?(?:тот |ту |то |тем |той )?(?:котор[а-я]+ |что )?((?:перв|втор|предыдущ)(?:ый|ий|ой|ую|ее|ое|ей|ым|им|ого)|' + WORDS + r')(?: форму| формой| модель| моделью| вариант| вариантом| предмет| предметом)?')

@lru_cache(maxsize=12)
def proportions(program):
    lengths,_ = text3d.dimensions(json.loads(program, parse_constant=_reject_json_constant)['parts'])
    largest = max(lengths)
    if largest <= 0:
        raise ValueError('empty shape')
    return tuple(value / largest for value in lengths)

def describe(program):
    dims = proportions(program)
    order = sorted(range(3),key=dims.__getitem__)
    low,_,high = order
    if dims[low] > .89:
        shape = 'Габариты почти одинаковы по всем трём осям.'
    elif dims[order[1]] < .68:
        shape = ('Форма вытянута в ширину.', 'Форма вытянута вверх.', 'Форма вытянута в глубину.')[high]
    elif dims[low] < .35:
        shape = 'Форма плоская, самая малая величина — ' + NOUNS[low] + '.'
    else:
        shape = 'Самая большая величина — ' + NOUNS[high] + '.'
    ratio = ' × '.join(str(round(x*100)) for x in dims)
    return f'{shape} Ширина, высота и глубина модели в условных единицах — {ratio}.'

def remember(d, title, program):
    if not title or not program:
        return
    recent = getattr(d,'confirmed_shapes',[])
    # Уточнение одной модели обновляет её размеры. Пара остаётся доступной.
    d.confirmed_shapes = [x for x in recent if x[0]!=title][-1:] + [(title,program)]

def compare(pair, word):
    if len(pair)!=2:
        return None, 'Покажи мне две формы по очереди, чтобы я мог сопоставить их пропорции.'
    axis,sign = CHOICE[word]
    values = [proportions(program)[axis] for _,program in pair]
    delta = (values[0]-values[1])*sign
    if abs(delta)<.02:
        return None, 'У обеих моделей почти одинаковая ' + NOUNS[axis] + ' при одинаковом масштабе.'
    index = int(delta<0)
    winner,other = pair[index][0],pair[1-index][0]
    return index,(f'При одинаковом масштабе {word} модель «{winner}». '
        f'Если принять самую длинную сторону каждой модели за 100, то {NOUNS[axis]} '
        f'у неё {round(values[index]*100)}, а у модели «{other}» — {round(values[1-index]*100)}. '
        'Реальные размеры мне неизвестны.')

def query(d, text):
    pair = getattr(d,'confirmed_shapes',[])
    if text in ('какие размеры','какие у нее размеры','какие у него размеры','какие размеры у модели',
                'какие пропорции','какие у нее пропорции','какие у него пропорции','опиши пропорции'):
        if d.program:
            return describe(d.program)
        return 'Сначала покажи трёхмерную модель.'
    if text in ('а в сантиметрах','а в метрах','сколько это в сантиметрах','какие реальные размеры'):
        return 'У сетки нет физического масштаба. Для пересчёта нужна хотя бы одна известная длина.'
    if match:=COMPARE.fullmatch(text):
        return compare(pair,match[1])[1]
    if text in ('что мы сравнивали','что ты показывал','какие были последние две формы'):
        if not pair:
            return 'В этом разговоре пока нет подтверждённых объёмных моделей.'
        return 'Последние модели в порядке показа — ' + ' и '.join('«'+x[0]+'»' for x in pair) + '.'

def select(d,text):
    match = SELECT.fullmatch(text)
    if not match:
        return None
    pair = getattr(d,'confirmed_shapes',[])
    word = match[2]
    if len(pair)!=2:
        return 'Я пока не могу выбрать из двух форм. Сначала покажи обе по очереди.'
    if word in CHOICE:
        index,answer = compare(pair,word)
        if index is None:
            return answer
    else:
        index = int(word.startswith('втор'))
    return pair[index]
