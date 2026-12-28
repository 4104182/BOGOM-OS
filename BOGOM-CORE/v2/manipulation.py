# SPDX-License-Identifier: AGPL-3.0-only
"""Выбор и проверка плана для наблюдаемого виртуального портала."""
import math
from object_handling import require_virtual
from object_reasoning import Interaction, ObjectPhysics
from virtual_pick import clear_route


class Transfer:
    def __init__(self,body,spec,scene,now_ns,*,interaction=None):
        self.body=body
        self.item=spec.view
        self.spec=require_virtual(body,self.item,spec,now_ns)
        scene=tuple(scene)
        if scene.count(self.item)!=1 or len({v.track for v in scene})!=len(scene):
            raise ValueError('ambiguous track')
        self.other={v.track:v for v in scene if v.track!=self.item.track}
        self.world=interaction if interaction is not None else Interaction(
            body.body_id,body.session,self.item,spec.state,now_ns)
        if (type(self.world) is not Interaction or self.world.body!=(body.body_id,body.session)
                or self.world.initial!=self.item or self.world.condition!=spec.state or self.world.steps):
            raise ValueError('wrong interaction context')
        self.choices={}

    def plan(self,joints,start,goal,obstacles,destination_z,now_ns):
        require_virtual(self.body,self.item,self.spec,now_ns)
        drop=ObjectPhysics.release(None if destination_z is None else
                                   self.item.center_m[2]-self.item.size_m[2]/2-destination_z)
        self.choices=dict(release_at_destination=drop,turn=ObjectPhysics().tilt(self.spec.state,180),
                          keep_orientation=True)
        if drop['effect']!='at support':
            self.world.stop('no destination support')
        if tuple((j.name,j.kind) for j in joints)!=tuple((key,'prismatic') for key in ('x','y','z','gap')):
            self.world.stop('incompatible body')
        all_obstacles=list(obstacles)+[(v.center_m,v.size_m) for v in self.other.values()]
        route,height=clear_route(self.body,start,self.item,goal,all_obstacles,self.spec.compression_limit_m)
        # Для пробного подъёма отдельная короткая команда. Полный подъём
        # нельзя отправить до проверки изменения положения предмета.
        x,y,z,gap=route[2][1]
        route.insert(3,('probe',(x,y,z+.006,gap)))
        for point in (start,*(q for _,q in route)):
            if len(point)!=4 or any(not j.lower<=x<=j.upper for j,x in zip(joints,point)):
                self.world.stop('unreachable with this body')
        self.choices['height_m']=height
        return route,height

    def expect(self,phase,point,support,now_ns):
        self.world.anticipate(phase,point,support,now_ns)

    def observe(self,scene,now_ns):
        scene=tuple(scene)
        if len({v.track for v in scene})!=len(scene):
            self.world.stop('ambiguous track')
        others={v.track:v for v in scene if v.track!=self.item.track}
        if others.keys()!=self.other.keys() or any(
                math.dist(others[k].center_m,v.center_m)>.002 or
                math.dist(others[k].size_m,v.size_m)>.002 for k,v in self.other.items()):
            self.world.stop('scene changed before contact' if not self.world.confirmed_lift
                            else 'scene changed during transfer')
        targets=[v for v in scene if v.track==self.item.track]
        if len(targets)!=1:
            self.world.stop('target lost')
        self.world.compare(self.body.body_id,self.body.session,targets[0],now_ns)

    def summary(self,predictor):
        report=predictor.summary() if predictor else {}
        report.update(world=self.world.summary(),choices=self.choices)
        return report
