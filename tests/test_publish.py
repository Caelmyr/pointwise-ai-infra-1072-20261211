from fractions import Fraction
import unittest

from rotorcue.console import Desk
from rotorcue.heads import Head
from rotorcue.ledger import Book
from rotorcue.phasor import coherent_fit
from tests.sample import capture, model, observation, record, temporary_desk

GEN = 'bench-generation'


def witness_readings(readings, gain, tolerance='0'):
    """Exact adjacent-frame expectations for one rational gain."""
    level = Fraction(gain)
    scores = []
    previous = 0
    for sample in readings:
        scores.append(str(level * (sample + previous)))
        previous = sample
    return observation('witness', readings, scores, tolerance)


class TestCoherentFit(unittest.TestCase):
    def test_exact_weight_axes_energy_and_reduced_gain(self):
        rows = [capture('a', 3, 4, weight=2, turn=1),
                capture('b', -1, 2, weight=1, turn=3),
                capture('pad', 99, 99, state='pad', weight=0),
                capture('held', 99, 99, state='witness'),
                capture('later', 99, 99, generation='later')]
        fit = coherent_fit([record('r', *rows)], GEN)
        # turn 1 maps (3,4) to (-4,3); turn 3 maps (-1,2) to (2,1).
        self.assertEqual((fit['i_sum'], fit['q_sum']), (2*(-4) + 1*2, 2*3 + 1*1))
        self.assertEqual(fit['weight'], 3)
        self.assertEqual(fit['power'], 2*25 + 5)
        self.assertEqual(fit['numerator'], (-6)**2 + 7**2)
        self.assertEqual(fit['denominator'], 3*55)
        self.assertEqual(Fraction(fit['gain']), Fraction(85, 165))
        self.assertEqual(fit['usable'], 2)
        self.assertEqual(fit['state'], 'active')

    def test_split_order_and_duplicate_retransmission_do_not_change_fit(self):
        rows = [capture('a', 2, 1, weight=1), capture('b', -3, 0, weight=2, turn=2),
                capture('c', 0, 4, weight=1, turn=3)]
        reference = coherent_fit([record('one', *rows)], GEN)
        shuffled = [record('west', rows[2], rows[0], rows[0]), record('east', rows[1]),
                    record('south', rows[1], rows[2])]
        self.assertEqual(coherent_fit(shuffled, GEN), dict(reference, shared_across_files=2))
        self.assertEqual(coherent_fit(shuffled, GEN)['shared_across_files'], 2)
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            coherent_fit([record('one', *rows),
                          record('two', dict(rows[0], turn=(rows[0]['turn'] + 1) % 4))], GEN)

    def test_empty_and_zero_energy_stop_cleanly_but_real_cancellation_is_zero(self):
        empty = coherent_fit([record('r', capture('w', 5, state='witness'))], GEN)
        self.assertEqual((empty['state'], empty['gain'], empty['usable']), ('empty', None, 0))
        quiet = coherent_fit([record('r', capture('q', 0, 0))], GEN)
        self.assertEqual((quiet['state'], quiet['gain']), ('quiet', None))
        against = [capture('x', 1, 0), capture('y', 1, 0, turn=2)]
        cancelled = coherent_fit([record('r', *against)], GEN)
        self.assertEqual((cancelled['state'], cancelled['gain']), ('active', '0'))
        self.assertEqual((cancelled['numerator'], cancelled['denominator']), (0, 4))


