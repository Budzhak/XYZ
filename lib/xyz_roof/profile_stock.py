# -*- coding: utf-8 -*-
"""Раскрой одиночного профиля в мм. Длина заготовки не определяет допустимый пролёт."""
from __future__ import unicode_literals
import math

EPS=1e-7
POST_MESH=924.6
DB_SEAT=75.4
STOCK={41:('09369002','09369003'),62:('09370002','09370003'),
       82:('09369102','09369103'),124:('09371101',)}
SECTIONS={'lower':41,'upper':41,'09370002':62,'09369102':82,'09371101':124}
LABEL={'long':'Продольная балка','cross':'Траверса','post':'Стойка'}
SPAN_NOTE='Размеры эскиза отличаются от карты. Проверьте пролёты и нагрузки.'

def ceil5(x):
    # Убираем лишь шум перевода из футов в миллиметры.
    return 5.*math.ceil((float(x)-EPS)/5.)

def automatic(l,b,minimum=(0.,0.)):
    return tuple(ceil5(max(v,lo)) for v,lo in zip((l,b),minimum))

def h_size(l,b,minimum,allowance=20.):
    # При нехватке места оставляем прежний запас до округления.
    return tuple(ceil5(lo+allowance if v<lo-EPS else v)
                 for v,lo in zip((l,b),minimum))

def stepped(l,b):
    return all(abs(x-5.*round(x/5.))<=EPS for x in (l,b))

def differs(card,l,b):
    return bool(card and card['series']=='H' and
                (abs(card['length']-l)>EPS or abs(card['width']-b)>EPS))

def check(role,length):
    if math.isnan(length) or math.isinf(length) or length<=0. or length>6000.+EPS:
        value=('%.6f'%length).rstrip('0').rstrip('.').replace('.',',')
        raise ValueError('%s · %s мм. Длина отрезка должна быть больше нуля и не более 6000 мм.'%
                         (LABEL[role],value))
    return length

def db_cuts(l,b,h):
    return check('long',l+40.),check('cross',b+50.),check('post',h-DB_SEAT)

def cut(part):
    role=part['role']
    length=part['scale'][2]*POST_MESH if role=='post' else part['span']
    return check(role,length)

def sku(section,length,preferred=None):
    check('long',length)
    variants=STOCK[section]
    if length>3000.+EPS or preferred==variants[-1]:return variants[-1]
    return variants[0]

def article(part,card,key=None):
    role=part['role']
    key=key or part['key']
    section=41 if role=='post' else SECTIONS[key]
    preferred=key if role=='post' else None
    if card and key==part['original'] and role!='post':
        label='Продольная' if role=='long' else 'Поперечная'
        preferred=next((v['sku'] for v in card['parts'] if v['name'].startswith(label)),None)
    return sku(section,cut(part),preferred)
