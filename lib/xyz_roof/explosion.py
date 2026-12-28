# -*- coding: utf-8 -*-
"""Разнесение без изменения координат исходных деталей и их связей."""
from __future__ import unicode_literals
import math
if globals().get('__package__'):
    from . import hardware
else:
    import hardware


def _side(v):
    return 1. if v>=0 else -1.


def layout(items):
    index=dict((p['id'],p) for p in items)
    if len(index)!=len(items):raise ValueError('Повтор идентификатора на схеме.')
    guides=[]
    offsets={}
    def point(p,delta):
        return tuple(p[k]+v for k,v in zip(('x','y','z'),delta))
    def anchor(p,role):
        return next((index[x] for x in p.get('needs',()) if x in index and index[x]['role']==role),None)
    def add(a,b):
        return tuple(x+y for x,y in zip(a,b))
    def shift(p,u):
        return (_side(p['x'])*u if abs(p['x'])>1. else 0.)
    def link(a,b):
        if a!=b:guides.append((a,b))

    rails=[p for p in items if p['role'] in ('long','cross')]
    top=max(rails,key=lambda p:p['z'])['role'] if rails else None
    size=max([max(abs(p['x']),abs(p['y'])) for p in items]+[480.])
    d=min(475.,max(170.,size*.185))
    short=min(d,235.)
    for p in items:
        role=p['role']
        if role=='fix':continue
        if role=='base':delta=(0.,0.,-.97*d)
        elif role=='post':delta=(0.,0.,0.)
        else:
            delta=(shift(p,d*.18) if role=='cross' else 0.,_side(p['y'])*d*.26 if role=='long' else 0.,
                   d*(3.25 if role==top else 1.28))
        offsets[p['id']]=delta
    for p in items:
        if p['role']=='base':
            x,y,z=point(p,offsets[p['id']])
            other=index.get(p.get('pair')) or index.get(p.get('station'))
            if other:
                foot=other['z']-abs(other['scale'][2])*462.3 if other['role']=='post' else other['z']
                link((x,y,z+43.),add((x,y,foot),offsets[other['id']]))
        elif p['role']=='post':
            low=[r for r in rails if r['role']!=top]
            if low:
                beam=min(low,key=lambda r:abs(r['y']-p['y']) if r['role']=='long' else abs(r['x']-p['x']))
                joint=(p['x'] if beam['role']=='long' else beam['x'],beam['y'] if beam['role']=='long' else p['y'],beam['z'])
                link((p['x'],p['y'],p['z']+abs(p['scale'][2])*462.3),add(joint,offsets[beam['id']]))
        elif p['role']==top:
            for low in rails:
                if low['role']==top:continue
                x,y=(low['x'],p['y']) if top=='long' else (p['x'],low['y'])
                link(add((x,y,low['z']),offsets[low['id']]),add((x,y,p['z']),offsets[p['id']]))

    def delta_for(p):
        key=p['key']
        if p['id'] in offsets:return offsets[p['id']]
        parent=anchor(p,'fix')
        post=anchor(p,'post')
        beam=anchor(p,'cross') or anchor(p,'long')
        if parent and (key in hardware.BOLTS or key.startswith(('nut.','washer.'))):
            # На одном луче, в порядке гайка, соединительная деталь, шайба, болт.
            bolt=p if key in hardware.BOLTS else parent
            joint=anchor(bolt,'fix')
            move=delta_for(joint) if joint else (0.,0.,0.)
            axis=(0.,1. if bolt['rot']%360==0 else -1.,0.) if bolt['key']=='bolt.y' else (
                0.,0.,1. if bolt['key']==hardware.BOLT else -1.)
            sep=54. if key in hardware.BOLTS else (-16. if key.startswith('nut.') else 15.)
            delta=add(move,tuple(sep*v for v in axis))
            if key in hardware.BOLTS:
                link(point(p,add(move,tuple(-34.*v for v in axis))),point(p,delta))
        elif key in ('cap21.end','cap41.end') and beam:
            axis=math.radians(p['rot'])
            move=offsets[beam['id']]
            delta=add(move,(52.*math.cos(axis),52.*math.sin(axis),0.))
            link(point(p,move),point(p,delta))
        elif key==hardware.POST_CAP:
            delta=(0.,0.,short*.36)
            link(point(p,(0.,0.,0.)),point(p,delta))
        elif key==hardware.BRACE:
            # Подкос остаётся в плоскости своего узла. Обе точки привязки
            # перемещаются вслед за соответствующей стойкой и траверсой.
            inner=-_side(post['y'] if post else p['y'])
            delta=(inner*short*.22,inner*short*.29,short*.24)
            run=(0.,inner*254.6,0.)
            drop=(0.,0.,-254.6)
            link(point(p,add(delta,run)),point(p,add(offsets[beam['id']],run)) if beam else point(p,run))
            link(point(p,add(delta,drop)),point(p,drop))
        elif post:
            inner=-_side(post['y'])
            if key.startswith('upper.'):
                delta=(shift(p,short*.18),-inner*short*.36,1.28*d+35.)
            elif key.startswith('lower.'):
                delta=(shift(p,short*.18),-inner*short*.36,short*.45)
            else:
                delta=(0.,-inner*short*.50,short*.62)
            link(point(p,(0.,0.,0.)),point(p,delta))
        elif beam:
            a=anchor(p,'long')
            b=anchor(p,'cross')
            lower=next((q for q in (a,b) if q and q['role']!=top),beam)
            delta=add(offsets[lower['id']],(0.,0.,.77*d))
            link(point(p,offsets[lower['id']]),point(p,delta))
        else:
            delta=(0.,0.,0.)
        offsets[p['id']]=delta
        return delta
    return dict((p['id'],point(p,delta_for(p))) for p in items),guides
