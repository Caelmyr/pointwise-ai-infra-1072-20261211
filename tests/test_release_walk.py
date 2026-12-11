import json
import unittest

from rotorcue.console import Desk
from rotorcue.ledger import Book
from tests.sample import capture, model, observation, record, temporary_desk


class TestReleaseWalk(unittest.TestCase):
    def setUp(self):
        self.desk, self.path = temporary_desk(self)
        self.desk.act('install', model('incumbent'))
        self.desk.act('activate', {'head': 'incumbent'})

    def test_qualified_switch_rejects_bad_witness_without_journaling(self):
        self.desk.act('install', model('latest', '1'))
        previous = self.desk.act('history', {})
        body = {'head': 'latest', 'witnesses': [observation('bad')]}
        self.assertEqual(self.desk.act('activate-reviewed', body)['active'], 'incumbent')
        self.assertEqual(self.desk.act('history', {}), previous)
        body['witnesses'] = [observation('fit', scores=('4', '12'))]
        self.assertEqual(self.desk.act('activate-reviewed', body)['state'], 'activated')
        self.assertEqual(self.desk.act('short', {'sample': 4})['score'], '4')

    def test_referred_first_sample_survives_restart_and_drives_central_ticket(self):
        self.desk.act('begin', {'clip': 'local', 'sample': 4})
        self.desk.act('begin', {'clip': 'forwarded', 'sample': -4})
        restarted = Desk(Book(self.path))
        board = restarted.act('station-board', {})
        self.assertEqual(board['local']['clip'], 'local')
        self.assertEqual(board['to_review'], [{'clip': 'forwarded', 'head': 'incumbent', 'next_frame': 0}])
        invitation = restarted.act('ticket', {'clip': 'forwarded'})
        with self.assertRaisesRegex(ValueError, 'initial referral'):
            restarted.act('register-review', dict(invitation, frames=[{'frame': 0, 'sample': 4}]))
        permit = restarted.act('register-review', dict(invitation, frames=[{'frame': 0, 'sample': -4}]))
        self.assertEqual(restarted.act('review', permit)['scores'][0]['score'], '-2')
        self.assertEqual(restarted.act('station-board', {})['to_review'], [])
        self.assertEqual(restarted.act('station-board', {})['returns_registered'][0]['clip'], 'forwarded')

    def test_completed_tray_clears_previous_between_clips_while_live_slot_stays(self):
        self.desk.act('begin', {'clip': 'unfinished', 'sample': 50})
        payload = {'clips': [{'clip': 'a', 'samples': [4, 8]}, {'clip': 'z', 'samples': [-4]}]}
        report = self.desk.act('screen-tray', payload)
        self.assertEqual(report['held'], ['a'])
        self.assertEqual([row['peak'] for row in report['result']], ['6', '2'])
        self.assertEqual(self.desk.act('status', {})['live']['previous'], 50)
        self.desk.act('install', model('updated', '1'))
        comparison = self.desk.act('compare-tray', dict(payload, **{'from': 'incumbent', 'to': 'updated'}))
        self.assertEqual(comparison['changes'], [])
        payload['clips'][-1]['samples'] = [-9]
        comparison = self.desk.act('compare-tray', dict(payload, **{'from': 'incumbent', 'to': 'updated'}))
        self.assertEqual(comparison['changes'], [{'clip': 'z', 'additional': [0], 'cleared': []}])

    def test_saturated_tablet_fails_even_if_coefficient_is_precisely_encoded(self):
        b = {'head': 'incumbent', 'bits': 1, 'accumulator_bits': 4, 'maximum_error': '0',
             'witnesses': [observation('known')]}
        failed = self.desk.act('tablet-preflight', b)
        self.assertEqual(failed['clips'][0]['scores'][1]['problems'], ['arithmetic-overflow'])
        self.assertEqual(failed['state'], 'rejected')
        established = self.desk.act('tablet-image', dict(b, min_bits=0, max_bits=3, accumulator_bits=6))
        self.assertEqual(established['bits'], 1)
        self.assertEqual([row['state'] for row in established['checked']], ['rejected', 'ready'])

    def test_qualify_stop_if_continuous_check_requires_missing_recorder_turn(self):
        source = [record('south', capture('a', 8, 1, turn=1), capture('b', 2, 0, turn=0, weight=2))]
        rule = {'file': 'south', 'generation': 'bench-generation', 'minimum_weight': 2,
                'max_sample_energy': 25, 'expected_turns': [0, 1, 2]}
        first = self.desk.act('recorder-check', {'shards': source, 'settings': rule})
        self.assertEqual(first['supported'], [0])
        self.assertEqual(first['underweight'], [1, 2])
        self.assertEqual(first['clipped'][0]['reference'], [-1, 8])
        other = dict(rule, expected_turns=[0], max_sample_energy=100)
        report = self.desk.act('recorder-drift', {'shards': source, 'former': rule, 'current': other})
        self.assertEqual((report['former'], report['current']), ('hold', 'ready'))
        self.assertEqual(report['changes'][0]['carrier_change'], ['0', '0'])
        self.assertIsNone(report['changes'][2]['carrier_change'])

    def test_pickup_is_generation_strict_and_reusable_across_file_orders(self):
        rows = [capture('good'), capture('future', generation='later'), capture('padded', state='pad')]
        args = {'shards': [record('file', *rows)], 'captures': ['future', 'good', 'missing', 'padded'],
                'generation': 'bench-generation'}
        receipt = self.desk.act('pickup', args)
        self.assertEqual([row['capture'] for row in receipt['captures']], ['good'])
        self.assertEqual(receipt['waiting'], ['missing'])
        self.assertEqual([row['capture'] for row in receipt['unusable']], ['future', 'padded'])
        self.assertFalse(receipt['complete'])
        args['shards'] = [record('moved', *reversed(rows))]
        self.assertEqual(self.desk.act('pickup', args), receipt)

    def test_head_bundle_uses_same_identity_after_database_reopen(self):
        exported = self.desk.act('head-bundle', {'heads': ['incumbent']})
        cold = Desk(Book(self.path.with_name('spare.sqlite')))
        self.assertEqual(cold.act('import-head-bundle', {'bundle': exported})['added'], ['incumbent'])
        readback = Desk(cold.book).act('head-bundle', {'heads': ['incumbent']})
        self.assertEqual(json.loads(json.dumps(readback)), exported)
        self.assertIsNone(cold.act('status', {})['active'])
