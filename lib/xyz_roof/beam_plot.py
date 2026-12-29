# -*- coding: utf-8 -*-
"""Схема и эпюры одной балки. Размер Canvas в Viewbox — 720 × 435."""
from __future__ import unicode_literals

from System.Windows import FontWeights, Point, Size, TextWrapping
from System.Windows.Controls import Canvas, TextBlock
from System.Windows.Media import (Color, DoubleCollection, FontFamily,
                                  PenLineJoin, SolidColorBrush)
from System.Windows.Shapes import Ellipse, Line, Polygon, Polyline
from . import beam
from .span_readout import kgf


_X0, _X1, _Y = 155., 683., 82.
_INK, _SUB, _GRID = '1B3327', '53685A', 'D5E0D9'
_STEEL, _TIE, _LOAD = '415862', '24704D', 'A94811'
_ROWS = (('q_kn', 'Q', 'Поперечная сила', 'кН', '246395', 'E3F0FB'),
         ('m_knm', 'M', 'Момент', 'кН·м', '1D7357', 'DDF2E8'),
         ('n_kn', 'N', 'Осевая сила', 'кН', '775296', 'EFE7F7'),
         ('deflection_mm', 'f', 'Прогиб', 'мм', 'A25417', 'FBEAD9'))
_BRUSHES = {}


def _brush(rgb):
    if rgb not in _BRUSHES:
        b = SolidColorBrush(Color.FromRgb(int(rgb[:2], 16), int(rgb[2:4], 16),
                                         int(rgb[4:], 16)))
        b.Freeze()
        _BRUSHES[rgb] = b
    return _BRUSHES[rgb]


def _num(value, decimals=3):
    if not value:
        return '0'
    if abs(value) < 10. ** -decimals or abs(value) >= 1.e5:
        return ('%.2g' % value).replace('.', ',')
    return (('%.*f' % (decimals, value)).rstrip('0').rstrip('.')).replace('.', ',')


def _add(c, item, x=0., y=0., tip=None):
    Canvas.SetLeft(item, float(x))
    Canvas.SetTop(item, float(y))
    if tip:
        item.ToolTip = tip
    c.Children.Add(item)


def _line(c, x, y, x1, y1, color, width=1., dashed=False, tip=None):
    item = Line()
    item.X1, item.Y1, item.X2, item.Y2 = x, y, x1, y1
    item.Stroke, item.StrokeThickness = _brush(color), width
    if dashed:
        item.StrokeDashArray = DoubleCollection()
        item.StrokeDashArray.Add(4.)
        item.StrokeDashArray.Add(4.)
    _add(c, item, tip=tip)


def _shape(c, pts, fill=None, stroke=None, width=1., tip=None):
    obj = Polygon() if fill else Polyline()
    for x, y in pts:
        obj.Points.Add(Point(x, y))
    if fill:
        obj.Fill = _brush(fill)
    if stroke:
        obj.Stroke = _brush(stroke)
        obj.StrokeThickness = width
        obj.StrokeLineJoin = PenLineJoin.Round
    _add(c, obj, tip=tip)


def _dot(c, x, y, r, color, tip=None):
    item = Ellipse()
    item.Width = item.Height = 2. * r
    item.Fill, item.Stroke = _brush(color), _brush('FFFFFF')
    item.StrokeThickness = 1.
    _add(c, item, x-r, y-r, tip)


def _label(c, text, x, y, color=_INK, size=12., bold=False, align=0., tip=None):
    item = TextBlock()
    item.Text = text
    item.TextWrapping = TextWrapping.NoWrap
    item.FontFamily = FontFamily('Segoe UI')
    item.FontSize = size
    if bold:
        item.FontWeight = FontWeights.SemiBold
    item.Foreground = _brush(color)
    item.Measure(Size(1000., 80.))
    w, h = item.DesiredSize.Width, item.DesiredSize.Height
    _add(c, item, max(3., min(x-w*align, 717.-w)), y-h*.5, tip)


