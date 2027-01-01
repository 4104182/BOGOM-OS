# SPDX-License-Identifier: AGPL-3.0-only
"""Явно подключаемый ROS 2 адаптер чтения. Не создаёт издателей, действий и сервисов."""
from pathlib import Path
import json
import secrets
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/p) for p in ('BOGOM-CORE/v2','BOGOM-ADAPT','BOGOM-MEMORY/v2','BOGOM-INTELLIGENCE')]
from joint_observer import JointObserver
from observed_device import inventory

def stamp_ns(stamp):
    if not (0<=stamp.nanosec<10**9 and stamp.sec>=0):raise ValueError('clock')
    return stamp.sec*10**9+stamp.nanosec

class Reader:
    def __init__(self,node):
        from std_msgs.msg import String
        from sensor_msgs.msg import JointState
        from rclpy.qos import QoSProfile,DurabilityPolicy,qos_profile_sensor_data
        self.session='s'+secrets.token_hex(8)
        self.node=node
        self.observer=None
        self.source=None
        self.error=None
        qos=QoSProfile(depth=1,durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.description=node.create_subscription(String,'robot_description',self.describe,qos)
        self.state=node.create_subscription(JointState,'joint_states',self.observe,qos_profile_sensor_data)

    def describe(self,message):
        if self.error:return
        if self.source is not None and message.data!=self.source:
            self.error='description changed'
            self.observer=None
            return
        if self.observer:return
        try:
            self.observer=JointObserver(message.data,self.session)
            self.source=message.data
        except ValueError as exc:
            self.error=str(exc)

    def observe(self,message):
        if self.error or self.observer is None:return
        try:
            self.observer.read(self.session,list(message.name),message.position,message.effort,
                               stamp_ns(message.header.stamp),self.node.get_clock().now().nanoseconds,
                               time.monotonic_ns())
        except ValueError as exc:
            self.error=str(exc)

    def interaction(self,view,condition):
        """Сопоставление внешнего трека с текущим подключением. Только чтение."""
        from object_reasoning import Interaction
        data=self.snapshot()
        return Interaction(data['body'],data['session'],view,condition,time.monotonic_ns())

    def check_prediction(self,interaction,view):
        data=self.snapshot()
        interaction.compare(data['body'],data['session'],view,time.monotonic_ns())

    def snapshot(self):
        if self.error or not self.observer:raise ValueError(self.error or 'no description')
        return inventory(self.observer,time.monotonic_ns())

def main():
    import rclpy
    rclpy.init()
    node=rclpy.create_node('bogom_observer',enable_rosout=False,start_parameter_services=False)
    try:
        reader=Reader(node)
        deadline=time.monotonic()+8
        while rclpy.ok() and time.monotonic()<deadline:
            rclpy.spin_once(node,timeout_sec=.1)
            if reader.error:raise SystemExit(reader.error)
            if reader.observer and reader.observer.sample:
                print(json.dumps(reader.snapshot(), allow_nan=False))
                return
        raise SystemExit('ROS 2 observation timeout')
    finally:
        node.destroy_node()
        rclpy.shutdown()
if __name__=='__main__':main()
