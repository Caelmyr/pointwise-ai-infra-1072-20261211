"""Compare arrived captures with the shift's reservation roster."""
from collections import defaultdict
from dataclasses import dataclass

from .capture import get, list_of, name, signed
from .shipment import Shipment


@dataclass(frozen=True)
class Reservation:
    capture: str
    recorder: str
    generation: str
    maximum_weight: int

    @classmethod
    def load(cls, source):
        return cls(name(get(source, 'capture'), 'reserved capture'),
                   name(get(source, 'recorder'), 'assigned recorder'),
                   name(get(source, 'generation'), 'generation'),
                   signed(get(source, 'maximum_weight'), 'reserved weight', 1, 2**31-1))


def docket(payload, shards):
    schedule = {}
    for details in list_of(payload, 'capture roster', 4096):
        reservation = Reservation.load(details)
        if schedule.setdefault(reservation.capture, reservation) != reservation:
            raise ValueError(f'conflicting reservation for {reservation.capture}')
    incoming = Shipment.load(shards)
    owners = defaultdict(set)
    for file in incoming.files:
        for captured in file.captures:
            owners[captured.capture].add(file.key)
    captures = {record.capture: record for record in incoming.captures}
    missing, ready, disputed = [], [], []
    for key, slot in sorted(schedule.items()):
        observed = captures.get(key)
        if observed is None:
            missing.append(key)
            continue
        problems = []
        if slot.recorder not in owners[key]:
            problems.append('recorder-not-present')
        if slot.generation != observed.generation:
            problems.append('generation-disagrees')
        if observed.weight > slot.maximum_weight:
            problems.append('weight-outside-roster')
        if observed.state != 'train':
            problems.append('scheduled-training-only')
        if problems:
            disputed.append({'capture': key, 'causes': problems, 'files': sorted(owners[key])})
        else:
            ready.append(key)
    return {'available': ready, 'awaited': missing, 'disputed': disputed,
            'unscheduled': sorted(captures.keys() - schedule.keys()), 'fingerprint': incoming.fingerprint}


def pickup(shards, requested, generation):
    generation = name(generation, 'generation')
    expected = [name(item, 'capture id') for item in list_of(requested, 'pickup list', 512)]
    if len(expected) != len(set(expected)):
        raise ValueError('duplicate capture in pickup list')
    shipment = Shipment.load(shards)
    available = {row.capture: row for row in shipment.captures}
    waiting, picked, unusable = [], [], []
    for key in expected:
        record = available.get(key)
        if record is None:
            waiting.append(key)
        elif record.generation != generation or record.state != 'train':
            unusable.append({'capture': key, 'generation': record.generation, 'state': record.state})
        else:
            picked.append(record.wire())
    return {'generation': generation, 'captures': picked, 'waiting': waiting, 'unusable': unusable,
            'original_fingerprint': shipment.fingerprint, 'complete': not (waiting or unusable)}
