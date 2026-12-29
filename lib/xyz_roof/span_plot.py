# -*- coding: utf-8 -*-
"""Lightweight WPF views of a proposed group of beams. Local s, x, z in mm."""
from __future__ import unicode_literals
import math

from System.Windows import Size, TextTrimming
from System.Windows.Controls import Canvas
from System.Windows.Input import Cursors
from System.Windows.Media import Brushes
from System.Windows.Shapes import Rectangle
from .beam_plot import _add, _brush, _dot, _label, _line, _num, _shape

_INK, _GREY, _GRID = '1B3327', '52685F', 'D6E3DC'
_ACTIVE, _ROD, _WALL = '166498', '227350', '82968B'
_AMBER, _PALE, _PAPER = '9F5012', 'FFF2DD', 'FFFFFF'
_STEEL, _RIM = '506674', '88A1AD'


def _box(c, x, y, w, h, color, stroke=None, radius=0., tip=None):
    item = Rectangle()
    item.Width, item.Height = max(.7, w), max(.7, h)
    item.RadiusX = item.RadiusY = radius
    item.Fill = _brush(color)
    if stroke:
        item.Stroke = _brush(stroke)
    _add(c, item, x, y, tip)
    return item


def _tag(c, x, y, text, tip, color=_INK, width=92., size=12., bg=None,
         anchor=.5, fallback=None):
    """Fixed size in drawing units. Never let a long system label leak out."""
    _label(c, text, x, y, color, size, True, .5, tip)
    label = c.Children[c.Children.Count-1]
    if fallback and label.DesiredSize.Width > width:
        label.Text = fallback
    label.TextTrimming = TextTrimming.CharacterEllipsis
    if bg:
        label.Background = _brush(bg)
    label.MaxWidth = width
    label.Measure(Size(width, 32.))
    Canvas.SetLeft(label, max(2., min(x-label.DesiredSize.Width*anchor,
                                    718.-label.DesiredSize.Width)))


def _clickable(item, index, callback):
    if callback is None:
        return

    def choose(sender, event):
        event.Handled = True
        callback(index)

    item.Cursor = Cursors.Hand
    item.MouseLeftButtonDown += choose


def _mass(kg):
    return 'масса неизвестна' if kg is None else _num(kg, 2)+' кг'


def _itemtip(item, number):
    lines = ['№%d  ·  %s' % (number, item.get('name') or item['id'])]
    if item.get('system'):
        lines.append('Система  '+item['system'])
    lines.extend(['ID %s  ·  %s' % (item['id'], _mass(item.get('kg'))),
                  'X  %s … %s мм' % (_num(item['x0'], 1), _num(item['x1'], 1)),
                  'Z  %s … %s мм' % (_num(item['z0'], 1), _num(item['z1'], 1))])
    lines.append('X — края элемента вдоль балки. Z — низ и верх в модели.')
    return '\n'.join(lines)


def _pointtip(point, by_id):
    unit = by_id.get(point['id'])
    name = '№%d  ·  %s' % (unit[0], unit[1].get('name') or point['id']) if unit else '%s' % point['id']
    return '%s\nПодвес в %s мм от левой опоры  ·  %s' % (name, _num(point['x'], 1), _mass(point.get('kg')))


def _info(b, i, by_id):
    rows = ['Балка Б%d  ·  S = %s мм  ·  Z = %s мм' %
            (i+1, _num(b['s'], 1), _num(b['z'], 1))]
    rows.append('S — вдоль трассы, Z — высота оси балки.')
    rows.extend(_pointtip(p, by_id) for p in b['points'][:8])
    if len(b['points']) > 8:
        rows.append('Ещё подвесов  %d' % (len(b['points'])-8))
    return '\n'.join(rows)


_X_HINT = 'X идёт вдоль балки от левой опоры к правой на разрезе.\nНа плане та же ось направлена снизу вверх.'
_S_HINT = 'S — положение балки вдоль выбранного участка в координатах модели.\nРасстояние между балками равно разнице их отметок S.'
_Z_HINT = 'Z — высота оси балки в координатах модели, в миллиметрах.'
_NO_HINT = 'Номер элемента в списке на вкладке «Масса».'


