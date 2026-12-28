# SPDX-License-Identifier: AGPL-3.0-only
"""Только виртуальный стенд. Параметры образцов закрыты от оценщика."""
import math


def equip(items,exchange,fault):
    # Это свойства двух испытательных вставок, устанавливаемых в любом порядке.
    cells=[(.013,.53,.08),(.017,.74,.18)]
    if exchange:
        cells.reverse()
    for obj,(mass,mu,residual) in zip(items,cells):
        obj.update(mass=mass,mu=mu,residual=residual,strain=0.)
    if fault=='slick':items[0]['mu']=.13
    if fault=='heavy':items[0]['mass']=.06
    if fault=='hidden':items[0]['no_strain']=True


def plate(obj):
    # Давление на мягкую площадку задают точки её контакта с основанием.
    low=min(row[2] for row in obj['local'])
    contacts=[(x,y,.001-(z-low)) for x,y,z in obj['local'] if z-low<.001]
    total=sum(row[2] for row in contacts)
    return tuple(sum(row[i]*row[2] for row in contacts)/total for i in (0,1))


def measure(sim,mode,center,demand,seq,fault):
    """Ответы откалиброванных датчиков после вычитания тары."""
    if mode in ('support','settled'):
        hits=[o for o in sim.items if math.dist(center,o['center'])<.002]
        if len(hits)!=1 or sim.held is not None:
            raise ValueError('ambiguous scale load')
        obj=hits[0]
        x,y=plate(obj)
        if fault=='edge' or (mode=='settled' and fault=='rock'):x+=.08
        f=obj['mass']*9.81+(seq%3-1)*.0004
        if fault=='vibration':f+=.02*(seq%2)
        return f,y*f,-x*f,0.
    if sim.held is None:
        raise ValueError('no tactile contact')
    obj=sim.held
    if mode=='wrist':
        # Движение внешней площадки может совпадать с движением кисти.
        # Нагрузка площадки поступает по отдельному каналу и имеет свой шум.
        weight=obj['mass']*9.81
        share={'support':0.,'assist':.45}.get(fault,1.)
        f=share*weight+(seq%3-1)*.0003
        residual=(1-share)*weight+((seq+1)%3-1)*.0004
        if fault=='load':f+=.035
        if fault=='double':residual+=weight
        return f,0.,0.,0.,residual
    if mode!='shear' or not 0<demand<=.72 or obj['center'][2]>obj['height']/2+.00001:
        raise ValueError('unsupported tactile probe')
    # Противоположные касательные импульсы по опоре. Смещение измеряется
    # локально у накладок. До срыва допускается микродеформация поверхности.
    slide=.000055 if demand>obj['mu']*sim.effort else .000001
    if fault=='pad':slide=.000012
    return demand,0.,0.,slide
