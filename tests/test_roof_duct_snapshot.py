# -*- coding: utf-8 -*-
"""Checks read-only capture on an in-memory connector network."""
from __future__ import unicode_literals

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_roof_beam_network as mock
from xyz_roof import duct_snapshot as snap


def xyz(x, y, z):
    return mock.Bag(X=x, Y=y, Z=z)


class Rotation(object):
    def __init__(self, rotate=False):
        self.rotate = rotate

    def Multiply(self, child):
        return Rotation(self.rotate or child.rotate)

    def OfPoint(self, pt):
        return xyz(-pt.Y, pt.X, pt.Z) if self.rotate else pt


def box(z):
    return mock.Bag(Min=xyz(0., 0., z), Max=xyz(1., 2., z+1.), Transform=Rotation())


class Solid(object):
    def __init__(self, style, z):
        self.GraphicsStyleId = mock.Id(style)
        self.Faces, self.Volume = mock.Bag(Size=6), 2.
        self.GetBoundingBox = lambda: box(z)


class Instance(object):
    GraphicsStyleId = mock.Id(-1)
    Transform = Rotation(True)

    def GetSymbolGeometry(self):
        return [Solid(-1, 0.), Solid(999, -1.)]


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.api = snap.net._api
        self.doc = doc = mock.Doc()
        fs = mock.helpers()
        db = fs.DB = mock.Bag(**mock.DB.__dict__)
        db.BuiltInCategory = mock.Bag(OST_DuctCurves=1, OST_DuctFitting=2,
                                      OST_DuctInsulations=4, OST_MechanicalEquipment=6)
        db.BuiltInParameter = mock.Bag(RBS_CURVE_SURFACE_AREA='surface', RBS_SYSTEM_NAME_PARAM='sys')
        db.UnitTypeId = mock.Bag(SquareMeters='area', Millimeters='length', KilogramsPerCubicMeter='density')
        db.UnitUtils = mock.Bag(IsValidUnit=lambda a, b: a == b,
            ConvertFromInternalUnits=lambda v, unit: v*{'length': 304.8, 'area': .09290304}[unit])
        db.XYZ, db.Solid, db.GeometryInstance = xyz, Solid, Instance
        db.Transform = mock.Bag(Identity=Rotation())
        fs._options = lambda: None
        snap.net._api = lambda: fs
        doc[999] = mock.Bag(Name='Maintanance space')
        doc[1], doc[2], doc[3], doc[4] = mock.E(1), mock.E(2, 2), mock.Insulation(3, 4), mock.E(4, 6)
        doc[3].HostElementId, doc[3].Thickness = mock.Id(1), 10./304.8
        doc[4].get_Geometry = lambda options: [Instance()]
        doc[1].get_BoundingBox = lambda view: box(5.)
        doc[1].Parameters = [mock.P('Толщина стенки', .6/304.8, 'length'),
                             mock.P('Плотность', 1.2, 'number'), mock.P('ADSK_Размер_Площадь', 5., 'area'),
                             mock.P('Описание', 'б = 0,7 мм')]
        doc[1].get_Parameter = lambda key: mock.P('Площадь', 4., 'area') if key == 'surface' else mock.P('sys', 'A')
        mock.link(doc[1], doc[2])
        mock.link(doc[1], doc[2], 'pipe')
        first = doc[1].MEPModel.ConnectorManager.Connectors[0]
        first.Id, first.Origin, first.Description = 1, xyz(1., 2., 3.), 'Ниппель'
        first.AllRefs[0].Id = 7
        first.AllRefs.append(mock.Port(doc[3], 'air'))
        first.real.append(first.AllRefs[-1])

    def tearDown(self):
        snap.net._api = self.api

    def test_solids(self):
        result = snap.enrich(self.doc, [dict(id=4)])[0]
        self.assertEqual(result['bounds_mm'], [-609.6, 0., 0., 0., 304.8, 304.8])
        self.assertFalse(result['approx_bounds'])
        self.assertEqual(result['xyz'], [-304.8, 152.4, 152.4])

    def test_layer_and_ports(self):
        source = [dict(id=1, run_mm=85.), dict(id=3, via=1)]
        duct, ins = snap.enrich(self.doc, source)
        self.assertNotIn('ports', source[0])
        self.assertEqual((ins['host'], ins['host_kind'], ins['system']), ('1', 'duct', 'A'))
        self.assertAlmostEqual(ins['thickness_mm'], 10.)
        self.assertAlmostEqual(duct['thickness_mm'], .6)
        self.assertIsNone(duct['density'])
        self.assertTrue(duct['approx_bounds'])
        self.assertEqual(duct['run_mm'], 85.)
        self.assertAlmostEqual(duct['area_m2'], 4.*.09290304)
        self.assertAlmostEqual(duct['adsk_area_m2'], 5.*.09290304)
        self.assertIn('0,7', duct['description'])
        port, = duct['ports']
        self.assertEqual((port['other'], port['other_kind'], port['other_key']), ('2', 'fit', '7'))
        self.assertEqual((port['joint'], port['d']), ('nipple', 152.4))
        json.dumps([ins, duct], ensure_ascii=False, allow_nan=False)

    def test_incomplete(self):
        rows = snap.enrich(self.doc, [{}, dict(id='505'), dict(id=2)])
        self.assertEqual(len(rows), 3)
        for row in rows:
            self.assertTrue(row['warnings'])
            self.assertIsNone(row['bounds_mm'])
        self.assertEqual(snap.enrich(None, []), [])

    def test_primary_casing_does_not_replace_collision_limits(self):
        stub = Solid(-1, 2.)
        stub.Volume = .01
        self.doc[4].get_Geometry = lambda options: [Instance(), stub]
        row = snap.enrich(self.doc, [dict(id=4)])[0]
        self.assertTrue(row['body_estimated'])
        self.assertAlmostEqual(row['body_bounds_mm'][-1], 304.8)
        self.assertAlmostEqual(row['bounds_mm'][-1], 914.4)
        stub.Volume = 2.
        other = snap.enrich(self.doc, [dict(id=4)])[0]
        self.assertFalse(other['body_estimated'])
        self.assertEqual(other['body_bounds_mm'], other['bounds_mm'])

    def test_area_fallback(self):
        self.doc[2].Parameters = [mock.P('ADSK_Размер_Площадь', 4., 'number'),
                                  mock.P('ADSK_Площадь поверхности', 5., 'area')]
        row = snap.enrich(self.doc, [dict(id=2)])[0]
        self.assertEqual(row['area_source'], 'ADSK_Площадь поверхности')
        self.assertAlmostEqual(row['area_m2'], 5.*.09290304)


if __name__ == '__main__':
    unittest.main()
