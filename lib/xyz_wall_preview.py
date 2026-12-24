# -*- coding: utf-8 -*-
"""Схема габаритов сетей в плоскости стены, в одном масштабе по обеим осям."""
from __future__ import division
from System.Windows import Point, Rect
from System.Windows.Media import BrushConverter, DrawingGroup, DrawingImage, Pen


# Размеры в миллиметрах, план и разрез показаны схематично.
from System.Globalization import CultureInfo
from System.Windows import FlowDirection, FontWeights, FontStyles, FontStretches
from System.Windows.Media import (FormattedText, Typeface, FontFamily, RotateTransform,
                                  DashStyles, RectangleGeometry, EllipseGeometry)
import xyz_wall_math as G

INK = '#20352C'
GREEN = '#247542'
GRAY = '#577365'
BLUE = '#23668F'
AMBER = '#9F5114'
RED = '#B6242B'
LIGHT = '#E2EEE6'
MUTED = '#B4C8BB'


def mm(x):
    if x is None:
        return u'—'
    return (u'%.1f' % abs(x)).rstrip('0').rstrip('.').replace('.', ',') if x >= -.05 else u'−'+mm(-x)


class Drawing(object):
    def __init__(self):
        self.group = DrawingGroup()
        self.dc = self.group.Open()
        self.color = BrushConverter().ConvertFromString
        self.faces = [Typeface(FontFamily('Segoe UI'), FontStyles.Normal, weight,
                               FontStretches.Normal) for weight in (FontWeights.Normal, FontWeights.SemiBold)]

    def line(self, a, b, x, y, color=GRAY, width=1., dashed=False):
        pen = Pen(self.color(color), width)
        if dashed:
            pen.DashStyle = DashStyles.Dash
        self.dc.DrawLine(pen, Point(a,b), Point(x,y))

    def rect(self, x, y, w, h, fill=None, edge=None, width=1., radius=0., dashed=False):
        pen = Pen(self.color(edge), width) if edge else None
        if dashed:
            pen.DashStyle = DashStyles.Dash
        self.dc.DrawRoundedRectangle(self.color(fill) if fill else None, pen,
                                     Rect(x, y, max(0.,w), max(0.,h)), radius, radius)

    def label(self, x, y, text, size=16., color=INK, bold=False, align='left', limit=0., bg=None):
        def formatted(s):
            return FormattedText(text, CultureInfo.CurrentCulture, FlowDirection.LeftToRight,
                                 self.faces[int(bool(bold))], s, self.color(color), 1.)
        f = formatted(size)
        if limit and f.Width > limit:
            f = formatted(size*limit/f.Width)
        x -= f.Width * dict(left=0.,center=.5,right=1.)[align]
        if bg:
            self.rect(x-4, y-f.Height/2., f.Width+8, f.Height, bg, radius=3)
        self.dc.DrawText(f, Point(x, y-f.Height/2.))

    def tick(self, x, y, color):
        self.line(x-4,y+4,x+4,y-4,color,1.8)

    def hd(self, a, b, y, base, title, color=GREEN):
        for x in (a,b):
            self.line(x, base, x, y+7, MUTED)
        self.line(a-6,y,b+6,y,color,1.2)
        for x in (a,b):
            self.tick(x,y,color)
        self.label((a+b)/2,y+16,title,17,color,True,'center',255)

    def vd(self, x, a, b, base, title):
        for y in (a,b):
            self.line(x-6, y, base, y, MUTED)
        self.line(x,a-7,x,b+7,GREEN,1.2)
        for y in (a,b):
            self.tick(x,y,GREEN)
        self.dc.PushTransform(RotateTransform(-90,x-18,(a+b)*.5))
        self.label(x-18,(a+b)*.5,title,17,GREEN,True,'center',195)
        self.dc.Pop()

    def slab(self, x, y, w, above):
        y0 = y-20 if above else y
        self.rect(x,y0,w,20,'#F9E9D7')
        for dx in range(0,int(w)-14,13):
            self.line(x+dx,y0+19,x+dx+14,y0+1,'#D6B38F')
        self.line(x,y,x+w,y,AMBER,1.6)

    def key(self, x, y, num):
        self.dc.DrawEllipse(self.color(GREEN),None,Point(x,y),12.,12.)
        self.label(x,y-1,unicode(num),16,'#FFFFFF',True,'center')

    def canvas(self):
        self.dc.Close()
        self.group.Freeze()
        return DrawingImage(self.group)


