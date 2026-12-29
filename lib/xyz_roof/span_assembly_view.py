# -*- coding: utf-8 -*-
"""Assembly and exploded axonometric views of one span or joint, 760 x 410 DIP."""
from __future__ import unicode_literals

import math


# Orthographic camera. Input is (s, x, z) in millimetres. Positive depth faces
# the viewer. Keep the beam nearly horizontal even for very long assemblies.
_U = (-.435889894, .9, 0.)
_V = (.36, .1743559576, -.916515139)
_D = (.824863625, .399499687, .4)
_FASTENERS = ('bolt', 'nut', 'washer', 'anchor')
_METAL = ('CAD7DF', '90A6B4', '627989', '354F5E')
_FIX = ('BBCED4', '76909C', '476170', '233F4B')
_GREEN = ('A2DCC2', '4C9F7B', '2A7357', '16503C')
_AMBER = ('FFE39B', 'FFB32B', 'E48912', '8C4707')
_DIM = ('EDF2F3', 'D6E0E3', 'C4D0D5', 'A3B4BB')
_INK = '1B3327'
_GREY = '50695F'


def _diff(a, b):
    return tuple(i-j for i, j in zip(a, b))


def _add(a, v, k=1.):
    return tuple(i+j*k for i, j in zip(a, v))


def _dot(a, b):
    return sum(i*j for i, j in zip(a, b))


def _length(v):
    return math.sqrt(_dot(v, v))


def _normal(v):
    d = _length(v)
    return tuple(i/d for i in v) if d > 1.e-6 else (0., 1., 0.)


def _project(x):
    return (_dot(x, _U), _dot(x, _V))


def _corners(piece, kind):
    """Prismatic, circular or hexagonal section perpendicular to the member."""
    a, b = piece['a'], piece['b']
    axis = _normal(_diff(b, a))
    w, h = [max(.5, float(n)) for n in piece['size']]
    r = math.hypot(axis[1], axis[2])
    if piece.get('normal'):
        u = piece['normal']
        v = (axis[1]*u[2]-axis[2]*u[1], axis[2]*u[0]-axis[0]*u[2], axis[0]*u[1]-axis[1]*u[0])
    elif r > 1.e-6:
        v = (0., -axis[2]/r, axis[1]/r)
        u = (r, -axis[0]*axis[1]/r, -axis[0]*axis[2]/r)
    else:
        u, v = (0., 1., 0.), (0., 0., -axis[0])
    if kind in ('nut', 'head', 'washer', 'rod', 'tie', 'bolt', 'anchor'):
        n = 6 if kind in ('nut', 'head') else 12
        section = [(math.cos(i*2.*math.pi/n), math.sin(i*2.*math.pi/n))
                   for i in range(n)]
    else:
        section = [(-1., -1.), (1., -1.), (1., 1.), (-1., 1.)]
    rim = [_add(tuple(x*s*w*.5 for s in u), v, y*h*.5) for x, y in section]
    near, far = (a, b) if _dot(axis, _D) < 0 else (b, a)
    return (kind, near, far, [_add(near, p) for p in rim],
            [_add(far, p) for p in rim])


def _solids(p):
    if p.get('pieces'):
        pieces = [_corners(piece, 'box') for piece in p['pieces']]
    else:
        pieces = [_corners(p, p['kind'])]
        if p['kind'] == 'bolt':
            d = float(p['size'][0])
            axis = _normal(_diff(p['b'], p['a']))
            pieces.append(_corners(dict(a=p['a'], b=_add(p['a'], axis, -.65*d),
                                        size=(1.8*d, 1.8*d)), 'head'))
    return sorted(pieces, key=lambda a: _dot(a[1], _D)+_dot(a[2], _D))


def _bounds(points):
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def _members(kit, index, node):
    """Never alter actual cut lengths or add a second profile to the schedule."""
    beam = [p for p in kit.get('parts', []) if p['beam'] == index]
    if node is None:
        return beam
    scope = [p for p in beam if p['node'] == node]
    if not scope:
        return []
    for p in beam:
        if p['kind'] != 'profile' or p['node'] == node:
            continue
        if not p['name'].startswith('Балка'):
            continue
        xs = [piece[k][1] for part in scope for piece in part.get('pieces') or [part]
              for k in ('a', 'b')]
        lo, hi = sorted((p['a'][1], p['b'][1]))
        left, right = max(lo, min(xs)-120.), min(hi, max(xs)+120.)
        if right > left:
            a, b = list(p['a']), list(p['b'])
            a[1], b[1] = left, right
            scope.append(dict(p, a=a, b=b, context=True, pieces=None))
        break
    return scope


