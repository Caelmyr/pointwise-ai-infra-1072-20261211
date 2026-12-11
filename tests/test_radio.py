import unittest

from rotorcue.heads import activate, add_head
from rotorcue.radio import (begin, compare_return, proceed, reconcile, relay, review_scope, short,
                           simulate, ticket)
from tests.sample import model


class TestRadio(unittest.TestCase):
    def setUp(self):
        self.station = {'heads': {}, 'active': None, 'live': None, 'relayed': []}
        add_head(self.station, model())
        activate(self.station, 'home')

    def test_short_does_not_consume_existing_history_slot(self):
        lead = begin(self.station, {'clip': 'old', 'sample': 4})
        brief = short(self.station, {'sample': -13})
        self.assertEqual((lead['score'], brief['score']), ('2', '-13/2'))
        self.assertEqual(brief['decision'], 'review')
        self.assertEqual(self.station['live']['previous'], 4)

    def test_two_long_clips_cannot_use_same_history(self):
        first = begin(self.station, {'clip': 'first', 'sample': 4})
        other = begin(self.station, {'clip': 'second', 'sample': 6})
        self.assertEqual(first['state'], 'local')
        self.assertEqual(other['reason'], 'history-busy')
        self.assertEqual(self.station['live']['clip'], 'first')

    def test_frames_continue_in_order_then_release_slot(self):
        begin(self.station, {'clip': 'first', 'sample': 4})
        with self.assertRaisesRegex(ValueError, 'unexpected frame'):
            proceed(self.station, {'clip': 'first', 'sample': 10, 'frame': 2})
        self.assertEqual(self.station['live']['next_frame'], 1)
        case = {'clip': 'first', 'sample': 8, 'frame': 1, 'final': True}
        result = proceed(self.station, case)
        self.assertEqual(result['score'], '6')
        self.assertEqual(result['reviews'], 1)
        self.assertIsNone(self.station['live'])

    def test_positional_simulator_has_ephemeral_previous(self):
        info = simulate(self.station, {'samples': [4, 8, -8]})
        self.assertEqual([row['score'] for row in info['frames']], ['2', '6', '0'])
        self.assertEqual(info['review'], 1)
        self.assertIsNone(self.station['live'])

    def test_referred_clip_cannot_restart_locally(self):
        begin(self.station, {'clip': 'bearing', 'sample': 4})
        released = relay(self.station)
        self.assertEqual(released['preceding_sample'], 4)
        self.assertEqual(released['start_frame'], 1)
        reopened = begin(self.station, {'clip': 'bearing', 'sample': 0})
        self.assertEqual(reopened['reason'], 'already-referred')
        self.assertIsNone(self.station['live'])

    def test_central_referral_binds_scores_to_original_head(self):
        begin(self.station, {'clip': 'bearing', 'sample': 4})
        relay(self.station)
        issued = ticket(self.station, 'bearing')
        add_head(self.station, model('new', gain='1'))
        activate(self.station, 'new')
        data = dict(issued, frames=[{'frame': 1, 'sample': 8}, {'frame': 2, 'sample': 0}])
        read = reconcile(self.station, data)
        self.assertEqual([frame['score'] for frame in read['scores']], ['6', '4'])
        self.assertEqual(read['review_frames'], 1)
        with self.assertRaisesRegex(ValueError, 'does not match'):
            reconcile(self.station, dict(data, ticket='bad'))
        with self.assertRaisesRegex(ValueError, 'expected central frame 1'):
            reconcile(self.station, dict(data, frames=data['frames'][1:]))

    def test_central_disagreement_keeps_sign_and_missing_frames(self):
        begin(self.station, {'clip': 'bearing', 'sample': 4})
        relay(self.station)
        issued = ticket(self.station, 'bearing')
        data = dict(issued, frames=[{'frame': 1, 'sample': 8}, {'frame': 2, 'sample': 0}])
        out = compare_return(self.station, dict(data, reported=[{'frame': 1, 'score': '7'}, {'frame': 6, 'score': '9'}]))
        self.assertEqual(out['missing'], [2])
        self.assertEqual(out['unexpected'], [6])
        self.assertEqual(out['differences'][0]['signed_difference'], '1')
        self.assertFalse(out['agrees'])

    def test_referral_queue_preserves_arrival_order_across_pages(self):
        for key in ('first', 'next', 'last'):
            begin(self.station, {'clip': key, 'sample': 0})
            relay(self.station)
        page = review_scope(self.station, 'home', 0, 2)
        following = review_scope(self.station, None, page['next'], 2)
        self.assertEqual([row['referral']['clip'] for row in page['referrals']], ['first', 'next'])
        self.assertEqual([row['referral']['clip'] for row in following['referrals']], ['last'])
        self.assertIsNone(following['next'])
