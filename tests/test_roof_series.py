# -*- coding: utf-8 -*-
"""Автономные проверки геометрии N, L и S. Не запускают Revit."""
from __future__ import unicode_literals

import collections
import copy
import io
import json
import os
import sys
import unittest

from pathlib import Path
import sys
DATA = Path(__file__).resolve().parents[1] / 'lib' / 'xyz_roof'
if str(DATA.parent) not in sys.path:
    sys.path.insert(0, str(DATA.parent))
root = str(DATA)
from xyz_roof import series


def load(name):
    with io.open(os.path.join(root, name), 'r', encoding='utf-8-sig') as file:
        return json.load(file)


cards = load('other.json')['cards']
assets = load('preview.json')
assets.update(load('nodes/parts.json'))
assets.update(load('nodes/parts62.json'))


def of(data, role):
    return [p for p in data['items'] if p['role'] == role]


class Series(unittest.TestCase):
    def test_available_models_and_dimensions(self):
        complete = []
        for c in cards:
            intact = copy.deepcopy(c)
            a = series.build(c, c['height'], True)
            self.assertEqual(intact, c)
            if c.get('warning'):
                self.assertEqual(a['blocked'], c['warning'])
                self.assertFalse(a['items'])
                continue
            self.assertFalse(a['blocked'], a['blocked'])
            complete.append(c['code'])
            for p in a['items']:
                model = '09369002' if p['key'] == '09369003' else p['key']
                self.assertIn(model, assets)
                self.assertGreater(min(abs(v) for v in p['scale']), 0.)
            for role, name, size in (('long', 'Продольная', 'length'), ('cross', 'Поперечная', 'width')):
                spec, = [p for p in c['parts'] if p['name'].startswith(name)]
                self.assertEqual(a[size], spec['length_mm'])
                self.assertEqual(len(of(a, role)), spec['qty'])
                for p in of(a, role):
                    axis = 1 if p['key'] == 'upper' else 0
                    self.assertAlmostEqual(assets[p['key']][0][axis]*p['scale'][axis], a[size])
                    self.assertEqual(p['rot'], 90 if axis == 0 and role == 'cross' else 0)
                    self.assertEqual(assets[p['key']][0][2], 62. if spec['sku'].startswith('09370') else 41.)
            layers = sorted((p['z'], assets[p['key']][0][2]) for p in (
                of(a, 'long')[0], of(a, 'cross')[0]))
            self.assertAlmostEqual(layers[1][0] + layers[1][1]*.5, 0)
            self.assertAlmostEqual(layers[0][0]+layers[0][1]*.5, layers[1][0]-layers[1][1]*.5)
        self.assertEqual(len(complete), 16)

    def test_support_placement_and_seat(self):
        for c in cards:
            if c.get('warning'):
                continue
            a = series.build(c, c['height'], True)
            bases, posts = of(a, 'base'), of(a, 'post')
            self.assertEqual(len(bases), c['supports'])
            self.assertEqual(len(posts), len(bases) if c['series'] != 'N' else 0)
            for i, b in enumerate(bases):
                size = assets[b['key']][0][0]
                self.assertAlmostEqual(b['z'] - (73.2 if size == 480 else 0.), -a['height'])
                for t in bases[:i]:
                    self.assertGreaterEqual(max(abs(b['x']-t['x']), abs(b['y']-t['y'])), size)
                if posts:
                    p = posts[i]
                    self.assertEqual((b['x'], b['y']), (p['x'], p['y']))
                    self.assertAlmostEqual(p['z']-462.3*p['scale'][2]+a['height'], 75.4 if size == 480 else 17.5)
                    self.assertAlmostEqual(924.6*p['scale'][2], c['parts'][1]['length_mm'])
                else:
                    self.assertEqual(b['rot'], 90)
                    cross, = [p for p in of(a, 'cross') if p['x'] == b['x']]
                    self.assertAlmostEqual(cross['z']-20.5, b['z']+80.)
                    self.assertIn(a['height'], [162., 183.])
                    self.assertIn('без', a['notes'].lower())

    def test_no_dummy_62_or_unverified_card(self):
        for c in cards:
            need = c.get('warning') or any(p['sku'].startswith('09370') for p in c['parts'])
            b = series.build(c, c['height'])
            self.assertEqual(bool(b['blocked']), bool(need))
            self.assertEqual(bool(b['items']), not need)
            if need and not c.get('warning'):
                self.assertIn('41×62', b['blocked'])
        broken = copy.deepcopy(cards[0])
        broken['parts'][2]['length_mm'] = 250
        self.assertFalse(series.build(broken, 150)['items'])

    def test_cuts_and_height(self):
        for c in cards:
            if c['series'] == 'N':
                continue
            self.assertTrue(series.build(c, c['height_min']-1, True)['blocked'])
            self.assertTrue(series.build(c, c['height_max']+1, True)['blocked'])
            upper = series.build(c, c['height_max'], True)
            shorter = series.build(c, c['height_max']-10, True)
            self.assertFalse(shorter['blocked'])
            for p, q in zip(of(upper, 'post'), of(shorter, 'post')):
                self.assertAlmostEqual((p['scale'][2]-q['scale'][2])*924.6, 10)
                self.assertAlmostEqual(p['z']+462.3*p['scale'][2], q['z']+462.3*q['scale'][2])
            if c['node'] == 3:
                self.assertEqual(sum(i['key'] == '09374001' for i in of(upper, 'fix')), c['supports'])

    def test_visible_fasteners_never_exceed_specification(self):
        codes = {'cap21.end': '09379004', 'cap41.end': '09379005',
                 'saddle41': '09380002', 'saddle62': '09380003',
                 'lower.angle8': '09253001', 'upper.angle': '09253003',
                 'bolt.down': '09384003', 'bolt.y': '09384003'}
        for c in cards:
            if c.get('warning'):
                continue
            a = series.build(c, c['height'], True)
            qty = dict((p['sku'], p['qty']) for p in c['parts'])
            shown = collections.Counter(codes.get(p['key'], p['key']) for p in of(a, 'fix'))
            for sku, count in shown.items():
                self.assertLessEqual(count, qty[sku])
            if c['code'] == 'РК 1815-500':
                self.assertEqual(shown['09380003'], 0)
                self.assertIn('нижней балкой', a['notes'])
            elif c['series'] != 'N':
                self.assertEqual(shown['09384003'], qty['09384003'])
            if shown.get('09380003'):
                self.assertIn('61 мм', a['notes'])


if __name__ == '__main__':
    unittest.main()
