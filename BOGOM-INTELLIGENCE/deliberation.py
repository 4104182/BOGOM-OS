# SPDX-License-Identifier: AGPL-3.0-only
"""Проверка мысленных вариантов до шага и повтор с другой целью по прошлым измерениям."""
from dataclasses import asdict
import math

from experiment_memory import encode
from mental_trials import Bounds,deliberate,MAX_STEPS
from world_model import Reading,SCHEMA,ZERO,clear,label
from plan_evidence import initial,reassess
from world_session import Session, LIMIT
from world_influence import Hold, Monitor
from motion_review import MotionReview

SCHEMA_2='bogom.internal-world/2'


def validate(channel,scene,query):
    if (type(channel) is not dict or set(channel)!={'radius','excursion','refinable','dependencies'} or
            type(channel['dependencies']) is not list or not 1<=len(channel['dependencies'])<=8 or
            not all(label(s) for s in channel['dependencies']) or
            type(channel['refinable']) is not bool or type(channel['radius']) is not dict or
            set(channel['radius'])!={w.name for w in scene.walls} or
            type(channel['excursion']) is not list or len(channel['excursion'])!=2):
        raise ValueError('incomplete motion evidence')
    if any(type(x) not in (float,int) or not 0<=x<=20
           for x in (*channel['excursion'],*channel['radius'].values())):
        raise ValueError('invalid motion evidence')
    if query in ('scan','inspect','isolated') and any(channel['excursion']):
        raise ValueError('uncontrolled excursion')


def estimate(events,version,allow_look):
    """Используем только уже полученные измерения текущей версии модели."""
    channel=events[-1]['reading'].get('uncertainty')
    radii=tuple(sorted(channel['radius'].items())) if channel else ()
    can_refine=bool(channel and channel['refinable'] and allow_look)
    bend=[0.,0.]
    errors=[.003,.003]
    for event in events[version['tests_from']-1:]:
        if event['query']['mode'] not in ('probe','advance'):
            continue
        evidence=event['reading'].get('uncertainty')
        length=math.dist(event['query']['signal'],ZERO)
        for k,key in enumerate(('body','end')):
            # Отдельная эмпирическая оценка пикового отхода от отрезка
            # и ошибки конечной точки. Выбор запаса специфичен для стенда.
            if evidence and length>1e-6:
                bend[k]=max(bend[k],1.08*evidence['excursion'][k]/length**2)
            errors[k]=max(errors[k],1.2*event['error'][key])
    return Bounds(radii,tuple(bend),tuple(errors),can_refine)


