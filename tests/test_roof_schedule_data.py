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
from xyz_roof import schedule_data

src = DATA
assets={}
for path in ('preview.json', 'nodes/parts.json', 'nodes/parts62.json', 'nodes/fasteners.json'):
    assets.update(json.loads((src/path).read_text('utf-8-sig')))
cards=[c for c in assembly.catalog() if not c.get('blocked')]
equipment=dict(items=[dict(id=101,uid='abc-101',name='AHU-1'),
                      dict(id=45,uid='q-45',name='Вентилятор')])


def create(c,length=None,edits=None,selection=equipment):
    n=c['supports']//2 if c else 3
    l=length or (c['length'] if c else 1600)
    b=771 if not c or c['series']=='H' else c['width']
    h=c['height'] if c else 1000
    data=assembly.make(l,b,h,n,c,True,bool(edits and edits.get('_excluded')))
    config=assembly.edit(data,c,edits or {},assets)
    layout=(config['length'],config['width'],config['height'],n,10,20,30,90,c)
    return schedule_data.build(config,layout,selection,bool(edits)),config


class ScheduleDataTests(unittest.TestCase):
    def test_schedule_numbers_respect_legacy_names(self):
        taken = {'кровельная рама р-01 · п1', 'рама р-02 · п1'}
        self.assertEqual(schedule_data.available_name('П1', taken), 'Рама Р-03 · П1')
        self.assertEqual(schedule_data.available_name('П2', taken), 'Рама Р-01 · П2')

    def test_all_series_keep_real_counts(self):
        for c in cards+[None]:
            p,config=create(c)
            rows=p['rows']
            self.assertTrue(p['preliminary'])
            self.assertEqual(p['title'], 'Рама · ' + p['card'])
            self.assertEqual(len(config['items']),sum(r['qty'] for r in rows))
            self.assertEqual([r['pos'] for r in rows],['%02d'%i for i in range(1,len(rows)+1)])
            self.assertTrue(all(r['sku'].startswith('0') and r['unit']=='шт.' and r['refs'] and r['source'] for r in rows))
            self.assertTrue(all((r['total_m']==round(.001*r['qty']*r['length_mm'],6)) if r['length_mm'] else r['total_m'] is None for r in rows))
            self.assertEqual(p['turn_deg'],90)
            self.assertEqual(p['shift_mm'],[10,20,30])
            self.assertEqual(p['dimensions_mm'],[config[k] for k in ('length','width','height')])
            json.dumps(p,allow_nan=False)

    def test_939_and_fasteners(self):
        p,config=create(cards[0],939,{'_excluded':{'base2','base5'},'_compact':True})
        rows=p['rows']
        self.assertTrue(p['modified'])
        self.assertEqual(len(rows),10)
        self.assertEqual(sum(r['qty'] for r in rows),108)
        self.assertEqual(rows[0]['refs'],'Оп. 1–4')
        self.assertEqual(rows[0]['qty'],4)
        self.assertEqual(rows[1]['total_m'],2.4)
        self.assertEqual(rows[2]['length_mm'],939.)
        self.assertEqual(rows[3]['length_mm'],871.)
        self.assertEqual(rows[3]['total_m']+rows[2]['total_m'],3.62)
        metals=[r for r in rows if r['sku'] in ('09376002','09384003','09381003')]
        self.assertEqual([r['qty'] for r in metals],[24,24,24])
        self.assertNotIn('09380004',[r['sku'] for r in rows])
        self.assertIn('09380004',' '.join(p['notes']))
        self.assertIn('09381003',' '.join(p['notes']))
        self.assertTrue(all(r['source']=='Эскиз' for r in rows))
        self.assertEqual([q['display_number'] for q in config['items'] if q['role']=='base'],[1,2,3,4])

    def test_exclude_then_restore(self):
        initial,_=create(cards[0])
        removed,_=create(cards[0],edits={'_excluded':{'post1'}})
        restored,_=create(cards[0],edits={})
        self.assertEqual(initial,restored)
        self.assertLess(sum(r['qty'] for r in removed['rows']),sum(r['qty'] for r in restored['rows']))
        self.assertEqual(removed['rows'][1]['qty'],5)
        self.assertEqual(removed['rows'][1]['refs'],'Оп. 1–5')

    def test_replacement_and_nonadjacent_positions(self):
        p,_=create(cards[0],edits={'base1':'09386008','base3':'09386008'})
        self.assertEqual(p['rows'][0]['refs'],'Оп. 1,3')
        self.assertEqual(p['rows'][0]['qty'],2)
        self.assertEqual(p['rows'][0]['sku'],'09386008')
        self.assertEqual([r['qty'] for r in p['rows'] if r['name'].startswith('Стойка')],[2,4])

    def test_stable_equipment(self):
        rev=dict(items=equipment['items'][::-1])
        p,_=create(cards[0])
        q,_=create(cards[0],selection=rev)
        self.assertEqual(p['equipment'],q['equipment'])
        self.assertEqual(p['key'],q['key'])
        self.assertEqual(q['key'],'45,101')
        self.assertEqual(q['equipment'][0]['uid'],'q-45')

    def test_unknown_stock_and_length(self):
        with self.assertRaisesRegex(ValueError,'6000'):create(None,6500)
        p,_=create(None,3500)
        self.assertEqual(next(r for r in p['rows'] if r['name'].startswith('Балка'))['sku'],'09369003')

    def test_profiles_exclude_obsolete_hardware(self):
        p,_=create(cards[0],edits={'long1':'09370002','long2':'09370002'})
        self.assertFalse(any(r['sku']=='09384003' for r in p['rows']))
        self.assertIn('Штатный крепёж не учтён',' '.join(p['notes']))

    def test_sheet_positions(self):
        from collections import Counter
        for c in cards+[None]:
            p,config=create(c)
            self.assertEqual(Counter(x['pos'] for x in p['drawing']),{x['pos']:x['qty'] for x in p['rows']})
            self.assertEqual([x['id'] for x in p['drawing']],[x['id'] for x in config['items']])
            self.assertTrue(all('pos' not in x for x in config['items']))

    def test_mixed_and_omitted(self):
        p,c=create(cards[0],939,{'_excluded':{'base2','base5'},'_compact':True,'base1':'09386008'})
        self.assertTrue(all(x['id'] not in ('base2','base5','post2','post5') for x in p['drawing']))
        row=next(x for x in p['rows'] if x['sku']=='09386008')
        self.assertEqual([x['id'] for x in p['drawing'] if x['pos']==row['pos']],['base1'])
        self.assertEqual([x['display_number'] for x in p['drawing'] if x['role']=='base'],[1,2,3,4])

    def test_invalid_is_blocked(self):
        with self.assertRaises(ValueError):
            schedule_data.build({'items':[]},(1,1,1,1,0,0,0,0,None),equipment,False)
