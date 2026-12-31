# SPDX-License-Identifier: AGPL-3.0-only
"""Цикл модели мира. Независимые пробы, прогноз, наблюдение, пересмотр и повторное планирование."""
from dataclasses import asdict
import math
from random import Random

from world_model import (ZERO,AXES,SCHEMA,ERROR,GOAL_TOLERANCE,STEP,Scope,Query,
                         Dynamics,observe,identify,plan,add,scale,clear,vector)

# Разные направления для оценки прошлой версии и испытания исправлений.
SCREEN=((3.,-2.,1.),(1.,3.,-2.),(-2.,1.,3.))
EXAM=((-3.2,1.3,1.2),(1.6,2.4,-2.7),(1.8,1.5,3.3))
LIMIT=180


def valid(model,rows,tolerance=ERROR):
    return all(max(model.errors(u,r.encoder,r.object_motion).values())<=tolerance
               for u,r in rows)


class Session:
    def __init__(self,scope,history=()):
        if type(scope) is not Scope:
            raise ValueError('isolated world required')
        self.scope=scope
        self.history=tuple(history)
        self.random=Random(scope.session)
        self.versions=[]
        self.changes=[]
        self.events=[]
        self.steps=[]
        self.revisions=[]
        self.scene=None
        self.model=None
        self.initial=None
        self.started=False

    def request(self,mode,u=ZERO,role='scan',choice=None):
        if len(self.events)>=LIMIT or not vector(u) or math.dist(ZERO,u)>STEP+1e-8:
            raise ValueError('study budget or signal limit')
        q=Query(self.scope.session,self.scope.body,len(self.events)+1,mode,tuple(u),
                tuple(self.random.choice((-.31,.31)) for _ in range(3)))
        row=dict(query=asdict(q),role=role)
        if self.model and mode in ('advance','probe'):
            h,p=self.model.forward(u)
            row['forecast']=dict(hand=h,item=p,version=len(self.versions)+int(role=='independent_test'))
            if mode=='advance':
                row['forecast'].update(hand_end=add(self.scene.hand.center,h),
                                       item_end=add(self.scene.item.center,p))
        if choice is not None:
            row['plan']=choice
        self.events.append(row)
        reading=self.sensor(q)
        scene=observe(reading,q,self.scope,self.scene)
        row['reading']=asdict(reading)
        del row['reading']['query']
        if reading.uncertainty is None:
            del row['reading']['uncertainty']
        if self.scene and self.scene.walls!=scene.walls:
            self.revisions.append(q.sequence)
        self.scene=scene
        if 'forecast' in row:
            row['error']=self.model.errors(u,reading.encoder,reading.object_motion)
            if mode=='advance':
                row['initial_error']=self.initial.errors(u,reading.encoder,reading.object_motion)
                self.steps.append(q.sequence)
        return reading

    def verify_controls(self):
        # Идентификация проводится у виртуальной копии с возвратом в исходную позу.
        self.request('isolated',(1.,-2.,1.5),'drive_disconnected')
        self.request('free',(-2.,1.,-1.5),'contact_disconnected')

    def test(self,signals,role):
        return [(u,self.request('probe',u,role)) for u in signals]

    def calibrate(self,reason):
        before=self.model
        self.verify_controls()
        prior=[(v['origin'],Dynamics(**v['model'])) for v in self.history]
        if before:
            prior=[(q['origin'],Dynamics(**q['model'])) for q in reversed(self.versions)]+prior
        # При первичной проверке переноса эти же три положительных хода
        # вместе с обратными годятся для полной повторной калибровки.
        # При смене режима в пути и для прежних журналов план не меняется.
        paired=(not before and bool(prior) and
                all(x.get('screen')=='paired-axes' for x in self.history))
        signals=tuple(scale(u,3.) for u in AXES) if paired else SCREEN
        selection=self.test(signals,'check_prior') if prior else []
        origin=None
        candidate=None
        for key,model in prior:
            # Составные гипотезы двух установок сверяем строже обычного
            # допуска маршрута. Точность относится к виртуальной шкале в мм.
            if valid(model,selection,.01 if key.startswith('join:') else ERROR):
                origin,candidate=key,model
                break
        if candidate is None:
            pairs=[]
            for i,unit in enumerate(AXES):
                positive=selection[i][1] if paired else self.request('probe',scale(unit,3.),'identify')
                negative=self.request('probe',scale(unit,-3.),'identify')
                pairs.append((positive,negative))
            candidate=identify(pairs)
            if not valid(candidate,[(scale(AXES[i],k),r) for i,pair in enumerate(pairs)
                                   for k,r in zip((3.,-3.),pair)]):
                raise ValueError('inconsistent directional probes')
            origin=self.scope.session+'v'+str(len(self.versions)+1)
        # Сохраняем неизменившиеся звенья даже при полной повторной оценке.
        replaced=[]
        if before is not None:
            discrepancies=[before.errors(u,r.encoder,r.object_motion) for u,r in selection]
            for part in ('body','contact'):
                if any(e[part]>ERROR for e in discrepancies):
                    replaced.append(part)
            candidate=Dynamics(candidate.arm if 'body' in replaced else before.arm,
                               candidate.contact if 'contact' in replaced else before.contact)
        self.model=candidate
        exam_start=len(self.events)
        exams=self.test(EXAM,'independent_test')
        if not valid(candidate,exams):
            self.model=before
            raise ValueError('model failed fresh tests')
        if not before:
            self.initial=candidate
        version=dict(origin=origin,model=asdict(candidate),cause=reason,
                     reused=any(key==origin for key,_ in prior),tests_from=exam_start+1,
                     tests_through=len(self.events))
        if before:
            version['replaced']=replaced
            self.changes.append(dict(after_steps=len(self.steps),reason=reason,replaced=replaced,
                    old_max_mm=max(max(before.errors(u,r.encoder,r.object_motion).values()) for u,r in exams),
                    new_max_mm=max(max(candidate.errors(u,r.encoder,r.object_motion).values()) for u,r in exams)))
        self.versions.append(version)

    def report(self,state,reason=None):
        return dict(schema=SCHEMA,source='virtual',command_ready=False,scope=asdict(self.scope),
                    status=state,reason=reason,history=list(self.history),versions=self.versions,
                    changes=self.changes,scene_updates=self.revisions,steps=self.steps,events=self.events,
                    distance_mm=math.dist(self.scene.item.center,self.scope.goal))

    def choose(self,remaining):
        # Совместимость с проверкой журналов предыдущей версии.
        return plan(self.scene,self.model,self.scope.goal)

    def run(self,sensor):
        if self.started:
            raise ValueError('single use session')
        self.started=True
        self.sensor=sensor
        self.request('scan')
        self.calibrate('initial')
        for k in range(36):
            self.request('scan')
            if math.dist(self.scene.item.center,self.scope.goal)<=GOAL_TOLERANCE:
                return self.report('reached')
            if not all(clear(b,b.center,b.center,self.scene.walls,0.) for b in (self.scene.item,self.scene.hand)):
                return self.report('stopped','occupied space')
            if k and k%4==0:
                # Обнаружение изменения оси, которая сейчас не используется в маршруте.
                audit=self.test(SCREEN,'audit')
                if not valid(self.model,audit):
                    if len(self.changes)>=3:
                        return self.report('stopped','repeated change')
                    self.calibrate('audit')
            choice=self.choose(36-k)
            if not choice['selected']:
                return self.report('stopped',choice.get('reason','no clear route'))
            selected=choice['selected']
            self.request('advance',selected['first'],'progress',choice)
            last=self.events[-1]
            if max(last['error'].values())>ERROR:
                if len(self.changes)>=3:
                    return self.report('stopped','repeated change')
                self.calibrate('prediction_error')
        if math.dist(self.scene.item.center,self.scope.goal)<=GOAL_TOLERANCE:
            return self.report('reached')
        return self.report('stopped','step budget')
