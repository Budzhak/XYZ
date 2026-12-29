# -*- coding: utf-8 -*-
"""Review all hanger components. Only the caller writes to the project."""
from __future__ import unicode_literals
from System.Windows import (Clipboard, GridUnitType, GridLength, SystemParameters, TextAlignment,
                            TextTrimming, TextWrapping, Thickness, VerticalAlignment)
from System.Windows.Media import Brushes
from System.Windows.Controls import (ColumnDefinition, Dock, DockPanel, Grid, ListBoxItem,
                                     StackPanel, TextBlock)
from System.Windows.Markup import XamlReader
from .beam_window import read, visible
from . import span_assembly_view


def _num(value):
    if value is None:
        return '—'
    return ('%.3f' % value).rstrip('0').rstrip('.').replace('.', ',')


def _length(length):
    if not length:
        return '—'
    rounded = int(length + .5)
    return ('≈' if abs(rounded-length) >= .0005 else '') + '%d' % rounded


def _nodes(names):
    if not names:
        return '—'
    if len(names) <= 2:
        return ', '.join(names)
    beams = [s.split(' · ')[0] for s in names]
    if beams == ['Б%d' % (i+1) for i in range(len(names))]:
        return 'Б1–Б%d' % len(names)
    return '%d узл.' % len(names)


def _values(row):
    return (row['pos'], row['name'], _nodes(row.get('nodes')), '%d' % row['qty'],
            _length(row.get('length')), _num(row.get('kg')))


def _line(text, align):
    t = TextBlock()
    t.Text = text
    t.TextAlignment = align
    t.TextWrapping = TextWrapping.NoWrap
    t.TextTrimming = TextTrimming.CharacterEllipsis
    return t


def _cells(values, sku=None, reason=None):
    grid = Grid()
    for i, (text, width) in enumerate(zip(values, (38, 2.25, 1., 38, 56, 61))):
        col = ColumnDefinition()
        col.Width = GridLength(width, GridUnitType.Star if width < 3 else GridUnitType.Pixel)
        grid.ColumnDefinitions.Add(col)
        align = TextAlignment.Center if i == 0 else TextAlignment.Right if i >= 3 else TextAlignment.Left
        item = _line(text, align)
        if i == 1 and (sku or reason):
            group = StackPanel()
            group.Children.Add(item)
            extra = _line('Вне заказа' if reason else 'Арт. ' + sku, align)
            extra.FontSize = 11.
            if reason:
                extra.Foreground = Brushes.SaddleBrown
            else:
                extra.Opacity = .8
            group.Children.Add(extra)
            item = group
        item.VerticalAlignment = VerticalAlignment.Center
        item.Margin = Thickness(4, 0, 4, 0)
        Grid.SetColumn(item, i)
        grid.Children.Add(item)
    return grid


def _problem(mark):
    if not mark:
        return 'Укажите марку рамы.'
    if len(mark) > 40:
        return 'В марке допускается до 40 символов.'
    if mark.startswith('.') or mark.endswith('.'):
        return 'Уберите точку в начале или конце марки.'
    if any(c in '\\:{}[]|;<>?~\x60"/*' or ord(c) < 32 for c in mark):
        return 'В марке есть недопустимые символы.'
    return ''


class SpanCatalogWindow(object):
    """Read the saved kit as-is. The report includes source URLs as plain text."""

    def __init__(self, owner, theme, kit, scope, calculation=False):
        from .span_catalog import report
        self.window = w = XamlReader.Parse(read('SpanCatalog').replace('XYZ_THEME_URI', theme))
        w.Owner = owner
        w.Width = min(w.Width, SystemParameters.WorkArea.Width-24)
        w.Height = min(w.Height, SystemParameters.WorkArea.Height-35)
        self.body, self.hint = w.FindName('body'), w.FindName('hint')
        if calculation:
            from .span_assessment import report
            w.Title = 'Подвесы · Расчёт'
            w.FindName('heading').Text = 'Рама    /    Расчёт подвесов'
        w.FindName('scope').Text = scope
        try:
            self.body.Text = report(kit['assessment'] if calculation else kit)
        except (ValueError, KeyError, TypeError) as exc:
            self.body.Text = 'Не удалось прочитать отчёт. Пересоберите эскиз.'
            self.body.ToolTip = '%s' % exc
            self.hint.Text = 'Ведомость недоступна.'
            w.FindName('copy').IsEnabled = False
        else:
            w.FindName('copy').Click += self._copy

    def _copy(self, *args):
        try:
            Clipboard.SetText(self.body.Text)
            self.hint.Text = 'Текст отчёта скопирован.'
        except Exception:
            self.body.Focus()
            self.body.SelectAll()
            self.hint.Text = 'Буфер обмена недоступен. Нажмите Ctrl+C ещё раз.'


