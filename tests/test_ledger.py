from concurrent.futures import ThreadPoolExecutor
import unittest

from rotorcue.console import Desk
from rotorcue.ledger import Book, check_links, recent_actions, snapshot
from tests.sample import model, temporary_desk


class TestLedger(unittest.TestCase):
    def setUp(self):
        self.desk, self.path = temporary_desk(self)
        self.book = self.desk.book
        candidate = model()
        self.desk.act('install', candidate)
        self.desk.act('activate', candidate)

    def test_restart_keeps_pending_frame_and_head(self):
        self.desk.act('begin', {'clip': 'left', 'sample': 9})
        restored = Desk(Book(self.path))
        self.assertEqual(restored.act('status', {})['live']['previous'], 9)
        tail = restored.act('continue', {'clip': 'left', 'sample': 1, 'frame': 1, 'final': True})
        self.assertEqual(tail['score'], '5')
        self.assertEqual(self.desk.act('status', {})['live'], None)

    def test_same_model_retry_does_not_add_journal_event(self):
        a = self.desk.act('history', {})
        self.desk.act('install', model(gain='4/8'))
        self.assertEqual(self.desk.act('history', {}), a)

    def test_bad_mutation_rolls_back_snapshot_and_history(self):
        initial = self.book.view()
        with self.assertRaisesRegex(RuntimeError, 'interrupted'):
            with self.book.edit('switch') as state:
                state['active'] = 'invented'
                raise RuntimeError('interrupted')
        self.assertEqual(initial, self.book.view())
        self.assertEqual(self.book.history(0, 100)['cursor'], 2)

    def test_concurrent_slot_claim_has_single_winner(self):
        def reserve(clip):
            station = Desk(Book(self.path))
            return station.act('begin', {'clip': clip, 'sample': 2})

        with ThreadPoolExecutor(2) as pool:
            output = list(pool.map(reserve, ['near', 'far']))
        self.assertEqual(sorted(row['state'] for row in output), ['central-review', 'local'])
        winner = next(row['clip'] for row in output if row['state'] == 'local')
        self.assertEqual(self.book.view()['live']['clip'], winner)

    def test_snapshot_and_cursor_are_consistent_for_old_cutoff(self):
        self.desk.act('begin', {'clip': 'case', 'sample': 4})
        first = self.book.history(0, 2)
        later = self.book.history(first['cursor'], 2)
        self.assertEqual([entry['action'] for entry in first['events']], ['install', 'activate'])
        self.assertEqual(later['events'][0]['action'], 'begin')
        self.assertIsNone(snapshot(self.book, through=2)['live_state'])
        self.assertEqual(snapshot(self.book)['live_state']['live']['clip'], 'case')
        self.assertEqual(recent_actions(self.book, 'case')['events'][0]['next_frame'], 1)

    def test_station_return_retry_uses_same_persisted_report(self):
        self.desk.act('begin', {'clip': 'case', 'sample': 4})
        self.desk.act('relay', {})
        issued = self.desk.act('ticket', {'clip': 'case'})
        test = dict(issued, frames=[{'frame': 1, 'sample': 8}])
        receipt = self.desk.act('register-review', test)
        self.assertEqual(receipt, Desk(Book(self.path)).act('register-review', test))
        self.assertEqual(self.desk.act('review', issued)['scores'][0]['score'], '6')
        self.assertEqual(self.desk.act('clip-reviews', {'clip': 'case'})['registered'], 1)
        self.assertEqual(check_links(self.book)['state'], 'consistent')
        with self.assertRaisesRegex(ValueError, 'different result'):
            self.desk.act('register-review', dict(test, frames=[{'frame': 1, 'sample': 2}]))

    def test_integrity_inspection_detects_orphaned_return(self):
        self.book.save_review({'ticket': 'orphan', 'clip': 'no-longer-here', 'review_frames': 2})
        result = check_links(self.book)
        self.assertEqual(result['issues'], [{'clip': 'no-longer-here', 'cause': 'review-without-referral'}])
        self.assertEqual(self.desk.act('durability', {})['database'], ['ok'])
