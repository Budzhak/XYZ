# -*- coding: utf-8 -*-
"""Check the layout and its load path without Revit, WPF or solver internals."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
from xyz_roof import span_auto as auto


def unit(uid='1', kg=30., s=0., x=550., z=2000., width=660., system='S1'):
    return dict(id=uid, name='Unit '+uid, kind='equipment', system=system,
                bounds_mm=[s, x, z, s+1200., x+width, z+500.], ports=[], mass_kg=kg)


def build(rows, low=0., high=3000., slab=4000., axis=0, **kw):
    site = dict(low=low, high=high, slab=slab, notes=[])
    return auto.build(rows, site=site, axis=axis, **kw)


class SpanAuto(unittest.TestCase):
    def test_short_run_tributary_weights_keep_both_moments(self):
        run = []
        for i,k in enumerate(('1','2','3')):
            other = {'1':['2'],'2':['1','3'],'3':['2']}[k]
            row = dict(unit(k,i+1.), kind='duct',bounds_mm=[300*i,400,0,300*i+300,800,400],
                       ports=[dict(other=n,key=n,other_key=k,shape='rect',w=400,h=400) for n in other])
            run.append(row)
        p = build(run)
        self.assertEqual(len(p['beams']),2)
        self.assert_balance(p,{'1':1.,'2':2.,'3':3.})
        self.assertAlmostEqual(sum(b['s']*pt['kg'] for b in p['beams'] for pt in b['points']),3300.)
        self.assertAlmostEqual(sum(pt['x']*pt['kg'] for b in p['beams'] for pt in b['points']),3600.)
        p = build(run,shifts={'2':200.})
        self.assertEqual(len(p['beams']),4)
        self.assert_balance(p,{'1':1.,'2':2.,'3':3.})

    def test_missing_sheet_mass_with_known_flanges(self):
        duct = dict(unit('1',None),kind='duct',ports=[dict(w=500,h=300,shape='rect',key='0',other='9')])
        p = build([duct])
        self.assertEqual(p['unknown'],['1'])
        self.assertIsNone(auto.limit(p,0))
        self.assertGreater(p['rows'][0]['partial_kg'],0.)

    def test_incomplete_numeric_local_load_is_not_capacity(self):
        x = dict(unit(),warnings=['Conflicting mass'])
        p = build([x,unit('2',s=3500.)])
        self.assertIsNone(auto.limit(p,0))
        self.assertGreater(auto.limit(p,2),0.)

    def test_benchmark_reaches_first_limit_at_constant_dead_weight(self):
        p = build([unit()],profile=3)
        b = p['beams'][0]
        self.assertLess(auto.limit(p,0,True),auto.limit(p,0))
        f = auto.limit(p,0)/15.
        self.assertLessEqual(auto.ratio(auto._solve(p,b,f)),1.)
        self.assertGreater(auto.ratio(auto._solve(p,b,f*1.001)),1.)
        self.assertAlmostEqual(b['result']['self_kn'],auto._solve(p,b,f)['self_kn'])

    def test_longitudinal_pitch(self):
        p = build([unit()],shifts={'1':650.})
        self.assertEqual([b['s'] for b in p['beams']],[275.,925.])
        with self.assertRaises(ValueError):
            build([unit()],shifts={'1':1300.})

    def test_moving_rods_outside_upper_equipment(self):
        rows = [unit('3',26.,z=800.),unit('9',34.,z=2200.,system='S9')]
        self.assertTrue(build(rows)['blocked'])
        p = build(rows,pickups={'3':(880.,0.)})
        self.assertFalse(p['blocked'])
        self.assert_balance(p,{'3':26.,'9':34.})

    def assert_balance(self, plan, expected):
        """Check each load once and take moments about the left end (kN × mm)."""
        self.assertTrue(plan['beams'])
        self.assertEqual(set(expected), {p['id'] for p in plan['items']})
        self.assertEqual(len(expected), len(plan['items']))
        self.assertEqual(plan['unknown'], [])
        self.assertAlmostEqual(plan['kg'], sum(expected.values()))
        totals = dict.fromkeys(expected, 0.)
        length = plan['span']
        for b in plan['beams']:
            self.assertTrue(b['points'])
            r = b['result']
            self.assertIsNotNone(r)
            load = moment = 0.
            for p in b['points']:
                self.assertGreater(p['x'], 0.)
                self.assertLess(p['x'], length)
                self.assertGreaterEqual(p['kg'], 0.)
                totals[p['id']] += p['kg']
                weight = p['kg']*.00981
                load += weight
                moment += weight*p['x']
            # Default TSC 41 × 82 × 2. Add self weight only to the beam.
            own = length*.001*4.17*.00981
            self.assertAlmostEqual(r['self_kn'], own, places=7)
            self.assertAlmostEqual(r['applied_kn'], load, places=7)
            self.assertAlmostEqual(r['total_load_kn'], load+own, places=7)
            v0, v1 = (v for _, v in r['end_reactions_kn'])
            t0, t1 = (v for _, v in r['upper_reactions_kn'])
            self.assertAlmostEqual(v0+v1+t0+t1, load+own, places=7)
            self.assertAlmostEqual(v1*length+t0*b['reach']+t1*(length-b['reach']),
                                   moment+own*length*.5, places=4)
        for key in expected:
            self.assertAlmostEqual(totals[key], expected[key], msg='Source '+key)

    def test_eccentric_unit_between_walls(self):
        plan = build([unit()])
        self.assertTrue(plan['walls'])
        self.assertFalse(plan['blocked'])
        self.assertEqual(plan['origin'], 0.)
        self.assertEqual(plan['span'], 3000.)
        self.assertGreaterEqual(len(plan['beams']), 2)
        self.assert_balance(plan, {'1': 30.})
        # The offset equipment centre is at 880 mm, not the span midpoint.
        moment = sum(p['kg']*p['x'] for b in plan['beams'] for p in b['points'])
        self.assertAlmostEqual(moment, 30.*880.)
        along = sum(p['kg']*b['s'] for b in plan['beams'] for p in b['points'])
        self.assertAlmostEqual(along, 30.*600.)
        self.assertGreater(auto.limit(plan, 0), 0.)

    def test_unequal_pickup_reactions_reproduce_eccentricity(self):
        p = build([unit()], pickups={'1':(500., 150.)})
        self.assert_balance(p, {'1':30.})
        for b in p['beams']:
            lo, hi = sorted(b['points'], key=lambda pt:pt['x'])
            self.assertAlmostEqual(hi['x']-lo['x'], 500.)
            self.assertAlmostEqual(hi['kg'], 4.*lo['kg'])
            self.assertAlmostEqual(sum(q['kg']*q['x'] for q in b['points']),
                                   15.*(880.+150.))
        with self.assertRaises(ValueError):
            build([unit()], pickups={'1':(500., 251.)})

    def test_adjacent_systems_share_stations(self):
        a = unit('1', 42., x=350.)
        b = unit('2', 17., x=1750., system='S2')
        one = build([a])
        pair = build([a, b])
        self.assert_balance(pair, {'1': 42., '2': 17.})
        self.assertEqual([v['s'] for v in pair['beams']], [v['s'] for v in one['beams']])
        for station in pair['beams']:
            self.assertEqual({p['id'] for p in station['points']}, {'1', '2'})

    def test_stacked_units_keep_both_weights_and_elevations(self):
        lower = unit('3', 26., z=800.)
        upper = unit('9', 34., z=2200., system='S9')
        p = build([lower, upper])
        self.assert_balance(p, {'3': 26., '9': 34.})
        self.assertEqual({item['id']:item['z1'] for item in p['items']},
                         {'3':1300., '9':2700.})
        self.assertTrue(any({p['id'] for p in b['points']} == {'3', '9'}
                            for b in p['beams']))
        # A rod going straight through the upper box is unresolved.
        self.assertTrue(p['blocked'])
        self.assertIsNone(auto.limit(p, 0))

    def test_disjoint_equipment_does_not_repeat_on_each_beam(self):
        p = build([unit('1', s=-3500.), unit('2', kg=83., s=4200.)])
        self.assert_balance(p, {'1': 30., '2': 83.})
        self.assertTrue(all(len({pt['id'] for pt in b['points']}) == 1
                            for b in p['beams']))

    def test_same_id_is_counted_once_even_if_supplied_twice(self):
        a = unit('1', 17.)
        single = build([a])
        twice = build([a, dict(a)])
        self.assert_balance(twice, {'1': 17.})
        self.assertEqual(len(single['beams']), len(twice['beams']))
        for b, r in zip(single['beams'], twice['beams']):
            self.assertEqual(len(b['points']), len(r['points']))
            self.assertAlmostEqual(b['result']['applied_kn'], r['result']['applied_kn'])

    def test_clearance_for_bare_beam_is_not_clearance_for_ties(self):
        bare = build([unit()], slab=2900.)
        with_ties = build([unit()], slab=2900., left=True, right=True)
        self.assertFalse(bare['blocked'])
        self.assertTrue(with_ties['blocked'])
        self.assertIsNone(auto.limit(with_ties, 0))

    def test_unmeasured_walls_fall_back_to_slab_and_clear_wall_ties(self):
        p = build([unit()], low=None, high=None, left=True, right=True)
        self.assert_balance(p, {'1':30.})
        self.assertFalse(p['walls'])
        self.assertFalse(any(b['left'] or b['right'] for b in p['beams']))
        missing = build([unit()], low=None, high=None, slab=None)
        self.assertTrue(missing['blocked'])
        self.assertIsNone(auto.limit(missing, 0))

    def test_layer_is_counted_once_in_its_host(self):
        duct = dict(unit('1', 18.), kind='duct')
        insulation = dict(unit('2', 4.), kind='insulation', host='1', host_kind='duct')
        p = build([duct, insulation, dict(insulation)])
        self.assert_balance(p, {'1':22.})
        self.assertEqual(p['items'][0]['layers'], ['2'])

    def test_partial_weight_keeps_known_load_but_suppresses_limit(self):
        duct = dict(unit('1', 18.), kind='duct')
        layer = dict(unit('2', None), kind='insulation', host='1', host_kind='duct')
        p = build([duct, layer])
        self.assertEqual(p['unknown'], ['2'])
        self.assertAlmostEqual(sum(b['result']['applied_kn'] for b in p['beams']),
                               18.*.00981)
        self.assertIsNone(auto.limit(p, 0))
        self.assertIsNone(p['items'][0]['kg'])

    def test_verso_body_not_bounding_box_sets_pitch(self):
        v = dict(unit('1', 125.), model='VERSO-S-3000', maker='KOMFOVENT',
                 body_bounds_mm=[2021.3,18622.5,4430.7,3181.3,19637.5,4985.7],
                 bounds_mm=[1971.3,18622.5,4430.7,3257.5,19940.4,4985.7])
        p = build([v], low=17950., high=20250., slab=6000., overrides={'1':130.})
        self.assert_balance(p, {'1':130.})
        self.assertEqual(v['mass_kg'],125.)
        self.assertEqual(len(p['beams']), 2)
        for b, s in zip(p['beams'], [2096.3, 3106.3]):
            self.assertAlmostEqual(b['s'], s)
            self.assertEqual(sorted(pt['x'] for pt in b['points']), [655.5,1704.5])

    def test_axis_swap_and_world_offset(self):
        a = unit('1', s=-2100.)
        ref = build([a])
        x, y, z, u, v, w = a['bounds_mm']
        delta = 17950.
        a['bounds_mm'] = [y+delta, x, z, v+delta, u, w]
        rotated = build([a], axis=1, low=delta, high=delta+3000.)
        self.assertEqual(rotated['origin'], delta)
        self.assert_balance(rotated, {'1':30.})
        for key in ('x0', 'x1', 's0', 's1'):
            self.assertAlmostEqual(rotated['items'][0][key], ref['items'][0][key])
        self.assertEqual(len(rotated['beams']), len(ref['beams']))
        for b, r in zip(rotated['beams'], ref['beams']):
            self.assertAlmostEqual(b['s'], r['s'])
            self.assertAlmostEqual(b['result']['max_abs_m_knm'], r['result']['max_abs_m_knm'])

    def test_unknown_is_not_zero_or_a_capacity(self):
        p = build([unit(), unit('2', kg=None, x=1750.)])
        self.assertEqual(p['unknown'], ['2'])
        self.assertAlmostEqual(p['kg'], 30.)
        points = [q for b in p['beams'] for q in b['points'] if q['id'] == '2']
        self.assertTrue(points)
        self.assertTrue(all(pt['kg'] is None for pt in points))
        for i in range(len(p['beams'])):
            self.assertIsNone(auto.limit(p, i))

    def test_20_mm_above_unit_does_not_fit(self):
        p = build([unit()], slab=2520.)
        self.assertTrue(p['blocked'])
        self.assertIsNone(auto.limit(p, 0))

    def test_no_limit_for_uplift(self):
        p = build([unit('1', kg=130., x=1000., width=1000.)], left=True, right=True)
        self.assert_balance(p, {'1':130.})
        indices = [i for i, b in enumerate(p['beams'])
                   if min(v for _, v in b['result']['end_reactions_kn']) < -1e-6]
        self.assertTrue(indices)
        for i in indices:
            self.assertIsNone(auto.limit(p, i))


if __name__ == '__main__':
    unittest.main()
