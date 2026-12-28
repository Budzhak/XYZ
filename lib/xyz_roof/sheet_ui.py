# -*- coding: utf-8 -*-
"""Один просмотр комплектации для нового эскиза и ведомости, сохранённой в проекте."""
from __future__ import unicode_literals
import io
import os
from System.Windows.Input import Cursors
from System.Windows import (TextWrapping, Window, Visibility, HorizontalAlignment, VerticalAlignment,
    WindowStartupLocation, SystemParameters, GridLength, GridUnitType, TextTrimming, Thickness)
from System.Windows.Controls import (TextBlock, ListBoxItem, Grid, ColumnDefinition,
    ContentControl, DockPanel, Dock, Button)
from System.Windows.Media import SolidColorBrush, Color, FontFamily
from System.Windows.Markup import XamlReader
from System.Windows.Interop import WindowInteropHelper
from . import sheet_render


def _cell_row(values):
    grid=Grid()
    sizes=[(40,False),(2.1,True),(85,False),(1.,True),(55,False),(60,False)]
    for i,(text,(num,flex)) in enumerate(zip(values,sizes)):
        col=ColumnDefinition()
        col.Width=GridLength(num,GridUnitType.Star if flex else GridUnitType.Pixel)
        grid.ColumnDefinitions.Add(col)
        x=TextBlock()
        x.Text=text
        x.TextTrimming=TextTrimming.CharacterEllipsis
        x.ToolTip=text
        x.VerticalAlignment=VerticalAlignment.Center
        x.HorizontalAlignment=HorizontalAlignment.Center if i in (0,4,5) else HorizontalAlignment.Stretch
        x.Margin=Thickness(2,0,3,0)
        Grid.SetColumn(x,i)
        grid.Children.Add(x)
    return grid


class BillPanel(object):
    def __init__(self,host,assets=None):
        with io.open(os.path.join(os.path.dirname(__file__),'BillPanel.xaml'),encoding='utf-8-sig') as f:
            self.panel=XamlReader.Parse(f.read())
        host.Content=self.panel
        for n in ('wholeBox expBox wholeZoom expZoom whole exploded reset hint head rows').split():
            setattr(self,'b_'+n,self.panel.FindName(n))
        if assets:sheet_render.CACHE=assets
        self.b_head.Content=_cell_row(('Поз.','Наименование','Артикул','Узел','Шт.','L, мм'))
        self.b_rows.SelectionChanged+=self._change
        self.b_reset.Click+=self._clear
        self.b_whole.MouseLeftButtonUp+=self.zoom
        self.b_exploded.MouseLeftButtonUp+=self.zoom
        self.b_expZoom.Click+=self.zoom
        self.b_wholeZoom.Click+=self.zoom
        self.large=None
        self.reset()

    def reset(self):
        self.payload=None
        self.b_whole.Source=self.b_exploded.Source=None
        self.b_hint.Text=''
        self.b_rows.Items.Clear()
        self.b_reset.IsEnabled=False
        self.default=None
        self.index=-2

    def zoom(self,s,e):
        single=0 if s==self.b_whole or s==self.b_wholeZoom else 1
        self.large=single if self.large is None else None
        for i,box in enumerate([self.b_wholeBox,self.b_expBox]):
            box.Visibility=Visibility.Visible if self.large in (None,i) else Visibility.Collapsed
            Grid.SetColumn(box,i if self.large is None else 0)
            Grid.SetColumnSpan(box,1 if self.large is None else 2)
        self.b_wholeZoom.Content='Рама в сборе' if self.large is None else 'Рама в сборе   ·   Обе схемы'
        self.b_expZoom.Content='Взрыв-схема' if self.large is None else 'Взрыв-схема   ·   Обе схемы'
        self.panel.RowDefinitions[0].Height=GridLength(1.25 if self.large is None else 3.2,GridUnitType.Star)

    def load(self,payload):
        self.reset()
        self.payload=payload
        self.b_hint.ToolTip='\n'.join(payload.get('notes',())) or None
        for r in payload['rows']:
            length=('%.3f'%r['length_mm']).rstrip('0').rstrip('.').replace('.',',') if r['length_mm'] else '—'
            values=(r['pos'],r['name'],r['sku'] or '—',r['refs'],str(r['qty']),length)
            item=ListBoxItem()
            item.Content=_cell_row(values)
            item.ToolTip='   ·   '.join(x for x in (r['name'],r['refs'],r.get('note')) if x)
            self.b_rows.Items.Add(item)

    def _change(self,*args):
        if self.payload:self.show()

    def _clear(self,*args):
        self.b_rows.SelectedIndex=-1

    def show(self):
        if not self.payload:return
        i=self.b_rows.SelectedIndex
        if self.index==i:return
        data=self.payload
        row=data['rows'][i] if i>=0 else None
        pos=row['pos'] if row else None
        self.b_reset.IsEnabled=bool(row)
        try:
            if row or self.default is None:
                pictures=[sheet_render.preview(data['drawing'],exp,pos,data.get('red_beams',False)) for exp in (False,True)]
                if not row:self.default=pictures
            else:pictures=self.default
            self.b_whole.Source,self.b_exploded.Source=pictures
            self.index=i
            warning=data.get('quantity_warning')
            self.b_hint.Foreground=SolidColorBrush(Color.FromRgb(153,67,0) if warning else Color.FromRgb(49,82,64))
            if row:
                self.b_hint.Text='Поз. %s   ·   %s   ·   %d шт.   ·   %s'%(pos,row['name'],row['qty'],row['refs'])
                if warning:self.b_hint.Text+='   ·   Расхождение с картой'
            elif warning:
                self.b_hint.Text=warning+'   ·   Наведите для сверки'
            else:
                self.b_hint.Text='%d поз.   ·   %d шт.      Выберите строку для подсветки на обеих схемах.'%(
                    len(data['rows']),len(data['drawing']))
        except Exception as exc:
            self.b_whole.Source=self.b_exploded.Source=None
            self.b_hint.Text='Не удалось показать схему. '+unicode(exc)
            self.index=-2