def clearance_guide(kind, gap, rounded=False):
    """Условная схема. Единственный размер берётся прямо из активного поля."""
    d = Drawing()
    d.rect(0,0,462,290,'#FFFFFF')
    d.label(231,17,u'Перекрытие',16,AMBER,True,'center')
    d.slab(20,46,422,True)
    is_pipe = kind == 'pipe'
    width = 114 if is_pipe else 172
    height = 114 if is_pipe else 82
    pad = 42 if gap else 0
    cy = 146
    x = 195-width/2
    y = cy-height/2
    def shape(delta, fill, edge, circle, weight):
        box = Rect(x-delta,y-delta,width+2*delta,height+2*delta)
        geom = EllipseGeometry(box) if circle else RectangleGeometry(box)
        d.dc.DrawGeometry(d.color(fill),Pen(d.color(edge),weight),geom)
    shape(pad,'#DEF1E3',GREEN,is_pipe and rounded,1.8)
    shape(0,'#FFFFFF',BLUE,is_pipe,1.6)
    d.label(195,cy,{'duct':u'Воздуховод','pipe':u'Труба','tray':u'Лоток или короб'}[kind],16,BLUE,True,'center')
    edge = x+width
    d.line(edge,cy,edge+pad,cy,GREEN,1.6)
    if pad:
        d.tick(edge,cy,GREEN)
    d.tick(edge+pad,cy,GREEN)
    d.line(edge+pad,cy,357,cy-24,GREEN,1.4)
    d.line(357,cy-24,436,cy-24,GREEN,1.4)
    d.label(397,cy-39,u'Зазор',14,GREEN,True,'center')
    d.label(397,cy-8,mm(gap)+u' мм',19,GREEN,True,'center',91)
    d.rect(8,254,446,34,'#F1F7F2',radius=6)
    d.label(231,271,u'У перекрытия зазор уменьшается до границы плиты.',14,INK,False,'center',426)
    return d.canvas()


def _distance(row, top):
    z = row.get('slab_above' if top else 'slab_below')
    return None if z is None else (z-row['raw'][3] if top else row['raw'][2]-z)


