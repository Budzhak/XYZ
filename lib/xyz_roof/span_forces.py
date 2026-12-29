# -*- coding: utf-8 -*-
"""Forces applied by one beam assembly to each supporting node, in kN."""
from __future__ import unicode_literals
import math
from .beam_loads import G


def forces(plan, i, ctx, r):
    """Report support demands for a solved load case of beam i.

    Positive pull points out of the substrate, positive down is gravity.
    In a ceiling suspension these are the SAME component. The number of
    anchors is descriptive only. No local plate moment, prying force or
    force distribution among the anchors is inferred here.
    """
    if not r:
        return []
    counts = {}
    for part in plan['kit']['parts']:
        if part['beam'] == i and part['kind'] == 'anchor':
            node = part['node']
            counts[node] = counts.get(node, 0) + 1
    rows = []
    for side, label in enumerate(('Слева', 'Справа')):
        node = 'Б%d · %s' % (i + 1, label)
        fx, fy = r['end_reactions_kn'][side]
        down = fy + r['at_support_kg'][side] * G
        if not plan['walls']:
            rows.append(dict(key='slab', side=side, count=counts.get(node, 0),
                             pull=down, down=down, total=abs(down)))
            continue
        # The solver reports reactions ON the frame (+right, +up).
        # Reverse them on the wall and project onto its inward-facing normal.
        sign = -1. if side == 0 else 1.
        has_tie = r['left'] if side == 0 else r['right']
        # Only the fraction borne directly by the upper fastening is moved
        # from this end's fixed mass. The other fraction loads the beam.
        top = ctx['tie_kg'][side] * G if has_tie else 0.
        rows.append(dict(key='wall', side=side, count=counts.get(node, 0),
                         pull=sign * fx, down=down - top, total=math.hypot(fx, down - top)))
        if has_tie:
            hx, vy = r['upper_reactions_kn'][side]
            rows.append(dict(key='brace', side=side, count=counts.get(node + ' · Тяга', 0),
                             pull=sign * hx, down=vy + top, total=math.hypot(hx, vy + top)))
    return rows
