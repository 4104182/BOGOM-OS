# SPDX-License-Identifier: AGPL-3.0-only
"""Выбор и последующая проверка шага внутри виртуальной команды закрытия."""
from physical_prediction import ContactModel, Response
from object_handling import require_virtual
from object_memory import positive
from grip_monitor import GripMonitor


class PredictGrip:
    def __init__(self, body, view, monitor, now_ns, previous=()):
        if type(monitor) is not GripMonitor:
            raise ValueError('missing monitor')
        self.spec=require_virtual(body,view,monitor.spec,now_ns)
        self.monitor=monitor
        self.model=ContactModel(Response(a,b) for a,b in previous)
        self.trace=[]
        self.pending=None
        self.stopped=None
        self.rejected=0

    def stop(self, reason):
        self.stopped=reason
        self.monitor.stop(reason)

    def plan(self, gap):
        m=self.monitor
        if self.stopped or m.reason:
            raise ValueError(self.stopped or m.reason)
        if self.pending is not None:
            self.stop('feedback required')
        if not positive(gap):
            self.stop('invalid gap')
        if gap>m.width+1e-9 or m.hold_gap is not None:
            return m.next_gap(gap)
        used=max(0.,m.width-gap)
        budget=self.spec.compression_limit_m
        ceiling=self.spec.force_limit_n
        target=min(.225,(ceiling+.22)/2)
        count=len(self.model.samples)
        if count>=4 and used>=budget*.23:
            # При слабом отклике не отбрасываем вариант ускоряющегося
            # роста усилия до верхнего показателя семейства (b=2).
            x,f=self.model.samples[-1]
            upper=max(self.model.estimate(budget)[2],f*(budget/x)**2)
            if upper<.22:
                self.stop('predicted insufficient grip')
        # Первый контакт всегда остаётся малой пробой, даже при наличии истории.
        step=min(m.step,budget-used)
        if not count:
            step=min(step,.00008)
        if step<1e-7:
            self.stop('compression budget exhausted')
        candidates={used+step*k/8 for k in range(1,9)}
        if self.model.fit:
            desired=self.model.fit.depth(target)
            if used+1e-7<=desired<=used+step:
                candidates.add(desired)
        viable=[]
        for depth in sorted(candidates):
            if depth-used<1e-7 or depth>budget+1e-12:
                continue
            estimate=self.model.estimate(depth)
            if estimate is None:
                score=-depth
            else:
                mid,lo,hi=estimate
                if hi>=ceiling or mid>.8*ceiling:
                    self.rejected+=1
                    continue
                score=abs(mid-target)+.035*(hi-lo)
            viable.append((score,depth,estimate))
        if not viable:
            self.stop('no admissible contact step')
        _,depth,expected=min(viable)
        self.pending=dict(before=count,source='contact' if count else
                          'history' if expected else 'probe',depth_m=depth,
                          predicted_n=expected[0] if expected else None,
                          band_n=expected[1:] if expected else None,options=len(candidates))
        return m.width-depth

    def feedback(self, gap, force):
        """Сначала сравниваем с сохранённым прогнозом, лишь затем корректируем модель."""
        if self.stopped or self.monitor.reason:
            raise ValueError(self.stopped or self.monitor.reason)
        row=self.pending
        self.pending=None
        if row is None:
            self.stop('unexpected grip feedback')
        if not positive(gap) or not (positive(force) or type(force) in (float,int) and force==0):
            self.stop('invalid tactile measurement')
        depth=max(0.,self.monitor.width-gap)
        predicted=row['predicted_n']
        row.update(observed_m=depth,observed_n=force,
                   error_n=None if predicted is None else force-predicted)
        self.trace.append(row)
        self.monitor.read('close',gap,force)
        if abs(depth-row['depth_m'])>2e-6:
            self.stop('unexpected jaw displacement')
        if force<=0. or depth<1e-7:
            self.stop('contact absent')
        if predicted is not None:
            lo,hi=row['band_n']
            if not lo<=force<=hi:
                self.model.surprises+=1
                if row['before']>=2 and abs(force-predicted)>max(.025,.35*predicted):
                    self.stop('contact changed')
        self.model.observe(depth,force)

    def summary(self):
        fit=self.model.fit
        errors=[abs(q['error_n']) for q in self.trace if q['error_n'] is not None]
        return dict(probes=len(self.trace),previous=len(self.model.prior),
                    rejected_options=self.rejected,surprises=self.model.surprises,
                    mae_n=sum(errors)/len(errors) if errors else None,
                    learned=[fit.a,fit.b] if fit and len(self.model.samples)>=2 else None,
                    trace=self.trace)
