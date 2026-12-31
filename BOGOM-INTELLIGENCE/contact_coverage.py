# SPDX-License-Identifier: AGPL-3.0-only
"""Парное измерение среднего сжатия на конечной сетке участков с равными весами."""
from dataclasses import asdict
from fractions import Fraction
from math import inf, nextafter

from causal_study import ERROR, RESOLUTION, Experiment, Station
from contact_transfer import BODIES, CALIBRATION, Packet, decode, medians
from plan_evidence import digest
from world_model import label

# Область допустимого сжатия в виртуальной ячейке. На два образца приходятся
# две ошибки считывания. Суммы считаем до округления для вывода в мм.
MAXIMUM = Fraction('2.8')
TOLERANCE = Fraction(str(RESOLUTION[0]))
ERROR_MM = Fraction(str(ERROR[0])) + Fraction('0.000000001')
SCHEMA = 'bogom.contact-map/1'


def track(subject, site):
    return digest([SCHEMA, subject, site])


def mean_span(measurements, count):
    unseen = count - len(measurements)
    low = (sum(pair[0] for pair in measurements) - unseen*MAXIMUM) / count
    high = (sum(pair[1] for pair in measurements) + unseen*MAXIMUM) / count
    return low, high


def choice(lo, hi):
    # Первая минус вторая. Возвращаем индекс меньшего сжатия.
    return 0 if hi < -TOLERANCE else 1 if lo > TOLERANCE else None


def outward(lo, hi):
    return [nextafter(float(lo), -inf), nextafter(float(hi), inf)]


# Только для виртуального Gripper в указанной калибровке. Погрешности
# ограничены, независимость шума между повторениями не предполагается.
WIDTH_PROFILE = 'virtual-gripper-width/1'
ROUNDING_MM = Fraction(1,10**9)


class InconsistentWidths(ValueError):
    """Показания не совместимы с постоянной шириной в пределах допусков."""


def width_limits(observations):
    # Считаем в мм. Доли представленных чисел сохраняем до конца расчёта.
    lower, upper = [], []
    for value, error_um in observations:
        center = 1000 * Fraction(value)
        radius = Fraction(error_um,1000) + ROUNDING_MM
        lower.append(center-radius)
        upper.append(center+radius)
    lo, hi = max(lower), min(upper)
    if lo > hi:
        raise InconsistentWidths('incompatible width measurements')
    return lo, hi


def bounded_compression(log):
    loaded = [r['reading'] for r in log if r['cell']==3]
    if len(log)!=8 or len(loaded)!=4:
        raise ValueError('incomplete local measurements')
    rest = width_limits((r['reading']['initial_width_m'],2) for r in log)
    squeezed = width_limits((r[key],radius) for r in loaded
                            for key,radius in (('loaded_width_m',3),('gap_m',4)))
    lo = max(Fraction(0), rest[0]-squeezed[1])
    hi = min(MAXIMUM, rest[1]-squeezed[0])
    if lo > hi:
        raise InconsistentWidths('compression outside fixture bounds')
    return lo, hi


def local(body, station, acquire, *, profile=None):
    experiment = Experiment(station, 0, budget=8)
    experiment.schedule(0, 2, {'scope':'site'})
    packets = []
    for _ in range(8):
        request = experiment.next()
        packet = acquire(request)
        if type(packet) is not Packet:
            raise ValueError('missing gripper evidence')
        experiment.observe(decode(packet,body))
        packets.append(asdict(packet))
    # Четыре повтора на одной площадке не увеличивают число площадок.
    value = Fraction(medians(experiment.log,3)[0])
    if profile == WIDTH_PROFILE:
        return bounded_compression(experiment.log), packets
    return (max(Fraction(0),value-ERROR_MM),min(MAXIMUM,value+ERROR_MM)), packets


