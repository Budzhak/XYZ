# -*- coding: utf-8 -*-
"""Автономные проверки узла Termoclip, без записи в проект Revit."""
import collections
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
from xyz_roof import assembly
from xyz_roof import hardware as hw

class Fasteners(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with io.open(os.path.join(root, 'nodes', 'fasteners.json'), encoding='utf-8') as f:
            cls.assets=json.load(f)
        cls.cards=[c for c in assembly.catalog() if not c.get('blocked')]

    def model(self, card):
        data=assembly.make(card['length'],card['width'],card['height'],card['supports']//2,card,True)
        items=data['items']
        hw.add_fasteners(items,card)
        return items

    def test_fastener_geometry(self):
        for direction in ('y','up','down'):
            for key,dimensions in [('nut',[8.,17.6,34.5]),('clip',[16.,29.5,47.]),
                                   ('washer',[1.875,27.76,27.76])]:
                sku=key+'.'+direction
                size,pts,indices=self.assets[sku]
                for actual, expected in zip(sorted(size),dimensions):
                    self.assertAlmostEqual(actual,expected,delta=.1)
                self.assertGreater(len(indices),0)
                self.assertEqual(len(indices)%3,0)
                self.assertGreaterEqual(min(indices),0)
                self.assertLess(max(indices),len(pts))
                self.assertEqual(sku in hw.CODES, key!='clip')

    def test_card_totals(self):
        self.assertEqual(len(self.cards),23)
        for card in self.cards:
            items=self.model(card)
            before=repr(items)
            hw.add_fasteners(items,card)
            self.assertEqual(repr(items),before)
            counts=collections.Counter(hw.CODES.get(v['key'],v['key']) for v in items)
            qty=dict((p['sku'],p['qty']) for p in card['parts'])
            for sku in (hw.WASHER,hw.BOLT,hw.NUT):
                self.assertLessEqual(counts[sku],qty[sku])
            self.assertEqual(counts[hw.WASHER],counts[hw.BOLT])
            if card['series']=='H':
                expected=36 if card['code'].endswith('2015-1900') else qty[hw.BOLT]
                self.assertEqual(counts[hw.NUT],expected)
                self.assertEqual(counts[hw.WASHER],expected)
            if card['series']=='N':
                self.assertEqual(counts[hw.NUT],0)

    def test_bolt_axes_and_contact(self):
        for card in self.cards:
            items=self.model(card)
            for p in items:
                if 'bolt_index' not in p:
                    continue
                b=items[p['bolt_index']]
                self.assertIn(b['key'],hw.BOLTS)
                self.assertIn(p['key'],self.assets)
                axis='y' if b['key']=='bolt.y' else 'z'
                sign=1 if b['key']==hw.BOLT or (axis=='y' and b['rot']==0) else -1
                for other in 'xyz':
                    if other!=axis:
                        self.assertEqual(p[other],b[other])
                gap=(b[axis]-p[axis])*sign
                if p['key'].startswith('washer.'):
                    self.assertAlmostEqual(gap,hw.THICKNESS)
                else:
                    self.assertLessEqual(gap+7.9048,30)
                    self.assertAlmostEqual(min(abs(gap-(hw.THICKNESS+hw.LIP+d)) for d in (3.,4.)),0.)
                    self.assertIn('clip.'+p['key'][4:],self.assets)

    def test_six_lower_fasteners_at_brace_slots(self):
        card=next(c for c in self.cards if c['code'].endswith('2015-1900'))
        items=self.model(card)
        posts=[v for v in items if v['role']=='post']
        self.assertEqual(len(posts),6)
        for post in posts:
            sign=-1. if post['rot']==180 else 1.
            nuts=[v for v in items if v['key']=='nut.y' and v['x']==post['x']
                  and v['rot']==post['rot'] and abs(v['z']+418.6)<.01]
            self.assertEqual(len(nuts),1)
            nut=nuts[0]
            self.assertAlmostEqual((nut['y']-post['y'])*sign,13.)
            bolt=items[nut['bolt_index']]
            self.assertAlmostEqual((bolt['y']-post['y'])*sign,24.5+hw.THICKNESS)
            self.assertTrue(any(v['key']==hw.BRACE and v['x']==bolt['x'] and v['rot']==post['rot']
                                and abs(v['z']-254.6-bolt['z'])<.01 for v in items))

if __name__=='__main__':
    unittest.main()
