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
            '_sec_of', '_sections_in_order', 'frame_lines', 'row_key', 'merge_same', 'merge_identical',
            'nat_key', 'select_rows', 'move_groups', '_size_signature', 'legend_rows', 'note_text',
            '_text_rank', 'default_text_type', 'manual_group', 'shared_label', 'apply_order',
            'sample_row', 'insulation_shape', 'draw_insulation'}
    module.body = [n for n in module.body if isinstance(n, ast.FunctionDef) and n.name in keep]
    ns = dict(FT=304.8, PROJ_PLAN=-8, PROJ_3D=-3, VIEW_NAME_MODE='column', VIEW_COL_W=50,
              HorizontalTextAlignment=SimpleNamespace(Center=1), math=math, re=re, unicode=str,
              DisplayStyle=SimpleNamespace(HLR=2, Wireframe=1))
    exec(compile(module, str(path), 'exec'), ns)
    return SimpleNamespace(**ns)


class SheetSelectionTests(unittest.TestCase):
    def test_series_default_replaces_legacy_flags_and_keeps_new_choice(self):
        path = Path(__file__).resolve().parents[1] / 'XYZ.tab/Publish.panel/Legenda.pushbutton/script.py'
        module = ast.parse(path.read_text(encoding='utf-8-sig'))
        module.body = [n for n in module.body if
                       (isinstance(n, ast.FunctionDef) and n.name == 'row_grouping') or
                       (isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'ROW_GROUPS')]
        ns = {}
        exec(compile(module, str(path), 'exec'), ns)
        choose = ns['row_grouping']
        self.assertEqual(choose({}), 'series')
        self.assertEqual(choose(dict(merge=True, group_sizes=False)), 'series')
        for value in ('series', 'width', 'name', 'none'):
            self.assertEqual(choose(dict(row_grouping=value)), value)

    def test_exact_sheet_and_legacy_collection(self):
        path = Path(__file__).resolve().parents[1] / 'XYZ.tab/Publish.panel/Legenda.pushbutton/script.py'
        module = ast.parse(path.read_text(encoding='utf-8-sig'))
        keep = {'sheet_key', 'sheet_matches', 'sheets_by_keys'}
        module.body = [n for n in module.body if isinstance(n, ast.FunctionDef) and n.name in keep]
        a, b = [SimpleNamespace(UniqueId=k, SheetNumber='10', Name='План') for k in ('a', 'b')]
        ns = dict(sheet_items=lambda: [(a, 'A', ''), (b, 'B', '')])
        exec(compile(module, str(path), 'exec'), ns)
        find = ns['sheets_by_keys']
        self.assertEqual(find(['10|План'], 'B'), [b])
        self.assertEqual(find(['10|План']), [a, b])
        key = ns['sheet_key'](a)
        self.assertEqual(find([key]), [a])
        a.SheetNumber = '12'
        self.assertEqual(find([key]), [a])
        self.assertEqual(find(['uid:missing']), [])


