# SPDX-License-Identifier: AGPL-3.0-only
"""Пассивная декларация тела. Обнаруженный канал не считается разрешением."""
from adapt_inventory import ChannelHint,classify
from embodiment import BodyDeclaration

def inventory(observer,now,cloud=False):
    sample=observer.fresh(now)
    hints=[ChannelHint('joint_states','motion',True)]
    if cloud:hints.append(ChannelHint('points','vision',True))
    declaration=BodyDeclaration(kind="device",body_id=observer.body_id,capabilities=())
    return dict(body=declaration.body_id,session=observer.session,channels=classify(hints,now=now),
                joints=[dict(name=j.name,unit='m' if j.kind=='prismatic' else 'rad',
                             position=position) for j,position in zip(observer.joints,sample.positions)],
                command_ready=False)
