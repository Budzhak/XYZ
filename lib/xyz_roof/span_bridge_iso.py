# -*- coding: utf-8 -*-
"""Axonometric review of a span_bridge.study result. No model access."""
from __future__ import unicode_literals
from System.Windows.Controls import ToolTipService
from System.Windows.Input import Cursors
from .beam_plot import _brush, _dot, _label, _line, _num, _shape
from .span_plot import _tag, _box
from .span_bridge_plot import _kgf, _pair, _SIDE, _UNIT, _INK, _GREY, _GRID, _BEAM, _RAIL, _LOAD, _WHITE


def _wire(c, a, b, ink, width, tip, dashed=False):
    _line(c, a[0], a[1], b[0], b[1], ink, width, dashed, tip)


def _prism(c, project, x, s, z, width, length, height, palette, tip):
    # The observer stands at positive S and negative X; visible faces +Z, +S, -X.
    points = [project(x+width*i,s+length*j,z+height*k)
              for k in (0,1) for i in (0,1) for j in (0,1)]
    for ids, fill in zip(((0,1,5,4),(1,3,7,5),(4,5,7,6)),palette):
        _shape(c,[points[i] for i in ids],fill,palette[3],.65,tip)


def _hot(c, first, dot, ink):
    """Hover on a callout, its leader or its end to highlight the whole joint."""
    items=[c.Children[i] for i in range(first,c.Children.Count)]
    def enter(sender,event):
        dot.Fill=_brush('E6790D')
        dot.StrokeThickness=2.
        for item in items:
            if hasattr(item,'Foreground'):item.Foreground=_brush('AC4A0C')
    def leave(sender,event):
        dot.Fill=_brush(ink)
        dot.StrokeThickness=1.
        for item in items:
            if hasattr(item,'Foreground'):item.Foreground=_brush(ink)
    for item in items:
        item.Cursor=Cursors.Help
        ToolTipService.SetInitialShowDelay(item,120)
        item.MouseEnter+=enter
        item.MouseLeave+=leave


def _end(c, side, a, y, label, value, tip):
    first=c.Children.Count
    left=side==0
    xt=101. if left else 609.
    x=xt+9. if left else xt-9.
    _shape(c,[a, (.5*(a[0]+x),a[1]),(x,y),(xt,y)],stroke='789B89',width=1.2,tip=tip)
    _dot(c,a[0],a[1],5.,_RAIL,tip)
    dot=c.Children[c.Children.Count-1]
    align=1. if left else 0.
    _tag(c,xt,y-13.,label,tip,_RAIL,94.,12.,anchor=align)
    _tag(c,xt,y+12.,_kgf(value),tip,_RAIL,94.,14.,anchor=align)
    _hot(c,first,dot,_RAIL)


