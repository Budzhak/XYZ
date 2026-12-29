# -*- coding: utf-8 -*-
from __future__ import print_function, unicode_literals
import os
import sys
from System import Uri
from xyz_roof.span_window import SpanWindow
from xyz_roof.span_kit_ui import SpanKitWindow


def check_span():
    lib = next(p for p in sys.path if os.path.isfile(os.path.join(p,'xyz_roof','controller.py')))
    theme = Uri(os.path.join(lib,'xyz_xaml','Theme.xaml')).AbsoluteUri
    samples = [dict(id='23', kind='equipment', name='Установка', mass_kg=125.,
                    bounds_mm=[0.,200.,2000.,1100.,900.,2550.]),
               dict(id='87', kind='equipment', name='Второй ярус', mass_kg=None,
                    bounds_mm=[0.,200.,900.,1100.,900.,1300.])]
    v = SpanWindow(samples,theme,dict(low=0.,high=2300.,slab=4400.))
    try:
        assert v.plan and v.plan['blocked'] and v.key=='87', v.status.Text
        kit = SpanKitWindow(v.plan['kit'],theme)
        assert not kit.create.IsEnabled and kit.blocked
        kit.window.Close()
        v._mode('section')
        assert v.plot.Children.Count>30 and v.drawing.Children.Count>20
        v.kg.Text='54,5'
        v.pitch.Text='890'
        v.update()
        # 550-890/2 = 105 mm. The 98 mm saddle + half the 40 mm pad needs 118.
        assert v.plan and any('опорный узел' in q for q in v.plan['blocked']),v.status.Text
        v.pitch.Text='850'
        v.update()
        assert v.plan and not v.plan['blocked'],v.status.Text
        assert v.rise.IsReadOnly and v.tie.IsReadOnly and v.tie.Text=='58'
        v.tieMode.SelectedIndex=1
        assert not v.rise.IsReadOnly and not v.tie.IsReadOnly and v.tie.Text=='80'
        v.tieMode.SelectedIndex=0
        v.reach.Text='Авто'
        v.update()
        assert v.plan['kg']==179.5 and samples[1]['mass_kg'] is None
        v._open_calc()
        assert v.detailsButton.IsEnabled
        v._mode('iso')
        from System.Windows.Input import Mouse,MouseButton,MouseButtonEventArgs
        b2=next(t for t in v.drawing.Children if getattr(t,'Text','')=='Б2')
        evt=MouseButtonEventArgs(Mouse.PrimaryDevice,0,MouseButton.Left)
        evt.RoutedEvent=b2.MouseLeftButtonDownEvent
        b2.RaiseEvent(evt)
        assert v.index==1 and v.mode=='iso' and evt.Handled
        v._rotate()
        assert v.index==1 and v.forceRows.Children.Count>1
        for row in v.forceRows.Children:
            assert all(cell.ToolTip for cell in row.Children)
        assert 'кгс' in v.forceRows.Children[1].Children[3].Text
        v._pick(0,True)
        v._mode('section')
        print('PASS select beam on isometric scene, reverse view, force units and help')
        v.bounds['rod'][2].Text='0,01'
        assert v.pending and not v.detailsButton.IsEnabled
        v.update()
        assert v.plan['kit']['assessment']['state']=='fail' and v.plan['kit']['blocked']
        v.bounds['rod'][2].Text=''
        v.update()
        assert not v.plan['kit']['blocked']
        v.fullWeight.IsChecked=True
        v.update()
        assert v.totals.get('87')==54.5
        v.fullWeight.IsChecked=False
        v.update()
        assert not v.totals
        kit = SpanKitWindow(v.plan['kit'],theme,index=1,exploded=True)
        assert kit.create.IsEnabled and not kit.render_error, v.status.Text
        pos = next(p['pos'] for p in kit.parts if p['kind']=='washer')
        kit._pick(pos)
        assert kit.selected==pos and kit.table.SelectedIndex>=0
        kit._next()
        assert kit.index==0
        kit.nodeChoice.SelectedIndex=1
        assert kit.node and not kit.render_error
        kit.frameMark.Text='ПР/1'
        assert not kit.create.IsEnabled
        kit.frameMark.Text='ПР-05'
        assert kit.create.IsEnabled
        kit.window.Close()
        assert kit.mark is None and kit.draft_mark=='ПР-05'
        v.bounds['rod'][2].Text='10'
        v.update()
        assert v.bounds['rod'][2].Text
        v.profile.SelectedIndex=3
        assert not v.bounds['rod'][2].Text and not v.plan['kit']['assessment']['capacity']
        assert '→' in v.change.Text and '→' in v.threshold.Text,v.status.Text
        v._mode('plan')
        v.select.SelectedIndex=1
        assert v.index==1 and 'Б2' in v.action.Text
        v.pitch.Text='-1'
        v.update()
        assert not v.plan and not v.plot.Children.Count
        v.pitch.Text='850'
        v.update()
        assert v.plan and not v.plan['blocked'],v.status.Text
        v.kg.Text=''
        v.update()
        assert v.plan['unknown']==['87']
        v.inputs['sheet_mm'].Text='-1'
        v.update()
        assert not v.plan and not v.drawing.Children.Count
    finally:
        v.window.Close()


check_span()
print('OK · автоэскиз, ярусы, эпюры, замена профиля, ошибки и сброс')
