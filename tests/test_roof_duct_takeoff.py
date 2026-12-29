# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
from xyz_roof import duct_takeoff as take


def rect(w=600., h=300., **kw):
    return dict(w=w, h=h, **kw)


def circle(d=200., **kw):
    return dict(d=d, **kw)


def row(key, ports, kind='duct', **kw):
    return dict(id=key, kind=kind, ports=ports, **kw)


def total(rows):
    return sum(x['est_kg'] or 0 for x in rows)


class DuctTakeoff(unittest.TestCase):
    def test_rectangular_stub_only_on_fitting_end(self):
        parts = [row('a',[rect(other='b',key='1')],area_m2=1.),
                 row('b',[rect(other='a',key='2')],'fit',area_m2=1.)]
        added = total(take.estimate(parts,dict(stub_mm=50.)))-total(take.estimate(parts))
        self.assertAlmostEqual(added,1.8*.05*.0007*7850.)

    def test_straight_and_layer_no_procurement_reserve(self):
        duct = row('d', [rect(), rect()], run_mm=1000., adsk_area_m2=1.89)
        layer = row('i', [], 'insulation', host='d', thickness_mm=10., density=60.)
        lining = row('l', [], 'lining', host='d', thickness_mm=20., density=50., area_m2=1.5)
        out = take.estimate([layer, duct, lining, layer])
        self.assertAlmostEqual(total(out), 1.8*.0007*7850+1.8*.01*60+1.5*.02*50)
        self.assertIsNone(out[-1]['est_kg'])
        self.assertTrue(out[-1]['incomplete'])
        self.assertNotIn('parts', layer)

    def test_mass_supersedes_body_and_does_not_infer_unitless(self):
        items = [row('u', [], 'equipment', mass_kg=125),
                 row('a', [], 'accessory', info='Масса 49 без единиц', area_m2=4.),
                 row('f', [rect()], 'fit', mass_kg=2, area_m2=9),
                 row('p', [], 'pipe'), row('x', [circle()], 'flex', run_mm=300)]
        out = take.estimate(items)
        self.assertEqual(total(out), 127)
        for i in (1, 3, 4):
            self.assertTrue(out[i]['incomplete'])
            self.assertIsNone(out[i]['est_kg'])

    def test_one_joint_two_frames_one_set_of_hardware(self):
        ports = [rect(other='b', key='0', other_key='1')]
        rows = [row('a', ports+ports, area_m2=1.), row('b', [rect(other='a', key='1', other_key='0')], area_m2=1.)]
        out = take.estimate(rows)
        expected = 2*7850*.0007 + 2*(1.68*.5 + 4*.05) + 4*.024 + 2*.054
        self.assertAlmostEqual(total(out), expected)
        self.assertAlmostEqual(total(take.estimate(rows[::-1])), expected)
        self.assertEqual(sum('Болты' in x for r in out for x in r['parts']), 1)
        self.assertAlmostEqual(total(take.estimate(rows, dict(pitch_mm=600))), expected-2*.054)
        rows[1]['mass_kg'] = 35
        rows[1]['kind'] = 'equipment'
        self.assertAlmostEqual(total(take.estimate(rows)), 35+7850*.0007+1.68*.5+4*.05+4*.024+2*.054)

    def test_direct_and_clipped_connections(self):
        a = row('1', [rect(other='2', key='a')], area_m2=1.)
        b = row('2', [rect(other='1', joint='direct')], area_m2=1.)
        self.assertAlmostEqual(total(take.estimate([a,b])), 2*7850*.0007)
        out = take.estimate([a])
        self.assertTrue(out[0]['incomplete'])
        self.assertAlmostEqual(total(out), 7850*.0007+1.68*.5+4*.05)

    def test_no_automatic_sleeve_at_fitting(self):
        a = row('1', [circle(other='2')], area_m2=1.)
        b = row('2', [circle(other='1')], 'fit', area_m2=1.)
        body = 2*7850*.0005
        sleeve = math.pi*.2*.09*.0005*7850
        self.assertAlmostEqual(total(take.estimate([a,b], dict(round_nipple=1))), body)
        self.assertAlmostEqual(total(take.estimate([a,b], dict(stub_mm=45))), body+sleeve/2)
        b['kind'] = 'duct'
        self.assertAlmostEqual(total(take.estimate([a,b])), body)
        self.assertAlmostEqual(total(take.estimate([a,b], dict(round_nipple=1))), body+sleeve)
        a['ports'][0]['joint'] = 'nipple'
        self.assertAlmostEqual(total(take.estimate([a,b])), body+sleeve)
        b.update(kind='fit', description='Ниппель 200')
        self.assertAlmostEqual(total(take.estimate([a,b])), body)

    def test_two_joint_types_conflict(self):
        a = row('a', [circle(other='b', joint='nipple')], area_m2=.4)
        b = row('b', [circle(other='a', joint='direct')], area_m2=.6)
        out = take.estimate([a,b])
        self.assertAlmostEqual(total(out), 7850*.0005)
        self.assertTrue(out[0]['incomplete'])

    def test_per_joint_override_on_either_end_and_only_on_this_joint(self):
        a = row('a', [circle(other='b', key='0', other_key='1', joint='direct')], area_m2=1.)
        b = row('b', [circle(other='a', key='1', other_key='0', joint='direct'),
                      circle(other='c', key='2', other_key='0')], area_m2=1.)
        c = row('c', [circle(other='b', key='0', other_key='2', joint='nipple')], area_m2=1.)
        body = 3*7850*.0005
        sleeve = math.pi*.2*.09*.0005*7850
        for rows in ([a,b,c], [c,b,a], [b,c,a]):
            self.assertAlmostEqual(total(take.estimate(rows)), body+sleeve)
            for key in (('a','0'),('b','1')):
                out = take.estimate(rows, connections={key: 'nipple'})
                self.assertAlmostEqual(total(out), body+2*sleeve)
            for key in (('c','0'),('b','2')):
                out = take.estimate(rows, dict(round_nipple=1), {key: 'direct'})
                self.assertAlmostEqual(total(out), body)
            out = take.estimate(rows, connections={('a','0'): 'nipple', ('b','1'): 'direct'})
            self.assertTrue(any(x['incomplete'] for x in out))
            self.assertAlmostEqual(total(out), body+sleeve)
        self.assertEqual(a['ports'][0]['joint'], 'direct')

    def test_user_can_request_a_sleeve_at_a_fitting_explicitly(self):
        a = row('a', [circle(other='b', key='left')], area_m2=1.)
        b = row('b', [circle(other='a', key='right')], 'fit', area_m2=1.)
        out = take.estimate([a,b], connections={('b','right'): 'nipple'})
        self.assertAlmostEqual(total(out), (2+math.pi*.2*.09)*.0005*7850)

    def test_transition_shapes(self):
        a = row('a', [rect(),rect(400.,300.)], 'fit', run_mm=300)
        b = row('b', [circle(),circle(400.)], 'fit', run_mm=300)
        c = row('c', [circle(),rect()], 'fit', run_mm=300)
        out = take.estimate([a,b,c])
        self.assertAlmostEqual(out[0]['est_kg'], (.3+.6*math.sqrt(.10))*7850*.0007)
        self.assertAlmostEqual(out[1]['est_kg'], math.pi*.3*math.sqrt(.10)*7850*.0006)
        self.assertGreater(out[2]['est_kg'], math.pi*.2*.3*7850*.0007)
        a.update(description='Переход', area_m2=.1)
        self.assertTrue(take.estimate([a])[0]['incomplete'])

    def test_elbow(self):
        a = row('a', [circle(xyz=[0,0,0]),circle(xyz=[200,200,0])], 'fit',
                description='Отвод 90°')
        self.assertAlmostEqual(total(take.estimate([a])), .2*math.pi*.2*math.pi/2*.0005*7850)

    def test_conflict_and_manual_parameters(self):
        a = row('a', [circle()], area_m2=1., description='б = 0,7 мм · б = 0.6 мм')
        out = take.estimate([a])
        self.assertTrue(out[0]['incomplete'])
        self.assertAlmostEqual(total(out), 7850*.0007)
        a['description'] = ''
        self.assertAlmostEqual(total(take.estimate([a],dict(sheet_mm='0,8'))), 7850*.0008)
        a['thickness_mm'] = .9
        self.assertAlmostEqual(total(take.estimate([a],dict(sheet_mm=.8))), 7850*.0009)
        for cfg in [dict(pitch_mm=0),dict(sheet_mm=-1),dict(round_nipple=2),dict(steel_density='nan')]:
            with self.assertRaises(ValueError):
                take.estimate([a],cfg)

    def test_no_extrapolation(self):
        a = row('a', [circle(2500.)], area_m2=1.)
        b = row('b', [rect(shape='oval')], area_m2=1.)
        for r in take.estimate([a,b]):
            self.assertTrue(r['incomplete'])
            self.assertIsNone(r['est_kg'])


if __name__ == '__main__':
    unittest.main()
