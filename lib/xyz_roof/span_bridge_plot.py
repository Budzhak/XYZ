# -*- coding: utf-8 -*-
"""Plan of the two supported rails. All dimensions in mm, vertical actions in kgf."""
from __future__ import unicode_literals
from .beam_plot import _brush, _dot, _label, _line, _num, _shape
from .span_plot import _box, _tag

_INK, _GREY, _GRID = '1B3327', '52685F', 'D6E3DC'
_BEAM, _RAIL, _LOAD = '166498', '20724F', 'AC4A0C'
_WHITE = 'FFFFFF'
_SIDE = ('Л', 'Пр')
_UNIT = '1 кгс — сила, с которой груз массой 1 кг тянет вниз.'


def _kgf(v):
    return _num(v, 1)+' кгс'


def _pair(values, low, high, gap):
    """Make space for close labels. Keep leaders at the exact attachment points."""
    a, b = [max(low, min(high, v)) for v in values]
    if b-a >= gap:
        return a, b
    m = max(low+gap*.5, min(high-gap*.5, .5*(a+b)))
    return m-gap*.5, m+gap*.5


def _mounts(c, x0, x1, y0, y1, walls):
    for y in (y0, y1):
        if walls:
            tip = 'Крепление верхних балок к стенам. Проверьте узлы и анкеры.'
            _box(c, x0-19., y-4., x1-x0+38., 8., 'E9EFEB', '8AA295', tip=tip)
            for x in range(int(x0)-17, int(x1)+13, 12):
                _line(c, x, y+3., x+6., y-3., 'AFBFB5', tip=tip)
            for x in (x0, x1):
                _box(c, x-10., y-3., 20., 6., _BEAM, radius=1., tip=tip)
        else:
            tip = 'Узел верхнего подвеса к плите. Проверьте анкеры и тяги.'
            _line(c, x0-15., y, x1+15., y, _GRID, 1., True, tip)
            for x in (x0, x1):
                _dot(c, x, y, 7., _BEAM, tip)
                _dot(c, x, y, 3.2, _WHITE, tip)