def _caption(c, plan, beam, index, section, unknown):
    label = ('Разрез' if section else 'План') + ('  ·  Б%d' % (index+1) if beam else '')
    if beam:
        label += '    Z = %s мм' % _num(beam['z'], 1)
    _label(c, label, 9., 12., _INK, 13., True,tip='Б — номер выбранной балки.\n'+_Z_HINT)
    _label(c, 'Пролёт  %s мм' % _num(plan['span'], 1), 356., 12., _INK, 13., True, .5,
           'Пролёт — расстояние между опорами выбранной балки.\n%s мм = %s м.'%(
               _num(plan['span'],1),_num(plan['span']/1000.,4)))
    title = 'Масса не задана  ·  %d' % unknown if unknown else (
        'Между стенами' if plan['walls'] else 'Подвес к перекрытию')
    _label(c, title, 711., 12., _AMBER if unknown else _GREY, 12.5, bool(unknown), 1.,
           'Столько элементов осталось без массы. Уточните их на вкладке «Масса».' if unknown else
           'Концы балки опираются на две стены.' if plan['walls'] else 'Концы балки подвешены к плите.')
    _line(c, 9., 26., 711., 26., _GRID)


def _legend(c, section, unknown, warning):
    y = 291.
    _line(c, 9., 276., 711., 276., _GRID)
    _line(c, 10., y, 34., y, _ACTIVE, 4.)
    _label(c, 'Балка' if section else 'Выбрана', 41., y, _INK, 12.,tip='Синяя линия — балка, для которой показаны усилия.')
    _dot(c, 127., y, 4.8, _ROD)
    _label(c, 'Подвес', 138., y, _INK, 12.,tip='Точка, где подвес нагружает балку.')
    _box(c, 206., y-6., 24., 12., 'E7F2EB', _ROD, 1.)
    _label(c, '№', 218., y, _INK, 11., True, .5,_NO_HINT)
    _label(c, 'Элемент', 237., y, _INK, 12.,tip=_NO_HINT)
    if unknown:
        _box(c, 313., y-6., 14., 12., _PALE, _AMBER, 1.)
        _label(c, 'Масса неизвестна', 334., y, _AMBER, 12.,tip='Проверьте массу этого элемента. Общая нагрузка известна только частично.')
    hint = warning or ('X от начала балки, мм' if section else 'Выбор по балке или номеру')
    _label(c, hint, 711., y, _AMBER if warning else _GREY, 12., bool(warning), 1.,warning or (_X_HINT if section else 'Щёлкните по номеру или линии балки для просмотра её нагрузки.'))


def _part(c, row, coords, section, labels, project=None):
    number, item = row
    a, b, d, e = coords
    a, d = sorted((a, d))
    b, e = sorted((b, e))
    w, h = d-a, e-b
    tip = _itemtip(item, number)
    equipment = item['kind'] in ('equipment', 'accessory')
    known = item.get('kg') is not None
    edge = (_ROD if equipment else _RIM) if known else _AMBER
    fill = ('E7F2EB' if equipment else 'F0F5F7') if known else _PALE
    cx, cy = .5*(a+d), .5*(b+e)
    if section and (item['kind'] == 'pipe' or item.get('single')):
        _dot(c, cx, cy, max(1.7, min(w, h)*.5), edge, tip)
        if min(w, h) > 5.:
            _dot(c, cx, cy, min(w, h)*.5-1.6, fill, tip)
    else:
        _box(c, a, b, w, h, fill, edge, min(2., w*.1, h*.1), tip)
        if equipment and w > 48. and h > 25.:
            for x in (a+5., d-5.):
                _line(c, x, b+3., x, e-3., edge, .8, tip=tip)
        elif not section:
            ports = [project(*p[:2]) for p in (item.get('ports2d') or ())]
            ports = [(max(a, min(d, x)), max(b, min(e, y))) for x, y in ports]
            if len(ports) == 2:
                _line(c, ports[0][0], ports[0][1], ports[1][0], ports[1][1],
                      edge, 1., True, tip)
            elif ports:
                for x, y in ports:
                    _line(c, cx, cy, x, y, edge, 1., True, tip)
    if w >= 30. and h >= 16.:
        labels.append((number, item, cx, cy, w, h, tip, fill))


