"""Freeze a journal checkout for delivery to another maintenance desk."""
import json

from ..heads import digest
from ..intake import name, signed


def snapshot(book, through=None):
    cutoff = signed(through, 'end sequence', 0) if through is not None else 2**63 - 1
    with book.connection() as db, db:
        db.execute('BEGIN')
        events = db.execute('SELECT seq,name,detail FROM actions WHERE seq <= ? ORDER BY seq', (cutoff,)).fetchall()
        desk = db.execute('SELECT value FROM desk WHERE slot = 1').fetchone() if through is None else None
    sequence = [{'sequence': seq, 'action': action, 'state': json.loads(payload)} for seq, action, payload in events]
    bundle = {'events': sequence, 'live_state': json.loads(desk[0]) if desk else None}
    return dict(bundle, fingerprint=digest(bundle))


def reviews_for(book, clip, limit):
    clip = name(clip, 'clip')
    limit = signed(limit, 'review limit', 1, 100)
    with book.connection() as db:
        rows = db.execute('SELECT report FROM notes WHERE clip = ? ORDER BY ticket LIMIT ?', (clip, limit)).fetchall()
    reports = [json.loads(row[0]) for row in rows]
    return {'clip': clip, 'registered': len(reports), 'reviews': reports}


def durability(book):
    with book.connection() as db, db:
        db.execute('BEGIN')
        results = [message for message, in db.execute('PRAGMA quick_check')]
        seq = db.execute('SELECT coalesce(max(seq),0) FROM actions').fetchone()[0]
        count = db.execute('SELECT COUNT(*) FROM notes').fetchone()[0]
    return {'state': 'ready' if results == ['ok'] else 'attention',
            'last_sequence': seq, 'central_reviews': count, 'database': results}


def check_links(book):
    """Scan a one-transaction copy of the station's handoffs and recorded returns."""
    from ..heads import Head
    from .filebook import empty_station

    with book.connection() as db, db:
        db.execute('BEGIN')
        desk = db.execute('SELECT value FROM desk WHERE slot = 1').fetchone()
        received = db.execute('SELECT ticket,clip,report FROM notes ORDER BY clip,ticket').fetchall()
    state = json.loads(desk[0]) if desk else empty_station()
    issues = []
    found = set()
    for order in state['relayed']:
        clip = order['clip']
        if clip in found:
            issues.append({'clip': clip, 'cause': 'duplicate-referral'})
        found.add(clip)
    for identity, clip, raw in received:
        report = json.loads(raw)
        if report.get('ticket') != identity or report.get('clip') != clip:
            issues.append({'clip': clip, 'cause': 'mismatched-review-index'})
        elif clip not in found:
            issues.append({'clip': clip, 'cause': 'review-without-referral'})
    for key, data in sorted(state['heads'].items()):
        try:
            Head.recover(key, data)
        except (TypeError, ValueError):
            issues.append({'head': key, 'cause': 'head-fingerprint-mismatch'})
    return {'state': 'consistent' if not issues else 'attention', 'issues': issues,
            'checked_heads': len(state['heads']), 'checked_reviews': len(received)}


def recent_actions(book, identity, limit=20):
    clip = name(identity, 'clip')
    size = signed(limit, 'event count', 1, 100)
    output = []
    with book.connection() as db:
        batch = db.execute('SELECT seq,name,detail FROM actions ORDER BY seq DESC')
        for seq, call, raw in batch:
            info = json.loads(raw)
            if info['live'] != clip:
                continue
            output.append({'sequence': seq, 'action': call, 'head': info['active'],
                           'next_frame': info['next_frame']})
            if len(output) == size:
                break
    return {'clip': clip, 'events': output}


def station_board(book, limit=25):
    size = signed(limit, 'board size', 1, 100)
    with book.connection() as db, db:
        db.execute('BEGIN')
        row = db.execute('SELECT value FROM desk WHERE slot = 1').fetchone()
        notes = db.execute('SELECT clip, MAX(ticket) FROM notes GROUP BY clip').fetchall()
        newest = db.execute('SELECT seq,name,detail FROM actions ORDER BY seq DESC LIMIT ?', (size,)).fetchall()
    if row:
        state = json.loads(row[0])
    else:
        from .filebook import empty_station
        state = empty_station()
    received = dict(notes)
    open_queue = []
    closed_queue = []
    for referral in state['relayed']:
        clip = referral['clip']
        if clip in received:
            closed_queue.append({'clip': clip, 'ticket': received[clip], 'head': referral['head']})
        else:
            open_queue.append({'clip': clip, 'head': referral['head'], 'next_frame': referral['start_frame']})
    actions = []
    for seq, call, raw in newest:
        actions.append(dict(json.loads(raw), sequence=seq, action=call))
    return {'active': state['active'], 'local': state['live'], 'to_review': open_queue[:size],
            'returns_registered': closed_queue[:size], 'events': actions}
