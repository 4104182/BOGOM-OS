# SPDX-License-Identifier: AGPL-3.0-only
"""Адаптация к описанию устройства. Наблюдение не открывает канал управления."""
from dataclasses import dataclass
from math import isfinite
import re
from xml.etree import ElementTree as ET

NAME=re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,62}')

@dataclass(frozen=True)
class Joint:
    name:str
    kind:str
    lower:float
    upper:float
    velocity:float
    effort:float

def describe(xml):
    if type(xml) is not str or len(xml)>131072 or '<!' in xml:
        raise ValueError('unsupported description')
    try:
        root=ET.fromstring(xml)
    except ET.ParseError as exc:
        raise ValueError('invalid URDF') from exc
    if root.tag!='robot' or not NAME.fullmatch(root.get('name','')):
        raise ValueError('invalid robot name')
    links=[n.get('name','') for n in root.findall('link')]
    if not links or len(set(links))!=len(links) or not all(NAME.fullmatch(k) for k in links):
        raise ValueError('links')
    result=[]
    seen=set()
    tree={}
    for node in root.findall('joint'):
        name=node.get('name','')
        kind=node.get('type','')
        if not NAME.fullmatch(name) or name in seen or len(seen)>=128:
            raise ValueError('joint id')
        seen.add(name)
        parent,child=node.find('parent'),node.find('child')
        if parent is None or child is None:raise ValueError('missing link')
        a,b=parent.get('link'),child.get('link')
        if a not in links or b not in links or b in tree or a==b:raise ValueError('attachment')
        tree[b]=a
        if kind=='fixed':continue
        if kind not in ('prismatic','revolute','continuous') or node.find('mimic') is not None:
            raise ValueError('unsupported joint')
        limit=node.find('limit')
        if limit is None:raise ValueError('missing limits')
        low,high,velocity,effort=(float(limit.get(x,'nan')) for x in ('lower','upper','velocity','effort'))
        if kind=='continuous':low,high=-float('inf'),float('inf')
        elif not all(map(isfinite,(low,high))) or not low<high:raise ValueError('joint range')
        if not all(isfinite(x) and x>0 for x in (velocity,effort)):raise ValueError('joint limits')
        result.append(Joint(name,kind,low,high,velocity,effort))
    if not result or len(tree)!=len(links)-1:raise ValueError('disconnected robot')
    for link in links:
        seen=set()
        while link in tree:
            if link in seen:raise ValueError('cycle')
            seen.add(link)
            link=tree[link]
    return root.get('name'),tuple(result)

@dataclass(frozen=True)
class Sample:
    stamp_ns:int
    received_ns:int
    positions:tuple
    effort:tuple

class JointObserver:
    """Один экземпляр на соединение. После потери отсчётов требуется новое подключение."""
    def __init__(self,description,session,ttl_ns=500_000_000):
        self.body_id,self.joints=describe(description)
        if type(session) is not str or not NAME.fullmatch(session):raise ValueError('session')
        if type(ttl_ns) is not int or not 1<=ttl_ns<=2_000_000_000:raise ValueError('ttl')
        self.session=session
        self.ttl=ttl_ns
        self.sample=None
        self.reason=None

    def stop(self,reason):
        self.reason=self.reason or reason
        self.sample=None
        raise ValueError(self.reason)

    def fresh(self,now):
        if self.reason or self.sample is None:self.stop('not connected')
        delta=now-self.sample.received_ns
        if type(now) is not int or delta<0 or delta>self.ttl:self.stop('feedback timeout')
        return self.sample

    def read(self,session,names,positions,effort,stamp_ns,ros_ns,now):
        if self.reason or session!=self.session:self.stop('session changed')
        if any(type(t) is not int or t<=0 for t in (stamp_ns,ros_ns,now)):self.stop('clock')
        if not 0<=ros_ns-stamp_ns<=self.ttl:self.stop('stale stamp')
        if self.sample:
            prior=self.fresh(now)
            if stamp_ns<=prior.stamp_ns or now<=prior.received_ns:self.stop('replay')
        n=len(self.joints)
        if len(names)!=n or len(positions)!=n or len(effort) not in (0,n):self.stop('incomplete sample')
        if not all(type(k) is str for k in names) or set(names)!={j.name for j in self.joints}:
            self.stop('different joints')
        if not all(type(v) in (float,int) and isfinite(v) for row in (positions,effort) for v in row):
            self.stop('nonfinite feedback')
        idx=[names.index(j.name) for j in self.joints]
        pos=tuple(positions[i] for i in idx)
        loads=tuple(effort[i] for i in idx) if effort else ()
        for i,j in enumerate(self.joints):
            if not j.lower<=pos[i]<=j.upper or (loads and abs(loads[i])>j.effort):self.stop('out of limits')
        self.sample=Sample(stamp_ns,now,pos,loads)
        return self.sample
