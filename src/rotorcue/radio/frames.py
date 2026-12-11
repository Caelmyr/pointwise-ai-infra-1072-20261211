"""Score in-order vibration frames using the station's single history slot."""
from ..heads import active_head, load_head
from ..intake import get, list_of, name, signed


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
        referral = {
            'clip': clip,
            'head': head.key,
            'start_frame': 0,
            'preceding_sample': 0,
            'generation': head.generation,
            'reviews': 0,
            'initial_sample': sample,
        }
        state['relayed'].append(referral)
        return {'clip': clip, 'state': 'central-review', 'reason': 'history-busy',
                'initial_sample': sample, 'start_frame': 0}
    generation = head.generation
    state['live'] = {'clip': clip, 'head': head.key, 'previous': sample,
                     'generation': generation, 'next_frame': 1, 'reviews': 0}
    outcome = score(head, sample)
    state['live']['reviews'] += outcome['decision'] == 'review'
    return dict(outcome, clip=clip, state='local')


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
    head = active_head(state)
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
    order = {'clip': run['clip'], 'head': run['head'], 'start_frame': run['next_frame'],
             'preceding_sample': run['previous'], 'generation': run['generation'], 'reviews': run['reviews']}
    state['relayed'].append(order)
    state['live'] = None
    return order