def _names(c, labels, avoid):
    taken = []
    for number, item, x, y, w, h, tip, fill in labels:
        # Keep the actual beam and rod lines free. Only put a number in
        # a sufficiently large unoccupied stretch of the element.
        aa, bb = x-.5*w, x+.5*w
        limits = [aa]+sorted([u for u in avoid if aa < u < bb])+[bb]
        lo, hi = max(zip(limits, limits[1:]), key=lambda k:k[1]-k[0])
        if hi-lo < 30.:
            continue
        x = .5*(lo+hi)
        space = hi-lo-4.
        title = '№%d' % number
        if number > 9 and space < 31.:
            continue
        if item.get('system') and space > 93. and h > 25.:
            title += '  ·  '+item['system']
        if any(abs(y-v) < 17. and x-space*.5 < u2 and x+space*.5 > u1
               for u1, u2, v in taken):
            continue
        taken.append((x-space*.5, x+space*.5, y))
        _tag(c, x, y, title, tip, _INK, min(space, 235.), 12., fill,
             fallback='№%d' % number)


_KINDS = dict(duct='Воздуховод', fit='Фасонная деталь', equipment='Оборудование',
              accessory='Арматура', pipe='Труба', flex='Гибкая вставка')


def _attached(c, beam, by_id, free):
    """Short key for the selected beam, only if there is actual space."""
    if not beam or free < 154.:
        return
    rows = []
    seen = set()
    for p in sorted(beam['points'], key=lambda p:p['x']):
        uid = p['id']
        if uid not in seen and uid in by_id:
            rows.append(by_id[uid])
            seen.add(uid)
    if not rows:
        return
    x, width = 728.-free, min(free-17., 192.)
    _label(c, 'На балке  ·  %d' % len(rows), x, 78., _INK, 12.5, True,
           tip='Количество разных элементов, вес которых передаётся на эту балку.')
    _line(c, x, 91., x+width, 91., _GRID)
    for i, (n, item) in enumerate(rows[:4]):
        y = 106.+40.*i
        tip = _itemtip(item, n)
        title = item.get('model') or item.get('name') or _KINDS.get(item['kind'], 'Элемент')
        color = _AMBER if item.get('kg') is None else _INK
        _tag(c, x, y, '№%d  %s' % (n, title), tip, color, width, 12., anchor=0.)
        sub = item.get('system') or _KINDS.get(item['kind'], 'Элемент')
        _tag(c, x, y+16., sub, tip, _GREY, width, 11., anchor=0.)
    if len(rows) > 4:
        _label(c, 'Ещё %d' % (len(rows)-4), x, 261., _GREY, 11.5,
               tip='Другие элементы на этой балке\n'+'\n'.join('№%d  ·  %s'%(n,p.get('name') or p['id']) for n,p in rows[4:12]))


