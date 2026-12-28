# -*- coding: utf-8 -*-
"""Локальные виды узлов и листы альбома. Не изменяют компоновку и результат окна."""
from __future__ import unicode_literals
import io
import json
import math
import os

from . import hardware, assembly
from .scene import local_assets, BASE, RED, STEEL, ZINC, CAP, frame_color, hardware_color, library, obj3, rgb, solid
from System import Uri
from System.Windows.Input import MouseButton
from System.Windows.Media import Matrix, MatrixTransform, SolidColorBrush
from System.Windows.Media.Imaging import BitmapCacheOption, BitmapImage
from System.Windows.Media.Media3D import (DirectionalLight, Matrix3D, MatrixTransform3D, MeshGeometry3D,
    Model3DGroup, OrthographicCamera, Point3D, Vector3D)

_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'nodes')
_PRIVATE = os.path.join(local_assets(),'nodes') if local_assets() else None
_COLORS = {'RED': RED, 'BASE': BASE, 'STEEL': STEEL}
_SOURCES = {'roof': 'Кровельные опоры', 'catalog': 'Каталог', 'atr': 'Презентация'}
# Центр, поле по меньшей стороне (мм), азимут и угол возвышения.
_BIM = (
    ('Узел H · 41×124', (-35,103,541), 505, 32,14),
    ('Скоба 41×124 · вид снизу', (0,191,535), 290, 135,-20),
    ('Верхний уголок', (0,28,608), 180, 22,17),
    ('Нижний уголок', (0,28,470), 180, 22,-17),
    ('Подкос', (0,167,327), 420, 18,8),
    ('Поворотная опора со стойкой', (0,0,74), 500, -38,28))
if not _PRIVATE or not all(os.path.isfile(os.path.join(_PRIVATE,f))
                            for f in ('h_corner.json','h_corner_meta.json')):
    _BIM = ()
_EXAMPLES = (
    ('Стойка, балка и траверса', (-73,37,610), 335, 48,22),
    ('Скоба на стойке', (0,36,600), 198, 56,12),
    ('Скоба на пересечении профилей', (-155,41,598), 198, -138,-27))
_BASES = (('335×180', '09386008', 412), ('335×335', '09386002', 495),
          ('480×480 · поворотная', '09386004', 710))


def _read(name):
    with io.open(os.path.join(_DIR, name), 'r', encoding='utf-8-sig') as stream:
        return json.load(stream)


