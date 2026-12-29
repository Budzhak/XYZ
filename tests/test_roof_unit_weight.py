# -*- coding: utf-8 -*-
"""Масса установки из параметров экземпляра и типа, без запуска Revit."""
import runpy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch


LIB = Path(__file__).resolve().parents[1] / 'lib'
DB = NS(BuiltInCategory=NS(),
        StorageType=NS(Double='double', String='string', Integer='int'),
        SpecTypeId=NS(Mass='mass', Number='number'),
        UnitTypeId=NS(Kilograms='kg'), UnitUtils=NS())
with patch.object(sys, 'path', [str(LIB)] + sys.path), patch.dict(
        sys.modules, {'Autodesk': NS(Revit=NS(DB=DB)), 'Autodesk.Revit': NS(DB=DB)}):
    mass_kg = runpy.run_module('xyz_roof.frame_selection')['_mass_kg']


def param(name, value, spec='mass', storage='double'):
    definition = NS(Name=name, GetDataType=lambda: NS(Equals=spec.__eq__))
    return NS(Definition=definition, StorageType=storage, HasValue=True,
              AsDouble=lambda: value, AsString=lambda: value, AsInteger=lambda: value)


class TestUnitWeight(unittest.TestCase):
    def setUp(self):
        self.warnings = []
        DB.UnitUtils.ConvertFromInternalUnits = Mock(side_effect=lambda value, unit: value)

    def read(self, instance=(), typ=()):
        return mass_kg(NS(Id=NS(Value=42), Parameters=instance),
                       NS(Parameters=typ), self.warnings)

    def test_unit_weight_converted_to_kg(self):
        convert = Mock(return_value=187.5)
        DB.UnitUtils.ConvertFromInternalUnits = convert
        self.assertEqual(self.read(typ=[param('Unit weight', 123.)]), 187.5)
        convert.assert_called_once_with(123., DB.UnitTypeId.Kilograms)
        self.assertEqual(self.warnings, [])

    def test_equal_values_count_once(self):
        self.assertEqual(self.read([param('Unit weight', 187.5)],
                                   [param('ADSK_Масса', 187.5)]), 187.5)
        self.assertEqual(self.warnings, [])

    def test_conflicting_masses_require_review(self):
        self.assertIsNone(self.read([param('ADSK_Масса', 200.)],
                                    [param('Unit weight', 187.5)]))
        for text in ('Значения массы расходятся', 'ADSK_Масса', 'Unit weight'):
            self.assertIn(text, self.warnings[0])

    def test_unitless_or_non_mass_is_not_kg(self):
        for value, spec, storage in [('187,5', None, 'string'), (187.5, 'number', 'double'),
                                     (187, None, 'int'), (187.5, 'force', 'double')]:
            with self.subTest(spec=spec, storage=storage):
                self.warnings.clear()
                self.assertIsNone(self.read([param('Unit weight', value, spec, storage)]))
                self.assertTrue(self.warnings)
        DB.UnitUtils.ConvertFromInternalUnits.assert_not_called()


if __name__ == '__main__':
    unittest.main()
