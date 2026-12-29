# -*- coding: utf-8 -*-
"""Изолированное окно расчёта одной балки. Не меняет модель и подбор карты."""
from __future__ import unicode_literals
import io
import os

from System.Windows import Visibility, SystemParameters
from System.Windows.Markup import XamlReader
from System.Windows.Controls import ToolTipService
from . import beam_loads as loads
from . import beam_plot, beam_readout


def read(name):
    with io.open(os.path.join(os.path.dirname(__file__), name+'.xaml'), encoding='utf-8-sig') as f:
        return f.read()


def visible(flag):
    return Visibility.Visible if flag else Visibility.Collapsed


def fmt(value):
    return ('%.4f' % value).rstrip('0').rstrip('.').replace('.', ',')


def hint(control, text):
    control.ToolTip = text
    ToolTipService.SetShowDuration(control, 30000)


class Source(object):
    def __init__(self, data, host):
        self.data, self.host = data, host
        self.key = data['id']
        self.view = XamlReader.Parse(host.template)
        for key in ('title ident info ref mode hint values kgBox shareBox forceBox second center '
                    'mass share force x1 x2 cg answer linearBox per_m remove').split():
            setattr(self, key, self.view.FindName(key))
        self.remove.Visibility = visible(data.get('manual'))
        self.remove.Click += self.drop
        self.title.Text = data['name']
        self.ident.Text = ('Выбор · ' if data.get('selected') else '') + self.key
        if data.get('via'):
            self.ident.ToolTip = 'Связь через элемент ' + data['via']
        self.title.ToolTip = self.title.Text
        self.info.Text = data.get('info', '')
        if data.get('mass_kg'):
            self.mass.Text = fmt(data['mass_kg'])
            self.info.Text += ' · %s кг из модели' % self.mass.Text
        self.ref.Text = loads.reference(data)
        self.ref.Visibility = visible(bool(self.ref.Text))
        self.ref.ToolTip = 'Komfovent · Duct Heat Exchangers, KS, стр. 8 / Domekt S, Verso Standard S, стр. 13'
        self.search = ' '.join((self.title.Text, self.key, self.info.Text,
                                self.ref.Text, data.get('via') or '')).lower()
        for mode in (loads.MODES if data.get('run_mm') else loads.MODES[:4]):
            self.mode.Items.Add(mode)
        self.mode.SelectedIndex = 3 if data.get('manual') else 0
        self.mode.SelectionChanged += self.changed
        for key in ('mass', 'share', 'force', 'x1', 'x2', 'cg', 'per_m'):
            getattr(self, key).TextChanged += host.update
        self.changed()

    def drop(self, *args):
        if self.data.get('manual'):
            self.host.rows.remove(self)
            self.host.sources.Children.Remove(self.view)
            self.host.filter()
            self.host.update()

    def changed(self, *args):
        mode = self.mode.SelectedIndex
        self.values.Visibility = visible(mode >= 2)
        self.hint.Visibility = visible(mode < 2)
        self.hint.Text = ('Подвесы не назначены. Вес пока не учтён.' if mode == 0 else
                          'На эту балку нагрузка не передаётся.')
        for ctrl in (self.shareBox, self.second, self.center):
            ctrl.Visibility = visible(mode in (2, 4))
        self.kgBox.Visibility = visible(mode == 2)
        self.linearBox.Visibility = visible(mode == 4)
        self.forceBox.Visibility = visible(mode == 3)
        self.answer.Visibility = visible(mode >= 2)
        if mode >= 2 and self.host.unresolved.IsChecked:
            self.host.unresolved.IsChecked = False
        self.host.filter()
        if mode >= 2 and not self.host.busy:
            self.view.BringIntoView()
        self.host.update()

    def values_dict(self):
        row = dict(id=self.key, name=self.title.Text, mode=self.mode.SelectedIndex)
        row['run_mm'] = self.data.get('run_mm')
        for key in ('mass', 'share', 'force', 'x1', 'x2', 'cg', 'per_m'):
            row[key] = getattr(self, key).Text.strip()
        return row


