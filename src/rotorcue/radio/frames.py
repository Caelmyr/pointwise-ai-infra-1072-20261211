"""Score in-order vibration frames using the station's single history slot.

A long clip freezes the head record it started with.  Later activation switches,
process restarts or publication retries therefore cannot change the next frame
or its head identity.  The one local slot is claimed by the first long clip; the
shift policy here is ``newest-takes-slot``: an arriving long clip's first frame
moves to the central queue, the incumbent clip keeps the local slot and keeps
reading under its own frozen head, while the incoming clip is briefly complete
at the station and may be processed in full with the new head.  A hand-off
carries the exact original head, the next frame and the preceding reading, so
central replay never reads device-local state again.
"""
from ..heads import active_head, load_head
from ..intake import get, list_of, name, signed

SLOT_POLICY = 'newest-takes-slot'


def score(head, sample, previous=0):
    estimate = head.compute(sample, previous)
    return {'score': str(estimate), 'decision': head.classify(estimate), 'head': head.key}


def short(state, body):
    return score(active_head(state), get(body, 'sample'))


def simulate(state, body):
    head = load_head(state, body['head']) if 'head' in body else active_head(state)
    frames = list_of(get(body, 'samples'), 'short clip samples', 512)
    last = 0
    output = []
    for index, sample in enumerate(frames):
        output.append(dict(score(head, sample, last), frame=index))
        last = sample
    return {'frames': output, 'review': sum(item['decision'] == 'review' for item in output), 'head': head.key}


def referral_order(head, clip, start_frame, preceding, reviews, initial=None):
    order = {'clip': clip, 'head': head.key, 'head_fingerprint': head.wire()['fingerprint'],
             'head_record': head.wire(), 'start_frame': start_frame,
             'preceding_sample': preceding, 'generation': head.generation, 'reviews': reviews}
    if initial is not None:
        order['initial_sample'] = initial
    return order


def begin(state, body):
    clip = name(get(body, 'clip'), 'clip id')
    sample = signed(get(body, 'sample'), 'sample')
    run = state['live']
    if run is not None and run['clip'] == clip:
        raise ValueError('clip already using local history')
    if any(item['clip'] == clip for item in state['relayed']):
        return {'clip': clip, 'state': 'central-review', 'reason': 'already-referred'}
    head = active_head(state)
    if run is not None:
        order = referral_order(head, clip, 0, 0, 0, initial=sample)
        state['relayed'].append(order)
        return {'clip': clip, 'state': 'central-review', 'reason': 'history-busy',
                'policy': SLOT_POLICY, 'initial_sample': sample, 'start_frame': 0,
                'local': {'clip': run['clip'], 'head': run['head'],
                          'next_frame': run['next_frame'], 'outcome': 'continues-locally'},
                'central': {'clip': clip, 'head': head.key, 'start_frame': 0,
                            'outcome': 'moved-to-central'}}
    state['live'] = {'clip': clip, 'head': head.key, 'previous': sample,
                     'generation': head.generation, 'next_frame': 1, 'reviews': 0}
    outcome = score(load_head(state, head.key), sample)
    state['live']['reviews'] += outcome['decision'] == 'review'
    return dict(outcome, clip=clip, state='local', policy=SLOT_POLICY)


def proceed(state, body):
    clip = name(get(body, 'clip'), 'clip id')
    index = signed(get(body, 'frame'), 'frame', 1)
    sample = signed(get(body, 'sample'), 'sample')
    final = body.get('final', False)
    if type(final) is not bool:
        raise ValueError('invalid final flag')
    run = state['live']
    if run is None or run['clip'] != clip:
        return {'clip': clip, 'state': 'central-review'}
    if run['next_frame'] != index:
        raise ValueError('unexpected frame')
    head = load_head(state, run['head'])
    outcome = score(head, sample, run['previous'])
    run['reviews'] += outcome['decision'] == 'review'
    if final:
        state['live'] = None
    else:
        run['previous'] = sample
        run['next_frame'] += 1
    return dict(outcome, clip=clip, state='local', reviews=run['reviews'], frame=index, final=final)


def relay(state):
    run = state['live']
    if run is None:
        raise ValueError('no running clip')
    order = referral_order(load_head(state, run['head']), run['clip'], run['next_frame'],
                           run['previous'], run['reviews'])
    state['relayed'].append(order)
    state['live'] = None
    return dict(order, local={'clip': run['clip'], 'head': run['head'],
                              'outcome': 'moved-to-central'})


def continue_conflict(state, body):
    """Resolve a shift in which two long clips contend for the single local slot.

    The incumbent long clip already wrote its first frame and has its tail still
    unread; a new long clip's first frame also just arrived.  The shift policy is
    ``newest-takes-slot``: the incumbent keeps the local slot and continues under
    its frozen original head; the new clip's first frame is handed to the central
    queue under the now-active head.  The receipt names the actual destination of
    both fragments, and the new clip can be processed in full as a short clip.
    """
    run = state['live']
    if run is None:
        raise ValueError('no long clip holds the local slot')
    clip = name(get(body, 'clip'), 'clip id')
    sample = signed(get(body, 'sample'), 'sample')
    if clip == run['clip']:
        raise ValueError('clip already using local history')
    if any(item['clip'] == clip for item in state['relayed']):
        return {'clip': clip, 'state': 'central-review', 'reason': 'already-referred'}
    head = active_head(state)
    order = referral_order(head, clip, 0, 0, 0, initial=sample)
    state['relayed'].append(order)
    return {'policy': SLOT_POLICY,
            'local': {'clip': run['clip'], 'head': run['head'],
                      'next_frame': run['next_frame'], 'preceding_sample': run['previous'],
                      'outcome': 'continues-locally'},
            'central': {'clip': clip, 'head': head.key, 'start_frame': 0,
                        'initial_sample': sample, 'outcome': 'moved-to-central'},
            'short_ready': {'clip': clip, 'head': head.key, 'state': 'complete-at-station'}}
