# SPDX-License-Identifier: AGPL-3.0-only
"""Копии виртуального события. Ядро видит только скалярные отклики и паспорт калибровки."""
from math import fsum

from plan_evidence import digest
from probe_search import control,scales,words
from probe_session import profile
from sensor_trust import ticket
from transfer_library import active,scope
from transfer_bench import BODIES,calibrator,examples,jobs,mechanics,objective,trace

KEYS=['a','b','c']
CHANNELS=('plate','loop','beam')


def signal(body,device,word,values):
    """Два отсчёта суммарной энергии на копиях с противоположными смещениями."""
    sensor=CHANNELS.index(device)
    code=BODIES.index(body)
    buttons=KEYS[code:]+KEYS[:code]
    if sensor==1:
        buttons=buttons[::-1]
    d=[0.]*4
    for op in word:
        action=buttons.index(op)
        if action==0:
            d[(code+sensor)%4]+=.5
        elif action==1:
            d=[d[1],-d[0],d[3],-d[2]]
        else:
            d=d[2:]+d[:2]
    if sensor==1:
        d=[(d[0]+d[1])*.5,(d[0]-d[1])*.5,(d[2]+d[3])*.5,(d[2]-d[3])*.5]
    if sensor==2:
        d=[d[0]+.25*d[2],d[1],d[2],d[3]-.25*d[1]]
    gain=.65+.22*sensor+.07*code
    return [1.3+sensor+gain*fsum((x+sign*h)**2 for x,h in zip(values,d)) for sign in (1,-1)]


def archive(body,epoch='stock-1',depth=3):
    devices=[]
    for i,k in enumerate(CHANNELS):
        data=[[signal(body,k,word,x) for x in scales(4)] for word in words(KEYS,depth)]
        devices.append(dict(source=k,causes=['frame-'+k],origin='snapshot',buttons=KEYS[:],
                            depth=depth,cost=1 if i<2 else 2,error=1.e-7,data=data))
    return dict(binding=digest(calibrator(body)),epoch=epoch,fields=['dx','dy'],devices=devices)


def capture(body,token,values,epoch='stock-1'):
    """Значение и привязка заморожены до выбора пробы. Нет доступа к журналу прогнозов."""
    point=tuple(values)
    stamp=digest(calibrator(body))
    reference=control(token,len(point))
    def read(request):
        k=request['source']
        series=[dict(word=w,pair=signal(body,k,w,point),check=signal(body,k,w,reference),
                     ticket=token) for w in request['words']]
        return dict(ticket=token,epoch=epoch,binding=stamp,source=k,series=series)
    return read


def frame(body,version,choice,context,sample,effect):
    token=ticket(version,digest(calibrator(body)),choice,context,sample)
    x,y=effect
    return capture(body,token,[.4*x,.6*y,x,y])


def advance(library,allowed=lambda:True):
    """Один шаг в фоне. Повторно используем измерители только при той же калибровке."""
    events,_=library.history()
    checked={(e['version'],e['profile']) for e in events
             if 'probe' in e and e['sample'].startswith('background-probe-')}
    for i,(task,body) in enumerate(jobs()):
        t,b=objective(task),calibrator(body)
        v=active(events,scope(t,b))
        if not v or v['mapping']['binding']!=digest(b):
            continue
        record=profile(events,v)
        if not allowed():
            return False
        if not record:
            return bool(library.learn_probes(v['id'],archive(body),allowed))
        if (v['id'],record['id']) in checked:
            continue
        row=examples(task,body,11081020+i,1)[0]
        x=row['context']
        p=library.forecast(t,b,x)
        if p['choice'] is None:
            continue
        effect=mechanics(body)[p['choice']]
        sample='background-probe-'+str(record['id'])
        snap=frame(body,v['id'],p['choice'],x,sample,effect)
        # Нет обычных контрольных каналов. Знание правильного ответа стенд не передаёт.
        return bool(library.investigate(v['id'],x,p['choice'],trace(effect),sample,[],None,
                                        snapshot=snap,budget=0,extra=192,allowed=allowed))
    return False