_HOW = {
    'q_kn':'Q показывает, с какой силой соседние части балки сдвигаются поперёк.\nВ месте приложения силы график меняется скачком.',
    'm_knm':'M показывает, насколько сильно нагрузка изгибает балку.\nЧем дальше груз от опоры, тем больше его плечо относительно неё.',
    'n_kn':'N показывает, как две части балки тянут или сжимают друг друга вдоль оси.\nПлюс означает растяжение, минус — сжатие.',
    'deflection_mm':'f показывает, насколько балка отклонилась от исходного положения.\nПлюс означает вниз, минус — вверх. Высота линии на экране условна.'}


def _force(kn):
    return '%s кН  ≈  %s кгс' % (_num(abs(kn), 4), kgf(kn))


def _value(key, value, unit):
    if abs(value) < 1.e-10:
        return '0 '+unit
    if key=='deflection_mm':
        return '%s мм %s'%(_num(abs(value),4), 'вниз' if value>0 else 'вверх')
    if key=='m_knm':
        return '%s кН·м  ≈  %s кгс·м\nПример по величине — сила %s кгс на плече 1 м.'%(
            _num(value,4), ('−' if value<0 else '')+kgf(value), kgf(value))
    if key=='n_kn':
        return ('Растяжение  ' if value>0 else 'Сжатие  ')+_force(value)
    return ('−' if value<0 else '+')+_num(abs(value),4)+' кН  ·  по величине ≈ '+kgf(value)+' кгс'


def _probe(c, result, y, key, symbol, unit, marks):
    """Sample the analytical solution under the cursor. Keep both sides of jumps."""
    from System.Windows.Controls import ToolTip, ToolTipService
    from System.Windows.Media import Brushes
    from System.Windows.Shapes import Rectangle
    area=Rectangle()
    area.Width, area.Height=_X1-_X0,62.
    area.Fill=Brushes.Transparent
    tip=ToolTip()
    tip.Content=_HOW[key]
    ToolTipService.SetInitialShowDelay(area,130)
    ToolTipService.SetShowDuration(area,50000)
    span=result['span_mm']
    def inspect(sender,event):
        x=max(0.,min(span,(event.GetPosition(c).X-_X0)*span/(_X1-_X0)))
        nearest=min(marks,key=lambda p:abs(p-x))
        if abs(x-nearest)<=3.*span/(_X1-_X0):
            x=nearest
        left=beam.at(result,x,'left')[key]
        right=beam.at(result,x,'right')[key]
        detail=_value(key,right,unit)
        if abs(left-right)>1.e-9:
            detail='Слева от точки  '+_value(key,left,unit)+'\nСправа от точки  '+detail
        tip.Content='%s  ·  %s мм от левой опоры\n%s\n\n%s'%(symbol,_num(x,1),detail,_HOW[key])
    area.MouseMove+=inspect
    _add(c,area,_X0,y-31.,tip)


def _loads(c, data, sx):
    # Group only exact matches for the vectors. Nearby captions can share
    # a sum, but neither a load nor its jump is moved on the beam.
    values = {}
    for p, fx, fy in data['actions']:
        if fy < 0:
            values.setdefault(p, []).append(-fy)
    if not values:
        return
    groups = []
    peak = max(sum(parts) for parts in values.values())
    for p in sorted(values):
        x, forces = sx(p), values[p]
        tip = 'На расстоянии %s мм от левой опоры действует вниз\n%s' % (_num(p), _force(sum(forces)))
        details = data.get('labels', {}).get(p, [])
        if details:
            tip += '\n' + '\n'.join(details)
        y = _Y - 5.
        height = 17. + 33.*sum(forces)/peak
        _line(c, x, y-height, x, y-6., _LOAD, 2., tip=tip)
        _shape(c, [(x-4.5, y-9.), (x, y), (x+4.5, y-9.)], _LOAD, tip=tip)
        if not groups or x-groups[-1][-1][0] >= 82.:
            groups.append([])
        groups[-1].append((x, forces, tip))
    for group in groups:
        xx = .5*(group[0][0]+group[-1][0])
        forces = [v for x, parts, tip in group for v in parts]
        tip = '\n'.join(item[2] for item in group)
        if len(forces)>1:
            tip='Σ — сумма нагрузок под подписью. Всего %s.\n\n'%_force(sum(forces))+tip
        text = ('Σ ' if len(forces) > 1 else '') + _num(sum(forces))
        if len(group) > 1:
            a, b = group[0][0], group[-1][0]
            _shape(c, [(a, 25.), (a, 22.), (b, 22.), (b, 25.)], stroke=_LOAD)
        _label(c, text, xx, 11., _LOAD, 13., True, .5, tip)