def _levels(c, cut, attached, x, sz):
    """Mark actual top elevations in the unused margin of the section."""
    if x < 128.:
        return
    tops = sorted(set(p['z1'] for n, p in cut if p['id'] in attached), reverse=True)
    if not tops:
        return
    x0 = max(8., x-157.)
    _label(c, 'Верх, мм', x0, 45., _GREY, 12., True,tip='Высота верхней грани элемента в координатах модели.')
    slots = []
    for z in tops:
        y = sz(z)
        if slots and y-slots[-1][0] < 2.:
            slots[-1][1].append(z)
        else:
            slots.append((y, [z]))
    if len(slots) > 11:
        levels = [v for _, values in slots[10:] for v in values]
        slots = slots[:10]+[(slots[10][0], levels)]
    last = 46.
    for i, (y, levels) in enumerate(slots):
        tip = 'Высота верхней грани элемента в модели, мм\n'+'\n'.join(_num(z, 1) for z in levels)
        text = _num(levels[0], 1)
        if len(levels) > 1:
            text = 'ещё %d отм.' % len(levels)
        last = min(247.-17.*(len(slots)-i-1), max(last+17., y))
        _tag(c, x0, last, text, tip, _GREY, x-x0-47., 11.5, anchor=0.)
        _shape(c, [(x0+min(83., x-x0-44.), last), (x-42., last),
                   (x-23., y), (x-2., y)], stroke=_WALL)
        _line(c, x-17., y+3., x-11., y-3., _WALL, 1.4)


def _wall(c, a, b, d, e):
    _box(c, a, b, d-a, e-b, 'E8EFEB', _WALL)


def _packed(values, lo, hi):
    """Move only markers. Leader ends and actual station marks stay put."""
    step = 37.
    skip = max(1, int((len(values)-1)*step/(hi-lo))+1)
    shown = values[::skip]
    result = []
    for n, (pos, i) in enumerate(shown):
        low = result[-1][2]+step if result else lo
        result.append((i, pos, max(low, min(pos, hi-step*(len(shown)-n-1)))))
    return result


def _plan(c, plan, index, by_id, pick):
    beams, items, span = plan['beams'], plan['items'], plan['span']
    ss = [b['s'] for b in beams]+[p[v] for p in items for v in ('s0', 's1')]
    xx = [0., span]+[p[v] for p in items for v in ('x0', 'x1')]
    lo, hi = min(ss or [0.]), max(ss or [0.])
    # Draw an undistorted plan even for long, narrow runs.
    scale = min(633./max(hi-lo, 1.), 174./(max(xx)-min(xx)))
    sx = lambda s: 365.+(s-(lo+hi)*.5)*scale
    center = (min(xx)+max(xx))*.5
    sy = lambda x: 160.-(x-center)*scale
    a, d = min(291., sx(lo)-15.), max(439., sx(hi)+15.)
    top, bottom = sy(span), sy(0.)
    if plan['walls']:
        _wall(c, a, top-7., d, top)
        _wall(c, a, bottom, d, bottom+7.)
    else:
        for y in (top, bottom):
            _line(c, a, y, d, y, _GRID, 1., True)
    _label(c, 'X', 15., 132., _GREY, 12., True, .5,_X_HINT)
    _shape(c, [(11., 153.), (15., 146.), (19., 153.)], stroke=_GREY, width=1.5)
    _shape(c, [(15., 146.), (15., 173.), (40., 173.)], stroke=_GREY, width=1.5)
    _shape(c, [(34., 169.), (40., 173.), (34., 177.)], stroke=_GREY, width=1.5)
    _label(c, 'S', 37., 188., _GREY, 12., True, .5,_S_HINT)
    labels = []
    for no, p in sorted(by_id.values(), key=lambda row:row[1]['kind'] == 'equipment'):
        _part(c, (no, p), (sx(p['s0']), sy(p['x0']), sx(p['s1']), sy(p['x1'])),
              False, labels, lambda s, x:(sx(s), sy(x)))
    marks = sorted((sx(b['s']), i) for i, b in enumerate(beams))
    _names(c, reversed(labels), [x for x, i in marks])
    for i, beam in sorted(enumerate(beams), key=lambda row:row[0] == index):
        x = sx(beam['s'])
        color = _ACTIVE if i == index else _STEEL
        _line(c, x, top, x, bottom, color, 4. if i == index else 2.)
        for y in (top, bottom):
            if plan['walls']:
                _line(c, x-6., y, x+6., y, color, 2.5)
            else:
                _dot(c, x, y, 4., color)
        for point in beam['points']:
            _dot(c, x, sy(point['x']), 5., 'BA361B' if point.get('collision') else _ROD if point.get('kg') is not None else _AMBER,
                 _pointtip(point, by_id))
    # Nearest-beam hit strips are large enough for mouse selection, without
    # stealing tooltips from the entire drawing or capturing unrelated clicks.
    for n, (x, i) in enumerate(marks):
        low = max(x-9., .5*(x+marks[n-1][0]) if n else x-9.)
        high = min(x+9., .5*(x+marks[n+1][0]) if n+1 < len(marks) else x+9.)
        if high-low > .2:
            hit = _box(c, low, top-3., high-low, bottom-top+6., _PAPER,
                       tip=_info(beams[i], i, by_id))
            hit.Fill = Brushes.Transparent
            _clickable(hit, i, pick)
    slots = _packed(marks, 48., 686.)
    if beams and not any(i == index for i, x, center in slots):
        chosen = sx(beams[index]['s'])
        n = min(range(len(slots)), key=lambda j: abs(slots[j][2]-chosen))
        slots[n] = (index, chosen, slots[n][2])
    for i, x, center in slots:
        chosen = i == index
        outline, bg = (_ACTIVE, _ACTIVE) if chosen else (_RIM, 'F2F6F9')
        tip = _info(beams[i], i, by_id)+'\nНажмите, чтобы посмотреть усилия на этой балке.'
        _line(c, x, top-4., center, 54., outline, 1., tip=tip)
        button = _box(c, center-17., 32., 34., 22., bg, outline, 4., tip)
        _clickable(button, i, pick)
        _label(c, 'Б%d' % (i+1), center, 42.5, _PAPER if chosen else _INK,
               12.5, True, .5, tip)
        _clickable(c.Children[c.Children.Count-1], i, pick)
    if beams:
        _label(c, 'S = %s мм' % _num(beams[index]['s'], 1),
               sx(beams[index]['s']), 264., _ACTIVE, 12., True, .5,_S_HINT)
        _attached(c, beams[index], by_id, 720.-max(d, sx(beams[index]['s'])+50.))
    return ''