class Detail(object):
    def __init__(self, editor):
        self.editor = editor
        for key in ('nodeTab nodeFit nodeMenu highlight hideBars nodePad nodeView nodeTitle '
                    'nodeInfo docTab sheetMenu sheetFit sheetPad sheet sheetTitle sheetInfo webTitle webInfo webCard webOpen').split():
            setattr(self, key, editor.window.FindName(key))
        self.model = Model3DGroup()
        self.cam = OrthographicCamera()
        self.nodeView.Camera = self.cam
        self.nodeView.Children.Add(obj3(editor.scene.lights))
        self.fill = DirectionalLight(rgb(93,93,93), Vector3D(0,0,-1))
        self.nodeView.Children.Add(obj3(self.fill))
        self.nodeView.Children.Add(obj3(self.model))
        self.drag = self.preset = self.bim = None
        self.assets = editor.scene.assets
        self.flat = {}
        self.nodeMenu.Items.Add('Текущая рама · угол у стойки')
        for title, center, span, yaw, pitch in _BIM:
            self.nodeMenu.Items.Add('BIMLIB H · ' + title)
        for title, center, span, yaw, pitch in _EXAMPLES:
            self.nodeMenu.Items.Add('Пример 41×41 · ' + title)
        for label, code, span in _BASES:
            self.nodeMenu.Items.Add('Опора ' + label + ' · ' + code)
        self.nodeMenu.Items.Add('Угол 90° · 09249001')
        self.nodeMenu.Items.Add('Подкос · гайка в стойке · РКТ 2015-1900')
        self.brace_index = self.nodeMenu.Items.Count - 1
        self.nodeMenu.Items.Add('Подкос · разнесённый крепёж')
        self.explode_index = self.nodeMenu.Items.Count - 1
        self.nodeMenu.SelectedIndex = 0
        self.nodeMenu.SelectionChanged += self._select_node
        self.nodeFit.Click += self.fit
        self.nodePad.SizeChanged += self.update
        self.nodePad.ToolTip = 'Левая кнопка — вращать. Средняя кнопка — сдвигать. Колесо — масштаб.'
        for box in (self.hideBars, self.highlight):
            box.Checked += self._style
            box.Unchecked += self._style

        self.sheets = []
        self.sheetFit.Click += self.fit_sheet
        self.webOpen.Click += self._open_pdf
        self.sheetMenu.SelectionChanged += self._select_sheet
        self.fit_sheet()
        for pad in (self.nodePad, self.sheetPad):
            pad.MouseDown += self.down
            pad.MouseUp += self.up
            pad.MouseMove += self.move
            pad.MouseWheel += self.wheel
            pad.LostMouseCapture += self.release
        editor.tabs.SelectionChanged += self._tab

    def opened(self):
        return self.editor.tabs.SelectedItem in (self.nodeTab, self.docTab)

    def _tab(self, sender, event):
        if event.OriginalSource != self.editor.tabs:
            return
        self.editor.enable()
        self.refresh()

    def refresh(self):
        if self.nodeTab.IsSelected:
            self._draw()
        elif self.docTab.IsSelected and not self.sheets:
            try:
                self.sheets = _read('sheets.json')
                for item in self.sheets:
                    self.sheetMenu.Items.Add('%s · с. %d · %s' %
                        (_SOURCES[item['source']], item['page'], item['title']))
                self.sheetMenu.SelectedIndex = 0
            except Exception as exc:
                self.sheetTitle.Text = 'Не удалось прочитать список листов'
                self.sheetInfo.Text = unicode(exc)

    def _open_pdf(self, *args):
        import re
        from pyrevit import script
        if self.sheetMenu.SelectedIndex < 0:
            return
        url = self.sheets[self.sheetMenu.SelectedIndex]['url']
        if not re.match(r'^https://(?:termoclip\.ru|termoclip-rus\.ru)/[A-Za-z0-9_./-]+\.pdf#page=[0-9]+$',url):
            self.sheetInfo.Text = 'Проверьте ссылку на документ.'
            return
        try:
            script.open_url(url)
        except Exception:
            self.sheetInfo.Text = 'Откройте в браузере ' + url

    def _select_sheet(self, *args):
        index = self.sheetMenu.SelectedIndex
        if index < 0:
            return
        item = self.sheets[index]
        self.sheet.Source = None
        self.fit_sheet()
        self.sheetTitle.Text = ' · '.join([item['title']] + item['sku'])
        self.sheetTitle.ToolTip = item['url']
        self.sheetInfo.Text = (item['notes'] + '   Колесо — масштаб. Перетащите лист мышью.').strip()
        from System.Windows import Visibility
        self.webCard.Visibility = Visibility.Visible
        self.sheetFit.Visibility = Visibility.Collapsed
        self.webTitle.Text = item['title']
        self.webInfo.Text = '%s · с. %d' % (_SOURCES[item['source']],item['page'])
        self.webOpen.ToolTip = item['url']
        if not _PRIVATE or not os.path.isfile(os.path.join(_PRIVATE,item['path'])):
            self.sheetInfo.Text = item['notes']
            return
        try:
            img = BitmapImage()
            img.BeginInit()
            img.CacheOption = BitmapCacheOption.OnLoad
            img.UriSource = Uri(os.path.join(_PRIVATE, item['path']))
            img.EndInit()
            img.Freeze()
            self.sheet.Source = img
            self.webCard.Visibility = Visibility.Collapsed
            self.sheetFit.Visibility = Visibility.Visible
        except Exception as exc:
            self.sheetInfo.Text = 'Не удалось открыть лист. ' + unicode(exc)

    def fit_sheet(self, *args):
        self.scale = 1.
        self.sx = self.sy = 0.
        self._transform()

    def _transform(self):
        self.sheet.RenderTransform = MatrixTransform(Matrix(self.scale,0,0,self.scale,self.sx,self.sy))

    def _select_node(self, *args):
        self._draw(True)

    def _style(self, *args):
        self._draw()

    def _draw(self, reset=False):
        self.model.Children.Clear()
        self.nodeTitle.ToolTip = None
        i = self.nodeMenu.SelectedIndex
        if i < 0:
            return
        self.hideBars.IsEnabled = i <= len(_BIM) + len(_EXAMPLES) or i == self.brace_index
        self.highlight.IsEnabled = self.hideBars.IsEnabled and not self.hideBars.IsChecked
        try:
            if i == self.explode_index:
                view = self._exploded()
            elif i == self.brace_index:
                view = self._brace_end()
            elif i == 0 and self.editor.layout:
                view = self._current(self.editor.layout)
            elif i == 0 and not _BIM:
                view = self._example(0)
                self.nodeInfo.Text = 'Нет текущей компоновки. ' + self.nodeInfo.Text
            elif i <= len(_BIM):
                view = self._original(max(0, i-1))
                if i == 0:
                    self.nodeInfo.Text = 'Нет текущей компоновки. ' + self.nodeInfo.Text
            elif i <= len(_BIM) + len(_EXAMPLES):
                view = self._example(i-len(_BIM)-1)
            else:
                view = self._product(i-len(_BIM)-len(_EXAMPLES)-1)
            if reset or self.preset != view:
                self.preset = view
                self.fit()
            else:
                self.update()
        except Exception as exc:
            self.model.Children.Clear()
            self.preset = None
            self.nodeTitle.Text = 'Не удалось показать узел'
            self.nodeInfo.Text = unicode(exc)

    def _add(self, key, x=0., y=0., z=0., rot=0, size=(1.,1.,1.),
             color=None, bar=False, source=None, alpha=1.):
        if bar and self.hideBars.IsChecked:
            return
        if color is None:
            color = hardware_color(key)
        if bar and not self.editor.redBeams.IsChecked and color in (RED,STEEL):
            color=ZINC
        if key in ('h_post.cap','h_rail.caps_lower','h_rail.caps_upper'):
            color=CAP
        if self.highlight.IsEnabled and self.highlight.IsChecked:
            if bar and color in (STEEL,ZINC,RED):
                color = (151,8,38) if color == RED else (72,72,72)
            elif color == STEEL and not key.endswith(('.screws','.fasteners')):
                color = (165,165,165)
        mesh = (source if source is not None else self.assets)[key][1]
        if key in ('09380002','saddle41'):
            # На крупном плане сглаживание через ребро скобы искажает плоские грани.
            if key not in self.flat:
                flat = MeshGeometry3D()
                for idx in mesh.TriangleIndices:
                    flat.Positions.Add(mesh.Positions[idx])
                flat.Freeze()
                self.flat[key] = flat
            mesh = self.flat[key]
        brush = SolidColorBrush(rgb(*color) if max(color)>220 else frame_color(color))
        brush.Opacity=alpha
        part = solid(mesh,brush)
        if source is None:
            a = math.radians(rot)
            c, s = math.cos(a), math.sin(a)
            u, v, w = size
            part.Transform = MatrixTransform3D(Matrix3D(
                u*c,u*s,0,0,-v*s,v*c,0,0,0,0,w,0,x,y,z,1))
        self.model.Children.Add(part)
        if key.startswith('nut.') and source is None:
            self._add('clip.'+key[4:],x,y,z,rot,size,RED)

    def _brace_end(self):
        # Тот же узел, те же сетки и координаты, что в основном окне.
        # Оставляем одну стойку и подкос, ось болта в локальном начале.
        self._add('bolt.y',y=24.5+hardware.THICKNESS)
        self._add('washer.y',y=24.5)
        self._add('nut.y',y=20.5-hardware.LIP,color=(190,193,195))
        self._add('09369002',z=94.,size=(1,1,600./924.6),bar=True,alpha=.19)
        self._add(hardware.BRACE,y=20.5,z=254.6,alpha=.23)
        self.nodeTitle.Text='Подкос L310 · болт M10×30 · шайба D28 · гайка TWN 41 8F M10'
        self.nodeInfo.Text=('Гайка 09376002 за кромками паза. Красным показан фиксатор.\n'
                            'Стойка и подкос полупрозрачны. Ниже в списке есть разнесённый вид.')
        return ((0,13,0),94,22,17)

    def _exploded(self):
        # Одна ось. Увеличенные зазоры нужны только для чтения состава.
        self._add('bolt.y',y=102.)
        self._add('washer.y',y=56.)
        self._add('nut.y',y=-28.,color=(186,190,192))
        self._add(hardware.BRACE,y=20.5,z=254.6,alpha=.18)
        self.nodeTitle.Text='Гайка с фиксатором   →   Подкос   →   Шайба   →   Болт'
        self.nodeInfo.Text=('Потайная гайка 09376002 опирается на кромки паза изнутри. Фиксатор показан красным.\n'
                            'Стойка скрыта. Отверстия на схеме условные.')
        return ((0,34,0),124,26,17)

    def _base(self, code, z):
        self._add(code, z=z, color=BASE)
        self._add(code+'.red', z=z, color=RED)

    def _current(self, layout):
        # Передний правый угол в местных осях, начало на оси стойки у верха рамы.
        l, b, h = layout[:3]
        card = layout[-1]
        if self.editor.scene.focus or self.editor.edits or card:
            pieces=self.editor.config['items']
            chosen=next((p for p in pieces if p['id']==self.editor.scene.focus),None)
            if chosen is None:
                bases=[p for p in pieces if p['role']=='base']
                chosen=max(bases,key=lambda p:(-p['y'],p['x'])) if bases else pieces[0]
            for p in pieces:
                role=p['role']
                key='09369002' if p['key']=='09369003' else p['key']
                tint=BASE if role=='base' else RED if role in ('long','cross') else None
                if p['id']==self.editor.scene.focus or p['id'] in self.editor.selected_parts:tint=(246,155,25)
                ghost=chosen['key'].startswith(('nut.','washer.')) or chosen['key'] in hardware.BOLTS
                opacity=.18 if ghost and role in ('post','long','cross') else 1.
                self._add(key,p['x'],p['y'],p['z'],p['rot'],p['scale'],tint,role in ('post','long','cross'),alpha=opacity)
                if role=='base' and not (card and card['series']=='N'):
                    self._add(key+'.red',p['x'],p['y'],p['z'],p['rot'],color=tint if tint!=BASE else RED)
            self.nodeTitle.Text='Текущая сборка · '+assembly.label(chosen)
            fastener=chosen['key'].startswith(('nut.','washer.')) or chosen['key'] in hardware.BOLTS
            if fastener:
                self.nodeInfo.Text='«Скрыть профили» открывает крепёж. Красным показан фиксатор потайной гайки.'
            elif chosen['key']==hardware.BRACE:
                self.nodeInfo.Text='Выберите «Подкос · гайка в стойке» для просмотра крепления крупным планом.'
            else:
                self.nodeInfo.Text='Для смены детали вернитесь на вкладку «Рама в 3D». '+self.editor.config.get('notes','')
            centre=(chosen['x'],chosen['y'],chosen['z'])
            if chosen['key']==hardware.BRACE:
                centre=(centre[0],centre[1]+(144 if chosen['rot']==0 else -144),centre[2]-144)
                return (centre,410,35,22)
            if card and card['series']=='H' and not self.editor.scene.focus and not self.editor.edits:
                self.nodeTitle.Text=card['code']+' · узел у стойки'
                self.nodeInfo.Text='Для просмотра гайки выберите «Подкос · гайка в стойке» или «Подкос · разнесённый крепёж».'
                centre=(centre[0],centre[1]+130.,-1.5*assembly.SECTIONS[hardware.profile(card)])
                return (centre,395,35,16)
            return (centre,105 if fastener else 580,35,22)
        self._base('09386004', 73.2-h)
        self._add('09369002', z=-(h-75.4)*.5, size=(1,1,(h-75.4)/924.6), bar=True)
        self._add('lower', -l*.5,40.7,-68, size=((l+40.)/2290.,1,1), color=RED, bar=True)
        self._add('upper', -55.,40.7+b*.5,-27., size=(1,(b+50.)/1050.,1), color=RED, bar=True)
        self._add('09380002', 0.,43.,-67.5)
        self.nodeTitle.Text = 'Рама db · профиль 41×41 · скоба 09380002'
        self.nodeInfo.Text = ('В семействе задана скоба на стойке. Крепление верхней траверсы и метизы '
                              'отдельно не заданы. Для сравнения выберите «Пример 41×41».')
        return ((-25,35,-64), 237, 40,22)

    def _original(self, i):
        if self.bim is None:
            self.meta = _read(os.path.join(_PRIVATE,'h_corner_meta.json'))
            self.bim = library('nodes/h_corner.json')
        for key, part in self.meta['parts'].items():
            bar = part['group'] in ('post','rail','cross') and '.' not in key
            self._add(key, color=_COLORS[part['color']], bar=bar, source=self.bim)
        view = _BIM[i]
        self.nodeTitle.Text = 'BIMLIB · 9124.glb · ' + view[0]
        self.nodeTitle.ToolTip = self.meta['source']
        self.nodeInfo.Text = ('Фрагмент образца Termoclip. Положение балки и состав крепежа отличаются '
                              'от RVT. Для заказа сверяйте детали с картой производителя.')
        return view[1:]

    def _example(self, i):
        for key, x, y, z, rot in hardware.example41():
            if key == 'lower':
                self._add(key,x,y,z,rot,(600./2290.,1,1),RED,True)
            elif key == 'upper':
                self._add(key,x,y,z,rot,(1,600./1050.,1),RED,True)
            elif key == '09369002':
                self._add(key,x,y,z,rot,(1,1,600./924.6),STEEL,True)
            else:
                color = {'09386004': BASE, '09386004.red': RED}.get(key)
                self._add(key,x,y,z,rot,color=color)
        view = _EXAMPLES[i]
        self.nodeTitle.Text = 'Пример 41×41 · ' + view[0]
        self.nodeInfo.Text = ('Две скобы 09380002 и болты М10×30. Условная сборка для сравнения. '
                              'Для скобы увеличен выпуск траверсы. На раму db этот узел не ставится.')
        return view[1:]

    def _product(self, i):
        if i == len(_BASES):
            self._add('angle41')
            self.nodeTitle.Text = 'Угол 90° · 09249001'
            self.nodeInfo.Text = 'Отдельное изделие для сравнения. В эскизе H применён угол 09253003.'
            return ((0,19,19), 76, 52,28)
        label, code, span = _BASES[i]
        self._base(code, 73.2 if code == '09386004' else 0.)
        self.nodeTitle.Text = 'Опора ' + label + ' · ' + code
        self.nodeInfo.Text = ('См. «Альбом Termoclip», с. %d. ' % (6+i) +
            ('Такая опора используется в раме db.' if i == 2 else
             'Отдельный образец. Поворотный угол имеет собственный артикул.'))
        return ((0,0,73.2 if i == 2 else 41.5), span, -58,33)

    def fit(self, *args):
        if not self.preset:
            return
        self.center, self.span, self.yaw, self.pitch = self.preset
        self.panx = self.pany = 0.
        self.zoom = 1.
        self.update()

    def update(self, *args):
        if not self.preset:
            return
        a, b = math.radians(self.yaw), math.radians(self.pitch)
        c, s = math.cos(a), math.sin(a)
        v, t = math.cos(b), math.sin(b)
        right, up, eye = (-s,c,0), (-c*t,-s*t,v), (c*v,s*v,t)
        aspect = self.nodePad.ActualWidth/max(1., self.nodePad.ActualHeight)
        field = self.span*max(1., aspect)
        if self.nodeMenu.SelectedIndex > len(_BIM) + len(_EXAMPLES):
            field = self.span*max(1., .72*aspect)
        elif self.nodeMenu.SelectedIndex == len(_BIM):
            field = max(710., field)
        self.cam.Width = field/self.zoom
        box = self.model.Bounds
        dist = 2000. + box.SizeX + box.SizeY + box.SizeZ
        self.cam.NearPlaneDistance = 1.
        self.cam.FarPlaneDistance = 2.*dist
        self.cam.Position = Point3D(*[self.center[j] + eye[j]*dist + right[j]*self.panx +
                                     up[j]*self.pany for j in range(3)])
        self.cam.LookDirection = Vector3D(*[-x for x in eye])
        self.cam.UpDirection = Vector3D(*up)
        self.fill.Direction = self.cam.LookDirection

    def down(self, sender, event):
        if event.ChangedButton in (MouseButton.Left, MouseButton.Middle):
            self.drag = (event.GetPosition(sender), event.ChangedButton)
            sender.CaptureMouse()
            event.Handled = True

    def release(self, *args):
        self.drag = None

    def up(self, sender, event):
        if self.drag and event.ChangedButton == self.drag[1]:
            self.release()
            sender.ReleaseMouseCapture()
            event.Handled = True

    def move(self, sender, event):
        if not self.drag:
            return
        old, button = self.drag
        cur = event.GetPosition(sender)
        self.drag = (cur, button)
        dx, dy = cur.X-old.X, cur.Y-old.Y
        if sender == self.sheetPad and self.sheet.Source is None:
            return
        if sender == self.sheetPad:
            self.sx += dx
            self.sy += dy
            self._transform()
        elif self.preset:
            if button == MouseButton.Left:
                self.yaw = (self.yaw - dx*.45) % 360.
                self.pitch = max(-90., min(90., self.pitch + dy*.45))
            else:
                k = self.cam.Width/max(1., sender.ActualWidth)
                self.panx -= dx*k
                self.pany += dy*k
            self.update()

    def wheel(self, sender, event):
        p = event.GetPosition(sender)
        x, y = p.X-sender.ActualWidth*.5, p.Y-sender.ActualHeight*.5
        factor = 1.16**(event.Delta/120.)
        if sender == self.sheetPad and self.sheet.Source is None:
            return
        if sender == self.sheetPad:
            scale = min(16., max(1., self.scale*factor))
            self.sx = x + (self.sx-x)*scale/self.scale
            self.sy = y + (self.sy-y)*scale/self.scale
            self.scale = scale
            if scale == 1.:
                self.fit_sheet()
            else:
                self._transform()
        elif self.preset:
            zoom = min(20., max(.1, self.zoom*factor))
            shift = self.cam.Width/max(1., sender.ActualWidth)*(1.-self.zoom/zoom)
            self.panx += x*shift
            self.pany -= y*shift
            self.zoom = zoom
            self.update()
        event.Handled = True
