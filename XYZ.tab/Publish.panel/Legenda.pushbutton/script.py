# -*- coding: utf-8 -*-
"""Легенда обозначений: что видно на видах выбранных листов → ведомость условных обозначений в легенде.

1. Отмечаешь листы (по умолчанию — выделенные в диспетчере или открытый лист).
2. «Проба» — кнопка читает виды этих листов (планы, разрезы, 3D) и показывает таблицу: категория, семейство,
   тип, наименование, примечание (системы / количество), количество, листы. Модель не меняется.
   Галочками выбираешь строки, наименование и примечание можно поправить прямо в таблице. «В Excel» — отчёт.
3. «Создать легенду» — одна транзакция: новая легенда «db_Легенда_Обозначения_…» с компонентом легенды
   каждого типа, текстами по строкам и рамкой. Отмена — Ctrl+Z.

Логика — lib/xyz_legend.py (collect — только чтение, build — создание легенды).
"""
import io
import os
import sys
import time

from pyrevit import revit, DB
import xyz_forms as forms

sys.modules.pop('xyz_legend', None)
import xyz_legend as L

try:
    import xyz_settings as S
except Exception:
    S = None

import clr
clr.AddReference('System.Data')
import System
from System.Data import DataTable
from System.Windows import Thickness, Visibility
from System.Windows.Controls import CheckBox, ComboBoxItem

doc = revit.doc
uidoc = revit.uidoc
TITLE = u'Легенда обозначений'
KEY = 'legend'

