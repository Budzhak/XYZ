# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import os
import sys
import unittest
import json
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
from xyz_roof import span_auto as auto, span_catalog as cat, span_kit, beam_loads


def build(**kw):
    site = kw.pop('site',dict(low=0.,high=2300.,slab=4400.))
    row = dict(id='1',name='Установка',kind='equipment',mass_kg=kw.pop('mass',80.),
               bounds_mm=[0.,640.,2200.,1200.,1655.,2600.])
    opts = dict(with_kit=True,catalog_nodes=True,catalog_tie=True,reach=None,left=True,right=True)
    opts.update(kw)
    return auto.build([row],site=site,axis=0,**opts)


def units(kit):
    return dict((t['sku'],t['qty']) for t in kit['order'])


class Catalogue(unittest.TestCase):
    def test_nodes(self):
        plan = build()
        k = plan['kit']
        self.assertFalse(k['blocked'],k['blocked'])
        self.assertFalse(span_kit.check_links(k['parts']))
        self.assertEqual(units(k),{'09369102':2,cat.BRACKET:8,'09255005':4})
        self.assertEqual(plan['tie'],58.)
        self.assertEqual(len([p for p in k['parts'] if p.get('purchase')=='1']),14)
        self.assertEqual(len([p for p in k['parts'] if p.get('review','').startswith('Гайка HN')]),16)
        for p in k['parts']:
            self.assertTrue(bool(p['reason'])!=bool(p['batch']))
            if p['kind']=='tie':
                self.assertAlmostEqual(abs(p['b'][1]-p['a'][1]),abs(p['b'][2]-p['a'][2]))
                self.assertEqual(p['purchase'],'0')
                self.assertTrue(p['ttr'])
                self.assertIn('09385113',p['reason'])
            if p['kind']=='profile':
                self.assertEqual(p['length'],2284.)
        total = sum(b['result']['total_load_kn']/beam_loads.G+sum(b['result']['at_support_kg'])
                    for b in plan['beams'])
        self.assertAlmostEqual(total,k['kg']+plan['kg'])
        self.assertIn('Сверить',cat.report(json.loads(json.dumps(k))))

    def test_legacy_and_slab(self):
        other = build(catalog_tie=False,reach=700.)
        self.assertEqual(other['tie'],80.)
        self.assertTrue(all(not p['stock'] for p in other['kit']['parts'] if 'Тяга' in p['node']))
        self.assertNotIn(cat.BRACKET,units(other['kit']))
        kit = build(support=2)['kit']
        self.assertFalse(kit['blocked'],kit['blocked'])
        self.assertEqual(units(kit)[cat.CEILING],4)
        self.assertNotIn(cat.BRACKET,units(kit))
        self.assertNotIn('09255005',units(kit))
        self.assertTrue(all(not p['batch'] for p in kit['parts'] if p['kind']=='anchor'))
        self.assertIn('Архив',cat.report({}))

    def test_conflicts(self):
        for plan in (build(reach=1125.),build(reach=730.),build(reach=60.),
                     build(reach=850.,site=dict(low=0.,high=2300.,slab=3620.)),
                     build(support=2,site=dict(slab=6000.))):
            self.assertTrue(plan['kit']['blocked'])
        self.assertTrue(any('1,77' in q for q in build(mass=5000.)['kit']['blocked']))
        self.assertEqual(units(build(profile=3)['kit'])['09255006'],4)

    def test_stock(self):
        part = next(p for p in build()['kit']['parts'] if p['kind']=='profile')
        def cuts(*lengths):
            kit = dict(parts=[dict(part,length=v,key=str(i),a=(0.,0.,0.),b=(0.,v,0.),kg=v*4.17/1000.)
                              for i,v in enumerate(lengths)])
            cat.prepare(kit)
            return kit
        self.assertEqual(units(cuts(1495,1500)),{'09369102':1})
        self.assertEqual(cuts(660.000026)['cut_plan'][0]['cuts'][0]['mm'],660)
        self.assertEqual(units(cuts(1499,1500)),{'09369102':2})
        self.assertEqual(units(cuts(3000,3005)),{'09369102':1})
        self.assertEqual(units(cuts(3001)),{})
        kit = cuts(451,471,2020)
        self.assertEqual(units(kit),{'09369102':1})
        self.assertEqual(sorted(c['mm'] for c in kit['cut_plan'][0]['cuts']),[455,475,2020])
        self.assertEqual(len(set(p['batch'] for p in kit['parts'])),1)
        self.assertEqual(sum(p['purchase']=='1' for p in kit['parts']),1)

    def test_tampering(self):
        for edit in (dict(purchase='0'),dict(batch='bad'),dict(sku=cat.BRACKET),dict(kg=1.)):
            kit = build()['kit']
            next(p for p in kit['parts'] if p['kind']=='profile').update(edit)
            self.assertRaises(ValueError,cat.validate,kit)
        kit = build()['kit']
        kit['order'][0]['qty']+=1
        self.assertRaises(ValueError,cat.validate,kit)
        kit = build()['kit']
        plate = next(p for p in kit['parts'] if p['kind']=='anchor')
        plate['sku'] = cat.CEILING
        cat.prepare(kit)
        self.assertFalse(plate['stock'])
        self.assertEqual(plate['purchase'],'0')

    def test_reaction_limit(self):
        p = build()
        b = p['beams'][0]
        self.assertTrue(b['result']['payload_kn']>0.)
        scale = auto.limit(p,0)*beam_loads.G/b['result']['payload_kn']
        res = auto._solve(p,b,scale)
        self.assertTrue(max(res['tie_kn'])<=cat.BRACKET_LIMIT)
        self.assertTrue(auto.ratio(res)<=1.)


if __name__=='__main__':
    unittest.main()
