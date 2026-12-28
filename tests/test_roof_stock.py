# -*- coding: utf-8 -*-
import copy
import json
from pathlib import Path
import sys
import unittest

LIB = Path(__file__).resolve().parents[1] / 'lib'
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))
from xyz_roof import assembly, profile_stock as stock, schedule_data

assets = {}
for path in ('preview.json', 'nodes/parts.json', 'nodes/parts62.json', 'nodes/fasteners.json'):
    assets.update(json.loads((LIB / 'xyz_roof' / path).read_text('utf-8-sig')))

cards = [c for c in assembly.catalog() if not c.get('blocked')]


def build(l=3000, b=775, h=700, card=None, changes=None):
    n = card['supports']//2 if card else 4
    cfg = assembly.edit(assembly.make(l,b,h,n,card,True),card,changes or {},assets)
    dims = (cfg['length'],cfg['width'],cfg['height'],n,0,0,0,0,card)
    data = schedule_data.build(cfg,dims,{'items':[]},bool(changes))
    return cfg, data, dims


class RoofStockTests(unittest.TestCase):
    def test_upward_only_at_automatic_selection(self):
        for raw,expected in [((2999,771),(3000,775)), ((3000+1e-10,775),(3000,775)),
                             ((3000.0001,775.01),(3005,780)), ((938.9,770.8),(940,775))]:
            self.assertEqual(expected,stock.automatic(*raw))
            self.assertEqual(expected[::-1],stock.automatic(*raw[::-1]))
            self.assertTrue(stock.stepped(*expected))
        self.assertFalse(stock.stepped(3000,771))
        self.assertEqual((480,400),stock.automatic(220,280,(480,399)))
        self.assertEqual((625,340),stock.automatic(200,100,assembly.h_min(2)))
        self.assertEqual((1605,360),stock.h_size(939,200,assembly.h_min(4)))
        _,data,_=build(2999,771,700.075)
        self.assertEqual(data['dimensions_mm'],[2999,771,700.075])

    def test_db_allowances_all_axes(self):
        cfg,data,_=build()
        self.assertEqual([3000,775,700],data['dimensions_mm'])
        actual={row['name']:(row['sku'],row['length_mm']) for row in data['rows']}
        self.assertEqual(('09369003',3040),actual['Балка продольная 41×41'])
        self.assertEqual(('09369002',825),actual['Траверса 41×41'])
        self.assertEqual(('09369002',624.6),actual['Стойка 41×41'])
        self.assertEqual((6000,6000,6000),stock.db_cuts(5960,5950,6075.4))
        for dims in ((5960.001,775,700),(3000,5950.001,700),(3000,775,6075.401)):
            with self.assertRaisesRegex(ValueError,'6000'):build(*dims)

    def test_3m_and_6m(self):
        for section,a,b in [(41,'09369002','09369003'),(62,'09370002','09370003'),
                            (82,'09369102','09369103'),(124,'09371101','09371101')]:
            self.assertEqual(a,stock.sku(section,3000))
            self.assertEqual(b,stock.sku(section,3000.0001,a))
            self.assertEqual(b,stock.sku(section,6000))
            self.assertEqual(b,stock.sku(section,1500,b))
            with self.assertRaises(ValueError):stock.sku(section,6000.0001)

    def test_replacement_and_post_after_change_of_seat(self):
        for key,sku in [('09370002','09370003'),('09369102','09369103'),('09371101','09371101')]:
            cfg,data,_=build(changes={'long1':key})
            part=next(x for x in cfg['items'] if x['id']=='long1')
            self.assertIn(sku,assembly.stock(key,part))
            self.assertIn((sku,3040),[(row['sku'],row['length_mm']) for row in data['rows']])
        cfg,data,_=build(h=3075.4,changes={'base1':'09386008'})
        self.assertIn(('09369003',3057.9),[(row['sku'],row['length_mm']) for row in data['rows']])
        post=next(x for x in cfg['items'] if x['id']=='post1')
        self.assertEqual(['09369003'],assembly.alternatives(post,'db',assets))
        with self.assertRaisesRegex(ValueError,'6000'):build(h=6017.51,changes={'base1':'09386008'})

    def test_validated_again_at_schedule_boundary(self):
        cfg,_,dims=build()
        next(x for x in cfg['items'] if x['role']=='long')['span']=6000.001
        with self.assertRaisesRegex(ValueError,'6000'):
            schedule_data.build(cfg,dims,{'items':[]},False)

    def test_h_cut_and_span_warning(self):
        card=next(x for x in cards if x['code']=='РКТ 3015-3600')
        _,data,_=build(card=card)
        self.assertIn(stock.SPAN_NOTE,data['notes'])
        self.assertEqual([600,3000,875],[r['length_mm'] for r in data['rows'] if r['length_mm']])
        self.assertNotIn(stock.SPAN_NOTE,build(b=1500,card=card)[1]['notes'])
        with self.assertRaisesRegex(ValueError,'6000'):build(b=5900.01,card=card)

    def test_factory_lengths(self):
        for card in cards:
            if card['series']=='H':continue
            _,data,_=build(h=card['height'],card=card)
            self.assertNotIn(stock.SPAN_NOTE,data['notes'])
            for row in data['rows']:
                if row['length_mm']:
                    self.assertIn((row['sku'],row['length_mm']),[(v['sku'],v['length_mm']) for v in card['parts']])
            bad=copy.deepcopy(card)
            next(p for p in bad['parts'] if p['name'].startswith('Продольная'))['length_mm']=6001
            with self.assertRaisesRegex(ValueError,'6000'):build(h=card['height'],card=bad)
