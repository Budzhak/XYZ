# -*- coding: utf-8 -*-
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
from xyz_roof import beam_loads as loads


class LoadTransfer(unittest.TestCase):
    def setUp(self):
        self.unit = dict(id='u', mode=2, mass='130', share=50, x1='655,5', x2=1704.5, cg=1180)
        self.other = dict(id='e', mode=0, mass=49)
        self.pipe = dict(id='p', mode=3, force='0,090', x1='1790')

    def test_incomplete_is_never_an_implicit_weight(self):
        r = loads.study([self.other], 2300)
        self.assertEqual(r['pending'], ['e'])
        self.assertEqual(r['applied_kn'], 0)
        self.assertAlmostEqual(r['total_load_kn'], 2.3*4.17*.00981)
        self.assertEqual(r['extra_loads'], ())

    def test_known_independent_hangers(self):
        r = loads.study([self.unit, dict(self.other, mode=1), self.pipe], 2300)
        self.assertEqual(r['pending'], [])
        self.assertEqual(r['separate'], ['e'])
        self.assertEqual(len(r['extra_loads']), 3)
        self.assertAlmostEqual(r['applied_kn'], 65*.00981+.09)
        v = [y for x, y in r['end_reactions_kn']]
        self.assertAlmostEqual(v[1]*2300, 65*.00981*1180+.09*1790+r['self_kn']*1150)
        self.assertAlmostEqual(sum(v), r['total_load_kn'])

    def test_two_supports_and_center_of_force(self):
        p = loads.point_loads(dict(self.unit, x1=250, x2=1250, cg=500), 2300)
        self.assertAlmostEqual(p[0][1], 3*p[1][1])
        self.assertAlmostEqual(sum(x*y for x,y in p), 500*65*.00981)
        for pos in (249., 1251., ''):
            with self.assertRaises(ValueError):
                loads.point_loads(dict(self.unit, x1=250, x2=1250, cg=pos), 2300)
        self.assertEqual(len(loads.point_loads(dict(self.unit, x2='', cg=''), 2300)), 1)

    def test_guard_invalid_values(self):
        for key, bad in [('share', 'nan'), ('mass', 'inf'), ('x1', 0), ('x1', 1800),
                         ('share', -1), ('share', '100,1'), ('mass', ''), ('x2', 2300)]:
            with self.assertRaises(ValueError):
                loads.study([dict(self.unit, **{key: bad})], 2300)
        with self.assertRaises(ValueError):
            loads.study([self.unit, self.unit], 2300)
        with self.assertRaises(ValueError):
            loads.study([self.unit], 6001)
        with self.assertRaises(ValueError):
            loads.study([dict(self.pipe, force=-.1)], 2300)

    def test_uplift_in_example_and_additional_load(self):
        plain = loads.study([self.unit], 2300)
        tied = loads.study([self.unit], 2300, left=True, right=True)
        self.assertTrue(all(v > 0 for v in tied['uplift_kn']))
        self.assertEqual(plain['uplift_kn'], [0., 0.])
        self.assertAlmostEqual(tied['max_abs_deflection_mm'], .134, places=3)
        self.assertAlmostEqual(plain['max_abs_deflection_mm'], 2.178, places=3)
        extra = loads.study([self.unit, self.pipe], 2300, left=True, right=True)
        self.assertNotEqual(tied['max_abs_m_knm'], extra['max_abs_m_knm'])

    def test_product_notes_are_specific(self):
        self.assertIn('49 кг', loads.reference(dict(model='DCF-0,7-5', maker='Komfovent')))
        self.assertFalse(loads.reference(dict(model='DCF-0,7-5', maker='')))
        self.assertFalse(loads.reference(dict(model='DCF-0,7-6', maker='Komfovent')))

    def test_linear_mass_uses_real_centerline_and_partial_transfer(self):
        run = dict(id='duct', mode=4, run_mm=819.87, per_m='6,5', share=60, x1=975)
        r = loads.study([run], 2300)
        self.assertAlmostEqual(r['applied_kn'], .81987 * 6.5 * .6 * .00981)
        with self.assertRaises(ValueError):
            loads.study([dict(run, run_mm=None)], 2300)
