"""Determine exact compatible gain ranges from qualification data."""
from dataclasses import dataclass
from fractions import Fraction

from .qualification import load_witnesses


@dataclass(frozen=True)
class Band:
    lower: Fraction = Fraction(0)
    upper: Fraction = Fraction(1)

    def intersect(self, lower, upper):
        return Band(max(self.lower, lower), min(self.upper, upper))

    @property
    def empty(self):
        return self.upper < self.lower

    def wire(self):
        return None if self.empty else {'min': str(self.lower), 'max': str(self.upper)}


def witness_band(witness):
    envelope = Band()
    previous = 0
    first_conflict = None
    for index, (sample, expected) in enumerate(zip(witness.samples, witness.expected, strict=True)):
        level = sample + previous
        previous = sample
        if level:
            a = (expected - witness.tolerance) / level
            b = (expected + witness.tolerance) / level
            envelope = envelope.intersect(min(a, b), max(a, b))
        elif abs(expected) > witness.tolerance:
            envelope = Band(Fraction(1), Fraction(0))
        if envelope.empty:
            first_conflict = index
            break
    return envelope, first_conflict


def joint_band(body):
    cases = load_witnesses(body)
    if not cases:
        return {'clips': [], 'joint': None, 'state': 'unverified'}
    reports = []
    joint = Band()
    for witness in cases:
        extent, conflict = witness_band(witness)
        joint = joint.intersect(extent.lower, extent.upper)
        reports.append({'clip': witness.identity, 'range': extent.wire(), 'conflict_frame': conflict})
    return {'clips': reports, 'joint': joint.wire(), 'state': 'incompatible' if joint.empty else 'eligible'}


def margins(payload, gain):
    rows = []
    for witness in load_witnesses(payload):
        shape, conflict = witness_band(witness)
        if shape.empty:
            result = {'state': 'impossible', 'below_by': None, 'above_by': None}
        elif gain < shape.lower:
            result = {'state': 'below-range', 'below_by': str(shape.lower - gain), 'above_by': None}
        elif gain > shape.upper:
            result = {'state': 'above-range', 'below_by': None, 'above_by': str(gain - shape.upper)}
        else:
            result = {'state': 'within-range', 'lower_margin': str(gain - shape.lower),
                      'upper_margin': str(shape.upper - gain)}
        rows.append(dict(result, clip=witness.identity, range=shape.wire(), conflict_frame=conflict))
    return {'gain': str(gain), 'witnesses': rows}