def _scheme(c, data, sx):
    span, q = data['span_mm'], data['q_kn_m']
    _label(c, 'Нагрузка, кН', 10., 14., _LOAD, 13., True,
           tip='Стрелки показывают, где и с какой силой груз давит на балку.\n1 кН примерно равен весу груза массой 102 кг.')
    _label(c, 'Всего  ' + _num(data['total_load_kn']), 10., 38., _INK, 13., True,
           tip='На эту балку давит %s.\nУчтены силы в точках и распределённый вес.\nПредел проверяем отдельно.'%_force(data['total_load_kn']))
    _label(c, 'q  %s кН/м' % _num(q), 10., 60., _SUB,
           tip='Вес равномерно распределён по длине балки.\nНа каждый метр приходится ≈ %s кгс. На весь пролёт — %s.'%(
               kgf(q),_force(q*span/1000.)))
    _label(c, 'L  %s мм' % _num(span, 1), 10., 84., _INK, 13., True,
           tip='Пролёт — расстояние между опорами балки.\n%s мм = %s м.'%(_num(span,1),_num(span/1000.,4)))
    top = _Y - min(51., max(18., data['rise']*(_X1-_X0)/span))
    for i, key in enumerate(('left', 'right')):
        wall = (_X0, _X1)[i]
        _line(c, wall, 27., wall, _Y+10., '94A69E', 3.)
        sign = (-1., 1.)[i]
        for y in range(32, 94, 8):
            _line(c, wall+sign*2, y, wall+sign*8, y-5., 'ACBAB4')
        if data[key]:
            x = sx((data['reach'], span-data['reach'])[i])
            tension = data['tie_kn'][i]
            color = _TIE if tension else _SUB
            pin = wall-sign*data.get('pin_offset',0.)*(_X1-_X0)/span
            hint='Натяжение вдоль тяги  '+_force(tension)+'\nЧасть силы направлена вниз, часть тянет узел из стены.'
            _line(c, pin, top, x, _Y, color, 3., not tension, hint)
            _dot(c, pin, top, 4., color, hint)
    _line(c, _X0, _Y, _X1, _Y, _STEEL, 6.,tip='Выбранная балка. Графики под ней привязаны к той же шкале расстояний.')
    for wall,(fx,fy) in zip((_X0,_X1),data['end_reactions_kn']):
        _dot(c, wall, _Y, 4.5, _STEEL, 'Опора действует на балку\n%s  %s\n%s  %s\nУсилия на основание проверьте отдельно.'%(
            'Вправо' if fx>=0 else 'Влево', _force(fx), 'Вверх' if fy>=0 else 'Вниз', _force(fy)))
    if q > 0.:
        _line(c, _X0, 56., _X1, 56., 'BF8547', 1.)
        for i in range(18):
            x = _X0 + (i+.5)*(_X1-_X0)/18.
            _line(c, x, 56., x, 73., 'BF8547')
            _shape(c, [(x-2.7, 69.), (x, 74.), (x+2.7, 69.)], 'BF8547')
    _loads(c, data, sx)
    for x, fx, fy in data['actions']:
        if fy > 0.:
            _dot(c, sx(x), _Y, 3.8, _TIE, 'Здесь тяга поддерживает балку снизу вверх.\nВертикальная составляющая  '+_force(fy))
    _label(c, 'x от левого края, мм', 10., 107., _SUB, 11.5,
           tip='Ноль находится на левой опоре. По этой шкале находят точку под каждой эпюрой.')
    for i in range(5):
        x = i*span/4.
        _line(c, sx(x), 88., sx(x), 94., _SUB)
        _label(c, _num(x, 2), sx(x), 106., _SUB, 11.5, align=.5,
               tip='От левой опоры %s мм, до правой %s мм.\nПроведите курсором вдоль графика, чтобы узнать значение здесь.'%(
                   _num(x,2),_num(span-x,2)))