def _supports(c,plan,index,left,right,y,top):
    from . import span_readout as view
    assessment=plan.get('kit',{}).get('assessment',{})
    row=next((r for r in assessment.get('rows',[]) if r['index']==index),None)
    if not row:
        return
    anchors=row.get('supports',[])
    for q in anchors:
        side=q['side']
        x=right if side else left
        is_wall=q['key']=='wall'
        level=y if is_wall else top
        other=any(t['side']==side and q['key']!=t['key'] for t in anchors)
        if other and abs(y-top)<42.:
            level=max(47.,min(205.,(y+top)*.5-21.))+(42. if is_wall else 0.)
        x0=x+(22. if side else -22.)
        bg='FDF1DF' if q['pull']>1.e-10 else 'E8F2F9'
        ink='944C11' if q['pull']>1.e-10 else '145982'
        tip=view.marker(q)+'   ·   '+view.name(q)+'\nСейчас  '+view.direct(q)
        if q['key']!='slab':
            tip+='   ·   '+view.vert(q)
        tip+='\nПредел на вырыв — '+view.pull_text(q,assessment)
        tip+='\nАнкеров в узле — %d. Показано усилие на узел целиком.'%q['count']
        tip+='\n1 кгс примерно соответствует весу груза в 1 кг.'
        _line(c,x,y if is_wall else top,x0,level,ink,1.3,tip=tip)
        # Keep the direction tags in the clear margins of the section.
        tx=max(36.,min(684.,x0+(25. if side else -25.)))
        _box(c,tx-32.,level-15.,64.,30.,bg,ink,5.,tip)
        direction=view.horizontal(q)
        if q['key']!='slab' and abs(q['down'])>1.e-10:
            direction+='↓' if q['down']>0 else '↑'
        _label(c,view.marker(q)+' '+direction,tx,level,ink,15.,True,.5,tip)


