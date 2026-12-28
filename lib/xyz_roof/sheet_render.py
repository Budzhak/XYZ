# -*- coding: utf-8 -*-
"""Автономные иллюстрации для ведомости рамы. Координаты модели в мм."""
from __future__ import unicode_literals
import math
from . import scene, hardware, explosion
from System import Array, Double
from System.IO import File
from System.Windows import Point, Rect, Size, FontWeights
from System.Windows.Controls import Canvas, TextBlock, Viewport3D
from System.Windows.Media import SolidColorBrush, DoubleCollection, PixelFormats, FontFamily
from System.Windows.Shapes import Line, Ellipse, Rectangle
from System.Windows.Media.Media3D import (Model3DGroup, OrthographicCamera, Matrix3D,
    MatrixTransform3D, Point3D, Vector3D, AmbientLight, DirectionalLight)
from System.Windows.Media.Imaging import RenderTargetBitmap, BitmapFrame, PngBitmapEncoder

W,H=1584,1248
INK=(29,61,65)
LINE=(42,83,83)
WHITE=(255,255,255)
GUIDE=(114,145,145)
CACHE=None
AMBER=(255,169,18)
HONEY=(157,79,0)
FAINT=(154,169,169)


def _assets():
    global CACHE
    if CACHE is None:
        src=scene.library()
        for f in ('parts','parts62','fasteners'):
            src.update(scene.library('nodes/'+f+'.json'))
        CACHE=src
    return CACHE


def _brush(rgb):
    return SolidColorBrush(scene.rgb(*rgb))


def _place(canvas,child,x,y):
    Canvas.SetLeft(child,float(x))
    Canvas.SetTop(child,float(y))
    canvas.Children.Add(child)


def _line(canvas,a,b,color=LINE,w=2.8,dash=False):
    obj=Line()
    obj.X1,obj.Y1=a
    obj.X2,obj.Y2=b
    obj.Stroke=_brush(color)
    obj.StrokeThickness=w
    if dash:obj.StrokeDashArray=DoubleCollection(Array[Double]([5.,3.]))
    _place(canvas,obj,0,0)


def _circle(canvas,x,y,r,fill,stroke,w=2.5):
    q=Ellipse()
    q.Width=q.Height=2.*r
    q.Fill=_brush(fill)
    q.Stroke=_brush(stroke)
    q.StrokeThickness=w
    _place(canvas,q,x-r,y-r)


def _label(canvas,text,x,y,bubble=False,accent=False,muted=False):
    if bubble:_circle(canvas,x,y,32.,AMBER if accent else WHITE,HONEY if accent else FAINT if muted else LINE)
    label=TextBlock()
    label.FontFamily=FontFamily('Segoe UI')
    label.FontSize=36. if bubble else 40.
    label.FontWeight=FontWeights.SemiBold
    label.Foreground=_brush(HONEY if accent and not bubble else FAINT if muted else INK)
    label.Text=text
    label.Measure(Size(250,90))
    _place(canvas,label,x-label.DesiredSize.Width*.5,y-label.DesiredSize.Height*.5-2.)


def _world(p):
    return p['x'],p['y'],p['z']


def _tint(p,red_beams=False):
    role=p['role']
    if role=='base':return (59,66,69)
    if role in ('long','cross'):return (222,10,52) if red_beams else scene.ZINC
    if role=='post':return (123,134,140) if red_beams else scene.ZINC
    if p['key'].startswith(('cap','093790')):return scene.CAP
    if p['key'] in hardware.BOLTS:return (94,104,110)
    return (152,160,165)


def _dot(v,w):
    return sum(a*b for a,b in zip(v,w))


