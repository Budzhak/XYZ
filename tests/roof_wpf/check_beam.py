# -*- coding: utf-8 -*-
from __future__ import print_function, unicode_literals
import os
import sys
from System import Uri
from System.Windows import Visibility, RoutedEventArgs
from xyz_roof import beam_readout
from xyz_roof.beam_window import BeamWindow


def check_window():
    lib = next(p for p in sys.path if os.path.isfile(os.path.join(p, 'xyz_roof', 'controller.py')))
    theme = Uri(os.path.join(lib,'xyz_xaml','Theme.xaml')).AbsoluteUri
    samples = [dict(id='23', name='Установка', mass_kg=125., selected=True),
               dict(id='87', name='Воздуховод', via='23', selected=False, mass_kg=None, run_mm=1500.)]
    v = BeamWindow(samples, 'Проверка', theme)
    try:
        assert len(v.result['pending']) == 2, v.status.Text
        assert 'только собственный вес' in v.status.Text
        unit, extra = v.rows
        v.unresolved.IsChecked = True
        unit.mode.SelectedIndex = 2
        assert not v.unresolved.IsChecked and unit.view.Visibility == Visibility.Visible
        assert unit.mass.Text == '125'
        for ctrl in (unit.mass, unit.per_m, unit.share, unit.force, unit.x1, unit.x2, unit.cg,
                     unit.info, unit.ident, v.props, v.profile, v.span, v.rise, v.reach, v.tie, v.found):
            assert ctrl.ToolTip, ctrl.Name
        assert v.result is None and not v.plot.Children.Count
        unit.share.Text = '50'
        unit.x1.Text = '655,5'
        unit.x2.Text = '1704,5'
        unit.cg.Text = '1180'
        assert v.result['pending'] == ['87'], v.status.Text
        assert any('23 · Установка' in unicode(obj.ToolTip) for obj in v.plot.Children if obj.ToolTip)
        moment = v.result['max_abs_m_knm']
        extra.mode.SelectedIndex = 3
        extra.force.Text, extra.x1.Text = '0,15', '1690'
        assert v.result['max_abs_m_knm'] > moment
        assert v.result['pending'] == []
        assert 'кгс' in unit.answer.ToolTip and 'кгс' in extra.answer.ToolTip
        assert '62,5 кг' in unit.answer.ToolTip and 'кгс' in v.forces.ToolTip
        assert 'опорах' in v.total.ToolTip and 'МПа' in v.status.ToolTip
        assert 'кгс кгс' not in v.forces.Text
        v.search.Text = 'Установка'
        assert extra.view.Visibility == Visibility.Collapsed
        assert len(v.result['extra_loads']) == 3
        v.search.Text = ''
        extra.mode.SelectedIndex = 1
        assert abs(v.result['max_abs_m_knm'] - moment) < 1.e-8
        v.left.IsChecked = v.right.IsChecked = True
        v.right.RaiseEvent(RoutedEventArgs(v.right.ClickEvent))
        assert max(v.result['uplift_kn']) > 1.e-8 and v.result['stress_mpa'] < 160.
        assert v.result['max_abs_deflection_mm'] < v.result['span_mm']/200.
        assert 'Отрыв' in v.status.Text and 'Не проходит' in v.total.Text
        assert 'Тяга' in v.forces.Text and 'из стены' in v.forces.Text and 'вверх' in v.forces.Text
        assert 'отрыв' in v.status.ToolTip and 'Предел по профилю' not in v.status.Text
        assert 'Не проходит' in beam_readout.prepare(v.result, [row.values_dict() for row in v.rows])['status']
        v.profile.SelectedIndex = 2
        assert v.result['area_mm2'] == 257.
        v.reach.Text = '1250'
        assert not v.plot.Children.Count and v.result is None and not v.forces.Text
        assert not v.forces.ToolTip and not v.total.ToolTip and not unit.answer.ToolTip
        v.reach.Text = '450'
        assert v.result is not None
        unit.cg.Text = '1720'
        assert v.result is None and not v.plot.Children.Count
        unit.cg.Text = '1490'
        assert v.result['extra_loads'][1][1] > v.result['extra_loads'][0][1]
        v.append()
        v.rows[0].force.Text = '0,1'
        v.rows[0].x1.Text = '320'
        assert len(v.result['extra_loads']) == 3
        assert v.result['total_load_kn'] > .71
        v.rows[0].drop()
        assert len(v.rows) == 2
        extra.mode.SelectedIndex = 4
        extra.per_m.Text, extra.share.Text = '6', '50'
        assert '9 кг на участке' in extra.answer.Text
        assert abs(v.result['applied_kn'] - 67.*.00981) < 1.e-7
        assert samples[0]['mass_kg'] == 125.
        v.left.IsChecked = v.right.IsChecked = False
        extra.mode.SelectedIndex = 1
        v.profile.SelectedIndex = 0
        unit.mode.SelectedIndex = 3
        unit.x1.Text = '1150'
        unit.force.Text = '1'
        limit = beam_readout.estimate(v.result)
        assert 200. < limit < 210.
        unit.force.Text = '1000000'
        assert v.result and v.plot.Children.Count and 'Не проходит' in v.total.Text
        assert abs(beam_readout.estimate(v.result) - limit) < 0.001
        unit.x1.Text = '0,0001'
        assert v.result and v.plot.Children.Count and 'Предел не определён' in v.status.Text
        unit.force.Text = '1000001'
        assert v.result is None and not v.plot.Children.Count
        assert not v.request.IsEnabled
    finally:
        v.window.Close()


check_window()
print('OK · схема, нагрузки, поиск, реакции и очистка эпюр')
