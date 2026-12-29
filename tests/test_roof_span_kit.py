# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
from xyz_roof import span_auto as auto, span_kit, beam_loads


def equipment(id='1', mass=80., x=640.):
    return dict(id=id, name='Блок '+id, kind='equipment', mass_kg=mass,
                bounds_mm=[0., x, 2200., 1200., x+1015., 2600.])


def model(rows=None, site=None, **kw):
    if site is None:
        site = dict(low=0.,high=2300.,slab=4400.)
    return auto.build(rows or [equipment()],axis=0,site=site,with_kit=True,**kw)


def parts(plan, kind):
    return [p for p in plan['kit']['parts'] if p['kind']==kind]


class TestSpanKit(unittest.TestCase):
    def assert_complete(self, p):
        k = p['kit']
        self.assertFalse(k['blocked'], k['blocked'])
        self.assertEqual(len(k['parts']), sum(v['qty'] for v in k['rows']))
        self.assertAlmostEqual(k['kg'], sum(v['kg'] for v in k['rows']))
        self.assertEqual([], span_kit.check_links(k['parts']))
        self.assertFalse(any(not v['links'] or v['kg']<=0. for v in k['parts']))
        self.assertEqual(set(v['pos'] for v in k['rows']),set(v['pos'] for v in k['parts']))
        total = 0.
        for b in p['beams']:
            r = b['result']
            self.assertAlmostEqual(r['payload_kn']+r['hardware_kn']+r['self_kn'], r['total_load_kn'])
            total += r['total_load_kn']/beam_loads.G+sum(r['at_support_kg'])
        self.assertAlmostEqual(total, p['kg']+k['kg'])

    def test_ties_change_both_mass_and_diagram(self):
        bare = model()
        tied = model(left=True,right=True,reach=700.)
        for p in (bare,tied):
            self.assert_complete(p)
        self.assertEqual(len(parts(tied,'tie')),4)
        self.assertEqual(len(parts(tied,'bolt'))-len(parts(bare,'bolt')),8)
        self.assertEqual(len(parts(tied,'anchor'))-len(parts(bare,'anchor')),4)
        self.assertGreater(tied['kit']['kg'], bare['kit']['kg'])
        b=tied['beams'][0]
        r=b['result']
        self.assertAlmostEqual(auto._solve(tied,b,plain=True)['total_load_kn'],
                               bare['beams'][0]['result']['total_load_kn'])
        self.assertLess(r['max_abs_deflection_mm'], bare['beams'][0]['result']['max_abs_deflection_mm'])
        self.assertAlmostEqual(parts(tied,'tie')[0]['length']+22.,math.hypot(700.-r['pin_offset'],400.))
        for factor in (0.,2.):
            t=auto._solve(tied,b,factor)
            self.assertAlmostEqual(t['hardware_kn'],r['hardware_kn'])
            self.assertAlmostEqual(t['total_load_kn']-r['total_load_kn'],(factor-1.)*r['payload_kn'])

    def test_slab(self):
        p=model(support=2,left=True,right=True)
        self.assert_complete(p)
        self.assertFalse(parts(p,'tie'))
        self.assertEqual(len(parts(p,'anchor')),8)
        self.assertEqual(len(parts(p,'rod')),8)
        self.assertTrue(all(v['length']==p['span']+70. for v in parts(p,'profile')))
        self.assertTrue(all(v['a'][2]==4480. for v in parts(p,'anchor')))

    def test_no_fake_link_or_mass(self):
        p=model()
        rod=parts(p,'rod')[0]
        rod['links'].append('broken')
        self.assertRaises(ValueError,span_kit.check_links,p['kit']['parts'])
        for q in (model([equipment(mass=None)]),model(site=dict(slab=2610.)),
                  model(support=1,manual_span=2300.,site={}),model([equipment(mass=50000.)]),
                  model(shifts={'1':50.}),model(shifts={'1':.05}),
                  model([equipment(x=0.)]),model(manual_span=2100.)):
            self.assertTrue(q['kit']['blocked'])

    def test_manual_wall_measurement(self):
        p=model([equipment(x=170.)],manual_span=2300.)
        self.assert_complete(p)
        self.assertEqual(p['origin'],0.)
        self.assertEqual(parts(p,'profile')[0]['a'][1],0.)

    def test_shared_seats(self):
        run=[]
        for i,k in enumerate(('1','2','3')):
            other={'1':['2'],'2':['1','3'],'3':['2']}[k]
            run.append(dict(equipment(k,i+1.), kind='duct',bounds_mm=[300*i,400,0,300*i+300,800,400],
                            ports=[dict(other=n,key=n,other_key=k,shape='rect',w=400,h=400) for n in other]))
        p=model(run)
        self.assert_complete(p)
        self.assertEqual(len(parts(p,'rod')),4)
        self.assertEqual(len(parts(p,'profile')),4)
        self.assertTrue(all('2' in v['sources'] for v in parts(p,'rod')))
        self.assertEqual(len(p['beams']),2)

    def test_slope_and_insulation(self):
        duct = dict(equipment(),kind='duct',bounds_mm=[0,850,1800,1200,1150,2600],
                    ports=[dict(key=str(j),shape='round',d=300.,xyz=[s,1000,z])
                           for j,(s,z) in enumerate(((0,2000),(1200,2400)))])
        jacket=dict(id='2',name='Слой',kind='insulation',host='1',mass_kg=1.,thickness_mm=10.,
                    bounds_mm=[0,840,1790,1200,1160,2610])
        p=model([duct,jacket])
        self.assert_complete(p)
        band=parts(p,'saddle')[0]
        self.assertEqual(band['sources'],['1','2'])
        self.assertIn('320',band['name'])
        self.assertAlmostEqual(band['a'][0],parts(p,'rod')[0]['a'][0])
        for piece in band['pieces'][:-1]:
            a,b,n=piece['a'],piece['b'],piece['normal']
            self.assertAlmostEqual(sum((u-v)*w for u,v,w in zip(a,b,n)),0.)
            self.assertAlmostEqual(n[2]/n[0],1./3.)

    def test_plate_and_profile(self):
        p=model(profile=3,pickups={'1':(390.,0.)})
        self.assert_complete(p)
        self.assertTrue(all(v['sku']=='09371101' for v in parts(p,'profile')))
        for plate in parts(p,'plate'):
            if not plate['name'].startswith('Планка'):
                continue
            bolts=[q for q in parts(p,'bolt') if q['node']==plate['node']]
            self.assertEqual(len(bolts),2)
            for bolt in bolts:
                self.assertLess(plate['a'][1]+12.,bolt['a'][1])
                self.assertGreater(plate['b'][1]-12.,bolt['a'][1])


if __name__=='__main__':
    unittest.main()
