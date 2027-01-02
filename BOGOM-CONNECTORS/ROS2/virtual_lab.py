# SPDX-License-Identifier: AGPL-3.0-only
"""Два ROS-узла только внутри одноразовой среды с единственным интерфейсом lo."""
from pathlib import Path
import argparse
import math
import hashlib
import json
import os
import secrets
import socket
import stat
import struct
import sys
import time

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path[:0]=[str(HERE)]+[str(ROOT/p) for p in
    ('BOGOM-CORE/v2','BOGOM-MEMORY/v2','BOGOM-ADAPT','BOGOM-MOTION','BOGOM-TOUCH','BOGOM-VISION','BOGOM-INTELLIGENCE')]
from observer import Reader,stamp_ns
from object_memory import Condition, HandlingSpec, ObjectView, ObjectHistory
from object_handling import require_virtual
from grip_monitor import GripMonitor
from sorting_task import sorting_plan
from body_skills import Body
from touch_stream import TouchStream
from virtual_pick import PickEvidence
from manipulation import Transfer
from intelligence import Intelligence
from object_learning import Reading
import study_fixture
from predict_grip import PredictGrip
from volume_match import clusters,bounds,VolumeMatch
from spatial_decoder import Decoder
from observed_device import inventory

# Стенд задаёт только устройство и размещение лотков. В сообщении камеры нет класса.
BINS={'left':(-.22,.19),'right':(.22,.19)}
AXES=('x','y','z','gap')
LIMITS=((-0.36,.36),(-.30,.30),(.005,.20),(0.,.12))

def description():
    nodes=['<robot name="virtual_gantry"><link name="base"/>']
    prev='base'
    for name,(low,high) in zip(AXES,LIMITS):
        nodes.append(f'<link name="{name}"/><joint name="{name}" type="prismatic">'
            f'<parent link="{prev}"/><child link="{name}"/>'
            f'<limit lower="{low}" upper="{high}" effort="5" velocity=".8"/></joint>')
        prev=name
    return ''.join(nodes)+'</robot>'

class Simulation:
    """Простая кинематика, захват между параллельными пальцами, стол в z=0."""
    def __init__(self,items):
        self.items=items
        self.hand=(0.,0.,.16,.11)
        self.held=None
        self.effort=0.
        self.force_ceiling=None

    def contact_gap(self,obj,request):
        # Идеальный ограничитель виртуального привода. Измеряется фактический
        # зазор, а не только ограниченное число в сообщении от датчика.
        if self.force_ceiling is None:
            raise ValueError('unarmed fixture')
        stiffness=obj['spring']
        depth=max(0.,obj['width']-request)
        # Второй закон контакта намеренно отличается от модели контроллера.
        curve=obj.get('curve',0.)
        if obj.get('jump') and depth>.00045:
            stiffness*=2.2
        demand=depth*stiffness*(1+curve*depth)
        self.effort=min(demand,self.force_ceiling)
        if demand>self.force_ceiling:
            ratio=self.force_ceiling/stiffness
            return obj['width']-2*ratio/(1+math.sqrt(1+4*curve*ratio))
        return request

    def points(self):
        for obj in self.items:
            x,y,z=obj['center']
            ratio=1-obj.get('strain',0.)/obj['width']
            for a,b,c in obj['local']:
                yield x+a*ratio,y+b,z+c

    def step(self,goal):
        x,y,z,gap=goal
        if self.held is not None:
            obj=self.held
            if gap>obj['width']+.005:
                obj['strain']=obj.get('max_depth',0.)*obj.get('residual',0.)
                self.held=None
                obj['center']=(x,y,obj['height']/2)
                self.effort=0.
            else:
                if not obj.get('jammed'):
                    obj['center']=(x,y,z)
                gap=self.contact_gap(obj,gap)
        elif gap<self.hand[3]:
            for obj in self.items:
                if math.dist((x,y,z),obj['center'])<.009 and gap<=obj['width']:
                    self.held=obj
                    gap=self.contact_gap(obj,gap)
                    break
        if self.held is not None and not self.held.get('no_strain'):
            depth=max(0.,self.held['width']-gap)
            peak=max(self.held.get('max_depth',0.),depth)
            self.held['max_depth']=peak
            self.held['strain']=max(depth,peak*self.held.get('residual',0.))
        self.hand=(x,y,z,gap)

