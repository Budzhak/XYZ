# -*- coding: utf-8 -*-
"""Сравнение ведомости с оригинальными картами без добавления фиктивных деталей."""
from __future__ import unicode_literals
from collections import Counter
import unittest
from pathlib import Path
import sys
DATA = Path(__file__).resolve().parents[1] / 'lib' / 'xyz_roof'
if str(DATA.parent) not in sys.path:
    sys.path.insert(0, str(DATA.parent))
LIB = DATA
from xyz_roof import assembly, schedule_data
import json

cards = [c for c in assembly.catalog() if not c.get('blocked')]
assets = {}
for path in ('preview.json', 'nodes/parts.json', 'nodes/parts62.json', 'nodes/fasteners.json'):
    assets.update(json.loads((LIB / path).read_text('utf-8-sig')))


def create(c,length=None,edits=None):
    n = c['supports']//2 if c else 3
    l = length or (c['length'] if c else 1600)
    b = c['width'] if c and length is None else 771
    h = c['height'] if c else 1000
    data = assembly.make(l,b,h,n,c,True,bool(edits and edits.get('_excluded')))
    config = assembly.edit(data,c,edits or {},assets)
    layout = (config['length'],config['width'],config['height'],n,0,0,0,0,c)
    selection = {'items':[dict(id=101,uid='unit-101',name='Unit')]}
    return schedule_data.build(config,layout,selection,bool(edits)),config



class QuantityAuditTests(unittest.TestCase):
    def test_check_all_original_cards(self):
        flagged = []
        for c in cards:
            data, config = create(c)
            expected, actual = Counter(), Counter()
            for item in c['parts']:
                expected[item['sku']] += item['qty']
            for row in data['rows']:
                actual[row['sku']] += row['qty']
            self.assertEqual(len(data['drawing']), sum(actual.values()))
            self.assertEqual(bool(data['quantity_warning']), actual != expected, c['code'])
            if data['quantity_warning']:
                flagged.append(c['code'])
                self.assertEqual(data['notes'][0], data['quantity_warning'])
                delta = (expected-actual) + (actual-expected)
                for sku in delta:
                    part = '%s — в ведомости %d шт., по карте %d шт.' % (sku, actual[sku], expected[sku])
                    self.assertTrue(any(part in line for line in data['notes']), (c['code'], part))
        self.assertEqual(11, len(flagged))

    def test_missing_clamps(self):
        card = next(c for c in cards if c['code'] == 'РКТ 2015-1900')
        data, config = create(card)
        self.assertIn('157 шт., по карте 217 шт.', data['quantity_warning'])
        self.assertIn('09380004 — в ведомости 0 шт., по карте 6 шт.', '\n'.join(data['notes']))
        self.assertNotIn('09380004', [r['sku'] for r in data['rows']])

    def test_no_original_totals_after_edits(self):
        card = next(c for c in cards if c['code'] == 'РКТ 2015-1900')
        edited, _ = create(card, 939, {'_excluded':{'base2','base5'},'_compact':True})
        self.assertFalse(edited['quantity_warning'])
        self.assertIn('Сверка с исходной картой не применяется.', '\n'.join(edited['notes']))
        self.assertFalse(create(None)[0]['quantity_warning'])

    def test_equal_totals_different_skus(self):
        a = schedule_data._audit(cards[0], {'09376002':2}, {'09384003':2})
        self.assertEqual(3, len(a))
        self.assertIn('09376002 — в ведомости 0 шт., по карте 2 шт.', a[1])
        self.assertIn('09384003 — в ведомости 2 шт., по карте 0 шт.', a[2])