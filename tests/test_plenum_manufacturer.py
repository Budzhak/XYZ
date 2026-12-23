"""Проверки параметра типа без загрузки UI Revit."""
import ast
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock


script = Path(__file__).resolve().parents[1] / 'XYZ.tab/Model.panel/Plenum.pushbutton/script.py'
tree = ast.parse(script.read_text(encoding='utf-8-sig'))
tree.body = [node for node in tree.body if
             (isinstance(node, ast.FunctionDef) and node.name in
              {'set_rfa_manufacturer', 'find_symbol', 'prepare_symbol'}) or
             (isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') in
              {'XYZ_LINKS', 'CODE_PARAM'})]
LINKS = 'https://t.me/xyz_for_revit | https://github.com/Budzhak/XYZ'


class PlenumManufacturerTests(TestCase):
    def setUp(self):
        self.ns = dict(DB=Mock(), doc=Mock())
        exec(compile(tree, str(script), 'exec'), self.ns)
        self.param = self.ns['DB'].BuiltInParameter.ALL_MODEL_MANUFACTURER

    def test_new_rfa(self):
        fm = Mock()
        p = fm.get_Parameter.return_value
        p.IsReadOnly = False
        fm.CurrentType.AsString.side_effect = [None, LINKS]
        self.ns['set_rfa_manufacturer'](fm)
        fm.get_Parameter.assert_called_once_with(self.param)
        fm.Set.assert_called_once_with(p, LINKS)

    def test_reject_ignored_write(self):
        fm = Mock()
        fm.get_Parameter.return_value.IsReadOnly = False
        fm.CurrentType.AsString.return_value = ''
        with self.assertRaises(ValueError):
            self.ns['set_rfa_manufacturer'](fm)

    def test_fill_only_matching_type(self):
        first, second = Mock(), Mock(IsActive=False)
        first.LookupParameter.return_value.AsString.return_value = 'a'
        second.LookupParameter.return_value.AsString.return_value = 'b'
        self.ns['doc'].GetElement.side_effect = [first, second]
        family = Mock()
        family.GetFamilySymbolIds.return_value = [1, 2]
        p = second.get_Parameter.return_value
        p.IsReadOnly = False
        p.AsString.side_effect = [' ', LINKS]
        self.ns['prepare_symbol'](self.ns['find_symbol'](family, 'b'))
        first.get_Parameter.assert_not_called()
        second.get_Parameter.assert_called_once_with(self.param)
        p.Set.assert_called_once_with(LINKS)
        second.Activate.assert_called_once()

    def test_preserve_existing_manufacturer(self):
        sym = Mock(IsActive=True)
        p = sym.get_Parameter.return_value
        p.AsString.return_value = 'Завод'
        self.ns['prepare_symbol'](sym)
        p.Set.assert_not_called()
        sym.Activate.assert_not_called()
