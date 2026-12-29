# -*- coding: utf-8 -*-
"""The comparison does not imply a purchase of the underlying wall or slab kit."""
from __future__ import unicode_literals
import os
import sys
import unittest
import json
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
from xyz_roof import frame_request, span_auto, span_bridge, span_bridge_request as request, span_readout


def sample(support=1, with_kit=True):
    unit = dict(id='23', kind='equipment', name='Установка <A>', mass_kg=140.,
                bounds_mm=[0.,640.,2200.,1200.,1655.,2600.])
    plan = span_auto.build([unit], axis=0, site=dict(low=0.,high=2300.,slab=4400.),
                           support=support, with_kit=with_kit, catalog_tie=True,
                           reach=None, left=True, right=True)
    return span_bridge.study(plan, '23', 2000., 200., 2)


class TestRequest(unittest.TestCase):
    def test_comparison_has_no_implicit_order(self):
        data = sample()
        initial = json.dumps(data, sort_keys=True)
        req = request.prepare(data, 'ПР-05')
        self.assertEqual(req['order'], [])
        self.assertEqual(initial, json.dumps(data, sort_keys=True))
        self.assertEqual(req, request.prepare(json.loads(initial), 'ПР-05'))
        page = frame_request.render(req)
        self.assertIn('Установка &lt;A&gt;', page)
        self.assertIn('ПР-05', page)
        self.assertIn('Б1, Б2', page)
        self.assertIn(span_readout.cap_fmt(data['after_limit_kg'])+' кг', page)
        self.assertIn('Поперёк стены', page)
        self.assertIn('Вдоль стены', page)
        self.assertIn('подобрать крепление', page.lower())
        for title, headers, rows in req['tables']:
            self.assertTrue(all(len(row)==len(headers) for row in rows), title)
        rows = req['tables'][2][2]
        self.assertEqual([row[0] for row in rows], ['Л', 'Пр'])
        for rail, row in zip(data['rails'], rows):
            self.assertEqual(row[3:], [span_readout.fmt(v,2) for v in
                                      rail['points_kg']+rail['reactions_kg']])

    def test_one_rail_for_round_duct(self):
        duct = dict(id='48', kind='duct', name='Круглый канал', mass_kg=30.,
                    bounds_mm=[0.,640.,2200.,1800.,1140.,2700.],
                    ports=[dict(d=500, shape='round', key='0', xyz=[0.,890.,2450.])])
        plan = span_auto.build([duct], axis=0, site=dict(low=0.,high=2300.,slab=4400.),
                               with_kit=True, totals={'48':30.})
        query = request.prepare(span_bridge.study(plan, '48', 2000., 100.), 'ПР-06')
        self.assertEqual('1', query['tables'][0][2][1][2])
        self.assertEqual('2', query['tables'][0][2][2][2])
        self.assertEqual(1, len(query['tables'][2][2]))
        self.assertFalse(query['order'])

    def test_known_limits_are_separate_from_profile_limit(self):
        d = sample()
        d.update(before_known_kg=None, after_known_kg=185.84, after_by='Узел испытания')
        req = request.prepare(d, 'ПР-08')
        page = frame_request.render(req)
        self.assertIn('Узел испытания', page)
        self.assertIn('185,8 кг', page)
        self.assertIn('нет оценки', page)
        self.assertIn('верхним узлам', page)
        self.assertIn(d['after_peak'], page)
        self.assertIn(d['before_peak'], page)

    def test_slab_has_no_duplicate_forces(self):
        query = request.prepare(sample(2), 'ПР-09')
        caption, columns, rows = query['tables'][-1]
        self.assertIn('Усилие на плиту', columns)
        self.assertNotIn('Вдоль стены', columns)
        self.assertEqual(8, len(rows))
        self.assertTrue(all(len(row)==3 for row in rows))

    def test_no_hardware_or_estimate(self):
        data = sample(with_kit=False)
        data['after_limit_kg'] = None
        req = request.prepare(data, 'ПР-10')
        self.assertIn('нет оценки', frame_request.render(req))
        self.assertIn('Усилия на основание не переданы', ' '.join(req['notes']))
        self.assertFalse(req['order'])
        data['rails'].pop()
        with self.assertRaises(ValueError):
            request.prepare(data, 'ПР-10')


if __name__ == '__main__':
    unittest.main()