class Deliberation(Session):
    def __init__(self,scope,history=(),*,lane=None,opening=None):
        super().__init__(scope,history)
        self.inspections=0
        self.decisions=[]
        self.reviews=[]
        self.replay_record=None
        self.monitor=None
        self.motion_review=None
        self.lane=lane
        self.opening=opening

    def run(self,sensor):
        if self.replay_record is not None and 'influence' not in self.replay_record:
            return super().run(sensor)
        self.monitor=Monitor(self.scope,sensor,self.replay_record,self.lane,self.opening)
        if self.replay_record is None or 'motion_review' in self.replay_record:
            self.motion_review=MotionReview(self.replay_record)

        def measure(q):
            event=self.events[-1]
            if self.motion_review is not None and q.mode=='advance':
                self.motion_review.before(self,q,event)
            return self.monitor.measure(q,sensor,event)
        try:
            return super().run(measure)
        except Hold:
            return self.report('stopped','unverified influence')

    def request(self,*args,**kwargs):
        reading=super().request(*args,**kwargs)
        mode=reading.query.mode
        if reading.uncertainty is None and self.scope.calibration=='isolated-curved-mm/1':
            raise ValueError('missing motion evidence')
        if reading.uncertainty is not None:
            validate(reading.uncertainty,self.scene,mode)
        if ('uncertainty' in self.events[0]['reading'])!=(reading.uncertainty is not None):
            raise ValueError('changed sensor contract')
        if self.monitor is not None:
            if mode=='advance':
                self.monitor.after(self.scene,reading)
            elif mode in ('scan','inspect'):
                self.monitor.check_scan(self.scene,reading)
        return reading

    def choose(self,remaining):
        while True:
            bounds=estimate(self.events,self.versions[-1],not self.inspections)
            choice=deliberate(self.scene,self.model,self.scope.goal,bounds,remaining)
            entry=dict(after_event=len(self.events),after_steps=len(self.steps),
                       bounds=asdict(bounds),decision=choice['decision'],version=len(self.versions))
            # Выбранный путь сохраняется вместе с прогнозом до вызова датчика.
            self.decisions.append(entry)
            if choice['decision']=='advance':
                if self.monitor is not None:
                    self.monitor.before(self.scene,choice['selected']['first'],
                                        len(self.versions),len(self.events)+1)
                return choice
            entry['comparison']=choice
            if choice['decision']!='inspect':
                return choice
            previous=self.scene
            self.inspections+=1
            prior=self.events[-1]['reading']['uncertainty']
            pending=initial(self.scope,entry,previous,bounds,self.events)
            self.reviews.append(pending)
            measurement=self.request('inspect',role='reduce_uncertainty')
            review=reassess(pending,previous,self.scene,prior,measurement.uncertainty,self.events[-1])
            self.reviews.append(review)
            if review['stop']:
                return dict(decision='stop',reason='unresolved evidence',selected=None)
            if not all(clear(b,b.center,b.center,self.scene.walls,0.)
                       for b in (self.scene.item,self.scene.hand)):
                raise ValueError('occupied after inspection')

    def report(self,state,reason=None):
        # На последнем разрешённом шаге цикл может завершиться до штатного скана.
        if (state=='reached' and self.monitor is not None and self.monitor.pending
                and len(self.events)<LIMIT):
            self.request('scan',role='confirm_destination')
        data=super().report(state,reason)
        data.update(schema=SCHEMA_2,decisions=self.decisions,reviews=self.reviews)
        if self.monitor is not None:
            impact=self.monitor.report(state,self.steps)
            data['influence']=impact
            if state=='reached' and self.steps and impact['status']!='supported':
                data.update(status='stopped',reason='unverified influence')
        if self.motion_review is not None:
            data['motion_review']=self.motion_review.report(data)
        return data


def before_choice(record,step):
    """Останавливаем восстановление ровно перед сравнением. Будущих отсчётов нет."""
    from world_memory import scope_of
    if (type(step) is not int or not 0<=step<MAX_STEPS or type(record) is not dict or
            record.get('schema') not in (SCHEMA,SCHEMA_2) or record.get('source')!='virtual'
            or record.get('command_ready') is not False):
        raise ValueError('invalid thought context')
    scope=scope_of(record)
    events=iter(record['events'])
    base=Deliberation if record['schema']==SCHEMA_2 else Session

    class Ready(Exception):
        pass

    class Replay(base):
        def choose(self,remaining):
            if len(self.steps)==step:
                raise Ready
            return super().choose(remaining)

    def read(q):
        event=next(events,None)
        if not event or encode(event['query'])!=encode(asdict(q)):
            raise ValueError('missing or altered input')
        return Reading(q,**event['reading'])

    session=Replay(scope,record['history'])
    session.replay_record=record
    try:
        session.run(read)
    except Ready:
        prefix=record['events'][:len(session.events)]
        if encode(session.events)!=encode(prefix):
            raise ValueError('changed thought evidence')
        bounds=estimate(prefix,session.versions[-1],not getattr(session,'inspections',0))
        return session,bounds
    raise ValueError('no such decision')


def reconsider(record,goal,step):
    session,bounds=before_choice(record,step)
    target=session.scope.goal if goal is None else goal
    result=deliberate(session.scene,session.model,target,bounds,MAX_STEPS-step)
    return dict(source='imagined',command_ready=False,goal=target,observations=len(session.events),
                after_steps=step,bounds=asdict(bounds),comparison=result)