class BeamWindow(object):
    def __init__(self, rows, scope, theme, owner=None):
        self.window = w = XamlReader.Parse(read('Beam').replace('XYZ_THEME_URI', theme))
        self.template = read('BeamRow')
        if owner is not None:
            w.Owner = owner
        w.Width = min(w.Width, SystemParameters.WorkArea.Width-24)
        w.Height = min(w.Height, SystemParameters.WorkArea.Height-35)
        for key in ('scope search sources found unresolved add profile span left right reach rise '
                    'tie props plot total forces status').split():
            setattr(self, key, w.FindName(key))
        self.request=w.FindName('request')
        self.request.Click+=self._request
        self.rows, self.busy, self.result, self.serial = [], True, None, 0
        self.scope.Text = scope
        for item in loads.PROFILES:
            self.profile.Items.Add(item[0])
        self.profile.SelectedIndex = 0
        self.profile.SelectionChanged += self.update
        for field in (self.span, self.reach, self.rise, self.tie):
            field.TextChanged += self.update
        self.left.Click += self.update
        self.right.Click += self.update
        self.search.TextChanged += self.filter
        self.unresolved.Click += self.filter
        self.add.Click += self.append
        for data in sorted(rows, key=lambda x: (not x['selected'], not loads.reference(x))):
            self.insert(data)
        self.busy = False
        self.filter()
        self.update()

    def insert(self, data, top=False):
        row = Source(data, self)
        index = 0 if top else len(self.rows)
        self.rows.insert(index, row)
        self.sources.Children.Insert(index, row.view)
        return row

    def append(self, *args):
        self.busy = True
        try:
            self.search.Text = ''
            self.unresolved.IsChecked = False
            self.serial += 1
            key = 'Р-%02d' % self.serial
            row = self.insert(dict(id=key, name='Дополнительная реакция',
                                   info='Проверьте, что этот вес не учтён в других строках.',
                                   manual=True), True)
        finally:
            self.busy = False
        self.filter()
        self.update()
        row.force.Focus()
        row.view.BringIntoView()

    def filter(self, *args):
        if self.busy:
            return
        text = self.search.Text.strip().lower()
        count = 0
        for row in self.rows:
            show = text in row.search and (not self.unresolved.IsChecked or row.mode.SelectedIndex == 0)
            row.view.Visibility = visible(show)
            count += int(show)
        self.found.Text = 'Поиск по названию или ID   ·   Видно %d из %d' % (count, len(self.rows))

    def _request(self,*args):
        if not self.result:
            return
        from System.Windows import MessageBox
        try:
            from . import frame_request
            data=beam_readout.prepare(self.result,[row.values_dict() for row in self.rows])
            path=frame_request.save(self.window,data,[('Заданные силы и эпюры',self.plot)])
            if path:
                MessageBox.Show(self.window,'Сохранено локально.\n'+path,'Рама · Без отправки')
        except Exception as exc:
            MessageBox.Show(self.window,unicode(exc),'Рама')

    def update(self, *args):
        if self.busy:
            return
        self.request.IsEnabled=False
        self.result = None
        self.total.Text = self.forces.Text = self.status.Text = ''
        self.plot.Children.Clear()
        self.total.ToolTip = self.forces.ToolTip = self.status.ToolTip = None
        for row in self.rows:
            row.answer.Text = ''
            row.answer.ToolTip = None
        enabled = bool(self.left.IsChecked or self.right.IsChecked)
        for ctrl in (self.reach, self.rise, self.tie):
            ctrl.IsEnabled = enabled
        p = self.profile.SelectedIndex
        name, kg_m, area, inertia, modulus = loads.PROFILES[p]
        self.props.Text = '%s кг/м   ·   Iу %s см⁴   ·   Wу %s см³' % (
            fmt(kg_m), fmt(inertia/1.e4), fmt(modulus/1.e3))
        try:
            r = loads.study([row.values_dict() for row in self.rows], self.span.Text,
                            p, bool(self.left.IsChecked), bool(self.right.IsChecked),
                            self.reach.Text, self.rise.Text, self.tie.Text)
            beam_plot.draw(self.plot, r)
            for row in self.rows:
                pts = r['by_id'][row.key]
                row.answer.Text = '     ·     '.join('%s кН при x = %s мм' % (fmt(f), fmt(x)) for x, f in pts)
                if pts:
                    hint(row.answer, 'На эту балку передаётся ≈ %s кг.\n'%fmt(round(sum(f for x,f in pts)/loads.G,2)) +
                         '\n'.join('В %s мм от левой опоры подвес тянет вниз на %s.'%(
                             fmt(x), beam_readout.v.force(f)) for x,f in pts))
                if row.mode.SelectedIndex == 4:
                    mass = row.data['run_mm'] * loads.number(row.per_m.Text, 'кг/м') / 1000.
                    row.answer.Text = '%s кг на участке   ·   ' % fmt(mass) + row.answer.Text
            self.total.Text,self.forces.Text=beam_readout.text(r)
            self.status.Text = beam_readout.status(r)
            for ctrl,tip in zip((self.total,self.forces,self.status),beam_readout.hints(r)):
                hint(ctrl,tip)
            self.result = r
            self.request.IsEnabled=bool(r['extra_loads'])
        except Exception as exc:
            self.plot.Children.Clear()
            self.total.Text = 'Эпюры не построены'
            if self.search.Text.strip() or self.unresolved.IsChecked:
                self.forces.Text = 'Если строка скрыта, очистите поиск и отключите «Только уточнить».'
            self.status.Text = unicode(exc)
