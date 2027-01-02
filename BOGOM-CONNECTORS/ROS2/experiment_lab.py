# SPDX-License-Identifier: AGPL-3.0-only
"""Два узла ROS 2. Только отдельная виртуальная ячейка с одним неизвестным предметом."""
from dataclasses import asdict
from pathlib import Path
import argparse
import json
import os
import secrets
import socket
import stat
import struct
import sys
import time


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'BOGOM-INTELLIGENCE'))
from intelligence import Intelligence
from causal_study import Request, Measurement
from experiment_fixture import scan, Cell, Insert
from experiment_memory import Experiments
from experiment_fixture import Gripper
from contact_transfer import Packet,BODIES
from physical_concepts import Concepts
from concept_memory import verify


def metric_points(data):
    if len(data)%12 or not 128<=len(data)//12<=65536:
        raise ValueError('bad scan')
    raw=list(struct.iter_unpack('<fff',data))
    x,y,z=zip(*raw)
    extent=max(max(a)-min(a) for a in (x,y,z))
    if not extent>0.:
        raise ValueError('empty geometry')
    scale=.076/extent
    floor=min(y)
    return [(scale*a,-scale*c,scale*(b-floor)) for a,b,c in raw]


def load_points(path='object.xyz'):
    max_bytes=65536*12
    fd=os.open(
        path,
        os.O_RDONLY
        | getattr(os,'O_NOFOLLOW',0)
        | getattr(os,'O_NONBLOCK',0)
        | getattr(os,'O_CLOEXEC',0),
    )
    try:
        stream=os.fdopen(fd,'rb')
    except BaseException:
        os.close(fd)
        raise
    with stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError('bad scan')
        data=stream.read(max_bytes+1)
    return metric_points(data)


def run(args):
    if {name for _,name in socket.if_nameindex()}!={'lo'} or not Path('/.dockerenv').exists():
        raise SystemExit('Use the isolated container without networking.')
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from std_msgs.msg import String
    from sensor_msgs.msg import PointCloud2,PointField
    points=load_points('object.xyz')
    db=Experiments(Path('practice'))
    session=secrets.token_hex(10)
    rclpy.init(args=[])
    pool=SingleThreadedExecutor()
    def node(label):
        n=rclpy.create_node(label,namespace='/experiment_'+session,enable_rosout=False,
                            start_parameter_services=False,use_global_arguments=False)
        pool.add_node(n)
        return n
    fixture=node('fixture')
    core=node('intelligence')
    clouds=[]
    replies=[]
    commands=[]
    camera=fixture.create_publisher(PointCloud2,'scan',1)
    action=core.create_publisher(String,'simulation_only/probe',1)
    sensing=fixture.create_publisher(String,'simulation_only/measurement',1)
    core.create_subscription(PointCloud2,'scan',clouds.append,1)
    core.create_subscription(String,'simulation_only/measurement',replies.append,1)
    fixture.create_subscription(String,'simulation_only/probe',commands.append,1)

    def wait(condition):
        deadline=time.monotonic()+3.
        while not condition():
            if time.monotonic()>deadline:
                raise RuntimeError('sensor timeout')
            pool.spin_once(timeout_sec=.03)

    def send(pub,data,queue):
        if queue:
            raise ValueError('unexpected packet')
        msg=json.dumps(asdict(data),allow_nan=False)
        clock=time.monotonic()
        pub.publish(String(data=msg))
        wait(lambda:bool(queue))
        if time.monotonic()-clock>.5 or len(queue)!=1:
            raise ValueError('stale packet')
        return json.loads(queue.pop().data, parse_constant=_reject_json_constant)

    def image(track):
        cloud=PointCloud2()
        cloud.header.frame_id=track
        cloud.header.stamp=fixture.get_clock().now().to_msg()
        cloud.fields=[PointField(name=s,offset=i*4,datatype=7,count=1) for i,s in enumerate('xyz')]
        cloud.width=len(points)
        cloud.height=1
        cloud.point_step=12
        cloud.row_step=12*len(points)
        cloud.is_dense=True
        cloud.data=b''.join(struct.pack('<fff',*pt) for pt in points)
        camera.publish(cloud)
        wait(lambda:bool(clouds))
        packet=clouds.pop()
        stamp=packet.header.stamp
        if (packet.header.frame_id!=track or packet.height!=1 or packet.point_step!=12
                or packet.is_bigendian or not packet.is_dense or len(packet.data)!=packet.width*12
                or [(f.name,f.offset,f.datatype,f.count) for f in packet.fields]!=
                   [(s,i*4,7,1) for i,s in enumerate('xyz')]
                or not 0<=core.get_clock().now().nanoseconds-stamp.sec*10**9-stamp.nanosec<500_000_000):
            raise ValueError('unverified scan')
        return list(struct.iter_unpack('<fff',bytes(packet.data)))

    runs=[]
    try:
        wait(lambda:all(p.get_subscription_count()==1 for p in (camera,action,sensing)))
        if args.transfer:
            from transfer_lab import virtual_sources
            # Корпус получен только двухпальцевым захватом, без целевого облака.
            model=Concepts(virtual_sources())
            station=scan(secrets.token_hex(10),session,image(session))
            plant=Gripper(station,points,Insert.draw(args.insert),args.noise,args.transfer,args.fault)
            trial=Intelligence.transfer(station,args.transfer,args.order,model)
            while (q:=trial.next()) is not None:
                incoming=Request(**send(action,q,commands))
                packet=plant.sample(incoming)
                trial.observe(Packet(**send(sensing,packet,replies)))
            result=trial.result()
            verify(result,model)
            return dict(transport='ROS 2',hardware=False,runs=[result],model=model.summary())
        for i in range(args.cycles):
            key,track=secrets.token_hex(10),secrets.token_hex(8)
            observed=image(track)
            station=scan(key,track,observed)
            material=Insert.draw(args.insert)
            if args.replace and i:
                material=Insert(material.stiffness,1.48,material.curvature,material.compliance)
            plant=Cell(station,points,material,args.noise+i,args.fault)
            experiment=Intelligence.experiment(station,args.order+i,history=db,budget=args.budget)
            while True:
                q=experiment.next()
                if q is None:
                    break
                incoming=Request(**send(action,q,commands))
                measurement=plant.sample(incoming)
                experiment.observe(Measurement(**send(sensing,measurement,replies)))
            result=experiment.result()
            db.save(result)
            runs.append(result)
        return dict(transport='ROS 2',hardware=False,runs=runs)
    except (ValueError,RuntimeError) as err:
        return dict(transport='ROS 2',hardware=False,stopped=str(err),runs=runs)
    finally:
        pool.shutdown()
        fixture.destroy_node()
        core.destroy_node()
        rclpy.shutdown()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--cycles',type=int,choices=(1,2),default=1)
    parser.add_argument('--budget',type=int,default=64)
    parser.add_argument('--order',type=int,default=5542)
    parser.add_argument('--noise',type=int,default=7021)
    parser.add_argument('--insert',type=int,default=0)
    parser.add_argument('--replace',action='store_true')
    parser.add_argument('--fault',choices=('null','camera','permanent','changing','coupled','encoder','finger'))
    parser.add_argument('--transfer',choices=tuple(BODIES))
    args=parser.parse_args()
    if args.transfer and (args.cycles!=1 or args.replace or args.budget!=64):
        parser.error('Transfer has its own fixed protocol')
    if not args.transfer and args.fault in ('encoder','finger'):
        parser.error('This fault requires a virtual gripper')
    reply=run(args)
    print(json.dumps(reply,allow_nan=False))
    if 'stopped' in reply:
        sys.exit(2)
