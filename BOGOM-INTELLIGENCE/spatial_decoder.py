# SPDX-License-Identifier: AGPL-3.0-only
"""Декодирование кода формы в непрерывное 3D-поле. Веса передаёт локальный пакет."""
import base64
import errno
import functools
import json
import math
import os
import re
import stat
import struct
import zlib
from pathlib import Path


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")

try:
    from math import sumprod
except ImportError:
    def sumprod(a, b):
        return sum(x*y for x,y in zip(a,b))

def matrix(text, rows, columns):
    size = 4*rows*columns
    if type(text) is not str or len(text) > size * 2 + 64:
        raise ValueError("matrix size")
    dec = zlib.decompressobj()
    raw = dec.decompress(base64.b64decode(text, validate=True), size+1)
    if len(raw) != size or dec.unused_data or not dec.eof:
        raise ValueError("invalid matrix")
    result = tuple(struct.iter_unpack(f"<{columns}f", raw))
    if not all(math.isfinite(x) and abs(x)<1.e4 for row in result for x in row):
        raise ValueError("nonfinite weight")
    return result

def token_name(name):
    if not isinstance(name,str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,47}(?:~[1-9][0-9]?)?",name):
        raise ValueError("shape token")
    key,_,suffix = name.partition("~")
    return key,int(suffix or "1")

class Decoder:
    def __init__(self, path):
        try:
            fd = os.open(
                Path(path),
                os.O_RDONLY
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_NONBLOCK", 0)
                | getattr(os, "O_CLOEXEC", 0),
            )
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise ValueError("invalid model file") from exc
            raise
        try:
            stream = os.fdopen(fd, "rb")
        except BaseException:
            os.close(fd)
            raise
        with stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError("invalid model file")
            raw = stream.read(8_000_001)
        if len(raw)>8_000_000:
            raise ValueError("model size")
        m = json.loads(raw, parse_constant=_reject_json_constant)
        if m["format"] != "bogom-sdf-1":
            raise ValueError("format")
        f,h,l = m["frequencies"],m["hidden"],m["latent"]
        if any(type(x) is not int for x in (f,h,l)) or not (2<=f<=20 and 1<=h<=96 and 1<=l<=48):
            raise ValueError("model dimensions")
        self.f = f
        self.layer = tuple(zip(*matrix(m["projection"],l+1,h)))
        self.output = tuple(zip(*matrix(m["readout"],h+1,f**3)))
        self.catalog = m["concepts"]
        if not 1<=len(self.catalog)<=4096:
            raise ValueError("concepts")
        for key,entry in self.catalog.items():
            if token_name(key)[0]!=key or type(entry["support"]) is not int or entry["support"]<1:
                raise ValueError("entry")
            if not 1<=len(entry["codes"])<=99:
                raise ValueError("examples")
            for code in entry["codes"]:
                if len(code)!=l or not all(type(v) in (float,int) and abs(v)<=1 for v in code):
                    raise ValueError("latent code")

    def code(self, token):
        key,k = token_name(token)
        if key not in self.catalog or k>len(self.catalog[key]["codes"]):
            raise ValueError("unknown 3D concept")
        return tuple(self.catalog[key]["codes"][k-1])

    def features(self, token):
        z = self.code(token)+(1.,)
        return tuple(math.tanh(sumprod(row,z)) for row in self.layer)

    def spectrum(self, first, second=None, percent=0):
        h = self.features(first)
        if type(percent) is not int or not 0<=percent<=100 or (second is None and percent):
            raise ValueError("blend ratio")
        if second is not None:
            v = self.features(second)
            h = tuple((x*(100-percent)+y*percent)/100 for x,y in zip(h,v))
        h += (1.,)
        return [sumprod(row,h) for row in self.output]

    def distance(self, first, second=None, percent=0, size=36):
        if type(size) is not int or not self.f<=size<=64:
            raise ValueError("resolution")
        values = self.spectrum(first,second,percent)
        basis = [[1.] + [math.sqrt(2)*math.cos(math.pi*(i+.5)*j/size)
                         for j in range(1,self.f)] for i in range(size)]
        # Декодируем последнюю ось и переставляем её вперёд. После трёх
        # проходов порядок осей снова XYZ. Ни одна проекция не выделена.
        for _ in range(3):
            rows = [values[i:i+self.f] for i in range(0,len(values),self.f)]
            values = [sumprod(b,row) for b in basis for row in rows]
        return values

    @functools.lru_cache(maxsize=10)
    def mesh(self, first, second=None, percent=0):
        return surface(self.distance(first,second,percent),36)

