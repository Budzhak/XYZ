# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
from xyz_roof import span_support as support, span_auto


class _Options(object):
    def __init__(self):
        self.disposed = False

    def Dispose(self):
        self.disposed = True


class _DB(object):
    class BuiltInCategory(object):
        OST_Walls = 'walls'
        OST_Floors = 'floor'


class SupportTests(unittest.TestCase):
    def setUp(self):
        self.original = support._backend, support.site._objects, support.site._trace
        self.resources = []
        self.skip = False

        def options():
            opt = _Options()
            self.resources.append(opt)
            return opt

        def docs(doc, db, notes):
            if self.skip:
                notes.append('Недоступно связей — 5.')
            yield doc, 'host'
            yield 'link', 'transform'

        def trace(db, docs, category, probes, axis, *args):
            self.recorded = (docs,category,probes,axis)
            if isinstance(self.hits,Exception):
                raise self.hits
            return self.hits

        db = _DB()
        db.SolidCurveIntersectionOptions = options
        support._backend = lambda: (db, options)
        support.site._objects = docs
        support.site._trace = trace

    def tearDown(self):
        support._backend, support.site._objects, support.site._trace = self.original
        self.assertTrue(all(opt.disposed for opt in self.resources))

    def test_intervals(self):
        classify = support._problem
        self.assertEqual('',classify([(10.,90.)],10.,110.))
        self.assertEqual('',classify([(30.,110.)],110.,10.))
        self.assertEqual('',classify([(30.1,109.9)],110.,10.))
        self.assertEqual('depth',classify([(10.,50.),(50.,90.)],10.,110.))
        self.assertEqual('depth',classify([(10.,49.),(50.,90.)],10.,110.))
        self.assertEqual('depth',classify([(10.,89.)],10.,110.))
        self.assertEqual('face',classify([(10.,90.),(97.,101.)],10.,110.))
        self.assertEqual('face',classify([(20.,110.)],110.,10.))
        self.assertEqual('miss',classify([],110.,10.))

    def test_both_walls(self):
        kit = dict(axis=1, origin=-300., walls=True, parts=[
            dict(kind='anchor', a=(55.,-80.,130.), b=(55.,20.,130.)),
            dict(kind='anchor', a=(55.,2380.,900.), b=(55.,2280.,900.)),
            dict(kind='washer')])
        self.hits = [[(-380.,-300.)],[(2000.,2080.)]]
        self.assertEqual([],support.check('host',kit))
        docs,cat,lines,axis = self.recorded
        self.assertEqual(docs,[('host','host'),('link','transform')])
        self.assertEqual((cat,axis),('walls',0))
        self.assertEqual(lines,[((-380.,55.,130.),(-280.,55.,130.)),
                                ((1980.,55.,900.),(2080.,55.,900.))])

    def test_real_kit_probes(self):
        row = dict(id='1',name='Box',kind='equipment',mass_kg=30.,
                   bounds_mm=[0.,640.,2200.,1200.,1655.,2600.])
        for walls in (True,False):
            kit = span_auto.build([row],axis=0,site=dict(low=0.,high=2300.,slab=4400.),
                                  with_kit=True,support=1 if walls else 2,catalog_tie=True,
                                  reach=950.,left=True,right=True)['kit']
            self.hits = []
            for p in kit['parts']:
                if p['kind']!='anchor':
                    continue
                x = p['a'][1]+kit['origin']
                r = (-80.,0.) if x<0. else (2300.,2380.)
                self.hits.append([r if walls else (4400.,4480.)])
            self.assertEqual([],support.check('host',kit))
            docs,cat,lines,d = self.recorded
            self.assertEqual((cat,d),('walls',1) if walls else ('floor',2))
            self.assertEqual(len(lines),12 if walls else 8)
            self.assertTrue(all(a[d]<b[d] for a,b in lines))
            if not walls:
                self.assertEqual(lines[0][0][2],4380.)
                self.assertEqual(lines[0][1][2],4480.)
                self.assertAlmostEqual(lines[1][0][1]-lines[0][0][1],80.)
            self.hits[-1]=[]
            msg = support.check('host',kit)
            self.assertEqual(len(msg),1)
            self.assertIn('не пересекает', msg[0])
            self.skip = True
            msg = support.check('host',kit)
            self.assertIn('Нет данных',msg[0])
            self.assertNotIn('Недоступно связей',msg[0])
            self.skip = False

    def test_incomplete(self):
        kit = dict(axis=0,origin=0.,walls=False,parts=[dict(kind='anchor',
                   a=(1.,2.,180.),b=(1.,2.,80.),key='K',node='Б1')])
        for failure, expected in ((ValueError('mesh limit'),'IFC'),(ValueError('limit'),'лимит'),
                                  (RuntimeError('test'),'Не удалось'),([], 'Не удалось'),
                                  ([[(100.,140.)]],'80 мм'),([[(90.,180.)]],'выступает')):
            self.hits = failure
            self.assertIn(expected, support.check('doc',kit)[0])
        self.assertTrue(support.check(None,kit))
        self.assertTrue(support.check('doc',dict(kit,parts=[])))
        kit['parts'][0]['a'] = (3.,2.,180.)
        self.assertIn('оси',support.check('doc',kit)[0])


if __name__ == '__main__':
    unittest.main()
