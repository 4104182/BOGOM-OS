# SPDX-License-Identifier: AGPL-3.0-only
"""Два узла ROS 2. Только виртуальные датчики и пробы в отдельном сетевом пространстве."""
from dataclasses import asdict
import argparse
import json
from pathlib import Path
import secrets
import socket
import sys
import time


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'BOGOM-INTELLIGENCE'))
from body_discovery import Feedback,Probe
from body_fixture import BodyCell
from body_memory import BodyJournal
from intelligence import Intelligence


def run(body,load,fault,return_test):
    if not Path('/.dockerenv').exists() or {name for _,name in socket.if_nameindex()}!={'lo'}:
        raise SystemExit('Isolated container required')
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from std_msgs.msg import String
    ns='/simulation_only/body_'+secrets.token_hex(8)
    journal=BodyJournal(Path('body-lab'))
    rclpy.init(args=[])
    pool=SingleThreadedExecutor()
    def node(name):
        n=rclpy.create_node(name,namespace=ns,enable_rosout=False,start_parameter_services=False,
                            use_global_arguments=False)
        pool.add_node(n)
        return n
    core=node('intelligence')
    virtual=node('virtual_body')
    requests=[]
    replies=[]
    action=core.create_publisher(String,'probe',1)
    sensing=virtual.create_publisher(String,'measurement',1)
    virtual.create_subscription(String,'probe',requests.append,1)
    core.create_subscription(String,'measurement',replies.append,1)

    def await_frame(condition,timeout):
        start=time.monotonic()
        while not condition():
            if time.monotonic()-start>timeout:
                raise RuntimeError('sensor timeout')
            pool.spin_once(timeout_sec=.02)
        if time.monotonic()-start>timeout:
            raise RuntimeError('stale feedback')

    def transmit(pub,message,queue):
        if queue:
            raise ValueError('stale frame')
        pub.publish(String(data=json.dumps(asdict(message),allow_nan=False)))
        await_frame(lambda:bool(queue),.5)
        if len(queue)!=1:
            raise ValueError('ambiguous frame')
        return json.loads(queue.pop().data, parse_constant=_reject_json_constant)

    def sensor(request):
        packet=Probe(**transmit(action,request,requests))
        answer=transmit(sensing,plant.sample(packet),replies)
        answer['probe']=Probe(**answer['probe'])
        return Feedback(**answer)

    result=dict(transport='ROS 2',hardware=False,runs=[])
    try:
        await_frame(lambda:action.get_subscription_count()==sensing.get_subscription_count()==1,4.)
        for k,surface in enumerate((0,1,0) if return_test else (0,)):
            plant=BodyCell(body,secrets.token_hex(12),147,load=load,surface=surface,fault=fault,noise=570+k)
            measured=Intelligence.discover_body(plant.bench,sensor,journal=journal)
            result['runs'].append(measured)
    except (ValueError,RuntimeError) as exc:
        result['stopped']=str(exc)
    finally:
        pool.shutdown()
        virtual.destroy_node()
        core.destroy_node()
        rclpy.shutdown()
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--body',choices=('parallel','tendon','hand'),default='hand')
    parser.add_argument('--load',choices=('wrist','sync','shared','external','blind'),default='wrist')
    parser.add_argument('--fault',choices=('jam','cross','balance','change','twin','compensation'))
    parser.add_argument('--return-test',action='store_true')
    args=parser.parse_args()
    reply=run(args.body,args.load,args.fault,args.return_test)
    print(json.dumps(reply,allow_nan=False))
    if 'stopped' in reply:
        sys.exit(2)
