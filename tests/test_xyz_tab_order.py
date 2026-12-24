"""Positioning tests independent of Revit or user settings."""
import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace


spec = importlib.util.spec_from_file_location('xyz_tab_order',
    Path(__file__).resolve().parents[1] / 'lib/xyz_tab_order.py')
order = importlib.util.module_from_spec(spec)
spec.loader.exec_module(order)


class Tabs(list):
    Count = property(len)
    fail = False
    moves = 0

    def Remove(self, tab):
        self.remove(tab)
        self.moves += 1
        self.owner.ActiveTab = None
        return True

    def Insert(self, index, tab):
        if self.fail:
            self.fail = False
            raise RuntimeError('Test insert failure')
        self.insert(index, tab)


class RibbonTests(unittest.TestCase):
    def setUp(self):
        self.tabs = Tabs(SimpleNamespace(Id=t, Title=t, IsVisible=t != 'Hidden',
                                         IsContextualTab=t == 'Modify')
                         for t in ['Home', 'Insert', 'Systems', 'XYZ', 'Other', 'Hidden', 'Modify'])
        self.active = self.tabs[3]
        self.ribbon = self.tabs.owner = SimpleNamespace(Tabs=self.tabs, ActiveTab=self.active)

    def test_existing_preferences(self):
        self.assertEqual(order.preference({}), 'after:Insert')
        self.assertEqual(order.preference({'tab_after_insert': False}), 'free')
        self.assertEqual(order.preference({'tab_after_insert': True}), 'after:Insert')
        self.assertEqual(order.preference({'tab_after_insert': False,
                                           'tab_position': 'after:Systems'}), 'after:Systems')
        self.assertEqual(order.preference({'tab_position': 'free'}), 'free')
        self.assertEqual(order.preference({'tab_position': 'after:'}), 'after:Insert')

    def test_positions_idempotent(self):
        for value, pos in [('first', 0), ('after:Insert', 2), ('last', 4),
                           ('after:Systems', 3), ('free', 3)]:
            self.assertTrue(order.place(self.ribbon, value))
            self.assertEqual(self.tabs.index(self.active), pos)
            self.assertIs(self.ribbon.ActiveTab, self.active)
            self.assertEqual([t.Id for t in self.tabs if t != self.active],
                             ['Home', 'Insert', 'Systems', 'Other', 'Hidden', 'Modify'])
            moves = self.tabs.moves
            self.assertTrue(order.place(self.ribbon, value))
            self.assertEqual(self.tabs.moves, moves)

    def test_missing_and_contextual_tabs(self):
        for anchor in ['XYZ', 'Hidden', 'Modify', 'Removed']:
            self.assertFalse(order.place(self.ribbon, 'after:' + anchor))
        self.assertEqual(self.tabs.moves, 0)
        self.tabs[-2].IsVisible = True
        self.assertTrue(order.place(self.ribbon, 'after:Hidden'))
        self.assertIs(self.tabs[-2], self.active)

    def test_insert_failure_restores_tab(self):
        before = list(self.tabs)
        self.tabs.fail = True
        with self.assertRaises(RuntimeError):
            order.place(self.ribbon, 'first')
        self.assertEqual(before, self.tabs)
        self.assertIs(self.ribbon.ActiveTab, self.active)