def surface(values,n):
    """Вершина ячейки усредняет пересечения 3D-рёбер с нулём поля."""
    if type(n) is not int or not 2<=n<=64 or len(values)!=n**3 or not all(map(math.isfinite,values)):
        raise ValueError("invalid lattice")
    increments = (n*n,n,1)
    accum = {}
    quads = []
    for index,value in enumerate(values):
        x,r = divmod(index,n*n)
        y,z = divmod(r,n)
        p = x,y,z
        if value<0 and (0 in p or n-1 in p):
            raise ValueError("surface outside lattice")
        for axis,step in enumerate(increments):
            if p[axis]==n-1:
                continue
            other = values[index+step]
            if (value<0)==(other<0):
                continue
            xyz = list(p)
            xyz[axis] += _ratio(value,other)
            b,c = increments[(axis+1)%3],increments[(axis+2)%3]
            face = (index-b-c,index-c,index,index-b)
            quads.append(face if value<0 else face[::-1])
            for i in face:
                row = accum.setdefault(i,[0.,0.,0.,0])
                for j in range(3):
                    row[j]+=xyz[j]
                row[3]+=1
    if not quads:
        raise ValueError("empty surface")
    # Ячейка с несколькими контурами и грань с четырьмя пересечениями
    # не могут делить одну вершину или одно ребро. Не меняем само поле.
    if not _simple_links(quads):
        return _stitch(values,n,accum)
    numbers = {v:i for i,v in enumerate(accum)}
    vertices = [tuple((a/count+.5)*2/n-1 for a in (x,y,z))
                for x,y,z,count in accum.values()]
    triangles = []
    for face in quads:
        a,b,c,d = (numbers[q] for q in face)
        triangles.extend(((a,b,c),(a,c,d)))
    return vertices,triangles

def _ratio(a,b):
    # Нулевой узел считаем внешним. Разводим близкие к нему пересечения.
    scale=max(abs(a),abs(b))
    q=abs(a)/scale
    return min(.99999,max(.00001,q/(q+abs(b)/scale)))

def _simple_links(quads):
    """У замкнутой поверхности вокруг каждой вершины ровно одно кольцо."""
    rings={}
    for face in quads:
        for i,k in enumerate(face):
            ring=rings.setdefault(k,{})
            if face[i-1] in ring:
                return False
            ring[face[i-1]]=face[(i+1)%4]
    for ring in rings.values():
        start=key=next(iter(ring))
        while key in ring:
            key=ring.pop(key)
        if key!=start or ring:
            return False
    return True

def _stitch(values,n,cells):
    """Соседние ячейки используют одно решение на общей грани, с противоположным обходом."""
    steps=(n*n,n,1)
    vertices=[]
    triangles=[]
    crossings={}
    links={i:{} for i in cells}
    def point(a,b):
        if a>b:
            a,b=b,a
        edge=(a,b)
        k=crossings.get(edge)
        if k is None:
            xyz=[a//(n*n),a//n%n,a%n]
            xyz[steps.index(b-a)]+=_ratio(values[a],values[b])
            k=crossings[edge]=len(vertices)
            vertices.append(tuple((q+.5)*2/n-1 for q in xyz))
        return k
    for i,here in links.items():
        for axis,w in enumerate(steps):
            other=links.get(i-w)
            if other is None:
                continue
            u,v=steps[(axis+1)%3],steps[(axis+2)%3]
            c=i,i+u,i+u+v,i+v
            signs=tuple(values[k]<0 for k in c)
            cuts=[k for k in range(4) if signs[k]!=signs[(k+1)%4]]
            if not cuts:
                continue
            if len(cuts)==4:
                # Билинейный интерполянт в седле определяет, какая диагональ связна.
                scale=max(abs(values[k]) for k in c)
                a,b,d,e=(values[k]/scale for k in c)
                positive=a*d>b*e or (a*d==b*e and not signs[0])
                pairs=((0,1),(2,3)) if positive else ((3,0),(1,2))
            else:
                pairs=(cuts,)
            for j,k in pairs:
                a=point(c[j],c[(j+1)%4])
                b=point(c[k],c[(k+1)%4])
                if not signs[j]:
                    a,b=b,a
                here[a]=b
                other[b]=a
    for ring in links.values():
        while ring:
            start=key=next(iter(ring))
            cycle=[]
            while key in ring:
                cycle.append(key)
                key=ring.pop(key)
            if key!=start or len(cycle)<3:
                raise ValueError('open contour')
            if len(cycle)==3:
                triangles.append(tuple(cycle))
            else:
                center=len(vertices)
                vertices.append(tuple(sum(vertices[i][j] for i in cycle)/len(cycle) for j in range(3)))
                triangles.extend((cycle[k-1],v,center) for k,v in enumerate(cycle))
    return vertices,triangles
