"""Contracts for recorder files and cutoff-owned calibration captures."""
from dataclasses import asdict, dataclass
import re

_NAME = re.compile(r'[A-Za-z0-9_.-]{1,72}\Z')


def name(value, label):
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        raise ValueError(f'invalid {label}')
    return value


def signed(value, label, low=-(2**63), high=2**63-1):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'invalid {label}')
    return value


def get(body, key):
    if not isinstance(body, dict) or key not in body:
        raise ValueError(f'missing {key}')
    return body[key]


def list_of(items, label, cap):
    if not isinstance(items, list) or len(items) > cap:
        raise ValueError(f'invalid {label}')
    return items


@dataclass(frozen=True, order=True)
class Capture:
    capture: str
    generation: str
    i: int
    q: int
    turn: int
    weight: int
    state: str

    @classmethod
    def load(cls, data):
        state = get(data, 'state')
        if state not in ('train', 'pad', 'witness'):
            raise ValueError('unknown capture state')
        i = signed(get(data, 'i'), 'in-phase')
        q = signed(get(data, 'q'), 'quadrature')
        return cls(name(get(data, 'capture'), 'capture id'),
                   name(get(data, 'generation'), 'generation'), i, q,
                   signed(get(data, 'turn'), 'quarter-turn', 0, 3),
                   signed(get(data, 'weight'), 'weight', 0 if state == 'pad' else 1, 2**31-1), state)

    def wire(self):
        return asdict(self)

    @property
    def energy(self):
        return self.i * self.i + self.q * self.q
