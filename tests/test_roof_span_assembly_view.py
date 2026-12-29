# -*- coding: utf-8 -*-
"""The joint drawing can be checked in CPython without Revit or WPF."""
from __future__ import unicode_literals

import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
from xyz_roof import span_assembly_view as view


def sample():
    parts = []

    def piece(x, z, end_x, end_z, size, s=0., end_s=0.):
        return dict(a=(24483.+s, x, 3232.+z), b=(24483.+end_s, end_x, 3232.+end_z), size=size)

    def put(pos, node, kind, name, part, pieces=None):
        parts.append(dict(part, key=str(len(parts)), beam=0, pos=pos, node=node,
                          name=name, kind=kind, kg=.05, pieces=pieces))

    put('01', 'Б1', 'profile', 'Балка', piece(0, 0, 2400, 0, (41, 82)))
    for i, x, direction in (('1', 0, 1), ('2', 2400, -1)):
        node = 'Б1 · ' + i
        h = piece(x, -44, x+direction*90, -44, (60, 6))
        v = piece(x+direction*3, -44, x+direction*3, -134, (60, 6))
        put('02', node, 'angle', 'Уголок', h, [h, v])
        put('03', node, 'anchor', 'Анкер', piece(x+direction*12, -87, x-direction*80, -87, (12, 12)))
        u = x+direction*42
        put('04', node, 'bolt', 'Болт', piece(u, -28, u, -28, (12, 12), -35, 40))
        put('05', node, 'washer', 'Шайба', piece(u, -28, u, -28, (24, 24), 24, 26))
        put('06', node, 'nut', 'Гайка', piece(u, -28, u, -28, (20, 20), 26, 35))
        put('07', 'Б1 · Т'+i, 'tie', 'Тяга', piece(x, 400, x+direction*450, 41, (14, 14)))
        u = 640 if i == '1' else 1760
        put('08', 'Б1 · П1', 'rod', 'Шпилька', piece(u, 60, u, -765, (14, 14)))
        for z in (-70, 42, -762, -680):
            put('09', 'Б1 · П1', 'washer', 'Шайба', piece(u, z, u, z+3, (31, 31)))
            put('10', 'Б1 · П1', 'nut', 'Гайка', piece(u, z+3, u, z+16, (26, 26)))
    put('11', 'Б1 · П1', 'profile', 'Траверса', piece(575, -710, 1825, -710, (41, 41)))
    return dict(parts=parts)


class SpanDrawing(unittest.TestCase):
    def test_both_drawings_cover_all_parts_without_altering_model(self):
        kit = sample()
        initial = copy.deepcopy(kit)
        for exploded in (False, True):
            scene = view._layout(kit, 0, exploded)
            self.assertEqual(len(scene), len(kit['parts']))
            self.assertEqual({e['p']['pos'] for e in scene},
                             {r[0]['p']['pos'] for r in view._callouts(scene)})
            for e in scene:
                for solid in e['solids']:
                    for pts, colour, outline in view._faces(e, solid):
                        for x, y in pts:
                            self.assertTrue(59. < x < 701. and 40. < y < 372.)
        self.assertEqual(initial, kit)

    def test_joint_shows_both_flanks_and_clips_beam(self):
        scene = view._layout(sample(), 0, False, 'Б1 · 1')
        self.assertEqual(len(scene), 6)
        member = next(e['p'] for e in scene if e['p'].get('context'))
        self.assertLess(abs(member['b'][1]-member['a'][1]), 320.)
        self.assertEqual(len(next(e for e in scene if e['p']['kind']=='angle')['solids']), 2)
        self.assertEqual(len(view._callouts(scene)), 5)

    def test_head_faces_out_and_spacing_separates_hardware(self):
        scene = view._layout(sample(), 0, True)
        hardware = [e for e in scene if e['p']['kind'] in view._FASTENERS]
        for e in hardware:
            self.assertNotEqual(e['origin'], e['xy'])
            for other in hardware:
                if e is not other:
                    self.assertGreater(view._length(view._diff(e['xy'], other['xy'])), 6.)
        bolt = next(e for e in scene if e['p']['kind'] == 'bolt')
        head = next(s for s in bolt['solids'] if s[0] == 'head')
        self.assertAlmostEqual(head[2][0], bolt['p']['a'][0]-.65*12)
        self.assertAlmostEqual(view._length(view._diff(head[3][0], head[1])), 1.8*12./2.)

    def test_scope_and_empty_drawings(self):
        self.assertEqual(view._layout(sample(), 1, True), [])
        self.assertEqual(view._layout(sample(), 0, True, 'Б1 · н/д'), [])
        self.assertEqual(view._layout({'parts': []}, 0, False), [])


if __name__ == '__main__':
    unittest.main()
