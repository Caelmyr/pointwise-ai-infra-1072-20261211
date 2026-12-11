"""Prepare and validate central-review handoffs for unfinished long clips."""
from ..heads import digest, load_head
from ..intake import get, list_of, name, signed
from .frames import score


def ticket(state, clip):
    key = name(clip, 'referred clip')
    for handoff in state['relayed']:
        if handoff['clip'] == key:
            data = dict(handoff)
            data['head_fingerprint'] = load_head(state, data['head']).wire()['fingerprint']
            return {'referral': data, 'ticket': digest(data)}
    raise ValueError('no referral for clip')


def reconcile(state, body):
    portal = get(body, 'referral')
    issued = ticket(state, get(portal, 'clip'))
    if portal != issued['referral'] or get(body, 'ticket') != issued['ticket']:
        raise ValueError('referral does not match local handoff')
    frames = list_of(get(body, 'frames'), 'central frames', 512)
    if not frames:
        raise ValueError('empty central result')
    head = load_head(state, portal['head'])
    last = portal['preceding_sample']
    reports = []
    expected = portal['start_frame']
    for frame in frames:
        index = signed(get(frame, 'frame'), 'central frame', 0)
        if index != expected:
            raise ValueError(f'expected central frame {expected}')
        reading = signed(get(frame, 'sample'), 'central sample')
        if index == 0 and 'initial_sample' in portal and portal['initial_sample'] != reading:
            raise ValueError('central sample differs from the initial referral')
        reports.append(dict(score(head, reading, last), frame=index))
        last = reading
        expected += 1
    return {'clip': portal['clip'], 'ticket': issued['ticket'], 'scores': reports,
            'review_frames': portal['reviews'] + sum(row['decision'] == 'review' for row in reports)}


def backlog(state, head=None):
    if head is not None:
        load_head(state, head)
    reports = []
    for referral in state['relayed']:
        if head is None or referral['head'] == head:
            reports.append({'clip': referral['clip'], 'head': referral['head'],
                            'first_frame': referral['start_frame'], 'review_frames': referral['reviews']})
    return reports


def compare_return(state, body):
    """Verify that an operator's returned marks match a replay of the referral."""
    from ..heads import exact

    expected = reconcile(state, body)
    claims = list_of(get(body, 'reported'), 'central marks', 512)
    by_frame = {}
    for record in claims:
        frame = signed(get(record, 'frame'), 'reported frame', 0)
        estimate = exact(get(record, 'score'), 'reported score')
        if frame in by_frame and by_frame[frame] != estimate:
            raise ValueError(f'conflicting score at {frame}')
        by_frame[frame] = estimate
    unmatched = set(by_frame)
    missing, corrections = [], []
    for reference in expected['scores']:
        frame = reference['frame']
        if frame not in by_frame:
            missing.append(frame)
            continue
        unmatched.discard(frame)
        estimate = exact(reference['score'], 'reference score')
        if by_frame[frame] != estimate:
            corrections.append({'frame': frame, 'reported': str(by_frame[frame]),
                                'reference': reference['score'], 'signed_difference': str(by_frame[frame] - estimate)})
    return {'clip': expected['clip'], 'ticket': expected['ticket'], 'missing': missing,
            'unexpected': sorted(unmatched), 'differences': corrections,
            'agrees': not (missing or unmatched or corrections)}


def review_scope(state, head, first, limit):
    selected = None if head is None else load_head(state, head).key
    skip = signed(first, 'queue offset', 0)
    size = signed(limit, 'queue length', 1, 100)
    ready = [order for order in state['relayed'] if selected is None or order['head'] == selected]
    end = min(skip + size, len(ready))
    tickets = [ticket(state, order['clip']) for order in ready[skip:end]]
    return {'remaining': len(ready) - end, 'offset': skip, 'next': end if end < len(ready) else None,
            'referrals': tickets}
