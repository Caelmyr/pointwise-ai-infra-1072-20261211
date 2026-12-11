"""A recorder worksheet for independent shift checks before taking a head live."""
from fractions import Fraction

from ..intake import Shipment, get, list_of, name, signed
from .local import Energy, reference_axes


def check_recorder(shards, settings):
    key = name(get(settings, 'file'), 'recorder file')
    generation = name(get(settings, 'generation'), 'generation')
    minimum = signed(get(settings, 'minimum_weight'), 'minimum weight', 1)
    peak = signed(get(settings, 'max_sample_energy'), 'sample energy limit', 1)
    expected = list_of(get(settings, 'expected_turns'), 'expected turns', 4)
    requested = {signed(value, 'quarter-turn', 0, 3) for value in expected}
    if len(requested) != len(expected):
        raise ValueError('repeat in expected turns')
    incoming = Shipment.load(shards)
    file = next((item for item in incoming.files if item.key == key), None)
    if file is None:
        raise ValueError('unknown recorder file')
    selected = [row for row in file.captures if row.generation == generation and row.state == 'train']
    by_turn = [Energy.from_captures((row for row in selected if row.turn == turn), align=True) for turn in range(4)]
    small = sorted(turn for turn in requested if by_turn[turn].mass < minimum)
    clipped = []
    energy_weight = 0
    for row in selected:
        if row.energy > peak:
            energy_weight += row.weight
            i, q = reference_axes(row.i, row.q, row.turn)
            clipped.append({'capture': row.capture, 'turn': row.turn, 'reference': [i, q], 'energy': row.energy})
    return {'file': key, 'generation': generation,
            'supported': sorted(requested - set(small)), 'underweight': small,
            'clipped': clipped, 'clipped_weight': energy_weight,
            'quality': 'ready' if selected and not (small or clipped) else 'hold',
            'turns': [dict(item.as_stats(), quarter_turn=turn) for turn, item in enumerate(by_turn)]}


def change_window(shards, baseline, challenged):
    previous = check_recorder(shards, baseline)
    next_report = check_recorder(shards, challenged)
    report = []
    for before, after in zip(previous['turns'], next_report['turns'], strict=True):
        x = before['weight']
        y = after['weight']
        if x and y:
            values = [str(Fraction(after[label], y) - Fraction(before[label], x))
                      for label in ('i_sum', 'q_sum')]
            total = str(Fraction(after['power'], y) - Fraction(before['power'], x))
        else:
            values, total = None, None
        report.append({'turn': before['quarter_turn'], 'sample_mass_change': y - x,
                       'carrier_change': values, 'mean_energy_change': total})
    return {'former': previous['quality'], 'current': next_report['quality'], 'changes': report}