class Panel(object):
    def __init__(self,canvas,area,azimuth,elevation,selected=None,red_beams=False):
        self.red_beams=red_beams
        self.canvas=canvas
        self.selected=selected
        self.left,self.top,self.width,self.height=area
        a,b=math.radians(azimuth),math.radians(elevation)
        c,s=math.cos(a),math.sin(a)
        v,t=math.cos(b),math.sin(b)
        self.eye=(c*v,s*v,t)
        self.right=(-s,c,0.)
        self.up=(-c*t,-s*t,v)
        self.model=Model3DGroup()
        self.bounds=[]
        self.centres={}
        self.ids=[]
        self.assets=_assets()

    def add(self,p,at,with_red=True):
        key=p['key']
        k='09369002' if key=='09369003' else key
        obj=self._mesh(k,p,at,_tint(p,self.red_beams))
        bb=obj.Bounds
        self.centres[p['id']]=(bb.X+bb.SizeX*.5,bb.Y+bb.SizeY*.5,bb.Z+bb.SizeZ*.5)
        if p['role']=='base' and with_red:self._mesh(k+'.red',p,at,(224,14,55))
        if k.startswith('nut.'):self._mesh('clip.'+k[4:],p,at,(222,10,52))

    def _mesh(self,k,p,at,color):
        m=self.assets[k][1]
        sx,sy,sz=p['scale']
        a=math.radians(p['rot'])
        c,s=math.cos(a),math.sin(a)
        x,y,z=at
        chosen=self.selected and self.selected==p['pos']
        if chosen:color=AMBER
        elif self.selected:color=(146,164,170)
        brush=_brush(color)
        if self.selected and not chosen:brush.Opacity=.20
        obj=scene.solid(m,brush,not self.selected or bool(chosen))
        obj.Transform=MatrixTransform3D(Matrix3D(sx*c,sx*s,0.,0.,-sy*s,sy*c,0.,0.,0.,0.,sz,0.,x,y,z,1.))
        self.model.Children.Add(obj)
        self.ids.append(p['id'])
        b=obj.Bounds
        # Каждый компонент ограничиваем отдельно, без пустых углов всей сборки.
        for axis in (self.right,self.up):
            mid=_dot((b.X+b.SizeX*.5,b.Y+b.SizeY*.5,b.Z+b.SizeZ*.5),axis)
            half=.5*_dot((b.SizeX,b.SizeY,b.SizeZ),map(abs,axis))
            self.bounds.append((mid-half,mid+half))
        return obj

    def draw(self):
        if not self.bounds:return
        x,y=self.bounds[::2],self.bounds[1::2]
        x0=min(i[0] for i in x)
        x1=max(i[1] for i in x)
        y0=min(i[0] for i in y)
        y1=max(i[1] for i in y)
        self.x0=(x1+x0)*.5
        self.y0=(y1+y0)*.5
        self.scale=min(self.width/max(1.,x1-x0),self.height/max(1.,y1-y0))
        v=Viewport3D()
        v.Width,v.Height=self.width,self.height
        camera=OrthographicCamera()
        camera.Width=self.width/self.scale
        eye=self.eye
        dist=4.*max(100.,self.width/self.scale,self.height/self.scale)
        # Отдельные элементы крепежа в начале координат могут иметь сдвиг.
        camera.Position=Point3D(*[self.x0*self.right[i]+self.y0*self.up[i]+dist*eye[i] for i in range(3)])
        camera.LookDirection=Vector3D(*[-a for a in eye])
        camera.UpDirection=Vector3D(*self.up)
        camera.NearPlaneDistance=1.
        camera.FarPlaneDistance=dist*2.
        v.Camera=camera
        lights=Model3DGroup()
        lights.Children.Add(AmbientLight(scene.rgb(85,85,85)))
        lights.Children.Add(DirectionalLight(scene.rgb(227,226,223),Vector3D(.23,.27,-1)))
        lights.Children.Add(DirectionalLight(scene.rgb(104,111,113),Vector3D(-.85,.56,-.22)))
        v.Children.Add(scene.obj3(lights))
        v.Children.Add(scene.obj3(self.model))
        _place(self.canvas,v,self.left,self.top)
        self.v=v
        self.frame=self.model


    def target(self,p):
        # Привязываем выноску к видимой части именно этого элемента.
        x,y,z=self.centres[p['id']]
        role=p['role']
        points=[]
        if role=='base':
            points=[(x+u,y+v,z+w) for u,v,w in ((50,-55,20),(75,-65,0),(-75,-65,0),(95,0,0),(-65,-115,0),(0,90,0),(0,0,0))]
        elif role in ('long','cross'):
            length=p['span']
            fractions=(.33,.23,.13,.07) if role=='long' else (.13,.07,.24,.35)
            for f in fractions+(-.07,-.2,-.32,.42,-.42,0.):
                if role=='long':points.append((x+math.copysign(length,y)*f,y,z))
                else:points.append((x,y+math.copysign(length,x)*f,z))
        elif p['key']==hardware.BRACE:
            sign=-1. if p['rot']%360==180 else 1.
            points=[(x,y+sign*f*254.6,z+f*254.6) for f in (0.,.12,-.12,.24,-.24,.36,-.36)]
        elif role=='fix':
            points=[(x,y,z)]
        else:
            points=[(x,y,z+f*abs(p['scale'][2])*924.6) for f in (0.,-.15,.15,-.3,.3)]
        for pt in points:
            sx,sy=self.xy(pt)
            i=scene.hit_part(self,Point(sx-self.left,sy-self.top))
            if i is not None and self.ids[i]==p['id']:return sx,sy
        return self.xy(points[0])

    def xy(self,pt):
        x=self.left+self.width*.5+self.scale*(_dot(pt,self.right)-self.x0)
        y=self.top+self.height*.5-self.scale*(_dot(pt,self.up)-self.y0)
        return x,y


