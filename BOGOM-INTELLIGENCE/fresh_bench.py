# SPDX-License-Identifier: AGPL-3.0-only
"""Модель отдельного тактового счётчика и грубой шкалы на виртуальном механизме."""
from freshness import marker,period
from plan_evidence import digest
from probe_bench import capture
from probe_session import profile
from sensor_trust import ticket
from transfer_bench import calibrator,examples,jobs,mechanics,objective
from transfer_library import active,scope


class Scene:
    """Снимок устройства формируется отдельно от расчёта достоверности ядром."""
    def __init__(self,body,version,context,tick,*,session='desk',generation=1,subject='fixture',
                 rate=.00001,limit=8,epoch='stock-1'):
        self.body=body
        self.version=version
        self.context=dict(context)
        self.values={k:[.4*a,.6*b,a,b] for k,(a,b) in mechanics(body).items()}
        self.clock=dict(session=session,tick=tick,object=subject,generation=generation,
                        binding=digest(calibrator(body)),epoch=epoch,rate=rate,limit=limit)
        self.frozen=dict(self.clock)

    def stamp(self):
        return dict(self.clock,marks={k:marker(v) for k,v in self.values.items()})

    def read(self,k,request):
        token=ticket(self.version,self.frozen['binding'],k,self.context,period(self.frozen))
        return capture(self.body,token,self.values[k],self.frozen['epoch'])(request)


def advance(library,allowed=lambda:True):
    events,_=library.history()
    done={(e['version'],e['freshness']['profile']) for e in events
          if 'freshness' in e and e['freshness']['session']=='background-32'}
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
        x=examples(task,body,12100900+idx,1)[0]['context']
        scene=Scene(body,v['id'],x,len(events)+1,session='background-32')
        event=library.before_use(t,b,x,scene,allowed=allowed)
        return 'freshness' in event
    return False
