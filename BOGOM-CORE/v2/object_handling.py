# SPDX-License-Identifier: AGPL-3.0-only
"""Проверка применимости сведений перед действием в симуляторе."""
from object_memory import HandlingSpec
from body_skills import Body


def require_virtual(body, view, spec, now_ns, *, invert=False):
    if type(body) is not Body or body.mode != 'virtual':
        raise ValueError('virtual task only')
    if type(spec) is not HandlingSpec or spec.view != view or spec.state.source != 'fixture':
        raise ValueError('missing object evidence')
    if (spec.body_id, spec.session) != (body.body_id, body.session):
        raise ValueError('stale body')
    if type(now_ns) is not int or not 0 <= now_ns-view.observed_ns < 500_000_000:
        raise ValueError('stale object')
    if view.distance > .85 or view.margin < .10:
        raise ValueError('need another view')
    if type(invert) is not bool:
        raise ValueError('orientation request')
    if invert:
        reason = spec.state.turn_reason()
        if reason or not spec.allow_inversion:
            raise ValueError(reason or 'inversion not authorized')
    if spec.force_limit_n <= .22 or not .01 < view.size_m[0] < .105:
        raise ValueError('outside virtual grip range')
    return spec