class Survey:
    """Из прошлого принимаем только перестановку адресов. Калибровка местная."""

    def __init__(self, session, body, subjects, sites, *, order=None):
        sites = tuple(sites)
        subjects = tuple(subjects)
        order = sites if order is None else tuple(order)
        if (body not in BODIES or not label(session) or len(subjects)!=2
                or not 1<=len(sites)<=64 or not all(label(s) for s in subjects+sites+order)
                or len(set(subjects))!=2 or len(set(sites))!=len(sites)
                or len(order)!=len(sites) or set(order)!=set(sites)):
            raise ValueError('ambiguous surface map')
        self.spec = dict(session=session,body=body,subjects=list(subjects),
                         sites=list(sites),order=list(order))
        self.spans = {}
        self.log = []
        self.attempts = 0
        self.failure = None
        self.failure_reason = None
        self.profile = None

    def next_site(self):
        if self.failure or len(self.log)==len(self.spec['sites']):
            return None
        span = mean_span(self.spans.values(),len(self.spec['sites']))
        if choice(*span) is not None:
            return None
        return self.spec['order'][len(self.log)]

    def measure(self, mount):
        self._measure(mount, replay=False)

    def _measure(self, mount, *, replay):
        site = self.next_site()
        if site is None:
            raise ValueError('survey closed')
        point = dict(site=site, samples=[])
        bounds = []
        try:
            for subject in self.spec['subjects']:
                station, acquire = mount(subject,site)
                if (type(station) is not Station or station.session!=self.spec['session']
                        or station.track!=track(subject,site)):
                    self.failure_reason = 'binding'
                    raise ValueError('wrong sample or site')
                if not replay:
                    from experiment_fixture import Gripper
                    driver = getattr(acquire,'__self__',None)
                    direct = type(driver) is Gripper and getattr(acquire,'__func__',None) is Gripper.sample
                    if direct and (driver.cell.station!=station or driver.body!=self.spec['body']):
                        self.failure_reason = 'binding'
                        raise ValueError('wrong station or body')
                    declared = WIDTH_PROFILE if direct else None
                    if not self.attempts:
                        self.profile = declared
                    if self.profile and declared != self.profile:
                        self.failure_reason = 'profile_changed'
                        raise ValueError('changed measurement profile')
                def reading(request):
                    self.attempts += 1
                    return acquire(request)
                bound, packets = local(self.spec['body'],station,reading,profile=self.profile)
                bounds.append(bound)
                point['samples'].append(dict(station=asdict(station),packets=packets))
        except InconsistentWidths:
            self.failure = site
            self.failure_reason = 'width_conflict'
            raise
        except (ValueError,TypeError,KeyError,OSError,ArithmeticError,StopIteration):
            self.failure = site
            raise
        a,b = bounds
        self.spans[site] = (a[0]-b[1],a[1]-b[0])
        self.log.append(point)

    def report(self):
        complete = len(self.log)==len(self.spec['sites'])
        span = mean_span(self.spans.values(),len(self.spec['sites']))
        answer = None if self.failure else choice(*span)
        # Следующей установке сообщаются лишь места различий, без знака и величин.
        order = sorted(self.spec['order'],key=lambda s:
                       -abs(sum(self.spans[s])) if s in self.spans else 1)
        evidence = dict(schema=SCHEMA, calibration=CALIBRATION, spec=self.spec, log=self.log)
        detail = {}
        if self.profile:
            evidence['profile'] = self.profile
            detail['measurement_profile'] = self.profile
        if self.failure:
            detail['failure_reason'] = self.failure_reason or 'untrusted_reading'
        return dict(scope='mean_on_declared_sites', quantity='compression_mm',
                    mean_difference_mm=outward(*span), choice=answer, complete=complete,
                    reason=('untrusted' if self.failure else None if answer is not None else
                            'insufficient_margin' if complete else 'unmeasured_sites'),
                    measured={s:dict(interval_mm=outward(*v),choice=choice(*v))
                              for s,v in self.spans.items()},
                    next_site=self.next_site(), order_hint=order, samples=self.attempts, failed_site=self.failure,
                    evidence=digest(evidence), command_ready=False, hardware=False, **detail)

    def archive(self):
        if self.failure:
            raise ValueError('incomplete evidence')
        from copy import deepcopy
        return deepcopy(dict(spec=self.spec,log=self.log,report=self.report()))

    @classmethod
    def resume(cls, archive):
        survey = cls(**archive['spec'])
        # Старые журналы содержат только условие прежней медианной оценки.
        survey.profile = archive['report'].get('measurement_profile')
        if survey.profile not in (None, WIDTH_PROFILE):
            raise ValueError('unknown measurement profile')
        for point in archive['log']:
            if point['site'] != survey.next_site():
                raise ValueError('wrong reading order')
            samples = iter(point['samples'])
            def reopen(subject,site):
                saved = next(samples)
                data = saved['station']
                station = Station(**dict(data,geometry=tuple(data['geometry'])))
                packets = iter(saved['packets'])
                return station,lambda q: Packet(**next(packets))
            survey._measure(reopen,replay=True)
        if digest(survey.archive())!=digest(archive):
            raise ValueError('changed survey')
        return survey
