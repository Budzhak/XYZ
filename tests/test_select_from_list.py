"""Verify that the XYZ list template can resolve checkbox handlers in both pyRevit APIs."""
import ast
import os
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock


LIB = Path(__file__).resolve().parents[1] / 'lib'


def load_picker(base):
    source = LIB / 'xyz_forms.py'
    tree = ast.parse(source.read_text(encoding='utf-8-sig'))
    tree.body = [cls for cls in tree.body if isinstance(cls, ast.ClassDef) and cls.name == 'SelectFromList']
    scope = dict(_pf=SimpleNamespace(SelectFromList=base), os=os, XAML_DIR=str(LIB / 'xyz_xaml'))
    exec(compile(tree, str(source), 'exec'), scope)
    return scope['SelectFromList']


class SelectionTests(unittest.TestCase):
    def handler(self, base):
        picker = load_picker(base)()
        checkbox = ET.parse(picker.xaml_source).find('.//{*}DataTemplate//{*}CheckBox')
        self.assertIsNotNone(checkbox)
        # Rebuilding filtered rows must not act like a user click.
        self.assertNotIn('Checked', checkbox.attrib)
        self.assertNotIn('Unchecked', checkbox.attrib)
        self.assertEqual(checkbox.get('IsChecked'), '{Binding checked}')
        return getattr(picker, checkbox.attrib['Click'])

    def test_native_click(self):
        class Modern:
            checkbox_clicked = Mock()

        click = self.handler(Modern)
        sender, event = SimpleNamespace(IsChecked=True), object()
        click(sender, event)
        Modern.checkbox_clicked.assert_called_once_with(sender, event)

    def test_legacy_check_and_uncheck(self):
        class Legacy:
            check_selected = Mock()
            uncheck_selected = Mock()

        click = self.handler(Legacy)
        sender, event = SimpleNamespace(IsChecked=True), object()
        click(sender, event)
        Legacy.check_selected.assert_called_once_with(sender, event)
        Legacy.uncheck_selected.assert_not_called()
        sender.IsChecked = False
        click(sender, event)
        Legacy.check_selected.assert_called_once()
        Legacy.uncheck_selected.assert_called_once_with(sender, event)


if __name__ == '__main__':
    unittest.main()
