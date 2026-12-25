"""Selected MEP segments and intermediate fittings, without a running Revit."""
import ast
import unittest
from collections import deque
from pathlib import Path
from types import SimpleNamespace as Obj


class ExplodeTests(unittest.TestCase):
    def setUp(self):
        source = Path(__file__).resolve().parents[1] / 'XYZ.tab/Explode.panel/explode.pushbutton/script.py'
        tree = ast.parse(source.read_text(encoding='utf-8-sig'))
        tree.body = [f for f in tree.body if isinstance(f, ast.FunctionDef)
                     and f.name in ('_iv', 'connectors', 'neighbours', 'bridges')]
        env = dict(deque=deque, FITTING_CATS={2, 3}, RDB=Obj(MEPSystem=type('System', (), {}),
                                                           ConnectorType=Obj(Logical='logical')))
        exec(compile(tree, str(source), 'exec'), env)
        self.bridges = env['bridges']
        self.parts = {}

    def add(self, i, cat):
        self.parts[i] = Obj(Id=Obj(Value=i), Category=Obj(Id=Obj(IntegerValue=cat)),
                            ConnectorManager=Obj(Connectors=[]))

    def link(self, i, j, kind='physical'):
        for a, b in ((i, j), (j, i)):
            self.parts[a].ConnectorManager.Connectors.append(
                Obj(ConnectorType=kind, IsConnected=True, AllRefs=[Obj(Owner=self.parts[b])],
                    IsConnectedTo=lambda ref: True))

    def test_two_groups_and_unselected_spur(self):
        for i in (1, 2, 3, 4):
            self.add(i, 1)
        for i in (5, 6, 7, 8):
            self.add(i, 3 if i == 6 else 2)
        for a, b in ((1, 5), (5, 6), (6, 2), (5, 7), (3, 8), (8, 4)):
            self.link(a, b)
        self.assertEqual(set(self.bridges({i: self.parts[i] for i in (1, 2, 3, 4)})), {5, 6, 8})
        self.assertFalse(self.bridges({1: self.parts[1]}))

    def test_no_bridge_through_unselected_pipe_or_logical_connector(self):
        for i in (1, 2, 3):
            self.add(i, 1)
        self.add(4, 2)
        self.link(1, 4)
        self.link(4, 3)
        self.link(3, 2)
        self.link(4, 2, 'logical')
        self.assertFalse(self.bridges({i: self.parts[i] for i in (1, 2)}))
