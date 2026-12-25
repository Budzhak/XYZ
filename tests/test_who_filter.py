# -*- coding: utf-8 -*-
"""WhoFilter logic without launching Revit."""
import ast
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import Mock


class Filter:
    def __init__(self, number):
        self.Id = number


class WhoFilterTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / 'XYZ.tab/Inspect.panel/WhoFilter.pushbutton/script.py'
        tree = ast.parse(path.read_text(encoding='utf-8-sig'))
        names = {'editor_filter_id', 'go_filters', 'matches_name', 'copy_sample', 'has_changes', 'pending',
                 'sample_keys', '_report_text', '_write_report', '_prune'}
        tree.body = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name in names]
        self.elements = {9: Filter(9), 12: Filter(12), -5: object()}
        self.collector = Mock()
        self.collector.OfClass.return_value = []
        self.app = Mock()
        self.win = Mock(Tag=None)
        self.rows = []
        self.scope = dict(doc=Obj(GetElement=self.elements.get), rows=self.rows, FilterElement=Filter,
                          FilteredElementCollector=lambda doc: self.collector,
                          xyz_fade=Obj(is_helper=lambda f: f.Id == 1), dlg=self.win,
                          uidoc=Obj(Application=self.app), PostableCommand=Obj(Filters='filters'),
                          RevitCommandId=Obj(LookupPostableCommandId=lambda cid: cid),
                          forms=Mock(), TITLE='test', _iv=lambda x: x, state={},
                          Visibility=Obj(Visible=True), fill_editor=Mock(), mark_dirty=Mock())
        exec(compile(tree, str(path), 'exec'), self.scope)

    def row(self, fid):
        self.scope['state'][fid] = [True, True]
        data = dict(cfg_color=(255, 255, 255), cfg_pat=33, cbg_pat=5, sfg_vis=False, transp=1)
        data = data if fid == 9 else {}
        row = dict(kind='flt' if fid > 0 else 'cat', fid=fid, hits=0, enabled=True, visible=True,
                   f=Obj(GetCategories=Mock()), ed=Obj(), switches=[Obj(IsChecked=True), Obj(IsChecked=True)],
                   cur=dict(data), orig=data, fade_cur=0, fade_orig=0, rules=str(fid))
        self.rows.append(row)
        return row

    def test_generic_and_targeted_no_hits(self):
        for fid in (-5, 9, 12):
            self.row(fid)
        self.scope['go_filters']()
        self.assertEqual(self.win.Tag, 9)
        self.scope['go_filters'](12)
        self.assertEqual(self.win.Tag, 12)
        self.app.PostCommand.assert_not_called()

    def test_project_filters_without_view_filters(self):
        self.row(-5)
        self.collector.OfClass.return_value = [Filter(1), Filter(12)]
        self.scope['go_filters']()
        self.assertEqual(self.win.Tag, 12)

    def test_no_filters(self):
        self.row(-5)
        self.scope['go_filters']()
        self.app.PostCommand.assert_called_once_with('filters')
        self.assertIsNone(self.win.Tag)
        self.win.Close.assert_called_once()

    def test_copy_only_draft(self):
        source, target = self.row(9), self.row(12)
        self.scope['state'][9][1] = source['visible'] = False
        self.scope['copy_sample'](target, source, False)
        self.assertEqual(target['cur'], source['cur'])
        self.assertEqual(target['orig'], {})
        self.assertEqual(target['rules'], '12')
        self.assertTrue(target['switches'][1].IsChecked)
        self.assertEqual(self.scope['pending'](), [target])
        target['cur']['cfg_pat'] = 1
        self.assertEqual(source['cur']['cfg_pat'], 33)
        self.scope['copy_sample'](target, source, True)
        self.assertFalse(target['switches'][1].IsChecked)

    def test_individual_layers_and_composition(self):
        keys = self.scope['sample_keys']
        data = dict(sfg_vis=True, sbg_vis=True, cfg_vis=False, cbg_vis=True)
        self.assertEqual(keys(data, 's', 'fg'), ['sfg'])
        self.assertEqual(keys(data, 's', 'bg'), ['sbg'])
        self.assertEqual(keys(data, 's', ''), ['sbg', 'sfg'])
        self.assertEqual(keys(data, 'c', 'fg'), ['cfg'])
        self.assertEqual(keys(data, 'c', ''), ['cbg'])
        data['cbg_vis'] = False
        self.assertEqual(keys(data, 'c', ''), [])
        self.assertEqual(keys(data, 's', ''), ['sbg', 'sfg'])

    def test_search(self):
        match = self.scope['matches_name']
        self.assertTrue(match('db_Стены_Кирпич', ' киРп СТЕН '))
        self.assertTrue(match('db_Каркас несущий_Ж/Б', 'ж/б'))
        self.assertFalse(match('db_Стены_Кирпич', 'СТЕН бетон'))

    def test_report_applied_layers_link_and_history(self):
        r = self.row(9)
        r.update(hits=1, name='Стены', order=1, ogs=['полутон'], fade_cur=60, fade_orig=25)
        for key in ('sfg', 'sbg', 'cfg', 'cbg'):
            r['orig'].update({key + '_pat': 3, key + '_vis': key != 'sbg', key + '_color': (1, 2, 3)})
        self.scope.update(doc=Obj(Title='Тест'), view=Obj(Id=5, Name='План'), TPL=Obj(Name='АР'),
                          FILLS=[(3, 'Кирпич')], tpl_note='', targets=[
                              (Obj(Id=7, Category=Obj(Name='Стены')), Obj(), 'связь «АР.ifc»')])
        with TemporaryDirectory() as folder:
            root = Path(folder)
            other = root / 'XYZ_WhoFilter_20261225_120000_000099_другой.txt'
            other.write_text('заметки', encoding='utf-8')
            note = root / 'старый.txt'
            note.touch()
            paths = [root / f'XYZ_WhoFilter_20261225_120000_{i:06}_План.txt' for i in range(12)]
            for path in paths:
                self.scope['_write_report'](str(path))
            self.scope['_prune'](folder)
            self.assertEqual(set(root.iterdir()), {other, note, *paths[2:]})
            data = paths[-1].read_text(encoding='utf-8-sig')
            for term in ('шаблон «АР»', 'АР.ifc', 'полутон', 'блёклость: 25%', 'скрыто', 'Сечение, фон'):
                self.assertIn(term, data)
            self.assertEqual(data.count('Кирпич'), 4)
            self.assertNotIn('60%', data)