def diagram(row, options):
    """Размерная схема. Реальные размеры подписаны в миллиметрах, толщина вынесена в разрез."""
    d = Drawing()
    d.rect(0,0,900,398,'#FFFFFF')
    a,b,c,e = row['raw']
    left,right,lo,hi = row['left'],row['right'],row['bottom'],row['top']
    if hi < lo:
        lo = hi = (c+e)*.5
    upper, lower = _distance(row, True), _distance(row, False)
    above = row['top'] - e <= c - row['bottom'] + G.EPS
    if row['cut'] <= G.EPS and not row.get('limited'):
        above = (upper is not None and (lower is None or upper <= lower)) or (upper is None and lower is None)
    slab = upper if above else lower
    real = hi-e if above else c-lo
    pads = row.get('pads') or []
    sections = row['sections']
    target = row['padded'][3]-e if above else c-row['padded'][2]
    if len(sections)==len(pads):
        idx = (max if above else min)(range(len(pads)),key=lambda i:sections[i][0][3 if above else 2])
        target = pads[idx]
    cut = row['cut'] > G.EPS
    status = RED if cut else (AMBER if real+G.EPS < target else GREEN)
    d.label(18,21,u'Вид на стену',18,INK,True)
    d.label(551,21,u'Размеры в мм',15,GRAY,False,'right')
    d.line(569,11,569,307,LIGHT,1.3)
    d.label(590,21,u'Разрез сбоку',18,INK,True)
    w = max(1.,right-left)
    lower_edge,upper_edge = min(lo,c),max(hi,e)
    h = max(1.,upper_edge-lower_edge)
    scale = min(345./w,165./h)
    cx,cy = (left+right)*.5, (lower_edge+upper_edge)*.5
    x = lambda v: 240+(v-cx)*scale
    y = lambda v: 164-(v-cy)*scale
    L,R,T,B = x(left),x(right),y(hi),y(lo)
    side_l,side_r = 690,776
    # Горизонтальные линии перекрытия рисуем только в пределах схемы.
    z_slab = row.get('slab_above' if above else 'slab_below')
    if z_slab is not None and 62 <= y(z_slab) <= 257:
        sy = y(z_slab)
        d.slab(54,sy,372,above)
        d.slab(622,sy,222,above)
        d.label(240,sy+(-11 if above else 11),u'Перекрытие',14,AMBER,True,'center',328,'#F9E9D7')
    # Вид на стену, отверстие и фактические габариты.
    def shape(bounds, circle, fill, line, pen=1.):
        x0,x1,y0,y1 = bounds
        box = Rect(x(x0),y(y1),max(0.,x1-x0)*scale,max(0.,y1-y0)*scale)
        geom = EllipseGeometry(box) if circle else RectangleGeometry(box)
        d.dc.DrawGeometry(d.color(fill),Pen(d.color(line),pen),geom)
        return geom
    if hi>lo:
        shape((left,right,lo,hi),row['round'],'#DEF1E3',GREEN,2)
    for bounds,circ in sections:
        geom = shape(bounds,circ,'#FFFFFF',BLUE,1.5)
        if cut:
            d.dc.PushClip(geom)
            d.rect(50,0,380,T,'#DE5654')
            d.rect(50,B,380,320-B,'#DE5654')
            d.dc.Pop()
    if cut:
        d.line(L,T if above else B,R,T if above else B,RED,2)
    d.hd(L,R,281,B,(u'Ø ' if row['round'] else u'Ширина ')+mm(w))
    d.vd(33,T,B,L,u'Высота '+mm(hi-lo) if hi > lo else u'Проход перекрыт')
    # Зазоры от наружной грани сети.
    dim_y,wall_y = (y(e),T) if above else (y(c),B)
    bounds,circ = (max if above else min)(sections,key=lambda s:s[0][3 if above else 2])
    d.line(x((bounds[0]+bounds[1])*.5),dim_y,445,dim_y,BLUE,1.,True)
    d.line(R,wall_y,445,wall_y,status,1.2)
    d.line(439,min(wall_y,dim_y)-6,439,max(wall_y,dim_y)+6,status,1.3)
    for yy in (wall_y,dim_y):
        d.tick(439,yy,status)
    middle = max(84.,min(241.,(wall_y+dim_y)/2))
    d.label(514,middle-9,u'За краем' if cut else (u'Сверху' if above else u'Снизу'),15,status,True,'center')
    d.label(514,middle+12,mm(abs(real)),19,status,True,'center',80)
    goal = dim_y + (-1 if above else 1)*scale*target
    gy = min(267., max(42.,goal))
    d.line(443,dim_y,462,dim_y,BLUE,1.,True)
    d.line(458,dim_y,458,gy,BLUE,1.3,True)
    d.tick(458,dim_y,BLUE)
    d.tick(458,gy,BLUE)
    d.line(458,gy,468,gy,BLUE)
    text_y = max(middle+52,228) if above else min(middle-52,109)
    d.line(468,gy,468,text_y,BLUE,1.,True)
    d.line(468,text_y,475,text_y,BLUE)
    d.label(514,text_y-9,u'Задано',15,BLUE,True,'center')
    d.label(514,text_y+11,mm(target),18,BLUE,True,'center',78)
    # Поперечный разрез без искажения уровней по Z.
    wall_low,wall_high = row.get('zlim',(-1e9,1e9))
    for y0,y1 in ((max(58,y(wall_high)),T),(B,min(264,y(wall_low)))):
        if y1>y0:
            d.rect(side_l,y0,side_r-side_l,y1-y0,'#E5EAE7','#849A8F')
    d.rect(side_l,T,side_r-side_l,B-T,'#DEF1E3',GREEN,1.6)
    s_top, s_bottom = y(bounds[3]), y(bounds[2])
    d.rect(653,s_top,160,s_bottom-s_top,'#FFFFFF',BLUE,1.5)
    if cut:
        d.rect(653,s_top,160,T-s_top,'#DE5654')
        d.rect(653,B,160,s_bottom-B,'#DE5654')
    d.hd(side_l,side_r,281,264,u'Толщина '+mm(row['depth']))
    d.rect(14,318,872,68,'#F3F7F5',radius=6)
    face = u'Сверху' if above else u'Снизу'
    if cut:
        title = u'Сеть выходит за границу проёма на %s мм.' % mm(row['cut'])
        note = (u'Пересечение с плитой на %s мм. Проверьте трассу.' % mm(-slab)
                if slab is not None and slab < -G.EPS else u'Проверьте положение сети относительно стены и плит.')
    else:
        title = u'%s от грани сети до края проёма остаётся %s мм.' % (face, mm(real))
        if real + G.EPS < target:
            limit = u'перекрытие' if slab is not None and abs(real-slab)<G.EPS else u'край стены'
            note = u'Зазор ограничивает %s. Вы задали %s мм.' % (limit,mm(target))
        else:
            note = u'Заданный зазор выдержан.'
    d.label(32,338,title,18,status,True,limit=834)
    d.label(32,365,note,16,INK,limit=834)
    return d.canvas()