class TestPublishAndSlotPolicy(unittest.TestCase):
    def setUp(self):
        self.desk, self.path = temporary_desk(self)
        self.desk.act('install', model('old', '1/2'))
        self.desk.act('activate', {'head': 'old'})

    def publish(self, release, rows, gain, **extra):
        body = {'release': release, 'generation': GEN, 'shards': [record('shift', *rows)],
                'witnesses': [witness_readings((4, 8), gain)]}
        body.update(extra)
        return self.desk.act('publish', body)

    def test_publish_activates_qualified_head_and_reads_back_cross_process(self):
        rows = [capture('a', 2, 0, weight=1), capture('b', 2, 0, weight=1)]
        body = {'release': 'cal-1', 'generation': GEN, 'shards': [record('shift', *rows)],
                'witnesses': [witness_readings((4, 8), 1)]}
        decision = self.desk.act('publish', body)
        self.assertEqual(decision['state'], 'published')
        self.assertEqual(decision['head']['gain'], '1')
        self.assertEqual(decision['qualification']['state'], 'qualified')
        self.assertIn('evidence', decision)
        restarted = Desk(Book(self.path))
        readback = restarted.act('release', {'release': 'cal-1'})
        self.assertEqual(readback, decision)
        self.assertEqual(restarted.act('status', {})['active'], 'cal-1')
        self.assertEqual(restarted.act('short', {'sample': 4})['score'], '4')
        self.assertEqual(restarted.act('releases', {})['releases'][0]['state'], 'published')
        self.assertEqual(restarted.act('publish', body), decision)
        # A normal shift with a free slot starts the next long clip on the new head.
        self.assertEqual(restarted.act('begin', {'clip': 'next-shift', 'sample': 4})['head'], 'cal-1')

    def test_publish_retry_is_safe_and_conflicting_evidence_refused(self):
        rows = [capture('a', 2, 0, weight=1)]
        first = self.publish('cal-2', rows, 1)
        self.desk.act('begin', {'clip': 'old-tail', 'sample': 4})
        before = self.desk.book.view()
        self.assertEqual(self.publish('cal-2', rows, 1), first)
        self.assertEqual(self.desk.book.view(), before)
        with self.assertRaisesRegex(ValueError, 'conflicts in training-evidence'):
            self.publish('cal-2', [capture('a', 2, 0, weight=1, turn=2)], 1)
        with self.assertRaisesRegex(ValueError, 'conflicts in witness-clips'):
            self.desk.act('publish', {'release': 'cal-2', 'witnesses': [witness_readings((4, 8), '1/2')]})

    def test_split_and_duplicate_retransmission_of_same_publish_is_idempotent(self):
        rows = [capture('a', 2, 0, weight=1), capture('b', -2, 0, weight=1, turn=2)]
        body = {'release': 'cal-split', 'generation': GEN,
                'shards': [record('first', *rows)],
                'witnesses': [witness_readings((4, 8), 1)]}
        first = self.desk.act('publish', body)
        self.assertEqual(first['state'], 'published')
        moved = dict(body, shards=[record('west', rows[0], rows[1], rows[0]), record('east', rows[1])])
        self.assertEqual(self.desk.act('publish', moved), first)

    def test_refusal_leaves_active_slot_and_queue_untouched(self):
        self.desk.act('begin', {'clip': 'running', 'sample': 4})
        self.desk.act('begin', {'clip': 'forwarded', 'sample': 6})
        clean = {key: value for key, value in self.desk.book.view().items() if key != 'releases'}
        valid_rows = [capture('a', 2, 0)]
        bad = {'release': 'cal-3', 'generation': GEN, 'shards': [record('r', *valid_rows)],
               'witnesses': [witness_readings((4, 8), '1/2')]}
        refused = self.desk.act('publish', bad)
        self.assertEqual(refused['reason'], 'witness-rejected')
        self.assertEqual(refused['active'], 'old')
        self.assertEqual(self._untouched(), clean)
        self.assertEqual(self.desk.act('publish', dict(bad, release='cal-4', witnesses=[]))['reason'],
                         'no-witnesses')
        self.assertEqual(self._untouched(), clean)
        no_rows = dict(bad, release='cal-5', shards=[record('r', capture('only', 4, state='witness'))],
                       witnesses=[witness_readings((4, 8), 1)])
        self.assertEqual(self.desk.act('publish', no_rows)['reason'], 'no-training-records')
        quiet = dict(no_rows, release='cal-6', shards=[record('r', capture('zero', 0, 0))])
        self.assertEqual(self.desk.act('publish', quiet)['reason'], 'zero-total-energy')
        self.assertEqual(self._untouched(), clean)

    def _untouched(self):
        return {key: value for key, value in self.desk.book.view().items() if key != 'releases'}

    def test_phase_of_second_shard_changes_first_frame_score(self):
        same = [capture('a', 6, 0, weight=1), capture('b', 2, 0, weight=3)]
        turned = [capture('a', 6, 0, weight=1), capture('b', 2, 0, weight=3, turn=1)]
        straight = coherent_fit([record('s', *same)], GEN)
        rotated = coherent_fit([record('s', *turned)], GEN)
        self.assertEqual((straight['weight'], straight['power']), (rotated['weight'], rotated['power']))
        self.assertNotEqual(straight['gain'], rotated['gain'])
        self.assertEqual((straight['gain'], rotated['gain']), ('3/4', '3/8'))
        self.assertEqual(self.publish('cal-a', same, '3/4')['state'], 'published')
        self.assertEqual(self.desk.act('simulate', {'samples': [4]})['frames'][0]['score'], '3')
        self.assertEqual(self.publish('cal-b', turned, '3/8')['state'], 'published')
        self.assertEqual(self.desk.act('simulate', {'samples': [4]})['frames'][0]['score'], '3/2')

    def test_long_tail_keeps_original_head_and_policy_names_both_destinations(self):
        work = self.desk
        self.assertEqual(work.act('begin', {'clip': 'old-tail', 'sample': 4})['score'], '2')
        self.assertEqual(work.act('continue', {'clip': 'old-tail', 'frame': 1, 'sample': 8})['score'], '6')
        rows = [capture('a', 2, 0, weight=1)]
        self.assertEqual(self.publish('cal-new', rows, 1)['state'], 'published')
        restarted = Desk(Book(self.path))
        tail = restarted.act('continue', {'clip': 'old-tail', 'frame': 2, 'sample': 0})
        self.assertEqual((tail['score'], tail['head']), ('4', 'old'))
        receipt = restarted.act('continue-conflict', {'clip': 'new-head', 'sample': 8})
        self.assertEqual(receipt['policy'], 'newest-takes-slot')
        self.assertEqual(receipt['local'], {'clip': 'old-tail', 'head': 'old', 'next_frame': 3,
                                            'preceding_sample': 0, 'outcome': 'continues-locally'})
        self.assertEqual(receipt['central']['clip'], 'new-head')
        self.assertEqual((receipt['central']['head'], receipt['central']['start_frame']), ('cal-new', 0))
        self.assertEqual(receipt['central']['outcome'], 'moved-to-central')
        board = restarted.act('station-board', {})
        self.assertEqual(board['local']['clip'], 'old-tail')
        self.assertEqual([row['clip'] for row in board['to_review']], ['new-head'])
        permit = restarted.act('ticket', {'clip': 'new-head'})
        self.assertEqual(permit['referral']['head'], 'cal-new')
        self.assertEqual(permit['referral']['initial_sample'], 8)
        # The new clip is immediately scoreable in full under the new head.
        self.assertEqual([row['score'] for row in
                          restarted.act('simulate', {'samples': [4, 8]})['frames']], ['4', '12'])
        # Central replay continues the referred first frame under the frozen new head.
        cornered = restarted.act('register-review', dict(permit, frames=[{'frame': 0, 'sample': 8},
                                                                        {'frame': 1, 'sample': 0}]))
        self.assertEqual(restarted.act('review', cornered)['scores'][0]['score'], '8')

    def test_referred_tail_replays_under_original_head_after_switch(self):
        self.desk.act('begin', {'clip': 'old-tail', 'sample': 4})
        self.desk.act('continue', {'clip': 'old-tail', 'frame': 1, 'sample': 8})
        self.assertEqual(self.desk.act('relay', {})['preceding_sample'], 8)
        self.publish('cal-new', [capture('a', 2, 0, weight=1)], 1)
        restarted = Desk(Book(self.path))
        permit = restarted.act('ticket', {'clip': 'old-tail'})
        self.assertEqual(permit['referral']['head'], 'old')
        receipt = restarted.act('register-review', dict(permit, frames=[{'frame': 2, 'sample': 0}]))
        self.assertEqual(restarted.act('review', receipt)['scores'][0]['score'], '4')

    def test_publish_retry_does_not_reclaim_slot_or_duplicate_ticket(self):
        self.desk.act('begin', {'clip': 'old-tail', 'sample': 4})
        rows = [capture('a', 2, 0, weight=1)]
        body = {'release': 'cal-retry', 'generation': GEN, 'shards': [record('s', *rows)],
                'witnesses': [witness_readings((4, 8), 1)]}
        first = self.desk.act('publish', body)
        receipt = self.desk.act('continue-conflict', {'clip': 'new-head', 'sample': 8})
        snapshot = self.desk.book.view()
        self.assertEqual(self.desk.act('publish', body), first)
        self.assertEqual(self.desk.book.view(), snapshot)
        self.assertEqual(len(snapshot['relayed']), 1)
        self.assertEqual(snapshot['live']['clip'], 'old-tail')
        self.assertEqual(receipt['policy'], 'newest-takes-slot')

    def test_manual_install_and_short_still_work(self):
        self.desk.act('install', model('manual', '2/3'))
        self.assertEqual(self.desk.act('inventory', {})[0]['head'], 'manual')
        self.assertEqual(self.desk.act('activate', {'head': 'manual'}), {'active': 'manual'})
        self.assertEqual(self.desk.act('short', {'sample': 3})['score'], '2')

    def test_direct_old_and_new_heads_keep_frozen_tail_and_referral_identity(self):
        # Heads are handed over directly instead of through publish.
        self.desk.act('begin', {'clip': 'tail', 'sample': 4})
        self.desk.act('continue', {'clip': 'tail', 'frame': 1, 'sample': 8})
        self.desk.act('install', model('new', '1'))
        self.desk.act('activate', {'head': 'new'})
        self.assertEqual(self.desk.act('status', {})['active'], 'new')
        tail = self.desk.act('continue', {'clip': 'tail', 'frame': 2, 'sample': 0})
        self.assertEqual((tail['score'], tail['head']), ('4', 'old'))
        self.assertEqual(self.desk.act('relay', {})['head'], 'old')
        permit = self.desk.act('ticket', {'clip': 'tail'})
        self.assertEqual(permit['referral']['head'], 'old')
        restarted = Desk(Book(self.path))
        receipt = restarted.act('register-review', dict(permit, frames=[{'frame': 3, 'sample': 0}]))
        self.assertEqual(restarted.act('review', receipt)['scores'][0]['score'], '0')
        # With the slot free, the next long clip starts on the current head.
        self.assertEqual(restarted.act('begin', {'clip': 'next', 'sample': 2})['head'], 'new')
        # A busier shift can still process a complete short clip right away.
        self.assertEqual(restarted.act('simulate', {'samples': [4]})['frames'][0]['score'], '4')


if __name__ == '__main__':
    unittest.main()
