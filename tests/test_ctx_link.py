# -*- coding: utf-8 -*-
import sys
from types import ModuleType
from unittest import TestCase
from unittest.mock import Mock, patch
from pathlib import Path
from types import SimpleNamespace as Obj


class Items(list):
    Add = list.append
    Remove = list.remove
    Count = property(len)


class Event(Items):
    def __iadd__(self, value):
        self.append(value)
        return self

    def __isub__(self, value):
        self.remove(value)
        return self


class Link:
    pass


class ContextLinkTests(TestCase):
    def setUp(self):
        domain = {}
        modules = {name: ModuleType(name) for name in (
            'clr', 'Autodesk', 'Autodesk.Windows', 'Autodesk.Revit', 'Autodesk.Revit.UI',
            'Autodesk.Revit.UI.Events', 'System', 'System.Windows', 'System.Windows.Input')}
        modules['clr'].AddReference = Mock()
        modules['System.Windows.Input'].ICommand = object
        modules['System'].AppDomain = Obj(CurrentDomain=Obj(GetData=domain.get, SetData=domain.__setitem__))
        modules['System'].EventHandler = {Event: lambda fn: lambda *args: fn(*args)}
        modules['Autodesk.Revit.UI.Events'].SelectionChangedEventArgs = Event
        modules['Autodesk.Revit.UI'].RevitCommandId = Mock()
        self.doc = Mock()
        self.doc.GetElement.side_effect = {1: Link(), 2: object(), 3: Link(), 4: object()}.get
        def collect(doc, ids):
            collector = Mock()
            collector.OfClass.return_value.FirstElementId.return_value = next(
                (i for i in ids if isinstance(doc.GetElement(i), Link)), -1)
            return collector
        modules['Autodesk.Revit'].DB = Obj(RevitLinkInstance=Link, FilteredElementCollector=collect,
                                          ElementId=Obj(InvalidElementId=-1))
        self.mod = Obj(Id='Modify', Title='Modify', Panels=Items())
        self.original = Obj(Id='XYZ%Model%LinkOpacity', Text='Прозрачные\nсвязи', Image='i',
                            LargeImage='L', ToolTip='t', Size=1, Orientation=1, CommandHandler=Mock())
        src = Obj(Title='Сделать', Items=Items([self.original]))
        xyz = Obj(Id='XYZ', Title='XYZ', Panels=[Obj(IsVisible=True, Source=src)])
        aw = modules['Autodesk.Windows']
        aw.ComponentManager = Obj(Ribbon=Obj(Tabs=[self.mod, xyz]))
        aw.RibbonPanelSource = aw.RibbonRowPanel = lambda: Obj(Items=Items())
        aw.RibbonButton = aw.RibbonPanel = Obj
        self.ns = {}
        file = Path(__file__).resolve().parents[1] / 'lib/xyz_ctxpanel.py'
        with patch.dict(sys.modules, modules):
            exec(compile(file.read_bytes(), str(file), 'exec'), self.ns)
            self.ns['_log'] = self.fail
            self.ns['_hooked'].append(1)
            self.app = Obj(SelectionChanged=Event(), ActiveUIDocument=Obj(Document=self.doc, Selection=Mock()))
            self.app.ActiveUIDocument.Selection.GetElementIds.return_value = Items([1])
            for _ in range(2):
                self.ns['hook_selection'](self.app)
                self.ns['install'](self.app)
        self.button = self.mod.Panels[0].Source.Items[0]

    def test_reload_and_dispatch(self):
        self.assertEqual(len(self.app.SelectionChanged), 1)
        self.assertEqual(len(self.mod.Panels), 1)
        self.assertTrue(self.button.IsVisible)
        self.button.CommandHandler.Execute(self.button)
        self.original.CommandHandler.Execute.assert_called_once_with(self.original)

    def test_link_between_identify_and_filter(self):
        items = self.ns['_tab'](title='XYZ').Panels[0].Source.Items
        for name in ('WhoFilter', 'Analis'):
            items.append(Obj(**dict(vars(self.original), Id='XYZ%Find%' + name)))
        self.ns['install'](self.app)
        buttons = self.mod.Panels[0].Source.Items
        self.assertEqual([b.Id for b in buttons],
                         ['XYZ_ctx_Analis', 'XYZ_ctx_LinkOpacity', 'XYZ_ctx_WhoFilter'])

    def test_align_touches_leader_stack_on_plan_and_3d(self):
        items = self.ns['_tab'](title='XYZ').Panels[0].Source.Items
        self.ns['aw'].RibbonItemSize = Obj(Standard=1)
        for name in ('Align', 'Cut3D', 'MEPAlign', 'Reset'):
            items.append(Obj(**dict(vars(self.original), Id='XYZ%Tools%' + name)))
        self.ns['install'](self.app)
        buttons = self.mod.Panels[0].Source.Items
        self.assertEqual(buttons[-1].Items[0].Id, 'XYZ_ctx_Reset')
        for is3d in (True, False, True):
            self.ns['_set_3d_visible'](is3d)
            visible = [b.Id for b in buttons[:-1] if getattr(b, 'IsVisible', True)]
            self.assertEqual(visible, ['XYZ_ctx_LinkOpacity', 'XYZ_ctx_MEPAlign'] +
                             (['XYZ_ctx_Cut3D'] if is3d else []) + ['XYZ_ctx_Align'])

    def test_selection(self):
        for ids, expected in [([], False), ([1], True), ([2], False), ([2, 1], True),
                              ([1, 3], True), ([2, 4], False)]:
            event = Obj(GetDocument=lambda: self.doc, GetSelectedElements=lambda: Items(ids))
            self.app.SelectionChanged[0](self.app, event)
            self.assertEqual(self.button.IsVisible, expected, ids)
