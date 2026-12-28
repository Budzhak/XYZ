# -*- coding: utf-8 -*-
"""Парные проверки для CPython 3 и IronPython 2.7. Запуск python -B test_roof_picker.py."""
from __future__ import unicode_literals

import unittest
from pathlib import Path
import sys
DATA = Path(__file__).resolve().parents[1] / 'lib' / 'xyz_roof'
if str(DATA.parent) not in sys.path:
    sys.path.insert(0, str(DATA.parent))
from xyz_roof import picker


class TestSelection(unittest.TestCase):
    def rejected(self, *args, **kwargs):
        response = picker.select_cards(*args, **kwargs)
        self.assertEqual('rejected', response['status'])
        self.assertFalse(response['allow_install'])
        self.assertEqual([], response['candidates'])
        self.assertTrue(response['reason'])
        return response['reason']

    def candidates(self, *args, **kwargs):
        response = picker.select_cards(*args, **kwargs)
        self.assertEqual('preliminary', response['status'])
        self.assertFalse(response['allow_install'])
        self.assertTrue(response['candidates'])
        return response['candidates']

    def test_exact_card_limits(self):
        for length, width, load in [(2000, 1500, 1900), (2000, 1500, 2700),
                                    (2000, 2000, 3600), (2000, 2500, 2400),
                                    (3000, 1500, 3600), (3000, 2000, 4500),
                                    (3000, 2500, 3000)]:
            expected = 'РКТ %d%d-%d' % (length // 100, width // 100, load)
            items = self.candidates(length, width, 700, load)
            self.assertIn(expected, [c['code'] for c in items])
            self.assertNotIn(expected, [c['code'] for c in
                              picker.select_cards(length, width, 700, load + .1)['candidates']])

    def test_all_matches_including_larger_maximum_seats(self):
        all_cards = self.candidates('2000,0', '1500.0', ' 700 ', 1900)
        self.assertEqual([1900, 2700, 3600, 2400, 3600, 4500, 3000],
                         [c['load_kg'] for c in all_cards])
        self.assertEqual(6, len(self.candidates(2000, 1500, 700, '1900,01')))
        self.assertEqual(['РКТ 3020-4500'],
                         [c['code'] for c in self.candidates(2000, 1500, 700, 4500)])

    def test_no_axis_swap(self):
        self.assertEqual(1, len(self.candidates(3000, 2500, 700, 3000)))
        self.assertIn('L и B', self.rejected(2500, 3000, 700, 3000))

    def test_no_dimension_or_load_rounding(self):
        for h in [1000, 699.999, 700.001, '700,000000000000000000001']:
            self.assertIn('700', self.rejected(2000, 1500, h, 1900))
        self.assertIn('3000 кг', self.rejected(3000, 2500, 700, 3000.01))
        self.assertIn('4500 кг', self.rejected(2000, 1500, 700, 4501))
        self.rejected(3000.001, 1500, 700, 1900)
        self.rejected(2000, 2500.001, 700, 1900)

    def test_every_field_required_and_positive(self):
        self.rejected()
        self.assertIn('нагрузка', self.rejected(2000, 1500, 700))
        for index in range(4):
            for value in (None, '', '  ', 'м', '2 000', '0', 0, '0,0',
                          False, True, -1, float('nan'), float('inf'), -float('inf'),
                          'NaN', 'Infinity', '1e50000', [], {}, '1.2.3', '1_000'):
                data = [2000, 1500, 700, 1900]
                data[index] = value
                self.rejected(*data)

    def test_cut_lengths_and_hardware(self):
        light, heavy = self.candidates(2000, 1500, 700, 1900)[:2]
        for card, sku in ((light, '09369102'), (heavy, '09371101')):
            self.assertEqual([(2, 2000), (3, 1600)],
                             [(p['qty'], p['length_mm']) for p in card['parts']
                              if p['sku'] == sku])
            self.assertEqual(1, card['missing_models'].count(sku))
            self.assertEqual([54], [p['qty'] for p in card['parts'] if p['sku'] == '09381003'])
            self.assertNotIn('09381104', [p['sku'] for p in card['parts']])
        self.assertNotIn('09379004', light['missing_models'])
        self.assertIn('09379004', heavy['missing_models'])

    def test_exact_model_codes_and_catalog_status_separate(self):
        first = self.candidates(2000, 1500, 700, 1900)
        available = set(p['sku'] for c in first for p in c['parts'])
        self.assertEqual(13, len(available))
        for c in self.candidates(2000, 1500, 700, 1900, available):
            self.assertEqual([], c['missing_models'])
            self.assertEqual(['09381003'], c['unconfirmed_skus'])
        available.remove('09381003')
        available.add('09381104')
        for c in self.candidates(2000, 1500, 700, 1900, available):
            self.assertEqual(['09381003'], c['missing_models'])
            self.assertEqual(['09381003'], c['unconfirmed_skus'])

    def test_bad_inventory_or_missing_catalog(self):
        for invalid in (None, '09386004', [9386004], ['9386004'], ['09386004 ']):
            self.rejected(2000, 1500, 700, 1900, invalid)
        self.rejected(2000, 1500, 700, 1900, data_dir='missing-cards-folder')

    def test_no_mutation_between_invocations(self):
        a = self.candidates(2000, 1500, 700, 1900)[0]
        a['parts'][0]['qty'] = 9999
        b = self.candidates(2000, 1500, 700, 1900)[0]
        self.assertEqual(6, b['parts'][0]['qty'])


if __name__ == '__main__':
    unittest.main()
