"""Compare isolated recorder calibration and flag within-recorder drift."""
from fractions import Fraction

from ..intake import Shipment, name, signed
from .local import Energy, reference_axes


def residual_table(shards, key, generation, limit):
    files = Shipment.load(shards).files
    requested = name(key, 'file')
    generation = name(generation, 'generation')
    bound = signed(limit, 'error limit', 0)
    file = next((item for item in files if item.key == requested), None)
    if file is None:
        raise ValueError('unknown recorder file')
    scope = [row for row in file.captures if row.generation == generation]
    fitted = Energy.from_captures(scope, align=True)
    output = []
    for witness in scope:
        if witness.state != 'witness':
            continue
        if not fitted.mass:
            output.append({'capture': witness.capture, 'state': 'unfitted', 'error': None})
            continue
        i, q = reference_axes(witness.i, witness.q, witness.turn)
        x = i - Fraction(fitted.x, fitted.mass)
        y = q - Fraction(fitted.y, fitted.mass)
        error = x*x + y*y
        output.append({'capture': witness.capture, 'state': 'within' if error <= bound else 'drift',
                       'error': str(error)})
    return {'file': requested, 'generation': generation, 'results': output, 'fit_rows': fitted.size}


def compare_reports(shards, first, second, generation):
    available = {f.key: f for f in Shipment.load(shards).files}
    generation = name(generation, 'generation')
    results = []
    for identity in (first, second):
        identity = name(identity, 'file')
        if identity not in available:
            raise ValueError('unknown recorder file')
        scoped = [row for row in available[identity].captures if row.generation == generation]
        moment = Energy.from_captures(scoped, align=True)
        results.append(moment)
    left, right = results
    if left.mass and right.mass:
        shift = [str(Fraction(after, right.mass) - Fraction(before, left.mass))
                 for before, after in ((left.x, right.x), (left.y, right.y))]
    else:
        shift = None
    return {'change': shift, 'left': left.as_stats(), 'right': right.as_stats(), 'generation': generation}


def predict_loss(shards, key, generation):
    """Find recorder-local captures on which a phase estimate depends."""
    file = next((file for file in Shipment.load(shards).files if file.key == name(key, 'file')), None)
    if file is None:
        raise ValueError('unknown recorder file')
    generation = name(generation, 'generation')
    used = tuple(row for row in file.captures if row.generation == generation and row.state == 'train')
    baseline = Energy.from_captures(used, align=True)
    base_gain = baseline.gain
    candidates = []
    for row in used:
        ix, qx = reference_axes(row.i, row.q, row.turn)
        other = Energy(baseline.mass - row.weight, baseline.power - row.weight * row.energy,
                       baseline.x - row.weight * ix, baseline.y - row.weight * qx, baseline.size - 1)
        gain = other.gain
        delta = gain - base_gain if gain is not None and base_gain is not None else None
        candidates.append((row.capture, gain, delta))
    return {'file': file.key, 'gain': str(base_gain) if base_gain is not None else None,
            'removals': [{'capture': identity, 'gain': str(value) if value is not None else None,
                          'delta': str(delta) if delta is not None else None}
                         for identity, value, delta in candidates]}


def energy_bands(shards, key, generation, cuts):
    from bisect import bisect_right
    from ..intake import list_of

    boundaries = [signed(item, 'energy cut', 1) for item in list_of(cuts, 'band edges', 32)]
    if boundaries != sorted(set(boundaries)):
        raise ValueError('band edges must increase')
    lookup = {file.key: file for file in Shipment.load(shards).files}
    generation = name(generation, 'generation')
    key = name(key, 'file')
    if key not in lookup:
        raise ValueError('unknown recorder file')
    masses = [0] * (len(boundaries) + 1)
    total_power = [0] * len(masses)
    for capture in lookup[key].captures:
        if capture.generation == generation and capture.state == 'train':
            bucket = bisect_right(boundaries, capture.energy)
            masses[bucket] += capture.weight
            total_power[bucket] += capture.weight * capture.energy
    labels = [0, *boundaries, None]
    return [{'range': labels[i:i+2], 'weight': mass, 'power': total_power[i]}
            for i, mass in enumerate(masses)]
