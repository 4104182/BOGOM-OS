# SPDX-License-Identifier: AGPL-3.0-only
"""Следствия возможных действий с внешним предметом. Не выдаёт разрешений на движение."""
from dataclasses import dataclass
import math
from object_memory import Condition, ObjectView
from physical_prediction import ContactModel, free_fall, spill_estimate


@dataclass(frozen=True)
class ObjectPhysics:
    """Сведения конкретного экземпляра. Гипотезы не записываются в прототип формы."""
    vessel: tuple=()
    samples: tuple=()

    def contact(self):
        model=ContactModel()
        for x,f in self.samples:
            model.observe(x,f)
        return model

    def tilt(self,condition,degrees):
        if type(condition) is not Condition or type(degrees) not in (int,float) or not 0<=degrees<=180:
            raise ValueError('invalid orientation')
        result=dict(reason=condition.turn_reason(),contents=condition.contents,
                    lost_m3=None,edge_deg=None,command_ready=False)
        if condition.contents=='liquid' and condition.sealed is False and self.vessel:
            result['lost_m3'],result['edge_deg']=spill_estimate(*self.vessel,degrees)
        return result

    @staticmethod
    def release(clearance_m):
        # Высота отсчитывается от нижней точки предмета до поверхности под ней.
        result=dict(clearance_m=clearance_m,fall_s=None,speed_m_s=None,damage=None,
                    effect='support unknown',command_ready=False)
        if clearance_m is None:
            return result
        if type(clearance_m) not in (float,int) or not math.isfinite(clearance_m):
            raise ValueError('invalid support')
        if clearance_m<-.00001:
            result['effect']='support overlap'
        elif clearance_m<=.00001:
            result['effect']='at support'
        else:
            result['effect']='fall'
            result['fall_s'],result['speed_m_s']=free_fall(clearance_m)
        return result


class Interaction:
    """Сопоставление ожидаемого и фактического движения в общей системе координат.

    Подвижная часть тела и предмет имеют разные идентификаторы. Наблюдатель
    может оценивать гипотезы и на физическом теле. Команд здесь нет.
    """
    def __init__(self,body_id,session,view,condition,now_ns):
        if not body_id or not session or type(condition) is not Condition:
            raise ValueError('missing body or state')
        self.body=(body_id,session)
        self.initial=self.current=view
        self.condition=condition
        self.pending=None
        self.steps=[]
        self.order=("approach","probe","lift","transfer","lower","release")
        self.reason=None
        self.motion_observed=False
        self.load=None
        self.confirmed_lift=False
        self._fresh(view,now_ns)

    def stop(self,reason):
        self.reason=self.reason or reason
        raise ValueError(self.reason)

    def _fresh(self,v,now):
        if self.reason:
            raise ValueError(self.reason)
        if (type(v) is not ObjectView or type(now) is not int or
                not 0<=now-v.observed_ns<500_000_000 or v.distance>.85 or v.margin<.10):
            self.stop('unresolved observation')

    def anticipate(self,phase,center,support_z,now_ns):
        self._fresh(self.current,now_ns)
        if self.pending is not None:
            self.stop('missing observation')
        if len(self.steps)>=len(self.order) or self.order[len(self.steps)]!=phase:
            self.stop('unexpected interaction phase')
        if (len(center)!=3 or any(type(a) not in (float,int) or not math.isfinite(a) for a in center)
                or phase not in ('approach','probe','lift','transfer','lower','release')):
            self.stop('invalid hypothesis')
        if phase in ('lift','transfer','lower','release') and not self.confirmed_lift:
            self.stop('object motion unconfirmed')
        # Для разжатия берём последнее измерение, а не координату из плана.
        if phase=='release':
            center=self.current.center_m
        if support_z is not None and (type(support_z) not in (int,float) or not math.isfinite(support_z)):
            self.stop('invalid support')
        drop=ObjectPhysics.release(None if support_z is None else
                                   center[2]-self.current.size_m[2]/2-support_z)
        self.pending=dict(phase=phase,from_revision=self.current.revision,issued_ns=now_ns,
                          predicted_m=tuple(center),if_released=drop)
        self.steps.append(self.pending)
        if phase=='release' and drop['effect']!='at support':
            self.stop('unsupported release')
        return self.pending

    def compare(self,body_id,session,obs,now_ns):
        self._fresh(obs,now_ns)
        step=self.pending
        if not step or self.body!=(body_id,session):
            self.stop('wrong observation context')
        if obs.observed_ns<=step['issued_ns'] or now_ns-step['issued_ns']>=500_000_000:
            self.stop('observation outside prediction window')
        old=self.current
        if ((old.model,old.track,old.code)!=(obs.model,obs.track,obs.code) or
                obs.revision<=old.revision or obs.observed_ns<=old.observed_ns or
                math.dist(old.size_m,obs.size_m)>.002):
            self.stop('object evidence changed')
        error=math.dist(obs.center_m,step['predicted_m'])
        step.update(observed_m=obs.center_m,error_m=error,revision=obs.revision)
        if error>.002:
            self.stop('scene changed before contact' if step['phase']=='approach'
                      else 'object did not follow prediction')
        if step['phase']=='probe':
            if obs.center_m[2]-old.center_m[2]<.003:
                self.stop('lift not observable')
            self.motion_observed=True
        self.current=obs
        self.pending=None

    def weigh(self,body,session,view,rest,wrist,plate):
        """Совпавшие траектории не устанавливают, куда передаётся вес."""
        from load_evidence import balance_load
        if (self.reason or not self.motion_observed or self.load is not None
                or self.body!=(body,session) or view!=self.current or self.pending
                or self.steps[-1]['phase']!='probe' or self.condition.source!='fixture'):
            self.stop('wrong load context')
        try:
            self.load=balance_load(rest,wrist,plate)
        except (ValueError,TypeError):
            self.stop('invalid load evidence')
        self.confirmed_lift=self.load['state']=='wrist'
        if not self.confirmed_lift:
            self.stop('lift load mismatch' if self.load['state']=='conflict' else 'wrist load unconfirmed')

    def summary(self):
        return dict(track=self.initial.track,command_ready=False,
                    motion_observed=self.motion_observed,load=self.load,action_source='unknown',
                    confirmed_lift=self.confirmed_lift,reason=self.reason,steps=self.steps)