def _samples(data):
    # Keep both one-sided values at a point force. Insert smooth samples
    # strictly inside each interval, preserving analytical extrema.
    rows = data['sections']
    step = data['span_mm']/132.
    samples = [rows[0]]
    for a, b in zip(rows, rows[1:]):
        x, dx = a['x_mm'], b['x_mm']-a['x_mm']
        n = int(dx/step)+1
        for j in range(1, n):
            samples.append(beam.at(data, x+dx*j/n))
        samples.append(b)
    return samples


def draw(canvas, result):
    """Redraw in place. Input is a result returned by beam.solve()."""
    canvas.Children.Clear()
    if not result:
        return
    span = result['span_mm']
    sx = lambda x: _X0 + (_X1-_X0)*x/span
    samples = _samples(result)
    _scheme(canvas, result, sx)
    marks = sorted(set([0., span]+[p for p, fx, fy in result['actions']]))
    for row, (key, symbol, name, unit, color, pale) in enumerate(_ROWS):
        y = 156. + row*70.
        _line(canvas, 9., y-35., 710., y-35., _GRID)
        _label(canvas, symbol+'  '+name, 10., y-20., color, 12.5, True,tip=_HOW[key])
        peak = max(result['sections'], key=lambda p: abs(p[key]))
        value, x = peak[key], peak['x_mm']
        zero = abs(value) < 1.e-10
        loc = 'x = %s мм' % _num(x, 1) if not zero else 'по всему пролёту'
        text = '%s %s' % (_num(value if not zero else 0.), unit)
        where='На всём пролёте' if zero else '%s мм от левой опоры'%_num(x,1)
        tip='%s  ·  %s\n%s\n\n%s'%(name,where,_value(key,value,unit),_HOW[key])
        _label(canvas, text, 10., y-.5, _INK, 14., True,tip=tip)
        _label(canvas, loc, 10., y+19., _SUB, 11.5,tip='Здесь величина максимальна по модулю.\n'+tip if not zero else tip)
        direction = 1. if key == 'deflection_mm' else -1.
        scale = 0. if zero else direction*25./abs(value)
        pts = [(sx(p['x_mm']), y+p[key]*scale) for p in samples]
        if not zero:
            _shape(canvas, [(_X0, y)]+pts+[(_X1, y)], pale)
        for pos in marks:
            _line(canvas, sx(pos), y-29., sx(pos), y+29., 'C0D0C9', 1., True)
        _line(canvas, _X0, y, _X1, y, '859D92')
        _label(canvas, '+', 700., y+direction*21., _SUB, 13., align=.5,tip=_HOW[key])
        _label(canvas, '−', 700., y-direction*21., _SUB, 13., align=.5,tip=_HOW[key])
        _shape(canvas, pts, stroke=color, width=2.)
        if not zero:
            _dot(canvas, sx(x), y+value*scale, 4., color, tip)
        _probe(canvas,result,y,key,symbol,unit,marks)
    _line(canvas, 9., 401., 710., 401., _GRID)
    _label(canvas, 'Точки — экстремумы по модулю. Вертикальные масштабы эпюр и высота схемы условны.',
           10., 417., _SUB, 12.,
           tip='Сравнивайте числа и единицы. В каждой строке своя шкала высоты.\nПроведите курсором вдоль эпюры, чтобы прочитать её в любой точке.')