def draw(canvas, data):
    c=canvas
    c.Width,c.Height=710.,335.
    c.Children.Clear()
    c.Background=_brush(_WHITE)
    if not data or not data.get('iso'):
        _label(c,'Уточните положение оборудования и балок.',355.,166.,_GREY,14.,True,.5)
        return
    d=data
    g=d['iso']
    walls=d['walls']
    length,width=float(d['span_mm']),float(d['width_mm'])
    z,depth,thick=g['z_beam'],d['depth_mm'],d['rail_depth_mm']
    zlow,zup=z-depth*.5,z+depth*.5
    gap=d['space_mm']-thick
    # Draw a gap only where there is room. The seat itself is schematic.
    rail_z=zlow-thick-max(0.,gap*.5)
    top=max([zup]+[z+b['after']['rise'] for b in d['beams'] if b['after']['left'] or b['after']['right']])
    if not walls:top=max(g['z_slab'] or (zup+250.),top)
    x0,x1=min(0.,g['x0']),max(width,g['x1'])
    s0,s1=min(0.,g['s0']),max(length,g['s1'])
    bottom=min(g['z0'],rail_z)
    cx,cs,cz=(x0+x1)*.5,(s0+s1)*.5,(top+bottom)*.5
    # A shallow axonometric view fitted to the actual extents, same scale in plan.
    scale=min(412./(.74*(x1-x0)+.92*(s1-s0)),
              224./(.33*(x1-x0)+.23*(s1-s0)+.95*(top-bottom)))
    def p(x,s,h):
        return (355.+((x-cx)*.74+(s-cs)*.92)*scale,
                159.+((s-cs)*.23-(x-cx)*.33-(h-cz)*.95)*scale)
    names=['Б%d'%(j+1) for j in d['indices']]
    _label(c,'Объёмная схема  ·  '+('Между стенами' if walls else 'К плите'),
           9.,14.,_INK,13.,True,tip='Схема узлов после добавления связей. Высота связей между балками и оборудованием условна.')
    _tag(c,701.,14.,d['name']+'   ·   '+_num(d['kg'],1)+' кг',d['name'],_GREY,423.,12.,anchor=1.)
    _line(c,8.,28.,702.,28.,_GRID)
    if walls:
        for x in (0.,width):
            wall='Плоскость стены. Показаны места крепления, толщина и материал не заданы.'
            poly=[p(x,s,h) for s,h in ((0.,zlow-100.),(length,zlow-100.),(length,top),(0.,top))]
            _shape(c,poly,'F0F5F2','B4C7BC',.7,wall)
            c.Children[c.Children.Count-1].Opacity=.7
    else:
        slab='Нижняя грань плиты.' if g['z_slab'] else 'Отметка плиты неизвестна. Высота подвесов показана условно.'
        _shape(c,[p(x,s,top) for x,s in ((0.,0.),(width,0.),(width,length),(0.,length))],
               'F2F6F4','ABBFB3',.8,slab)
    eqtip='Габарит оборудования · %s кг\nПо длине %s мм, поперёк %s мм, высота %s мм.'%(
        _num(d['kg'],1),_num(g['s1']-g['s0'],1),_num(g['x1']-g['x0'],1),_num(g['z1']-g['z0'],1))
    _prism(c,p,g['x0'],g['s0'],g['z0'],g['x1']-g['x0'],g['s1']-g['s0'],g['z1']-g['z0'],
           ('D9E4EB','BACEDB','EFF5F8','7F9EAE'),eqtip)
    # Rails below the crossbeams. Four points on the equipment and four at the ends.
    tips=[]
    for j,r in enumerate(d['rails']):
        x=r['x_mm']
        name=_SIDE[j]
        tip='%s  ·  %s  ·  %s кг\nПоложение по X %s мм.'%(name,d['profile'],_num(r['self_kg'],2),_num(x,1))
        palette=('309069','1F644B','6FBA90','17563D') if gap>0 else ('CE4742','913733','EB9989','96382C')
        _prism(c,p,x-20.5,0.,rail_z,41.,length,thick,palette,tip)
        tips.append(tip)
        for k,s in enumerate((0.,length)):
            _wire(c,p(x,s,rail_z+thick),p(x,s,zlow),'4D6F64',2.2,tip)
    for k,s in enumerate((0.,length)):
        beam=d['beams'][k]['after']
        bt='%s · %s\nОт оборудования со связями %s.\nБез учёта прочих грузов на балке.'%(names[k],d['beam_profile'],_kgf(d['after_kg'][k]))
        _prism(c,p,0.,s-20.5,zlow,width,41.,depth,('4F85AA','2C678F','87B7D5','175584'),bt)
        for i,x in enumerate((0.,width)):
            lab=names[k]+(' · левый конец' if i==0 else ' · правый конец')
            ux,uy=p(x,s,z)
            if walls:
                _box(c,ux-3.,uy-5.,6.,10.,'657F88','3E626E',1.,lab+' · крепление к стене')
            else:
                _wire(c,p(x,s,zup),p(x,s,top),'526B75',1.8,lab+' · подвес к плите')
                tx,ty=p(x,s,top)
                _dot(c,tx,ty,3.8,'526B75',lab+' · крепление подвеса к плите')
            if beam['right' if i else 'left']:
                run=beam['reach']
                pin=beam.get('pin_offset',0.)
                a=p(width-run if i else run,s,z)
                b=p(width-pin if i else pin,s,z+beam['rise'])
                hint=lab+' · верхняя тяга, подъём '+_num(beam['rise'],1)+' мм.'
                _wire(c,a,b,'506B79',2.,hint)
                _dot(c,b[0],b[1],3.4,'526B75',hint)
        nodes=[p(r['x_mm'],s,zlow) for r in d['rails']]
        ty=list(reversed(_pair([a[1] for a in reversed(nodes)],65.,256.,60.))) if len(nodes)==2 else [nodes[0][1]]
        for j,r in enumerate(d['rails']):
            value=r['reactions_kg'][k]
            label=names[k]+'  ·  '+_SIDE[j]
            tip=label+' · '+_kgf(value)+' на подвес к балке.\n'+tips[j]+'\n'+_UNIT
            _end(c,k,nodes[j],ty[j],label,value,tip)
    for j,r in enumerate(d['rails']):
        for k,s in enumerate(d['seats_mm']):
            x=r['x_mm']
            tip='%s · точка %d\nОт оборудования %s, S от оси %s — %s мм.\n%s'%(
                _SIDE[j],k+1,_kgf(r['points_kg'][k]),names[0],_num(s,1),_UNIT)
            a,b=p(x,s,rail_z),p(x,s,g['z1'])
            first=c.Children.Count
            _wire(c,a,b,_LOAD,1.8,tip)
            _dot(c,b[0],b[1],3.9,_LOAD,tip)
            _hot(c,first,c.Children[c.Children.Count-1],_LOAD)
    _line(c,8.,285.,702.,285.,_GRID)
    _line(c,10.,300.,32.,300.,_BEAM,5.,tip='Верхняя поперечная балка.')
    _label(c,'Балка',41.,300.,_INK,12.)
    _line(c,111.,300.,134.,300.,_RAIL,4.,tip='Продольный профиль между осями балок.')
    _label(c,'Связь',143.,300.,_INK,12.)
    _dot(c,223.,300.,4.8,_LOAD,'Точка нагрузки от груза.')
    _label(c,'От оборудования',234.,300.,_INK,12.)
    _dot(c,378.,300.,5.,_RAIL,'Подвес продольного профиля к балке.')
    _label(c,'К балке',390.,300.,_INK,12.)
    _label(c,'Между балками  '+_num(length,1)+' мм',700.,300.,_GREY,12.,True,1.,
           'Размер между осями балок. Длину реза уточните по узлам.')
    text='Силы в узлах от выбранного груза и связей. Положение профилей по высоте и крепёж показаны условно.'
    if gap<=0:text='Не хватает места над оборудованием. Для связи нужно '+_num(thick,1)+' мм плюс крепёж.'
    elif not walls and not g['z_slab']:text='Неизвестна высота до плиты. Верхние подвесы показаны условно.'
    _label(c,text,9.,322.,_LOAD if gap<=0 else _GREY,12.,tip=_UNIT)
