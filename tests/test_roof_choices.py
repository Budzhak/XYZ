# -*- coding: utf-8 -*-
from __future__ import unicode_literals

import unittest
from pathlib import Path
import sys
DATA = Path(__file__).resolve().parents[1] / 'lib' / 'xyz_roof'
if str(DATA.parent) not in sys.path:
    sys.path.insert(0, str(DATA.parent))
from xyz_roof import frame_choices as choices


def pick(l=2000, b=1500, h=700, load=1900, mass=None):
    return choices.recommend(l, b, h, load, mass, data_dir=str(DATA))


class TestFrames(unittest.TestCase):
    def test_order(self):
        response = pick()
        self.assertTrue(response['auto'])
        self.assertEqual(['2015-1900', '2015-2700', '2020-3600', '3015-3600',
                          '2025-2400', '3020-4500', '3025-3000'],
                         [c['code'][4:] for c in response['cards']])
        self.assertEqual('РКТ 2015-2700', pick(load='1900,01')['cards'][0]['code'])
        self.assertEqual('РКТ 2020-3600', pick(load=2701)['cards'][0]['code'])

    def test_no_load(self):
        for mass, count in [(None, 7), (1900, 7), (2000, 6), (4500, 1)]:
            response = pick(load=None, mass=mass)
            self.assertFalse(response['auto'])
            self.assertIn('расчётная нагрузка', response['reason'])
            self.assertEqual(count, len(response['cards']))

    def test_refusals(self):
        for args in [dict(h=1000), dict(l=2500, b=3000), dict(load=4501),
                     dict(load=None, mass=4501), dict(load=1400, mass=1500),
                     dict(load=0), dict(load=''), dict(l=None), dict(b=0),
                     dict(h=float('inf')), dict(load=float('nan')), dict(mass=-1)]:
            response = pick(**args)
            self.assertFalse(response['auto'])
            self.assertFalse(response['cards'])
            self.assertTrue(response['reason'])
        self.assertEqual(1, len(pick(l=3000, b=2500, load=3000)['cards']))

    def test_models(self):
        a, b = pick()['cards'][:2]
        self.assertEqual(['09380004'], a['missing_models'])
        self.assertEqual([], b['missing_models'])
        self.assertEqual(['09376002', '09381003'], a['spec_only'])
        self.assertEqual(['09381003'], a['unconfirmed_skus'])

    def test_parts(self):
        a = pick()['cards'][0]
        lines = choices.bom(a)
        self.assertTrue(all(isinstance(s, type('')) for s in lines))
        self.assertEqual(11, len(lines))
        self.assertIn('2 отр. по 2000 мм', lines[2])
        self.assertIn('3 отр. по 1600 мм', lines[3])
        self.assertIn('нет модели', lines[4])
        self.assertIn('54 шт.', lines[7])
        self.assertIn('сверить артикул', lines[7])
        self.assertIn('только для спецификации', lines[7])
        self.assertEqual(a, pick()['cards'][0])


if __name__ == '__main__':
    unittest.main()