def from_cloud(msg):
    if (msg.header.frame_id!='world' or msg.height!=1 or not 128<=msg.width<=65536
            or msg.is_bigendian or msg.point_step!=12 or msg.row_step!=12*msg.width
            or len(msg.data)!=msg.row_step or not msg.is_dense
            or [(f.name,f.offset,f.datatype,f.count) for f in msg.fields]!=[('x',0,7,1),('y',4,7,1),('z',8,7,1)]):
        raise ValueError('cloud frame or encoding')
    groups=clusters(list(struct.iter_unpack('<fff',bytes(msg.data))))
    if len(groups)!=2:raise ValueError('ambiguous scene')
    return groups

def view(matcher,scene,model,revision,tracks,clouds=None):
    # Стенд допускает ровно один экземпляр каждого класса. При совпадении
    # меток нельзя достоверно связать наблюдения до и после переноса.
    seen={}
    observed=time.monotonic_ns()
    for group in from_cloud(scene):
        hit=matcher.evidence([(x,z,-y) for x,y,z in group])
        if hit is None or hit[0] in seen:raise ValueError('need another view')
        key,distance,margin=hit
        extent=bounds(group)
        center=tuple((a+b)*.5 for a,b in extent)
        size=tuple(b-a for a,b in extent)
        if key not in tracks:
            tracks[key]=secrets.token_hex(8)
        if clouds is not None:
            clouds[tracks[key]]=tuple(group)
        seen[key]=ObjectView(model,key,tracks[key],revision,center,size,distance,margin,observed)
    return seen

def check_target(msg,session,seq,now):
    if (msg.header.frame_id!=f'{session}_{seq}' or tuple(msg.joint_names)!=AXES or len(msg.points)!=1
            or not 0<=now-stamp_ns(msg.header.stamp)<=250_000_000):
        raise ValueError('expired or replayed virtual request')
    point=msg.points[0]
    goal=tuple(point.positions)
    if (len(goal)!=4 or point.accelerations or point.velocities or point.effort
            or point.time_from_start.sec!=1 or point.time_from_start.nanosec!=0
            or any(not lo<=v<=hi for v,(lo,hi) in zip(goal,LIMITS))):
        raise ValueError('virtual limit')
    return goal

def load_object(path,x,y):
    # Наблюдение в координатах RGB-D без цветов. Смена вертикали Y на Z.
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
            raise ValueError('input type')
        raw=stream.read(max_bytes+1)
    if not 128*12<=len(raw)<=max_bytes:raise ValueError('input size')
    pts=list(struct.iter_unpack('<fff',raw))
    extent=bounds(pts)
    mid=[(a+b)/2 for a,b in extent]
    factor=.081/max(b-a for a,b in extent)
    points=[((a-mid[0])*factor,-(c-mid[2])*factor,(b-mid[1])*factor) for a,b,c in pts]
    width,height=[(extent[i][1]-extent[i][0])*factor for i in (0,1)]
    return dict(local=points,width=width,height=height,center=(x,y,height/2))

