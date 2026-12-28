# SPDX-License-Identifier: AGPL-3.0-only
"""Квазистатическая проба. Оцениваем нагрузку отдельно от движения и его причины."""
import math
from statistics import median

ERROR_N = .001


def interval(samples):
    if (len(samples)!=3 or any(type(x) not in (int,float) or not math.isfinite(x)
                               or not -ERROR_N<=x<=10 for x in samples)):
        raise ValueError('invalid load channel')
    # Пересечение границ трёх датированных отсчётов одной нагрузки.
    lo,hi = max(0.,max(samples)-ERROR_N),min(samples)+ERROR_N
    if lo>hi+1e-12:
        raise ValueError('unsettled load')
    return lo,max(lo,hi)


def balance_load(rest,wrist,plate):
    """Три независимых канала. Стенд поддерживает только две точки передачи веса."""
    result=dict(state='unknown',share=None,source='unknown',command_ready=False)
    if any(v is None or any(x is None for x in v) for v in (rest,wrist,plate)):
        return result
    (a,b),(c,d),(e,f)=map(interval,(rest,wrist,plate))
    result.update(weight_n=median(rest),wrist_n=median(wrist),plate_n=median(plate))
    if a<=.02:
        return result
    if c+e>b+1e-12 or d+f<a-1e-12:
        result['state']='conflict'
        return result
    lo,hi=max(0.,c/b,1-f/a),min(1.,d/a,1-e/b)
    if lo>hi+1e-12:
        result['state']='conflict'
        return result
    result['share']=[lo,max(lo,hi)]
    if lo>=.95 and f<=2*ERROR_N:
        result['state']='wrist'
    elif hi<=.05 and d<=2*ERROR_N:
        result['state']='external'
    elif lo>.05 and hi<.95:
        result['state']='shared'
    return result
