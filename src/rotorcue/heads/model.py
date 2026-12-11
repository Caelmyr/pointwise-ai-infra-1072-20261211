"""Canonical score heads and fixed-point delivery to recording stations."""
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
import json
import re

from ..intake import get, name, signed

_RATIO = re.compile(r'[+-]?[0-9]{1,80}(/[0-9]{1,80})?\Z')


def exact(value, label, minimum=None, maximum=None):
    if not isinstance(value, str) or not _RATIO.fullmatch(value):
        raise ValueError(f'invalid exact {label}')
    try:
        value = Fraction(value)
    except ZeroDivisionError as exc:
        raise ValueError(f'invalid exact {label}') from exc
    if (minimum is not None and value < minimum) or (maximum is not None and value > maximum):
        raise ValueError(f'{label} out of range')
    return value


def digest(body):
    encoded = json.dumps(body, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('ascii')
    return sha256(encoded).hexdigest()


@dataclass(frozen=True)
class Head:
    key: str
    gain: Fraction
    generation: str
    threshold: Fraction

    @classmethod
    def load(cls, body):
        return cls(name(get(body, 'head'), 'head'), exact(get(body, 'gain'), 'gain', 0, 1),
                   name(body.get('generation', 'station'), 'generation'),
                   exact(body.get('threshold', '10'), 'threshold', 0))

    def wire(self):
        data = {'head': self.key, 'generation': self.generation,
                'gain': str(self.gain), 'threshold': str(self.threshold)}
        return dict(data, fingerprint=digest(data))

    @classmethod
    def recover(cls, key, stored):
        restored = cls.load(stored)
        if restored.key != key or restored.wire() != stored:
            raise ValueError('head record corrupted')
        return restored

    def compute(self, sample, previous=0):
        return self.gain * (signed(sample, 'sample') + signed(previous, 'previous sample'))

    def classify(self, value):
        return 'review' if abs(value) >= self.threshold else 'clear'

    def fixed(self, bits):
        width = signed(bits, 'fractional bits', 0, 48)
        scale = 1 << width
        count = round(scale * self.gain)
        return {'units': count, 'scale': scale, 'error': str(Fraction(count, scale) - self.gain)}
