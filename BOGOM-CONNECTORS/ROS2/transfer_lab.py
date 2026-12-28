# SPDX-License-Identifier: AGPL-3.0-only
"""Калибровочная выборка стенда. Целевое облако сюда не передаётся."""
from experiment_fixture import anonymous_cloud,scan,Gripper,Insert
from intelligence import Intelligence
from physical_concepts import Concepts
from contact_transfer import observation


def virtual_sources(start=3000,count=192):
    empty=Concepts()
    for i in range(count):
        seed=start+i
        points=list(anonymous_cloud(seed+10000))
        st=scan('source'+str(seed),'calibration',points)
        cell=Gripper(st,points,Insert.draw(seed),seed+20000,'parallel')
        exp=Intelligence.transfer(st,'parallel',seed,empty)
        while (q:=exp.next()) is not None:
            exp.observe(cell.sample(q))
        exp.result()
        yield observation(st,exp.log,exp.body)
