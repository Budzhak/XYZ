# -*- coding: utf-8 -*-
import json
import os
import unittest
from pathlib import Path
import sys
DATA = Path(__file__).resolve().parents[1] / 'lib' / 'xyz_roof'
if str(DATA.parent) not in sys.path:
    sys.path.insert(0, str(DATA.parent))

from xyz_roof import assembly
from xyz_roof import constraints


src = DATA
assets = {}
for path in ('preview.json', 'nodes/parts.json', 'nodes/parts62.json', 'nodes/fasteners.json'):
    assets.update(json.loads((src/path).read_text('utf-8-sig')))
cards = [c for c in assembly.catalog() if not c.get('blocked')]


def draw(c, length=None, edits=None):
    changes = edits or {}
    n = c['supports']//2 if c else 3
    data = assembly.make(length or (c['length'] if c else 1600), 771 if not c or c['series']=='H' else c['width'],
                         c['height'] if c else 1000,n,c,True,bool(changes.get('_excluded')))
    return assembly.edit(data,c,changes,assets)


def ids(data, role):
    return [p['id'] for p in data['items'] if p['role']==role]


class Exclusion(unittest.TestCase):
    def assert_coherent(self, items):
        present = {p['id'] for p in items}
        self.assertEqual(len(items), len(present))
        for p in items:
            self.assertTrue(p['key'] in assets or p['key']=='09369003')
            self.assertTrue(set(p.get('needs', ())).issubset(present), p)
            self.assertTrue(set(p.get('metals', ())).issubset(present), p)
            if p['role']=='fix':
                self.assertTrue(p['needs'], p)
            for attr in ('pair','station'):
                if attr in p:self.assertIn(p[attr],present)

    def test_middle_arms_939(self):
        for c in cards:
            if c['series']!='H':continue
            base = draw(c)
            omitted = constraints.middle(base['items'])
            self.assertEqual(c['supports']-4, len(omitted))
            compact = draw(c,939,{'_excluded':omitted,'_compact':True})
            self.assertEqual(compact['gap'],318)
            self.assertEqual(4,len(ids(compact,'base')))
            self.assertEqual(4,len(ids(compact,'post')))
            self.assertEqual(2,len(ids(compact,'cross')))
            self.assertEqual(2,len(ids(compact,'long')))
            self.assert_coherent(compact['items'])
            self.assertEqual(len(base['items']),len(compact['items'])+len(compact['omitted']))

    def test_first_and_middle_station(self):
        c=cards[0]
        self.assertEqual(c['code'],'РКТ 2015-1900')
        step=draw(c,1121)
        self.assertEqual(step['gap'],10)
        pair=draw(c,1121,{'_excluded':{'base2','post5'}})
        row=draw(c,1121,{'_excluded':{'cross2'}})
        self.assertEqual(pair['items'],row['items'])
        self.assertEqual(4,len(ids(pair,'post')))
        self.assertEqual(24,len([p for p in row['items'] if p['key'].startswith('nut.')]))
        self.assertEqual(24,len([p for p in row['items'] if p['key'].startswith('washer.')]))
        self.assert_coherent(row['items'])
        partial=draw(c,1121,{'_excluded':{'post2'}})
        self.assertEqual(5,len(ids(partial,'post')))
        self.assertEqual(5,len(ids(partial,'base')))
        self.assertEqual(3,len(ids(partial,'cross')))
        self.assert_coherent(partial['items'])

    def test_overlap_rejected_after_exclusion(self):
        with self.assertRaises(ValueError):draw(cards[0],939)
        with self.assertRaises(ValueError):draw(cards[0],939,{'_excluded':{'base2'}})
        with self.assertRaises(ValueError):draw(cards[0],939,{'_excluded':{'cross1'}})
        with self.assertRaises(ValueError):draw(cards[0],600,{'_excluded':{'cross2'}})

    def test_dependencies_in_all_series(self):
        self.assertEqual(len(cards),23)
        for c in cards+[None]:
            base=draw(c)
            self.assert_coherent(base['items'])
            for role in ('base','post','long','cross'):
                targets=ids(base,role)
                if not targets:continue
                for part_ids in ([targets[0]],targets):
                    overlay=draw(c,edits={'_excluded':set(part_ids)})
                    self.assert_coherent(overlay['items'])
                    self.assertFalse(set(part_ids).intersection(ids(overlay,role)))
                    self.assertEqual(len(base['items']),len(overlay['items'])+len(overlay['omitted']))

    def test_hide_and_restore(self):
        start=draw(cards[0])
        hidden=constraints.linked(start['items'],{'base2'})
        self.assertEqual(hidden,{'base2'})
        self.assertEqual(start,draw(cards[0]))
        self.assertFalse(constraints.linked(start['items'],set()))
        self.assertRaises(ValueError,constraints.retain,start['items'],{p['id'] for p in start['items']})

    def test_nut_and_bolt_remain_one_set(self):
        for c in cards:
            init=draw(c)
            for piece in init['items']:
                if not piece['key'].startswith('nut.'):continue
                b=init['items'][piece['bolt_index']]
                remove_b=constraints.linked(init['items'],{b['id']},True)
                remove_n=constraints.linked(init['items'],{piece['id']},True)
                self.assertEqual(remove_n,remove_b)
                self.assertEqual(len(remove_n),3)
                break

    def test_mixed_omissions_and_new_sections(self):
        c=cards[0]
        changes={'_excluded':{'cross2'},'long1':'09370002','long2':'09370002','base1':'09386008'}
        config=draw(c,939,changes)
        self.assertEqual(4,len(ids(config,'base')))
        self.assertFalse(ids(config,'fix'))
        self.assert_coherent(config['items'])
        self.assertEqual('09386008',next(p for p in config['items'] if p['id']=='base1')['key'])
