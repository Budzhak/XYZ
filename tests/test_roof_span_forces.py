# -*- coding: utf-8 -*-
"""Support forces are loads ON the substrate, not on the beam."""
from __future__ import unicode_literals
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
from xyz_roof import span_auto as auto, span_assessment as check
from xyz_roof.beam_loads import G
from xyz_roof.span_forces import forces


def make(offset=0., **kw):
    row = dict(id='1', kind='equipment', name='Test', mass_kg=140.,
               bounds_mm=[0., 640.+offset, 2200., 1200., 1655.+offset, 2600.])
    opts = dict(site=dict(low=0., high=2300., slab=4400.), axis=0,
                with_kit=True, catalog_tie=True, reach=None)
    opts.update(kw)
    return auto.build([row], **opts)


def nodes(p, i=0, factor=1.):
    b = p['beams'][i]
    r = b['result'] if factor == 1. else auto._solve(p, b, factor)
    rows = forces(p, i, check._one(p, i), r)
    return dict(((q['key'], q['side']), q) for q in rows)


class SupportForces(unittest.TestCase):
    def test_equilibrium_with_offset_load_and_fixed_weight(self):
        for opts in ({}, dict(left=True), dict(right=True), dict(left=True, right=True),
                     dict(left=True, catalog_tie=False, reach=450.), dict(support=2)):
            p = make(offset=112., **opts)
            for factor in (0., 1., 2.):
                weight = 0.
                for i, b in enumerate(p['beams']):
                    rows = nodes(p, i, factor).values()
                    if p['walls']:
                        self.assertAlmostEqual(0., sum(q['pull'] * (-1 if q['side'] else 1)
                                                       for q in rows))
                    self.assertEqual(sum(q['count'] for q in rows),
                                     sum(1 for v in p['kit']['parts']
                                         if v['beam'] == i and v['kind'] == 'anchor'))
                    weight += sum(q['down'] for q in rows)
                self.assertAlmostEqual(weight, (p['kg']*factor+p['kit']['kg'])*G)

    def test_wall_end_only_has_shear_without_ties(self):
        p = make(offset=240.)
        rows = nodes(p)
        self.assertEqual(len(rows), 2)
        for q in rows.values():
            self.assertEqual(q['count'], 2)
            self.assertEqual(q['pull'], 0.)
            self.assertEqual(q['total'], q['down'])
        self.assertGreater(rows['wall', 1]['down'], rows['wall', 0]['down'])

    def test_one_tie_pulls_opposite_end_out(self):
        for side in (0, 1):
            p = make(left=side == 0, right=side == 1)
            rows = nodes(p)
            self.assertEqual(len(rows), 3)
            self.assertGreater(rows['brace', side]['pull'], 0.)
            self.assertLess(rows['wall', side]['pull'], 0.)
            self.assertGreater(rows['wall', 1-side]['pull'], 0.)

    def test_ties_have_distinct_load_share_and_anchor_count(self):
        p = make(left=True, right=True)
        for i, b in enumerate(p['beams']):
            rows = nodes(p, i)
            checks = p['kit']['assessment']['rows'][i]['checks']
            for side in (0, 1):
                tie = rows['brace', side]
                wall = rows['wall', side]
                self.assertEqual((tie['count'], wall['count']), (1, 2))
                self.assertLess(wall['pull'], 0.)
                self.assertAlmostEqual(tie['pull'], b['result']['tie_kn'][side] / math.sqrt(2.))
                self.assertGreater(tie['down'], tie['pull'])
                for q in (tie, wall):
                    self.assertAlmostEqual(q['total'], math.hypot(q['pull'], q['down']))
                    self.assertAlmostEqual(q['total'], [t['actual'] for t in checks
                                                      if t['key'] == q['key']][side])

    def test_ceiling_has_one_component_per_group(self):
        p = make(support=2)
        rows = nodes(p)
        self.assertEqual(sorted(rows), [('slab', 0), ('slab', 1)])
        for q in rows.values():
            self.assertEqual(q['count'], 2)
            self.assertEqual(q['pull'], q['down'])
            self.assertEqual(q['pull'], q['total'])

    def test_signed_uplift_and_missing_solution(self):
        p = make()
        ctx = check._one(p, 0)
        self.assertEqual(forces(p, 0, ctx, None), [])
        r = dict(p['beams'][0]['result'], end_reactions_kn=[(0., -.1), (0., .5)])
        q = forces(p, 0, ctx, r)[0]
        self.assertLess(q['down'], 0.)
        self.assertEqual(q['total'], -q['down'])


if __name__ == '__main__':
    unittest.main()
