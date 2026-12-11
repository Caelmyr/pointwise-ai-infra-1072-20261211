from fractions import Fraction
import unittest

from rotorcue.heads import (Head, accept_head_bundle, activate, add_head, cards, compare, exact,
                           inventory, proof_of_card, read_head_bundle)
from tests.sample import model


class TestHeads(unittest.TestCase):
    def setUp(self):
        self.state = {'heads': {}, 'active': None}

    def test_canonical_rational_is_idempotent(self):
        left = add_head(self.state, model(gain='2/4'))
        right = add_head(self.state, model(gain='1/2'))
        self.assertEqual(left, right)
        self.assertEqual(left['gain'], '1/2')
        self.assertEqual(Head.recover('home', left).gain, Fraction(1, 2))

    def test_models_do_not_accept_non_finite_or_float_wire_syntax(self):
        for text in ('-1/2', '0.5', '1e-3', '1/0', 'n/a', '2', 1):
            with self.subTest(text=text), self.assertRaises(ValueError):
                Head.load(model(gain=text))
        self.assertEqual(exact('+7/5', 'coefficient'), Fraction(7, 5))

    def test_active_identity_and_recovery_check_fingerprint(self):
        first = add_head(self.state, model())
        self.assertEqual(activate(self.state, 'home'), {'active': 'home'})
        with self.assertRaisesRegex(ValueError, 'corrupted'):
            Head.recover('home', dict(first, gain='1/4'))
        with self.assertRaisesRegex(ValueError, 'already exists'):
            add_head(self.state, model(gain='1/4'))

    def test_register_score_uses_signed_boundaries_and_threshold(self):
        spec = Head.load(model())
        self.assertEqual(spec.compute(-8, -4), -6)
        self.assertEqual(spec.classify(spec.compute(-8, -4)), 'review')
        self.assertEqual(spec.classify(spec.compute(-4, -4)), 'clear')

    def test_fixed_bit_budget_uses_even_ties(self):
        spec = Head.load(model(gain='5/8'))
        self.assertEqual(spec.fixed(2), {'units': 2, 'scale': 4, 'error': '-1/8'})
        with self.assertRaises(ValueError):
            spec.fixed(-1)

    def test_card_permission_binds_gain_and_precision(self):
        add_head(self.state, model(gain='2/3'))
        good, bad = cards(self.state, [{'head': 'home', 'bits': 2, 'maximum_error': '1/12'},
                                       {'head': 'home', 'bits': 2, 'maximum_error': '0'}])
        self.assertEqual(good['state'], 'ready')
        self.assertEqual(bad['state'], 'precision-refused')
        self.assertEqual(proof_of_card(self.state, good)['effective_gain'], '3/4')
        with self.assertRaisesRegex(ValueError, 'does not match'):
            proof_of_card(self.state, dict(good, generation='wrong'))

    def test_inventory_filter_and_model_delta(self):
        add_head(self.state, model('former', gain='1/4'))
        add_head(self.state, model('latest', gain='1/2', generation='later'))
        activate(self.state, 'latest')
        result = compare(self.state, 'former', 'latest')
        self.assertEqual(result['gain_change'], '1/4')
        self.assertFalse(result['same_generation'])
        filtered = inventory(self.state, 'later')
        self.assertEqual([item['head'] for item in filtered], ['latest'])
        self.assertTrue(filtered[0]['active'])

    def test_bundle_import_validates_all_before_applying_any(self):
        add_head(self.state, model('one'))
        add_head(self.state, model('two'))
        bundle = read_head_bundle(self.state, ['two', 'one'])
        compact = {'heads': {}, 'active': None}
        add_head(compact, model('two', gain='3/4'))
        with self.assertRaisesRegex(ValueError, 'existing head differs'):
            accept_head_bundle(compact, bundle)
        self.assertNotIn('one', compact['heads'])
        spare = {'heads': {}, 'active': None}
        self.assertEqual(accept_head_bundle(spare, bundle)['added'], ['one', 'two'])
        self.assertEqual(accept_head_bundle(spare, bundle)['retained'], ['one', 'two'])
        self.assertIsNone(spare['active'])
