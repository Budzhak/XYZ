# -*- coding: utf-8 -*-
"""The ratings in this file are synthetic test inputs, not product data."""
from __future__ import unicode_literals
import unittest
import json
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
from xyz_roof import span_auto as auto, span_assessment as check, beam_loads as loads


def block(uid='1', kg=140., start=0.):
    return dict(id=uid, kind='equipment', name='Test',mass_kg=kg,
                bounds_mm=[start,640.,2200.,start+1200.,1655.,2600.])


def build(rows=None,**opts):
    kw=dict(site=dict(low=0.,high=2300.,slab=4400.),axis=0,
            with_kit=True,catalog_tie=True,reach=None,left=True,right=True)
    kw.update(opts)
    return auto.build(rows or [block()],**kw)


def limits(**kwargs):
    data = dict((k,10.) for k in check.LABEL)
    data.update(kwargs)
    return data


def assessment(**opts):
    return build(**opts)['kit']['assessment']


class FrameAssessment(unittest.TestCase):
    def test_partial_never_passes_or_gives_total_kg(self):
        a = assessment()
        self.assertEqual('partial',a['state'])
        self.assertIsNone(a['capacity'])
        self.assertTrue({'wall','rod','pad','shear','brace'}.issubset(a['missing']))
        self.assertTrue('Б1, Б2' in a['short'])
        self.assertEqual('bracket',a['rows'][0]['peak']['key'])
        self.assertEqual(check.report(a),check.report(json.loads(json.dumps(a))))

    def test_full_pass_fails_after_small_increase_at_boundary(self):
        p = build(ratings=limits(pad='1,5'))
        a = p['kit']['assessment']
        self.assertEqual('pass',a['state'])
        self.assertEqual('pad',a['rows'][0]['peak']['key'])
        # Equal share between two beams with the same fixed hardware.
        k = a['rows'][0]['peak']['actual']/loads.G-70.
        expected = 2.*(1.5/loads.G-k)
        self.assertAlmostEqual(expected,a['capacity'],delta=.01)
        self.assertEqual('fail',assessment(rows=[block(kg=expected+.1)],ratings=limits(pad=1.5))['state'])
        self.assertEqual('pass',assessment(rows=[block(kg=expected-.1)],ratings=limits(pad=1.5))['state'])

    def test_worst_member_not_sum(self):
        a = assessment(rows=[block(kg=140.),block('2',10.,1700.)],ratings=limits(pad=1.5))
        self.assertEqual(0,a['index'])
        self.assertEqual(4,len(a['rows']))
        expected = assessment(ratings=limits(pad=1.5))['capacity']*150./140.
        self.assertAlmostEqual(a['capacity'],expected,delta=.01)

    def test_one_failed_rod_blocks_placement(self):
        p = build(ratings={'rod':.2})
        a = p['kit']['assessment']
        self.assertLess(auto.ratio(p['beams'][0]['result']),1.)
        self.assertEqual('rod',a['rows'][0]['peak']['key'])
        self.assertEqual('fail',a['state'])
        self.assertTrue(p['kit']['blocked'])
        self.assertFalse(a['capacity'])

    def test_empty_assembly_can_lift_even_with_positive_service_reactions(self):
        r=block(kg=30.)
        r['bounds_mm'][1:5:3]=[15.,2285.]
        p=build([r],ratings=limits(),reach=300.)
        self.assertEqual(0.,max(p['beams'][0]['result']['uplift_kn']))
        a=p['kit']['assessment']
        self.assertEqual('fail',a['state'])
        self.assertTrue('без оборудования' in a['short'])
        self.assertIsNone(a['capacity'])
        self.assertTrue(p['kit']['blocked'])

    def test_slab_no_wall_criteria_and_plate_limit(self):
        p = build(support=2,profile=3)
        a=p['kit']['assessment']
        q=next(c for c in a['rows'][0]['checks'] if c['key']=='plate')
        r=p['beams'][0]['result']
        self.assertAlmostEqual(q['actual'],r['end_reactions_kn'][0][1]+r['at_support_kg'][0]*loads.G)
        self.assertEqual(q['bound'],2.5)
        self.assertNotIn('brace',a['missing'])
        self.assertIn('slab',a['missing'])
        p=build([block(kg=1100.)],support=2,profile=3,ratings=limits())
        self.assertTrue(p['kit']['blocked'])
        self.assertEqual('plate',p['kit']['assessment']['rows'][0]['peak']['key'])

    def test_uncertain_mass_and_checked_total(self):
        self.assertEqual('unknown',assessment(rows=[block(kg=None)],ratings=limits())['state'])
        r=dict(block(), warnings=['mass conflict'])
        a=assessment(rows=[r],ratings=limits())
        self.assertIsNone(a['capacity'])
        a=assessment(rows=[r],ratings=limits(),totals={'1':130.})
        self.assertEqual('pass',a['state'])
        self.assertEqual(130.,a['kg'])
        self.assertEqual(140.,r['mass_kg'])
        self.assertIn('ID 1',check.report(a))

    def test_bad_geometry_or_unverified_anchors(self):
        a=assessment(ratings=limits(),site={},support=1,manual_span=2300.)
        self.assertEqual('layout',a['state'])
        self.assertIsNone(a['capacity'])
        a=assessment(ratings=limits(),anchor_check=lambda kit:['missing anchor'])
        self.assertIn('missing anchor',a['issues'])
        self.assertNotEqual('pass',a['state'])
        self.assertIsNone(a['capacity'])
        a=assessment(ratings=limits(),site=dict(low=0.,high=2300.,slab=2620.),left=False,right=False,reach=450.)
        self.assertEqual('layout',a['state'])

    def test_only_real_brackets_and_positive_ratings(self):
        a=assessment(catalog_tie=False,reach=460.)
        self.assertFalse(any(c['key']=='bracket' for r in a['rows'] for c in r['checks']))
        for load in ('nan','inf',0,-1,'bad'):
            self.assertRaises(ValueError,assessment,ratings={'pad':load})
        self.assertRaises(ValueError,assessment,ratings={'wrong':5})

    def test_failure_even_with_other_missing_data(self):
        p = build([block(kg=5000.),block('2',None,1700.)])
        a=p['kit']['assessment']
        self.assertTrue(p['kit']['blocked'])
        self.assertEqual('fail',a['state'])
        self.assertIsNone(a['capacity'])
        self.assertTrue('2' in a['unknown'])

if __name__=='__main__':
    unittest.main()
