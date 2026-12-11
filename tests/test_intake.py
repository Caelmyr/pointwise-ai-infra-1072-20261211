import unittest

from rotorcue.intake import Capture, Shipment, docket, revised
from tests.sample import capture, record


class TestIntake(unittest.TestCase):
    def test_fingerprint_canonical_across_recorder_partitions(self):
        a, b, c = capture('a'), capture('b', -4, 3, weight=2), capture('c', q=-1)
        left = Shipment.load([record('first', a, b), record('second', c)])
        right = Shipment.load([record('south', c, b), record('west', a, a), record('north', c)])
        self.assertEqual(left.fingerprint, right.fingerprint)
        self.assertEqual(right.receipt()['unique'], 3)
        self.assertEqual(right.receipt()['shared_across_files'], 1)
        self.assertEqual(right.reading('c')['files'], ['north', 'south'])

    def test_distinct_generation_on_same_capture_is_conflict(self):
        prior = capture('a')
        with self.assertRaisesRegex(ValueError, 'capture a conflicts'):
            Shipment.load([record('first', prior), record('second', dict(prior, generation='other'))])

    def test_conflicting_file_retransmit_refused(self):
        with self.assertRaisesRegex(ValueError, 'file first conflicts'):
            Shipment.load([record('first', capture('a')), record('first', capture('b'))])

    def test_matching_file_retransmit_and_order(self):
        a, b = capture('a'), capture('b')
        received = Shipment.load([record('first', a, b), record('first', b, a)])
        self.assertEqual(received.receipt()['retried_files'], 1)
        self.assertEqual(received.receipt()['files'][0]['states'], {'train': 2})

    def test_invalid_values_do_not_become_samples(self):
        cases = [dict(weight=0), dict(turn=4), dict(q=True), dict(i=2**63), dict(state='other'), dict(capture='a/b')]
        for changed in cases:
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                Capture.load(dict(capture('a'), **changed))
        self.assertEqual(Capture.load(capture('masked', state='pad', weight=0)).weight, 0)
        self.assertEqual(Capture.load(capture('minimum', i=-(2**63))).energy, (2**63)**2)

    def test_manifest_preserves_generation_and_source(self):
        source = [record('train', capture('a'), capture('b', state='witness')),
                  record('unused', capture('c', state='pad', generation='later'))]
        supply = Shipment.load(source)
        self.assertEqual(supply.by_generation(), {'bench-generation': {'train': 1, 'witness': 1}, 'later': {'pad': 1}})
        with self.assertRaisesRegex(ValueError, 'not found'):
            supply.reading('lost')

    def test_diff_tracks_dimensions_and_receiving(self):
        a = capture('a')
        before = [record('old', a, capture('b'))]
        after = [record('new', dict(a, turn=1, i=-2), capture('z'))]
        report = revised(before, after)
        self.assertEqual((report['added'], report['removed']), (['z'], ['b']))
        self.assertEqual(report['changed'][0]['fields'], ['i', 'turn'])
        self.assertEqual(report['changed'][0]['was'], {'i': 2, 'turn': 0})
        self.assertTrue(revised(before, [record('other', capture('b'), a)])['same_evidence'])

    def test_roster_explains_mismatch_jointly(self):
        plan = [{'capture': key, 'recorder': 'bench-A', 'generation': 'bench-generation', 'maximum_weight': 2}
                for key in ('accepted', 'wrong', 'pending')]
        shipments = [record('bench-A', capture('accepted'), capture('extra')),
                     record('bench-B', capture('wrong', weight=3, generation='earlier', state='witness'))]
        result = docket(plan, shipments)
        self.assertEqual(result['available'], ['accepted'])
        self.assertEqual(result['awaited'], ['pending'])
        self.assertEqual(result['unscheduled'], ['extra'])
        causes = ['recorder-not-present', 'generation-disagrees', 'weight-outside-roster', 'scheduled-training-only']
        self.assertEqual(result['disputed'], [{'capture': 'wrong', 'causes': causes, 'files': ['bench-B']}])
