# -*- coding: utf-8 -*-
"""Synthetic limits. Distinguish the whole frame from forces at a single support."""
from __future__ import unicode_literals
import unittest
import sys
import os
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from test_roof_span_assessment import assessment
from xyz_roof import span_readout as view

class FrameReadout(unittest.TestCase):
    def test_mass_and_forces(self):
        r=dict(wall=2,brace=1.5,rod=1.2,pad=1.5,shear=3)
        a=assessment(ratings=r)
        self.assertIn('298,9 кг',view.title(a))
        self.assertEqual([70.,70.],[b['kg'] for b in a['rows']])
        a=assessment(ratings=dict(r,brace_pull=30*view.KN_PER_KGF))
        self.assertEqual(a['state'],'fail')
        self.assertIn('117,7 кг',view.title(a))
        t=next(t for t in a['rows'][0]['supports'] if t['key']=='brace' and t['side']==0)
        self.assertEqual(view.marker(t),'Л2')
        self.assertIn('34,7 кгс',view.direct(t))
        self.assertIn('35,3 кгс',view.vert(t))
        self.assertEqual('49,5 кгс',view.force(t['total']))
        self.assertIn('4,7 кгс',view.compare_pull(t,a))
        self.assertTrue(all(view.cell_tips(t,a)))

    def test_missing_limits(self):
        a=assessment()
        self.assertIsNone(a['capacity'])
        self.assertNotIn('Предел всей рамы',view.title(a))
        self.assertIn('Проверена часть',view.title(a))
        self.assertIn('ориентир',view.benchmark(a))
