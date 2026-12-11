from fractions import Fraction
import unittest

from rotorcue.checks import disagreement, joint_band, margins, qualify, station_clearance
from rotorcue.heads import Head
from tests.sample import model, observation


class TestChecks(unittest.TestCase):
    def test_cold_witness_measures_actual_adjacent_frames(self):
        report = qualify(model(), [observation('success')])
        self.assertEqual(report['state'], 'qualified')
        scores = report['checks'][0]['frames']
        self.assertEqual([row['predicted'] for row in scores], ['2', '6'])
        self.assertEqual(report['checks'][0]['peak_error'], '0')

    def test_absence_of_independent_witnesses_is_unverified(self):
        self.assertEqual(qualify(model(), [])['state'], 'unverified')
        self.assertEqual(joint_band([]), {'clips': [], 'joint': None, 'state': 'unverified'})

    def test_bounds_count_and_conflicting_repeat_fail(self):
        witnessed = observation('physical')
        invalid = dict(witnessed, samples=[1])
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            qualify(model(), [invalid])
        with self.assertRaisesRegex(ValueError, 'conflicting witness'):
            qualify(model(), [witnessed, dict(witnessed, expected=['0', '0'])])
        self.assertEqual(len(qualify(model(), [witnessed, witnessed])['checks']), 1)

    def test_signed_witness_interval_and_exact_endpoint(self):
        witnessed = observation('negative', (-4,), ('-2',), '1')
        result = joint_band([witnessed])
        self.assertEqual(result['joint'], {'min': '1/4', 'max': '3/4'})
        self.assertEqual(qualify(model(gain='1/4'), [witnessed])['state'], 'qualified')
        self.assertEqual(qualify(model(gain='1/8'), [witnessed])['state'], 'rejected')

    def test_zero_predictor_cannot_satisfy_nonzero_witness(self):
        witnessed = observation('silent', (0,), ('-2',), '1')
        result = joint_band([witnessed])
        self.assertEqual(result['state'], 'incompatible')
        self.assertEqual(result['clips'][0]['conflict_frame'], 0)
        self.assertIsNone(result['joint'])

    def test_intersection_of_multiple_independent_witnesses(self):
        cases = [observation('stable', (8,), ('4',), '2'), observation('strict', (8,), ('5',), '1')]
        report = joint_band(cases)
        self.assertEqual(report['joint'], {'min': '1/2', 'max': '3/4'})
        assessed = margins(cases, Fraction(3, 8))['witnesses']
        self.assertEqual(assessed[0]['lower_margin'], '1/8')
        self.assertEqual(assessed[1]['below_by'], '1/8')

    def test_difference_records_changed_witness_frames(self):
        a = Head.load(model('old'))
        b = Head.load(model('new', gain='1'))
        drift = disagreement(a, b, [observation('cold')])['replay'][0]
        self.assertTrue(drift['former_pass'])
        self.assertFalse(drift['current_pass'])
        self.assertEqual([item['frame'] for item in drift['changes']], [0, 1])
        self.assertEqual(drift['changes'][1]['current_score'], '12')

    def test_witness_identity_cannot_certify_two_stations(self):
        obs = observation('cold')
        source = [{'station': 'east', 'witnesses': [obs]}, {'station': 'west', 'witnesses': [obs]}]
        with self.assertRaisesRegex(ValueError, 'reused'):
            station_clearance(model(), source)
        source[1]['witnesses'] = [observation('warm', (1,), ('1/2',))]
        self.assertEqual(station_clearance(model(), source)['qualified'], ['east', 'west'])
        source[0]['witnesses'] = []
        self.assertEqual(station_clearance(model(), source)['qualified'], ['west'])
