# -*- coding: utf-8 -*-
"""Build the small schematic meshes for the XYZ roof frame editor (Python 3).
No CAD files required. Distances are mm. Anchors are contact planes in assembly.py.
"""
from math import cos, sin, pi
from pathlib import Path
import json


class Mesh:
    def __init__(self):
        self.v, self.t = [], []

    def face(self, *points):
        i = len(self.v)
        self.v.extend(points)
        for j in range(1, len(points)-1):
            self.t.extend((i, i+j, i+j+1))

    def bridge(self, a, b):
        for i in range(len(a)):
            self.face(a[i-1], a[i], b[i], b[i-1])

    def prism(self, a, b):
        self.bridge(a,b)
        self.face(*reversed(a))
        self.face(*b)

    def box(self, x, y, z, w, d, h):
        self.prism(*[[(x+dx*w/2,y+dy*d/2,Z) for dx,dy in ((-1,-1),(1,-1),(1,1),(-1,1))]
                     for Z in (z-h/2,z+h/2)])

    def plate(self, w, d, z, h, cut):
        x,y = w/2,d/2
        corners = [(-x+cut,-y),(x-cut,-y),(x,-y+cut),(x,y-cut),
                   (x-cut,y),(-x+cut,y),(-x,y-cut),(-x,-y+cut)]
        self.prism(*[[(u,v,Z) for u,v in corners] for Z in (z,z+h)])

    def ring(self, outer, inner, lo, hi, n=20):
        def loop(r,z):
            return [(r*cos((2*i+1)*pi/n),r*sin((2*i+1)*pi/n),z) for i in range(n)]
        a,b = loop(outer,lo),loop(outer,hi)
        self.bridge(a,b)
        if inner:
            c,d = loop(inner,hi),loop(inner,lo)
            self.bridge(b,c)
            self.bridge(c,d)
            self.bridge(d,a)
        else:
            self.face(*reversed(a))
            self.face(*b)

    def profile(self, shape, a, b):
        self.prism(*[[(x,y,z) for y,z in shape] for x in (a,b)])

    def mapped(self, func):
        out = Mesh()
        out.v = [func(*p) for p in self.v]
        out.t = self.t[:]
        return out

    def export(self, nominal=None):
        size = nominal or [round(max(x)-min(x),3) for x in zip(*self.v)]
        return [size, [[round(x,3) for x in p] for p in self.v], self.t]


def profile(length, height, count=1):
    m = Mesh()
    # Open strut, internal lips. Double channels are joined back to back.
    for sign in ([1,-1] if count==2 else [1]):
        h = height/count
        z = sign*(height-h)/2
        for side in (-1,1):
            m.box(0,side*19.5,z,length,2,h)
            m.box(0,side*15,z-sign*(h/2-1),length,7,2)
            m.box(0,side*10.75,z-sign*(h/2-4),length,2,8)
        web = z+sign*(h/2-1)
        if count==2:
            m.box(0,0,web,length,37,2)
        else:
            for y in (-12.5,12.5):
                m.box(0,y,web,length,12,2)
            # Slots for the 41 mm section.
            pitch = length/max(1,round(length/50))
            for i in range(round(length/pitch)):
                m.box((i+.5)*pitch-length/2,0,web,pitch-23,13,2)
    return m


def foot(w, d, pivot=False):
    body, saddle = Mesh(), Mesh()
    z = -73.2 if pivot else 0
    body.plate(w,d,z,9,min(w,d)*.11)
    body.plate(w-15,d-15,z+9,4,min(w,d)*.1)
    top = z+(87 if pivot else 80)
    for x in (-30,30):
        body.box(x,0,(z+12+top)/2,8,66,top-z-12)
        body.box(0,x,(z+12+top)/2,52,8,top-z-12)
    # Radial ribs and flat pressure pad.
    for i in range(8):
        a = i*pi/4
        c,s = cos(a),sin(a)
        end = min((w/2-18)/max(.01,abs(c)),(d/2-18)/max(.01,abs(s)))
        body.prism(*[[(r*c-t*s,r*s+t*c,h) for r,h in
                      ((31,z+13),(end,z+13),(31,top-5))] for t in (3,-3)])
    if pivot:
        # Saddle crown raised above the radial stiffeners.
        for sign in (-1,1):
            def arc(t):
                return 34-65*(t/186)**2
            for k in range(10):
                a,b = k*18.6,(k+1)*18.6
                saddle.prism(*[[(x*sign,y,arc(x)+off) for x,off in ((a,0),(b,0),(b,-8),(a,-8))]
                               for y in (-57,57)])
            for y in (-28,28):
                saddle.prism(*[[(sign*x,t,h) for x,h in ((28,28),(130,0),(28,69))]
                               for t in (y-3,y+3)])
        saddle.ring(34,28.5,34,71)
        body.ring(28.5,21,34,73.2)
    for sign in (-1,1):
        saddle.box(sign*24,0,top/2+8,6,54,abs(top-16))
        saddle.box(0,sign*24,top/2+8,42,6,abs(top-16))
    if not pivot:
        for sign in (-1,1):
            saddle.box(sign*27,0,81.5,10,64,3)
            saddle.box(0,sign*27,81.5,44,10,3)
    return body,saddle


