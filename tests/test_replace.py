# -*- coding: utf-8 -*-
"""Геометрия замены и обработка размеров без загрузки Revit."""

import importlib.util
import math
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch


class Point:
    def __init__(self, x, y, z=0):
        self.X, self.Y, self.Z = x, y, z

    def Subtract(self, p):
        return Point(self.X - p.X, self.Y - p.Y, self.Z - p.Z)

    def DotProduct(self, p):
        return self.X * p.X + self.Y * p.Y + self.Z * p.Z

    def DistanceTo(self, p):
        delta = self.Subtract(p)
        return math.sqrt(delta.DotProduct(delta))


def module(name):
    path = Path(__file__).resolve().parents[1] / 'lib' / (name + '.py')
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


db = Obj(
    XYZ=Point,
    IFailuresPreprocessor=object,
    Domain=Obj(DomainHvac=1, DomainPiping=2),
    FlowDirectionType=Obj(Bidirectional=0),
)
with patch.dict(
    sys.modules,
    {
        'Autodesk.Revit': Obj(DB=db),
        'Autodesk.Revit.DB.Structure': Obj(StructuralType=object),
        'System.Collections.Generic': Obj(List=list),
    },
):
    dims = module('xyz_replace_dimensions')
    sys.modules['xyz_replace_dimensions'] = dims
    replace = module('xyz_replace')


def port(key, x, y, dx, dy, width):
    return dict(
        id=key,
        domain=1,
        p=Point(x, y),
        z=Point(dx, dy),
        x=Point(0, 0, 1),
        shape='rectangle',
        size=(width, 1),
        flow=0,
    )


class ReplaceTests(unittest.TestCase):
    def setUp(self):
        self.old = [port(1, 7, 9, 0, 1, 3), port(2, 7, 4, 0, -1, 2)]
        self.new = [port(1, 2, 1, -1, 0, 2), port(2, 7, 1, 1, 0, 3)]

    def test_quarter_turn_and_reversed_port_numbers(self):
        angle, start, end, mapping = replace._solve(self.old, self.new)
        self.assertAlmostEqual(angle, math.pi / 2)
        self.assertEqual(mapping, {1: 2, 2: 1})
        for a in self.old:
            b = next(p for p in self.new if p['id'] == mapping[a['id']])
            delta = replace._turned(b['p'].Subtract(start), angle)
            self.assertLess(delta.DistanceTo(a['p'].Subtract(end)), 1e-8)

    def test_different_length_or_section_is_not_a_fit(self):
        for changed in (dict(p=Point(2.1, 1)), dict(size=(5, 1))):
            with self.assertRaises(ValueError):
                replace._solve(self.old, [dict(self.new[0], **changed), self.new[1]])

    def test_face_must_be_parallel_and_within_tolerance(self):
        axis = Point(1, 0)
        origin = Point(0, 0)
        planes = [
            (origin, Point(0, 1), 100, 'other axis'),
            (Point(0.11 / 304.8, 0), axis, 100, 'other seam'),
        ]
        self.assertIsNone(dims._match(planes, origin, axis))
        planes += [(origin, axis, 1, 'side'), (Point(0.05 / 304.8, 0), Point(-1, 0), 2, 'panel')]
        self.assertEqual(dims._match(planes, origin, axis), 'panel')

    def test_missing_faces_require_explicit_confirmation(self):
        item = Obj(Symbol=Obj(Family=Obj(Id=42)))
        record = dims._Measure.__new__(dims._Measure)
        record.value, record.label = 1785 / 304.8, '1790'
        record.key, record.created, record.view = 1, None, Obj(Name='План')
        data = dims.Dimensions.__new__(dims.Dimensions)
        data.ids, data.simple, data.missing = {1}, [record], [record]
        with self.assertRaisesRegex(ValueError, '1785'):
            data.verify(None, item, True, None)
        with self.assertRaises(dims.Cancelled):
            data.verify(None, item, True, lambda message, count: False)
        confirm = Mock(return_value=True)
        data.verify(None, item, True, confirm)
        text, count = confirm.call_args.args
        self.assertEqual(count, 1)
        for word in ('1790', '1785', 'План', 'ID 1'):
            self.assertIn(word, text)

    def test_protected_dimension_blocks_removal(self):
        data = dims.Dimensions.__new__(dims.Dimensions)
        data.ids, data.simple = {1, 2}, [Obj(key=1)]
        doc = Mock()
        with self.assertRaises(ValueError):
            data.detach(doc)
        doc.Delete.assert_not_called()

    def test_dependent_deletion_aborts(self):
        data = dims.Dimensions.__new__(dims.Dimensions)
        data.ids, data.simple = {1}, [Obj(key=1)]
        doc = Mock()
        doc.Delete.return_value = [1, 55]
        with self.assertRaises(ValueError):
            data.detach(doc)


if __name__ == '__main__':
    unittest.main()
