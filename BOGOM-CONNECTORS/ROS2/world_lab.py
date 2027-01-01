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
from world_model import Reading,Query
from world_fixture import WorldCell
from risk_fixture import RiskCell,LAYOUTS
from world_memory import Worlds
from intelligence import Intelligence


def run(body,layout,change,retest):
    if not Path('/.dockerenv').exists() or {name for _,name in socket.if_nameindex()}!={'lo'}:
        raise SystemExit('Isolated container required')
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from std_msgs.msg import String
    ns='/simulation_only/world_'+secrets.token_hex(8)
    journal=Worlds(Path('world-lab'))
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

    def decode(payload):
        return Query(**dict(payload,signal=tuple(payload['signal']),check_mm=tuple(payload['check_mm'])))

    def sensor(request):
        packet=decode(transmit(action,request,requests))
        answer=transmit(sensing,plant.sample(packet),replies)
        answer['query']=decode(answer['query'])
        return Reading(**answer)

    result=dict(transport='ROS 2',hardware=False,runs=[])
    try:
        await_frame(lambda:action.get_subscription_count()==sensing.get_subscription_count()==1,4.)
        for k,regime in enumerate(('stable',change,'stable') if retest else (change,)):
            cell=RiskCell if layout in LAYOUTS else WorldCell
            plant=cell(body,secrets.token_hex(12),8834,layout=layout,change=regime,noise=570+k)
            measured=Intelligence.imagine(plant.scope,sensor,journal=journal)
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
    parser.add_argument('--layout',choices=('open','wall','tall','arriving','blocked',*LAYOUTS),default='wall')
    parser.add_argument('--change',choices=('stable','motor','contact','both','compensated','return',
                        'hidden','gust','camera','ghost','support','singular','nonlinear'),default='stable')
    parser.add_argument('--retest',action='store_true')
    args=parser.parse_args()
    reply=run(args.body,args.layout,args.change,args.retest)
    print(json.dumps(reply,allow_nan=False))
    if 'stopped' in reply:
        sys.exit(2)
