# -*- coding: utf-8 -*-
"""Verify placement coordinates and kit identity without a Revit document."""
from __future__ import unicode_literals

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
from xyz_roof import span_place as place


class V(object):
    def __init__(self, x, y, z):
        self.X, self.Y, self.Z = x, y, z

    def Add(self, v):
        return V(self.X+v.X, self.Y+v.Y, self.Z+v.Z)

    def Subtract(self, v):
        return self.Add(v.Negate())

    def Multiply(self, n):
        return V(self.X*n, self.Y*n, self.Z*n)

    def Negate(self):
        return self.Multiply(-1.)

    def DotProduct(self, v):
        return self.X*v.X+self.Y*v.Y+self.Z*v.Z

    def CrossProduct(self, v):
        return V(self.Y*v.Z-self.Z*v.Y, self.Z*v.X-self.X*v.Z, self.X*v.Y-self.Y*v.X)

    def GetLength(self):
        return math.sqrt(self.DotProduct(self))

    def Normalize(self):
        return self.Multiply(1./self.GetLength())


V.BasisX, V.BasisY = V(1.,0.,0.), V(0.,1.,0.)


class Collection(list):
    Add = Append = list.append


class FakeDB(object):
    CurveLoop, GeometryObject, XYZ = Collection, object, V
    Line = type('Line', (), dict(CreateBound=staticmethod(lambda a, b: (a, b))))
    Arc = type('Arc', (), dict(Create=staticmethod(lambda a, b, p: (a, b, p))))
    GeometryCreationUtilities = type('Utils', (), dict(CreateExtrusionGeometry=staticmethod(
        lambda loops, n, length, options: (loops, n, length))))


class Bag(object):
    def __init__(self, **kw):
        self.__dict__.update(kw)


class Collector(object):
    def __init__(self, doc):
        self.doc = doc

    def OfClass(self, cls):
        return [Bag(Name=name) for name in self.doc.schedules]

    def OfCategory(self, cat):
        return self

    def WhereElementIsNotElementType(self):
        return self

    def WherePasses(self, rule):
        self.mark = rule
        return self

    def FirstElementId(self):
        return 1 if self.mark.lower() in self.doc.marks else -1


