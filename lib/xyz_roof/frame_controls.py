# -*- coding: utf-8 -*-
"""Размеры и ручки сдвига для ортогональной камеры. Только локальные координаты рамы, мм."""
from __future__ import unicode_literals
import math
from System.Windows import Thickness, Visibility, Point, FontWeights, TextAlignment
from System.Windows.Controls import Canvas, Button, TextBox, TextBlock
from System.Windows.Shapes import Line, Polygon
from System.Windows.Input import Cursors, Key, MouseButtonState
from System.Windows.Media import SolidColorBrush, Color, Brushes, PointCollection
from System.Windows.Media.Media3D import TranslateTransform3D, Transform3D


def _safe(method):
    def call(self, *args):
        try:
            return method(self, *args)
        except Exception as exc:
            self.w.applyFrame.IsEnabled = False
            self.w.approve.IsChecked = False
            self.w.guide.Text = 'Проверьте размеры и сдвиг. ' + unicode(exc)
            self.end_interaction()
    return call


def _brush(r,g,b):
    brush = SolidColorBrush(Color.FromRgb(r,g,b))
    brush.Freeze()
    return brush


def _offset(p, direction, d):
    return p[0] + d * direction[0], p[1] + d * direction[1]


def _dot(a,b):
    return a[0]*b[0]+a[1]*b[1]


def _place(shape, point):
    Canvas.SetLeft(shape, point[0]-shape.Width*.5)
    Canvas.SetTop(shape, point[1]-shape.Height*.5)


def _line(shape, p, q):
    shape.X1, shape.Y1 = p
    shape.X2, shape.Y2 = q


def _mm(value):
    return ('%.1f' % value).rstrip('0').rstrip('.').replace('.',',')


def _world(x,y,z,turned):
    return (-y,x,z) if turned else (x,y,z)


def _show(nodes, flag):
    visibility = Visibility.Visible if flag else Visibility.Collapsed
    for node in nodes:
        node.Visibility = visibility


