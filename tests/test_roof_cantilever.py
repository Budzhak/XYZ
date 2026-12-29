# -*- coding: utf-8 -*-
"""Fictitious limits exercise the equations, never a catalogue load declaration."""
from __future__ import unicode_literals
import unittest
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
from xyz_roof import cantilever as c


def fixture(mass=72.):
    return dict(items=[dict(id='45',name='Unit',bounds=[0.,0.,0.,920.,465.,650.],mass_kg=mass)],warnings=[])


def opts(**kw):
    d=dict(confirmed=True,arm=70.,shear=60.,pull=180.,moment=24.,wall='TEST',dx=80.,z=120.)
    d.update(kw)
    return d


class Cantilever(unittest.TestCase):
    def test_self_and_load(self):
        r=c.calculate(fixture(),opts())
        self.assertEqual('09372005',r['sku'])
        self.assertEqual(1.58,r['own'])
        a,b=r['rows']
        self.assertAlmostEqual(a['payload']+b['payload'],72.)
        self.assertAlmostEqual(sum(q['shear'] for q in r['rows']),72.+2*1.58)
        self.assertAlmostEqual(b['payload']*690.,72.*425.)
        self.assertAlmostEqual(b['moment'],b['payload']*.2825+1.58*.3)
        self.assertAlmostEqual(b['pull']*.12,b['moment'])
        self.assertEqual('pass',r['state'])
        self.assertEqual('shear',r['governs']['key'])
        self.assertAlmostEqual((60.-1.58)*690./425.,r['capacity'])

    def test_each_limit_under_asymmetric_load(self):
        for key in ('arm','pull','shear','moment'):
            o=opts(arm=2000.,pull=2000.,shear=2000.,moment=2000.)
            o[key]=40.
            r=c.calculate(fixture(1.),o)
            self.assertEqual('pass',r['state'])
            self.assertEqual(key,r['governs']['key'])
            self.assertEqual('Правая',r['governs']['side'])
            self.assertEqual('fail',c.calculate(fixture(r['capacity']+.001),o)['state'])
            self.assertEqual('pass',c.calculate(fixture(r['capacity']-.001),o)['state'])

    def test_incomplete(self):
        for kw in [dict(confirmed=False),dict(wall=''),dict(z=None),dict(pull=None),
                   dict(moment=''),dict(arm=' '),dict(load=''),dict(index=len(c.PRODUCTS),length=700.)]:
            r=c.calculate(fixture(),opts(**kw))
            self.assertEqual('partial',r['state'],kw)
            self.assertIsNone(r['capacity'])
        r=c.calculate(fixture(),opts(arm=None,pull=50.))
        self.assertEqual('fail',r['state'])
        self.assertTrue(c.partial(r))
        self.assertIsNone(r['capacity'])
        self.assertEqual([],c.request(fixture(),r,'TEST')['order'])

    def test_invalid_load_or_geometry(self):
        for kw in [dict(z='nan'),dict(dx=-345.),dict(dy=250.),dict(gap=-1.),dict(spacing=1001.),
                   dict(load='Infinity'),dict(shear=0),dict(index=-1),dict(arm_cg=999.)]:
            self.assertRaises(ValueError,c.calculate,fixture(),opts(**kw))
        self.assertEqual('layout',c.calculate(fixture(),opts(index=1))['state'])
        self.assertEqual('partial',c.calculate(fixture(),opts(load=20.))['state'])
        self.assertEqual('partial',c.calculate(dict(fixture(),warnings=['Пропущен 1.']),opts())['state'])

    def test_mirror(self):
        samp=fixture(12.)
        samp['items'][0]['bounds']=[0,0,0,400,250,450]
        samp['items'].append(dict(id='46',name='Unit 2',bounds=[400,250,0,800,500,450],mass_kg=36.))
        a,b,e,d=[c.suggested(samp,t) for t in range(4)]
        self.assertEqual((100.,62.5),(a['dx'],a['dy']))
        self.assertEqual((62.5,-100.),(b['dx'],b['dy']))
        self.assertEqual((-100.,-62.5),(e['dx'],e['dy']))
        self.assertEqual((-62.5,100.),(d['dx'],d['dy']))
        self.assertEqual((500,800),(d['width'],d['depth']))

    def test_uncertain_mass_and_custom(self):
        data=fixture(None)
        r=c.calculate(data,{})
        self.assertIsNone(r['load'])
        self.assertIsNone(r['rows'][0]['pull'])
        self.assertIsNone(r['rows'][1]['shear'])
        r=c.calculate(data,opts(load=72.,length=600.,own=3.,index=len(c.PRODUCTS)))
        self.assertEqual(3.,r['own'])
        self.assertEqual([],c.request(data,r,'TEST')['order'])
        self.assertEqual('pass',r['state'])

    def test_request(self):
        data=fixture()
        p=c.request(data,c.calculate(data,{}),'ABC')
        self.assertEqual('ABC',p['mark'])
        self.assertEqual('09372005',p['order'][0][0])
        self.assertEqual(2,p['order'][0][2])
        self.assertEqual([c.SOURCE],p['sources'])
        for _,fields,rows in p['tables']:
            self.assertTrue(all(len(fields)==len(row) for row in rows))

    def test_network_layer_once(self):
        data=fixture(None)
        raw=[dict(id='45',kind='duct',name='D',mass_kg=20.),
             dict(id='88',kind='insulation',host='45',name='I',mass_kg=3.)]
        v=c._enrich_rows(data,raw)
        self.assertEqual(23.,v['items'][0]['mass_kg'])
        self.assertIsNone(data['items'][0]['mass_kg'])
        self.assertEqual(2,len(v['items'][0]['mass_parts']))
        raw[1]['mass_kg']=None
        v=c._enrich_rows(data,raw)
        self.assertIsNone(v['items'][0]['mass_kg'])
        self.assertTrue(v['mass_review'])

    def test_no_pull_without_lever_arm(self):
        r=c.calculate(fixture(),{})
        self.assertEqual('partial',r['state'])
        self.assertIsNone(r['rows'][0]['pull'])
        self.assertIsNotNone(r['rows'][0]['shear'])
        self.assertIsNotNone(r['rows'][0]['moment'])


if __name__=='__main__':
    unittest.main()