def draw(canvas, data):
    """Read-only WPF drawing for a span_bridge.study result. No model access."""
    c = canvas
    c.Width, c.Height = 710., 335.
    c.Children.Clear()
    c.Background = _brush(_WHITE)
    if not data:
        _label(c, 'Выберите две балки и укажите места крепления.', 355., 166.,
               _GREY, 14., True, .5)
        return
    x0, x1, y0, y1 = 128., 582., 245., 78.
    rails = data['rails']
    span, width = float(data['span_mm']), float(data['width_mm'])
    names = ['Б%d' % (j+1) for j in data['indices']]
    seats = data['seats_mm']
    def sx(s):
        return x0+(x1-x0)*float(s)/span
    def sy(x):
        return y0-(y0-y1)*float(x)/width
    title = 'План   ·   '+('Между стенами' if data['walls'] else 'Подвесы к плите')
    _label(c, title, 9., 14., _INK, 13., True, tip='Вид сверху. По вертикали и горизонтали масштаб разный.')
    _tag(c, 701., 14., data['name'], data['name'], _GREY, 460., 12., anchor=1.)
    _line(c, 8., 28., 702., 28., _GRID)
    for k, x in enumerate((x0, x1)):
        tip = ('%s · верхняя балка длиной %s мм.\nОт выбранного элемента до установки связей %s, с ними %s.\n'
               'Второе значение учитывает вес продольных профилей. Другие нагрузки на этой балке сюда не входят.\n%s'
               % (names[k], _num(width, 1), _kgf(data['before_kg'][k]), _kgf(data['after_kg'][k]), _UNIT))
        _label(c, names[k]+'   ·   '+_kgf(data['after_kg'][k]), x, 47., _BEAM, 15., True, .5, tip)
        _line(c, x, y0, x, y1, _BEAM, 7., tip=tip)
    tip = 'Расстояние между осями верхних балок, вдоль связей. Ось S идёт слева направо.'
    _line(c, 216., 49., 494., 49., '9BAEA3', tip=tip)
    for x in (216., 494.):
        _line(c, x-3., 53., x+3., 45., _GREY, 1.4, tip=tip)
    _tag(c, 355., 48., '  '+_num(span, 1)+' мм  ', tip, _INK, 170., 13., _WHITE)
    cg = data['cg_mm']
    cg_x = sx(cg)
    cg_tip = ('Центр тяжести изделия по длине связей. От оси %s по S %s мм.\nСдвиг от середины %s мм.' %
              (names[0],_num(cg, 1),_num(data['shift_mm'], 1)))
    _shape(c, [(cg_x-5., 62.),(cg_x+5., 62.),(cg_x, 70.)], fill=_LOAD, tip=cg_tip)
    _label(c, 'Центр тяжести   ·   S '+_num(cg, 1)+' мм', cg_x+(11. if cg_x<355 else -11.), 66., _LOAD, 11., True,
           0. if cg_x<355 else 1., cg_tip)
    _line(c, cg_x, y1+5., cg_x, y0-6., 'E0AF84', 1., True, cg_tip)
    _mounts(c, x0, x1, y0, y1, data['walls'])
    load_x = [sx(s) for s in seats]
    tag_x = _pair(load_x, x0+67., x1-67., 122.)
    ys = [sy(r['x_mm']) for r in rails]
    # Keep labels clear of the wall and of each other even for narrow equipment.
    tracks = list(reversed(_pair(list(reversed(ys)), y1+27., y0-27., 64.))) if len(ys)==2 else [max(104., min(216., ys[0]))]
    # At a wall move both labels into open space with independent leaders.
    vertical = [-15. if y>215. else 15. for y in ys]
    if len(rails)==2:
        vertical = [15.,-15.]
        if ys[0]>219. and ys[1]<102.:
            vertical = [-16.,16.]
        elif ys[0]>219.:
            vertical = [-16.,-16.]
        elif ys[1]<102.:
            vertical = [16.,16.]
    load_y = [max(y1+16., min(y0-16., y+dy)) for y,dy in zip(ys,vertical)]
    if len(rails)==2:
        if ys[0]>219. and ys[0]-ys[1]<34.:
            load_y = [ys[1]-16., ys[1]-36.]
        elif ys[1]<102. and ys[0]-ys[1]<34.:
            load_y = [ys[0]+36., ys[0]+16.]
        else:
            load_y = list(reversed(_pair(list(reversed(load_y)), y1+16., y0-16., 40.)))
    for j, r in enumerate(rails):
        side = _SIDE[j]
        y, ty = ys[j], tracks[j]
        tip = ('%s · %s\nX = %s мм от начала верхней балки.\nСобственная масса профиля %s кг.' %
               (side, data['profile'], _num(r['x_mm'], 1), _num(r['self_kg'], 2)))
        _line(c, x0, y, x1, y, _RAIL, 5., tip=tip)
        ly = load_y[j]
        for k, x in enumerate((x0, x1)):
            v = r['reactions_kg'][k]
            desc = '%s → %s · %s\nУсилие в подвесе с учётом веса профиля.\n%s' % (side, names[k], _kgf(v), _UNIT)
            direction = -1 if k==0 else 1
            _shape(c, [(x, y), (x+direction*15., ty), (x+direction*24., ty)], stroke=_RAIL, tip=desc)
            _dot(c, x, y, 6., _RAIL, desc)
            _tag(c, x+direction*28., ty, _kgf(v), desc, _RAIL, 95., 13., anchor=1.-k)
            _tag(c, x+direction*28., ty-17., side+'  ·  '+_num(r['x_mm'], 1)+' мм',
                 tip, _GREY, 97., 11., anchor=1.-k)
            f = r['points_kg'][k]
            load = ('%s · точка %d\nОт оси %s по продольному профилю %s мм.\nНагрузка от оборудования %s.\n%s' %
                    (side, k+1, names[0], _num(seats[k], 1), _kgf(f), _UNIT))
            # Equipment forces are distinct from the reactions at the rail ends.
            _line(c, tag_x[k], ly, load_x[k], y, _LOAD, tip=load)
            _dot(c, load_x[k], y, 3.2 if abs(load_x[k]-x)<5. else 4.7, _LOAD, load)
            _tag(c, tag_x[k], ly, _kgf(f), load, _LOAD, 112., 13., _WHITE)
    _label(c, 'До установки связей', 10., 269., _GREY, 12., tip='Эти силы приходились непосредственно на балки от выбранного элемента.')
    for j, x in enumerate((239., 390.)):
        _label(c, names[j]+'  ·  '+_kgf(data['before_kg'][j]), x, 269., _GREY, 12., True, .5,
               'До смещения осей верхних балок. '+_UNIT)
    _label(c, 'Масса связей  +'+_num(data['added_kg'], 2)+' кг', 700., 269., _INK, 12., True, 1.,
           'Вес продольных профилей учтён в нагрузках на подвесы.')
    _line(c, 8., 284., 702., 284., _GRID)
    _line(c, 11., 300., 32., 300., _BEAM, 5., tip='Поперечная верхняя балка.')
    _label(c, 'Балка', 41., 300., _INK, 12.)
    _line(c, 114., 300., 137., 300., _RAIL, 4., tip='Продольный профиль под балками.')
    _label(c, 'Продольная связь', 146., 300., _INK, 12.)
    _dot(c, 303., 300., 5., _LOAD, 'Точка, где подвешен выбранный элемент.')
    _label(c, 'От оборудования', 315., 300., _INK, 12.)
    _dot(c, 483., 300., 6., _RAIL, 'Нагрузка, передаваемая подвесом на верхнюю балку.')
    _label(c, 'На подвес к балке', 495., 300., _INK, 12.)
    how = ('Л и Пр — левая и правая связи.' if len(rails)==2 else 'Л — продольная связь.')
    _label(c, how+' X от нижнего конца балки. S от оси '+names[0]+'. Силы только от выбранного элемента со связями.',
           10., 322., _GREY, 12., tip='Все силы направлены вниз. '+_UNIT)