XAML = u'''<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
 xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml" Title="Легенда обозначений"
 Width="1180" Height="720" MinWidth="820" MinHeight="480" WindowStartupLocation="CenterScreen"
 ShowInTaskbar="False" FontFamily="Segoe UI" FontSize="13">
 <Grid x:Name="root" Margin="12">
  <Grid.RowDefinitions><RowDefinition Height="*"/><RowDefinition Height="Auto"/><RowDefinition Height="Auto"/></Grid.RowDefinitions>
  <Grid Grid.Row="0">
   <Grid.ColumnDefinitions>
    <ColumnDefinition x:Name="colL" Width="320" MinWidth="200"/><ColumnDefinition Width="8"/><ColumnDefinition Width="*" MinWidth="380"/>
   </Grid.ColumnDefinitions>
   <DockPanel Grid.Column="0">
    <TextBlock DockPanel.Dock="Top" Text="1. Листы" FontWeight="SemiBold" Margin="0,0,0,6"/>
    <ComboBox x:Name="cbColl" DockPanel.Dock="Top" Margin="0,0,0,6" MinHeight="28"/>
    <StackPanel DockPanel.Dock="Bottom" Orientation="Horizontal" Margin="0,6,0,0">
     <Button x:Name="bAll" Content="Все" MinWidth="60" Margin="0,0,6,0"/>
     <Button x:Name="bNone" Content="Ничего" MinWidth="70"/>
     <TextBlock x:Name="tSheets" VerticalAlignment="Center" Margin="10,0,0,0" Foreground="#7A847C"/>
    </StackPanel>
    <ListBox x:Name="lbSheets" ScrollViewer.HorizontalScrollBarVisibility="Disabled"/>
   </DockPanel>
   <GridSplitter Grid.Column="1" Width="8" HorizontalAlignment="Stretch" Background="Transparent"/>
   <DockPanel Grid.Column="2">
    <TextBlock DockPanel.Dock="Top" Text="2. Настройки" FontWeight="SemiBold" Margin="0,0,0,6"/>
    <WrapPanel DockPanel.Dock="Top" Margin="0,0,0,4">
     <StackPanel Margin="0,0,12,6"><TextBlock Text="Параметр наименования" FontSize="11" Foreground="#7A847C"/><TextBox x:Name="tbParam" Width="170" MinHeight="28"/></StackPanel>
     <StackPanel Margin="0,0,12,6"><TextBlock Text="Масштаб 1 :" FontSize="11" Foreground="#7A847C"/><TextBox x:Name="tbScale" Width="56" MinHeight="28"/></StackPanel>
     <StackPanel Margin="0,0,12,6"><TextBlock Text="Вид обозначения" FontSize="11" Foreground="#7A847C"/><ComboBox x:Name="cbView" Width="100" MinHeight="28"/></StackPanel>
     <StackPanel Margin="0,0,12,6"><TextBlock Text="Детализация" FontSize="11" Foreground="#7A847C"/><ComboBox x:Name="cbDetail" Width="100" MinHeight="28"/></StackPanel>
     <StackPanel Margin="0,0,12,6"><TextBlock Text="Тип текста" FontSize="11" Foreground="#7A847C"/><ComboBox x:Name="cbText" Width="230" MinHeight="28"/></StackPanel>
     <StackPanel Margin="0,0,12,6"><TextBlock Text="Заголовок" FontSize="11" Foreground="#7A847C"/><TextBox x:Name="tbTitle" Width="190" MinHeight="28"/></StackPanel>
     <StackPanel Margin="0,0,12,6"><TextBlock Text="Имя легенды" FontSize="11" Foreground="#7A847C"/><TextBox x:Name="tbName" Width="260" MinHeight="28"/></StackPanel>
    </WrapPanel>
    <WrapPanel DockPanel.Dock="Top" Margin="0,0,0,6">
     <TextBlock Text="Примечание:" VerticalAlignment="Center" Margin="0,0,8,0"/>
     <CheckBox x:Name="ckSys" Content="системы" Margin="0,0,12,0" VerticalAlignment="Center"/>
     <CheckBox x:Name="ckCnt" Content="количество" Margin="0,0,20,0" VerticalAlignment="Center"/>
     <CheckBox x:Name="ckMerge" Content="одинаковые наименования — одной строкой" Margin="0,0,20,0" VerticalAlignment="Center"/>
     <CheckBox x:Name="ckGrid" Content="рамка таблицы" Margin="0,0,12,0" VerticalAlignment="Center"/>
     <CheckBox x:Name="ckHead" Content="шапка" Margin="0,0,12,0" VerticalAlignment="Center"/>
     <CheckBox x:Name="ckOpen" Content="открыть легенду" VerticalAlignment="Center"/>
    </WrapPanel>
    <TextBlock DockPanel.Dock="Top" Text="3. Проба: что видно на листах (галочка — строка идёт в легенду; наименование и примечание можно править)" FontWeight="SemiBold" Margin="0,4,0,6" TextWrapping="Wrap"/>
    <ScrollViewer DockPanel.Dock="Top" MaxHeight="76" VerticalScrollBarVisibility="Auto"><WrapPanel x:Name="wpCats"/></ScrollViewer>
    <DataGrid x:Name="grid" AutoGenerateColumns="True" CanUserAddRows="False" CanUserDeleteRows="False"
              HeadersVisibility="Column" GridLinesVisibility="Horizontal" HorizontalGridLinesBrush="#DDE3DE"
              Background="White" BorderBrush="#DDE3DE" RowHeaderWidth="0" Margin="0,4,0,0"/>
   </DockPanel>
  </Grid>
  <DockPanel Grid.Row="1" Margin="0,10,0,0" LastChildFill="False">
   <Button x:Name="bClose" DockPanel.Dock="Right" Content="Закрыть" MinWidth="90" Margin="8,0,0,0" IsCancel="True"/>
   <Button x:Name="bApply" DockPanel.Dock="Right" Content="Создать легенду" MinWidth="140" Margin="8,0,0,0" IsEnabled="False"/>
   <Button x:Name="bExcel" DockPanel.Dock="Right" Content="В Excel" MinWidth="90" Margin="8,0,0,0" IsEnabled="False"/>
   <Button x:Name="bProbe" DockPanel.Dock="Right" Content="Проба" MinWidth="110" Margin="8,0,0,0" IsDefault="True"/>
  </DockPanel>
  <TextBlock x:Name="tStatus" Grid.Row="2" Margin="0,8,0,0" Foreground="#7A847C" TextWrapping="Wrap"
             Text="Отметь листы и нажми «Проба». Модель не меняется, пока не нажато «Создать легенду»."/>
 </Grid>
</Window>'''

