"""Verify retransmissions and expose canonical calibration evidence."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json

from .capture import Capture, get, list_of, name


@dataclass(frozen=True)
class RecorderFile:
    key: str
    captures: tuple[Capture, ...]
    repeated: int

    @classmethod
    def load(cls, body):
        key = name(get(body, 'key'), 'recorder file')
        rows = list_of(get(body, 'rows'), 'file captures', 512)
        seen = {}
        for row in rows:
            capture = Capture.load(row)
            merge(seen, capture)
        return cls(key, tuple(sorted(seen.values())), len(rows) - len(seen))

    def manifest(self):
        tally = Counter(row.state for row in self.captures)
        return {'file': self.key, 'states': dict(sorted(tally.items())), 'retransmissions': self.repeated,
                'generations': sorted({row.generation for row in self.captures})}


def merge(seen, capture):
    if seen.setdefault(capture.capture, capture) != capture:
        raise ValueError(f'capture {capture.capture} conflicts')


@dataclass(frozen=True)
class Shipment:
    files: tuple[RecorderFile, ...]
    captures: tuple[Capture, ...]
    retransmitted_files: int

    @classmethod
    def load(cls, body):
        files, captures = {}, {}
        total = 0
        retries = 0
        for payload in list_of(body, 'recorder files', 128):
            file = RecorderFile.load(payload)
            total += len(payload['rows'])
            if total > 16384:
                raise ValueError('capture budget exceeded')
            previous = files.setdefault(file.key, file)
            if previous is not file:
                if previous.captures != file.captures:
                    raise ValueError(f'file {file.key} conflicts')
                retries += 1
            for capture in file.captures:
                merge(captures, capture)
        return cls(tuple(files[key] for key in sorted(files)), tuple(sorted(captures.values())), retries)

    @property
    def fingerprint(self):
        data = json.dumps([item.wire() for item in self.captures], sort_keys=True, separators=(',', ':'))
        return sha256(data.encode()).hexdigest()

    def receipt(self):
        manifests = [file.manifest() for file in self.files]
        states = Counter(capture.state for capture in self.captures)
        file_rows = sum(len(file.captures) for file in self.files)
        return {'files': manifests, 'fingerprint': self.fingerprint, 'states': dict(sorted(states.items())),
                'unique': len(self.captures), 'shared_across_files': file_rows - len(self.captures),
                'retried_files': self.retransmitted_files}

    def reading(self, identity):
        identity = name(identity, 'capture id')
        for item in self.captures:
            if item.capture == identity:
                sources = [file.key for file in self.files if item in file.captures]
                return {'capture': item.wire(), 'files': sources}
        raise ValueError('capture not found')

    def by_generation(self):
        groups = defaultdict(Counter)
        for item in self.captures:
            groups[item.generation][item.state] += 1
        return {key: dict(sorted(groups[key].items())) for key in sorted(groups)}


def revised(before, after):
    old, new = Shipment.load(before), Shipment.load(after)
    left = {item.capture: item for item in old.captures}
    right = {item.capture: item for item in new.captures}
    removed = sorted(left.keys() - right.keys())
    added = sorted(right.keys() - left.keys())
    changed = []
    for identity in sorted(left.keys() & right.keys()):
        previous, incoming = left[identity].wire(), right[identity].wire()
        fields = sorted(key for key in previous if previous[key] != incoming[key])
        if fields:
            changed.append({'capture': identity, 'fields': fields,
                            'was': {key: previous[key] for key in fields},
                            'now': {key: incoming[key] for key in fields}})
    return {'added': added, 'removed': removed, 'changed': changed,
            'same_evidence': old.fingerprint == new.fingerprint}
