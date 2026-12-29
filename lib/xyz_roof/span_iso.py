# -*- coding: utf-8 -*-
"""Whole suspension in local s, x, z millimetres. Axonometric WPF overview."""
from __future__ import unicode_literals
import math
from .beam_plot import _brush, _shape, _dot, _line, _label, _num
from .span_plot import _clickable, _box, _info, _itemtip, _pointtip
from . import span_readout as view

# No drawing dimensions become geometry or scheduled items.
W,H = 916.,414.
INK,STEEL,BLUE,ROD,AMBER = '18392D','536F81','16699F','26755A','9E4910'


def _projection(point,flip):
    s,x,z=point
    return .8660254*(x-flip*s), .5*(x+flip*s)-z


def _e(item):
    return (item['s0'],item['x0'],item['z0']),(item['s1'],item['x1'],item['z1'])


def _vertices(a,b):
    return [(s,x,z) for z in (a[2],b[2]) for s,x in
            ((a[0],a[1]),(a[0],b[1]),(b[0],b[1]),(b[0],a[1]))]


def _pick(c,idx,cb):
    last=c.Children[c.Children.Count-1]
    _clickable(last,idx,cb)
    return last


def _label_at(c,txt,x,y,col,hint,bold=True,size=14.,centre=False):
    from System.Windows.Controls import Canvas
    _label(c,txt,0,y,col,size,bold,0.,hint)
    last=c.Children[c.Children.Count-1]
    width=last.DesiredSize.Width
    Canvas.SetLeft(last,max(3.,min(W-width-3., x-(width*.5 if centre else 0.))))
    return last


def _prism(c,screen,a,b,colors,hint,flip,idx=None,cb=None):
    v=[screen(p) for p in _vertices(a,b)]
    for face,fill in zip(((1,2,6,5),(2,3,7,6) if flip>0 else (0,1,5,4),(4,5,6,7)),colors):
        _shape(c,[v[j] for j in face],fill,colors[3],.85,hint)
        if cb:
            _pick(c,idx,cb)


def _paint(c,element,screen,flip,index,pick):
    typ=element['kind']
    if typ=='envelope':
        it=element['item']
        if it['kind']=='equipment':
            colors=('B9CED4','D2E3E6','E2EFF1','7497A1')
        elif it['kind'] in ('duct','flex'):
            colors=('C8D6DE','E3ECF1','EBF2F5','839CA9')
        elif it['kind']=='accessory':
            colors=('B2CCBE','CEDFD5','DCEBE2','739584')
        else:
            colors=('D8E0E2','E0E8EB','F2F5F6','8FA7B0')
        _prism(c,screen,element['a'],element['b'],colors,element['tip'],flip)
        return
    i=element['beam']
    active=i==index
    hint=element['node']+'   ·   '+element['name']+'\nМасса '+view.mass(element.get('kg'))
    a,b=element['a'],element['b']
    if typ in ('profile','plate') and abs(a[1]-b[1])>75.:
        w,h=element['size']
        lo=(min(a[0],b[0])-w*.5,min(a[1],b[1]),min(a[2],b[2])-h*.5)
        hi=(max(a[0],b[0])+w*.5,max(a[1],b[1]),max(a[2],b[2])+h*.5)
        colors=('145784','2576AA','74B7E0','114A6F') if active else ('516B79','74929E','AEC3CD','415B69')
        _prism(c,screen,lo,hi,colors,hint,flip,i,pick)
    else:
        xa,ya=screen(a)
        xb,yb=screen(b)
        shade=(ROD if active else '659482') if typ in ('rod','tie') else (BLUE if active else STEEL)
        _line(c,xa,ya,xb,yb,shade,2.7 if active else 1.8,False,hint)
        _pick(c,i,pick)
        if typ in ('tie','rod','anchor'):
            _dot(c,xa,ya,3.2 if active else 2.4,shade,hint)
            _pick(c,i,pick)


