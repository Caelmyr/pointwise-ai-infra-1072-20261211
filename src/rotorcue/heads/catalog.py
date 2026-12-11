"""Manage immutable heads, published identity and their export cards."""
from fractions import Fraction

from ..intake import get, list_of, name
from .model import Head, digest, exact


def load_head(state, identity):
    key = name(identity, 'head')
    if key not in state['heads']:
        raise ValueError('unknown head')
    return Head.recover(key, state['heads'][key])


def active_head(state):
    if state['active'] is None:
        raise ValueError('no active head')
    return load_head(state, state['active'])


def add_head(state, raw):
    model = Head.load(raw)
    stored = model.wire()
    if state['heads'].setdefault(model.key, stored) != stored:
        raise ValueError('head already exists')
    return stored


def activate(state, key):
    chosen = load_head(state, key)
    state['active'] = chosen.key
    return {'active': chosen.key}


def cards(state, requests):
    result = []
    for request in list_of(requests, 'head exports', 64):
        head = load_head(state, get(request, 'head'))
        fixed = head.fixed(get(request, 'bits'))
        precision = exact(request.get('maximum_error', '0'), 'error tolerance', 0)
        if abs(Fraction(fixed['error'])) > precision:
            result.append({'head': head.key, 'state': 'precision-refused', 'fixed': fixed})
            continue
        data = {'fixed': fixed, 'head': head.key, 'source': head.wire()['fingerprint'],
                'generation': head.generation}
        result.append(dict(data, state='ready', card=digest(data)))
    return result


def compare(state, former, current):
    a, b = load_head(state, former), load_head(state, current)
    return {'gain_change': str(b.gain - a.gain), 'threshold_change': str(b.threshold - a.threshold),
            'same_generation': a.generation == b.generation, 'previous': a.wire(), 'latest': b.wire()}


def inventory(state, generation=None):
    if generation is not None:
        generation = name(generation, 'generation')
    current = state['active']
    models = [load_head(state, key) for key in sorted(state['heads'])]
    return [dict(model.wire(), active=model.key == current) for model in models
            if generation is None or model.generation == generation]


def proof_of_card(state, payload):
    identity = get(payload, 'head')
    head = load_head(state, identity)
    fixed = get(payload, 'fixed')
    original_scale = get(fixed, 'scale')
    if type(original_scale) is not int or original_scale < 1 or original_scale & (original_scale - 1):
        raise ValueError('invalid delivery card scale')
    expected = head.fixed(original_scale.bit_length() - 1)
    data = {'fixed': expected, 'head': head.key, 'source': head.wire()['fingerprint'],
            'generation': head.generation}
    if payload != dict(data, state='ready', card=digest(data)):
        raise ValueError('delivery card does not match its installed model')
    return {'head': head.key, 'state': 'verified', 'effective_gain': str(Fraction(expected['units'], original_scale))}


def read_head_bundle(state, requested):
    stored = []
    visited = set()
    for key in list_of(requested, 'requested heads', 64):
        head = load_head(state, key)
        if key in visited:
            raise ValueError('duplicate head requested')
        visited.add(key)
        stored.append(head.wire())
    manifest = {'format': 'rotorcue-station-heads', 'heads': sorted(stored, key=lambda item: item['head'])}
    return dict(manifest, receipt=digest(manifest))


def accept_head_bundle(state, bundle):
    body = {key: get(bundle, key) for key in ('format', 'heads')}
    if body['format'] != 'rotorcue-station-heads' or get(bundle, 'receipt') != digest(body):
        raise ValueError('head bundle fingerprint mismatch')
    supplied = list_of(body['heads'], 'packed heads', 64)
    checked = {}
    for item in supplied:
        head = Head.recover(get(item, 'head'), item)
        if head.key in checked:
            raise ValueError('repeated head in bundle')
        checked[head.key] = head.wire()
    conflicts = sorted(key for key, item in checked.items() if key in state['heads'] and state['heads'][key] != item)
    if conflicts:
        raise ValueError(f'existing head differs: {conflicts[0]}')
    added = sorted(checked.keys() - state['heads'].keys())
    state['heads'].update(checked)
    return {'added': added, 'retained': sorted(checked.keys() - set(added)), 'active': state['active']}
