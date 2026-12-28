# SPDX-License-Identifier: AGPL-3.0-only
"""Калибровка виртуальных тел и слепая проверка прогноза по двум сериям проб."""
from dataclasses import dataclass, asdict
from statistics import median
import math

from causal_study import Experiment, Measurement, Station, ERROR, finite
from experiment_memory import replay, encode


@dataclass(frozen=True)
class Body:
    # Независимые каналы усилия, упругость накладок, масштаб и ноль энкодера.
    shares: tuple
    gains: tuple
    pad_m_per_n: float
    ticks_per_m: float
    zero: float


BODIES = {
    'parallel': Body((.5,.5), (1.,1.), 0., 1., 0.),
    'tendon': Body((.5,.3,.2), (.64,.81,.94), .0017, 64000., 105.),
    'hand': Body((.5,.22,.16,.12), (.55,.78,.62,.71), .0023, 92500., 207.),
}
CALIBRATION = 'virtual-contact-pads/1'


@dataclass(frozen=True)
class Packet:
    body: str
    calibration: str
    effort: list
    encoder: float
    sensors: dict


def decode(packet, body):
    """Проверяем каждый палец, суммарную нагрузку, геометрию и обратимость."""
    if body not in BODIES or packet.body != body or packet.calibration != CALIBRATION:
        raise ValueError('unknown body calibration')
    b = BODIES[body]
    if (type(packet.effort) is not list or len(packet.effort) != len(b.gains)
            or not finite(packet.encoder) or not all(finite(v) and v > 0 for v in packet.effort)):
        raise ValueError('missing contact')
    forces = [v*g for v,g in zip(packet.effort,b.gains)]
    n = math.fsum(forces)
    if not finite(n) or any(abs(v-w*n) > 1e-6 for v,w in zip(forces,b.shares)):
        raise ValueError('unbalanced contact')
    gap = (packet.encoder-b.zero)/b.ticks_per_m + b.pad_m_per_n*n
    return Measurement(normal_n=n, gap_m=gap, **packet.sensors)


def geometry_key(station):
    return encode(station.key())


def medians(rows, cell):
    pairs = [q['values'] for q in rows if q['cell'] == cell]
    if len(pairs) < 4:
        raise ValueError('insufficient repetitions')
    for values,eps in zip(zip(*pairs),ERROR):
        if max(values)-min(values) > 2*eps:
            raise ValueError('unstable contact')
    return tuple(map(median,zip(*pairs)))


def features(rows):
    # Доступны только две слабые пробы с различными боковыми нагрузками.
    a,b = medians(rows,0),medians(rows,2)
    return (a[0],a[1],b[0],b[1],b[0]-a[0],b[1]-a[1])


def observation(station, rows, body):
    x = features(rows)
    low,high = medians(rows,2),medians(rows,3)
    y = tuple(b-a for a,b in zip(low,high))
    return dict(key=geometry_key(station), session=station.session, body=body, x=x, y=y)


def previous(report):
    """Опыт версии 20. Неполные, дрейфующие и противоречивые серии пропускаем."""
    verified = replay(report)
    if verified['status'] != 'complete':
        return None
    if any(v['status']=='inconclusive' for q in verified['comparisons']
           if q['factor']=='normal_n' and q['base']==2 for v in q['effects'].values()):
        return None
    try:
        return observation(Station(**verified['station']),verified['log'],'parallel')
    except ValueError:
        return None


class Transfer(Experiment):
    """Первая серия измеряет признаки. Вторая проверяет уже записанный прогноз."""
    def __init__(self, station, body, seed, model):
        if body not in BODIES:
            raise ValueError('unknown virtual body')
        super().__init__(station,seed,budget=16)
        self.body = body
        self.model = model
        self.prediction = None
        self.packets = []

    def choose(self,*,preview=False):
        if len(self.rows) >= 2:
            return False
        if preview:
            return True
        if not self.rows:
            return self.schedule(1,0,dict(stage='probe'))
        if self.prediction is None:
            self.stop('missing forecast')
        return self.schedule(0,2,dict(stage='test'))

    def observe(self, packet):
        try:
            super().observe(decode(packet,self.body))
            self.packets.append(asdict(packet))
            if len(self.log)==8:
                self.prediction = self.model.predict(features(self.log),geometry_key(self.station),self.body)
            elif len(self.log)==16:
                observation(self.station,self.log,self.body)
        except (ValueError,TypeError,KeyError,OverflowError):
            self.reason = self.reason or 'invalid body evidence'
            raise

    def result(self):
        if self.reason or len(self.log)!=16 or self.pending or self.queue:
            raise ValueError('unfinished transfer')
        data = observation(self.station,self.log,self.body)
        checks = []
        for i,p in enumerate(self.prediction):
            measured = self.rows[1]['effects'][p['outcome']]
            y = data['y'][i]
            status = 'abstained'
            if p['status']=='hypothesis':
                if measured['status']=='inconclusive':
                    status = 'unresolved'
                elif abs(y-p['estimate']) > p['tolerance'] or (y*p['estimate']<0 and
                        measured['status']!='below_resolution'):
                    status = 'contradicted'
                else:
                    status = 'consistent'
            checks.append(dict(status=status,observed=y,effect=measured['status']))
        return dict(schema='bogom.transfer/1',source='virtual',command_ready=False,
                    station=asdict(self.station),body=self.body,seed=self.seed,
                    forecast_after=8,prediction=self.prediction,checks=checks,packets=self.packets)