def draw(canvas,plan,index,on_pick=None,flip=1):
    """Render the whole kit, including lower attachments and all beam axes."""
    c=canvas
    c.Width,c.Height=W,H
    c.Children.Clear()
    beams=plan['beams']
    items=plan['items']
    parts=plan['kit']['parts']
    a=plan['kit']['assessment']
    rows=dict((r['index'],r) for r in a['rows'])
    ids=dict((p['id'],(i+1,p)) for i,p in enumerate(items))
    edges=[p for p in parts if p['kind'] not in ('nut','bolt','washer')]
    for j,it in enumerate(items):
        lo,hi=_e(it)
        edges.append(dict(kind='envelope',item=it,a=lo,b=hi,tip=_itemtip(it,j+1)+'\nУсловный габарит в модели.'))
    pts=[_projection(p,flip) for piece in edges for p in _vertices(piece['a'],piece['b'])]
    if not pts:
        return
    xs,ys=zip(*pts)
    left,right,top,bottom=min(xs),max(xs),min(ys),max(ys)
    scale=min(555./max(right-left,1.),323./max(bottom-top,1.))
    def screen(pt):
        x,y=_projection(pt,flip)
        return 333.+scale*(x-.5*(left+right)),210.+scale*(y-.5*(top+bottom))
    def depth(e):
        return sum(flip*p[0]+p[1]+p[2] for p in (e['a'],e['b']))
    _label(c,'Вся рама   ·   '+('Между стенами' if plan['walls'] else 'К перекрытию'),9.,14.,INK,15.,True,0.,
           'Изометрия. Расстояния взяты из эскиза. Корпуса и воздуховоды показаны габаритами, крепёж условно.')
    _label(c,'Пролёт '+view.fmt(plan['span'])+' мм',653.,14.,STEEL,13.,True,1.,'Расстояние между опорами верхней балки.')
    _line(c,9.,31.,654.,31.,'DCE5E0')
    # Draw the load envelopes first. Thin members stay legible in a dense run.
    for e in sorted(edges,key=lambda part:(part['kind']!='envelope',depth(part))):
        _paint(c,e,screen,flip,index,on_pick)
    for i,b in enumerate(beams):
        for point in b['points']:
            x,y=screen((b['s'],point['x'],point['z']))
            color='B1271B' if point.get('collision') else 'DA7514' if i==index else 'BA854C'
            _dot(c,x,y,4.6 if i==index else 3.2,color,'Б%d · '%(i+1)+_pointtip(point,ids))
            _pick(c,i,on_pick)
    # Highlight the selected beam's attachment loads without marking anchor shares.
    row=rows.get(index)
    if row:
        for t in row.get('supports',[]):
            b=beams[index]
            z=b['z']
            if t['key']=='brace':
                z+=plan['depth']*.5+b['rise']
            elif t['key']=='slab':
                z=plan.get('slab') or z
            x,y=screen((b['s'],plan['span']*t['side'],z))
            info=view.marker(t)+' · '+view.name(t)+'\n'+view.direct(t)
            if plan['walls']:
                info+='\n'+view.vert(t)+'\nОбщая сила '+view.force(t['total'])
            info+='\n'+view.compare_pull(t,a)
            limit=view.pull_limit(t,a)
            bad=limit is not None and t['pull']>limit
            col='B7291A' if bad else AMBER if t['pull']>0 else BLUE
            _dot(c,x,y,5.,col,info)
            _pick(c,index,on_pick)
            tx=x+(25. if t['side'] else -25.)
            _box(c,tx-17,y-11.,34.,22.,'FFEFEB' if bad else 'FFFFFF',col,4.,info)
            _pick(c,index,on_pick)
            _label_at(c,view.marker(t),tx,y,col,info,True,13.,True)
            _pick(c,index,on_pick)
    _line(c,667.,6.,667.,H-6.,'DCE5E0')
    _label_at(c,'Груз на каждой балке',684.,15.,INK,'Сумма масс оборудования и трассы на этой балке. Собственный вес вынесен отдельно.',True,15.)
    _label_at(c,'Щёлкните по балке или её номеру',684.,37.,STEEL,'Внизу откроется расчёт выбранной балки.',False,12.)
    n=len(beams)
    cols=1 if n<=7 else 2
    cell_w=224./cols
    step=min(39.,285./max(1,math.ceil(min(n,20)/float(cols))))
    start=index//20*20 if n>20 else 0
    leaders=[]
    for j,b in enumerate(beams[start:start+20]):
        i=start+j
        x=681.+j%cols*cell_w
        y=53.+(j//cols)*step
        val='уточнить' if any(t['kg'] is None for t in b['points']) else view.mass(sum(t['known'] for t in b['points']))
        hint=_info(b,i,ids)+'\nСобственный вес балки и креплений показан отдельно.'
        active=i==index
        fail=rows.get(i,{}).get('peak',{}).get('ratio',0.)>1.
        color='B7291A' if fail else BLUE if active else INK
        _box(c,x,y,cell_w-5.,step-4.,'FFEEEA' if fail else 'EAF4FD' if active else 'F1F5F3',BLUE if active else None,5.,hint)
        _pick(c,i,on_pick)
        _label_at(c,'Б%d'%(i+1),x+6.,y+step*.5-2.,color,hint,True,13.)
        _pick(c,i,on_pick)
        _label_at(c,val,x+cell_w*.63,y+step*.5-2.,color,hint,True,12. if cols>1 else 14.,True)
        _pick(c,i,on_pick)
        if n<=12:
            x0,y0=screen((b['s'],0.,b['z']))
            leaders.append((y0,x0,i,hint))
    # Fan out the tags in projected order, including the opposite view.
    if leaders:
        sep=23.
        ordered=sorted(leaders)
        cy=sum(u[0] for u in ordered)/n
        origin=min(361.-(n-1)*sep,max(52.,cy-.5*(n-1)*sep))
        center=max(19.,min(75.,min(u[1] for u in ordered)-85.))
        for j,(y0,x0,i,hint) in enumerate(ordered):
            yy=origin+j*sep
            col=BLUE if i==index else STEEL
            _line(c,center+16.,yy,x0,y0+7.,BLUE if i==index else 'ACC2BD',1.,False,hint)
            _pick(c,i,on_pick)
            _label_at(c,'Б%d'%(i+1),center,yy,col,hint,True,13.,True)
            _pick(c,i,on_pick).Background=_brush('FFFFFF')
    if n>20:
        _label_at(c,'Остальные балки — в списке сверху',683.,347.,STEEL,'Вся конструкция остаётся на схеме.',False,12.)
    count=sum(len(set((p['seat'],p['x']) for p in b['points'])) for b in beams)
    _label_at(c,'Точек подвеса   %d'%count,684.,363.,INK,'Здесь считаем отдельные точки на всех нижних подвесах, без повторного счёта общих точек.',True,14.)
    _label_at(c,'Всего на раме   '+('≈ ' if not a['unknown'] else 'от ')+view.mass(a['kg']),684.,388.,INK,view.distribution(a),True,14.)
    for x,col,txt,desc in ((10.,BLUE,'Выбрана Б%d'%(index+1),'Синяя балка соответствует расчёту ниже.'),
                (143.,ROD,'Тяги и шпильки','Зелёные линии передают нагрузку на балки и опоры.'),
                (300.,'DA7514','Точки подвеса','Где оборудование и воздуховоды подвешены к раме.'),
                (455.,'A1BAC1','Габариты оборудования','Показаны габариты, без внутреннего устройства.')):
        _dot(c,x,395.,4.5,col,desc)
        _label(c,txt,x+10.,395.,INK,12.5,True,0.,desc)