class LegendTests(unittest.TestCase):
    def setUp(self):
        self.lib = legend()
        self.rows = [dict(type_id=i, family='Grille', mark='ABCD-%s' % i,
                          name='Vent', note='%s pcs' % i) for i in (1, 2)]
        self.rows.append(dict(type_id=3, system_id=7, name='VRF', mark='X3',
                              rgb=(18, 30, 230), views=[-3]))

    def test_merge_selected(self):
        rows = [dict(type_id=i, cat_id=7, mark='КСД %d' % i, name='Щель %d мм' % i,
                     ids={i, 1}, systems={'П.%d' % i}) for i in (40, 50, 100)]
        g = self.lib.manual_group(rows)
        opts = dict(manual_groups=[g], group_sizes=False)
        merged, = self.lib.legend_rows(rows, opts)
        self.assertEqual((merged['mark'], merged['name']), ('КСД...', 'Щель...'))
        self.assertEqual(merged['count'], 4)
        self.assertEqual(len(merged['systems']), 3)
        self.assertEqual(self.lib.legend_rows(rows[1:], opts), rows[1:])
        self.assertEqual(rows[0]['mark'], 'КСД 40')
        for other in (dict(sheet_num='11'), dict(mark='А', name='Проём'), dict(insulation=True)):
            with self.assertRaises(ValueError):
                self.lib.manual_group([rows[0], dict(rows[1], **other)])

    def test_select_sample(self):
        row = dict(self.rows[2], round_id=3, rect_id=22)
        key = self.lib.row_key(row)
        for mode, tid in [('rect', 22), ('round', 3), ('square', 3)]:
            out = self.lib.sample_row(row, dict(samples={key: mode}))
            self.assertEqual(out['type_id'], tid)
            self.assertEqual(out['rect'], mode == 'rect')
            self.assertEqual(self.lib.row_key(out), key)
        self.assertEqual(row['type_id'], 3)
        iso = dict(type_id=40, insulation=True, layers=[(2, (0, 0, 0), 'A')])
        self.assertFalse(self.lib.legend_rows([iso], dict(insulation='off')))
        for style, n in [('square', 5), ('duct', 7)]:
            paper = Mock()
            self.lib.draw_insulation(None, None, dict(iso, sample=style), 0, 0, 1, paper, [])
            border, edges, layers = paper.insulation.call_args.args
            self.assertEqual((len(border), border[0], layers), (n, border[-1], iso['layers']))

    def draw(self, **kw):
        paper = Mock()
        paper.frame_inset_mm = 0.0
        paper.component.return_value = (1, 1, None)
        paper.measure.return_value = (0, -0.5, 1, 0)
        options = dict(views=[-8, -7, -10, -3], brackets=True, section_mode='keywords',
                       words=['VRF'], user_order=True, grid=True, head_rule=True)
        options.update(kw)
        self.lib.layout(self.rows, options, 50, preview=paper)
        texts = [(note.text, x, y) for (note, x, y), _ in paper.text.call_args_list]
        return paper, texts

    def test_default_text_prefers_plain_adsk_and_avoids_frames(self):
        normal = dict(name='ADSK_Основной текст_2.5', color=(0, 0, 0), size=2.5,
                      italic=False, box=False, bg=True, leader=True, font='GOST Common')
        alt = dict(normal, name='Обычный', leader=False, bg=False)
        red = dict(alt, name='Красный', color=(255, 0, 0))
        frame = dict(normal, box=True)
        choose = self.lib.default_text_type
        self.assertEqual(choose(None, [red, alt, normal]), normal['name'])
        self.assertEqual(choose(None, [frame, red, alt]), alt['name'])
        self.assertEqual(choose(None, [frame, red]), red['name'])
        self.assertEqual(choose(None, []), '')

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

    def test_group_sizes_keeps_unique_instances_views_and_selection(self):
        a = dict(cat_id=4, type_id=15, family='Решетка АДН Вытяжная', main=True,
                 name='Решетка', mark='АДН 100х200', ids={42, 43}, views={'План'},
                 systems={'В'}, sheets={'1'})
        b = dict(a, type_id=16, family='Решетка АДН Приточная', mark='АДН 300×100',
                 ids={43, 44}, views={'Разрез'}, systems={'П'}, sheets={'2'})
        rows = [a, b, dict(a, type_id=17, mark='РН 100X200'), dict(a, sheet_num='A102')]
        grouped = self.lib.legend_rows(rows, dict(group_sizes=True, merge=True))
        self.assertEqual(len(grouped), 3)
        first = grouped[0]
        self.assertEqual(first['mark'], 'АДН')
        self.assertEqual(first['views'], {'План', 'Разрез'})
        self.assertEqual(first['sheets'], {'1', '2'})
        self.assertEqual(first['_keys'], [self.lib.row_key(r) for r in (a, b)])
        self.assertEqual(self.lib.note_text(first, True, True), 'В, П; 3 шт.')
        self.assertEqual(first['members'], ['АДН 100х200', 'АДН 300×100'])
        self.assertEqual(grouped[1]['mark'], 'РН 100X200')
        self.assertEqual(self.lib.legend_rows(rows, {}), grouped)
        self.assertEqual(self.lib.legend_rows(rows, dict(group_sizes=False)), rows)
        separate = self.lib.legend_rows(rows, dict(group_sizes=True), {self.lib.row_key(b)})
        self.assertEqual(len(separate), 4)
        self.assertEqual(separate[0]['count'], 2)
        self.assertEqual(a['ids'], {42, 43})

    def test_slot_width_and_execution_are_not_overall_dimensions(self):
        a = dict(cat_id=2, type_id=1, family='BLANCPRO.S_RET', main=True, mark='BLANCPRO.S-20-B-2000-2',
                 name='Диффузор щелевой, ширина щели 20', ids={1}, systems=set(), sheets=set())
        b = dict(a, type_id=2, mark='BLANCPRO.S-20-W-670-2', family='BLANCPRO.S_SUP',
                 name=a['name'] + ' мм, цвет по RAL 9003 (белый), длина 670 мм')
        c = dict(b, type_id=5, ids={2}, mark='BLANCPRO.S-20-W-1000-2',
                 name=a['name'] + ' мм, цвет по RAL 9003 (белый), длина 1000 мм, '
                 'самостоятельный диффузор: элемент + 2 торцевые пластины с двух сторон (+3 мм)')
        rows = [a, b, c, dict(a, type_id=3, mark='BLANCPRO.S-30-B-2000-2'),
                dict(a, type_id=4, mark='BLANCPRO.S-20-B-2000-G'),
                dict(a, type_id=6, name=a['name'] + ', угловое исполнение')]
        grouped = self.lib.legend_rows(rows, {'row_grouping': 'width'})
        self.assertEqual(len(grouped), 4)
        self.assertEqual(grouped[0]['merged'], 3)
        self.assertEqual(grouped[0]['count'], 2)
        self.assertEqual(grouped[0]['mark'], 'BLANCPRO.S-20-…')
        self.assertEqual(grouped[0]['name'], a['name'] + ' мм')
        rows.append(dict(a, type_id=7, mark='BLANCPRO.S-2x40-W-640-2', family='2xBLANCPRO.S_SUP',
                         name='Диффузор щелевой горизонтальный поток ширина щели 2x40 мм',
                         ids={3}, systems={'П.2'}))
        series, corner = self.lib.legend_rows(rows, {})
        self.assertEqual((series['mark'], series['name']), ('BLANCPRO.S…', 'Диффузор щелевой'))
        self.assertEqual((series['merged'], series['count'], series['sys_text']), (6, 3, 'П.2'))
        self.assertEqual(corner['type_id'], 6)

    def test_grille_on_two_systems_gets_one_short_mark(self):
        a = dict(cat_id=4, type_id=21, main=True, mark='РН 700x300', sheet_num='ТЕСТ',
                 name='Решетка наружная', family='Решетка_Воздухозабор', systems={'КМО'},
                 ids={1}, sheets={'ТЕСТ'})
        b = dict(a, type_id=22, ids={2}, systems={'МО'}, family='Решетка_Выброс')
        row, = self.lib.legend_rows([a, b], {})
        self.assertEqual((row['mark'], row['count'], row['sys_text']), ('РН', 2, 'КМО, МО'))

    def test_fan_series_get_separate_representative_components(self):
        a = dict(cat_id=2, type_id=1, family='Fan', main=True, mark='VCP-125', name='Вентилятор',
                 ids={1}, systems=set(), sheets=set(), sample_id=24)
        b = dict(a, type_id=2, sample_id=25, mark='VCP-315')
        rows = [a, b, dict(a, type_id=3, mark='VCR-125')]
        first, other = self.lib.legend_rows(rows, dict(group_sizes=True))
        self.assertEqual((first['mark'], first['type_id'], first['sample_id']), ('VCP-…', 2, 25))
        self.assertEqual(other['mark'], 'VCR-125')

    def test_distinct_sheets_and_systems(self):
        a = dict(cat_id=4, type_id=15, family='Duct', name='Supply', ids={42},
                 systems=set(), sheets=set(), sheet_num='A101', main=True, system_id=10)
        rows = [a, dict(a, sheet_num='A102'), dict(a, system_id=11)]
        self.assertEqual(len(self.lib.merge_same(rows)), 3)
        self.assertEqual(len(self.lib.legend_rows(rows, dict(group_sizes=True))), 3)
        self.assertEqual(len(set(map(self.lib.row_key, rows))), 3)