def _ports(marks,bottom,wide):
    # Полки вынесены за контур. На длинной раме также занимаем пустое
    # место над и под сборкой, иначе десяток линий пересекают всю раму.
    cols=[[],[]]
    ports=[]
    if wide:
        count=min(7,max(2,len(marks)//3-1))
        pad=min(198.,max(62.,min(m[1] for m in marks)-190.),max(62.,bottom-max(m[1] for m in marks)-190.))
        by_y=sorted(marks,key=lambda p:p[1])
        for row,yy,sign in ((by_y[:count],pad,1.),(by_y[-count:],bottom-pad,-1.)):
            for i in range(len(row)):
                x=322.+(W-644.)*i/max(1.,count-1)
                ports.append((x,yy,0,(x,yy+sign*64.)))
        marks=by_y[count:-count]
    for m in marks:cols[int(m[0]>=W*.5)].append(m)
    for side,col in zip((-1,1),cols):
        if not col:continue
        low,high=(pad+70.,bottom-pad-70.) if wide else (55.,bottom-77.)
        spacing=min(99.,(high-low)/max(1.,len(col)-1))
        ys=[]
        for i,(_,y,_,_) in enumerate(sorted(col,key=lambda p:p[1])):
            wanted=y+.16*(y-bottom/2.)
            deep=high-spacing*(len(col)-i-1)
            ys.append(min(deep,max((ys[-1]+spacing) if ys else low,wanted)))
        delta=sum(y+.16*(y-bottom/2.) for _,y,_,_ in col)/len(col)-sum(ys)/len(col)
        delta=max(low-ys[0],min(delta,high-ys[-1]))
        x=78. if side<0 else W-78.
        for yy in ys:
            ports.append((x,yy+delta,side,(x-side*100.,yy+delta)))
    return ports


def _match(marks,ports):
    # Замена пересекающихся отрезков двумя сторонами четырёхугольника
    # сокращает общую длину. Допускаются обмены между всеми сторонами.
    cost=[[math.hypot(m[0]-pt[0],m[1]-pt[1]) for _,_,_,pt in ports] for m in marks]
    order=list(range(len(marks)))
    while True:
        changed=False
        for i,a in enumerate(cost):
            for j in range(i):
                b=cost[j]
                u,v=order[i],order[j]
                if a[v]+b[u]<a[u]+b[v]-.00001:
                    order[i],order[j]=v,u
                    changed=True
        if not changed:break
    return [ports[i] for i in order]


def _leaders(canvas,marks,bubble,bottom,selected,wide=False):
    ports=_ports(marks,bottom,wide)
    dots=[]
    for (x,y,text,pos),(x0,yy,side,end) in zip(marks,_match(marks,ports)):
        accent=selected==pos and bool(selected)
        muted=selected and not accent
        ink=HONEY if accent else FAINT if muted else LINE
        circled=bubble or (accent and text==pos)
        if side:
            title_y=yy if circled else yy-27.
            path=[(x,y),end,(x0 if circled else x0+side*58.,yy)]
        else:
            title_y=yy
            path=[(x,y),end,(x0,yy if circled else yy+(30 if yy<bottom*.5 else -30))]
        for colr,thick in ((WHITE,8.),(ink,4. if accent else 2.7)):
            for a,b in zip(path,path[1:]):_line(canvas,a,b,colr,thick)
        _label(canvas,text,x0+(-side*4 if not circled else 0),title_y,circled,accent,muted)
        dots.append((x,y,8. if accent else 6.6,ink))
    for x,y,r,ink in dots:_circle(canvas,x,y,r,ink,WHITE,2.3)


def _kit(canvas,positions,top,selected):
    # Отдельные модели крепежа из того же состава. Местный масштаб для каждого
    # компонента, включая совмещённые красный фиксатор и гайку.
    n=len(positions)
    if not n:return
    _line(canvas,(24,top),(W-24,top),(183,203,202),2.)
    step=(W-50.)/n
    for i,p in enumerate(positions):
        x=25.+(i+.5)*step
        key=p['key']
        pitch=28
        yaw=33+p['rot']
        if key in (hardware.BRACE,'bolt.y','nut.y','washer.y'):
            yaw=29+p['rot']
            pitch=14
        elif key.endswith(('.up','.down')) or key==hardware.BOLT:
            yaw=-59+p['rot']
            pitch=-30 if key.endswith('.down') else 30
        width=min(185.,step-26)
        accent=selected==p['pos']
        if accent:
            halo=Rectangle()
            halo.Width,halo.Height=step-12.,H-top-12.
            halo.RadiusX=halo.RadiusY=16.
            halo.Fill=_brush((255,246,217))
            halo.Stroke=_brush((219,147,31))
            halo.StrokeThickness=3.
            _place(canvas,halo,x-step*.5+6.,top+6.)
        q=Panel(canvas,(x-width*.5,top+18,width,H-top-112),yaw,pitch,selected)
        q.add(p,(0.,0.,0.))
        q.draw()
        _label(canvas,p['pos'],x,H-48.,True,accent,selected and not accent)


def preview(items,exploded=False,selected=None,red_beams=False):
    """Формат 132×104 мм. Схема без оборудования, без изменения конфигурации."""
    if not items:raise ValueError('Нет деталей для иллюстрации.')
    if selected and not any(p['pos']==selected for p in items):selected=None
    canvas=Canvas()
    canvas.Width,canvas.Height=W,H
    canvas.Background=_brush(WHITE)
    kit={}
    if exploded:
        for p in items:
            if p['role']=='fix' and p['key']!=hardware.BRACE:
                k=p['key']
                if p['pos'] not in kit or k in ('nut.y','washer.y','bolt.y'):
                    kit[p['pos']]=p
    end=H-288 if kit else H
    inset=178. if exploded else 200.
    bases=[p for p in items if p['role']=='base']
    wide=len(bases)>6
    margin=161. if wide and not exploded else 34.
    flat=wide and max(p['y'] for p in bases)-min(p['y'] for p in bases)<1150.
    yaw=-57. if wide and not exploded and not flat else (-65. if wide else -61.)
    pitch=18. if exploded else ((22. if flat else 32.) if wide else 29.)
    model=Panel(canvas,(inset,margin,W-2*inset,end-2*margin),yaw,pitch,selected,red_beams)
    red=any(p['role']=='post' for p in items) or any(p.get('pair') for p in items)
    positions,guides=explosion.layout(items) if exploded else ({},[])
    draw_order=sorted(items,key=lambda p:p['pos']!=selected) if selected else items
    for p in draw_order:
        model.add(p,positions[p['id']] if exploded else _world(p),red)
    model.draw()
    targets={}
    marks=[]
    # Пунктир за моделями. По лицевым кромкам идут только выноски.
    canvas.Children.Remove(model.v)
    for a,b in guides:_line(canvas,model.xy(a),model.xy(b),GUIDE,2.4,True)
    _place(canvas,model.v,model.left,model.top)
    canvas.Measure(Size(W,H))
    canvas.Arrange(Rect(0,0,W,H))
    canvas.UpdateLayout()
    for p in items:
        if p['role']=='fix' and (not exploded or p['key']!=hardware.BRACE):continue
        role=p['role']
        if not exploded and role=='post':
            if selected==p['pos']:
                sx,sy=model.target(p)
                marks.append((sx,sy,'Ст. '+str(p['display_number']),p['pos']))
            continue
        sx,sy=model.target(p)
        if exploded:
            key=p['pos']
            if key not in targets or abs(sx-W*.5)>abs(targets[key][0]-W*.5):
                targets[key]=(sx,sy,key,key)
        else:
            title={'base':'Оп.','long':'Б.','cross':'Т.'}[role]+' '+str(p['display_number'])
            marks.append((sx,sy,title,p['pos']))
    if exploded:
        for key in sorted(kit):
            candidates=[p for p in items if p['pos']==key]
            def visible_end(p):
                x,y=model.xy(model.centres[p['id']])
                return abs(x-W*.5)+.12*y
            def score(p):
                x,y=model.xy(model.centres[p['id']])
                gap=min([math.hypot(x-xx,y-yy) for xx,yy,_,_ in targets.values()]+[160.])
                return visible_end(p)*.4+min(160.,gap)*2.+(35. if x>W*.5 else 0.)
            p=max(candidates,key=score)
            sx,sy=model.xy(model.centres[p['id']])
            targets[key]=(sx,sy,key,key)
        marks=sorted(targets.values())
        _kit(canvas,[kit[k] for k in sorted(kit)],end,selected)
    elif selected:
        points=[model.xy(model.centres[p['id']]) for p in items if p['pos']==selected and p['role']=='fix']
        if points:
            x,y=max(points,key=lambda q:q[0]+q[1]*.2)
            marks.append((x,y,selected,selected))
    _leaders(canvas,marks,exploded,end,selected,wide and not exploded)
    canvas.Measure(Size(W,H))
    canvas.Arrange(Rect(0,0,W,H))
    canvas.UpdateLayout()
    out=RenderTargetBitmap(W,H,96.,96.,PixelFormats.Pbgra32)
    out.Render(canvas)
    out.Freeze()
    return out


def render(items,path,exploded=False,red_beams=False):
    out=preview(items,exploded,red_beams=red_beams)
    encoder=PngBitmapEncoder()
    encoder.Frames.Add(BitmapFrame.Create(out))
    stream=File.Create(path)
    try:encoder.Save(stream)
    finally:stream.Close()
    return path
