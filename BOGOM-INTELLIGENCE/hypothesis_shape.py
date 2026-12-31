# SPDX-License-Identifier: AGPL-3.0-only
"""Адаптер неизменяемой геометрии. Два вычисления по одной и той же сетке."""
from information_memory import Scope, Reading
from hypothesis_memory import Effect, stop
from cause_memory import _inputs
from shape_causes import _screen, _hit, EPS, VERSION


def investigate(api,identity,size,budget):
    if type(size) is not int or size not in (10,20,40):
        raise ValueError('unsupported aperture')
    owner = api.memory.get(identity)
    parts,_ = _inputs(api.memory,owner)
    n = len(parts)
    if not 2<=n<=6:
        return stop('size_limit')
    screens = _screen(parts)
    roots = ('projection','clipping')
    base = {'часть '+str(i+1):True for i in range(n)}

    def blocked(values,clip):
        keep = [mesh for mesh,on in zip(screens,values.values()) if on]
        if not keep:
            raise ValueError('empty copy')
        small,large = (any(_hit(mesh,radius,clip) for mesh in keep)
                       for radius in (size/200-EPS,size/200+EPS))
        return small if small==large else None

    initial = blocked(base,False)
    if initial is None:
        return stop('boundary')
    scope = Scope(identity,'virtual','fixed-frame',owner.origin['visual']['geometry'],
                  VERSION,identity,'snapshot-'+str(size))

    def observe(request):
        value = blocked(dict(request.values),request.root==roots[1])
        if value is not None:
            return Effect(Reading(request.ticket,scope,request.root,int(value),True),request.values,
                          isolated=True,at_outcome=True)

    data = dict(base=base,archive={0:initial},basis=[owner.events[0].number],size=size,
                goal='minimal',allowed=list(range(1,(1<<n)-1)))
    return api._run(owner,data,scope,observe,roots,budget)
