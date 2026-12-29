# -*- coding: utf-8 -*-
"""Запускать в WPF STA с библиотекой XYZ и локальной темой."""
from __future__ import print_function, unicode_literals
import os
import sys
from System import Uri
from System.Windows import RoutedEventArgs
from xyz_roof.controller import Editor


def click(button):
    button.RaiseEvent(RoutedEventArgs(button.ClickEvent))


def test():
    lib = next(p for p in sys.path if os.path.isfile(os.path.join(p, 'xyz_roof', 'controller.py')))
    theme = Uri(os.path.join(lib,'xyz_xaml','Theme.xaml')).AbsoluteUri
    eq = dict(id=101,name='Unit',mass_kg=215.,kind='Оборудование',equipment=True,
              bounds=[-469.5,-385.5,0.,469.5,385.5,1695.],
              triangles=[[[-469.5,-385.5,0.],[469.5,-385.5,0.],[469.5,385.5,1695.]]])
    manual = Editor(dict(items=[eq],warnings=[],gap=None,ready=False),theme)
    try:
        assert manual.window.Title.startswith('Рама · ')
        assert manual.surface.Items[0].Content == 'Уточнить тип основания'
        assert 'до основания' in manual.roof.Text
        assert 'вручную' in manual.roof.ToolTip
        manual.mode.SelectedIndex=1
        manual.redraw()
        assert manual.hand and not manual.applyFrame.IsEnabled
        manual.data.update(ready=True,bundled=True,family_hint='Автозагрузка XYZ')
        manual.redraw()
        assert 'Автозагрузка XYZ' in manual.footer.Text
        assert not manual.applyFrame.IsEnabled
        manual.approve.IsChecked=True
        manual.enable()
        assert manual.applyFrame.IsEnabled, manual.footer.Text
        manual.hei.Text='270'
        manual.redraw()
        assert not manual.applyFrame.IsEnabled and '275' in manual.loadInfo.Text, manual.loadInfo.Text
    finally:
        manual.window.Close()
    editor = Editor(dict(items=[eq],warnings=[],gap=700.,ready=False),theme)
    try:
        def bases():
            return [p for p in editor.config['items'] if p['role']=='base']
        from xyz_roof import scene, sheet_render
        panel=editor.bill_panel
        from System.Windows.Input import Key
        controls=editor.scene.tools
        def enter(ctrl,key=Key.Return):
            e=type('EditEvent',(object,),dict(Key=key,OriginalSource=ctrl,Handled=False))()
            controls._key(ctrl,e)
            assert e.Handled
        def height(h):
            assert editor.layout and editor.layout[2]==float(h),editor.loadInfo.Text
            assert editor.scene.frame.Children.Count and not editor.auto
            assert panel.payload['modified'] == (h>700 or bool(editor.edits))
            assert next(r for r in panel.payload['rows'] if r['name'].startswith('Стойка'))['length_mm']==h-100
        height(700)
        for h,key in ((950,Key.Return),(1050,Key.Escape),(1100,None)):
            controls.edit=2
            controls.input.Text=str(h)
            if key is None:controls._blur()
            else:enter(controls.input,key)
            height(950 if key==Key.Escape else h)
        for txt in ('','1','12','120','abc','6105'):
            editor.hei.Text=txt
            editor.redraw()
            assert editor.layout is None and not editor.makeSchedule.IsEnabled and not editor.floorStudy.IsEnabled
            assert editor.scene.frame.Children.Count and 'Предыдущий' in editor.headline.Text
        editor.hei.Text='1200'
        enter(editor.hei)
        height(1200)
        editor.compact()
        height(1200)
        editor.rotate()
        height(1200)
        editor.defaults()
        height(700)
        print('PASS height by label, blur, Esc, side typing, stock overflow, BOM and rotate')
        def verify_palette(red):
            assert bool(editor.redBeams.IsChecked)==red
            assert panel.payload['red_beams']==red
            counts={'profile':0,'cap':0}
            for p,mat in zip(editor.scene.drawn,editor.scene.normal):
                c=mat.Brush.Color
                if p['role'] in ('long','cross'):
                    assert (c.R>c.B)==red,p['key']
                    counts['profile']+=1
                if p['key'].startswith(('cap','093790')):
                    assert c.R > 2*c.B,p['key']
                    counts['cap']+=1
            assert min(counts.values())>0
            for p in panel.payload['drawing']:
                if p['role'] in ('long','cross'):
                    tint=sheet_render._tint(p,red)
                    assert (tint[0]>tint[2])==red
                elif p['key'].startswith(('cap','093790')):
                    assert sheet_render._tint(p,red)==scene.CAP
            editor.tabs.SelectedItem=editor.billTab
            assert panel.b_whole.Source and panel.b_exploded.Source
            editor.tabs.SelectedIndex=0
        verify_palette(False)
        editor.redBeams.IsChecked=True
        verify_palette(True)
        editor.redBeams.IsChecked=False
        verify_palette(False)
        print('PASS default steel, red beams, cap accents and refreshed illustrations')
        detail = editor.detail
        editor.tabs.SelectedItem = detail.nodeTab
        assert detail.nodeMenu.Items.Count == 10
        for i in range(detail.nodeMenu.Items.Count):
            detail.nodeMenu.SelectedIndex = i
            assert detail.model.Children.Count > 0, detail.nodeInfo.Text
        editor.tabs.SelectedItem = detail.docTab
        assert detail.sheetMenu.Items.Count == 16
        for i in range(detail.sheetMenu.Items.Count):
            detail.sheetMenu.SelectedIndex = i
            assert detail.webOpen.ToolTip.startswith('https://')
            assert str(detail.webCard.Visibility) == 'Visible'
        print('PASS 10 nodes and 16 linked pages')
        editor.tabs.SelectedIndex = 0
        editor.surface.SelectedIndex=1
        editor.load.Text='1800'
        editor.redraw()
        assert len(bases())==6
        assert 'суммарный ориентир опор' not in editor.loadInfo.Text
        editor.tabs.SelectedItem=editor.billTab
        panel=editor.bill_panel
        assert '157' in panel.b_hint.Text and '217' in panel.b_hint.Text
        assert '09380004' in panel.b_hint.ToolTip
        editor.tabs.SelectedIndex=0
        click(editor.fourFeet)
        assert editor.layout and len(bases())==4
        assert 'суммарный ориентир опор 16 кН' in editor.loadInfo.Text
        assert 'исходной рамы неприменима' in editor.footer.Text
        assert not editor.applyFrame.IsEnabled
        print(editor.loadInfo.Text)
        editor.tabs.SelectedItem=editor.billTab
        assert '108' in panel.b_hint.Text and '217' not in panel.b_hint.Text
        panel.b_rows.SelectedIndex=7
        assert 'Подкос' in panel.b_hint.Text and '4 шт.' in panel.b_hint.Text
        assert panel.b_whole.Source and panel.b_exploded.Source
        editor.tabs.SelectedIndex=0
        editor.surface.SelectedIndex=2
        editor.redraw()
        assert 'суммарный ориентир опор' not in editor.loadInfo.Text
        assert '28 кН' in editor.summary.Text
        editor.commit_changes({'_excluded':set('base%d'%i for i in range(1,7))},(1121.,771.,700.))
        assert not editor.applyFrame.IsEnabled
        if editor.layout:
            print(editor.loadInfo.Text)
            assert not bases() and 'без опор' in editor.loadInfo.Text
        print('PASS 6 bases to 4, both surfaces, quantity warning, selection, 0 bases')
    finally:
        editor.window.Close()


test()