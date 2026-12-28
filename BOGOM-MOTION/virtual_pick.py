# SPDX-License-Identifier: AGPL-3.0-only
"""План переноса на виртуальном декартовом портале. Единицы СИ."""
from math import isfinite
from body_skills import Body, Evidence, assess

def waypoints(body,center,destination,width,*,compression=0.):
    if type(body) is not Body or body.mode!='virtual':
        raise ValueError('virtual task only')
    if len(center)!=3 or len(destination)!=2 or not all(isfinite(x) for x in (*center,*destination,width)):
        raise ValueError('geometry')
    x,y,z=center
    a,b=destination
    if not (.01<width<.105 and .01<z<.075):raise ValueError('not graspable')
    opened=min(.12,width+.018)
    if type(compression) not in (int,float) or not 0<=compression<width:
        raise ValueError('invalid compression')
    closed=width-compression
    clear=.16
    return [('approach',(x,y,clear,opened)),('descend',(x,y,z,opened)),
            ('close',(x,y,z,closed)),('lift',(x,y,clear,closed)),
            ('transfer',(a,b,clear,closed)),('lower',(a,b,z,closed)),
            ('release',(a,b,z,opened)),('clear',(a,b,clear,opened))]

class PickEvidence:
    def __init__(self,body):
        if type(body) is not Body or body.mode!='virtual':raise ValueError('wrong body')
        self.body=body
        self.effects={}
        self.events=[]
        self.index=0

    def observe(self,body,phase,actual,expected,contact):
        sequence=('approach','descend','close','lift','transfer','lower','release','clear')
        if self.body is not body or self.index>=len(sequence) or phase!=sequence[self.index]:
            raise ValueError('unexpected motion')
        if len(actual)!=4 or len(expected)!=4 or any(not isfinite(a) or not isfinite(b) or abs(a-b)>.005 for a,b in zip(actual,expected)):
            raise ValueError('pose not reached')
        if contact is not (phase in ('close','lift','transfer','lower')):raise ValueError('contact mismatch')
        if phase=='approach':self.effects.update(open=True,reach_x=True,reach_y=True)
        if phase=='descend':self.effects.update(reach=True)
        if phase=='close':self.effects.update(close=True,contact=True)
        if phase=='transfer':self.effects.update(hold=True)
        if phase=='release':self.effects.update(release=True)
        self.index+=1
        self.events.append(phase)

    def verify(self,body,position,goal):
        if self.body is not body or self.index!=8 or len(position)!=3 or len(goal)!=2:
            raise ValueError('incomplete pick')
        if not all(isfinite(x) for x in (*position,*goal)) or any(abs(x-y)>.025 for x,y in zip(position,goal)) or not 0<position[2]<.075:
            raise ValueError('object not observed at destination')
        return assess(body,Evidence(body,self.effects))


def intersects(start,finish,half,obstacle,pad=.005):
    """Пересечение отрезка с расширенным прямоугольным объёмом, включая границу."""
    center,size=obstacle
    for items in (start,finish,half,center,size):
        if len(items)!=3 or not all(type(x) in (float,int) and isfinite(x) for x in items):
            raise ValueError('bad geometry')
    if min(*half,*size)<=0 or not isfinite(pad) or pad<0:
        raise ValueError('bad extents')
    first,last=0.,1.
    for a,b,r,c,w in zip(start,finish,half,center,size):
        distance=r+w/2+pad
        if a==b:
            if abs(a-c)>distance:
                return False
            continue
        x=(c-distance-a)/(b-a)
        y=(c+distance-a)/(b-a)
        first,last=max(first,min(x,y)),min(last,max(x,y))
        if first>last:
            return False
    return True


def clear_route(body,start,item,goal,obstacles,compression):
    """Проверяем путь захвата и груза до публикации первой команды стенда."""
    width=item.size_m[0]
    base=waypoints(body,item.center_m,goal,width,compression=compression)
    # Габарит виртуального захвата включает толщину пальцев при открытии.
    fingers=(base[0][1][3]/2+.006,.012,.007)
    loaded=tuple(max(a,b/2) for a,b in zip(fingers,item.size_m))
    obstacles=tuple(obstacles)
    for height in (.16,.18,.20):
        segments=[]
        origin=start[:3]
        for phase,point in base:
            if phase in ('approach','lift','transfer','clear'):
                point=(*point[:2],height,point[3])
            half=loaded if phase in ('lift','transfer','lower') else fingers
            if any(intersects(origin,point[:3],half,o) for o in obstacles):
                break
            segments.append((phase,point))
            origin=point[:3]
        else:
            return segments,height
    raise ValueError('predicted collision')