def inspect(title,payload,owner,selected=-1,refresh=False):
    win=Window()
    win.Title=title
    win.FontFamily=FontFamily('Segoe UI')
    win.FontSize=13.
    win.Width=min(1100.,SystemParameters.WorkArea.Width-24)
    win.Height=min(884.,SystemParameters.WorkArea.Height-35)
    win.MinHeight=420.
    win.MinWidth=600.
    if owner is not None:WindowInteropHelper(win).Owner=owner
    win.WindowStartupLocation=WindowStartupLocation.CenterOwner
    panel=DockPanel()
    win.Content=panel
    desc=TextBlock()
    desc.Text=title+'      ·      '+payload['card']+'      ·      Состав на момент формирования'
    desc.FontSize=15.
    desc.Padding=Thickness(14,12,10,12)
    desc.Background=SolidColorBrush(Color.FromRgb(30,42,34))
    desc.Foreground=SolidColorBrush(Color.FromRgb(255,255,255))
    DockPanel.SetDock(desc,Dock.Top)
    panel.Children.Add(desc)
    accepted=[]
    if refresh:
        bar=DockPanel()
        bar.Margin=Thickness(12,5,12,10)
        DockPanel.SetDock(bar,Dock.Bottom)
        panel.Children.Add(bar)
        button=Button()
        button.Content='Обновить схемы в ведомости'
        button.Padding=Thickness(14,7,14,7)
        button.Background=SolidColorBrush(Color.FromRgb(38,112,54))
        button.Foreground=SolidColorBrush(Color.FromRgb(255,255,255))
        button.Cursor=Cursors.Hand
        button.ToolTip='Заменить две иллюстрации по сохранённому составу. Изменения будут видны на всех листах этой ведомости.'
        DockPanel.SetDock(button,Dock.Right)
        bar.Children.Add(button)
        help_text=TextBlock()
        help_text.VerticalAlignment=VerticalAlignment.Center
        help_text.Text='На листе сохранятся все детали без подсветки. Состав и количества останутся прежними.'
        help_text.TextWrapping=TextWrapping.Wrap
        help_text.Margin=Thickness(0,0,10,0)
        bar.Children.Add(help_text)
        def apply(*args):
            accepted.append(True)
            win.Close()
        button.Click+=apply
    host=ContentControl()
    host.HorizontalContentAlignment=HorizontalAlignment.Stretch
    host.VerticalContentAlignment=VerticalAlignment.Stretch
    host.Margin=Thickness(4,4,4,10)
    panel.Children.Add(host)
    bill=BillPanel(host)
    bill.load(payload)
    if 0<=selected<len(payload['rows']):
        bill.b_rows.SelectedIndex=selected
        bill.b_rows.ScrollIntoView(bill.b_rows.SelectedItem)
    bill.show()
    win.ShowDialog()
    return bool(accepted)
