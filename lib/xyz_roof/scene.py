# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import math
import io
import os
import json
import clr
for lib in ('WindowsBase','PresentationCore','PresentationFramework'):
    clr.AddReference(lib)
from System.Windows.Media import Color, SolidColorBrush
from System.Windows.Media.Media3D import (ModelVisual3D, Model3DGroup, GeometryModel3D,
    MeshGeometry3D, Point3D, Vector3D, DiffuseMaterial, AmbientLight, DirectionalLight,
    Matrix3D, MatrixTransform3D, OrthographicCamera)
from System.Windows.Input import MouseButton, Keyboard, ModifierKeys
from .frame_controls import FrameControls
from . import hardware, assembly
from .pick3d import hit_part

# Материалы db_Termoclip_Рама кровельная, RGB из Revit.
RED = (200, 10, 50)
STEEL = (150, 150, 150)
ZINC = (170, 179, 185)
CAP = (239, 31, 57)
BASE = (50, 50, 50)

def frame_color(material):
    # WPF ограничивает яркость цветом кисти. Для композита учитываем
    # освещённую грань в тонированном виде Revit (около 115 % исходного RGB).
    if material == CAP:return rgb(*CAP)
    if material == STEEL:
        return rgb(*STEEL)
    return rgb(*[(115*v+50)//100 for v in material])

def rgb(r,g,b):
    return Color.FromRgb(r,g,b)

def solid(mesh, brush, both=True):
    mat=DiffuseMaterial(brush)
    obj=GeometryModel3D(mesh,mat)
    if both: obj.BackMaterial=mat
    return obj

def hardware_color(key):
    if key in ('cap21.end','cap41.end','09379004',hardware.POST_CAP):return CAP
    if key in ('bolt.y','bolt.down',hardware.BOLT):return (98,105,109)
    return STEEL

def selection_mesh(it):
    mesh=MeshGeometry3D()
    for tri in it['triangles']:
        for xyz in tri:
            mesh.Positions.Add(Point3D(*xyz))
    mesh.Freeze()
    return mesh

def obj3(obj):
    node=ModelVisual3D()
    node.Content=obj
    return node

def local_assets():
    # Optional detailed artwork is kept outside the Git-managed extension.
    root = os.environ.get('APPDATA')
    return os.path.join(root,'pyRevit','XYZRoofAssets') if root else None


def _load_meshes(path):
    with io.open(path,'r',encoding='utf-8-sig') as stream:
        raw=json.load(stream)
    assets={}
    for code,(size,positions,indices) in raw.items():
        mesh=MeshGeometry3D()
        for p in positions: mesh.Positions.Add(Point3D(*p))
        for i in indices: mesh.TriangleIndices.Add(i)
        mesh.Freeze()
        assets[code]=(size,mesh)
    return assets


def library(filename='preview.json'):
    path = os.path.join(os.path.dirname(__file__),filename)
    assets = _load_meshes(path) if os.path.isfile(path) else {}
    local = local_assets()
    if local and os.path.isfile(os.path.join(local,filename)):
        try:
            assets.update(_load_meshes(os.path.join(local,filename)))
        except (ValueError,TypeError,KeyError,IOError,IndexError):
            if not assets:
                raise
    if not assets:
        raise IOError('Нет геометрии для ' + filename)
    return assets


class Scene(object):
    def __init__(self,w,items):
        self.w=w
        self.assets=library()
        self.assets.update(library('nodes/parts.json'))
        self.assets.update(library('nodes/parts62.json'))
        self.assets.update(library('nodes/fasteners.json'))
        self.drawn=[]
        self.normal=[]
        self.focus=None
        self.frame=Model3DGroup()
        self.block=Model3DGroup()
        self.brushes=[]
        self.v=w.view
        self.lights=Model3DGroup()
        self.lights.Children.Add(AmbientLight(rgb(79,79,79)))
        self.lights.Children.Add(DirectionalLight(rgb(235,235,235),Vector3D(-.18,.025,-1)))
        self.lights.Children.Add(DirectionalLight(rgb(76,76,76),Vector3D(.8,-.4,-.2)))
        self.v.Children.Add(obj3(self.lights))
        self.v.Children.Add(obj3(self.frame))
        self.v.Children.Add(obj3(self.block))
        for item in items:
            brush=SolidColorBrush(rgb(*( (70,111,144) if item['equipment'] else (67,126,133) )))
            self.brushes.append(brush)
            self.block.Children.Add(solid(selection_mesh(item),brush,False))
        self.cam=OrthographicCamera()
        self.v.Camera=self.cam
        self.drag=None
        self.tools=FrameControls(self,w)
        self.aim(-56,24)
        w.fixings.Click+=self.toggle_parts
        w.pad.MouseDown+=self.down
        w.pad.MouseMove+=self.move
        w.pad.MouseUp+=self.up
        w.pad.LostMouseCapture+=self.release
        w.pad.MouseWheel+=self.wheel
        w.pad.SizeChanged+=self.resize
        w.opacity.ValueChanged+=self.alpha
        w.iso.Click+=lambda *_:self.aim(-56,24)
        w.top.Click+=lambda *_:self.aim(-90,90)
        w.front.Click+=lambda *_:self.aim(-90,0)
        w.side.Click+=lambda *_:self.aim(0,0)
        w.fit.Click+=lambda *_:self.aim(self.yaw,self.pitch)
        self.alpha()
    def toggle_parts(self,*args):
        if self.w.layout and not self.w.timer.IsEnabled:
            if not self.w.fixings.IsChecked and any(
                    p['id']==self.focus and p['role']=='fix' for p in self.drawn):
                self.w.pick(None)
            self.w.showPart.IsEnabled=bool(self.w.invisible) or not self.w.fixings.IsChecked
            self.redraw(self.w.layout)
    def alpha(self,*args):
        pct=int(self.w.opacity.Value)
        self.w.pct.Text='%s %%'%pct
        for b in self.brushes: b.Opacity=1.-pct/100.
    def resize(self,*args):
        self.update()
    def aim(self,yaw,pitch):
        self.yaw=yaw
        self.pitch=pitch
        self.zoom=1.
        self.panx=self.pany=0.
        self.update()
    def update(self):
        if self.tools.drag is not None:
            self.tools.project(self.tools.right,self.tools.up)
            return
        ang=math.radians(self.yaw)
        el=math.radians(self.pitch)
        c,s=math.cos(ang),math.sin(ang)
        v,t=math.cos(el),math.sin(el)
        pos=(c*v,s*v,t)
        up=(-c*t,-s*t,v)
        right=(-s,c,0)
        bb=self.block.Bounds
        if not self.frame.Bounds.IsEmpty: bb.Union(self.frame.Bounds)
        if bb.IsEmpty:return
        mid=(bb.X+bb.SizeX*.5,bb.Y+bb.SizeY*.5,bb.Z+bb.SizeZ*.5)
        sizes=(bb.SizeX,bb.SizeY,bb.SizeZ)
        def extent(axis):
            return sum(abs(a*b) for a,b in zip(axis,sizes))
        ratio=self.w.pad.ActualWidth/max(1.,self.w.pad.ActualHeight)
        width,height=self.w.pad.ActualWidth,self.w.pad.ActualHeight
        if self.w.dimensions.IsChecked:
            factor_x=max(.68,1.-135./max(1.,width))
            factor_y=max(.68,1.-72./max(1.,height))
        else:
            factor_x=factor_y=1.
        self.cam.Width=max(100.,extent(right)/factor_x,extent(up)*ratio/factor_y)*1.12/self.zoom
        dist=max(sizes)*4.+100.
        self.cam.NearPlaneDistance=1.
        self.cam.FarPlaneDistance=2*dist
        self.cam.Position=Point3D(*[mid[i]+dist*pos[i]+self.panx*right[i]+self.pany*up[i] for i in range(3)])
        self.cam.LookDirection=Vector3D(*[-a for a in pos])
        self.cam.UpDirection=Vector3D(*up)
        self.tools.project(right,up)
    def down(self,s,e):
        if self.tools.edit is not None:
            self.tools.end_interaction()
            e.Handled=True
            return
        if e.ChangedButton in (MouseButton.Left,MouseButton.Middle):
            self.drag=(e.GetPosition(s),e.ChangedButton)
            self.pressed=e.GetPosition(s)
            self.orbiting=False
            s.CaptureMouse()
            e.Handled=True
    def move(self,s,e):
        if self.drag is None:return
        old,btn=self.drag
        cur=e.GetPosition(s)
        if not self.orbiting:
            if max(abs(cur.X-self.pressed.X),abs(cur.Y-self.pressed.Y))<4.:return
            self.orbiting=True
        a,b=cur.X-old.X,cur.Y-old.Y
        self.drag=cur,btn
        if btn==MouseButton.Left:
            self.yaw=(self.yaw-a*.45)%360
            self.pitch=min(90.,max(-90.,self.pitch+b*.45))
        else:
            scale=self.cam.Width/max(1.,s.ActualWidth)
            self.panx-=a*scale
            self.pany+=b*scale
        self.update()
    def release(self,*args):
        self.drag=None
    def up(self,s,e):
        click=self.drag is not None and not self.orbiting and e.ChangedButton==MouseButton.Left
        self.release()
        s.ReleaseMouseCapture()
        if click and self.w.layout and not self.w.timer.IsEnabled:
            try:
                i=hit_part(self,e.GetPosition(self.v))
                keys=Keyboard.Modifiers
                mode='group' if keys & ModifierKeys.Shift else 'toggle' if keys & ModifierKeys.Control else 'one'
                self.w.pick(self.drawn[i]['id'] if i is not None else None,mode)
            except Exception as exc:
                self.w.partInfo.Text='Выберите деталь в списке. '+unicode(exc)
            e.Handled=True
    def wheel(self,s,e):
        self.zoom=min(22.,max(.2,self.zoom*1.14**(e.Delta/120.)))
        self.update()
        e.Handled=True
    def highlight(self,part_id):
        self.focus=part_id
        selected=self.w.selected_parts if part_id is not None else set()
        accent=DiffuseMaterial(SolidColorBrush(rgb(255,176,32)))
        for i,p in enumerate(self.drawn):
            obj=self.frame.Children[i]
            mat=self.normal[i]
            if p['id'] in selected:
                mat=accent
            obj.Material=mat
            obj.BackMaterial=mat
    def redraw(self,layout):
        self.drawn=[]
        self.normal=[]
        self.frame.Children.Clear()
        if not layout:
            self.tools.clear()
            self.update()
            return
        l,b,h,n,dx,dy,dz,turn,card=layout
        # Экранные сетки для предпросмотра. Геометрию модели создаёт Revit.
        def add(key,x,y,z,color,scale=(1.,1.,1.),rot=0):
            mesh=self.assets[key][1]
            obj=solid(mesh,SolidColorBrush(frame_color(color)))
            sx,sy,sz=scale
            a=math.radians(rot+turn)
            co,si=math.cos(a),math.sin(a)
            x+=dx
            y+=dy
            if turn:x,y=-y,x
            obj.Transform=MatrixTransform3D(Matrix3D(sx*co,sx*si,0,0,-sy*si,sy*co,0,0,0,0,sz,0,x,y,z+dz,1))
            self.frame.Children.Add(obj)
            self.drawn.append(p)
            self.normal.append(obj.Material)
        for p in self.w.config['items']:
            if p['id'] in self.w.invisible:continue
            role=p['role']
            if role=='fix' and not self.w.fixings.IsChecked:continue
            k=p['key']
            if role in ('long','cross'):
                color=RED if self.w.redBeams.IsChecked else ZINC
            elif role=='post':color=STEEL if self.w.redBeams.IsChecked else ZINC
            else:color=BASE if role=='base' else hardware_color(k)
            geom='09369002' if k=='09369003' else k
            add(geom,p['x'],p['y'],p['z'],color,p['scale'],p['rot'])
            if k.startswith('nut.') and 'clip.'+k[4:] in self.assets:
                add('clip.'+k[4:],p['x'],p['y'],p['z'],RED,p['scale'],p['rot'])
            if role=='base' and not (card and card['series']=='N'):
                add(k+'.red',p['x'],p['y'],p['z'],RED,p['scale'],p['rot'])
        self.highlight(self.focus)
        self.update()