class FrameControls(object):
    def __init__(self, scene, window):
        self.w = window
        self.scene = scene
        self.edit = self.drag = None
        self.fields = (window.len,window.wid,window.hei)
        self.shifts = (window.dx,window.dy,window.dz)
        self.colors = (_brush(188,46,56), _brush(33,126,69), _brush(38,93,175))
        self.legs = []
        self.labels = []
        self.handles = []
        self.vector = [None]*3
        self.positions = [None]*3
        self.axis_drop = self.axis_side = 0.
        canvas = window.overlay
        ink,fade = _brush(41,95,78), _brush(100,136,124)
        def line(brush, thickness=1., layer=0):
            item = Line()
            item.IsHitTestVisible = False
            item.Stroke = brush
            item.StrokeThickness = thickness
            Canvas.SetZIndex(item,layer)
            canvas.Children.Add(item)
            return item
        for i in range(3):
            self.legs.append([line(fade),line(fade),line(ink,1.15),line(ink,1.5),line(ink,1.5)])
            label = Button()
            label.Padding = Thickness(4.,0.,4.,0.)
            label.Tag = i
            label.Width, label.Height, label.MinHeight = 86.,26.,26.
            label.FontWeight, label.Foreground, label.BorderBrush = FontWeights.SemiBold, ink, fade
            label.Background = Brushes.White
            label.Click += self._begin_edit
            label.ToolTip = ('Длина','Ширина','Высота')[i] + ' рамы, мм. Нажмите, чтобы ввести размер.'
            Canvas.SetZIndex(label,4)
            self.labels.append(label)
            canvas.Children.Add(label)

            color = self.colors[i]
            stroke = line(color,3.,2)
            white = line(Brushes.White,5.,1)
            head = Polygon()
            head.Fill = color
            head.StrokeThickness = 1.
            head.Stroke = Brushes.White
            head.IsHitTestVisible = False
            Canvas.SetZIndex(head,3)
            canvas.Children.Add(head)
            hit = line(Brushes.Transparent,19.,6)
            hit.IsHitTestVisible = True
            hit.Tag = i
            hit.Cursor = Cursors.Hand
            hit.ToolTip = ('Сдвиг по длине L','Сдвиг по ширине B','Сдвиг по высоте Z')[i] + '. Потяните стрелку.'
            hit.MouseLeftButtonDown += self._down
            hit.MouseMove += self._move
            hit.MouseLeftButtonUp += self._up
            hit.LostMouseCapture += self._lost
            axis = TextBlock()
            axis.Text,axis.Foreground,axis.Background = 'LBZ'[i],color,Brushes.White
            axis.FontSize,axis.FontWeight,axis.TextAlignment = 11.,FontWeights.Bold,TextAlignment.Center
            axis.Width,axis.Height,axis.IsHitTestVisible = 14.,16.,False
            Canvas.SetZIndex(axis,3)
            canvas.Children.Add(axis)
            self.handles.append((stroke,white,head,axis,hit))
        self.input = TextBox()
        self.input.MinWidth,self.input.Width,self.input.Height = 0.,92.,32.
        self.input.Margin = Thickness(0.)
        self.input.TextAlignment = TextAlignment.Center
        self.input.Visibility = Visibility.Collapsed
        self.input.LostKeyboardFocus += self._blur
        Canvas.SetZIndex(self.input,9)
        canvas.Children.Add(self.input)
        self.clear()
        window.window.PreviewKeyDown += self._key
        for ctrl in (window.dimensions,window.axes):
            ctrl.Click += self._toggle
        self._hint()

    def _hint(self):
        parts=[]
        if self.w.dimensions.IsChecked:
            parts.append('Размер — ввод')
        if self.w.axes.IsChecked:
            parts.append('Стрелки — сдвиг рамы')
        parts.extend(('Левая — вращать','Средняя — сдвиг вида','Колесо — масштаб'))
        self.w.guide.Text = '  ·  '.join(parts)

    def active(self):
        return self.edit is not None or self.drag is not None

    def clear(self):
        for i in range(3):
            _show(self.legs[i]+[self.labels[i]],False)
            _show(self.handles[i],False)

    @_safe
    def _toggle(self,*args):
        self.end_interaction()
        self._hint()
        self.scene.update()

    def end_interaction(self):
        if self.edit is not None:
            self.edit = None
            self.input.Visibility = Visibility.Collapsed
            self._hint()
        if self.drag is not None:
            i,point,unit,origin,original = self.drag
            self.drag = None
            self.scene.frame.Transform = Transform3D.Identity
            self._write(i,original)
            self.handles[i][-1].ReleaseMouseCapture()
            self._hint()

    def _write(self,i,text):
        previous = self.w.busy
        self.w.busy = True
        try:
            self.shifts[i].Text = text
        finally:
            self.w.busy = previous

    @_safe
    def _begin_edit(self, sender, event):
        if not self.w.layout or self.w.timer.IsEnabled:
            return
        i = sender.Tag
        if not self.fields[i].IsEnabled:
            self.w.guide.Text='Этот размер задан профилями карты. Выберите другую карту или свою раму db.'
            return
        self.edit = i
        self.w.approve.IsChecked = False
        self.w.applyFrame.IsEnabled = False
        self.input.Text = self.fields[i].Text
        _place(self.input,self.positions[i])
        self.input.Visibility = Visibility.Visible
        self.input.Focus()
        self.input.SelectAll()
        self.w.guide.Text = ('Длина L','Ширина B','Высота H')[i]+' в мм   ·   Enter — изменить размер   ·   Esc — отменить'

    @_safe
    def _blur(self,*args):
        if self.edit is None:return
        if self.w.layout and not self.w.busy and not self.w.timer.IsEnabled:
            self._commit()
            if self.edit is not None:
                issue=self.w.guide.Text.split('Esc')[0].strip()
                self.end_interaction()
                self.w.guide.Text='Размер не изменён. '+issue
        else:self.end_interaction()

    @_safe
    def _key(self,sender,event):
        if not self.active():
            if event.Key==Key.Return and event.OriginalSource in self.fields and self.w.timer.IsEnabled:
                event.Handled=True
                self.w.redraw()
            return
        if event.Key == Key.Escape:
            event.Handled = True
            self.end_interaction()
            self.scene.update()
        elif event.Key == Key.Return:
            event.Handled = True
            if self.edit is not None:
                self._commit()

    def _commit(self):
        i = self.edit
        limit = (110.,0.,88.5)[i] if self.w.hand else 0.
        try:
            value = float(self.input.Text.strip().replace(',','.'))
            if not (limit < value <= 100000.):
                raise ValueError()
        except (ValueError,OverflowError):
            self.w.guide.Text = 'Укажите размер больше %s мм и не больше 100 000 мм. Esc — отменить.' % _mm(limit)
            self.input.SelectAll()
            return
        dims=list(self.w.layout[:3])
        dims[i]=value
        try:
            self.w._build(self.w.edits,dims)
        except Exception as exc:
            self.w.guide.Text=unicode(exc)+'  Esc — отменить.'
            self.input.SelectAll()
            return
        new = self.input.Text.strip()
        current=self.w.layout[i]
        self.end_interaction()
        if current!=value:
            self.fields[i].Text = new
            self.w.redraw()

    @_safe
    def _down(self,sender,event):
        event.Handled = True
        if self.active() or not self.w.layout or self.w.timer.IsEnabled:
            return
        i = sender.Tag
        point = event.GetPosition(self.w.pad)
        if not sender.CaptureMouse():
            return
        self.drag=(i,point,self.vector[i],self.w.layout[4+i],self.shifts[i].Text)
        self.w.approve.IsChecked = False
        self.w.applyFrame.IsEnabled = False

    @_safe
    def _move(self,sender,event):
        if self.drag is None:
            return
        event.Handled = True
        if event.LeftButton != MouseButtonState.Pressed:
            self._lost()
            return
        self._drag_to(event.GetPosition(self.w.pad))

    def _drag_to(self,point):
        i,anchor,vec,origin,original = self.drag
        pixels = (point.X-anchor.X,point.Y-anchor.Y)
        delta = _dot(pixels,vec)/_dot(vec,vec)
        value = max(-100000.,min(100000.,origin+round(delta)))
        if abs(value-origin)<1e-8:
            text = original
        else:
            text = ('%.8f'%value).rstrip('0').rstrip('.').replace('.',',')
        if self.shifts[i].Text == text:
            return
        self._write(i,text)
        local = [0.,0.,0.]
        local[i] = value-origin
        self.scene.frame.Transform = TranslateTransform3D(*_world(local[0],local[1],local[2],self.w.layout[7]))
        self.project(self.right,self.up)
        self.w.guide.Text = '%s   ·   %s мм   ·   Отпустите для фиксации   ·   Esc — вернуть' % (
            ('По длине L','По ширине B','По высоте Z')[i],_mm(value))

    @_safe
    def _up(self,sender,event):
        if self.drag is None:
            return
        event.Handled = True
        self._drag_to(event.GetPosition(self.w.pad))
        self.drag = None
        sender.ReleaseMouseCapture()
        self.scene.frame.Transform = Transform3D.Identity
        self._hint()
        # Когда двигается только рама, вид остаётся под указателем.
        width,eye = self.scene.cam.Width,self.scene.cam.Position
        self.w.redraw(keep=True)
        if self.w.layout:
            new_eye = self.scene.cam.Position
            offset=(eye.X-new_eye.X,eye.Y-new_eye.Y,eye.Z-new_eye.Z)
            self.scene.panx+=sum(a*b for a,b in zip(offset,self.right))
            self.scene.pany+=sum(a*b for a,b in zip(offset,self.up))
            self.scene.zoom*=self.scene.cam.Width/width
            self.scene.update()

    @_safe
    def _lost(self,*args):
        if self.drag is not None:
            self.end_interaction()
            self.scene.update()

    @_safe
    def project(self,right,up):
        """Смещение камеры учитывает панорамирование. Одно направление — пиксели на 1 мм."""
        self.right,self.up = right,up
        layout = self.w.layout
        width,height = self.w.pad.ActualWidth,self.w.pad.ActualHeight
        if not layout or width < 100 or height < 80:
            self.clear()
            return
        l,b,h,n,dx,dy,dz,turn,card = layout
        if self.drag is not None:
            dx,dy,dz = [float(ctrl.Text.replace(',','.')) for ctrl in self.shifts]
        k = width/self.scene.cam.Width
        eye = self.scene.cam.Position
        def screen(x,y,z):
            a,c,t = _world(x,y,z,turn)
            return (k*(a*right[0]+c*right[1]+t*right[2]),
                    -k*(a*up[0]+c*up[1]+t*up[2]))
        def project_at(x,y,z):
            px,py = screen(x+dx,y+dy,z+dz)
            return (width*.5+px-k*(eye.X*right[0]+eye.Y*right[1]+eye.Z*right[2]),
                    height*.5+py+k*(eye.X*up[0]+eye.Y*up[1]+eye.Z*up[2]))
        self.vector = [screen(1,0,0),screen(0,1,0),screen(0,0,1)]
        center = project_at(0.,0.,-h*.5)
        arrows = []
        seats = []
        # Для размерных линий выбираем внешние рёбра в текущем ракурсе.
        # L и B между осями рамы. Габариты подошв в значения не включаем.
        half = [l*.5,b*.5,h*.5]
        for i,vec in enumerate(self.vector):
            size = math.sqrt(_dot(vec,vec))
            visible = size > k*.10
            show_dim = self.w.dimensions.IsChecked and visible
            show_axis = self.w.axes.IsChecked and size > k*.20
            _show(self.legs[i]+[self.labels[i]],show_dim)
            _show(self.handles[i],show_axis)
            if not visible:
                continue
            unit = vec[0]/size,vec[1]/size
            norm = -unit[1],unit[0]
            if show_axis:
                arrows.append((i,unit,norm))
            if not show_dim:
                continue
            # Вертикальная размерная линия слева, остальные снизу.
            if (i==2 and norm[0]>0.) or (i!=2 and (norm[1]<-.01 or
                    (abs(norm[1])<=.01 and norm[0]<0.))):
                norm=(-norm[0],-norm[1])
            base = center
            for j in range(3):
                if i != j:
                    sign = 1 if _dot(norm,self.vector[j])>=0 else -1
                    base = _offset(base,self.vector[j],sign*half[j])
            first,last = _offset(base,vec,-half[i]),_offset(base,vec,half[i])
            padding = 18. + 25.*abs(norm[0])
            padding += sum(abs(_dot(norm,self.vector[j]))*extra for j,extra in
                                enumerate((240.,282. if not card else 311.)))
            p,q = _offset(first,norm,padding),_offset(last,norm,padding)
            lines = self.legs[i]
            _line(lines[0],_offset(first,norm,3.),_offset(p,norm,6.))
            _line(lines[1],_offset(last,norm,3.),_offset(q,norm,6.))
            _line(lines[2],_offset(p,unit,-5.),_offset(q,unit,5.))
            tick = unit[0]+norm[0],unit[1]+norm[1]
            for ln,pt in zip(lines[3:],(p,q)):
                _line(ln,_offset(pt,tick,-3.3),_offset(pt,tick,3.3))
            mid = ((p[0]+q[0])*.5,(p[1]+q[1])*.5)
            label = self.labels[i]
            label.Content = '%s   %s' % ('LBH'[i],_mm(layout[i]))
            # Не складываем плашки поверх друг друга при повороте или сильном зуме.
            x = min(width-48,max(48,mid[0]))
            y = min(height-18,max(18,mid[1]))
            choices = [(x,y)]
            for step in (25.,50.,75.,100.):
                choices.extend(_offset((x,y),axis,d*step) for axis in (unit,norm) for d in (-1,1))
            for a,c in choices:
                if not (48 <= a <= width-48 and 18 <= c <= height-18):
                    continue
                if all(abs(a-x0)>92 or abs(c-y0)>30 for x0,y0 in seats):
                    x,y=a,c
                    break
            self.positions[i]=(x,y)
            seats.append((x,y))
            _place(label,self.positions[i])
            if self.edit == i:
                _place(self.input,self.positions[i])

        if not arrows:
            return

        # Сдвиг только в плоскости экрана. Размеры остаются на рёбрах рамы.
        length = min(57.,height*.15,width*.12)
        if self.drag is None:
            # В фасадных видах и на плане сохраняем исходное положение.
            tilt = min(1., math.hypot(up[0],up[1])/.4, abs(up[2])/.5)
            # В середине коротких стоек и многопролётных рам мало места.
            # При свободном поле сбоку выносим стрелки за край опор.
            tips = [_offset((0.,0.),u,length+10.) for _,u,_ in arrows]+[(0.,0.)]
            left,right_edge = min(p[0] for p in tips),max(p[0] for p in tips)
            side = 0.
            if card or h*abs(self.vector[2][1]) < length*1.8:
                span = ((l*.5+240.)*abs(self.vector[0][0])+
                        (b*.5+311.)*abs(self.vector[1][0]))
                space = span+right_edge-left+32.
                if width-center[0] >= space:
                    side = span-left+16.
                elif center[0] >= space+110.:
                    side = -span-right_edge-126.
            self.axis_side = side*tilt
            drop = min(length*1.14,height*.14)*tilt
            for x,y in tips:
                x,y = center[0]+self.axis_side+x,center[1]+y
                drop = min(drop,height-y-12.)
                for cx,cy in seats:
                    if abs(cx-x)<57. and cy>y:
                        drop = min(drop,cy-y-28.)
            self.axis_drop = max(0.,drop)
        # При захвате мыши сохраняем отступ до отпускания стрелки.
        hub = center[0]+self.axis_side,center[1]+self.axis_drop
        for i,unit,norm in arrows:
            shaft,outline,tip,axis,hit = self.handles[i]
            line_a = _offset(hub,unit,5.)
            line_b = _offset(hub,unit,length-11.)
            end = _offset(hub,unit,length)
            _place(axis,_offset(end,unit,10.))
            for ln in (shaft,outline):
                _line(ln,line_a,line_b)
            _line(hit,_offset(hub,unit,10.),_offset(hub,unit,length+5.))
            tip.Points=PointCollection()
            for pt in (end,_offset(line_b,norm,6.),_offset(line_b,norm,-6.)):
                tip.Points.Add(Point(*pt))
