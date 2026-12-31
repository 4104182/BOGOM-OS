# SPDX-License-Identifier: AGPL-3.0-only
"""Что изменилось на предмете именно из-за данной команды в изолированном мире."""
from copy import deepcopy
from dataclasses import asdict
from secrets import token_hex
from math import dist, fsum

from plan_evidence import digest
from world_intervention import Stand, trials, read_floor
from world_fixture import GATE
from surface_trace import decode
from world_model import ZERO, GOAL_TOLERANCE, delta, scale, label, vector

SCHEMA = 'bogom.virtual-influence/1'
# Один отсчёт основания округлён до 0,001 мм по каждой из трёх координат.
# Норма погрешности меньше 0,001 мм. В контрасте до четырёх отсчётов.
EPS = .001
DIRECT = {'command','drive','camera','encoder','front','imageScale','range','depthScale'}


class Hold(Exception):
    """Мир остаётся доступен для разбора. Следующий шаг запрещён."""


def fault(frame, reference, index, sources):
    if (type(frame) is not dict or set(frame) != {'target','other','hand','roots','step','attached'}
            or frame['attached'] is not True or type(frame['step']) is not int
            or frame['step'] != index or not vector(frame['hand'])):
        return 'unbound'
    roots = frame['roots']
    if (type(roots) is not list or not roots or not all(label(x) for x in roots)
            or 'floorFilm' in sources or set(roots) & (DIRECT | sources | {'floorFilm'})):
        return 'shared_origin'
    for name in ('target','other'):
        row = frame[name]
        if type(row) is not list or len(row)!=2 or not label(row[0]) or not vector(row[1]):
            return 'unbound'
        if reference and reference[name][0] != row[0]:
            return 'identity_changed'
    if frame['target'][0] == frame['other'][0]:
        return 'ambiguous_identity'
    if reference and roots != reference['roots']:
        return 'source_changed'
    return None


def location(frame, key):
    return frame['hand'] if key=='hand' else frame[key][1]


def camera_agrees(mark, scene):
    return (dist(mark['target'][1],scene.item.center)<=EPS and
            dist(mark['hand'],scene.hand.center)<=EPS)


def floor_check(trace,before,after,axis):
    """Сверяем направление и смещение соседа с независимым пороговым следом."""
    word=decode(trace)
    if word is None:
        return 'unbound_floor'
    move=fsum(x*y for x,y in zip(axis,delta(after['target'][1],before['target'][1])))
    other=dist(after['other'][1],before['other'][1])
    for bit,value in enumerate((-move,move,other)):
        pressed=bool(word & (1<<bit))
        if (pressed and value<GATE-2*EPS) or (not pressed and value>GATE+2*EPS):
            return 'floor_conflict'
    return None


def assess(raw, reference, sources, scene, index, signal):
    """Исполнение, изменение и причинное влияние оцениваются раздельно."""
    result = dict(status='unresolved', changed=None, affected=None,
                  target_motion_mm=None, effect_mm=None, background_mm=None)
    def stop(reason, status='unresolved'):
        return dict(result, status=status, reason=reason)
    before, actual = raw['before'],raw['after']
    factors = raw['factors']
    if (type(factors) is not list or len(factors)!=2 or
            not all(type(f) is float and .45<=f*sign<=.85 for f,sign in zip(factors,(1,-1)))):
        raise ValueError('invalid trial directions')
    programs = trials(signal,factors)
    if len(raw['controls']) != len(programs):
        raise ValueError('incomplete intervention')
    marks = {}
    for branch,(name,u,_) in zip(raw['controls'],programs):
        if branch['name']!=name or branch['signal']!=list(u):
            raise ValueError('changed trial')
        marks[name]=branch['marker']
    for frame in [actual,raw['passive'],*marks.values()]:
        issue=fault(frame,reference,index,sources)
        if issue:
            return stop(issue)
    def diff(a,b,key='target'):
        return delta(location(a,key),location(b,key))
    idle,free,rest=marks['idle'],marks['free'],marks['rest']
    motion=diff(actual,before)
    background=diff(idle,before)
    direct=diff(free,rest)
    caused=delta(diff(actual,idle),direct)
    result.update(target_motion_mm=list(motion),background_mm=list(background),
                  effect_mm=list(caused),changed=dist(motion,ZERO)>2*EPS,
                  other_motion_mm=list(diff(actual,before,'other')))
    # Прямая наводка от команды может существовать и с разомкнутой передачей.
    # Её нельзя приписать нагрузке даже при совпадении двух основных датчиков.
    if dist(direct,ZERO)>2*EPS or dist(diff(idle,rest),ZERO)>2*EPS:
        return stop('uncoupled_response')
    if any(dist(diff(m,idle,'other'),ZERO)>2*EPS for m in (actual,free,rest,marks['forward'],marks['reverse'])):
        result['affected']='other_or_multiple'
        return stop('other_moved','contradicted')
    if not camera_agrees(actual,scene):
        return stop('position_conflict','contradicted')
    arm=diff(actual,idle,'hand')
    if dist(arm,ZERO)<=2*EPS or dist(arm,diff(free,rest,'hand'))>4*EPS:
        return stop('transmission_unclear')
    if dist(caused,ZERO)<=4*EPS:
        return stop('background_only' if result['changed'] else 'no_effect')
    # Новые направления проверяют пропорциональность текущей передачи.
    # Старые коэффициенты модели здесь не считаются свидетельством.
    for name,f in zip(('forward','reverse'),factors):
        response=diff(marks[name],idle)
        if dist(diff(marks[name],idle,'hand'),scale(arm,f))>(2+2*abs(f))*EPS:
            # Как и при первичной калибровке, нелинейный привод не входит
            # в область применимости линейной модели этой ячейки.
            raise ValueError('inconsistent directional probes')
        if dist(response,ZERO)<=2*EPS or dist(response,scale(caused,f))>(2+4*abs(f))*EPS:
            return stop('challenge_failed')
    for sample,position in [(raw,actual),*((r,r['marker']) for r in raw['controls'])]:
        error=floor_check(sample['floor'],before,position,raw['axis'])
        if error:
            return stop(error,'contradicted' if error=='floor_conflict' else 'unresolved')
    if not (decode(raw['floor']) & 3):
        return stop('no_floor_motion')
    result['affected']='target'
    if not result['changed']:
        return stop('no_result')
    return dict(result,status='supported',reason=None)