def _section(c, plan, index, by_id):
    b = plan['beams'][index]
    span, z = plan['span'], b['z']
    attached = set(p.get('seat',p['id']) for p in b['points'])
    cut = [(n, v) for n, v in by_id.values() if v['id'] in attached
           or min(v['s0'], v['s1']) <= b['s'] <= max(v['s0'], v['s1'])]
    parts = [v for v in plan.get('kit',{}).get('parts',[]) if v['beam']==index and v.get('sources')]
    low_points = dict((v['a'][1],v['a'][2]) for v in parts if v['kind']=='rod')
    cross = [v for v in parts if v['kind'] in ('profile','plate') and
             v['name'].startswith(('Планка оборудования','Траверса'))]
    for band in (v for v in parts if v['kind']=='saddle'):
        # Section through the actual sloping clamp instead of the full duct envelope.
        radius = .5*math.sqrt(sum((a-bb)**2 for a,bb in zip(band['a'],band['b'])))
        centre = (band['a'][2]+band['b'][2])*.5
        cut = [(n,dict(it,z0=centre-radius,z1=centre+radius))
               if it.get('single') and it['id'] in band['sources'] else (n,it) for n,it in cut]
        low_points[band['a'][1]] = centre+radius
    xx = [0., span]+[p[v] for _, p in cut for v in ('x0', 'x1')]
    xx.extend(p['x'] for p in b['points'])
    tie = plan['walls'] and (b.get('left') or b.get('right'))
    tie_z = z + (plan.get('depth',0.)*.5 if tie and plan.get('catalog_tie') else 0.)
    cap = tie_z + (b.get('rise', 0.) if tie else 0.)
    zz = [z, cap]+[p[v] for _, p in cut for v in ('z0', 'z1')]
    zz.extend(low_points.values())
    slab = plan.get('slab')
    if slab is not None and (not plan['walls'] or slab<=cap+plan.get('depth',0.)):
        zz.append(slab)
    else:
        slab = None
    scale = min(516./(max(xx)-min(xx)), 174./max(max(zz)-min(zz), 1.))
    ox = 352.-.5*(min(xx)+max(xx))*scale
    base = 62.+max(zz)*scale
    sx = lambda x: ox+x*scale
    sz = lambda z0: base-z0*scale
    left, right, y = sx(0.), sx(span), sz(z)
    y0, y1 = 36., min(245., max(y+45., sz(min(zz))+9.))
    if plan['walls']:
        for a in (left-10., right):
            _wall(c, a, y0, a+10., y1)
            for i in range(0, int(y1-y0)-10, 10):
                _line(c, a, y0+i+10., a+10., y0+i, 'B3C5BA')
        if tie:
            for which, direction, x in [('left', 1., left), ('right', -1., right)]:
                if b.get(which):
                    u = x+direction*b['reach']*scale
                    tip = 'Тяга  ·  вылет %s мм  ·  подъём %s мм' % (
                        _num(b['reach'], 1), _num(b['rise'], 1))
                    tip+='\nВылет измеряется вдоль балки, подъём — от балки вверх по стене.'
                    pin = x+direction*b.get('pin_offset',0.)*scale
                    _line(c, pin, sz(cap), u, sz(tie_z), _ROD, 2.8, tip=tip)
                    _dot(c, pin, sz(cap), 4., _ROD, tip)
    if slab is not None:
        level = sz(slab)
        clash = slab<=max(cap,z+plan.get('depth',0.)*.5)
        _box(c,left-18.,level-7.,right-left+36.,7.,'FBE0DB' if clash else 'E8EFEB',
             'BA361B' if clash else _WALL,tip='Низ плиты · %s мм'%_num(slab,1))
    elif not plan['walls']:
        level = y0+7.
        _wall(c, left-18., y0, right+18., level)
    if not plan['walls'] and level < y:
        for x in (left, right):
            _line(c, x, level, x, y, _STEEL, 2., True,
                  'Условный верхний подвес. Отметку перекрытия нужно проверить.')
    _line(c, left, y, right, y, _ACTIVE, 6., tip=_info(b, index, by_id))
    for x in (left, right):
        _dot(c, x, y, 4.5, _ACTIVE, 'Точка опирания выбранной балки.')
    rods, labels, conflict = [], [], False
    for p in b['points']:
        found = by_id.get(p['id'])
        x, known = sx(p['x']), p.get('kg') is not None
        tip = _pointtip(p, by_id)
        color = 'BA361B' if p.get('collision') else _ROD if known else _AMBER
        end = sz(low_points.get(p['x'], p.get('z',found[1]['z1']))) if found else y
        rods.append((x, end, color, tip))
        if end > y:
            _line(c, x, y, x, end, color, 1.9, not known, tip)
        elif found:
            conflict = True
    for no, p in sorted(cut, key=lambda row:row[1]['id'] in attached):
        _part(c, (no, p), (sx(p['x0']), sz(p['z1']), sx(p['x1']), sz(p['z0'])), True, labels)
    for part in cross:
        u, v = part['a'],part['b']
        _line(c,sx(u[1]),sz(u[2]),sx(v[1]),sz(v[2]),_ROD,3.,
              tip=part['name']+' · поз. '+part['pos'])
    _names(c, reversed(labels), [])
    for x, end, color, tip in rods:
        if color=='BA361B':
            _line(c,x,y,x,end,color,2.4,True,tip)
        _dot(c, x, y, 4.2, color, tip)
        if end > y:
            _line(c, x-4.5, end, x+4.5, end, color, 2.4, tip=tip)
    for x, value in ((left, '0'), (right, _num(span, 1))):
        _line(c, x, 246., x, 253., _GREY)
        _label(c, value, x, 263., _GREY, 12., True,
               .5 if right-left > 96. else (1. if x == left else 0.),
               'От левой опоры отсчитываем положение подвесов в миллиметрах.' if x==left else
               'Правая опора в %s мм от левой. Это полный пролёт балки.'%_num(span,1))
    _line(c, left, 249., right, 249., _RIM)
    _levels(c, cut, attached, min(left-86., sx(min(xx))), sz)
    _attached(c, b, by_id, 720.-max(right+86., sx(max(xx))))
    _supports(c,plan,index,left,right,y,sz(cap) if plan['walls'] else level)
    if right-left > 240.:
        _label(c, 'Подвесов  %d' % len(set((v['x'],v.get('seat',v['id'])) for v in b['points'])), (left+right)*.5, 263.,
               _ACTIVE, 12., True, .5,
               'Количество точек, через которые подвешенные элементы передают нагрузку на эту балку.')
    if any(v.get('collision') for v in b['points']):
        return 'Подвес пересекает оборудование'
    if slab is not None and clash:
        return 'Конфликт с перекрытием'
    if conflict:
        return 'Проверьте высоту балки'
    if not plan['walls']:
        return 'Верхний подвес условный'
    return ''


def draw(canvas, plan, index, mode, on_pick):
    """Render a 720 × 305 Canvas. Beam indices in callbacks are zero based."""
    canvas.Children.Clear()
    if not plan or not plan.get('span') or plan['span'] < 0:
        return
    beams, items = plan['beams'], plan['items']
    section = mode == 'section'
    if not beams and (not items or section):
        _label(canvas, 'Нет данных для построения схемы', 360., 152., _GREY, 14., align=.5)
        return
    if index is None or index < 0 or index >= len(beams):
        index = 0
    by_id = dict((item['id'], (i+1, item)) for i, item in enumerate(items))
    unknown = set(p['id'] for p in items if p.get('kg') is None)
    unknown.update(p['id'] for b in beams for p in b['points'] if p.get('kg') is None)
    _caption(canvas, plan, beams[index] if beams else None, index, section, len(unknown))
    if section:
        warning = _section(canvas, plan, index, by_id)
    else:
        warning = _plan(canvas, plan, index, by_id, on_pick)
    _legend(canvas, section, bool(unknown), warning)
