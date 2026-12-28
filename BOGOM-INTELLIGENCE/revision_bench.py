# SPDX-License-Identifier: AGPL-3.0-only
"""Раздельные пути наблюдения привода, взаимодействия и измерителя на виртуальных копиях."""
from fresh_bench import Scene
from freshness import marker,period
from knowledge_revision import METHODS,tag
from plan_evidence import digest
from probe_bench import capture
from probe_search import control
from probe_session import profile
from sensor_trust import ticket
from transfer_bench import calibrator,examples,jobs,objective
from transfer_library import active,scope


def pairs(method,values):
    if method=='relative':
        return [[.25,x+.25] for x in values]
    if method=='opposite':
        return [[x,-x] for x in values]
    return [[(1+x)**2,(1-x)**2] for x in values]


class Lab(Scene):
    """На стенде можно заменить вход одного звена, оставив остальные неизменными."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.reference={k:v[:] for k,v in self.values.items()}

    def interact(self,k,position):
        return position

    def display(self,k,result):
        return result

    def stamp(self):
        return dict(self.clock,marks={k:marker(self.interact(k,v)) for k,v in self.values.items()})

    def token(self,k):
        return ticket(self.version,self.frozen['binding'],k,self.context,period(self.frozen))

    def read(self,k,request):
        values=self.display(k,self.interact(k,self.values[k]))
        return capture(self.body,self.token(k),values,self.frozen['epoch'])(request)

    def challenge(self,k,request):
        phase=request['phase']
        method=METHODS[phase]
        key=tag(self.token(k),request)
        paths={'drive':lambda:self.values[k],
               'result':lambda:self.interact(k,self.values[k]),
               'clamp':lambda:self.interact(k,self.reference[k]),
               'feed':lambda:self.display(k,self.reference[k])}
        series=[]
        for path in request['paths']:
            values=paths[path]()
            anchor=control(digest([key,path]),len(values))
            series.append(dict(path=path,pairs=pairs(method,values),check=pairs(method,anchor)))
        return dict(ticket=key,source='review-'+phase,causes=['gauge-'+phase],
                    method=method,series=series)


def advance(library,allowed=lambda:True):
    events,_=library.history()
    done={(e['version'],e['freshness']['profile']) for e in events
          if 'revision' in e and e['freshness']['session']=='background-review'}
    for idx,(task,body) in enumerate(jobs()):
        t,b=objective(task),calibrator(body)
        v=active(events,scope(t,b))
        if not v or v['mapping']['binding']!=digest(b):
            continue
        p=profile(events,v)
        if not p or (v['id'],p['id']) in done or p['probes']['epoch']!='stock-1':
            continue
        if not allowed():
            return False
        x=examples(task,body,14140250+idx,1)[0]['context']
        scene=Lab(body,v['id'],x,len(events)+1,session='background-review',subject='reference')
        event=library.before_use(t,b,x,scene,allowed=allowed)
        return 'revision' in event
    return False
