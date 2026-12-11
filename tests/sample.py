"""Recorders and witness suites used across station tests."""
from pathlib import Path
from tempfile import TemporaryDirectory

from rotorcue.console import Desk
from rotorcue.console.live import capture
from rotorcue.ledger import Book


def record(key, *rows):
    return {'key': key, 'rows': list(rows)}


def observation(clip, readings=(4, 8), scores=('2', '6'), tolerance='0'):
    return {'clip': clip, 'samples': list(readings), 'expected': list(scores), 'tolerance': tolerance}


def model(key='home', gain='1/2', generation='bench-generation'):
    return {'head': key, 'gain': gain, 'generation': generation, 'threshold': '6'}


def temporary_desk(test):
    root = Path(test.enterContext(TemporaryDirectory()))
    path = root / 'desk.sqlite'
    return Desk(Book(path)), path
