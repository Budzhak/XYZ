# -*- coding: utf-8 -*-
import json
from pathlib import Path
import sys
import unittest

LIB = Path(__file__).resolve().parents[1] / 'lib'
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))
from xyz_roof import assembly, floor_check as floor, schedule_data

assets = {}
for path in ('preview.json', 'nodes/parts.json', 'nodes/parts62.json', 'nodes/fasteners.json'):
    assets.update(json.loads((LIB / 'xyz_roof' / path).read_text('utf-8-sig')))


def selected(mass=215.):
    return dict(items=[dict(name='Установка', id=1, equipment=True, mass_kg=mass,
                            bounds=[-469.5, -385.5, 0., 469.5, 385.5, 1695.])], warnings=[])


def drawing(dx=40., card=None, n=2):
    l, b, h = (940., 775., 700.) if not card else (card['length'], card['width'], card['height'])
    cfg = assembly.edit(assembly.make(l, b, h, n, card, True), card, {}, assets)
    layout = (l, b, h, n, dx, 0., 0., 0, card)
    return schedule_data.build(cfg, layout, selected(), False)


class FloorTests(unittest.TestCase):
    def test_irregular_supports_balance_moments(self):
        points = [(40, 100), (35, -80), (-25, 45), (-60, -85)]
        loads = [(10, 10, 75), (-15, 5, 50)]
        forces = floor.reactions(points, loads)
        self.assertAlmostEqual(sum(forces), 125.)
        for k in (0, 1):
            self.assertAlmostEqual(sum(p[k]*v for p, v in zip(points, forces)),
                                   sum(p[k]*p[2] for p in loads))

    def test_off_base_or_degenerate(self):
        for points in [[(0, 0), (1, 0), (0, 1)], [(1, 0), (2, 0), (3, 0)]]:
            with self.assertRaises(ValueError):
                floor.reactions(points, [(100, 100, 10)])

    def test_centre_and_offset(self):
        a = floor.evaluate(drawing(dx=0.), selected(), 2)
        r = a['rows']
        self.assertEqual(len(r), 4)
        self.assertAlmostEqual(r[0]['value'], (a['frame']+215.)/4)
        a = floor.evaluate(drawing(), selected(), 2)
        self.assertAlmostEqual(a['frame'], 33.11, delta=.05)
        self.assertAlmostEqual(sum(p['value'] for p in a['rows']), a['frame']+215.)
        self.assertAlmostEqual(a['peak']['value'], 66.6, delta=.05)
        self.assertAlmostEqual(a['peak']['bound']*floor.KGF, 7.)
        self.assertIsNone(a['limit'])
        self.assertLess(a['partial_limit'], a['foot_kg'])
        self.assertAlmostEqual(a['partial_limit'], a['study']['limit'])
        self.assertFalse(a['fail'])

    def test_cross_capacity_limit(self):
        p = drawing()
        limit = floor.evaluate(p, selected(), 2)['study']['limit']
        below = floor.evaluate(p, selected(limit-.1), 2)
        above = floor.evaluate(p, selected(limit+.1), 2)
        self.assertEqual(len(below['study']['checks']), 4)
        self.assertLess(below['study']['peak']['ratio'], 1.)
        self.assertGreater(above['study']['peak']['ratio'], 1.)
        self.assertTrue(above['fail'])
        self.assertFalse(below['fail'])

    def test_unknowns_and_unsupported_geometry(self):
        p = drawing()
        a = floor.evaluate(p, selected(None), 2, manual=400)
        self.assertIsNone(a['peak'])
        self.assertIsNone(a['study'])
        self.assertAlmostEqual(a['q'], 400)
        a = floor.evaluate(p, selected(), 0)
        self.assertIsNone(a['foot_kg'])
        self.assertIsNone(a['rows'][0]['bound'])
        self.assertIsNone(floor.evaluate(drawing(dx=150.), selected(), 2)['study'])
        self.assertIsNone(floor.evaluate(drawing(n=3), selected(), 2)['study'])
        review = dict(selected(), mass_review=True)
        a = floor.evaluate(p, review, 2)
        self.assertIsNone(a['study'])
        self.assertIsNone(a['foot_kg'])

    def test_manual_values(self):
        p = drawing()
        a = floor.evaluate(p, selected(), 2, manual=160., weight='40,2', confirmed=200.)
        self.assertEqual(a['q'], 215.)
        self.assertTrue(a['fail'])
        self.assertAlmostEqual(sum(r['value'] for r in a['rows']), 255.2)
        for t in (0., -1., 'inf', 'n/a'):
            with self.assertRaises(ValueError):
                floor.evaluate(p, selected(), 2, confirmed=t)

    def test_card_valid_only_on_original(self):
        cards = [c for c in assembly.catalog() if not c.get('blocked')]
        for c in cards:
            p = drawing(dx=0, card=c, n=c['supports']//2)
            a = floor.evaluate(p, selected(), 2, card=c)
            self.assertEqual(a['limit'], c['load_kg'])
            self.assertAlmostEqual(sum(r['value'] for r in a['rows']), 215.+a['frame'])
            self.assertTrue(floor.report(p, a, 'Р-02')['order'])
            if c['series'] == 'H':
                p['dimensions_mm'][0] += 5.
                self.assertIsNone(floor.evaluate(p, selected(), 2, card=c)['limit'])
            p['modified'] = True
            self.assertIsNone(floor.evaluate(p, selected(), 2, card=c)['limit'])

    def test_report_and_kerf(self):
        p = drawing()
        a = floor.evaluate(p, selected(), 2)
        report = floor.report(p, a, 'Р-01')
        self.assertTrue(any('прогиб' in title for title, _, _ in report['tables']))
        order, urls = floor._stock([dict(sku='09369002', qty=3, length_mm=1500.),
                                    dict(sku='09386004', qty=4), dict(sku='', qty=12)])
        self.assertEqual({sku: qty for sku, _, qty, _ in order}, {'09369002': 3, '09386004': 4})
        self.assertEqual(len(urls), 2)
