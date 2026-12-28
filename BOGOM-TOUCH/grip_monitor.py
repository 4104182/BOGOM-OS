# SPDX-License-Identifier: AGPL-3.0-only
"""Контроль измерений для виртуальной пары параллельных пальцев."""
from math import isfinite
from object_memory import HandlingSpec, positive


class GripMonitor:
    def __init__(self, spec, step_m):
        if type(spec) is not HandlingSpec or spec.state.source != 'fixture':
            raise ValueError('virtual sample only')
        if not positive(step_m) or step_m > .0002:
            raise ValueError('virtual step')
        self.spec = spec
        self.width = spec.view.size_m[0]
        self.step = step_m
        self.peak = self.compression = 0.
        self.samples = []
        self.hold_gap = None
        self.reason = None

    def stop(self, reason):
        self.reason = reason
        raise ValueError(reason)

    def next_gap(self, gap):
        if self.reason:
            raise ValueError(self.reason)
        if not positive(gap):
            self.stop('invalid gap')
        if self.hold_gap is not None:
            return self.hold_gap
        target = max(self.width, gap-.0015) if gap > self.width else gap-self.step
        if self.width-target > self.spec.compression_limit_m:
            self.stop('compression budget exhausted')
        return target

    def read(self, phase, gap, force):
        if self.reason:
            raise ValueError(self.reason)
        if not all(type(x) in (float, int) and isfinite(x) and x >= 0 for x in (gap, force)):
            self.stop('invalid tactile measurement')
        depth = max(0., self.width-gap)
        self.peak = max(self.peak, force)
        self.compression = max(self.compression, depth)
        if force >= self.spec.force_limit_n:
            self.stop('excess force')
        if depth > self.spec.compression_limit_m:
            self.stop('excess compression')
        if phase in ('lift', 'transfer', 'lower') and (self.hold_gap is None or force < .15):
            self.stop('lost grip')
        if phase == 'close':
            if force > 0 and depth > 1e-8 and (not self.samples or depth > self.samples[-1][0]+1e-8):
                self.samples.append((depth, force))
            if force >= .22:
                self.hold_gap = gap

    @property
    def slope(self):
        # Наклон сила/смещение описывает весь контакт, а не предел разрушения материала.
        if len(self.samples) < 2:
            return None
        x, f = self.samples[0]
        y, g = self.samples[-1]
        return (g-f)/(y-x) if g > f else None

    def summary(self):
        return dict(peak_n=round(self.peak, 6), compression_mm=round(1000*self.compression, 5),
                    stiffness_n_m=None if self.slope is None else round(self.slope, 2),
                    strength_n=None, step_mm=round(1000*self.step, 5))
