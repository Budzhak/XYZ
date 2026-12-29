# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import math
import io
import os
import clr
for lib in ('WindowsBase','PresentationCore','PresentationFramework'):
    clr.AddReference(lib)
from System import TimeSpan
from System.Windows import Visibility, SystemParameters
from System.Windows.Controls import ComboBoxItem
from System.Windows.Markup import XamlReader
from System.Windows.Threading import DispatcherTimer
from System.Windows.Interop import WindowInteropHelper
from . import frame_choices as choices
from .scene import Scene
from . import hardware, assembly, constraints, schedule_data, profile_stock, frame_solids
from System.Windows.Media import SolidColorBrush, Color

def color(r,g,b):
    return SolidColorBrush(Color.FromRgb(r,g,b))

def guarded(callback):
    def call(self,*args):
        if self.busy:return
        try:return callback(self,*args)
        except Exception as exc:
            self.placeable=False
            self.applyFrame.IsEnabled=False
            self.approve.IsChecked=False
            self.partInfo.Text='Проверьте параметры. '+unicode(exc)
    return call

from .detail import Detail
from .sheet_ui import BillPanel

def mm(q):
    return ('%.1f'%q).rstrip('0').rstrip('.').replace('.',',')

def vis(test):
    return Visibility.Visible if test else Visibility.Collapsed

def readnum(ctrl):
    txt=ctrl.Text.strip().replace(',','.')
    try:v=float(txt)
    except Exception:raise ValueError('Заполните числовые поля размеров и смещения.')
    if math.isnan(v) or math.isinf(v) or abs(v)>100000:
        raise ValueError('Проверьте значения размеров и смещения.')
    return v

