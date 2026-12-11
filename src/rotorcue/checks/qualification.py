"""Qualify a score head against independently supplied, complete witness clips."""
from dataclasses import dataclass
from fractions import Fraction

from ..heads import Head, exact
from ..intake import get, list_of, name, signed


@dataclass(frozen=True)
class Witness:
    identity: str
    samples: tuple[int, ...]
    expected: tuple[Fraction, ...]
    tolerance: Fraction

    @classmethod
    def load(cls, payload):
        wave = name(get(payload, 'clip'), 'witness clip')
        samples = list_of(get(payload, 'samples'), 'witness samples', 512)
        expected = list_of(get(payload, 'expected'), 'expected witness scores', 512)
        if not samples or len(samples) != len(expected):
            raise ValueError(f'incomplete witness {wave}')
        tolerance = exact(get(payload, 'tolerance'), 'witness tolerance', 0)
        return cls(wave, tuple(signed(value, 'sample') for value in samples),
                   tuple(exact(value, 'expected score') for value in expected), tolerance)


def measure(model, witness):
    previous = 0
    residuals = []
    for index, (sample, expected) in enumerate(zip(witness.samples, witness.expected, strict=True)):
        predicted = model.compute(sample, previous)
        error = predicted - expected
        acceptable = abs(error) <= witness.tolerance
        residuals.append({'frame': index, 'predicted': str(predicted), 'expected': str(expected),
                          'delta': str(error), 'pass': acceptable})
        previous = sample
    errors = [abs(Fraction(item['delta'])) for item in residuals]
    return {'clip': witness.identity, 'accepted': all(item['pass'] for item in residuals),
            'peak_error': str(max(errors)), 'frames': residuals}


def load_witnesses(items):
    by_key = {}
    for supplied in list_of(items, 'witness clips', 64):
        one = Witness.load(supplied)
        if by_key.setdefault(one.identity, one) != one:
            raise ValueError(f'conflicting witness {one.identity}')
    return tuple(by_key[key] for key in sorted(by_key))


def qualify(head_info, witnesses):
    model = head_info if isinstance(head_info, Head) else Head.load(head_info)
    observations = load_witnesses(witnesses)
    checks = [measure(model, witness) for witness in observations]
    return {'head': model.key, 'checks': checks,
            'state': 'unverified' if not checks else 'qualified' if all(row['accepted'] for row in checks) else 'rejected'}


def disagreement(left, right, witnesses):
    reports = []
    for record in load_witnesses(witnesses):
        former = measure(left, record)
        latest = measure(right, record)
        changes = []
        for a, b in zip(former['frames'], latest['frames'], strict=True):
            if a['pass'] != b['pass']:
                changes.append({'frame': a['frame'], 'from': a['pass'], 'to': b['pass'],
                                'former_score': a['predicted'], 'current_score': b['predicted']})
        reports.append({'clip': record.identity, 'changes': changes, 'former_pass': former['accepted'],
                        'current_pass': latest['accepted']})
    return {'from': left.key, 'to': right.key, 'replay': reports}


def station_clearance(candidate, witness_sets):
    """Report authorization independently for each confirmation station."""
    model = candidate if isinstance(candidate, Head) else Head.load(candidate)
    stations = {}
    known_clips = {}
    for definition in list_of(witness_sets, 'station suites', 64):
        key = name(get(definition, 'station'), 'witness station')
        if key in stations:
            raise ValueError(f'duplicate witness station {key}')
        records = load_witnesses(get(definition, 'witnesses'))
        for witness in records:
            owner = known_clips.setdefault(witness.identity, key)
            if owner != key:
                raise ValueError(f'witness {witness.identity} reused across stations')
        stations[key] = records
    results = []
    for station, expected in sorted(stations.items()):
        reports = [measure(model, witness) for witness in expected]
        passed = sum(report['accepted'] for report in reports)
        results.append({'station': station, 'passed': passed, 'witness_count': len(reports),
                        'state': 'qualified' if reports and passed == len(reports) else 'held',
                        'problems': [report['clip'] for report in reports if not report['accepted']]})
    return {'candidate': model.wire(), 'stations': results,
            'qualified': [result['station'] for result in results if result['state'] == 'qualified']}
