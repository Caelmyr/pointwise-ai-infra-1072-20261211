"""Score a workstation tray of completed acoustic clips against one frozen head."""
from ..heads import active_head, load_head
from ..intake import get, list_of, name, signed


def batch_screen(state, body):
    model = load_head(state, body['head']) if 'head' in body else active_head(state)
    inventory = {}
    points = 0
    for raw in list_of(get(body, 'clips'), 'completed clips', 64):
        clip = name(get(raw, 'clip'), 'clip')
        samples = tuple(signed(item, 'sample') for item in list_of(get(raw, 'samples'), 'samples', 512))
        points += len(samples)
        if points > 8192 or not samples:
            raise ValueError('invalid completed clip budget')
        if inventory.setdefault(clip, samples) != samples:
            raise ValueError(f'clip {clip} has conflicting frames')
    outcomes = []
    for clip, samples in sorted(inventory.items()):
        previous = 0
        detected = []
        maximum = 0
        for offset, sample in enumerate(samples):
            value = model.compute(sample, previous)
            if abs(value) > maximum:
                maximum = abs(value)
            if model.classify(value) == 'review':
                detected.append(offset)
            previous = sample
        outcomes.append({'clip': clip, 'frames': len(samples), 'review_positions': detected,
                         'peak': str(maximum), 'decision': 'review' if detected else 'clear'})
    return {'head': model.key, 'result': outcomes,
            'held': [row['clip'] for row in outcomes if row['decision'] == 'review']}


def double_read(state, body):
    left = batch_screen(state, {'head': get(body, 'from'), 'clips': get(body, 'clips')})
    right = batch_screen(state, {'head': get(body, 'to'), 'clips': body['clips']})
    changes = []
    for former, next_clip in zip(left['result'], right['result'], strict=True):
        a, b = map(set, (former['review_positions'], next_clip['review_positions']))
        if a != b:
            changes.append({'clip': former['clip'], 'additional': sorted(b-a), 'cleared': sorted(a-b)})
    return {'from': left['head'], 'to': right['head'], 'changes': changes,
            'held_before': left['held'], 'held_after': right['held']}
