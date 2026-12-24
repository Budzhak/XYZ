"""Regression checks for the shared layout without a Revit installation."""
import ast
import math
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock


def legend():
    path = Path(__file__).resolve().parents[1] / 'lib/xyz_legend.py'
    module = ast.parse(path.read_text(encoding='utf-8-sig'))
    keep = {'layout', 'apply_display_style', 'brace_segments', 'contiguous_groups', '_grp_key', 'plan_sections',
            '_sec_of', '_sections_in_order', 'frame_lines', 'row_key', 'merge_same', 'merge_identical', 'nat_key', 'select_rows', 'move_groups'}
    module.body = [n for n in module.body if isinstance(n, ast.FunctionDef) and n.name in keep]
    ns = dict(FT=304.8, PROJ_PLAN=-8, PROJ_3D=-3, VIEW_NAME_MODE='column', VIEW_COL_W=50,
              HorizontalTextAlignment=SimpleNamespace(Center=1), math=math, re=re, unicode=str,
              DisplayStyle=SimpleNamespace(HLR=2, Wireframe=1))
    exec(compile(module, str(path), 'exec'), ns)
    return SimpleNamespace(**ns)


class LegendTests(unittest.TestCase):
    def setUp(self):
        self.lib = legend()
        self.rows = [dict(type_id=i, family='Grille', mark='ABCD-%s' % i,
                          name='Vent', note='%s pcs' % i) for i in (1, 2)]
        self.rows.append(dict(type_id=3, system_id=7, name='VRF', mark='X3',
                              rgb=(18, 30, 230), views=[-3]))

    def draw(self, **kw):
        paper = Mock()
        paper.component.return_value = (1, 1, None)
        paper.measure.return_value = (0, -0.5, 1, 0)
        options = dict(views=[-8, -7, -10, -3], brackets=True, section_mode='keywords',
                       words=['VRF'], user_order=True, grid=True, head_rule=True)
        options.update(kw)
        self.lib.layout(self.rows, options, 50, preview=paper)
        texts = [(note.text, x, y) for (note, x, y), _ in paper.text.call_args_list]
        return paper, texts

    def test_legend_style_and_locked_view(self):
        errors = []
        view = SimpleNamespace(DisplayStyle=1)
        self.lib.apply_display_style(view, {}, errors)
        self.assertEqual(view.DisplayStyle, 2)
        self.lib.apply_display_style(view, {'display_style': 'Wireframe'}, errors)
        self.assertEqual(view.DisplayStyle, 1)
        locked = type('LockedView', (), {'DisplayStyle': property(lambda self: 2)})()
        self.lib.apply_display_style(locked, {}, errors)
        self.assertFalse(errors)
        self.lib.apply_display_style(locked, {'display_style': 'Wireframe'}, errors)
        self.assertIn('Каркас', errors[0])

    def test_preview_uses_no_document_and_places_titles_first(self):
        paper, texts = self.draw()
        headers = [y for text, _, y in texts if text == 'Графический вид']
        self.assertEqual(len(headers), 2)
        titles = [y for text, _, y in texts if text in ('ВЕНТИЛЯЦИЯ', 'КОНДИЦИОНИРОВАНИЕ')]
        self.assertTrue(all(y > head for y, head in zip(titles, headers)))
        for r in self.rows[:2]:
            self.assertIn(r['mark'], [t[0] for t in texts])
            self.assertTrue(any(r['note'] in t[0] for t in texts))
        self.assertEqual(paper.segment.call_count, 6)
        self.assertEqual(paper.component.call_count, 8)
        self.assertEqual(paper.swatch.call_args[0][:2], ((18, 30, 230), 'square'))

    def test_projection_headers_match_mixed_rows_and_color(self):
        self.rows[0]['views'] = [-8, -7, -10, -3]
        self.rows[1]['views'] = [-6, -9]
        paper, texts = self.draw(projection_titles=True, section_mode='flat', gfx_sep=True)
        headers = ['На плане', 'Спереди', 'Сзади', 'Слева', 'Справа', '3D', 'Цвет']
        positions = dict((value, x) for value, x, _ in texts)
        self.assertNotIn('Графический вид', positions)
        self.assertEqual(headers, sorted(headers, key=positions.get))
        centers = [args[1] for args, _ in paper.draw_component.call_args_list]
        self.assertEqual(len(centers), 6)
        for center, title in zip(centers, ['На плане', 'Спереди', 'Слева', '3D', 'Сзади', 'Справа']):
            following = headers[headers.index(title) + 1]
            self.assertTrue(positions[title] < center < positions[following])
        _, texts = self.draw(head=False, projection_titles=True)
        self.assertFalse(any(value in headers for value, _, _ in texts))

    def test_multi_select_in_display_order(self):
        boxes = [([key], 0, i, 1, 1) for i, key in enumerate('cabd')]
        boxes[1][0].append('merged')
        pick = self.lib.select_rows
        keys, anchor, focus = pick(boxes, set(), None, 2)
        keys, anchor, focus = pick(boxes, keys, anchor, 0, shift=True)
        self.assertEqual(keys, {'c', 'a', 'merged', 'b'})
        keys, anchor, focus = pick(boxes, keys, anchor, 1, ctrl=True)
        self.assertEqual(keys, {'c', 'b'})
        keys, anchor, focus = pick(boxes, keys, anchor, 3, ctrl=True)
        self.assertEqual(keys, {'c', 'b', 'd'})
        self.assertEqual(focus, 'd')

    def test_move_selected_blocks(self):
        move = self.lib.move_groups
        self.assertEqual(move('abcde', [0, 1, 1, 0, 1], -1), list('bcaed'))
        self.assertEqual(move('abcde', [0, 1, 1, 0, 1], 1), list('adbce'))

    def test_controls(self):
        paper, texts = self.draw(head=False, grid=False, brackets=False, swatch='circle',
                                 views=[-8], view_name_mode='none', layout='row')
        self.assertNotIn('Графический вид', [t[0] for t in texts])
        self.assertEqual(paper.component.call_count, 2)
        self.assertEqual(paper.swatch.call_args[0][1], 'circle')
        paper.segment.assert_not_called()
        paper.line.assert_not_called()
        paper, _ = self.draw(swatch='model')
        self.assertEqual(paper.component.call_count, 9)
        paper.swatch.assert_not_called()

    def test_brace_does_not_span_different_families(self):
        self.rows[1]['family'] = 'Diffuser'
        paper, _ = self.draw()
        paper.segment.assert_not_called()

    def test_row_boxes_match_sections_even_without_borders(self):
        for orientation in ('stack', 'row'):
            paper, _ = self.draw(grid=False, layout=orientation)
            boxes = [args for args, _ in paper.register_row.call_args_list]
            self.assertEqual([box[0] for box in boxes], [[self.lib.row_key(r)] for r in self.rows])
            (_, x, y, w, h), (_, x2, y2, w2, h2), (_, x3, y3, w3, h3) = boxes
            self.assertEqual(x, x2)
            self.assertAlmostEqual(y - h, y2)
            self.assertGreater(min(w, w2, w3, h, h2, h3), 0)
            if orientation == 'row':
                self.assertGreater(x3, x + w)
            else:
                self.assertLess(y3, y2 - h2)

    def test_selection_survives_both_merge_steps(self):
        a = dict(cat_id=4, type_id=15, family='Duct', name='Supply', ids={42},
                 systems=set(), sheets=set(), sheet_num='A101', main=True)
        b = dict(a, type_id=16, ids={43})
        merged = self.lib.merge_same([a, b])[0]
        c = dict(a, type_id=17, ids={44})
        group = self.lib.merge_identical([merged, c])[0]
        self.assertEqual(group['_keys'], list(map(self.lib.row_key, [a, b, c])))
        self.assertEqual(len(merged['_keys']), 2)
        self.assertNotIn('_keys', a)

    def test_distinct_sheets_and_systems(self):
        a = dict(cat_id=4, type_id=15, family='Duct', name='Supply', ids={42},
                 systems=set(), sheets=set(), sheet_num='A101', main=True, system_id=10)
        rows = [a, dict(a, sheet_num='A102'), dict(a, system_id=11)]
        self.assertEqual(len(self.lib.merge_same(rows)), 3)
        self.assertEqual(len(set(map(self.lib.row_key, rows))), 3)