class SpanKitWindow(object):
    """mark stays None unless the user confirms. Retain the browsing state."""

    def __init__(self, kit, theme, owner=None, index=0, mark='ПР-01', exploded=False, node=None, saved=False):
        self.window = w = XamlReader.Parse(read('SpanKit').replace('XYZ_THEME_URI', theme))
        if owner is not None:
            w.Owner = owner
        w.Width = min(w.Width, SystemParameters.WorkArea.Width-24)
        w.Height = min(w.Height, SystemParameters.WorkArea.Height-35)
        for key in ('summary head table reset create frameMark validation blockPanel reasons scope catalog '
                    'tools modes beamChoice nodeChoice assembly explosion drawing empty picked detail nextBeam').split():
            setattr(self, key, w.FindName(key))
        self.kit = kit
        self.theme = theme
        self.saved = saved
        request = w.FindName('askFactory')
        request.Visibility = visible(bool(kit.get('assessment') and 'order' in kit))
        request.Click += self._request
        self.catalog.Visibility = visible('order' in kit)
        self.catalog.Click += self._catalog
        if 'order' not in kit:
            self.scope.Text = 'Архивный эскиз без данных каталога и раскроя. Не используйте его для заказа.'
        else:
            prefix = 'Архивный эскиз' if saved else 'Предварительный эскиз'
            self.scope.Text = prefix + ' · Вне заказа — %d поз. ' % len(kit.get('unverified') or [])
            if kit['order']:
                self.scope.Text += 'Отдельная ведомость Termoclip — часть комплекта. Перед заказом нужна проверка.'
            else:
                self.scope.Text += 'Нет подтверждённых изделий. Ведомость Termoclip не создаётся.'
        if not kit.get('order'):
            self.create.Content = 'Создать эскиз и ведомость в Revit'
            self.create.ToolTip = 'Создать эскиз и сборочную ведомость всей рамы'
            w.FindName('footnote').Text = 'В проект добавятся детали эскиза и сборочная ведомость всей рамы.'
        if self.saved:
            w.Title = 'Подвесы · '+mark
            for control in (self.create, self.frameMark, w.FindName('markLabel')):
                control.Visibility = visible(False)
            w.FindName('footnote').Text = ('Рама '+mark+'   ·   Схема на момент создания. '
                'Выберите строку, чтобы найти детали на схеме. Перемещения в модели не отражаются.')
        self.rows = kit.get('rows') or []
        self.parts = kit.get('parts') or []
        self.positions = dict((r['pos'], i) for i, r in enumerate(self.rows))
        self.by_pos = {}
        self.by_beam = {}
        for part in self.parts:
            self.by_pos.setdefault(part['pos'], []).append(part)
            self.by_beam.setdefault(part['beam'], []).append(part)
        self.beams = sorted(self.by_beam)
        self.busy, self.selected, self.mark = True, None, None
        self.exploded = bool(exploded)
        self.assembly.IsChecked = not self.exploded
        self.explosion.IsChecked = self.exploded
        self.blocked = list(kit.get('blocked') or [])
        if not self.parts or not self.rows:
            self.blocked.append('Состав рамы пуст.')
        self.blockPanel.Visibility = visible(self.blocked)
        self.reasons.Text = 'Создание в Revit недоступно.\n' + '\n'.join('• ' + s for s in self.blocked)
        self.frameMark.IsEnabled = not self.blocked
        self.frameMark.Text = mark or ''
        self.render_error = ''
        self.summary.Text = 'Балок %d     ·     Позиций %d     ·     Деталей %d     ·     Рама ≈ %s кг' % (
            len(self.beams), len(self.rows), len(self.parts), _num(round(kit.get('kg',0.),2)))
        calc = w.FindName('calculation')
        calc.Visibility = visible(bool(kit.get('assessment')))
        if kit.get('assessment'):
            a = kit['assessment']
            from . import span_readout as view
            w.FindName('caution').Text = view.title(a)+' · '+view.reason(a) if 'limiting' in a else a['title']+' · '+a['short']
            calc.Click += self._calculation
        elif kit.get('incomplete'):
            w.FindName('caution').Text += ' Массы и стыки требуют сверки. Строк — %d.' % len(kit['incomplete'])
        self.head.Content = _cells(('Поз.', 'Деталь / артикул', 'Узлы', 'Шт.', 'L, мм', 'кг'))
        for row in self.rows:
            item = ListBoxItem()
            reason = row.get('reason')
            item.Content = _cells(_values(row), row.get('sku'), reason)
            tooltip = TextBlock()
            tooltip.TextWrapping, tooltip.MaxWidth = TextWrapping.Wrap, 438.
            title = [row['name']]
            if row.get('sku') and not reason:
                title.append('Арт. ' + row['sku'])
            if row.get('length'):
                title.append('L = %s мм' % _num(row['length']))
            tooltip.Text = '   ·   '.join(title) + '\n' + ', '.join(row.get('nodes') or [])
            if reason:
                tooltip.Text += '\nВне заказа. ' + reason
            item.ToolTip = tooltip
            self.table.Items.Add(item)
        for beam in self.beams:
            self.beamChoice.Items.Add('Балка %d' % (beam+1))
        self._focus(index if index in self.beams else (self.beams or [0])[0], node)
        self.beamChoice.IsEnabled = len(self.beams) > 1
        self.tools.SizeChanged += self._responsive
        self.table.SelectionChanged += self._row
        self.beamChoice.SelectionChanged += self._beam
        self.nodeChoice.SelectionChanged += self._node
        self.assembly.Checked += self._mode
        self.explosion.Checked += self._mode
        self.frameMark.TextChanged += self._validate
        self.create.Click += self._confirm
        self.reset.Click += lambda *a: self._pick(None)
        self.nextBeam.Click += self._next
        self.busy = False
        self._draw()

    def _request(self,*args):
        from . import span_request
        span_request.save(self.window,self.kit,self.frameMark.Text.strip() or 'Без марки')

    def _calculation(self, *args):
        scope = 'Снимок на момент создания · ' if self.saved else ''
        SpanCatalogWindow(self.window,self.theme,self.kit,scope+self.kit['assessment']['title'],True).window.ShowDialog()

    def _catalog(self, *args):
        dialog = SpanCatalogWindow(self.window, self.theme, self.kit, self.scope.Text)
        dialog.window.ShowDialog()

    def _responsive(self, sender, event):
        narrow = event.NewSize.Width < 485.
        DockPanel.SetDock(self.modes, Dock.Top if narrow else Dock.Right)
        self.modes.Margin = Thickness(0, 0, 0, 6) if narrow else Thickness(6, 0, 0, 0)

    def _validate(self, *args):
        self.draft_mark = self.frameMark.Text.strip()
        error = self.render_error or ('' if self.blocked else _problem(self.draft_mark))
        self.validation.Text = error
        self.validation.Visibility = visible(error)
        self.create.IsEnabled = not (self.saved or self.blocked or error)

    def _confirm(self, *args):
        self._validate()
        if self.create.IsEnabled:
            self.mark = self.draft_mark
            self.window.Close()

    def _focus(self, index, node=None):
        self.busy = True
        try:
            self.index = index
            self.beamChoice.SelectedIndex = self.beams.index(index) if self.beams else -1
            self.nodes = [None]
            self.nodeChoice.Items.Clear()
            self.nodeChoice.Items.Add('Балка целиком')
            for p in self.by_beam.get(index, []):
                name = p.get('node')
                if name and name != 'Б%d' % (index+1) and name not in self.nodes:
                    self.nodes.append(name)
                    self.nodeChoice.Items.Add(name)
            self.node = node if node in self.nodes else None
            self.nodeChoice.SelectedIndex = self.nodes.index(self.node)
            self.nodeChoice.IsEnabled = len(self.nodes) > 1
        finally:
            self.busy = False

    def _beam(self, *args):
        if not self.busy and self.beamChoice.SelectedIndex >= 0:
            self._focus(self.beams[self.beamChoice.SelectedIndex])
            self._draw()

    def _node(self, *args):
        if not self.busy and self.nodeChoice.SelectedIndex >= 0:
            self.node = self.nodes[self.nodeChoice.SelectedIndex]
            self._draw()

    def _mode(self, sender, event):
        self.exploded = sender == self.explosion
        self._draw()

    def _pick(self, pos):
        if pos is None:
            self.table.SelectedIndex = -1
        elif pos in self.positions:
            self.table.SelectedIndex = self.positions[pos]
            self.table.ScrollIntoView(self.table.SelectedItem)

    def _row(self, *args):
        i = self.table.SelectedIndex
        self.selected = self.rows[i]['pos'] if i >= 0 else None
        hits = self.by_pos.get(self.selected, [])
        # Reveal a part outside the current node or even the current beam.
        if hits and not any(self._inside(p) for p in hits):
            choices = sorted(set(p['beam'] for p in hits))
            self._focus(self.index if self.index in choices else choices[0])
        self._draw()

    def _inside(self, part):
        return part['beam'] == self.index and (not self.node or part.get('node') == self.node)

    def _next(self, *args):
        choices = sorted(set(p['beam'] for p in self.by_pos.get(self.selected, [])))
        if choices:
            if self.node and self.index in choices and not any(
                    self._inside(p) for p in self.by_pos.get(self.selected, [])):
                self._focus(self.index)
            else:
                self._focus(next((i for i in choices if i > self.index), choices[0]))
            self._draw()

    def _draw(self):
        parts = self.by_pos.get(self.selected, [])
        count = sum(1 for p in parts if self._inside(p))
        more = any(p['beam'] != self.index for p in parts)
        self.nextBeam.Visibility = visible(more or (parts and not count))
        self.nextBeam.Content = 'К следующей балке' if count else 'Показать деталь'
        self.nextBeam.ToolTip = ('Следующая балка с выбранной деталью' if count
                                 else 'Перейти к выбранной позиции в сборке')
        self.reset.IsEnabled = self.selected is not None
        if self.selected is not None:
            row = self.rows[self.positions[self.selected]]
            self.picked.Text = 'Поз. %s    ·    %s' % (row['pos'], row['name'])
            self.detail.Text = 'Видно %d из %d шт.    ·    Вся позиция %s кг' % (
                count, row['qty'], _num(row.get('kg')))
            if row.get('reason'):
                self.detail.Text += '\nВне заказа. ' + row['reason']
        else:
            self.picked.Text = 'Выберите строку, чтобы найти деталь на схеме'
            self.detail.Text = 'Выбор узла над схемой увеличит его. Ведомость сохранит все позиции.'
        self.drawing.Children.Clear()
        self.render_error = ''
        if self.parts:
            try:
                span_assembly_view.draw(self.drawing, self.kit, self.index, self.exploded,
                                        self.selected, self._pick, node=self.node)
            except Exception as exc:
                self.drawing.Children.Clear()
                self.render_error = 'Не удалось построить схему. Проверьте состав.'
                self.empty.ToolTip = '%s' % exc
        self.empty.Text = self.render_error or 'Нет деталей для отображения.'
        self.empty.Visibility = visible(self.render_error or not self.parts)
        self._validate()
