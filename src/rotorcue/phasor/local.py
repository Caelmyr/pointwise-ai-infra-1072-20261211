"""Legacy per-recorder reports and focused single-recorder checks."""
from dataclasses import dataclass
from fractions import Fraction

from ..intake import Shipment, name


def reference_axes(i, q, turn):
    """Apply the recorder's declared counterclockwise quarter-turn."""
    return ((i, q), (-q, i), (-i, -q), (q, -i))[turn]


@dataclass(frozen=True)
class Energy:
    mass: int = 0
    power: int = 0
    x: int = 0
    y: int = 0
    size: int = 0

    @classmethod
    def from_captures(cls, captures, align=False):
        mass, power, x, y, size = 0, 0, 0, 0, 0
        for row in captures:
            if row.state != 'train':
                continue
            i, q = reference_axes(row.i, row.q, row.turn) if align else (row.i, row.q)
            x += row.weight * i
            y += row.weight * q
            mass += row.weight
            power += row.weight * row.energy
            size += 1
        return cls(mass, power, x, y, size)

    @property
    def gain(self):
        if not self.mass or not self.power:
            return None
        return Fraction(self.x*self.x + self.y*self.y, self.mass*self.power)

    def as_stats(self):
        gain = self.gain
        return {'weight': self.mass, 'power': self.power, 'i_sum': self.x, 'q_sum': self.y,
                'usable': self.size, 'gain': str(gain) if gain is not None else None,
                'state': 'active' if gain is not None else ('quiet' if self.mass else 'empty')}


def inspect(shards):
    shipment = Shipment.load(shards)
    results = []
    for file in shipment.files:
        moment = Energy.from_captures(file.captures)
        results.append({'file': file.key, 'weight': moment.mass, 'power': moment.power})
    return results


def local_gain(shards):
    selected = Shipment.load(shards)
    combined = Fraction()
    total_mass = 0
    for file in selected.files:
        moment = Energy.from_captures(file.captures)
        gain = moment.gain
        if gain is not None:
            combined += gain * moment.mass
            total_mass += moment.mass
    return combined / total_mass if total_mass else Fraction()


def detail(shards, key, generation):
    selected = Shipment.load(shards)
    key = name(key, 'recorder file')
    generation = name(generation, 'generation')
    for file in selected.files:
        if file.key == key:
            captures = tuple(row for row in file.captures if row.generation == generation)
            train = [row for row in captures if row.state == 'train']
            directions = [sum(row.weight for row in train if row.turn == turn) for turn in range(4)]
            energies = sorted((row.energy, row.capture) for row in train)
            return {'file': key, 'generation': generation, 'directions': directions,
                    'stats': Energy.from_captures(captures, align=True).as_stats(),
                    'largest': [{'capture': identity, 'energy': power} for power, identity in reversed(energies[-5:])],
                    'held_out': sum(row.state == 'witness' for row in captures)}
    raise ValueError('unknown recorder file')
