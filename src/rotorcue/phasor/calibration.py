"""Exact coherent gain over one generation of rotated training captures."""
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction

from ..heads.model import digest
from ..intake import Shipment, name
from .local import Energy


def fit_shipment(incoming, generation):
    """Reduce a loaded shipment to one exact calibration gain.

    Only ``train`` records of the requested generation participate.  Recorder
    fragments are merged by the ordinary shipment contract, so split, order and
    exact retransmission cannot change the reported numbers.
    """
    generation = name(generation, 'generation')
    used = tuple(row for row in incoming.captures
                 if row.generation == generation and row.state == 'train')
    moment = Energy.from_captures(used, align=True)
    numerator = moment.x * moment.x + moment.y * moment.y
    denominator = moment.mass * moment.power
    if not moment.size:
        state = 'empty'
    elif not moment.power:
        state = 'quiet'
    else:
        state = 'active'
    sources = Counter()
    for file in incoming.files:
        for row in file.captures:
            if row.generation == generation and row.state == 'train':
                sources[row.capture] += 1
    return {
        'generation': generation,
        'state': state,
        'weight': moment.mass,
        'power': moment.power,
        'i_sum': moment.x,
        'q_sum': moment.y,
        'usable': moment.size,
        'numerator': numerator,
        'denominator': denominator,
        'gain': str(moment.gain) if moment.gain is not None else None,
        'turns': [sum(row.weight for row in used if row.turn == turn) for turn in range(4)],
        'shared_across_files': sum(sources.values()) - len(sources),
        # Identity of the rows that actually enter the reduction.  Padding,
        # held-out rows and other generations cannot make two otherwise equal
        # reductions look different.
        'fingerprint': digest([row.wire() for row in used]),
        'source_fingerprint': incoming.fingerprint,
    }


def coherent_fit(shards, generation):
    return fit_shipment(Shipment.load(shards), generation)