COLS = [u'Вкл', u'Категория', u'Семейство', u'Тип', u'Наименование', u'Примечание', u'Кол', u'Листы', u'_i']
EDIT = (u'Вкл', u'Наименование', u'Примечание')


def cfg_load():
    d = {}
    if S is not None:
        try:
            d = dict(S.get(KEY) or {})
        except Exception:
            d = {}
    return d


def cfg_save(d):
    if S is None:
        return
    try:
        if dict(S.get(KEY) or {}) != d:
            S.set(KEY, d)
    except Exception:
        pass


def sheet_items():
    """[(ViewSheet, коллекция, подпись)] по номеру."""
    res = []
    for sh in DB.FilteredElementCollector(doc).OfClass(DB.ViewSheet):
        if sh.IsPlaceholder:
            continue
        coll = u''
        try:
            ce = doc.GetElement(sh.SheetCollectionId)
            coll = ce.Name if ce is not None else u''
        except Exception:
            pass
        res.append((sh, coll, u'%s — %s' % ((sh.SheetNumber or u'').strip(), sh.Name)))
    res.sort(key=lambda x: (L.nat_key(x[1]), L.nat_key(x[2])))
    return res


def preselected():
    ids = set()
    try:
        for i in uidoc.Selection.GetElementIds():
            if isinstance(doc.GetElement(i), DB.ViewSheet):
                ids.add(L.idv(i))
    except Exception:
        pass
    try:
        if not ids and isinstance(doc.ActiveView, DB.ViewSheet):
            ids.add(L.idv(doc.ActiveView.Id))
    except Exception:
        pass
    return ids