def _entry(part):
    solids = _solids(part)
    points = [v for solid in solids for v in solid[3]+solid[4]]
    x, y, x1, y1 = _bounds([_project(v) for v in points])
    ends = (_project(part['a']), _project(part['b']))
    return dict(p=part, solids=solids, ends=ends, centre=((x+x1)*.5, (y+y1)*.5),
                depth=sum(_dot(v, _D) for v in points)/len(points),
                bounds=(x, y, x1, y1))


def _dist(pt, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    px, py = pt[0]-a[0], pt[1]-a[1]
    n = dx*dx+dy*dy
    t = min(1., max(0., (dx*px+dy*py)/n)) if n else 0.
    return math.hypot(px-dx*t, py-dy*t)


def _screen(e, pt):
    return _add(e['xy'], _diff(pt, e['centre']), e['scale'])


def _spread(entries):
    """Displace whole parts in the drawing plane only. Even coincident washers
    get separate slots. Broken lines return to their actual assembly points.
    """
    occupied = []
    small = []
    for e in entries:
        p = e['p']
        kind = p['kind']
        x, y = e['origin']
        sx, sy = e['extent']
        if kind in _FASTENERS or (max(sx, sy) < 63. and kind != 'profile'):
            small.append(e)
            continue
        # The main beam stays put and acts as a datum.
        dx, dy = 0., 0.
        if kind == 'tie':
            dy = -24.
        elif kind == 'angle':
            dy = 42.
        elif kind == 'plate' and y < 0:
            dy = -48.
        elif kind != 'profile' or p['name'].startswith('Траверса'):
            dy = 24. if y >= 0. else -24.
        e['xy'] = (x+dx, y+dy)
        for piece in p.get('pieces') or [p]:
            a, b = [_screen(e, _project(piece[v])) for v in ('a', 'b')]
            occupied.append((a, b, max(2., max(piece['size'])*e['scale']*.61)))
    # Place the largest fasteners first. Score nearby free spaces against the
    # actual beam, rods and previously placed fittings, not just their centres.
    for e in sorted(small, key=lambda i: -max(i['extent'])):
        x, y = e['origin']
        rx, ry = e['extent']
        radius = max(4., math.hypot(rx, ry)*.47)
        start = math.atan2(y, x*.25)
        best = None
        for step in (13., 27., 45., 68., 96., 132., 175.):
            distance = radius+step
            for i in range(16):
                angle = start+math.pi*((i+1)//2)*(1 if i%2 else -1)/8.
                target = x+math.cos(angle)*distance, y+math.sin(angle)*distance
                cost = distance+.7*i
                for a, b, r in occupied:
                    penalty = r+radius+4.-_dist(target, a, b)
                    if penalty > 0.:
                        cost += penalty*12.
                        if best and cost >= best[0]:
                            break
                if best is None or cost < best[0]:
                    best = cost, target
            if best[0] < distance+11.:
                break
        e['xy'] = best[1]
        occupied.append((e['xy'], e['xy'], radius))


def _layout(kit, index, exploded, node=None):
    entries = [_entry(p) for p in _members(kit, index, node)]
    if not entries:
        return []
    x, y, right, bottom = _bounds([corner for e in entries for corner in
                                  (e['bounds'][:2], e['bounds'][2:])])
    origin = ((x+right)*.5, (y+bottom)*.5)
    scale = min(628./max(right-x, 1.), 299./max(bottom-y, 1.))
    for e in entries:
        a, b, c, d = e['bounds']
        e['origin'] = e['xy'] = tuple(v*scale for v in _diff(e['centre'], origin))
        k = scale
        if exploded and e['p']['kind'] in _FASTENERS:
            k = max(scale, 9./max(1., min(c-a, d-b)))
        e['scale'] = k
        e['extent'] = (k*(c-a), k*(d-b))
    if exploded:
        _spread(entries)
    points = [e['origin'] for e in entries]
    for e in entries:
        points.extend([_add(e['xy'], e['extent'], sign) for sign in (-.5, .5)])
    x, y, right, bottom = _bounds(points)
    centre = ((x+right)*.5, (y+bottom)*.5)
    scale = min(632./max(right-x, 1.), 316./max(bottom-y, 1.), 1.)
    for e in entries:
        for key in ('xy', 'origin'):
            e[key] = _add((380., 206.), _diff(e[key], centre), scale)
        e['scale'] *= scale
        e['extent'] = tuple(d*scale for d in e['extent'])
    # Here a rod passes *through* the main profile. Do not let the far end of
    # a long member make its cap jump in front of the hardware at the near end.
    def layer(e):
        p = e['p']
        if exploded:
            return (int(p['kind'] in _FASTENERS), e['depth'])
        return ({'anchor': 0, 'rod': 0, 'tie': 0, 'bolt': 0, 'profile': 1,
                 'plate': 2, 'angle': 2, 'washer': 3, 'nut': 3}.get(p['kind'], 1),
                e['depth'])
    return sorted(entries, key=layer)


def _landing(e, side):
    """Keep leaders on the steel, even when the centre of a clamp is empty."""
    p = e['p']
    if p.get('pieces'):
        midpoints = [_project(_add(piece['a'], _diff(piece['b'], piece['a']), .5))
                     for piece in p['pieces']]
        return min((_screen(e, pt) for pt in midpoints), key=lambda pt: abs(side-pt[0]))
    if p['kind'] == 'profile' and e['extent'][0] > 170.:
        end = min(e['ends'], key=lambda pt: abs(_screen(e, pt)[0]-side))
        return _screen(e, _add(e['centre'], _diff(end, e['centre']), .43))
    return e['xy']


def _callouts(entries):
    """One numbered leader per position. Stack left and right independently."""
    groups = {}
    for e in entries:
        if not e['p'].get('context'):
            groups.setdefault(e['p']['pos'], []).append(e)
    reps = []
    for pos, items in groups.items():
        first = min(items, key=lambda a: a['xy'][0])
        last = max(items, key=lambda a: a['xy'][0])
        cost = first['xy'][0] - (760.-last['xy'][0])
        reps.append((cost, pos, first, last))
    reps.sort(key=lambda i: i[:2])
    output = []
    half = (len(reps)+1)//2
    for side, subset in ((30., reps[:half]), (730., reps[half:])):
        gap = min(36., 304./max(1, len(subset)-1))
        labels = []
        for cost, pos, first, last in subset:
            e = first if side == 30. else last
            x, y = _landing(e, side)
            labels.append((x, y, e))
        labels.sort(key=lambda r: r[1])
        heights = []
        # Least-squares packing of neighbouring label clusters. Offsetting a
        # whole cluster by half its height avoids pushing every tag below it.
        blocks = []
        for i, (x, y, e) in enumerate(labels):
            blocks.append((y-i*gap, 1))
            while len(blocks) > 1 and blocks[-1][0] < blocks[-2][0]:
                b, j = blocks.pop()
                a, k = blocks.pop()
                blocks.append(((a*k+b*j)/(k+j), k+j))
        for value, count in blocks:
            base = max(54., min(358.-gap*(len(labels)-1), value))
            for j in range(count):
                heights.append(base+len(heights)*gap)
        # Uncross leaders whose landing points are at very different depths.
        elbow = side+30. if side < 380. else side-30.
        for turn in range(len(labels)):
            for i in range(len(labels)-1):
                x, y = labels[i][:2]
                u, v = labels[i+1][:2]
                dx, du = abs(x-elbow), abs(u-elbow)
                end = min(dx, du)
                if (y-heights[i])*end/dx-(v-heights[i+1])*end/du > gap:
                    labels[i], labels[i+1] = labels[i+1], labels[i]
        for (x, y, e), h in zip(labels, heights):
            output.append((e, side, h, x, y))
    return output


def _faces(e, solid):
    """Only front-facing facets. Nut and washer bores are drawn on the cap."""
    kind, near, far, first, last = solid
    a = [_screen(e, _project(pt)) for pt in first]
    b = [_screen(e, _project(pt)) for pt in last]
    centre = _screen(e, _project(near))
    tip = _screen(e, _project(far))
    round_part = len(a) > 4
    paired = kind == 'profile' and e['p']['size'][1] in (82., 124.)
    for i, pt in enumerate(a):
        other = a[i-1]
        normal = _normal(_diff(_add(first[i-1], _diff(first[i], first[i-1]), .5), near))
        if _dot(normal, _D) < .001:
            continue
        colour = 0 if normal[2] > .45 else 1 if normal[0] > .2 else 2
        yield [other, pt, b[i], b[i-1]], colour, not round_part or len(a) == 6
        if kind == 'profile' and _length(_diff(other, pt)) > 4.:
            l, r = _diff(pt, other), _diff(b[i], b[i-1])
            if not i % 2 and not paired:
                continue
            # The paired section has a back-to-back web. The open channel
            # and its end return are visible from above.
            f = .235 if i % 2 else .035
            yield [_add(other, l, .5-f), _add(b[i-1], r, .5-f),
                   _add(b[i-1], r, .5+f), _add(other, l, .5+f)], 2, False
    if abs(_dot(_normal(_diff(near, far)), _D)) > .02:
        yield a, 0 if centre[1] < tip[1] else 2, True
        if kind in ('washer', 'nut'):
            w = float(e['p']['size'][0])
            ratio = float(e['p'].get('bore', w*.49) or 0.)/w
            if ratio:
                yield [_add(centre, _diff(pt, centre), ratio) for pt in a], 3, False
        elif kind == 'profile':
            w, h = e['p']['size']
            dx, dy = _diff(a[1], a[0]), _diff(a[3], a[0])
            for lo, hi in ([(0., .5), (.5, 1.)] if paired else [(0., 1.)]):
                u, v = 2./w, 2./h
                yield [_add(_add(a[0], dx, x), dy, y) for x, y in (
                    (u, lo+v), (1.-u, lo+v), (1.-u, hi-v), (u, hi-v))], 3, False


def _pick(item, callback, pos, tip):
    from System.Windows.Input import Cursors
    item.ToolTip = tip
    if callback is not None:
        def choose(sender, event):
            event.Handled = True
            callback(pos)

        item.Cursor = Cursors.Hand
        item.MouseLeftButtonDown += choose


def _text(c, text, x, y, size, colour, bold=False, align=0., width=320.):
    from System.Windows import Size, TextTrimming
    from System.Windows.Controls import Canvas
    from .beam_plot import _label
    _label(c, text, x, y, colour, size, bold)
    label = c.Children[c.Children.Count-1]
    label.TextTrimming = TextTrimming.CharacterEllipsis
    label.MaxWidth = width
    label.Measure(Size(width, 35.))
    Canvas.SetLeft(label, x-label.DesiredSize.Width*align)
    return label


def _tip(p):
    from .beam_plot import _num
    text = 'Поз. %s  ·  %s\n%s' % (p['pos'], p['name'], p['node'])
    if p.get('kg') is not None:
        text += '  ·  '+_num(p['kg'], 3)+' кг'
    if p.get('context'):
        text += '\nПоказан фрагмент балки'
    return text


def _paint(c, e, selected, callback):
    from System.Windows.Controls import Canvas
    from .beam_plot import _add as mount, _shape, _dot as marker
    p = e['p']
    hot = p['pos'] == selected
    palette = _METAL
    if hot:
        palette = _AMBER
    elif selected or p.get('context'):
        palette = _DIM
    elif p['kind'] in _FASTENERS:
        palette = _FIX
    elif p['kind'] in ('saddle', 'tie', 'angle', 'plate'):
        palette = _GREEN
    layer = Canvas()
    mount(c, layer)
    _pick(layer, callback, p['pos'], _tip(p))
    for solid in e['solids']:
        for pts, colour, edge in _faces(e, solid):
            _shape(layer, pts, palette[colour], palette[3] if edge else palette[colour],
                   (.85 if hot else .55) if edge else .4)
    if max(e['extent']) < 6. or (hot and max(e['extent']) < 11.):
        marker(layer, e['xy'][0], e['xy'][1], 4.7 if hot else 2.7, palette[1])


def draw(canvas, kit, beam_index, exploded, selected, on_pick, node=None):
    """Replace the contents of a 760 × 410 WPF Canvas. All picks return a position."""
    from .beam_plot import _shape, _line, _dot as marker
    canvas.Children.Clear()
    if not kit:
        return
    entries = _layout(kit, beam_index, exploded, node)
    if not entries:
        _text(canvas, 'Нет деталей для выбранного узла', 380., 205., 15., _GREY, align=.5)
        return
    scope = 'Узел '+node if node else 'Балка Б%d' % (beam_index+1)
    title = 'Взрыв-схема' if exploded else 'Сборка'
    _text(canvas, title+'   ·   '+scope, 14., 18., 15., _INK, True, width=328.)
    matches = [e for e in entries if selected and e['p']['pos'] == selected
               and not e['p'].get('context')]
    if matches:
        caption = 'Поз. %s   ·   %s   ·   %d шт.' % (selected, matches[0]['p']['name'], len(matches))
        _text(canvas, caption, 745., 18., 13., '9C5009', True, 1., 400.)
    elif selected:
        _text(canvas, 'Поз. %s отсутствует на этом виде' % selected,
              745., 18., 13., _GREY, False, 1., 400.)
    else:
        _text(canvas, 'Щёлкните по детали или номеру позиции', 745., 18., 13.,
              _GREY, False, 1., 400.)
    _line(canvas, 14., 36., 746., 36., 'DBE6E0')
    if exploded:
        for e in entries:
            if e['xy'] != e['origin']:
                x, y = e['origin']
                u, v = e['xy']
                if e['p']['kind'] == 'saddle' and e['p'].get('pieces'):
                    # Attach the line to the hanger, not to the void of the clamp.
                    a, b = _screen(e, e['ends'][0]), _screen(e, e['ends'][1])
                    u, v = min(a, b, key=lambda t: t[1])
                    x, y = _add(e['origin'], _diff((u, v), e['xy']))
                _line(canvas, x, y, u, v, 'E7961D' if e['p']['pos'] == selected else '86A69D',
                      .9, True)
    # Highlight through the intervening solids to make hidden hardware visible.
    for e in sorted(entries, key=lambda v: v['p']['pos'] == selected):
        _paint(canvas, e, selected, on_pick)
    for e, side, h, x, y in _callouts(entries):
        p = e['p']
        hot = selected == p['pos']
        dark = 'A05A0D' if hot else '26654E' if not selected else '748880'
        tint = 'E09925' if hot else '8BA59B' if not selected else 'C1CECA'
        fill = 'FFBE45' if hot else 'F4F9F6'
        elbow = side+30. if side < 380. else side-30.
        _shape(canvas, [(side, h), (elbow, h), (x, y)], None, tint, 1.55 if hot else .85)
        canvas.Children[canvas.Children.Count-1].IsHitTestVisible = False
        marker(canvas, x, y, 3.2 if hot else 2.3, dark)
        _pick(canvas.Children[canvas.Children.Count-1], on_pick, p['pos'], _tip(p))
        marker(canvas, side, h, 14.5, dark)
        marker(canvas, side, h, 13., fill)
        _pick(canvas.Children[canvas.Children.Count-1], on_pick, p['pos'], _tip(p))
        label = _text(canvas, p['pos'], side, h, 12.5, _INK if hot else dark, True, .5, 25.)
        label.IsHitTestVisible = False
    _line(canvas, 14., 375., 746., 375., 'DBE6E0')
    total = sum(1 for e in entries if not e['p'].get('context'))
    _text(canvas, 'Деталей на схеме   %d' % total, 14., 392., 13., _INK, True)
    hint = 'Крепёж увеличен условно. Штриховые линии ведут к месту сборки.' if exploded else (
        'Балка показана фрагментом.' if any(e['p'].get('context') for e in entries)
        else 'Номера позиций соответствуют ведомости.')
    _text(canvas, hint, 745., 392., 12., _GREY, False, 1., 533.)