def clamp(depth):
    m=Mesh()
    for s in (-1,1):
        m.box(s*22.5,0,-depth/2,4,40,depth)
        m.box(s*46,0,-2,43,40,4)
        m.box(s*13.5,0,2-depth,14,40,4)
    for y in (-13,13):
        m.box(0,y,2-depth,13,14,4)
    return m


def angle(side, extended=False):
    m=Mesh()
    length=142.5 if extended else 92.5
    m.box(0,22.5,side*(length-40.5)/2,40,4,length-40.5)
    m.box(0,20.5+(length-40.5)/2,side*2,40,length-40.5,4)
    m.profile([(20.5,-side*40.5),(20.5,side*(length-40.5)),
               (length-20.5,side*4),(length-20.5,0)], -24*side,-20*side)
    return m


def brace():
    m=Mesh()
    # The two plates and their slotted fixing faces use the same local datum
    # as the fastener centres (y=254.6, z=-254.6).
    for x in (-23,23):
        m.profile([(0,-289.6),(0,-223),(223,0),(289.6,0)],x-2,x+2)
    for x in (-13.75,13.75):
        m.box(x,2,-254.6,14.5,4,70)
        m.box(x,254.6,-2,14.5,70,4)
    for z in (227,282.2):
        m.box(0,2,-z,13,4,14.8)
        m.box(0,z,-2,13,14.8,4)
    m.profile([(96,-128),(98,-130),(130,-98),(128,-96)],-23,23)
    return m


def build():
    main,parts,wide,hardware = {},{},{},{}
    for code,w,d in [('09386004',480,480),('09386002',335,335),('09386008',335,180)]:
        pivot=w==480
        base,cap=foot(w,d,pivot)
        group=main if pivot else parts
        group[code]=base.export([w,d,146.4 if pivot else 83])
        group[code+'.red']=cap.export([w,d,146.4 if pivot else 83])
    main['09369002']=profile(924.6,41).mapped(lambda x,y,z:(y,-z,x)).export()
    main['lower']=profile(2290,41).export()
    main['upper']=profile(1050,41).mapped(lambda x,y,z:(-y,x,z)).export()
    main['09369102']=profile(3000,82,2).export()
    main['09371101']=profile(6000,124,2).export()
    wide['09370002']=profile(3000,62).export()
    main['09380002']=clamp(45).mapped(lambda x,y,z:(y,-z-22.5,x)).export()
    parts['saddle']=clamp(127).export()
    parts['saddle41']=clamp(45).mapped(lambda x,y,z:(-y,x,z)).export()
    wide['saddle62']=clamp(65).export()
    for sign,key in ((1,'upper.angle'),(-1,'lower.angle')):
        parts[key]=angle(sign).export()
        wide[key+'8']=angle(sign,True).export()
    a=Mesh()
    a.box(0,19,2,38,38,4)
    a.box(0,2,21,38,4,34)
    parts['angle41']=a.export()
    parts['09374001']=brace().export()
    for key,width,name in [('09379004',20.5,'cap21.end'),('09379005',40,'cap41.end')]:
        m=Mesh()
        m.plate(width,40,0,3.6,2)
        for s in (-1,1):
            m.box(s*(width/2-4),0,-6,2,33,12)
        parts[key]=m.export()
        parts[name]=m.mapped(lambda x,y,z:(z,y,-x)).export()
    bolt,washer,nut,clip=Mesh(),Mesh(),Mesh(),Mesh()
    bolt.ring(9.2376,0,0,6.4,6)
    bolt.ring(5,0,-30,0,12)
    washer.ring(14,5.25,0,1.875,24)
    for sign in (-1,1):
        nut.box(sign*11.25,0,-4,12,17.6,8)
        nut.box(0,sign*7,-4,10.5,3.6,8)
        clip.box(sign*13,0,2,3.5,47,3)
        clip.box(0,sign*22,2,26,3,3)
        clip.box(0,sign*11,-2,26,3,16)
    for direction,f in [('up',lambda x,y,z:(x,y,z)),('down',lambda x,y,z:(x,-y,-z)),('y',lambda x,y,z:(x,z,-y))]:
        parts['09384003' if direction=='up' else 'bolt.'+direction]=bolt.mapped(f).export()
        for name,obj in [('washer',washer),('nut',nut),('clip',clip)]:
            hardware[name+'.'+direction]=obj.mapped(f).export()
    return {'preview':main,'nodes/parts':parts,'nodes/parts62':wide,'nodes/fasteners':hardware}


if __name__ == '__main__':
    root=Path(__file__).resolve().parents[1]/'lib'/'xyz_roof'
    for name,data in build().items():
        (root/(name+'.json')).write_text(json.dumps(data,sort_keys=True,separators=(',',':'))+'\n',encoding='utf-8')