class Win(forms.WPFWindow):
    def __init__(self):
        forms.WPFWindow.__init__(self, XAML, literal_string=True)
        forms.theme(self, TITLE, u'Что видно на листах → ведомость условных обозначений в легенде')
        forms.adaptive(self, KEY, min_w=820, min_h=480)
        self.cfg = cfg_load()
        self.rows = []          # как собрано (по типам)
        self.shown = []         # как в таблице (после объединения)
        self.info = {}
        self.created = None
        self.result = None
        self._fill = False
        self.name_auto = True
        self.t_collect = 0.0
        self.table = None
        c = self.cfg
        self.tbParam.Text = c.get('param', u'ADSK_Наименование')
        self.tbScale.Text = unicode(c.get('scale', 50))
        self.tbTitle.Text = c.get('title', u'Условные обозначения')
        for i, (n, v) in enumerate(L.COMP_VIEWS):
            self.cbView.Items.Add(n)
            if v == c.get('cview', -8):
                self.cbView.SelectedIndex = i
        for i, (n, v) in enumerate(L.DETAIL):
            self.cbDetail.Items.Add(n)
            if v == c.get('detail', 'Fine'):
                self.cbDetail.SelectedIndex = i
        tt = c.get('text_type') or L.default_text_type(doc)
        for i, (n, _id) in enumerate(L.text_types(doc)):
            self.cbText.Items.Add(n)
            if n == tt:
                self.cbText.SelectedIndex = i
        if self.cbText.SelectedIndex < 0 and self.cbText.Items.Count:
            self.cbText.SelectedIndex = 0
        self.ckSys.IsChecked = c.get('sys', True)
        self.ckCnt.IsChecked = c.get('cnt', False)
        self.ckMerge.IsChecked = c.get('merge', False)
        self.ckGrid.IsChecked = c.get('grid', True)
        self.ckHead.IsChecked = c.get('head', True)
        self.ckOpen.IsChecked = c.get('open', True)
        # листы
        self.sheets = sheet_items()
        pre = preselected()
        self.boxes = []
        colls = []
        for sh, coll, text in self.sheets:
            cb = CheckBox()
            cb.Content = text
            cb.ToolTip = (coll + u' · ' if coll else u'') + text
            cb.IsChecked = L.idv(sh.Id) in pre
            cb.Margin = Thickness(2)
            cb.Tag = coll
            cb.Click += self.guard(self.on_sheet)
            self.boxes.append((cb, sh))
            self.lbSheets.Items.Add(cb)
            if coll not in colls:
                colls.append(coll)
        self.cbColl.Items.Add(u'Все коллекции листов')
        for n in colls:
            self.cbColl.Items.Add(n or u'(без коллекции)')
        self.colls = colls
        want = c.get('coll')
        self.cbColl.SelectedIndex = (colls.index(want) + 1) if want in colls else 0
        self.cbColl.SelectionChanged += self.guard(self.on_coll)
        self.on_coll(None, None)
        self.bAll.Click += self.guard(lambda s, e: self.set_all(True))
        self.bNone.Click += self.guard(lambda s, e: self.set_all(False))
        self.bProbe.Click += self.guard(self.on_probe)
        self.bExcel.Click += self.guard(self.on_excel)
        self.bApply.Click += self.guard(self.on_apply)
        self.bClose.Click += self.guard(lambda s, e: self.Close())
        for ck in (self.ckSys, self.ckCnt, self.ckMerge):
            ck.Click += self.guard(lambda s, e: self.fill_table())
        self.grid.AutoGeneratingColumn += self.on_col
        self.Closing += self.on_closing
        self.tbName.TextChanged += self.on_name
        self.suggest_name()

    # ---------------------------------------------------------------- служебное
    def __getattr__(self, name):
        # запасной путь к именованным элементам XAML (если загрузчик не разложил их по атрибутам)
        if name.startswith('_'):
            raise AttributeError(name)
        el = self.FindName(name)
        if el is None:
            raise AttributeError(name)
        return el

    def guard(self, fn):
        def wrapped(s, e):
            try:
                return fn(s, e)
            except Exception as ex:
                import traceback
                self.status(u'Ошибка: %s' % ex, True)
                forms.alert(u'%s' % ex, title=TITLE, expanded=traceback.format_exc())
        return wrapped

    def status(self, text, bad=False):
        self.tStatus.Text = text
        self.tStatus.Foreground = forms._brush(forms.RED if bad else forms.MUTE)

    def picked_sheets(self):
        return [sh for cb, sh in self.boxes if cb.IsChecked and cb.Visibility == Visibility.Visible]

    def on_name(self, s, e):
        if not self._fill:
            self.name_auto = False

    def suggest_name(self):
        if not self.name_auto:
            return
        nums = [(sh.SheetNumber or u'').strip() for sh in self.picked_sheets()]
        tail = u''
        if nums:
            tail = u'_Лист ' + u', '.join(nums[:6]) + (u'…' if len(nums) > 6 else u'')
        self._fill = True
        self.tbName.Text = L.PREFIX + tail
        self._fill = False

    def on_sheet(self, s, e):
        self.count_sheets()

    def count_sheets(self):
        self.tSheets.Text = u'отмечено: %d' % len(self.picked_sheets())
        self.suggest_name()

    def on_coll(self, s, e):
        i = self.cbColl.SelectedIndex
        want = None if i <= 0 else self.colls[i - 1]
        for cb, sh in self.boxes:
            cb.Visibility = Visibility.Visible if (want is None or cb.Tag == want) else Visibility.Collapsed
        self.count_sheets()

    def set_all(self, state):
        for cb, sh in self.boxes:
            if cb.Visibility == Visibility.Visible:
                cb.IsChecked = state
        self.count_sheets()

    def options(self):
        try:
            scale = int(float((self.tbScale.Text or u'50').replace(u',', u'.')))
        except Exception:
            scale = 50
        scale = max(1, min(5000, scale))
        i = self.cbColl.SelectedIndex
        return dict(param=(self.tbParam.Text or u'').strip(), scale=scale,
                    cview=L.COMP_VIEWS[max(0, self.cbView.SelectedIndex)][1],
                    detail=L.DETAIL[max(0, self.cbDetail.SelectedIndex)][1],
                    text_type=self.cbText.SelectedItem or u'', title=(self.tbTitle.Text or u'').strip(),
                    sys=bool(self.ckSys.IsChecked), cnt=bool(self.ckCnt.IsChecked), merge=bool(self.ckMerge.IsChecked),
                    grid=bool(self.ckGrid.IsChecked), head=bool(self.ckHead.IsChecked), open=bool(self.ckOpen.IsChecked),
                    coll=(self.colls[i - 1] if i > 0 else None))

    def on_closing(self, s, e):
        cfg_save(self.options())

    def on_col(self, s, e):
        n = unicode(e.PropertyName)
        if n == u'_i':
            e.Cancel = True
            return
        e.Column.IsReadOnly = n not in EDIT
        if n in (u'Наименование', u'Семейство', u'Тип'):
            e.Column.Width = System.Windows.Controls.DataGridLength(220)
        elif n == u'Примечание':
            e.Column.Width = System.Windows.Controls.DataGridLength(160)

    # ---------------------------------------------------------------- проба
    def on_probe(self, s, e):
        sheets = self.picked_sheets()
        if not sheets:
            self.status(u'Не отмечено ни одного листа.', True)
            return
        o = self.options()
        t0 = time.time()
        self.rows, self.info = L.collect(doc, sheets, o['param'] or u'ADSK_Наименование')
        self.t_collect = time.time() - t0
        self.fill_table()

    def fill_table(self):
        if not self.rows:
            return
        o = self.options()
        keep = {}
        if self.shown and self.grid.ItemsSource is not None:      # сохранить правки и галочки
            for dr in self.table.Rows:
                r = self.shown[int(dr[u'_i'])]
                keep[r['key']] = (bool(dr[u'Вкл']), unicode(dr[u'Наименование']))
        rows = L.merge_same(self.rows) if o['merge'] else list(self.rows)
        t = DataTable()
        for c in COLS:
            t.Columns.Add(c, System.Boolean if c == u'Вкл' else (System.Int32 if c in (u'Кол', u'_i') else System.String))
        for i, r in enumerate(rows):
            on, name = keep.get(r['key'], (r['main'], r['name']))
            t.Rows.Add(on, r['cat'], r['family'], r['type'] if r.get('merged', 1) == 1 else u'%s (+%d)' % (r['type'], r['merged'] - 1),
                       name, L.note_text(r, o['sys'], o['cnt']), r['count'], r['sheet_text'], i)
        self.shown = rows
        self.table = t
        self.grid.ItemsSource = t.DefaultView
        # категории
        self.wpCats.Children.Clear()
        cats = {}
        for dr in t.Rows:
            c = unicode(dr[u'Категория'])
            a = cats.setdefault(c, [0, 0])
            a[0] += 1
            a[1] += 1 if dr[u'Вкл'] else 0
        for c in sorted(cats, key=lambda x: min(i for i, r in enumerate(rows) if r['cat'] == x)):
            cb = CheckBox()
            cb.Content = u'%s (%d)' % (c, cats[c][0])
            cb.IsChecked = cats[c][1] > 0
            cb.Margin = Thickness(0, 0, 14, 4)
            cb.Tag = c
            cb.Click += self.guard(self.on_cat)
            self.wpCats.Children.Add(cb)
        self.bExcel.IsEnabled = True
        self.bApply.IsEnabled = True
        n_on = sum(1 for dr in t.Rows if dr[u'Вкл'])
        self.status(u'Проба: видов %d, элементов %d (скрыто фильтрами %d) → строк %d, отмечено в легенду %d. '
                    u'Чтение %.1f с. Модель не менялась.'
                    % (self.info.get('views', 0), self.info.get('elements', 0), self.info.get('hidden', 0),
                       len(rows), n_on, getattr(self, 't_collect', 0.0)))

    def on_cat(self, s, e):
        for dr in self.table.Rows:
            if unicode(dr[u'Категория']) == s.Tag:
                dr[u'Вкл'] = bool(s.IsChecked)

    def picked_rows(self):
        self.grid.CommitEdit()
        self.grid.CommitEdit()
        out = []
        for dr in self.table.Rows:
            if dr[u'Вкл']:
                r = self.shown[int(dr[u'_i'])]
                out.append(dict(type_id=r['type_id'], name=unicode(dr[u'Наименование']), note=unicode(dr[u'Примечание'])))
        return out

    def on_excel(self, s, e):
        self.grid.CommitEdit()
        folder = os.path.join(os.environ.get('TEMP', ''), 'XYZ_legend')
        if not os.path.isdir(folder):
            os.makedirs(folder)
        path = os.path.join(folder, u'Легенда обозначений %s.csv' % time.strftime('%Y-%m-%d %H-%M-%S'))
        with io.open(path, 'w', encoding='utf-8-sig') as f:
            f.write(u';'.join([u'В легенду'] + COLS[1:-1]) + u'\n')
            for dr in self.table.Rows:
                vals = [u'да' if dr[u'Вкл'] else u''] + [unicode(dr[c]) for c in COLS[1:-1]]
                f.write(u';'.join(u'"%s"' % v.replace(u'"', u'""') for v in vals) + u'\n')
        os.startfile(path)
        self.status(u'Отчёт пробы: %s' % path)

    # ---------------------------------------------------------------- применить
    def on_apply(self, s, e):
        data = self.picked_rows()
        if not data:
            self.status(u'Не отмечено ни одной строки.', True)
            return
        o = self.options()
        if L.find_seed(doc) is None:
            if not forms.alert(u'В проекте нет ни одного компонента легенды — Revit API не умеет создавать его с нуля, '
                               u'только копировать.\n\nПоложи в любую легенду один компонент (Аннотации → Компонент → '
                               u'Компонент легенды) и запусти снова — или продолжи: будет таблица без обозначений.',
                               title=TITLE, yes=True, no=True):
                return
        if len(data) > 60 and not forms.alert(u'В легенду пойдёт %d строк — это около %d с. Продолжить?'
                                              % (len(data), int(len(data) * 0.8)), title=TITLE, yes=True, no=True):
            return
        o['name'] = (self.tbName.Text or u'').strip() or L.PREFIX
        t0 = time.time()
        t = DB.Transaction(doc, u'XYZ: Легенда обозначений')
        t.Start()
        try:
            res = L.build(doc, data, o)
            res['view_id'] = res['view'].Id
            t.Commit()
        except Exception:
            if t.HasStarted() and not t.HasEnded():
                t.RollBack()
            raise
        res['time'] = time.time() - t0
        res['open'] = o['open']
        self.result = res
        self.Close()


def main():
    if not L.legends(doc):
        forms.alert(u'В проекте нет ни одной легенды. Revit API не создаёт легенду с нуля — только копией.\n\n'
                    u'Создай пустую: Вид → Легенды → Легенда, и запусти кнопку снова.', title=TITLE)
        return
    w = Win()
    w.ShowDialog()
    res = w.result
    if not res:
        return
    msg = u'Создана легенда «%s».\n\nСтрок: %d, с обозначением: %d.' % (res['name'], res['rows'], res['placed'])
    if res['nosym']:
        msg += u'\nБез обозначения (Revit не пускает тип в легенду): %d' % len(res['nosym'])
    msg += u'\nВремя: %d с. Отмена — Ctrl+Z.' % int(round(res['time']))
    detail = u'\n'.join([u'Без обозначения:'] + res['nosym'] if res['nosym'] else []) + \
             (u'\n\nЗамечания:\n' + u'\n'.join(res['errors']) if res['errors'] else u'')
    if res.get('open'):
        try:
            uidoc.ActiveView = doc.GetElement(res['view_id'])
        except Exception:
            pass
    forms.alert(msg, title=TITLE, expanded=detail.strip() or None)


if __name__ == '__main__':
    main()