class Monitor:
    """Решения воспроизводятся по первичным наблюдениям без доступа к механике."""
    def __init__(self,scope,sensor,record,lane=None,opening=None):
        self.scope=scope
        self.saved=None if record is None else record['influence']
        self.stand=Stand(scope,sensor) if self.saved is None else None
        self.initial=self.stand.sample() if self.stand else self.saved['initial']
        self.reference=self.initial
        self.rows=[]
        self.issue=None
        self.sources=set()
        self.pending=False
        self.blocked=None
        self.attached=self.stand.cell is not None if self.stand else self.saved['available']
        self.binding=(list(self.stand.cell.binding) if self.stand else self.saved['binding']) if self.attached else None

        # Новый канал включается при установке шкалы. Старые записи
        # воспроизводятся без неё, без повторного вызова датчиков.
        if lane is None and self.stand and self.stand.cell is not None:
            from world_reference import Lane
            lane=Lane(self.stand.cell)
        self.lane=lane
        if self.saved is not None:
            self.rail=self.saved.get('rail')
        elif lane is not None:
            if lane.cell is not self.stand.cell:
                raise ValueError('foreign lane')
            self.rail=(dict(token=opening['token'],roots=opening['rail']['roots'],
                            start=opening['marker']) if opening is not None else
                       dict(token=token_hex(12),roots=list(lane.sources),start=self.initial))
        else:
            self.rail=None

    def check_rail(self,entry,mark,phase):
        if self.rail is None:
            return
        from world_reference import rail_issue
        token=digest([self.rail['token'],entry['key'],phase])
        field='rail_'+phase
        if self.stand:
            try:
                read=deepcopy(self.lane.read(token))
            except InterruptedError:
                raise
            except OSError:
                read=None
        else:
            index=len(self.rows)-int(phase=='after')
            old=(self.saved['checks'][index] if index<len(self.saved['checks']) else self.saved['blocked'])
            read=old[field]
        entry[field]=read
        reason=rail_issue(read,token,mark,len(self.rows),self.sources)
        if reason:
            self.stop(reason)
        if read['roots']!=self.rail['roots']:
            self.stop('source_changed')

    def stop(self,reason):
        self.issue=reason
        raise Hold(reason)

    def verify_position(self,frame,scene):
        issue=fault(frame,self.reference,len(self.rows),self.sources)
        if issue:
            self.stop(issue)
        if not camera_agrees(frame,scene) or any(
                dist(location(frame,k),location(self.reference,k))>2*EPS for k in ('target','hand','other')):
            self.stop('changed_since_check')

    def check_scan(self,scene,reading):
        if reading.uncertainty:
            self.sources.update(reading.uncertainty['dependencies'])
        if not self.attached:
            return
        if not self.rows:
            issue=fault(self.initial,None,0,self.sources)
            if issue:
                self.stop(issue)
            s=self.scope
            if self.binding!=[s.session,s.body,s.tool,s.target,self.initial['target'][0],self.initial['other'][0]]:
                self.stop('identity_changed')
            if self.rail is not None and self.rail['start']!=self.initial:
                self.stop('identity_changed')
            self.verify_position(self.initial,scene)
        elif self.pending:
            entry=self.rows[-1]
            current=self.stand.sample() if self.stand else self.saved['checks'][len(self.rows)-1]['settled']
            entry['settled']=current
            self.verify_position(current,scene)
            trace=(read_floor(self.stand.cell) if self.stand else
                   self.saved['checks'][len(self.rows)-1]['settled_floor'])
            entry['settled_floor']=trace
            error=floor_check(trace,entry['raw']['before'],current,entry['raw']['axis'])
            if error or decode(trace)!=decode(entry['raw']['floor']):
                self.stop(error or 'changed_since_check')
            self.check_rail(entry,current,'after')
            entry['verified']=True
            self.pending=False

    def before(self,scene,signal,version,sequence):
        if not self.attached:
            return
        key=digest([asdict(self.scope),sequence,version,signal])
        n=len(self.rows)
        if self.stand:
            mark=self.stand.sample()
        else:
            entry=(self.saved['checks'][n] if n<len(self.saved['checks']) else self.saved['blocked'])
            if not entry:
                raise ValueError('missing influence window')
            if entry['key']!=key:
                raise ValueError('foreign influence window')
            mark=entry['raw']['before']
        self.blocked=dict(key=key,sequence=sequence,version=version,raw=dict(before=mark))
        self.verify_position(mark,scene)
        self.check_rail(self.blocked,mark,'before')
        self.rows.append(self.blocked)
        self.blocked=None

    def measure(self,q,sensor,entry):
        if q.mode!='advance' or not self.attached:
            return sensor(q)
        raw=self.rows[-1]['raw']
        # Выбор оси следует за прогнозом, до поступления сигнала от датчиков.
        predicted=entry['forecast']['item']
        size=dist(predicted,ZERO)
        if size<=EPS:
            raise ValueError('unobservable direction')
        axis=list(scale(predicted,1/size))
        if self.stand:
            raw.update(self.stand.prepare(q,axis))
        reading=sensor(q)
        if self.stand:
            raw['after']=self.stand.sample()
            raw['floor']=read_floor(self.stand.cell)
        else:
            saved=self.saved['checks'][len(self.rows)-1]['raw']
            if saved['axis']!=axis:
                raise ValueError('changed floor program')
            raw.update({k:saved[k] for k in ('after','controls','factors','passive','floor','axis')})
        return reading

    def after(self,scene,reading):
        if not self.attached:
            self.stop('no_independent_observer')
        if reading.uncertainty:
            self.sources.update(reading.uncertainty['dependencies'])
        entry=self.rows[-1]
        answer=assess(entry['raw'],self.reference,self.sources,scene,len(self.rows),reading.query.signal)
        entry['result']=answer
        if answer['status']!='supported':
            self.stop(answer['reason'])
        self.reference=entry['raw']['after']
        self.pending=True

    def report(self,state,steps):
        if self.issue:
            status=('contradicted' if self.rows and self.rows[-1].get('result',{}).get('status')=='contradicted'
                    else 'unresolved')
        elif not steps:
            status='no_action'
        elif self.pending or len(self.rows)!=len(steps):
            status='unresolved'
        else:
            status='supported'
        verified=sum(r.get('verified',False) for r in self.rows)
        goal_by_action=False
        goal_reason=None
        gain=passive_distance=None
        if status=='supported':
            passive=self.rows[-1]['raw']['passive']['target'][1]
            endpoint=self.reference['target'][1]
            gain=list(delta(endpoint,passive))
            passive_distance=dist(passive,self.scope.goal)
            if state=='reached':
                if dist(endpoint,self.scope.goal)+EPS>GOAL_TOLERANCE:
                    goal_reason='goal_margin'
                elif passive_distance+EPS<=GOAL_TOLERANCE:
                    goal_reason='goal_without_input'
                elif passive_distance-EPS<=GOAL_TOLERANCE:
                    goal_reason='goal_margin'
                else:
                    goal_by_action=True
        readings=[frame.get('floor') for entry in self.rows
                  for frame in [entry['raw'],*entry['raw']['controls']]]
        readings.extend(r.get('settled_floor') for r in self.rows)
        evidence=digest([asdict(self.scope),self.binding,self.initial,self.rows,self.blocked] +
                        ([self.rail] if self.rail is not None else []))
        return dict(schema=SCHEMA,available=self.attached,binding=self.binding,initial=self.initial,
                    checks=self.rows,blocked=self.blocked,evidence=evidence,
                    confirmed_steps=verified,status=status,reason=self.issue,
                    reached_by_action=goal_by_action,goal_reason=goal_reason,
                    difference_without_commands_mm=gain,passive_distance_mm=passive_distance,
                    floor_comparisons=sum(len(r) for r in readings if isinstance(r,list)),
                    branches=sum(1+len(r['raw']['controls']) for r in self.rows),
                    command_ready=False,hardware=False,
                    **({'rail':self.rail} if self.rail is not None else {}))
