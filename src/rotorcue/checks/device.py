"""Preflight the actual fixed-point image used by an older screening tablet."""
from fractions import Fraction

from ..heads import exact, load_head
from ..intake import get, signed
from .qualification import load_witnesses


def tablet_preflight(state, requirement):
    head = load_head(state, get(requirement, 'head'))
    fixed = head.fixed(get(requirement, 'bits'))
    limit = exact(get(requirement, 'maximum_error'), 'register error', 0)
    accumulator = signed(get(requirement, 'accumulator_bits'), 'accumulator bits', 2, 96)
    min_register = -(1 << (accumulator - 1))
    max_register = -min_register - 1
    suites = load_witnesses(get(requirement, 'witnesses'))
    result = []
    for witness in suites:
        previous = 0
        scores = []
        failures = []
        for frame, sample in enumerate(witness.samples):
            register = (sample + previous) * fixed['units']
            predicted = Fraction(register, fixed['scale'])
            before = head.compute(sample, previous)
            expected = witness.expected[frame]
            drift = predicted - before
            reasons = []
            if not min_register <= register <= max_register:
                reasons.append('arithmetic-overflow')
            if abs(drift) > limit:
                reasons.append('serialized-gain-drift')
            if abs(predicted - expected) > witness.tolerance:
                reasons.append('witness-out-of-tolerance')
            if head.classify(predicted) != head.classify(before):
                reasons.append('decision-changed')
            if reasons:
                failures.append(frame)
            scores.append({'frame': frame, 'register': register, 'exact': str(before), 'tablet': str(predicted),
                           'drift': str(drift), 'problems': reasons})
            previous = sample
        result.append({'clip': witness.identity, 'scores': scores, 'failed_frames': failures})
    state = 'unverified' if not result else 'rejected' if any(row['failed_frames'] for row in result) else 'ready'
    return {'head': head.key, 'state': state, 'fixed': fixed, 'accumulator_range': [min_register, max_register],
            'clips': result}


def smallest_tablet_image(state, requirement):
    """Find the least storage precision meeting an independently tested tablet profile."""
    start = signed(get(requirement, 'min_bits'), 'minimum fractional bits', 0, 48)
    upper = signed(get(requirement, 'max_bits'), 'maximum fractional bits', start, 48)
    retained = []
    for width in range(start, upper + 1):
        compared = tablet_preflight(state, dict(requirement, bits=width))
        failed_clips = [item['clip'] for item in compared['clips'] if item['failed_frames']]
        retained.append({'bits': width, 'state': compared['state'], 'failed_clips': failed_clips})
        if compared['state'] == 'ready':
            return {'state': 'ready', 'bits': width, 'report': compared, 'checked': retained}
        if compared['state'] == 'unverified':
            return {'state': 'unverified', 'bits': None, 'checked': retained}
    return {'state': 'unavailable', 'bits': None, 'checked': retained}