class Editor(object):
    def __init__(self,data,theme,owner=None):
        with io.open(os.path.join(os.path.dirname(__file__),'Frame.xaml'),'r',encoding='utf-8-sig') as f:
            self.window=XamlReader.Parse(f.read().replace('XYZ_THEME_URI',theme))
        if owner is not None:WindowInteropHelper(self.window).Owner=owner
        self.window.Width=min(self.window.Width,SystemParameters.WorkArea.Width-24)
        self.window.Height=min(self.window.Height,SystemParameters.WorkArea.Height-35)
        for key in ('caption mode dimensionLabel len wid hei roof byCard load mass card reason custom byHand count dx dy dz turn reset summary approve dimensions axes fixings redBeams overlay guide headline subtitle opacity pct iso top front side fit view pad tabs parts list footer applyFrame cancelFrame surface notice loadInfo piece replace every undo clearEdits partInfo partBox hidePart showPart excludePart restorePart fourFeet billTab makeSchedule scheduleHint').split():
            setattr(self,key,self.window.FindName(key))
        self.data=data
        items=data['items']
        self.result=None
        self.turn90=False
        self.busy=False
        self.timer=DispatcherTimer()
        self.timer.Interval=TimeSpan.FromMilliseconds(200)
        self.timer.Tick+=self.redraw
        self.window.Closed+=self.stop
        self.layout=None
        self.cards=[]
        self.sizes=[max(it['bounds'][i+3] for it in items)-min(it['bounds'][i] for it in items) for i in range(3)]
        names=[]
        for i in items:
            text=i['name'].lower()
            label=('Шумоглушитель' if 'шумоглуш' in text else 'Вентилятор' if 'вентилятор' in text
                   else 'Переход' if 'переход' in text else i['name'].split()[-1]
                   if i['equipment'] and i['name'] else i['kind'])
            if label not in names:names.append(label)
        self.caption.Text='%d элем.   ·   Габарит %s мм   ·   %s'%(len(items),' × '.join(mm(v) for v in self.sizes),', '.join(names))
        self.caption.ToolTip=self.caption.Text
        self.approve.ToolTip='Положение берётся по центру низа габарита с учётом введённых смещений.'
        self.selected_parts=set()
        self.hidden=set()
        self.invisible=set()
        self.scene=Scene(self,items)
        self.detail=Detail(self)
        self.gap=data.get('gap')
        self.roof.Text=('До горизонтальной кровли под центром %s мм.'%mm(self.gap) if self.gap is not None else 'Проверьте высоту рамы до основания.')
        self.roof.ToolTip='Автоматически учитывается только горизонтальная кровля в текущей модели. Для рамы на перекрытии задайте высоту H вручную.'
        known=[i['mass_kg'] for i in items if i['mass_kg'] is not None]
        self.known=sum(known) if known else None
        self.skipped=any(note.startswith(('Пропущен','Не прочитан')) or 'Часть геометрии' in note for note in data['warnings'])
        self.full=len(known)==len(items)
        self.mass.Text=('Масса выделения %s кг. '%mm(self.known) if self.full else
                        'Масса есть у %d из %d элементов. '%(len(known),len(items)))+'Подробности во вкладке «Выделение».'
        if any('расходятся' in note for note in data['warnings']):
            self.mass.Text=('Учтено %s кг у %d из %d. '%(mm(self.known),len(known),len(items)) if known else '')+'Сверьте разные значения массы во вкладке «Выделение».'
        self.items=items
        self.beam_theme=theme
        self.floorStudy=self.window.FindName('floorStudy')
        self.floorStudy.Click+=self.study_floor
        self.window.FindName('wallStudy').Click+=self.study_wall
        self.window.FindName('spanStudy').Click+=self.study_span
        self.window.FindName('beamStudy').Click+=self.study_beam
        self.describe(0.)
        self.mode.SelectedIndex=0
        self.count.SelectedIndex=0
        self.hand=False
        self.placeable=False
        self.catalog=assembly.catalog()
        self.has62='09370002' in self.scene.assets
        self.active=None
        self.modeKey='H'
        self.edits={}
        self.history=[]
        self.memory={}
        self.config={}
        self.last_preview=None
        self.candidates=[]
        self.choiceKeys=[]
        self.piece.SelectionChanged+=self.part_selected
        self.replace.SelectionChanged+=self.replace_selected
        self.every.Checked+=self.group_checked
        self.every.Unchecked+=self.group_checked
        self.every.ToolTip='Выбрать всю группу. Снимите флажок, чтобы оставить только текущую деталь.'
        self.piece.ToolTip='В 3D Shift + щелчок выбирает всю группу. Ctrl + щелчок добавляет или исключает деталь.'
        self.surface.SelectionChanged+=self.changed
        self.undo.Click+=self.revert
        self.clearEdits.Click+=self.original
        self.hidePart.Click+=self.hide_selected
        self.showPart.Click+=self.show_all
        self.excludePart.Click+=self.exclude_selected
        self.restorePart.Click+=self.restore
        self.fourFeet.Click+=self.compact
        self.mode.SelectionChanged+=self.switch
        self.custom.Click+=self.find_best
        self.turn.Click+=self.rotate
        self.reset.Click+=self.defaults
        self.window.FindName('expandBill').Click+=self.inspect_bill
        self.bill_panel=BillPanel(self.window.FindName('billHost'),self.scene.assets)
        self.redBeams.Checked+=self.palette_changed
        self.redBeams.Unchecked+=self.palette_changed
        self.tabs.SelectionChanged+=self.bill_tab
        self.makeSchedule.Click+=self.schedule
        self.applyFrame.Click+=self.accept
        self.cancelFrame.Click+=self.close
        for ctrl in (self.len,self.wid,self.hei,self.dx,self.dy,self.dz,self.load):ctrl.TextChanged+=self.changed
        self.card.SelectionChanged+=self.select
        self.count.SelectionChanged+=self.changed
        self.approve.Checked+=self.enable
        self.approve.Unchecked+=self.enable
        self.defaults()
    def study_floor(self,*args):
        if self.busy or self.timer.IsEnabled or not self.layout:return
        from System.Windows import MessageBox
        try:
            from .floor_window import FloorWindow
            data=self.data
            if any('воздуховод' in t['kind'].lower() or 'труб' in t['kind'].lower() for t in self.items):
                from pyrevit import revit
                from .cantilever import enrich
                data=enrich(data,revit.doc)
            FloorWindow(self,data).window.ShowDialog()
        except Exception as exc:
            MessageBox.Show(self.window, 'Не удалось открыть расчёт напольной рамы. '+unicode(exc), 'Рама')

    def study_wall(self,*args):
        from System.Windows import MessageBox
        try:
            from .cantilever_window import show
            manual=assembly.mass_value(self.known,self.load.Text.strip())[1] or None
            show(self.window,dict(self.data,manual_load_kg=manual,selection_size_mm=self.sizes),self.beam_theme)
        except Exception as exc:
            MessageBox.Show(self.window, 'Не удалось открыть консоли. '+unicode(exc), 'Рама')

    def study_span(self,*args):
        from System.Windows import MessageBox
        try:
            from pyrevit import revit
            from .span_window import preview
            preview(revit.doc, self.data, self.beam_theme, owner=self.window)
        except Exception as exc:
            MessageBox.Show(self.window, 'Не удалось построить подвесы. '+unicode(exc), 'Рама')

    def study_beam(self,*args):
        from System.Windows import MessageBox
        try:
            from pyrevit import revit
            from .beam_network import discover
            from .beam_window import BeamWindow
            rows, note = discover(revit.doc, self.items)
            if not rows:
                MessageBox.Show(self.window, 'Нет доступных источников нагрузки. '+note, 'Рама')
                return
            if self.skipped:
                note += ' Часть выделения пропущена.'
            viewer = BeamWindow(rows, note, self.beam_theme, self.window)
            viewer.window.ShowDialog()
        except Exception as exc:
            MessageBox.Show(self.window, 'Не удалось открыть эпюры. '+unicode(exc), 'Рама')

    def describe(self,dz):
        rows=[]
        for it in self.items:
            gap=it['bounds'][2]-dz
            height=('Низ выше рамы на %s мм'%mm(gap) if gap>.05 else
                    'Низ ниже верха рамы на %s мм'%mm(-gap) if gap<-.05 else 'На уровне верха рамы')
            rows.append('%s · %s\n%s\n%s   ·   %s'%(it['id'],it['kind'],it['name'],height,
                        mm(it['mass_kg'])+' кг' if it['mass_kg'] else 'проверить массу'))
        self.list.Text='\n\n'.join(['По вертикали относительно верха рамы. Точки контакта и опорные площадки не определены.']+rows+self.data['warnings'])
    def stop(self,*args):
        self.timer.Stop()
        self.timer.Tick-=self.redraw
    def close(self,*args):
        self.window.Close()
    def enable(self,*args):
        self.applyFrame.IsEnabled=(not self.billTab.IsSelected and self.hand and self.placeable and not self.edits and not self.invisible and not self.detail.opened() and self.data.get('ready',True)
            and self.layout is not None and self.approve.Visibility==Visibility.Visible
            and bool(self.approve.IsChecked) and not self.timer.IsEnabled
            and not self.scene.tools.active())
    def inspect_bill(self,*args):
        if not self.layout or not self.bill_panel.payload or self.timer.IsEnabled:return
        from .sheet_ui import inspect
        inspect(self.headline.Text,self.bill_panel.payload,WindowInteropHelper(self.window).Handle,
                self.bill_panel.b_rows.SelectedIndex)
    def palette_changed(self,*args):
        # Colour only. Preserve the current selection, camera, approved geometry and quantities.
        if self.busy or self.timer.IsEnabled or not self.layout:return
        self.scene.redraw(self.layout)
        panel=self.bill_panel
        if panel.payload:
            panel.payload['red_beams']=bool(self.redBeams.IsChecked)
            panel.index=-2
            panel.default=None
            if self.billTab.IsSelected:panel.show()
        self.detail.refresh()
    def bill_tab(self,s,e):
        if e.OriginalSource==self.tabs and self.billTab.IsSelected and self.layout:
            self.bill_panel.show()
    def schedule(self,*args):
        if (self.busy or not self.billTab.IsSelected or not self.makeSchedule.IsEnabled
                or self.result is not None or not self.layout or self.timer.IsEnabled
                or self.scene.tools.active() or self.data.get('read_only')):return
        try:
            payload=schedule_data.build(self.config,self.layout,self.data,bool(self.edits),bool(self.redBeams.IsChecked))
            payload['illustrated']=bool(self.window.FindName('illustrate').IsChecked)
            if not payload.get('rows'):raise ValueError('В эскизе нет деталей.')
            self.result={'mode':'schedule','payload':payload}
            self.window.Close()
        except Exception as exc:
            self.result=None
            self.message('Не удалось подготовить ведомость. '+unicode(exc),True)
    def accept(self,*args):
        if not self.applyFrame.IsEnabled or self.result is not None:return
        self.result=self.layout
        self.window.Close()
    def _values(self):
        return [readnum(t) for t in (self.len,self.wid,self.hei,self.dx,self.dy,self.dz)]

    def _req(self):
        l,b=self.sizes[:2]
        return (b,l) if self.turn90 else (l,b)

    def _save(self):
        if self.active or self.hand:
            self.memory[self._id()]=(self.edits.copy(),list(self.history))

    def _id(self):
        return self.active['code'] if self.active else 'db'

    def _activate(self,c):
        self.active=c
        self.hidden.clear()
        self.edits,self.history=self.memory.get(self._id(),({},[]))
        self.scene.focus=None
        self.selected_parts.clear()
        self.every.IsChecked=False
        self.fixings.IsChecked=True

    def _direction(self,turned):
        if self.turn90!=turned:
            x,y=self.dx.Text,self.dy.Text
            def rev(a):return a[1:] if a.startswith('-') else '-'+a if a!='0' else a
            self.dx.Text,self.dy.Text=(y,rev(x)) if turned else (rev(y),x)
            self.turn90=turned
        self.turn.Content='Вернуть ориентацию' if self.turn90 else 'Повернуть раму на 90°'

    def _set_size(self,l,b,h):
        # Удерживаем точность высоты по кровле и ручных размеров после отмены.
        self.len.Text,self.wid.Text,self.hei.Text=[('%.9f'%v).rstrip('0').rstrip('.').replace('.',',') for v in (l,b,h)]

    def _rank(self,cs,h):
        try:mass,_=assembly.mass_value(self.known,self.load.Text.strip())
        except ValueError:mass=self.known or 0.
        surface=self.surface.SelectedIndex
        l,b=self._req()
        if self.modeKey=='H':l,b=profile_stock.automatic(l,b)
        return assembly.order(cs,l,b,h,mass,surface,self.has62)

    def _fill(self,series,c=None,by_user=False):
        self._save()
        self.modeKey=series
        self.mode.SelectedIndex=('H','db','L','S','N').index(series)
        self.hand=series=='db'
        self.byCard.Visibility=vis(not self.hand)
        self.byHand.Visibility=self.applyFrame.Visibility=vis(self.hand)
        self.dimensionLabel.Text='Размеры рамы, мм' if series in ('db','H') else 'Длины балок и высота, мм'
        self.len.IsEnabled=self.wid.IsEnabled=series in ('db','H')
        self.len.ToolTip=self.wid.ToolTip=('Автоматически вверх до 5 мм. Ручные значения сохраняются.' if self.len.IsEnabled else 'Размер задан картой.')
        self.hei.IsEnabled=series!='N'
        self.hei.ToolTip=('По карте 700 мм. При увеличении высоты пересчитаем стойки. Нагрузку нужно проверить заново.'
                          if series=='H' else 'Высота задана профилями.' if series=='N' else 'Высота рамы в миллиметрах.')
        self.reason.Text=''
        self.card.Items.Clear()
        self.cards=[]
        l,b=self._req()
        if self.hand:
            self._activate(None)
            l,b=profile_stock.automatic(l,b,(480.,399.))
            self._set_size(l,b,self.gap if self.gap and self.gap>88.5 else 1000.)
            return
        cs=[p for p in self.catalog if p['series']==series]
        target=self.gap if self.gap and self.gap>0 else 700. if series=='H' else cs[0]['height']
        self.cards=self._rank(cs,target)
        for p in self.cards:
            self.card.Items.Add('%s · %d оп. · %d кг'%(p['code'],p['supports'],p['load_kg']))
        self.card.SelectedIndex=self.cards.index(c) if c else 0
        self._put_card(self.cards[self.card.SelectedIndex],target)

    def _put_card(self,c,h):
        self._activate(c)
        l,b=self._req()
        if not assembly.extended_posts(c,h):
            h=min(c['height_max'],max(c['height_min'],h))
        if self.modeKey=='H':
            lm,bm=assembly.h_min(c['supports']//2)
            if self.edits.get('_compact'):lm,bm=assembly.h_min(2)
            l,b=profile_stock.h_size(l,b,(lm,bm))
            l,b=min(c['length'],l),min(c['width'],b)
        else:
            l,b=c['length'],c['width']
        self._set_size(l,b,h)

    def _best(self,h):
        mass,_=assembly.mass_value(self.known,self.load.Text.strip())
        surface=self.surface.SelectedIndex
        opts=[]
        for turn in (False,True):
            l,b=self.sizes[:2]
            if turn:l,b=b,l
            for c in self.catalog:
                if c.get('blocked'):continue
                a,z=profile_stock.automatic(l,b) if c['series']=='H' else (l,b)
                issues=assembly.rate(c,a,z,h,mass,surface,self.has62)
                if issues:continue
                if c['series']=='H':
                    lm,bm=assembly.h_min(c['supports']//2)
                    al,ab=profile_stock.h_size(l,b,(lm,bm))
                    grow=max(0.,al-l)+max(0.,ab-b)
                else:
                    # В L, S и N длины профилей фиксированы. Сравниваем вылеты
                    # фактических рам, иначе рама 4 м обгоняет H под блок 939 мм.
                    size=assembly.series.build(c,h,self.has62)
                    if size['blocked']:continue
                    grow=max(0.,size['length']-l)+max(0.,size['width']-b)
                opts.append(((grow,c['length']*c['width'],c['supports'],c['load_kg'],l<b,turn),turn,c))
        if not opts:return None
        return min(opts,key=lambda x:x[0])[1:]

    def defaults(self,*args):
        self.busy=True
        try:
            self.turn90=False
            self.dx.Text=self.dy.Text=self.dz.Text='0'
            self.load.Text=''
            self.count.SelectedIndex=0
            self.edits={}
            self.history=[]
            self.hidden.clear()
            self.memory={}
            if self.hand:
                self._direction(False)
                self._fill('db')
            else:
                h=self.gap if self.gap and self.gap>0 else 700.
                option=self._best(h)
                turn,c=option or (self.sizes[0]<self.sizes[1],None)
                self._direction(turn)
                self._fill(c['series'] if c else 'H',c)
        finally:self.busy=False
        self.redraw()

    @guarded
    def find_best(self,*args):
        h=readnum(self.hei)
        if self.modeKey=='N' and self.active:h=self.active['height']
        opt=self._best(h)
        if not opt:
            self.message('Для текущей высоты, габарита и нагрузки подходящей карты нет. Текущий эскиз сохранён.',True)
            return
        turn,c=opt
        self.busy=True
        try:
            self._direction(turn)
            self.dx.Text=self.dy.Text=self.dz.Text='0'
            self._fill(c['series'],c)
            self.memory.pop(c['code'],None)
            self._put_card(c,h)
        finally:self.busy=False
        self.redraw()

    @guarded
    def switch(self,*args):
        self.busy=True
        try:self._fill(('H','db','L','S','N')[self.mode.SelectedIndex])
        finally:self.busy=False
        self.redraw()

    @guarded
    def rotate(self,*args):
        if self.modeKey=='H':
            h=readnum(self.hei)
            if h<self.active['height_min'] or not self.layout:
                self.redraw()
                if not self.layout:return
        self.busy=True
        try:
            self._direction(not self.turn90)
            if self.hand:
                self.len.Text,self.wid.Text=self.wid.Text,self.len.Text
            elif self.modeKey=='H':
                cs=self._rank(self.cards,h)
                l,b=profile_stock.automatic(*self._req())
                # При развороте не ужимаем четыре подошвы до ширины блока.
                c=self.active if self.edits.get('_compact') and assembly.h_min(2)[0]<=l<=self.active['length'] and 339<=b<=self.active['width'] else next((v for v in cs if v['length']>=l and v['width']>=b and
                        l>=assembly.h_min(v['supports']//2)[0] and b>=339),None)
                if c:
                    self._save()
                    self.card.SelectedIndex=self.cards.index(c)
                    self._put_card(c,h)
                else:
                    self._direction(not self.turn90)
                    self.message('Поворот отменён. Поперёк этого оборудования нет подходящей карты H без пересечения опор.',True)
                    return
        finally:self.busy=False
        self.redraw()

    def changed(self,*args):
        if self.busy:return
        if args and args[0]==self.count and self.hand:
            # Индексы траверс db перестраиваются при смене их числа.
            self.hidden=set(k for k in self.hidden if not k.startswith('cross'))
            def retained(changes):
                d=dict((k,v) for k,v in changes.items() if not k.startswith('cross'))
                excluded=set(k for k in d.pop('_excluded',()) if not k.startswith('cross'))
                if excluded:d['_excluded']=excluded
                return d
            self.edits=retained(self.edits)
            self.history=[]
            self.selected_parts.clear()
            self.scene.focus=None
        self.layout=None
        self.floorStudy.IsEnabled=False
        self.window.FindName('expandBill').IsEnabled=False
        self.makeSchedule.IsEnabled=False
        self.approve.IsChecked=False
        self.applyFrame.IsEnabled=False
        self.partBox.IsEnabled=False
        self.scene.tools.clear()
        self.timer.Stop()
        self.timer.Start()

    @guarded
    def select(self,*args):
        i=self.card.SelectedIndex
        if i<0:return
        self.busy=True
        try:
            self._save()
            try:h=readnum(self.hei)
            except ValueError:h=self.cards[i]['height']
            self._put_card(self.cards[i],h)
        finally:self.busy=False
        self.redraw()

    def dimension_issue(self,l,b,h,edits):
        c=self.active
        if not c:return ''
        if self.modeKey=='H' and h<c['height_min']:
            return 'Для серии H задайте высоту от %d мм. Для меньшей высоты выберите другую серию или раму db.'%c['height_min']
        if not assembly.extended_posts(c,h) and not c['height_min']<=h<=c['height_max']:
            return 'Высота для этой карты · %d–%d мм.'%(c['height_min'],c['height_max']) if c['height_min']!=c['height_max'] else 'Высота по карте %d мм.'%c['height']
        if self.modeKey=='H':
            if l>c['length'] or b>c['width']:return 'Размеры превышают посадку карты. Выберите другую карту.'
            lm,bm=assembly.h_min(2 if edits.get('_excluded') else c['supports']//2)
            if l<lm or b<bm:return 'Подошвы пересекутся. Для %d опор нужны L ≥ %s и B ≥ %s мм.'%(c['supports'],mm(lm),mm(bm))
        return ''

    def message(self,msg,error=False):
        self.notice.Background=color(255,235,229) if error else color(255,247,226)
        self.loadInfo.Foreground=color(158,46,16) if error else color(112,73,18)
        self.loadInfo.Text=msg
        self.loadInfo.ToolTip=msg

    def redraw(self,*args,**kw):
        if self.busy:return
        self.timer.Stop()
        self.scene.tools.end_interaction()
        self.busy=True
        self.layout=None
        self.placeable=False
        self.approve.IsChecked=False
        self.approve.Visibility=vis(False)
        self.applyFrame.IsEnabled=False
        self.summary.Text=self.subtitle.Text=self.parts.Text=self.footer.Text=self.reason.Text=''
        self.partBox.IsEnabled=False
        self.fourFeet.IsEnabled=False
        self.floorStudy.IsEnabled=False
        self.window.FindName('expandBill').IsEnabled=False
        self.makeSchedule.IsEnabled=False
        self.bill_panel.reset()
        self.scheduleHint.Text='Проверьте размеры и состав рамы.'
        try:
            self.calc()
            self.fixings.Visibility=vis(any(p['role']=='fix' for p in self.config['items']))
            self.visibility()
            self.last_preview=None
            self.scene.redraw(self.layout)
            self.last_preview=(self._id(),self.turn90,self.layout[:3])
            self.piece.Items.Clear()
            self.candidates=[p for p in self.config['items'] if p['id'] not in self.invisible]
            for p in self.candidates:self.piece.Items.Add(assembly.label(p))
            self.partBox.IsEnabled=True
            self.undo.IsEnabled=bool(self.history)
            self.clearEdits.IsEnabled=bool(self.edits)
            self.pick(self.scene.focus,'restore')
            self.window.FindName('expandBill').IsEnabled=True
            self.floorStudy.IsEnabled=True
            self.makeSchedule.IsEnabled=not self.data.get('read_only',False)
            self.scheduleHint.Text=('Проект открыт только для чтения.' if self.data.get('read_only') else
                'Рама изменена. Ведомость предварительная.' if self.bill_panel.payload['modified'] else
                'Предварительная ведомость этой рамы')
        except Exception as exc:
            self.layout=None
            self.placeable=False
            self.fixings.Visibility=vis(False)
            self.approve.Visibility=vis(False)
            self.partBox.IsEnabled=False
            self.fourFeet.IsEnabled=self.modeKey=='H' and self.active is not None
            self.candidates=[]
            self.piece.Items.Clear()
            self.replace.Items.Clear()
            self.partInfo.Text='Исправьте размеры или выберите другую карту.'
            self.headline.Text='Проверьте компоновку'
            self.message(unicode(exc),True)
            self.parts.Text=unicode(exc)
            self.footer.Text='Размещение недоступно.'
            # В процессе ввода (например, «9», «95», «950») оставляем
            # последнюю картинку, но без действующего расчёта или экспорта.
            self.auto=False
            self.floorStudy.IsEnabled=self.makeSchedule.IsEnabled=False
            self.window.FindName('expandBill').IsEnabled=False
            self.bill_panel.reset()
            if isinstance(exc,ValueError) and self.last_preview and self.last_preview[:2]==(self._id(),self.turn90):
                self.headline.Text='Предыдущий эскиз   ·   %s × %s × %s мм'%tuple(mm(v) for v in self.last_preview[2])
                self.footer.Text='Завершите ввод. Расчёт, ведомость и размещение временно недоступны.'
                self.scene.tools.clear()
            else:
                self.last_preview=None
                self.scene.redraw(None)
        finally:self.busy=False
        if self.layout and self.billTab.IsSelected:self.bill_panel.show()
        self.detail.refresh()

    def _build(self,overrides,dims=None):
        l,b,h=dims if dims is not None else self._values()[:3]
        c=self.active
        if min(l,b,h)<=0:raise ValueError('Размеры рамы должны быть больше нуля.')
        if c and c.get('blocked'):raise ValueError(c['warning'])
        if c and self.modeKey=='N':h=c['height']
        issue=self.dimension_issue(l,b,h,overrides)
        if issue:raise ValueError(issue)
        n=c['supports']//2 if c else self.count.SelectedIndex+2
        data=assembly.make(l,b,h,n,c,self.has62,bool(overrides.get('_excluded')))
        data.setdefault('height',h)
        return assembly.edit(data,c,overrides,self.scene.assets)

    def calc(self):
        l,b,h,dx,dy,dz=self._values()
        c=self.active
        total,load=assembly.mass_value(self.known,self.load.Text.strip())
        self.config=self._build(self.edits)
        config=self.config
        pieces=config['items']
        l,b,h=config['length'],config['width'],config['height']
        if self.modeKey in ('N','S','L'):self._set_size(l,b,h)
        self.describe(dz)
        schedule_data.renumber(pieces)
        n=c['supports']//2 if c else self.count.SelectedIndex+2
        self.layout=(l,b,h,n,dx,dy,dz,90 if self.turn90 else 0,c)
        extended=assembly.extended_posts(c,h)
        modified=bool(self.edits or extended)
        self.auto=False
        bases=[p['key'] for p in pieces if p['role']=='base']
        roof=self.surface.SelectedIndex
        cap=assembly.support_limit(bases,roof) if bases else None
        force=total*.00980665
        warnings=[]
        notes=[]
        checks=[]
        if self.modeKey in ('db','H') and not profile_stock.stepped(l,b):
            notes.append('L или B не кратны 5 мм. Ручной размер сохранён.')
        if profile_stock.differs(c,l,b):
            notes.append(profile_stock.SPAN_NOTE)
        checks.append('Заготовка до 6000 мм. Допустимый пролёт проверяют отдельно.')
        if load and self.known and load<self.known:
            warnings.append('Расчётная нагрузка меньше известной массы %s кг.'%mm(self.known))
        if not self.full:
            notes.append('Масса известна частично.' if self.known else 'Масса не задана.')
        if config.get('stepped'):
            warnings.append('Разный верх балок. Проверьте контакт с оборудованием.')
        if config.get('changed_section'):
            notes.append('Крепёж скрыт до подбора под новое сечение.')
        elif any(p['key']=='saddle62' for p in pieces):
            notes.append('Скоба 61 мм при профиле 62 мм. Сверьте посадку.')
        if self.skipped:warnings.append('Часть выделения пропущена.')
        if extended:notes.insert(0,'Высота %s мм вместо %s мм. Проверьте стойки, связи и крепления.'%(mm(h),mm(c['height'])))
        elif self.edits:notes.insert(0,'Состав изменён. Нужен новый расчёт.')
        elif self.hand:notes.insert(0,'Для рамы db нет паспортного предела нагрузки.')
        if c:
            req_l,req_b=self._req()
            issue=assembly.rate(c,req_l,req_b,c['height'] if self.modeKey=='N' else h,total,roof,self.has62)
            if 'Мала посадка' in issue or (self.modeKey=='H' and (req_l>l+.01 or req_b>b+.01)):
                warnings.append('Габарит выделения больше посадки. Проверьте опирание.')
            if not modified and not profile_stock.differs(c,l,b) and total>c['load_kg']:
                warnings.insert(0,'Нагрузка %s кг выше %s на %s кг.'%(mm(total),'предела карты',mm(total-c['load_kg'])))
            if self.modeKey=='N' and h!=c['height']:
                notes.append('Высота по геометрии %s мм, в карте %d мм.'%(mm(h),c['height']))
            if not modified and not load:notes.append('Для проверки нужна расчётная нагрузка.')
            if not modified and load and not warnings and not profile_stock.differs(c,l,b):notes.append('Сравнение с картой. Проверьте опирание и реакции.')
            self.auto=bool(load and not issue and not warnings and not modified and not profile_stock.differs(c,l,b))
            self.reason.Text='Посадка до %d × %d мм  ·  %d кг по исходной карте'%(c['length'],c['width'],c['load_kg'])
            if modified or profile_stock.differs(c,l,b):self.reason.Text='Индивидуальный эскиз. Нагрузка карты не применяется.'
            elif self.modeKey=='H' and req_l<assembly.h_min(n)[0]:
                self.reason.Text+='\nДлина увеличена из-за шага опор.'
            if c.get('blocks') and not modified:
                self.reason.Text+='\nПример для %d блоков до %d кг каждый.'%(c['blocks'],c['block_mass_kg'])
                if any(it['equipment'] and (it.get('mass_kg') or 0)>c['block_mass_kg'] for it in self.items):
                    warnings.append('Масса блока выше примера в альбоме.')
            self.footer.Text='Предпросмотр. Размещение в Revit доступно для исходной рамы db.'
        if config['omitted']:
            notes.insert(0,'Исключено деталей с крепежом · %d.'%len(config['omitted']))
        if not bases:
            warnings.insert(0,'Сборка без опор. Проверка нагрузки невозможна.')
        elif roof and cap:
            if force>cap:
                warnings.insert(0,'Нагрузка %s кН превышает суммарный ориентир опор %s кН.'%(assembly.mm(force),assembly.mm(cap)))
            checks.append('Сумма ориентиров опор на выбранном основании %s кН. Это не расчёт несущей способности. Реакции опор зависят от распределения нагрузки.'%mm(cap))
        else:notes.append('Уточните основание для проверки опор.')
        if modified:
            self.footer.Text='Сборка изменена. Паспортная нагрузка исходной рамы неприменима. Установка отключена.'
        if self.hand:
            if self.data.get('bundled') and h < frame_solids.MIN_HEIGHT:
                warnings.insert(0,'Для встроенной рамы db нужна высота не менее 275 мм.')
            self.placeable=bool(self.data.get('ready',True) and not self.edits and not warnings)
            self.approve.Visibility=vis(self.placeable)
            if not self.edits:
                self.footer.Text=self.data.get('family_hint') or ('Проверьте опирание в проекте и допустимую нагрузку.' if self.data.get('ready',True) else 'Доступен просмотр.')
        if self.gap is not None and abs(h-dz-self.gap)>.5:
            checks.append('Низ относительно кровли под центром · %s мм.'%mm(self.gap+dz-h))
        bearing=[it for it in self.items if it['equipment'] or 'шумоглуш' in it['name'].lower()]
        delta=max([it['bounds'][2] for it in bearing]+[0.])
        prefix=('На основе '+c['code'] if modified else c['code']) if c else 'Авторская рама db'
        self.headline.Text='%s   ·   %s × %s × %s мм%s'%(prefix,mm(l),mm(b),mm(h),'   ·   Изменена' if modified else '')
        self.subtitle.Text='Опор · %d   ·   Стоек · %d   ·   Траверс · %d'%(len(bases),sum(p['role']=='post' for p in pieces),sum(p['role']=='cross' for p in pieces))
        if config['gap'] is not None:self.subtitle.Text+='   ·   Зазор от %s мм'%mm(config['gap'])
        if delta>.1:self.subtitle.Text+='   ·   Перепад низа %s мм'%mm(delta)
        self.message(' '.join(warnings+notes),bool(warnings))
        self.summary.Text=' '.join(checks+['Проверьте точки опирания оборудования.'])
        self.parts.Text=self.bill(checks,warnings+notes)

    def bill(self,checks,warnings):
        c=self.active
        payload=schedule_data.build(self.config,self.layout,self.data,bool(self.edits),bool(self.redBeams.IsChecked))
        self.bill_panel.load(payload)
        lines=list(payload['notes'])
        relevant=[warning for warning in warnings if not warning.startswith(('Исключено деталей','Состав изменён','Крепёж скрыт'))]
        if relevant or checks:lines+=['']+relevant+checks
        if self.config['omitted']:
            lines+=['','Исключённые детали']
            gone={}
            for p in self.config['omitted']:
                desc=assembly.ROLES[p['role']]+' · '+assembly.stock(p['key'],p,c)
                gone[desc]=gone.get(desc,0)+1
            lines+=['%s — %d шт.'%(k,gone[k]) for k in sorted(gone)]
        if self.config.get('notes'):lines.append(self.config['notes'])
        if c:
            lines+=['','Исходная карта · %s · АТР, с. %d'%(c['code'],c['source_page']),
                    'Для сравнения. Проверьте раскрой и крепёж перед заказом.','']+choices.bom(c)
            if c['series']=='H':
                lines+=['',hardware.notes(c)]
                if c['code']=='РКТ 3015-3600':lines.append('В таблице по 72 болта, гайки и шайбы, в альтернативном образце по 104. Сверьте состав.')
            else:lines.append('Источник · архивная таблица Termoclip 2020 г. Уточните текущую редакцию.')
        return '\n'.join(lines)

    def pick(self,pid,mode='one'):
        previous=self.busy
        self.busy=True
        try:
            index=dict((p['id'],i) for i,p in enumerate(self.candidates))
            if pid not in index:
                pid=None
                self.selected_parts.clear()
                group=set()
            else:
                target=self.candidates[index[pid]]
                group=set(p['id'] for p in self.candidates if p['role']==target['role'] and
                          (p['role']!='fix' or p['original']==target['original']))
                if mode=='group':
                    self.selected_parts=group
                elif mode=='toggle':
                    if self.selected_parts and not self.selected_parts.issubset(group):
                        self.partInfo.Text='Выбрано %d. Для смены группы щёлкните без Ctrl.'%len(self.selected_parts)
                        return
                    if pid in self.selected_parts:
                        self.selected_parts.remove(pid)
                        pid=(self.scene.focus if self.scene.focus in self.selected_parts else
                             next((p['id'] for p in self.candidates if p['id'] in self.selected_parts),None))
                    else:
                        self.selected_parts.add(pid)
                elif mode=='restore':
                    self.selected_parts.intersection_update(group)
                    self.selected_parts.add(pid)
                else:
                    self.selected_parts={pid}
            i=index.get(pid,-1)
            self.piece.SelectedIndex=i
            self.replace.Items.Clear()
            self.choiceKeys=[]
            self.scene.highlight(pid if i>=0 else None)
            self.replace.IsEnabled=False
            self.hidePart.IsEnabled=self.excludePart.IsEnabled=bool(self.selected_parts)
            self.every.IsEnabled=i>=0 and len(group)>1
            self.every.IsChecked=self.every.IsEnabled and self.selected_parts==group
            if i<0:
                self.excludePart.Content='Исключить из состава'
                self.partInfo.Text='Щёлкните по детали в 3D. Shift — вся группа, Ctrl — добавить или снять.'
                self.partInfo.ToolTip=self.piece.ToolTip
                return
            p=self.candidates[i]
            if p['role']=='fix' and not self.fixings.IsChecked:
                self.fixings.IsChecked=True
                self.scene.redraw(self.layout)
            self.choiceKeys=assembly.alternatives(p,self.modeKey,self.scene.assets)
            for k in self.choiceKeys:self.replace.Items.Add(assembly.stock(k,p,self.active))
            chosen=[q for q in self.candidates if q['id'] in self.selected_parts]
            mixed=any(q['key']!=p['key'] for q in chosen)
            if mixed:
                # Для смешанной группы даже позиция первой детали должна вызвать SelectionChanged.
                placeholder=ComboBoxItem()
                placeholder.Content='Разные варианты'
                placeholder.IsEnabled=False
                self.replace.Items.Add(placeholder)
                self.replace.SelectedIndex=len(self.choiceKeys)
            else:
                self.replace.SelectedIndex=self.choiceKeys.index(p['key'])
            can=len(self.choiceKeys)>1
            self.replace.IsEnabled=can
            self.partInfo.Text='Замените деталь в списке «Вариант».' if can else 'У этой детали в библиотеке нет другой совместимой модели.'
            if p['role']=='base':
                a=assembly.BASES[p['key']]
                self.partInfo.Text='На одну опору по таблице · %s кН на мягкой кровле, %s кН на твёрдом основании.'%(mm(a[4]),mm(a[5]))
            elif p['role']=='post':self.partInfo.Text='Меняется длина заготовки. Длина отрезка стойки · %s мм.'%mm(profile_stock.cut(p))
            elif p['role'] in ('cross','long'):self.partInfo.Text='При смене сечения нужно заново подобрать крепёж. Одинаковые балки можно сменить вместе.'
            if mixed:
                self.partInfo.Text='Выберите вариант для всех отмеченных деталей.'
            elif len(chosen)>1 and p['role']=='post':
                self.partInfo.Text='Можно сменить длину заготовки у выбранных стоек.'
            elif len(chosen)>1 and p['role'] in ('cross','long'):
                self.partInfo.Text='При смене сечения заново подберите крепёж.'
            if p['role'] in ('post','base') and self.modeKey!='N':
                self.partInfo.Text='Исключение убирает опору со стойкой и крепежом.'
            elif p['role']=='cross' and any(t.get('station') in self.selected_parts for t in self.candidates):
                self.partInfo.Text='Исключение убирает траверсу вместе с парой опор и крепежом.'
            count=len(constraints.linked(self.config['items'],self.selected_parts,True))
            self.excludePart.Content='Исключить из состава (%d)'%count
            self.excludePart.ToolTip='Всего с зависимыми деталями · %d. Вернуть можно через «Назад».'%count
            self.partInfo.Text='Выбрано %d из %d  ·  '%(len(chosen),len(group))+self.partInfo.Text
            self.partInfo.ToolTip=self.partInfo.Text+'\n'+self.piece.ToolTip
        finally:self.busy=previous

    @guarded
    def group_checked(self,*args):
        if self.scene.focus is not None:
            self.pick(self.scene.focus,'group' if self.every.IsChecked else 'one')

    @guarded
    def part_selected(self,*args):
        i=self.piece.SelectedIndex
        if i>=0:self.pick(self.candidates[i]['id'])

    @guarded
    def replace_selected(self,*args):
        i=self.piece.SelectedIndex
        j=self.replace.SelectedIndex
        if min(i,j)<0 or j>=len(self.choiceKeys) or not self.layout:return
        target=self.candidates[i]
        key=self.choiceKeys[j]
        changes=dict(self.edits)
        for p in self.candidates:
            if p['id'] in self.selected_parts:
                if key==p['original']:changes.pop(p['id'],None)
                else:changes[p['id']]=key
        if changes==self.edits:return
        self.commit_changes(changes)

    def visibility(self):
        items=self.config['items']
        self.invisible=constraints.linked(items,self.hidden)
        self.showPart.IsEnabled=bool(self.invisible) or not self.fixings.IsChecked
        self.showPart.Content='Показать всё (%d)'%len(self.invisible) if self.invisible else 'Показать всё'
        self.restorePart.IsEnabled=bool(self.config['omitted'])
        self.fourFeet.Visibility=vis(self.modeKey=='H')
        self.fourFeet.IsEnabled=self.modeKey=='H' and (not self.edits.get('_compact') or len([p for p in items if p['role']=='base'])!=4)
        if self.invisible:
            self.subtitle.Text+='   ·   Скрыто в 3D · %d'%len(self.invisible)
            if self.hand and not self.edits:
                self.footer.Text='Скрытие действует только в 3D. Перед размещением нажмите «Показать всё».'
                self.approve.Visibility=vis(False)

    def commit_changes(self,changes,dims=None):
        try:
            self._build(changes,dims)
        except Exception as exc:
            self.pick(self.scene.focus,'restore')
            self.message('Изменение отменено. '+unicode(exc),True)
            return
        self.history.append((self.edits,self._values()[:3] if dims is not None else None))
        self.edits=changes
        if dims is not None:
            self.busy=True
            try:self._set_size(*dims)
            finally:self.busy=False
        self.redraw(keep=True)

    @guarded
    def hide_selected(self,*args):
        if not self.layout or not self.selected_parts:return
        self.hidden.update(self.selected_parts)
        self.pick(None)
        self.redraw(keep=True)

    @guarded
    def show_all(self,*args):
        self.hidden.clear()
        self.fixings.IsChecked=True
        self.redraw(keep=True)

    @guarded
    def exclude_selected(self,*args):
        if not self.layout or not self.selected_parts:return
        changes=dict(self.edits)
        changes['_excluded']=set(changes.get('_excluded',()))|self.selected_parts
        self.commit_changes(changes)

    @guarded
    def compact(self,*args):
        if self.modeKey!='H' or not self.active:return
        l,b=self._req()
        c=self.active
        if l>c['length'] or b>c['width']:
            self.message('Посадка больше выбранной карты. Выберите более длинную или широкую раму.',True)
            return
        m=assembly.h_min(2)
        l,b=profile_stock.automatic(l,b,m)
        dims=(l,b,readnum(self.hei))
        changes=dict(self.edits)
        # Возвращаем ранее исключённые крайние стойки и обе продольные балки.
        if not self.layout:
            self.busy=True
            try:self._set_size(*self.restore_dims())
            finally:self.busy=False
            self.redraw()
            if not self.layout:return
        changes['_excluded']=constraints.middle(self.config['all_items'])
        changes['_compact']=True
        self.commit_changes(changes,dims)

    def restore_dims(self):
        l,b,h=self._values()[:3]
        if self.modeKey=='H':
            lm,bm=assembly.h_min(self.active['supports']//2)
            if l<lm:l=profile_stock.ceil5(lm+20)
            if b<bm:b=profile_stock.ceil5(bm+20)
        return l,b,h

    @guarded
    def restore(self,*args):
        changes=dict(self.edits)
        changes.pop('_excluded',None)
        changes.pop('_compact',None)
        self.commit_changes(changes,self.restore_dims())

    @guarded
    def revert(self,*args):
        if self.history:
            edits,dims=self.history[-1]
            try:
                self._build(edits,dims)
            except Exception as exc:
                self.message('Невозможно вернуть состояние. '+unicode(exc),True)
                return
            self.history.pop()
            self.edits=edits
            if dims is None:dims=self._values()[:3]
            self.busy=True
            try:self._set_size(*dims)
            finally:self.busy=False
            self.redraw(keep=True)

    @guarded
    def original(self,*args):
        if self.edits:self.commit_changes({},self.restore_dims())