def run(folder,plan,swap=False,fault=None,*,memory=":memory:",reverse_springs=False,condition="solid",invert=False,
        policy="predictive",material="linear",exchange=False,resurface=False):
    if policy not in ("predictive","reactive") or material not in ("linear","elastic"):
        raise ValueError("invalid experiment")
    if {name for _,name in socket.if_nameindex()}!={'lo'} or not Path('/.dockerenv').exists():
        raise SystemExit('Use the isolated container without networking.')
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.qos import QoSProfile,DurabilityPolicy
    from std_msgs.msg import String
    from trajectory_msgs.msg import JointTrajectory,JointTrajectoryPoint
    from sensor_msgs.msg import JointState,PointCloud2,PointField
    model=hashlib.sha256((folder/'space3d.json').read_bytes()).hexdigest()
    reader_model=Decoder(folder/'space3d.json')
    matcher=VolumeMatch({key:reader_model.mesh(key)[0] for key in ('apple','pear')})
    objects=[load_object(folder/'a.xyz',-.12,-.12),load_object(folder/'b.xyz',.12,-.12)]
    # Жёсткость известна только симулятору. Контроллер видит зазор и датчик усилия.
    for obj,k in zip(objects,(480.,180.) if reverse_springs else (180.,480.)):
        obj['spring']=k
        obj['curve']=750. if material=='elastic' else 0.
    if fault=='jump':objects[0]['jump']=True
    if fault=='phantom':objects[0]['jammed']=True
    barriers=[]
    if fault in ('barrier','blocked'):
        height=.13 if fault=='barrier' else .21
        barriers.append(((.05,.035,height/2),(.025,.02,height)))
    if fault=='hard':objects[0]['spring']=8000.
    if fault=='soft':objects[0]['spring']=30.
    study_fixture.equip(objects,exchange,fault)
    if resurface:
        objects[0]['mu'],objects[1]['mu']=.84,.49
    simulator=Simulation(objects)
    if swap:
        for obj in objects:
            x,y,z=obj['center'];obj['center']=(-x,y,z)
    history=ObjectHistory(memory)
    tracks={}
    outcomes=[]
    pending=None
    revision=0
    rclpy.init(args=[])
    scope='/lab_'+secrets.token_hex(12)
    executor=SingleThreadedExecutor()
    def node(name):
        n=rclpy.create_node(name,namespace=scope,enable_rosout=False,start_parameter_services=False,use_global_arguments=False)
        executor.add_node(n)
        return n
    plant=node('virtual_device')
    client=node('bogom')
    reader=Reader(client)
    camera=[]
    clouds={}
    sensor_frames=[]
    pads=plant.create_publisher(JointState,'simulation_only/properties',1)
    client.create_subscription(JointState,'simulation_only/properties',sensor_frames.append,1)
    requests=[]
    seq=0
    received=0
    last_stamp=0
    def accept(msg):
        nonlocal received
        requests.append(check_target(msg,reader.session,received+1,plant.get_clock().now().nanoseconds))
        received+=1
    desc=plant.create_publisher(String,'robot_description',QoSProfile(depth=1,durability=DurabilityPolicy.TRANSIENT_LOCAL))
    joint=plant.create_publisher(JointState,'joint_states',10)
    eye=plant.create_publisher(PointCloud2,'points',1)
    client.create_subscription(PointCloud2,'points',camera.append,1)
    command=client.create_publisher(JointTrajectory,'simulation_only',1)
    plant.create_subscription(JointTrajectory,'simulation_only',accept,1)
    def wait(pred):
        end=time.monotonic()+3
        while not pred():
            if reader.error or time.monotonic()>end:raise RuntimeError(reader.error or 'timeout')
            executor.spin_once(timeout_sec=.03)
    def report():
        msg=JointState()
        msg.header.stamp=plant.get_clock().now().to_msg()
        msg.name=list(AXES)
        msg.position=list(simulator.hand)
        msg.effort=[0.,0.,0.,simulator.effort]
        joint.publish(msg)
        wait(lambda: reader.observer.sample is not None and
                     reader.observer.sample.stamp_ns==stamp_ns(msg.header.stamp))
        return reader.observer.fresh(time.monotonic_ns())
    def measure(study,mode,demand=0.):
        # Связь с одним измерением, треком, телом и режимом. Эталонные
        # параметры вставки не входят в сообщение и не передаются обучению.
        seq_no=study.sequence+1
        context=f'{reader.session}_{study.track}_{mode}_{seq_no}'
        frame=JointState()
        frame.header.frame_id=context
        frame.header.stamp=plant.get_clock().now().to_msg()
        f,mx,my,ds,*residual=study_fixture.measure(simulator,mode,study.center,demand,seq_no,fault)
        frame.name=['axis','moment_x','moment_y','pad_slide']
        if mode=='wrist':
            frame.name.append('support_z')
        frame.effort=[f,mx,my,0.,*residual]
        frame.position=[0.,0.,0.,ds]+[0.]*len(residual)
        sensor_frames.clear()
        pads.publish(frame)
        wait(lambda:bool(sensor_frames))
        sample=sensor_frames[0]
        if (sample.header.frame_id!=context or sample.name!=frame.name or len(sample.effort)!=len(frame.name) or
                len(sample.position)!=len(frame.name) or stamp_ns(sample.header.stamp)!=stamp_ns(frame.header.stamp)
                or not 0<=client.get_clock().now().nanoseconds-stamp_ns(sample.header.stamp)<250_000_000):
            raise ValueError('invalid property sensor frame')
        study.receive(Reading(reader.session,study.track,seq_no,mode,*sample.effort[:3],sample.position[3],
                              sample.effort[4] if mode=='wrist' else None))

    def observe():
        nonlocal last_stamp,revision
        camera.clear()
        cloud=PointCloud2()
        cloud.header.frame_id='world'
        cloud.header.stamp=plant.get_clock().now().to_msg()
        cloud.fields=[PointField(name=s,offset=i*4,datatype=7,count=1) for i,s in enumerate('xyz')]
        data=b''.join(struct.pack('<fff',*pt) for pt in simulator.points())
        cloud.width=len(data)//12
        cloud.height=1
        cloud.point_step=12
        cloud.row_step=len(data)
        cloud.is_dense=True
        cloud.data=data
        eye.publish(cloud)
        wait(lambda:bool(camera))
        when=stamp_ns(camera[0].header.stamp)
        if when<=last_stamp or not 0<=client.get_clock().now().nanoseconds-when<500_000_000:
            raise ValueError('stale vision')
        last_stamp=when
        revision+=1
        clouds.clear()
        return view(matcher,camera[0],model,revision,tracks,clouds)
    try:
        wait(lambda:all(p.get_subscription_count()==1 for p in (joint,desc,eye,command,pads)))
        desc.publish(String(data=description()))
        wait(lambda:reader.observer is not None)
        first=report()
        info=inventory(reader.observer,time.monotonic_ns(),True)
        body=Body('virtual',info['body'],reader.session)
        if info['command_ready'] or any(c['command_ready'] for c in info['channels']):raise ValueError('authority')
        tactile=TouchStream(body,'pads',max_gap_s=.5)
        step=0
        events=[]
        seen=observe()
        moves=[]
        for name,bin_key in plan:
            item=seen[name]
            center,width=item.center_m,item.size_m[0]
            # Внешний паспорт испытательного стенда. Из класса и размера
            # не выводим ни допустимое усилие, ни содержимое объекта.
            state=Condition(contents=condition, sealed=False if condition=='liquid' else None,
                            upright=False,source='fixture')
            spec=HandlingSpec(item,state,body.body_id,body.session,'sim-pads-v1',.60,.0028,
                              allow_inversion=False)
            if fault=='unknown':spec=None
            require_virtual(body,item,spec,time.monotonic_ns(),invert=invert)
            if invert:raise ValueError('no rotation axis')
            simulator.force_ceiling=spec.force_limit_n
            step_m,hints=history.cautious_step(spec,.00015)
            monitor=GripMonitor(spec,step_m)
            predictor=(PredictGrip(body,item,monitor,time.monotonic_ns(),history.responses(spec))
                       if policy=='predictive' else None)
            interaction=reader.interaction(item,spec.state)
            transfer=Transfer(body,spec,seen.values(),time.monotonic_ns(),interaction=interaction)
            study=None
            pending=(spec,monitor)
            held=None
            goal=BINS[bin_key]
            task=PickEvidence(body)
            start=reader.observer.fresh(time.monotonic_ns()).positions
            support=None if fault=='ledge' else 0.
            segments,height=transfer.plan(reader.observer.joints,start,goal,barriers,support,time.monotonic_ns())
            study=Intelligence.study_object(body,item,spec,clouds[item.track],history,time.monotonic_ns())
            for _ in range(3):
                measure(study,'support')
            transfer.expect('approach',center,0.,time.monotonic_ns())
            for phase,demand in segments:
                if phase in ('probe','lift','transfer','lower'):
                    if held is None:raise ValueError('no measured hold')
                    demand=(*demand[:3],held)
                if phase=='close':
                    if fault=='drift':
                        x,y,z=objects[0]['center']
                        objects[0]['center']=(x+.02,y,z)
                    fresh=observe()
                    transfer.observe(fresh.values(),time.monotonic_ns())
                    require_virtual(body,item,spec,time.monotonic_ns())
                before=reader.observer.fresh(time.monotonic_ns())
                if phase in ('probe','lift','transfer','lower','release'):
                    if phase=='release' and fault=='floor':support=-.05
                    transfer.expect(phase,demand[:3],support,time.monotonic_ns())
                if seq and not before.effort:raise ValueError('missing tactile feedback')
                seq+=1
                request=JointTrajectory()
                request.header.frame_id=f'{reader.session}_{seq}'
                request.header.stamp=client.get_clock().now().to_msg()
                request.joint_names=list(AXES)
                point=JointTrajectoryPoint(positions=list(demand))
                point.time_from_start.sec=1
                request.points=[point]
                if seq==2:
                    if fault=='replay':request.header.frame_id=f'{reader.session}_1'
                    if fault=='expired':request.header.stamp.sec-=2
                    if fault=='limit':request.points[0].positions[0]=1.7
                command.publish(request)
                wait(lambda:len(requests)==seq)
                # Перенос длится 30 тактов плюс два подтверждения.
                # Длительность закрытия зависит от показаний датчика.
                # Цель close задаёт границу хода. Локальный регулятор
                # останавливает сближение по усилию до исчерпания хода.
                feedback=before
                for k in range(1,129 if phase=='close' else 33):
                    alpha=min(k/30,1.)
                    nxt=tuple(a+(b-a)*alpha for a,b in zip(before.positions,requests[-1]))
                    if phase=='close':
                        gap=feedback.positions[-1]
                        next_gap=predictor.plan(gap) if predictor else monitor.next_gap(gap)
                        nxt=(*nxt[:3],max(demand[3],next_gap))
                    simulator.step(nxt)
                    if phase=='lift' and k==5:
                        if fault=='slip':simulator.effort=0.
                        if fault=='timeout':
                            time.sleep(.55)
                            reader.observer.fresh(time.monotonic_ns())
                    feedback=report()
                    if not feedback.effort:raise ValueError('missing tactile feedback')
                    if predictor and predictor.pending is not None:
                        predictor.feedback(feedback.positions[-1],feedback.effort[-1])
                    else:
                        monitor.read('lift' if phase=='probe' else phase,feedback.positions[-1],feedback.effort[-1])
                    step+=1
                    event=tactile.read(body,step,step/30,feedback.effort[-1])
                    if event:events.append(event['kind'])
                    if tactile.reason or (phase in ('probe','lift','transfer','lower') and not tactile.active):
                        raise ValueError('lost grip')
                    if phase=='close' and monitor.hold_gap is not None and tactile.active:
                        held=monitor.hold_gap
                        demand=(*demand[:3],held)
                        break
                if phase=='close' and held is None:raise ValueError('contact unconfirmed')
                if phase=='close':
                    compressed=observe()
                    study.contact(compressed[name],feedback.positions[-1],feedback.effort[-1])
                    while True:
                        pulse=study.next_probe()
                        if pulse is None:
                            break
                        measure(study,'shear',pulse)
                if phase!='probe':
                    task.observe(body,phase,feedback.positions,demand,tactile.active)
                if phase in ('probe','lift','transfer','lower','release'):
                    check=observe()
                    transfer.observe(check.values(),time.monotonic_ns())
                    if phase=='probe':
                        study.lifted(check[name],interaction)
                        for _ in range(3):
                            measure(study,'wrist')
                    if phase=='release':
                        study.released(check[name],interaction,clouds[item.track])
                        for _ in range(3):
                            measure(study,'settled')
            seen=observe()
            if any(abs(a-b)>.002 for a,b in zip(seen[name].size_m,item.size_m)):
                raise ValueError('object changed')
            verified=task.verify(body,seen[name].center_m,goal)
            if verified['skills']['grasp']!='confirmed' or verified['command_ready']:raise ValueError('grasp')
            forecast=transfer.summary(predictor)
            if study.stage!='complete':
                raise ValueError('missing object study')
            forecast['study']=study.report()
            history.record(spec,'placed',monitor.peak,monitor.compression,monitor.slope,forecast=forecast)
            pending=None
            outcomes.append(dict(code=item.code,track=item.track,model=model,
                                 size_mm=[round(x*1000,2) for x in item.size_m],
                                 match_distance=round(item.distance,4),margin=round(item.margin,4),
                                 prior_trials=hints,forecast=forecast,path_height_m=height,
                                 orientation='unchanged',**monitor.summary()))
            moves.append((name,bin_key,len(task.events)))
        if events!=['start','end']*2:raise ValueError('incomplete contact')
        if any(math.dist(seen[k].center_m[:2],BINS[side])>.025 for k,side,_ in moves):
            raise ValueError('unverified sorting')
        return dict(transport='ROS 2',fixture=True,joints=len(info['joints']),commands=seq,feedback=step,
                    contact_events=events,sorted=moves,objects=outcomes,swapped=swap,hardware=False)
    except (ValueError,RuntimeError) as error:
        if pending:
            spec,monitor=pending
            forecast=transfer.summary(predictor)
            if study is not None:
                forecast['study']=study.report()
            history.record(spec,str(error),monitor.peak,monitor.compression,monitor.slope,forecast=forecast)
            outcomes.append(dict(code=spec.view.code,stopped=str(error),forecast=forecast,**monitor.summary()))
        return dict(transport='ROS 2',fixture=True,stopped=str(error),commands_accepted=received,hardware=False,objects=outcomes)
    finally:
        history.close()
        executor.shutdown()
        client.destroy_node()
        plant.destroy_node()
        rclpy.shutdown()

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('--swap',action='store_true')
    parser.add_argument('--task',default='Положи яблоко в правую коробку, а грушу в левую коробку')
    parser.add_argument('--memory',default=':memory:')
    parser.add_argument('--reverse-springs',action='store_true')
    parser.add_argument('--invert',action='store_true')
    parser.add_argument('--condition',choices=('solid','empty','unknown','liquid'),default='solid')
    parser.add_argument('--resurface',action='store_true')
    parser.add_argument('--exchange',action='store_true')
    parser.add_argument('--policy',choices=('predictive','reactive'),default='predictive')
    parser.add_argument('--material',choices=('linear','elastic'),default='linear')
    parser.add_argument('--fault',choices=('support','assist','double','rock','edge','load','pad','vibration','slick','heavy','hidden','phantom','ledge','floor','jump','drift','barrier','blocked','hard','soft','unknown','slip','replay','expired','limit','timeout'))
    args=parser.parse_args()
    result=run(args.folder,sorting_plan(args.task),args.swap,args.fault,memory=args.memory,
               reverse_springs=args.reverse_springs,condition=args.condition,invert=args.invert,
               policy=args.policy,material=args.material,exchange=args.exchange,resurface=args.resurface)
    print(json.dumps(result, allow_nan=False))
    if 'stopped' in result:sys.exit(2)