class PlacementTests(unittest.TestCase):
    def test_world(self):
        self.assertEqual(place._world(0, 17950., (2100., 550., 5200.)), (2100., 18500., 5200.))
        self.assertEqual(place._world(1, 17950., (2100., 550., 5200.)), (18500., 2100., 5200.))
        self.assertRaises(ValueError, place._world, 1, 0., (0., float('nan'), 0.))

    def test_profile_bounds(self):
        for height in (41., 62., 82., 124.):
            profiles = place._sections(41., height)
            self.assertEqual(len(profiles), 2 if height > 62. else 1)
            xs, ys = zip(*(p for loop in profiles for p in loop))
            self.assertEqual((min(xs), max(xs)), (-20.5, 20.5))
            self.assertEqual((min(ys), max(ys)), (-height/2., height/2.))
            for loop in profiles:
                self.assertEqual(len(loop), len(set(loop)))
                edges = [math.hypot(x-loop[i-1][0], y-loop[i-1][1]) for i, (x, y) in enumerate(loop)]
                self.assertGreater(min(edges), 1.)
            if len(profiles) == 2:
                self.assertEqual(min(y for x, y in profiles[0]), 0.)
                self.assertEqual(max(y for x, y in profiles[1]), 0.)

    def test_marks(self):
        a = dict(key='A', kind='bolt', node='Б1.1', name='Болт', sku='A-1', pos='02', length=30., kg=.03)
        b = dict(a, key='B')
        kit = dict(axis=0, parts=[a, b])
        self.assertEqual(place._parts(kit), [a, b])
        for edit in (dict(key='A'), dict(sku='A-2'), dict(length=-2.), dict(node=''),
                     dict(kg=None), dict(kg=-1.), dict(kg=float('nan')), dict(kg=float('inf'))):
            self.assertRaises(ValueError, place._parts, dict(kit, parts=[a, dict(b, **edit)]))
        self.assertRaises(ValueError, place._parts, dict(kit, blocked=['Уточнить']))
        self.assertNotEqual(place.schedule_name('П-01'), place.schedule_name('П-02'))

    def test_duplicates_before_write(self):
        db, guid = place.DB, getattr(place, 'Guid', None)
        place.Guid = str
        place.DB = Bag(FilteredElementCollector=Collector, ViewSchedule=object,
            SharedParameterElement=Bag(Lookup=lambda doc, uid: Bag(Id=uid) if doc.marks else None),
            BuiltInCategory=Bag(OST_GenericModel=1), ElementId=Bag(InvalidElementId=-1),
            ParameterFilterRuleFactory=Bag(CreateEqualsRule=lambda pid, value: value),
            ElementParameterFilter=lambda r: r)
        try:
            doc = Bag(IsReadOnly=False, IsModifiable=False, IsFamilyDocument=False,
                      schedules=[place.schedule_name('П-01')], marks=set())
            item = dict(key='A', kind='bolt', node='Б1', name='Болт', pos='02', kg=.04)
            kit = dict(axis=0, parts=[item])
            self.assertRaises(ValueError, place.place, doc, kit, 'п-01')
            self.assertFalse(place.mark_used(doc, 'П-02'))
            doc.marks.add('п-01')
            for schedules in (['Переименована'], []):
                doc.schedules = schedules
                self.assertRaises(ValueError, place.place, doc, kit, ' П-01 ')
                self.assertFalse(place.mark_used(doc, 'П-02'))
            self.assertRaises(ValueError, place.place, doc, dict(kit, blocked=True), 'П-02')
        finally:
            place.DB, place.Guid = db, guid

    def test_mass_value_and_schedule(self):
        db = place.DB
        written, columns = {}, {}
        self.assertIn(('kg', 'Масса_кг'), [(k,n) for k,n,g in place._KEYS])
        ids = dict((item[0], i) for i, item in enumerate(place._KEYS, 1))
        def field(sf):
            f = Bag(FieldId=sf, SetFormatOptions=lambda fmt: setattr(f, 'fmt', fmt))
            columns[sf] = f
            return f
        def fmt():
            opts = Bag(SetUnitTypeId=lambda unit: setattr(opts, 'unit', unit))
            return opts
        def parameter(key):
            if key not in ids.values():
                return None
            def put(value):
                written[key] = value
                return True
            return Bag(IsReadOnly=False, Set=put)
        def convert(value, unit):
            self.assertEqual(unit, 'kg')
            return 10.*value
        fields = [Bag(FieldType=1, ParameterId=Bag(Value=n)) for n in ids.values()]
        definition = Bag(IncludeLinkedFiles=False, GetSchedulableFields=lambda: fields,
            AddField=lambda sf: field(sf if sf == 'count' else sf.ParameterId.Value),
            AddFilter=lambda _: None, AddSortGroupField=lambda _: None)
        place.DB = Bag(UnitUtils=Bag(ConvertToInternalUnits=convert), UnitTypeId=Bag(Kilograms='kg', Millimeters='mm'),
            BuiltInParameter=Bag(ALL_MODEL_MARK=-1, ALL_MODEL_INSTANCE_COMMENTS=-2),
            ViewSchedule=Bag(CreateSchedule=lambda d, c: Bag(Definition=definition)), ElementId=Bag(InvalidElementId=-1),
            SharedParameterElement=Bag(Lookup=lambda d, uid: Bag(Id=Bag(Value=uid))),
            ScheduleFieldType=Bag(Instance=1, Count='count'), ScheduleHorizontalAlignment=Bag(Center=1),
            ScheduleFieldDisplayType=Bag(Totals=42), ScheduleFilter=lambda *args: args,
            ScheduleFilterType=Bag(Equal=1), FormatOptions=fmt, ScheduleSortGroupField=lambda x: x)
        try:
            part = dict(name='Болт', key='A', node='Б1', pos='02', kg=.03)
            el = Bag(get_Parameter=parameter, LookupParameter=lambda _: None, SetName=lambda _: None)
            place._identity(el, ids, part, 'Р1', 'id', 1)
            self.assertAlmostEqual(written[ids['kg']], .3)
            place._schedule(None, Bag(Id=5), ids, 'Р1', 'id')
            mass = columns[ids['kg']]
            self.assertEqual((mass.DisplayType, mass.fmt.unit, mass.fmt.Accuracy), (42, 'kg', .001))
            self.assertFalse(definition.IsItemized)
        finally:
            place.DB = db

    def test_hardware(self):
        db, lst = place.DB, getattr(place, 'List', None)
        place.DB = FakeDB
        place.List = {Collection: Collection, object: Collection}
        try:
            for axis in (0, 1):
                kit = dict(axis=axis, origin=18000.)
                bolt = dict(kind='bolt', size=(10.,10.), a=(50.,500.,5200.), b=(80.,500.,5200.))
                shank, head = place._geometry(kit, bolt, None)
                self.assertAlmostEqual(head[1].DotProduct(shank[1]), -1.)
                self.assertAlmostEqual(shank[2]*304.8, 30.)
                self.assertAlmostEqual(head[2]*304.8, 6.5)
                self.assertEqual(len(head[0][0]), 6)
                washer = dict(bolt, kind='washer', size=(28.,28.), bore=10.)
                washer_shape, = place._geometry(kit, washer, None)
                self.assertEqual([len(s) for s in washer_shape[0]], [2,2])
                self.assertRaises(ValueError, place._geometry, kit, dict(washer, bore=35.), None)
                angle = dict(kind='angle', pieces=[bolt, dict(bolt, b=(50.,500.,5260.))])
                faces = place._geometry(kit, angle, None)
                self.assertEqual(len(faces), 2)
                self.assertEqual([len(f[0][0]) for f in faces], [4,4])
                tie = dict(bolt, kind='tie', b=(50.,900.,5500.))
                tie_shape, = place._geometry(kit, tie, None)
                self.assertAlmostEqual(tie_shape[2]*304.8, 500.)
                self.assertAlmostEqual(tie_shape[1].Z, .6)
        finally:
            place.DB, place.List = db, lst


if __name__ == '__main__':
    unittest.main()