def explanations(options, focus=None):
    """Три размерных примера и ключ. Числа отражают значения из полей слева."""
    d = Drawing()
    d.rect(0,0,840,485,'#FFFFFF')
    web, step, snap = options['web'], options['step'], options['snap']
    # Пример двух отверстий с зазором между краями 40 мм.
    merge = options['merge'] and web >= 40.-G.EPS
    # Для примеров размер и координаты независимы от перекрытий.
    resized = G._expand(0,1065.,0,step,0,True)
    sz = G._expand(867.,1200.,0,0,snap,False)
    lines = [
        ('web',u'Зазор для слияния', web, [
            u'Между краями проходов с зазорами до округления.',
            u'Касание после округления тоже объединяет проёмы.',
            u'0 мм — только касание или пересечение.',
            (u'Сейчас объединение выключено.' if not options['merge'] else
             u'Сейчас 40 мм → один проём.' if merge else u'Сейчас 40 мм → два проёма.')]),
        ('step',u'Округление размеров вверх', step, [
            u'Ширину и высоту увеличиваем до кратного шагу.',
            u'0 мм — без округления. Шаг 10 мм даёт 1065 → 1070 мм.',
            u'У плиты высоту ограничиваем даже после округления.',
            u'Сейчас ширина составит %s мм.' % mm(resized[1]-resized[0]) if step else u'Сейчас округление отключено.']),
        ('snap',u'Привязка оси и низа', snap, [
            u'Центр вдоль стены сдвигается к ближайшему делению.',
            u'Нижний край опускается до ближайшего деления.',
            u'Если нужно, расширяем проём для сохранения зазоров.',
            u'В примере низ опустится на %s мм.' % mm(867.-sz[0]) if snap else u'Сейчас привязка отключена.'])]
    for i,(key,title,val,desc) in enumerate(lines):
        y = 6+159*i
        selected = focus==key
        d.rect(7,y,826,150,'#F1F9F4' if selected else '#FBFCFB',GREEN if selected else LIGHT,1.3,7.)
        d.line(337,y+14,337,y+136,LIGHT)
        d.key(363,y+23,i+1)
        d.label(385,y+23,title,18,INK,True)
        d.label(813,y+23,mm(val)+u' мм',18,GREEN,True,'right')
        for j,text in enumerate(desc):
            d.label(354,y+52+25*j,text,16,GREEN if j==3 else INK,j==3,limit=460)
    # 1. Зазор между соседними габаритами, а не между трубами.
    for x in (30,210):
        d.rect(x,63,102,64,'#DEF1E3',GREEN,1.8)
        d.rect(x+16,78,70,34,'#FFFFFF',BLUE,1.5)
    d.line(132,57,132,34,GRAY)
    d.line(210,57,210,34,GRAY)
    d.line(124,48,218,48,GREEN,1.4)
    d.tick(132,48,GREEN)
    d.tick(210,48,GREEN)
    d.label(171,32,u'40 мм',16,GREEN,True,'center')
    d.key(261,32,1)
    d.line(247,32,232,32,GREEN)
    d.line(232,32,210,48,GREEN)
    if merge:
        d.rect(24,56,294,78,None,GREEN,2.,4.,True)
    d.label(171,141,u'Простенок между проёмами',14,GRAY,False,'center')
    # 2. Расчётная и округлённая ширина.
    d.rect(42,221,255,41,'#DEF1E3',GREEN,1.6)
    d.rect(57,228,225,27,'#FFFFFF',BLUE,1.4,dashed=True)
    d.label(170,242,u'1065 мм',16,BLUE,True,'center')
    d.hd(42,297,282,263,mm(resized[1]-resized[0])+u' мм')
    d.key(170,188,2)
    d.line(182,188,262,188,GREEN)
    d.line(262,188,297,220,GREEN)
    d.tick(297,220,GREEN)
    # 3. Ось по X и нижняя отметка. Смещение увеличено для читаемости.
    d.rect(39,374,171,66,'#DEF1E3',GREEN,1.8)
    d.rect(68,382,146,42,'#FFFFFF',BLUE,1.3,dashed=True)
    d.line(141,356,141,451,BLUE,1.2,True)
    d.line(124,356,124,451,GREEN,1.5)
    d.line(124,362,239,362,GREEN)
    d.label(245,362,u'Ось',15,GREEN,True)
    d.line(206,440,239,440,GREEN)
    d.label(245,440,u'Низ',15,GREEN,True)
    d.line(230,362,230,440,GREEN)
    d.key(230,401,3)
    d.label(171,458,u'До сдвига',15,BLUE,False,'right')
    d.label(184,458,u'После',15,GREEN,False)
    return d.canvas()
