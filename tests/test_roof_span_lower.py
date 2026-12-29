# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
from xyz_roof import beam_loads, span_auto, span_lower


def row(uid='1', mass=80., x=450., kind='equipment'):
    return dict(id=uid, name='Элемент '+uid, kind=kind, mass_kg=mass,
                bounds_mm=[0., x, 2000., 1200., x+600., 2600.])


def build(rows, **kwargs):
    return span_auto.build(rows, axis=0, site=dict(low=0., high=3000., slab=4400.),
                           with_kit=True, **kwargs)


def node(plan, index=0, seat=1):
    return [p for p in plan['kit']['parts'] if p['node'] == 'Б%d · П%d' % (index+1, seat)]


def values(prepared, key, factor=1.):
    return [v for k, name, v in span_lower.evaluate(prepared, factor) if k == key]


class LowerHangers(unittest.TestCase):
    def ready(self, plan, index=0):
        prepared = span_lower.prepare(plan, index)
        self.assertEqual(prepared['issues'], [])
        return prepared

    def test_reactions_from_actual_points_and_dead_weight_once(self):
        plan = build([row()], pickups={'1': (400., 100.)}, left=True, right=True,
                     reach=None, catalog_tie=True)
        for i in (0, 1):
            prepared = self.ready(plan, i)
            fixed = sum(p['kg'] for p in node(plan, i)) * beam_loads.G
            for factor in (0., 1., 2.5):
                left, right = values(prepared, 'rod', factor)
                self.assertAlmostEqual(left, fixed/2. + factor*10.*beam_loads.G)
                self.assertAlmostEqual(right, fixed/2. + factor*30.*beam_loads.G)
                self.assertAlmostEqual(values(prepared, 'pad', factor)[0], left+right)
            self.assertFalse(values(prepared, 'stress'))
            self.assertFalse(values(prepared, 'sag'))

    def test_crossbar_equivalent_to_beam_solver_between_rod_axes(self):
        plan = build([row(kind='duct')], profile=3)
        prepared = self.ready(plan)
        channel = next(p for p in node(plan) if p['kind'] == 'profile')
        pts = plan['beams'][0]['points']
        span = pts[1]['x'] - pts[0]['x']
        self.assertAlmostEqual(channel['length'], span + 60.)
        for factor in (0., 1., 12.):
            force = sum(p['kg'] for p in pts) * factor * beam_loads.G
            loads = [dict(id='x', mode=3, x1=span/2., force=force)] if force else []
            expected = beam_loads.study(loads, span, 2, distributed_kg=channel['kg'])
            self.assertAlmostEqual(values(prepared, 'stress', factor)[0], expected['stress_mpa'])
            self.assertAlmostEqual(values(prepared, 'sag', factor)[0],
                                   expected['max_abs_deflection_mm']/span, places=12)
        roots = span_lower.evaluate(prepared, 1.)
        self.assertTrue(any('прогиб' in title for key, title, v in roots if key == 'sag'))
        self.assertTrue(any('напряжение' in title for key, title, v in roots if key == 'stress'))

    def test_clamp_includes_insulation_and_ignores_ceiling_studs(self):
        duct = dict(row(kind='duct'), ports=[
            dict(key=str(i), shape='round', d=600., xyz=[s,750.,2300.])
            for i, s in enumerate((0.,1200.))])
        jacket = dict(id='2', name='Слой', kind='insulation', host='1', mass_kg=3.,
                      thickness_mm=10., bounds_mm=[0.,440.,1990.,1200.,1060.,2610.])
        plan = build([duct, jacket], support=2)
        prepared = self.ready(plan)
        expected = (83. + sum(p['kg'] for p in node(plan))) * beam_loads.G
        self.assertEqual(len(values(prepared, 'rod')), 1)
        self.assertAlmostEqual(values(prepared, 'rod')[0], expected)
        self.assertAlmostEqual(values(prepared, 'clamp')[0], expected)
        self.assertFalse(values(prepared, 'pad'))

    def test_multiple_seats_serialized_and_reordered(self):
        plan = build([row('a', 80., 1800.), row('b', 60., 400.)])
        plan['kit']['parts'].reverse()
        plan['beams'][0]['points'].reverse()
        prepared = self.ready(json.loads(json.dumps(plan, ensure_ascii=False)))
        totals = [(n,v) for k,n,v in span_lower.evaluate(prepared, 1.) if k == 'pad']
        self.assertEqual(len(totals), 2)
        for seat, payload in ((1,30.), (2,40.)):
            name, force = totals[seat-1]
            self.assertTrue(name.startswith('П%d · ' % seat))
            fixed = sum(p['kg'] for p in node(plan,0,seat))
            self.assertAlmostEqual(force, (fixed+payload)*beam_loads.G)

    def test_shared_seat_combines_loads_without_repeating_hardware(self):
        run = []
        for i, uid in enumerate(('1','2','3')):
            other = {'1':['2'], '2':['1','3'], '3':['2']}[uid]
            run.append(dict(row(uid,i+1.,kind='duct'), bounds_mm=[300*i,400,0,300*i+300,800,400],
                            ports=[dict(other=n,key=n,other_key=uid,shape='rect',w=400,h=400) for n in other]))
        plan = build(run)
        for i, kg in enumerate((2., 4.)):
            prepared = self.ready(plan, i)
            self.assertEqual(len(values(prepared, 'rod')), 2)
            self.assertEqual(len(values(prepared, 'sag')), 1)
            fixed = sum(p['kg'] for p in node(plan, i))
            self.assertAlmostEqual(sum(values(prepared, 'rod')), (fixed+kg)*beam_loads.G)

    def test_missing_data_does_not_produce_dummy_results(self):
        cases = [build([row(mass=None)]), build([row()]), build([row()]), build([row()])]
        cases[1].pop('kit')
        rod = next(p for p in node(cases[2]) if p['kind'] == 'rod')
        cases[2]['kit']['parts'].remove(rod)
        node(cases[3])[0]['bearing'] = []
        for plan in cases:
            prepared = span_lower.prepare(plan, 0)
            self.assertTrue(prepared['issues'])
            self.assertEqual(span_lower.evaluate(prepared, 1.), [])

    def test_factor_cannot_be_nan_negative_or_infinite(self):
        prepared = self.ready(build([row()]))
        for factor in (-1., float('nan'), float('inf')):
            self.assertRaises(ValueError, span_lower.evaluate, prepared, factor)


if __name__ == '__main__':
    unittest.main()
