# -*- coding: utf-8 -*-
"""Собственная геометрия рамы db для размещения в Revit, размеры в мм."""
from __future__ import unicode_literals
from math import cos, sin, pi, isinf, isnan
from . import profile_stock

_X = (1., 0., 0.)
_Y = (0., 1., 0.)
_Z = (0., 0., 1.)
_DOWN = (0., 0., -1.)
_SEAT = profile_stock.DB_SEAT
MIN_HEIGHT = 275.

# Стенка 2 мм, устье 20 мм. Один простой контур с отгибами полок.
_CHANNEL = [(-20.5, -20.5), (20.5, -20.5), (20.5, 20.5),
            (10., 20.5), (10., 12.5), (12., 12.5), (12., 18.5),
            (18.5, 18.5), (18.5, -18.5), (-18.5, -18.5),
            (-18.5, 18.5), (-12., 18.5), (-12., 12.5), (-10., 12.5),
            (-10., 20.5), (-20.5, 20.5)]

# Сечение гнутой скобы. Уши опираются на стенку стойки.
_CLAMP = [(-24.5, -24.5), (16.5, -24.5), (16.5, -55.), (20.5, -55.),
          (20.5, -20.5), (-20.5, -20.5), (-20.5, 20.5), (20.5, 20.5),
          (20.5, 55.), (16.5, 55.), (16.5, 24.5), (-24.5, 24.5)]


def _octagon(r, cut):
    a = r-cut
    return [(-a,-r), (a,-r), (r,-a), (r,a), (a,r), (-a,r), (-r,a), (-r,-a)]


def _ring(r, count):
    return [(r*cos(2*pi*i/count), r*sin(2*pi*i/count)) for i in range(count)]


def _rect(a, b, c, d):
    return [(a,b), (c,b), (c,d), (a,d)]


def _base(out, x, y, post_y):
    def plate(z, height, shape):
        out.append(('foot', 'black', (x,y,z), _X, _Y, shape, height))
    plate(0., 9., _octagon(240., 48.))
    plate(9., 4., _octagon(232., 45.))
    # Рёбра от граней восьмиугольной ступицы к краям подошвы.
    plate(13., _SEAT-13., _octagon(34., 34.*(2.-2.**.5)))
    for i in range(8):
        c, s = cos(pi*i/4.), sin(pi*i/4.)
        section = [(34.,13.), (260. if i%2 else 215.,13.), (34.,69.)]
        out.append(('foot', 'black', (x-3.*s,y+3.*c,0.),
                    (c,s,0.), _Z, section, 6.))

    # Квадратное гнездо обхватывает стойку. Крылья оставляют свободным
    # посадочное место и опираются на верхнюю плоскость ступицы.
    for sign in (-1., 1.):
        def wall(rect):
            out.append(('saddle','red',(x,post_y,_SEAT),
                        (sign,0.,0.),(0.,sign,0.),rect,122.-_SEAT))
        wall(_rect(20.5,-26.,26.,26.))
        wall(_rect(-20.5,20.5,20.5,26.))
        def wing(y0, width, contour):
            out.append(('saddle','red',(x,post_y+y0+sign*width/2.,0.),
                        (sign,0.,0.),_Z,contour,width))
        wing(0., 94., [(26.,_SEAT),(36.,_SEAT),(95.,67.),(146.,52.),
                      (180.,39.),(180.,47.),(146.,60.),(95.,75.),
                      (36.,83.4),(26.,83.4)])
        for dy in (-22.,22.):
            wing(dy, 6., [(26.,83.4),(36.,83.4),(95.,75.),(146.,60.),(26.,118.)])


def _bracket(out, x, y, z, side):
    out.append(('clamp','steel',(x-20.*side,y,z),
                (0.,side,0.),_Z,list(_CLAMP),40.))
    for dz in (-39.,39.):
        for d, length, radius, count in ((16.5,2.,12.,16),(14.5,6.4,9.25,6)):
            out.append(('clamp','steel',(x,y+side*d,z+dz),
                        (side,0.,0.),_Z,_ring(radius,count),length))


def parts(l, b, h, n):
    """Роль, материал, начало, оси U и V, контур против часовой, глубина по U × V."""
    l, b, h = float(l), float(b), float(h)
    if h < MIN_HEIGHT:
        raise ValueError('Для встроенной рамы db нужна высота не менее 275 мм.')
    if (any(isnan(d) or isinf(d) for d in (l,b,h)) or
            l < 480. or b+81.1 < 480. or n not in (2,3,4)):
        raise ValueError('Проверьте габариты рамы и число траверс.')
    along, across, height = profile_stock.db_cuts(l, b, h)
    out = []
    for side, y in ((1.,0.),(-1.,-b)):
        out.append(('long','steel',(-20.,y,h-68.),
                    (0.,-1.,0.),_DOWN,list(_CHANNEL),along))
        for x in (0., l):
            # Смещение на 0,3 мм по сравнению с эскизом убирает
            # взаимное проникновение двух стенок профилей 41×41.
            post_y = y+side*41.
            out.append(('post','steel',(x,post_y,_SEAT),
                        (side,0.,0.),(0.,side,0.),list(_CHANNEL),height))
            _base(out,x,y+side*40.55,post_y)
            _bracket(out,x,y,h-68.,side)
    for i in range(int(n)):
        x = 55.+i*(l-110.)/(n-1)
        out.append(('cross','steel',(x,-b-25.,h-27.),_X,_DOWN,
                    list(_CHANNEL),across))
    return out
