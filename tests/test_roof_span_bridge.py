# -*- coding: utf-8 -*-
"""Independent force/moment checks for two pinned longitudinal rails."""
from __future__ import unicode_literals
import copy
import os
import sys
import unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
from xyz_roof import span_auto as auto, span_bridge as bridge, beam, beam_loads as loads


def block(uid='1', kg=140., start=0., x=640.):
    return dict(id=uid, kind='equipment', name='Test',mass_kg=kg,
                bounds_mm=[start,x,2200.,start+1200.,x+1015.,2600.])


def build(rows=None,**opts):
    kw=dict(site=dict(low=0.,high=2300.,slab=4400.),axis=0,
            with_kit=True,catalog_tie=True,reach=None,left=True,right=True)
    kw.update(opts)
    return auto.build(rows or [block()],**kw)


class Bridge(unittest.TestCase):
    def test_on_axes_only_dead_weight_is_added(self):
        plan = build()
        saved = copy.deepcopy(plan)
        d = bridge.study(plan,'1')
        self.assertEqual(saved,plan)
        self.assertEqual(d['indices'],(0,1))
        self.assertEqual(d['seats_mm'],(0.,912.))
        self.assertEqual(d['count'],2)
        q = loads.PROFILES[2][1]*loads.G
        self.assertAlmostEqual(d['added_kg'],2.*.912*q/loads.G)
        for v in d['rails']:
            r = v['result']
            self.assertAlmostEqual(r['max_abs_m_knm'],q*.912**2/8.)
            self.assertAlmostEqual(r['max_abs_deflection_mm'],
                5.*q*.001*912.**4/(384.*beam.E*loads.PROFILES[2][3]))
        for side, v in enumerate(d['beams']):
            orig = plan['beams'][side]['result']
            self.assertAlmostEqual(orig['total_load_kn'],v['before']['total_load_kn'])
            self.assertAlmostEqual(orig['stress_mpa'],v['before']['stress_mpa'])
            self.assertAlmostEqual(d['after_kg'][side]-d['before_kg'][side],d['added_kg']*.5)
            self.assertAlmostEqual(v['after']['total_load_kn']-v['before']['total_load_kn'],.912*q)
        self.assertLess(d['after_limit_kg'],d['before_limit_kg'])

    def test_two_point_forces_not_one_resultant(self):
        d = bridge.study(build(), '1', 2000., 200.)
        self.assertEqual(d['seats_mm'],(544.,1456.))
        self.assertAlmostEqual(d['cg_mm'],1200.)
        # For a central cut, the point force on the first seat has a lever of 456 mm.
        for rail in d['rails']:
            f, g = rail['points_kg']
            a, b = rail['reactions_kg']
            self.assertAlmostEqual(a+b,f+g+rail['self_kg'])
            self.assertAlmostEqual(b*2000.,544.*f+1456.*g+1000.*rail['self_kg'])
            r = rail['result']
            self.assertEqual(len(r['extra_loads']),2)
            self.assertAlmostEqual(beam.at(r,1000.)['m_knm'],
                loads.G*(a-.456*f-.25*rail['self_kg']))
        self.assertAlmostEqual(d['before_kg'][1],140.*(456.+200.)/912.)
        self.assertAlmostEqual(d['after_kg'][1],140.*.6+d['added_kg']*.5)
        self.assertAlmostEqual(d['after_kg'][0],140.*.4+d['added_kg']*.5)
        self.assertLess(d['after_kg'][1],d['before_kg'][1])

    def test_edge_load_and_transverse_split(self):
        p = build(pickups={'1':(800.,200.)})
        d = bridge.study(p,'1',1700.,'-456,0',0)
        self.assertEqual(d['before_kg'],(140.,0.))
        self.assertEqual(d['rails'][0]['points_kg'],(35.,0.))
        self.assertEqual(d['rails'][1]['points_kg'],(105.,0.))
        self.assertAlmostEqual(d['after_kg'][1],140.*394./1700.+d['added_kg']*.5)
        self.assertEqual(d['rails'][0]['x_mm'],747.5)
        self.assertEqual(d['rails'][1]['x_mm'],1547.5)
        for rail in d['rails']:
            self.assertEqual(len(rail['result']['extra_loads']),1)

    def test_both_support_types_keep_all_dead_weight(self):
        for support in (1,2):
            p = build(support=support)
            d = bridge.study(p,'1',1550.,-180.,1)
            self.assertEqual(d['walls'],support==1)
            for key in ('before','after'):
                expected = p['kg'] + p['kit']['kg'] + (d['added_kg'] if key=='after' else 0.)
                rows = [r for v in d['beams'] for r in v[key+'_supports']]
                self.assertEqual(len(rows),8 if support==1 else 4)
                self.assertAlmostEqual(sum(r['down'] for r in rows),expected*loads.G)
                self.assertAlmostEqual(sum((1.-2.*r['side'])*r['pull'] for r in rows
                                           if r['key']!='slab'),0.)

    def test_symmetric_points_and_mirrored_cg(self):
        p = build(with_kit=False)
        a = bridge.study(p,'1',1550.,-190.)
        b = bridge.study(p,'1',1550.,190.)
        c = bridge.study(p,'1',1550.)
        self.assertAlmostEqual(a['after_kg'][0],b['after_kg'][1])
        self.assertAlmostEqual(a['after_ratio'],b['after_ratio'])
        self.assertAlmostEqual(c['after_kg'][0],c['after_kg'][1])
        self.assertFalse(a['beams'][0]['before_supports'])

    def test_profile_only_threshold_fixed_dead_load(self):
        def calc(kg):
            return bridge.study(build([block(kg=kg)],left=False,right=False),'1',2000.,200.)
        d = calc(140.)
        self.assertLess(d['after_limit_kg'],d['before_limit_kg'])
        for key in ('before','after'):
            k = d[key+'_limit_kg']
            self.assertLessEqual(calc(k)[key+'_ratio'],1.)
            self.assertGreater(calc(k+.01)[key+'_ratio'],1.)
        self.assertGreater(bridge.study(build(),'1',3000.)['after_ratio'],1.)
        self.assertEqual(bridge.study(build(),'1',6000.)['after_limit_kg'],0.)

    def test_known_upper_limit_is_distinct_from_bending_and_loaded_tie(self):
        # A wider pair can improve the bracket demand but reduce the rail margin.
        d = bridge.study(build(),'1',1200.,250.,0)
        self.assertIn('Скоба',d['after_by'])
        self.assertGreater(d['after_known_kg'],d['before_known_kg'])
        self.assertLess(d['after_limit_kg'],d['before_limit_kg'])
        self.assertLess(d['after_known_kg'],d['after_limit_kg'])
        for key in ('before','after'):
            k = d[key+'_known_kg']
            m = bridge.study(build([block(kg=k)]),'1',1200.,250.,0)
            peak = max(max(b[key]['tie_kn']) for b in m['beams'])
            self.assertAlmostEqual(peak,1.77,delta=.00002)
        c = bridge.study(build(support=2),'1',1200.,250.,0)
        self.assertIn('Пластина',c['after_by'])
        # This is a deliberately fictitious limit for a test, not a catalogue value.
        v = bridge.study(build(ratings={'brace':.7}),'1',1200.,250.,0)
        self.assertGreater(v['before_known_ratio'],1.)
        self.assertLess(v['after_known_ratio'],1.)
        self.assertIn('Крепления тяги',v['after_by'])

    def test_iso_coordinates_and_insufficient_vertical_space(self):
        p = build([block(start=-5700.)])
        d = bridge.study(p,'1',1200.,250.,3)
        self.assertEqual(d['iso']['s0'],0.)
        self.assertEqual(d['iso']['s1'],1200.)
        self.assertEqual(d['iso']['z_beam'],2760.)
        self.assertEqual(d['space_mm'],119.)
        self.assertEqual(d['rail_depth_mm'],124.)
        self.assertIn('не помещается',d['title'])
        self.assertIsNotNone(d['before_known_kg'])
        self.assertIsNone(d['after_known_kg'])
        self.assertIsNone(d['after_limit_kg'])

    def test_shared_beam_cannot_move_and_other_load_retained(self):
        p = build([block(),block('2',kg=42.)],with_kit=False)
        opt = bridge.options(p)[0]
        self.assertEqual(opt['max_span_mm'],opt['pitch_mm'])
        self.assertTrue(opt['reason'])
        with self.assertRaises(ValueError):
            bridge.study(p,'1',950.)
        d = bridge.study(p,'1')
        for side in d['beams']:
            self.assertAlmostEqual(side['before']['applied_kn'],(70.+21.)*loads.G)
        p = build([block(),block('2',kg=None)],with_kit=False)
        self.assertEqual(len(bridge.options(p)),1)
        self.assertIsNone(bridge.study(p,'1')['after_limit_kg'])
        with self.assertRaises(ValueError):
            bridge.study(p,'2')

    def test_clearance_for_neighbour(self):
        p = build([block(),block('2',start=1500.)])
        for opt in bridge.options(p):
            self.assertEqual(opt['max_span_mm'],912.+2.*(1500.-912.-80.))
            bridge.study(p,opt['id'],opt['max_span_mm'])
            with self.assertRaises(ValueError):
                bridge.study(p,opt['id'],opt['max_span_mm']+.1)

    def test_round_duct_one_rail_and_skip_three_rows(self):
        row = dict(block(),kind='duct',ports=[dict(shape='round',d=400.,xyz=[s,800.,2200.])
                                               for s in (0.,1200.)])
        self.assertFalse(bridge.options(build([row],with_kit=False,spacing=400.)))
        p = build([row],with_kit=False,shifts={'1':900.},left=False,right=False)
        d = bridge.study(p,'1',1200.)
        self.assertEqual(d['count'],1)
        self.assertAlmostEqual(sum(d['after_kg']),140.+1.2*2.06)

    def test_invalid_span_and_shift(self):
        p = build()
        for span in (-1.,0.,911.9,6000.1,'nan','inf'):
            with self.assertRaises(ValueError):
                bridge.study(p,'1',span)
        for shift in (-457.,457.,'nan','inf','abc'):
            with self.assertRaises(ValueError):
                bridge.study(p,'1',None,shift)
        for profile in (-1,4):
            with self.assertRaises(ValueError):
                bridge.study(p,'1',profile=profile)


if __name__=='__main__':
    unittest.main()
