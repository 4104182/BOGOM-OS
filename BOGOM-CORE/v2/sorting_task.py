# SPDX-License-Identifier: AGPL-3.0-only
"""Ограниченный словарь целей виртуального стенда. Разбор не выполняет действие."""
import re

NAMES={'яблоко':'apple','яблоки':'apple','яблока':'apple','груша':'pear','грушу':'pear','груши':'pear'}
DEST={'левую':'left','слева':'left','влево':'left','правую':'right','справа':'right','вправо':'right'}

def sorting_plan(text):
    if type(text) is not str or len(text)>240:raise ValueError("invalid request")
    s=' '.join(text.lower().replace('ё','е').strip(' .!').split())
    m=re.fullmatch(r'(?:положи|разложи|переложи|отсортируй) (.+)',s)
    if not m:raise ValueError("explicit simulation task required")
    s=m[1].replace(', которая ',' ').replace(' которая ',' ')
    parts=re.split(r'(?:,? (?:а|и) |, )',s)
    if len(parts)!=2:raise ValueError("two destinations required")
    result=[]
    for part in parts:
        match=re.fullmatch(r'([а-я]+) (?:в (левую|правую) коробку|(?:в коробку )?(слева|справа|влево|вправо))',part)
        if not match or match[1] not in NAMES:raise ValueError('unknown object or destination')
        result.append((NAMES[match[1]],DEST[match[2] or match[3]]))
    if any(len(set(col))!=2 for col in zip(*result)):raise ValueError("ambiguous goal")
    return tuple(result)
