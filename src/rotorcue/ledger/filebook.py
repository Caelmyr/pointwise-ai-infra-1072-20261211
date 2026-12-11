"""Keep the station snapshot and its command journal in one SQLite transaction."""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3

from ..intake import name, signed

_TABLES = '''
CREATE TABLE IF NOT EXISTS desk (slot INTEGER PRIMARY KEY CHECK (slot = 1), value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS actions (
  seq INTEGER PRIMARY KEY, name TEXT NOT NULL, detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notes (
  ticket TEXT PRIMARY KEY, clip TEXT NOT NULL, report TEXT NOT NULL
);
'''


def dump(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(',', ':'))


def empty_station():
    return {'heads': {}, 'active': None, 'live': None, 'relayed': [], 'releases': {}}


class Book:
    def __init__(self, path):
        self.path = Path(path)

    @contextmanager
    def connection(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=1)
        try:
            db.executescript(_TABLES)
            yield db
        finally:
            db.close()

    @contextmanager
    def edit(self, action=None):
        with self.connection() as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT value FROM desk WHERE slot = 1').fetchone()
            state = json.loads(row[0]) if row else empty_station()
            yield state
            value = dump(state)
            former = row[0] if row else dump(empty_station())
            if former == value:
                return
            db.execute('INSERT INTO desk VALUES (1, ?) ON CONFLICT(slot) DO UPDATE SET value = excluded.value', (value,))
            if action:
                self.log(db, action, state)

    @staticmethod
    def log(db, action, state):
        running = state['live']
        detail = {'active': state['active'], 'live': running['clip'] if running else None,
                  'next_frame': running['next_frame'] if running else None, 'referrals': len(state['relayed'])}
        db.execute('INSERT INTO actions(name,detail) VALUES (?,?)', (action, dump(detail)))

    def view(self):
        with self.connection() as db:
            row = db.execute('SELECT value FROM desk WHERE slot = 1').fetchone()
        return json.loads(row[0]) if row else empty_station()

    def history(self, cursor, limit):
        cursor = signed(cursor, 'journal cursor', 0)
        limit = signed(limit, 'journal limit', 1, 100)
        with self.connection() as db:
            rows = db.execute('SELECT seq,name,detail FROM actions WHERE seq > ? ORDER BY seq LIMIT ?',
                              (cursor, limit)).fetchall()
        return {'events': [dict(json.loads(raw), sequence=seq, action=action) for seq, action, raw in rows],
                'cursor': rows[-1][0] if rows else cursor}

    def save_review(self, report):
        key = name(report['ticket'], 'central ticket')
        clip = name(report['clip'], 'clip')
        raw = dump(report)
        with self.connection() as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT report FROM notes WHERE ticket = ?', (key,)).fetchone()
            if row and row[0] != raw:
                raise ValueError('different result already registered')
            if not row:
                db.execute('INSERT INTO notes VALUES (?,?,?)', (key, clip, raw))
        return {'clip': clip, 'ticket': key, 'review_frames': report['review_frames']}

    def individual_review(self, key):
        identity = name(key, 'central ticket')
        with self.connection() as db:
            row = db.execute('SELECT report FROM notes WHERE ticket = ?', (identity,)).fetchone()
        if row is None:
            raise ValueError('no registered review')
        return json.loads(row[0])
