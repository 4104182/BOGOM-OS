# SPDX-License-Identifier: AGPL-3.0-only
"""Два узла ROS 2. Только виртуальные датчики и пробы в отдельном сетевом пространстве."""
import argparse
from contextlib import closing
import json


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")
from pathlib import Path
import secrets
import socket
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'BOGOM-INTELLIGENCE'))
from inquiry_fixture import ContactCell,examples
from inquiry_memory import Inquiries
from contact_inquiry import investigate,METHODS
from intelligence import Intelligence


def run(body,pattern,method,with_archive=False):
    if not Path('/.dockerenv').exists() or {name for _,name in socket.if_nameindex()}!={'lo'}:
        raise SystemExit('Isolated container required')
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from std_msgs.msg import String
    ns='/simulation_only/inquiry_'+secrets.token_hex(8)
    journal=Inquiries(Path('inquiry-lab'))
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
        pub.publish(String(data=json.dumps(message,allow_nan=False)))
        await_frame(lambda:bool(queue),.5)
        if len(queue)!=1:
            raise ValueError('ambiguous frame')
        return json.loads(queue.pop().data, parse_constant=_reject_json_constant)

    def sensor(request):
        packet=transmit(action,request,requests)
        return transmit(sensing,plant.read(packet),replies)

    result=dict(transport='ROS 2',hardware=False,runs=[])
    try:
        await_frame(lambda:action.get_subscription_count()==sensing.get_subscription_count()==1,4.)
        started=time.perf_counter()
        book=Intelligence.discover_measurement(body,examples(body,102000),journal=journal)
        result['calibration_s']=time.perf_counter()-started
        result['learning']=book.key
        if with_archive:
            with closing(journal.connect()) as db:
                payload=db.execute('SELECT payload FROM lessons WHERE body=?',(body,)).fetchone()[0]
                result['archive']=json.loads(payload, parse_constant=_reject_json_constant)
        for k,regime in enumerate(pattern):
            plant=ContactCell(body,381227,secrets.token_hex(10),noise=570+k,
                             regime=dict(A='normal',B='surface',C='third')[regime])
            started=time.perf_counter()
            if method=='active':
                measured=Intelligence.inquire(book,plant.station,301+k,sensor,journal=journal)
            else:
                measured=investigate(book,plant.station,301+k,sensor,method=method)
            result['runs'].append(dict(report=measured,elapsed_s=time.perf_counter()-started))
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
    parser.add_argument('--pattern',choices=('ABA','ABC','AA'),default='ABA')
    parser.add_argument('--method',choices=METHODS,default='active')
    parser.add_argument('--with-archive',action='store_true')
    args=parser.parse_args()
    reply=run(args.body,args.pattern,args.method,args.with_archive)
    print(json.dumps(reply,allow_nan=False))
    if 'stopped' in reply:
        sys.exit(2)
