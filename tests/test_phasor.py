from fractions import Fraction
import unittest

from rotorcue.intake import Capture
from rotorcue.phasor import compare_reports, detail, energy_bands, inspect, local_gain, predict_loss, residual_table
from rotorcue.phasor.local import Energy, reference_axes
from tests.sample import capture, record


class TestPhasor(unittest.TestCase):
    def test_four_right_angle_reference_changes_preserve_power(self):
        self.assertEqual([reference_axes(1, 2, turn) for turn in range(4)], [(1,2),(-2,1),(-1,-2),(2,-1)])
        for turn in range(4):
            adjusted = reference_axes(-5, 8, turn)
            self.assertEqual(sum(value**2 for value in adjusted), 89)

    def test_exact_rational_energy_at_large_coordinates(self):
        magnitude = 2**60
        rows = [Capture.load(capture('a', magnitude, 0)), Capture.load(capture('b', magnitude+1, 0))]
        report = Energy.from_captures(rows, align=True)
        self.assertEqual(report.x, 2*magnitude+1)
        self.assertEqual(report.gain, Fraction((2*magnitude+1)**2, 2*(magnitude**2+(magnitude+1)**2)))
        self.assertLess(report.gain, 1)

    def test_quiet_empty_and_valid_cancellation_are_distinct(self):
        empty = Energy.from_captures([]).as_stats()
        only_zero = Energy.from_captures([Capture.load(capture('quiet', 0))]).as_stats()
        opposition = [Capture.load(capture('a', 1)), Capture.load(capture('b', 1, turn=2))]
        observed = Energy.from_captures(opposition, align=True).as_stats()
        self.assertEqual([row['state'] for row in (empty, only_zero, observed)], ['empty', 'quiet', 'active'])
        self.assertEqual([row['gain'] for row in (empty, only_zero, observed)], [None, None, '0'])

    def test_excluded_capture_and_empty_padding_ignore_extremes(self):
        sample = capture('a', 4, -3, weight=2)
        extras = [capture('witness', 9000, state='witness'), capture('bad-slot', 9000, state='pad', weight=0)]
        shipments = [record('bench', sample, *extras)]
        total = inspect(shipments)[0]
        self.assertEqual(total, {'file': 'bench', 'weight': 2, 'power': 50})
        self.assertEqual(local_gain(shipments), Fraction(1))
        self.assertEqual(local_gain([record('empty', *extras)]), 0)

    def test_detail_keeps_recorder_generation_independent(self):
        old = capture('a', 1, turn=1)
        late = capture('b', -900, generation='later')
        report = detail([record('bench', old, late)], 'bench', 'bench-generation')
        self.assertEqual(report['directions'], [0, 1, 0, 0])
        self.assertEqual(report['stats']['q_sum'], 1)
        self.assertEqual(report['largest'], [{'capture': 'a', 'energy': 1}])

    def test_holdout_error_is_exact_and_missing_fit_visible(self):
        captures = [capture('x', 1, weight=2), capture('y', 2), capture('witness', 2, state='witness')]
        qualified = residual_table([record('bench', *captures)], 'bench', 'bench-generation', 0)
        self.assertEqual(qualified['results'], [{'capture': 'witness', 'state': 'drift', 'error': '4/9'}])
        missing = residual_table([record('bench', captures[-1])], 'bench', 'bench-generation', 1)
        self.assertEqual(missing['results'][0]['state'], 'unfitted')

    def test_recorder_comparison_accounts_for_reference_and_mass(self):
        a, b = capture('a', 3, -4, turn=1, weight=5), capture('b', 4, 4, turn=0)
        result = compare_reports([record('a', a), record('b', b)], 'a', 'b', 'bench-generation')
        self.assertEqual(result['change'], ['0', '1'])
        self.assertEqual(result['left']['weight'], 5)

    def test_leave_one_out_uses_other_capture_mass(self):
        a = capture('a', 5, weight=2)
        b = capture('b', 5, weight=1, turn=2)
        source = [record('main', a, b)]
        result = predict_loss(source, 'main', 'bench-generation')
        self.assertEqual(result['gain'], '1/9')
        self.assertEqual([x['delta'] for x in result['removals']], ['8/9', '8/9'])
        result = predict_loss([record('main', a)], 'main', 'bench-generation')
        self.assertIsNone(result['removals'][0]['gain'])

    def test_energy_bands_half_open_at_exact_cut(self):
        payload = [record('main', capture('z', 0), capture('a', 1), capture('b', 4))]
        bands = energy_bands(payload, 'main', 'bench-generation', [1, 16])
        self.assertEqual([entry['weight'] for entry in bands], [1, 1, 1])
        self.assertEqual([entry['power'] for entry in bands], [0, 1, 16])
        with self.assertRaisesRegex(ValueError, 'increase'):
            energy_bands(payload, 'main', 'bench-generation', [16, 1])
