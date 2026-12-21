# -*- coding: utf-8 -*-
"""Общий редактор трёх типов вентиляционных установок XYZ."""
import os
import sys
import copy
import math
import clr
SETTING='ventust'

clr.AddReference("PresentationFramework")
clr.AddReference("PresentationCore")
clr.AddReference("WindowsBase")
from System.Windows import GridUnitType,TextWrapping,Visibility

from pyrevit import revit, DB, forms, script
import xyz_forms as forms          # единый стиль окон XYZ (lib/xyz_forms.py)

from System.Windows import Thickness, Point, Size, GridLength, VerticalAlignment
from System.Windows.Controls import (Canvas, TextBlock, Button, Grid, ColumnDefinition,
                                     RowDefinition, ScrollBarVisibility)
from System.Windows.Input import Keyboard, ModifierKeys, Key
from System.Windows.Media import ScaleTransform
from System.Windows.Threading import DispatcherTimer
from System import TimeSpan

sys.modules.pop('xyz_ventust', None)
import xyz_ventust as VU            # ядро: геометрия, проверки, параметры (lib/xyz_ventust.py)

sys.modules.pop('xyz_viewcube', None)
try:
    import xyz_viewcube as VC       # видовой куб как в Revit
except Exception:
    VC = None

sys.modules.pop('xyz_settings', None)
try:
    import xyz_settings
    CFGW = dict(xyz_settings.get(SETTING) or {})
except Exception:
    xyz_settings = None
    CFGW = {}

# загрузить семейство в проект после «Создать семейство» (инженер может выключить)

OUT_DIR = os.path.join(os.path.join(os.path.expanduser('~'), 'Documents', 'XYZ'), VU.OUT_DIR_NAME)
# ФОП плагина — там ADSK и db_В1..db_В16_*; остальные ищем в ФОП проекта
FOP = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(BUTTON_FILE))))),
                   u'ФОП', u'db_ФОП.txt')

doc = revit.doc
uidoc = revit.uidoc
app = doc.Application
VU.DB = DB


def save_cfg():
    if xyz_settings is not None:
        try:
            xyz_settings.set(SETTING, CFGW)
        except Exception:
            pass


def guarded(fn):
    """Ошибка в обработчике — окном с текстом, а не «нажал — ничего»."""
    def wrap(*a):
        try:
            return fn(*a)
        except Exception:
            import traceback
            forms.alert(u'Ошибка — действие не выполнено:\n\n' + traceback.format_exc()[-1500:],
                        title=u'ПВУ')
    return wrap


# ------------------------------------------------------------------ окно
XAML = u'''
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="ПВУ" Width="1290" Height="850" MinWidth="960" MinHeight="640"
        WindowStartupLocation="CenterScreen" FontFamily="Segoe UI" FontSize="13">
  <Window.Resources>
    <ResourceDictionary>
      <ResourceDictionary.MergedDictionaries>
        <ResourceDictionary Source="XYZ_THEME_URI"/>
      </ResourceDictionary.MergedDictionaries>
      <Style TargetType="TextBox" BasedOn="{StaticResource {x:Type TextBox}}"><Setter Property="Margin" Value="0,2,8,6"/></Style>
      <Style TargetType="ComboBox" BasedOn="{StaticResource {x:Type ComboBox}}"><Setter Property="Margin" Value="0,2,8,6"/></Style>
      <Style TargetType="Button" BasedOn="{StaticResource {x:Type Button}}"><Setter Property="Margin" Value="0,4,6,0"/><Setter Property="Padding" Value="10,5"/></Style>
      <Style TargetType="TextBlock"><Setter Property="Foreground" Value="#7A847C"/><Setter Property="FontSize" Value="11.5"/></Style>
    </ResourceDictionary>
  </Window.Resources>
  <Grid Margin="12">
    <Grid.ColumnDefinitions>
      <ColumnDefinition x:Name="colLeft" Width="488" MinWidth="438"/>
      <ColumnDefinition Width="Auto"/>
      <ColumnDefinition Width="*" MinWidth="320"/>
    </Grid.ColumnDefinitions>
    <ScrollViewer x:Name="svLeft" Grid.Column="0" VerticalScrollBarVisibility="Auto" HorizontalScrollBarVisibility="Disabled">
      <StackPanel x:Name="leftRoot" Margin="0,0,8,0">

        <GroupBox Header="Установка">
          <Grid>
            <Grid.ColumnDefinitions><ColumnDefinition/><ColumnDefinition/><ColumnDefinition/></Grid.ColumnDefinitions>
            <Grid.RowDefinitions><RowDefinition/><RowDefinition/><RowDefinition/><RowDefinition/><RowDefinition/><RowDefinition/><RowDefinition/><RowDefinition/></Grid.RowDefinitions>
            <TextBlock Text="Тип установки" Grid.ColumnSpan="2" Grid.Row="0" Grid.Column="0"/>
            <TextBlock Text="Основание" Grid.Row="0" Grid.Column="2"/>
            <ComboBox x:Name="cbMode" Grid.ColumnSpan="2" Grid.Row="1" Grid.Column="0"/>
            <ComboBox x:Name="cbBody" Grid.Row="1" Grid.Column="2"/>
            <TextBlock Text="Производитель" Grid.Row="2" Grid.Column="0"/>
            <TextBlock Text="Модель" Grid.ColumnSpan="2" Grid.Row="2" Grid.Column="1"/>
            <TextBox x:Name="tbMaker" Grid.Row="3" Grid.Column="0"/>
            <TextBox x:Name="tbModel" Grid.ColumnSpan="2" Grid.Row="3" Grid.Column="1"/>
            <TextBlock Text="Наименование" Grid.Row="4" Grid.Column="0" Grid.ColumnSpan="2"/>
            <TextBox x:Name="tbName" Grid.Row="5" Grid.Column="0" Grid.ColumnSpan="3"/>
            <TextBlock Text="Ток, А" Grid.Row="6" Grid.Column="0"/>
            <TextBlock Text="Эл. мощность, кВт" Grid.Row="6" Grid.Column="1"/>
            <TextBlock Text="Масса, кг" Grid.Row="6" Grid.Column="2"/>
            <TextBox x:Name="tbCurrent" Grid.Row="7" Grid.Column="0"/>
            <TextBox x:Name="tbPower" Grid.Row="7" Grid.Column="1"/>
            <TextBox x:Name="tbMass" Grid.Row="7" Grid.Column="2"/>
          </Grid>
        </GroupBox>

        <GroupBox x:Name="gbPorts" Header="Присоединения, мм">
          <StackPanel>
            <Grid>
              <Grid.ColumnDefinitions><ColumnDefinition Width="47"/><ColumnDefinition Width="82"/><ColumnDefinition Width="50"/><ColumnDefinition Width="50"/><ColumnDefinition/></Grid.ColumnDefinitions>
              <TextBlock Text="Узел"/><TextBlock Text="Сторона" Grid.Column="1"/>
              <TextBlock Text="Ш" Grid.Column="2"/><TextBlock Text="В" Grid.Column="3"/>
              <TextBlock Text="От корпуса наружу" Grid.Column="4"/>
            </Grid>
            <StackPanel x:Name="portGrid"/>
          </StackPanel>
        </GroupBox>
        <ComboBox x:Name="cbInst" ToolTip="Выберите воздушный поток. Порядок секций — от входа к выходу."/>
        <Grid x:Name="hxPanel" Margin="0,3,0,3">
          <Grid.ColumnDefinitions><ColumnDefinition Width="145"/><ColumnDefinition/></Grid.ColumnDefinitions>
          <TextBlock Text="Рекуператор ПВУ" VerticalAlignment="Center"/>
          <ComboBox Grid.Column="1" x:Name="cbHX" ToolTip="Общий для притока и вытяжки"/>
        </Grid>
        <Grid x:Name="rcPanel" Margin="0,3,0,6">
          <Grid.ColumnDefinitions><ColumnDefinition Width="145"/><ColumnDefinition/></Grid.ColumnDefinitions>
          <TextBlock Text="Рециркуляция" VerticalAlignment="Center"/>
          <ComboBox Grid.Column="1" x:Name="cbRC" ToolTip="Общая камера с клапаном между вытяжкой и притоком">
            <ComboBoxItem Content="Без рециркуляции"/>
            <ComboBoxItem Content="Камера с клапаном"/>
          </ComboBox>
        </Grid>
        <GroupBox x:Name="gbSec" Header="Секции установки">
          <StackPanel>

            <Grid x:Name="editor">
              <Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="65"/><ColumnDefinition Width="88"/></Grid.ColumnDefinitions>
              <Grid.RowDefinitions><RowDefinition/><RowDefinition/></Grid.RowDefinitions>
              <TextBlock Text="Тип секции" Grid.Row="0" Grid.Column="0"/>
              <TextBlock Text="Шт." ToolTip="Элементов в одной секции. Для второй секции нажмите Добавить." Grid.Row="0" Grid.Column="1"/>
              <TextBlock Text="Длина, мм" ToolTip="Для общей секции длина меняется сразу в обоих рядах" Grid.Row="0" Grid.Column="2"/>
              <ComboBox x:Name="cbSecType" Grid.Row="1" Grid.Column="0"/>
              <TextBox x:Name="tbSecQty" Grid.Row="1" Grid.Column="1"/>
              <TextBox x:Name="tbSecLen" Grid.Row="1" Grid.Column="2"/>
            </Grid>
            <StackPanel x:Name="pipePanel" Visibility="Collapsed" Margin="0,3,0,4">
              <Grid>
                <Grid.ColumnDefinitions><ColumnDefinition Width="120"/><ColumnDefinition/></Grid.ColumnDefinitions>
                <TextBlock Text="Патрубки, мм" FontWeight="SemiBold" Foreground="#26754C" VerticalAlignment="Center"/>
                <ComboBox Grid.Column="1" x:Name="cbPipeMode"/>
              </Grid>
              <Grid x:Name="supplyRow" Visibility="Collapsed">
                <Grid.ColumnDefinitions><ColumnDefinition Width="120"/><ColumnDefinition/></Grid.ColumnDefinitions>
                <TextBlock Text="Подача" VerticalAlignment="Center"/>
                <ComboBox Grid.Column="1" x:Name="cbSupply" ToolTip="Положение входа теплоносителя в этой секции"/>
              </Grid>
              <StackPanel x:Name="pipeGrid"/>
              <TextBlock x:Name="pipeHint" TextWrapping="Wrap" FontSize="11" Margin="0,3,2,2"/>
            </StackPanel>
            <WrapPanel>
              <Button x:Name="btnSecAdd" Content="Добавить"/>
              <Button x:Name="btnSecDel" Content="Удалить"/>
              <Button x:Name="btnUp" Content="↑" ToolTip="Сдвинуть секцию к началу"/>
              <Button x:Name="btnDown" Content="↓" ToolTip="Сдвинуть секцию к концу"/>
            </WrapPanel>
            <Grid x:Name="grSec" Margin="0,6,0,4"/>
            <WrapPanel>
              <ComboBox Visibility="Collapsed" x:Name="cbTmpl" Width="183" VerticalAlignment="Center" ToolTip="Типовые сборки"/>
              <Button x:Name="btnTmpl" Content="Применить"/>
              <Button x:Name="btnArrange" Content="По секциям" ToolTip="Пересчитать длину корпуса по сумме длин секций"/>
            </WrapPanel>
          </StackPanel>
        </GroupBox>
        <GroupBox x:Name="gbBody" Header="Корпус, мм">
          <Grid>
            <Grid.ColumnDefinitions><ColumnDefinition/><ColumnDefinition/></Grid.ColumnDefinitions>
            <Grid.RowDefinitions><RowDefinition/><RowDefinition/><RowDefinition/><RowDefinition/><RowDefinition/><RowDefinition/></Grid.RowDefinitions>
            <TextBlock Text="Ширина" ToolTip="Общая ширина при рекуперации" Grid.Row="0" Grid.Column="0"/>
            <TextBlock Text="Высота (В)" Grid.Row="0" Grid.Column="1"/>
            <TextBox x:Name="tbW" Grid.Row="1" Grid.Column="0"/>
            <TextBox x:Name="tbH" Grid.Row="1" Grid.Column="1"/>
            <TextBlock x:Name="lblD" Text="Длина (Д) — расчёт" Grid.Row="2" Grid.Column="0"/>
            <TextBlock Text="Толщина стенки" Grid.Row="2" Grid.Column="1"/>
            <TextBox x:Name="tbD" Grid.Row="3" Grid.Column="0" ToolTip="Пересчитывается по секциям с напуском; можно править вручную"/>
            <TextBox x:Name="tbWall" Grid.Row="3" Grid.Column="1"/>
            <TextBlock Text="Напуск секций, мм" Grid.Row="4" Grid.Column="0" ToolTip="Перекрытие секций на стыке: из суммы длин вычитается напуск × (секций − 1)"/>
            <TextBox x:Name="tbOverlap" Grid.Row="5" Grid.Column="0"/>
            <TextBlock Text="Профиль каркаса, мм" Grid.Row="4" Grid.Column="1"/>
            <TextBox x:Name="tbCaseProfile" Grid.Row="5" Grid.Column="1" ToolTip="Видимая ширина обрамления каждой панели корпуса. 0 — без обрамления."/>
          </Grid>
        </GroupBox>
        <GroupBox x:Name="gbFrame" Header="Опорная рама, мм">
          <StackPanel>
          <Grid>
            <Grid.ColumnDefinitions><ColumnDefinition/><ColumnDefinition/><ColumnDefinition/><ColumnDefinition/></Grid.ColumnDefinitions>
            <Grid.RowDefinitions><RowDefinition/><RowDefinition/><RowDefinition/><RowDefinition/></Grid.RowDefinitions>
            <TextBlock Text="Габариты" Grid.ColumnSpan="2"/>
            <ComboBox x:Name="cbFrame" Grid.Row="1" Grid.ColumnSpan="2">
              <ComboBoxItem Content="По корпусу"/>
              <ComboBoxItem Content="Задать вручную"/>
            </ComboBox>
            <TextBlock x:Name="lblInset" Text="Отступ сбоку" Grid.Column="2" Grid.ColumnSpan="2"/>
            <TextBox x:Name="tbInset" Grid.Row="1" Grid.ColumnSpan="2" Grid.Column="2" ToolTip="От края нижнего корпуса с каждой стороны"/>
            <TextBlock Text="Профиль" Grid.Row="2" Grid.Column="3"/>
            <TextBox x:Name="tbProfile" Grid.Row="3" Grid.Column="3" ToolTip="Ширина профиля рамы"/>
            <TextBlock Text="Длина" Grid.Row="2"/>
            <TextBlock Text="Ширина" Grid.Row="2" Grid.Column="1"/>
            <TextBlock Text="Высота" Grid.Row="2" Grid.Column="2"/>
            <TextBox x:Name="tbFrameD" Grid.Row="3" ToolTip="Ввод длины выравнивает левый и правый отступы"/>
            <TextBox x:Name="tbFrameW" ToolTip="Ввод ширины выравнивает передний и задний отступы" Grid.Row="3" Grid.Column="1"/>
            <TextBox x:Name="tbFrameH" Grid.Row="3" Grid.Column="2"/>
          </Grid>
          <StackPanel x:Name="pnlEdges">
            <TextBlock Text="Отступы от нижнего корпуса, мм" Margin="0,6,0,0"/>
            <UniformGrid Columns="4" ToolTip="Стороны указаны по исходному ракурсу. Отрицательный отступ — выступ за край корпуса.">
              <StackPanel><TextBlock Text="Слева"/><TextBox x:Name="tbLeftGap"/></StackPanel>
              <StackPanel><TextBlock Text="Справа"/><TextBox x:Name="tbRightGap"/></StackPanel>
              <StackPanel><TextBlock Text="Спереди"/><TextBox x:Name="tbFrontGap"/></StackPanel>
              <StackPanel><TextBlock Text="Сзади"/><TextBox x:Name="tbBackGap"/></StackPanel>
            </UniformGrid>
          </StackPanel>
          </StackPanel>
        </GroupBox>
      </StackPanel>
    </ScrollViewer>
    <GridSplitter Grid.Column="1" Width="6" HorizontalAlignment="Stretch" Background="#D5DDD7" ToolTip="Тяните: шире настройки или превью"/>
    <Grid Grid.Column="2" Margin="8,0,0,0">
      <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="*"/><RowDefinition Height="Auto"/><RowDefinition Height="Auto"/><RowDefinition Height="Auto"/></Grid.RowDefinitions>
      <TextBlock x:Name="tbView" Grid.Row="0" Foreground="#335A60" FontSize="11.5" Margin="0,0,0,6"/>
      <Border Grid.Row="1" Background="#172022" CornerRadius="4">
        <Canvas x:Name="cv" ClipToBounds="True" Background="Transparent" Cursor="SizeAll"/>
      </Border>
      <TextBlock Grid.Row="2" Foreground="#7A847C" FontSize="11" Margin="0,4,0,0" TextWrapping="Wrap"
                 Text="Выберите секцию, клапан или вставку на модели. Мышь — поворот, колесо — масштаб, двойной щелчок — исходный вид. Ctrl+Z и Ctrl+Y — история."/>
      <StackPanel Grid.Row="3">
        <TextBlock x:Name="tbChoice" FontSize="14" FontWeight="SemiBold" Foreground="#236B4D" TextWrapping="Wrap" Margin="0,10,0,2"/>
        <TextBlock x:Name="tbStatus" TextWrapping="Wrap" Margin="0,2,0,6"/>
        <CheckBox x:Name="cbLoad" Content="Загрузить в текущий проект и разместить" Margin="0,6" IsChecked="False"/>
        <TextBlock Text="Без загрузки в проект RFA откроется в 3D. Папка — Документы / XYZ / db_ПВУ" Margin="0,0,0,6"/>
      </StackPanel>
      <StackPanel Grid.Row="4" Orientation="Horizontal" HorizontalAlignment="Right" Margin="0,10,0,0">
        <Button x:Name="btnUndo" Content="↶ Назад" ToolTip="Отменить последнее изменение окна (Ctrl+Z)"/>
        <Button x:Name="btnRedo" Content="Вперёд ↷" ToolTip="Вернуть отменённое (Ctrl+Y или Ctrl+Shift+Z)" Margin="0,4,24,0"/>
        <Button x:Name="btnCreate" Content="Создать RFA" IsDefault="True"/>
        <Button x:Name="btnClose" Content="Закрыть"/>
      </StackPanel>
    </Grid>
  </Grid>
</Window>
'''


def brush(r, g, b, a=255):
    from System.Windows.Media import SolidColorBrush, Color
    return SolidColorBrush(Color.FromArgb(a, r, g, b))


def shade(rgb, k, a=255):
    return brush(*[int(max(0, min(255, c * k))) for c in rgb] + [a])


BODY_RGB = (143, 184, 196)
STUB_RGB = (169, 203, 212)
FRAME_RGB = (90, 107, 114)
DAMP_RGB = (245, 177, 74)
C_DIM = brush(71, 90, 92)
C_TXT = brush(236, 239, 241)
C_SEL = brush(120, 190, 140)
C_BAD = brush(198, 40, 40)
C_OK = brush(27, 94, 32)


class VentUstWindow(forms.WPFWindow):
    def __init__(self):
        forms.WPFWindow.__init__(self, XAML.replace(u'XYZ_THEME_URI', forms.theme_uri()), literal_string=True)
        forms.theme(self, u'ПВУ',
                    u'Щёлкните секцию или присоединение на 3D-модели, чтобы изменить настройки слева.',
                    merge=False)
        from System.Windows import SystemParameters
        self.Width=min(self.Width,SystemParameters.WorkArea.Width-24)
        self.Height=min(self.Height,SystemParameters.WorkArea.Height-30)
        self.mode=0
        self.cache={}
        self.target=None
        self.cfg=VU.default_cfg()
        self.controls={}
        self.pipe_fields={}
        for name in VU.PIPE_MODES:self.cbPipeMode.Items.Add(name)
        self.cbPipeMode.SelectionChanged+=self.on_pipe_mode
        for name in (u'Снизу',u'Сверху'):self.cbSupply.Items.Add(name)
        self.cbSupply.SelectionChanged+=self.on_supply
        self.drafts={}
        self.sel = 0
        self.busy = False
        self.restoring = False
        self.result = None
        self.yaw, self.pitch, self.roll = -68.0, 23.0, 0.0
        self.zoom = 1.0
        self.drag = None
        self.sec_rows = []
        for it in VU.INSTALL_TYPES+[u'Приточно-вытяжная']:self.cbMode.Items.Add(it)
        for it in (u'Приток',u'Вытяжка'):self.cbInst.Items.Add(it)
        for it in VU.BODY_TYPES:self.cbBody.Items.Add(it)
        for it in VU.TEMPLATES:self.cbTmpl.Items.Add(it[0])
        for item in VU.HX_KINDS:self.cbHX.Items.Add(item)
        self.cbHX.Items.Add(u'Без рекуператора')
        self.btnTmpl.Content=u'Сброс секций'
        self.push_to_fields()
        if doc.IsFamilyDocument:
            self.cbLoad.IsChecked=False
            self.cbLoad.IsEnabled=False
        self.set_name()
        # обработчики
        self.cbMode.SelectionChanged += self.on_mode
        self.cbInst.SelectionChanged += self.on_inst
        self.cbBody.SelectionChanged += self.on_body
        self.tbName.TextChanged += self.on_name
        for tb in (self.tbMaker, self.tbModel, self.tbCurrent, self.tbPower, self.tbMass):
            tb.TextChanged += self.on_general
        for tb in (self.tbW, self.tbH):
            tb.TextChanged += self.on_dims
        self.tbD.TextChanged += self.on_len_manual
        self.tbWall.TextChanged += self.on_general
        self.tbCaseProfile.TextChanged += self.on_general
        self.tbOverlap.TextChanged += self.on_overlap
        self.cbHX.SelectionChanged+=self.on_hx
        self.cbRC.SelectionChanged+=self.on_rc
        self.cbFrame.SelectionChanged+=self.on_frame_mode
        for tb in self.frame_fields():tb.TextChanged+=self.on_frame
        self.cbSecType.SelectionChanged += self.on_sec_edit
        self.tbSecQty.TextChanged += self.on_sec_edit
        self.tbSecLen.TextChanged += self.on_sec_edit
        self.btnUp.Click += lambda a,b: self.move_section(-1)
        self.btnDown.Click += lambda a,b: self.move_section(1)
        self.btnSecAdd.Click += self.on_sec_add
        self.btnSecDel.Click += self.on_sec_del
        self.btnTmpl.Click += self.on_tmpl
        self.btnArrange.Click += self.on_arrange
        self.btnCreate.Click += self.on_create
        self.btnClose.Click += lambda s, e: self.Close()
        self.cv.SizeChanged += lambda s, e: self.draw()
        self.cv.MouseLeftButtonDown += self.on_down
        self.cv.MouseMove += self.on_move
        self.cv.MouseLeftButtonUp += self.on_up
        self.cv.MouseWheel += self.on_wheel
        # масштаб окна и клавиши
        self.zoomk = 1.0
        try:
            if CFGW.get('w'):
                self.Width, self.Height = max(1080.0, float(CFGW['w'])), max(700.0, float(CFGW['h']))
            if CFGW.get('left'):
                self.colLeft.Width = GridLength(max(330.0, float(CFGW['left'])))
        except Exception:
            pass
        self.Width=min(self.Width,SystemParameters.WorkArea.Width-24)
        self.Height=min(self.Height,SystemParameters.WorkArea.Height-30)
        self.set_zoomk(float(CFGW.get('zoom', 1.0)))
        self.PreviewMouseWheel += self.on_zoom_wheel
        self.PreviewKeyDown += self.on_zoom_key
        self.Closing += self.on_closing
        for tb in (self.tbW, self.tbH, self.tbD, self.tbWall, self.tbCaseProfile, self.tbCurrent, self.tbPower,
                   self.tbMass, self.tbSecQty, self.tbSecLen, self.tbOverlap)+self.frame_fields():
            tb.PreviewKeyDown += self.on_num_key
        # история
        self.hist, self.hpos, self.restoring = [self.state()], 0, False
        self.htimer = DispatcherTimer()
        self.htimer.Interval = TimeSpan.FromMilliseconds(600)
        self.htimer.Tick += self.on_htick
        self.btnUndo.Click += self.on_undo
        self.btnRedo.Click += self.on_redo
        self.refresh_sections()
        self.update_hist_buttons()
        self.validate()

    # ------------------------------------------------------------ состояние
    def state(self):
        return copy.deepcopy(dict(cfg=self.cfg,sel=self.sel,drafts=self.drafts,mode=self.mode,cache=self.cache))

    @staticmethod
    def same(a, b):
        return a['mode']==b['mode'] and a['cfg']==b['cfg'] and a['drafts']==b['drafts']

    def record(self):
        if self.restoring or 'hist' not in self.__dict__:
            return
        self.htimer.Stop()
        st = self.state()
        if self.same(st, self.hist[self.hpos]):
            return
        del self.hist[self.hpos + 1:]
        self.hist.append(st)
        if len(self.hist) > 200:
            self.hist.pop(0)
        self.hpos = len(self.hist) - 1
        self.update_hist_buttons()

    def kick_hist(self):
        if self.restoring or 'htimer' not in self.__dict__:
            return
        self.htimer.Stop()
        self.htimer.Start()

    def on_htick(self, sender, e):
        self.record()

    def restore(self, st):
        self.restoring = True
        self.busy = True
        try:
            self.mode=st['mode']
            self.target=None
            self.cache=copy.deepcopy(st['cache'])
            self.drafts=copy.deepcopy(st['drafts'])
            self.cfg=copy.deepcopy(st['cfg'])
            self.sel = st.get('sel', 0)
            self.push_to_fields()
        finally:
            self.busy = False
        self.refresh_sections()
        self.validate()
        self.restoring = False
        self.update_hist_buttons()

    def on_undo(self, sender, e):
        self.record()
        if self.hpos > 0:
            self.hpos -= 1
            self.restore(self.hist[self.hpos])
            self.tbStatus.Text = u'Назад: шаг %d из %d. ' % (self.hpos + 1, len(self.hist)) + self.tbStatus.Text

    def on_redo(self, sender, e):
        self.record()
        if self.hpos < len(self.hist) - 1:
            self.hpos += 1
            self.restore(self.hist[self.hpos])

    def update_hist_buttons(self):
        self.btnUndo.IsEnabled = self.hpos > 0
        self.btnRedo.IsEnabled = self.hpos < len(self.hist) - 1

    # ------------------------------------------------------------ масштаб окна
    def set_zoomk(self, z):
        self.zoomk = round(max(0.6, min(1.6, z)), 2)
        self.leftRoot.LayoutTransform = ScaleTransform(self.zoomk, self.zoomk)
        self.svLeft.HorizontalScrollBarVisibility = ScrollBarVisibility.Auto if self.zoomk > 1.001 else ScrollBarVisibility.Disabled
        CFGW['zoom'] = self.zoomk

    def on_zoom_wheel(self, sender, e):
        if Keyboard.Modifiers & ModifierKeys.Control == ModifierKeys.Control:
            self.set_zoomk(self.zoomk + (0.05 if e.Delta > 0 else -0.05))
            self.tbStatus.Text = u'Масштаб окна %d %% (Ctrl+колесо, Ctrl+0 — 100 %%)' % int(self.zoomk * 100)
            e.Handled = True

    def on_zoom_key(self, sender, e):
        ctrl = Keyboard.Modifiers & ModifierKeys.Control == ModifierKeys.Control
        shift = Keyboard.Modifiers & ModifierKeys.Shift == ModifierKeys.Shift
        if ctrl and e.Key in (Key.D0, Key.NumPad0):
            self.set_zoomk(1.0)
            e.Handled = True
        elif ctrl and (e.Key == Key.Y or (e.Key == Key.Z and shift)):
            self.on_redo(None, None)
            e.Handled = True
        elif ctrl and e.Key == Key.Z:
            self.on_undo(None, None)
            e.Handled = True

    def on_num_key(self, sender, e):
        step = {Key.Up: 1, Key.Down: -1, Key.PageUp: 5, Key.Next: -5}.get(e.Key)
        if step is None or int(Keyboard.Modifiers) != 0:
            return
        try:
            val = float((sender.Text or u'0').replace(u',', u'.'))
        except ValueError:
            return
        sender.Text = VU.fmt(val+step if sender in self.edge_fields() else max(0.0, val + step))
        sender.CaretIndex = len(sender.Text)
        e.Handled = True

    def on_closing(self, sender, e):
        self.htimer.Stop()
        try:
            CFGW['w'], CFGW['h'] = self.ActualWidth, self.ActualHeight
            CFGW['left'] = self.colLeft.ActualWidth
        except Exception:
            pass
        save_cfg()

    # ------------------------------------------------------------ поля ↔ конфигурация
    def push_to_fields(self):
        """Записать конфигурацию в поля (после отката истории)."""
        c = self.cfg
        self.busy = True
        try:
            self.tbMaker.Text = c['maker']
            self.tbModel.Text = c['model']
            self.cbMode.SelectedIndex=self.mode
            self.cbInst.Visibility=Visibility.Visible if self.mode==2 else Visibility.Collapsed
            self.cbBody.IsEnabled=True
            self.cbSecType.Items.Clear()
            for item in VU.SECTIONS+([VU.HX] if self.mode==2 else []):self.cbSecType.Items.Add(item)
            self.cbSecType.SelectedIndex=0
            base=self.rows()[0]
            self.cbFrame.SelectedIndex=0 if base['frame_auto'] else 1
            self.tbInset.Text=VU.fmt(base['frame_inset'])
            for field,value in zip(self.edge_fields(),VU.frame_offsets(base)):field.Text=VU.fmt(value)
            self.tbProfile.Text=VU.fmt(base['frame_profile'])
            self.tbFrameH.Text=VU.fmt(base['frame_h'])
            self.tbFrameD.Text=VU.fmt(VU.frame_dims(self.base_row())[0])
            self.tbFrameW.Text=VU.fmt(VU.frame_dims(base)[1])
            self.show_frame()
            self.lblD.Text=u'Длина (Д) — вручную' if c.get('D_manual') else u'Длина (Д) — расчёт'
            self.tbName.Text = c.get('name') or self.auto_name()
            self.tbCurrent.Text = VU.fmt(c['current'])
            self.tbPower.Text = VU.fmt(c['power'])
            self.tbMass.Text = VU.fmt(c['mass'])
            self.tbW.Text = VU.fmt(c['W'])
            self.tbH.Text = VU.fmt(c['H'])
            self.tbD.Text = VU.fmt(c['D'])
            self.tbWall.Text = VU.fmt(c['wall'])
            self.tbCaseProfile.Text=VU.fmt(c.get('case_profile',0.))
            self.tbOverlap.Text = VU.fmt(c.get('overlap') or 0.0)
            self.cbTmpl.SelectedIndex=VU.INSTALL_TYPES.index(c['inst'])
            self.tbName.Tag=u'руками' if c['name'] and c['name']!=self.auto_name() else None
            self.build_ports()
            if self.cbInst.SelectedIndex != VU.INSTALL_TYPES.index(c['inst']):
                self.cbInst.SelectedIndex = VU.INSTALL_TYPES.index(c['inst'])
            self.cbBody.SelectedItem=base['body']
        finally:
            self.busy = False

    def pull_from_fields(self):
        """Забрать значения из полей в конфигурацию."""
        c = self.cfg
        c['maker'] = self.tbMaker.Text.strip()
        c['model'] = self.tbModel.Text.strip()
        c['name'] = self.tbName.Text.strip()
        c['current'] = VU.num(self.tbCurrent.Text, c['current'])
        c['power'] = VU.num(self.tbPower.Text, c['power'])
        c['mass'] = VU.num(self.tbMass.Text, c['mass'])
        c['wall'] = VU.num(self.tbWall.Text, c['wall'])
        c['case_profile']=VU.num(self.tbCaseProfile.Text)
        c['overlap'] = VU.num(self.tbOverlap.Text, c.get('overlap') or 0.0)
        base=self.rows()[0]
        if base['body']==VU.BODY_TYPES[0]:
            base['frame_profile']=VU.num(self.tbProfile.Text)
            base['frame_h']=VU.num(self.tbFrameH.Text)
            if base['frame_auto']:
                base['frame_inset']=VU.num(self.tbInset.Text)
            else:
                base['frame_edges']=tuple(VU.num(t.Text) for t in self.edge_fields())
                base['frame_D'],base['frame_W']=VU.frame_dims(self.base_row())[:2]
            self.show_frame()
        for (row,key),(line,side,tw,th,cb,title) in self.controls.items():
            track=self.rows()[row]
            track['conn'][key]=dict(w=VU.num(tw.Text),h=VU.num(th.Text),kind=cb.SelectedIndex,side=side.SelectedItem)
            if key=='outlet':track['conn']['side']=side.SelectedItem
        if self.mode==2:self.sync_pair()
        return c

    def auto_name(self):
        return u'Приточно-вытяжная установка '+self.cfg['model'] if self.mode==2 else VU.auto_name(self.cfg)

    def rows(self):
        if self.mode!=2:return [self.cfg]
        tracks=dict(self.drafts)
        tracks[self.cfg['inst']]=self.cfg
        return [tracks[k] for k in VU.INSTALL_TYPES]

    def on_mode(self,sender,e):
        if self.busy or sender.SelectedIndex<0 or sender.SelectedIndex==self.mode:return
        self.record()
        self.cache[self.mode]=(self.cfg,self.drafts,self.sel)
        self.mode=sender.SelectedIndex
        self.target=None
        if self.mode in self.cache:
            self.cfg,self.drafts,self.sel=self.cache.pop(self.mode)
        else:
            self.sel=0
            self.cfg=VU.default_cfg(self.mode) if self.mode!=2 else VU.pair_track(0)
            self.drafts={VU.INSTALL_TYPES[1]:VU.pair_track(1)} if self.mode==2 else {}
        self.push_to_fields()
        self.refresh_sections()
        self.validate()
        self.record()
        self.svLeft.ScrollToTop()

    def crossed(self):
        return self.mode==2 and VU.plate_pair(*self.rows())

    def base_row(self):
        return VU.physical_rows(self.pair())[0] if self.crossed() else self.rows()[0]

    def pipe_cfg(self):
        # Геометрия штуцеров зависит от высоты яруса выбранной секции.
        if self.crossed():
            pair=self.pair()
            target=(VU.INSTALL_TYPES.index(self.cfg['inst']),self.sel)
            for track in VU.physical_rows(pair):
                if target in track['_sources']:return dict(self.cfg,H=track['H'])
        return self.cfg

    def build_ports(self):
        from System.Windows.Controls import TextBox,ComboBox
        self.controls={}
        self.portGrid.Children.Clear()
        for row,track in enumerate(self.rows()):
            name=u'Приток' if track['inst']==VU.INSTALL_TYPES[0] else u'Вытяжка'
            if self.mode==2:
                title=TextBlock()
                title.Text=name+(u'   ·   вход вверху, выход внизу' if self.crossed() else u'')
                title.Foreground=brush(39,112,127) if not row else brush(146,93,30)
                title.Margin=Thickness(0,3,0,1)
                self.portGrid.Children.Add(title)
            for key,label in (('inlet',u'Вход'),('outlet',u'Выход')):
                line=Grid()
                for px in (47,82,50,50,0):
                    col=ColumnDefinition()
                    col.Width=GridLength(px) if px else GridLength(1,GridUnitType.Star)
                    line.ColumnDefinitions.Add(col)
                t,side,tw,th,cb=TextBlock(),ComboBox(),TextBox(),TextBox(),ComboBox()
                t.Text=label
                t.VerticalAlignment=VerticalAlignment.Center
                t.Margin=Thickness(3,0,0,0)
                data=track['conn'][key]
                allow_top=self.mode!=2 or (key=='inlet' if self.crossed() else row==1)
                for it in VU.CONN_SIDES[:3 if allow_top else 2]:side.Items.Add(it)
                if not allow_top and VU.side_of(track['conn'],key)==VU.CONN_SIDES[2]:
                    data['side']=VU.CONN_SIDES[int((VU.direction(track)>0)==(key=='outlet'))]
                side.SelectedItem=VU.side_of(track['conn'],key)
                for it in VU.ENDS:cb.Items.Add(it)
                cb.SelectedIndex=data['kind']
                tw.Text,th.Text=VU.fmt(data['w']),VU.fmt(data['h'])
                self.controls[row,key]=(line,side,tw,th,cb,name+u' · '+label)
                for i,obj in enumerate((t,side,tw,th,cb)):
                    Grid.SetColumn(obj,i)
                    if i:
                        obj.Margin=Thickness(1,2,4,2)
                        obj.Tag=(row,key)
                        obj.ToolTip=name+u' · '+label
                        obj.GotKeyboardFocus+=self.on_port_focus
                    line.Children.Add(obj)
                self.portGrid.Children.Add(line)
                for tb in (tw,th):
                    tb.PreviewKeyDown+=self.on_num_key
                    tb.TextChanged+=self.on_conn
                cb.SelectionChanged+=self.on_conn
                side.SelectionChanged+=self.on_conn
        self.show_target()

    def show_target(self):
        for k,fields in self.controls.items():
            fields[0].Background=brush(185,235,204) if k==self.target else brush(0,0,0,0)
        self.gbPorts.Header=u'Присоединения, мм' if self.target not in self.controls else self.controls[self.target][-1]+u' · мм'

    def on_port_focus(self,sender,e):
        if self.busy or sender.Tag not in self.controls:return
        self.target=sender.Tag
        self.show_target()
        self.draw()

    def sync_pair(self):
        c=self.cfg
        other=self.drafts[VU.INSTALL_TYPES[1-VU.INSTALL_TYPES.index(c['inst'])]]
        for k in ('maker','model','current','mass','power','name','case_profile'):
            other[k]=c[k]

        rc=next((s for s in c['sections'] if s['type']==VU.RC),None)
        if rc:
            for sec in other['sections']:
                if sec['type']==VU.RC and sec['len']!=rc['len']:
                    sec['len']=rc['len']
                    other['D']=VU.calc_length(other['sections'],other['overlap'])
                    other['D_manual']=False
        hx=next((s for s in c['sections'] if s['type']==VU.HX),None)
        if hx and hx['len']>0:
            for sec in other['sections']:
                if sec['type']==VU.HX:sec['hx']=hx.get('hx',VU.HX_KINDS[0])
                if sec['type']==VU.HX and sec['len']!=hx['len']:
                    sec['len']=hx['len']
                    other['D']=VU.calc_length(other['sections'],other['overlap'])
                    other['D_manual']=False

    def pair(self):
        if self.mode!=2:return self.cfg
        rows=dict(self.drafts)
        rows[self.cfg['inst']]=self.cfg
        return VU.pair_config(rows[VU.INSTALL_TYPES[0]],rows[VU.INSTALL_TYPES[1]])

    def set_name(self):
        """Наименование — по типу установки и модели, пока его не правили руками."""
        if self.busy:
            return
        if not self.tbName.Tag:
            self.busy = True
            try:
                self.tbName.Text = self.auto_name()
            finally:
                self.busy = False

    def on_name(self, sender, e):
        if not self.busy:
            self.tbName.Tag = u'руками' if self.tbName.Text else None
            self.validate()

    def on_inst(self, sender, e):
        if self.busy or not self.cbInst.SelectedItem:
            return
        self.record()
        self.target=None
        self.drafts[self.cfg['inst']]=copy.deepcopy(self.cfg)
        self.cfg=self.drafts.pop(VU.INSTALL_TYPES[self.cbInst.SelectedIndex])
        self.sel=0
        self.push_to_fields()
        self.refresh_sections(0)
        self.validate()
        self.record()

    def on_body(self, sender, e):
        if self.busy or not self.cbBody.SelectedItem:
            return
        self.rows()[0]['body']=self.cbBody.SelectedItem
        self.show_frame()
        self.validate()

    def edge_fields(self):
        return self.tbLeftGap,self.tbRightGap,self.tbFrontGap,self.tbBackGap

    def frame_fields(self):
        return (self.tbFrameD,self.tbFrameW,self.tbFrameH,self.tbInset,self.tbProfile)+self.edge_fields()

    def show_frame(self):
        base=self.rows()[0]
        auto=base['frame_auto']
        self.gbFrame.Visibility=Visibility.Visible if base['body']==VU.BODY_TYPES[0] else Visibility.Collapsed
        self.tbInset.IsEnabled=auto
        self.lblInset.Visibility=self.tbInset.Visibility=Visibility.Visible if auto else Visibility.Collapsed
        self.pnlEdges.Visibility=Visibility.Collapsed if auto else Visibility.Visible
        for t in self.edge_fields():t.IsEnabled=not auto
        self.tbFrameD.IsEnabled=self.tbFrameW.IsEnabled=not auto
        busy=self.busy
        self.busy=True
        try:
            d,w,h,r=VU.frame_dims(self.base_row())
            for t,value in ((self.tbFrameD,d),(self.tbFrameW,w)):
                if auto or t!=getattr(self,'editing_dimension',None):
                    if t.Text!=VU.fmt(value):t.Text=VU.fmt(value)
        finally:self.busy=busy

    def on_frame_mode(self,sender,e):
        if self.busy:return
        base=self.rows()[0]
        auto=self.cbFrame.SelectedIndex==0
        if not auto:
            edges=base.get('frame_edges',VU.frame_offsets(base))
            self.busy=True
            try:
                for t,value in zip(self.edge_fields(),edges):t.Text=VU.fmt(value)
            finally:self.busy=False
        base['frame_auto']=auto
        self.validate()
        if not auto:self.svLeft.ScrollToBottom()

    def set_shared(self,kind,enabled,hx=0):
        self.record()
        rows=self.rows()
        VU.set_shared(rows,kind,enabled,hx)
        self.sel=next((i for i,s in enumerate(self.cfg['sections']) if s['type']==kind),max(0,min(self.sel,len(self.cfg['sections'])-1)))
        self.target=None
        self.push_to_fields()
        self.refresh_sections()
        self.validate()
        self.record()

    def on_rc(self,sender,e):
        if self.busy or self.mode!=2 or sender.SelectedIndex<0:return
        self.set_shared(VU.RC,sender.SelectedIndex==1)
        self.reveal(self.hxPanel)

    def on_hx(self,sender,e):
        if self.busy or self.mode!=2 or sender.SelectedIndex<0:return
        self.set_shared(VU.HX,sender.SelectedIndex<len(VU.HX_KINDS),sender.SelectedIndex)

    def on_general(self, sender, e):
        if self.busy:
            return
        self.pull_from_fields()
        self.set_name()
        self.validate()

    def on_dims(self, sender, e):
        if self.busy:
            return
        self.cfg['W'] = VU.num(self.tbW.Text, self.cfg['W'])
        if sender==self.tbW and any(s['type'] in (VU.HX,VU.RC) for s in self.cfg['sections']):
            for other in self.drafts.values():other['W']=self.cfg['W']
        self.cfg['H'] = VU.num(self.tbH.Text, self.cfg['H'])
        self.refresh_pipes()
        self.validate()

    def on_len_manual(self, sender, e):
        """Правка длины корпуса руками — помечаем, дальше не пересчитываем."""
        if self.busy:
            return
        self.cfg['D'] = VU.num(self.tbD.Text, self.cfg['D'])
        self.cfg['D_manual'] = True
        self.lblD.Text = u'Длина (Д) — вручную'
        self.validate()

    def on_overlap(self, sender, e):
        """Напуск секций: длина корпуса пересчитывается, если не задана руками."""
        if self.busy:
            return
        self.cfg['overlap'] = VU.num(self.tbOverlap.Text, self.cfg.get('overlap') or 0.0)
        self.refresh_pipes()
        self.recalc_len()
        self.validate()

    def on_frame(self, sender, e):
        if self.busy:
            return
        base=self.rows()[0]
        self.editing_dimension=sender
        try:
            if not base['frame_auto'] and sender in (self.tbFrameD,self.tbFrameW):
                length=sender==self.tbFrameD
                fields=self.edge_fields()[:2] if length else self.edge_fields()[2:]
                gap=(self.base_row()['D' if length else 'W']-VU.num(sender.Text))/2.
                self.busy=True
                try:
                    for field in fields:field.Text=VU.fmt(gap)
                finally:self.busy=False
            self.validate()
        finally:self.editing_dimension=None

    def on_conn(self, sender, e):
        if self.busy:return
        row,key=sender.Tag
        self.target=(row,key)
        self.show_target()
        if sender==self.controls[row,key][1] and sender.SelectedIndex in (0,1):
            # Вместе разворачиваем торцевую пару. Верхний отвод остаётся сверху.
            self.busy=True
            try:
                for (i,k),fields in self.controls.items():
                    other=fields[1]
                    if other!=sender and other.SelectedIndex!=2:
                        other.SelectedIndex=sender.SelectedIndex if (i==row)==(k==key) else 1-sender.SelectedIndex
            finally:self.busy=False
        self.validate()

    # ------------------------------------------------------------ секции

    def move_section(self, delta):
        secs = self.cfg['sections']
        i,j = self.sel,self.sel+delta
        if not 0 <= j < len(secs):return
        self.record()
        secs[i],secs[j] = secs[j],secs[i]
        self.refresh_sections(j)
        self.validate()
        self.record()

    def refresh_sections(self, sel=None, edit=True):
        """Перерисовать таблицу секций."""
        from System.Windows.Controls import Grid, TextBlock, Border
        from System.Windows import Thickness

        gr = self.grSec
        gr.Children.Clear()
        gr.RowDefinitions.Clear()
        self.sec_rows = []
        secs = self.cfg['sections']
        if sel is None:
            sel = self.sel
        sel = max(0, min(sel, max(0, len(secs) - 1)))
        self.sel = sel
        # заголовок
        def columns(row):
            for width in (32,0,58,77):
                col=ColumnDefinition()
                col.Width=GridLength(width) if width else GridLength(1,GridUnitType.Star)
                row.ColumnDefinitions.Add(col)
        hr=Grid()
        columns(hr)
        caps=(u'№',u'Тип секции',u'Шт.',u'Д, мм')
        for i, cap in enumerate(caps):
            tb = TextBlock()
            tb.Text = cap
            tb.FontSize = 11
            tb.Foreground = C_DIM
            Grid.SetColumn(tb, i)
            hr.Children.Add(tb)
        gr.RowDefinitions.Add(RowDefinition())
        gr.Children.Add(hr)
        Grid.SetRow(hr, 0)
        for i, s in enumerate(secs):
            row = Grid()
            columns(row)
            vals = (u'%d' % (i + 1), VU.section_label(s), u'%d' % int(s['qty']), VU.fmt(s['len']))

            for j, v in enumerate(vals):
                tb = TextBlock()
                tb.Text = v
                tb.TextWrapping = TextWrapping.Wrap
                tb.FontSize = 12
                tb.VerticalAlignment = VerticalAlignment.Center
                tb.Margin = Thickness(0, 2, 0, 2)
                tb.Foreground = brush(27, 31, 28)
                Grid.SetColumn(tb, j)
                row.Children.Add(tb)
            row.Background = C_SEL if i == sel else brush(0, 0, 0, 0)
            row.MouseLeftButtonDown += self.make_select(i)
            gr.RowDefinitions.Add(RowDefinition())
            gr.Children.Add(row)
            Grid.SetRow(row, i + 1)
            self.sec_rows.append(row)
        label=self.cbInst.SelectedItem if self.mode==2 else self.cbMode.SelectedItem
        self.gbSec.Header=u'%s  ·  %02d  %s'%(label,sel+1,secs[sel]['type']) if secs else u'Добавьте секцию'
        hx=next((s for row in self.rows() for s in row['sections'] if s['type']==VU.HX),None)
        self.rcPanel.Visibility=self.hxPanel.Visibility=Visibility.Visible if self.mode==2 else Visibility.Collapsed
        busy=self.busy
        self.busy=True
        try:
            self.cbHX.SelectedIndex=VU.hx_kind(hx) if hx else len(VU.HX_KINDS)
            self.cbRC.SelectedIndex=int(any(s['type']==VU.RC for q in self.rows() for s in q['sections']))
            rc=bool(secs and secs[sel]['type']==VU.RC)
            if rc and not self.cbSecType.Items.Contains(VU.RC):self.cbSecType.Items.Add(VU.RC)
            if not rc and self.cbSecType.Items.Contains(VU.RC):self.cbSecType.Items.Remove(VU.RC)
            self.cbSecType.IsEnabled=self.tbSecQty.IsEnabled=not rc
            self.btnSecAdd.IsEnabled=not rc
        finally:self.busy=busy
        if self.mode==2:
            tier=u'нижний' if self.cbInst.SelectedIndex==0 else u'верхний'
            self.gbBody.Header=u'Корпус  ·  '+tier+u' ярус, мм'
            if self.crossed() and secs:
                hx_idx=next(j for j,s in enumerate(secs) if s['type']==VU.HX)
                tier=u'оба яруса' if secs[sel]['type'] in (VU.HX,VU.RC) else (u'верхний ярус' if sel<hx_idx else u'нижний ярус')
                self.gbSec.Header+=u'  ·  '+tier
        else:self.gbBody.Header=u'Корпус  ·  '+label+u', мм'
        self.btnUp.IsEnabled = sel>0
        self.btnDown.IsEnabled = sel+1<len(secs)
        if edit:self.load_editor()
        self.refresh_pipes(edit)
        if self.mode==2:
            self.lblD.Text=u'Длина по потоку, мм' if self.crossed() else (u'Длина (Д) — вручную' if self.cfg.get('D_manual') else u'Длина (Д) — расчёт')

    def refresh_pipes(self,rebuild=False):
        from System.Windows.Controls import TextBox,ComboBox
        sections=self.cfg['sections']
        sec=sections[self.sel] if 0<=self.sel<len(sections) else None
        enabled=sec and sec['type'] in VU.PIPE_TYPES
        self.pipePanel.Visibility=Visibility.Visible if enabled else Visibility.Collapsed
        if not enabled:
            self.pipe_fields={}
            self.pipeGrid.Children.Clear()
            return
        busy=self.busy
        self.busy=True
        try:
            mode=sec.get('pipe_mode',0)
            self.cbPipeMode.SelectedIndex=mode
            show_supply=mode==0 and sec['type'] in (u'Нагрев',u'Охлаждение')
            self.supplyRow.Visibility=Visibility.Visible if show_supply else Visibility.Collapsed
            self.cbSupply.SelectedIndex=1 if sec.get('supply_top') else 0
            hints={u'Нагрев':u'Вход и выход симметричны по высоте.',
                   u'Охлаждение':u'Вход и выход симметричны по высоте. Дренаж у низа.',
                   u'Увлажнитель':u'Вход и дренаж симметричны по высоте.'}
            self.pipeHint.Text=(hints[sec['type']],u'X — от левого края на виде спереди, Z — от низа до оси.',
                                u'Трубные соединители этой секции отключены.')[mode]
            items=VU.pipe_layout(self.pipe_cfg(),self.sel) if mode!=2 else []
            if rebuild or set(self.pipe_fields)!=set(p['role'] for p in items):
                self.pipeGrid.Children.Clear()
                self.pipe_fields={}
                if not items:return
                def line():
                    g=Grid()
                    for value in (55,88,0,0,0,0):
                        col=ColumnDefinition()
                        col.Width=GridLength(value) if value else GridLength(1,GridUnitType.Star)
                        g.ColumnDefinitions.Add(col)
                    self.pipeGrid.Children.Add(g)
                    return g
                def put(g,x,j):
                    x.Margin=Thickness(0,1,3,2)
                    x.VerticalAlignment=VerticalAlignment.Center
                    Grid.SetColumn(x,j)
                    g.Children.Add(x)
                header=line()
                for j,label in enumerate((u'Узел',u'Сторона',u'Ø',u'Длина',u'X',u'Z')):
                    t=TextBlock()
                    t.Text=label
                    t.FontSize=11.
                    t.Foreground=C_DIM
                    put(header,t,j)
                for p in items:
                    role=p['role']
                    row=line()
                    label=TextBlock()
                    label.Text=role
                    label.FontSize=12
                    label.Foreground=brush(20,117,129) if role==u'Вход' else brush(155,91,36) if role==u'Выход' else brush(77,94,105)
                    put(row,label,0)
                    fields={}
                    self.pipe_fields[role]=fields
                    for j,(key,hint) in enumerate(zip(('side','diam','length','y','z'),(u'Грань корпуса',u'Диаметр, мм',u'От корпуса до торца, мм',u'От левого края секции, мм',u'От низа секции, мм')),1):
                        t=ComboBox() if key=='side' else TextBox()
                        t.Tag=(role,key)
                        t.ToolTip=role+u' · '+hint
                        t.Padding=Thickness(3,3,2,3)
                        t.FontSize=12.
                        if key=='side':
                            for name in VU.PIPE_SIDES:t.Items.Add(name)
                            t.SelectedIndex=p[key]
                            t.SelectionChanged+=self.on_pipe
                        else:
                            t.Text=VU.fmt(p[key])
                            t.IsEnabled=key not in ('y','z') or mode==1
                            t.PreviewKeyDown+=self.on_num_key
                            t.TextChanged+=self.on_pipe
                        put(row,t,j)
                        fields[key]=t
            elif mode==0:
                for p in items:
                    for key in ('y','z'):
                        self.pipe_fields[p['role']][key].Text=VU.fmt(p[key])
        finally:self.busy=busy

    def on_supply(self,sender,e):
        if self.busy or sender.SelectedIndex<0:return
        sec=self.cfg['sections'][self.sel]
        if sec.get('pipe_mode',0)!=0 or sec['type'] not in (u'Нагрев',u'Охлаждение'):return
        self.record()
        # Отмена должна возвращать к патрубкам выбранной секции.
        self.hist[self.hpos]['sel']=self.sel
        if sender.SelectedIndex==1:sec['supply_top']=True
        else:sec.pop('supply_top',None)
        self.refresh_pipes()
        self.validate()
        self.record()

    def on_pipe_mode(self,sender,e):
        if self.busy or sender.SelectedIndex<0:return
        self.record()
        sec=self.cfg['sections'][self.sel]
        if sender.SelectedIndex==1:
            for p in VU.pipe_layout(self.pipe_cfg(),self.sel):
                data=sec.setdefault('pipes',{}).setdefault(p['role'],{})
                for k in ('y','z'):data.setdefault(k,p[k])
        sec['pipe_mode']=sender.SelectedIndex
        self.refresh_pipes(True)
        self.validate()
        self.record()

    def on_pipe(self,sender,e):
        if self.busy:return
        role,key=sender.Tag
        sec=self.cfg['sections'][self.sel]
        data=sec.setdefault('pipes',{}).setdefault(role,{})
        data[key]=sender.SelectedIndex if key=='side' else VU.num(sender.Text)
        if key=='diam':self.refresh_pipes()
        self.validate()


    def make_select(self, i):
        def handler(s, e):
            self.on_select(i)
        return handler

    def on_select(self, i):
        self.target=None
        self.show_target()
        self.sel = i
        self.refresh_sections(i)
        self.draw()
        self.reveal(self.gbSec)

    def reveal(self,panel):
        self.svLeft.UpdateLayout()
        offset=self.svLeft.VerticalOffset+panel.TranslatePoint(Point(0,0),self.svLeft).Y
        self.svLeft.ScrollToVerticalOffset(max(0.,offset-45.*self.zoomk))
        self.svLeft.UpdateLayout()

    def load_editor(self):
        """Поля редактора — по выбранной секции."""
        secs = self.cfg['sections']
        self.busy = True
        try:
            if 0 <= self.sel < len(secs):
                s = secs[self.sel]
                self.cbSecType.SelectedItem=s['type']
                self.tbSecQty.Text = u'%d' % int(s['qty'])
                self.tbSecLen.Text = VU.fmt(s['len'])
            else:
                self.tbSecQty.Text = u'1'
                self.tbSecLen.Text = u'600'
        finally:
            self.busy = False

    def on_sec_edit(self, sender, e):
        """Правка полей секции — в выбранную строку."""
        if self.busy:
            return
        secs = self.cfg['sections']
        if not (0 <= self.sel < len(secs)):
            return
        self.target=None
        self.show_target()
        s = secs[self.sel]
        if sender == self.cbSecType and self.cbSecType.SelectedItem:
            if s['type']!=self.cbSecType.SelectedItem:
                s.pop('pipes',None)
                s.pop('pipe_mode',None)
                s.pop('supply_top',None)
            s['type']=self.cbSecType.SelectedItem
            if s['type']==VU.HX:s['hx']=self.cbHX.SelectedItem if self.cbHX.SelectedItem in VU.HX_KINDS else VU.HX_KINDS[0]
            else:s.pop('hx',None)
        elif sender == self.tbSecQty:
            qty=VU.num(self.tbSecQty.Text)
            q=int(qty) if 0 < qty <= 999 and qty==int(qty) else 0
            s['qty']=q

        elif sender == self.tbSecLen:
            s['len']=VU.num(self.tbSecLen.Text)
        self.recalc_len()
        self.refresh_sections(self.sel,False)
        self.validate()

    def on_sec_add(self, sender, e):
        t = self.cbSecType.SelectedItem or VU.SECTIONS[0]
        sec=dict(type=t,qty=1,len=600.)
        if t==VU.HX:sec['hx']=self.cbHX.SelectedItem if self.cbHX.SelectedItem in VU.HX_KINDS else VU.HX_KINDS[0]
        self.cfg['sections'].append(sec)
        self.sel = len(self.cfg['sections']) - 1
        self.recalc_len()
        self.refresh_sections(self.sel)
        self.validate()

    def on_sec_del(self, sender, e):
        secs = self.cfg['sections']
        if not secs:
            return
        i = max(0, min(self.sel, len(secs) - 1))
        if self.mode==2 and secs[i]['type'] in (VU.RC,VU.HX):
            self.set_shared(secs[i]['type'],False)
            return
        del secs[i]
        self.sel = max(0, min(i, len(secs) - 1))
        self.recalc_len()
        self.refresh_sections(self.sel)
        self.validate()

    def on_tmpl(self, sender, e):
        """Шаблон сборки — заменить состав секций."""
        name = self.cbTmpl.SelectedItem
        self.record()
        self.cfg['D_manual']=False
        self.lblD.Text=u'Длина (Д) — расчёт'
        i=self.cbInst.SelectedIndex
        self.cfg['sections']=VU.pair_track(i)['sections'] if self.mode==2 else VU.template_sections(i)
        if self.mode==2:
            other=self.rows()[1-i]
            for kind in (VU.HX,VU.RC):
                ref=next((part for part in other['sections'] if part['type']==kind),None)
                VU.set_shared(self.rows(),kind,ref is not None,VU.hx_kind(ref) if ref and kind==VU.HX else 0)
                if ref:
                    for part in self.cfg['sections']:
                        if part['type']==kind:part['len']=ref['len']
        self.sel = 0
        self.recalc_len()
        self.refresh_sections(0)
        self.validate()

    def on_arrange(self, sender, e):
        """Расставить: длина корпуса — по сумме длин секций."""
        self.cfg['D_manual'] = False
        self.lblD.Text = u'Длина (Д) — расчёт'
        self.recalc_len()
        self.validate()

    def recalc_len(self):
        """Пересчитать длину корпуса по секциям с учётом напуска (если не задана руками).

        Раньше здесь стояла сумма длин без вычета напуска (3300 мм), а проверка checks()
        считает расчётную длину с напуском (3000 мм) — окно само себя блокировало."""
        if self.cfg.get('D_manual'):
            return
        tot = VU.calc_length(self.cfg['sections'], self.cfg.get('overlap') or 0.0)
        self.cfg['D'] = tot
        self.busy = True
        try:
            self.tbD.Text = VU.fmt(tot)
        finally:
            self.busy = False

    # ------------------------------------------------------------ проверка
    def validate(self):
        self.kick_hist()
        c = self.cfg
        self.pull_from_fields()
        pair=self.pair()
        errs, warns = VU.pair_checks(pair) if self.mode==2 else VU.checks(c)
        numeric=[self.tbW,self.tbH,self.tbD,self.tbMass,self.tbCurrent,self.tbPower,self.tbWall,self.tbCaseProfile,self.tbOverlap,self.tbSecQty,self.tbSecLen]
        for fields in self.controls.values():numeric.extend(fields[2:4])
        for fields in self.pipe_fields.values():
            numeric.extend(t for key,t in fields.items() if key!='side' and t.IsEnabled)
        if any(not t.Text.strip() or VU.num(t.Text,None) is None for t in numeric):
            errs.insert(0,u'Исправьте числовое поле. Для пустого значения введите 0.')
        if self.rows()[0]['body']==VU.BODY_TYPES[0] and any(t.IsEnabled and (not t.Text.strip() or VU.num(t.Text,None) is None) for t in self.frame_fields()):
            errs.insert(0,u'Проверьте размеры рамы.')
        lines = []
        if errs:
            self.tbStatus.Foreground = C_BAD
            lines.extend(errs)
        else:
            self.tbStatus.Foreground = C_OK
            sizes=u'Корпус  %s × %s × %s мм'%tuple(VU.fmt(pair[k]) for k in ('D','W','H'))
            lines.append(sizes+(u'   ·   '+VU.frame_report(self.base_row()) if self.mode==2 else u'   ·   '+VU.frame_report(c)))
        if warns:
            lines.extend(warns)
        self.tbStatus.Text = u'\n'.join(lines)
        self.btnCreate.IsEnabled = not errs
        self.tbChoice.Text = u''
        if errs:
            self.cv.Children.Clear()
            self.tbView.Text=u'Проверьте параметры'
        else:self.draw()

    # ------------------------------------------------------------ 3D
    def project(self, p):
        return VU.project(p, self.yaw, self.pitch, self.roll)

    def draw(self):
        from System.Windows.Shapes import Polygon,Polyline
        cv=self.cv
        cv.Children.Clear()
        width,height=cv.ActualWidth,cv.ActualHeight
        c=self.cfg
        pair=self.pair()
        paired=self.mode==2
        if width<100 or height<100 or (VU.pair_checks(pair) if paired else VU.checks(c))[0]:return
        sel=self.sel
        sec=c['sections'][sel]
        if self.target in self.controls:
            row,key=self.target
            u0=self.rows()[row]['conn'][key]
            self.tbChoice.Text=u'%s   ·   %s   ·   %s × %s мм   ·   %s'%(self.controls[self.target][-1],u0['side'],VU.fmt(u0['w']),VU.fmt(u0['h']),VU.ENDS[u0['kind']])
        else:self.tbChoice.Text=u'%02d   %s   ·   %s мм   ·   %s шт.'%(sel+1,VU.section_label(sec),VU.fmt(sec['len']),sec['qty'])
        def dim(p):return VU.fmt(p['w'])+u' × '+VU.fmt(p['h'])
        rows=VU.layout(pair) if paired else [(c,0.,0.)]
        self.tbView.Text=u'    |    '.join(u'%s    %s → %s мм'%(q['inst'],dim(q['conn']['inlet']),dim(q['conn']['outlet'])) for q in self.rows())
        parts,_=VU.pair_solids(pair) if paired else VU.solids_plan(c)
        faces=[]
        nozzles=[]
        def shifted(o,u,a,v,b):return VU.offset(VU.offset(o,u,a),v,b)
        def rect(o,u,v,a,b):
            return [self.project(shifted(o,u,i*a/2.,v,j*b/2.)) for i,j in [(-1,-1),(1,-1),(1,1),(-1,1)]]
        for part in parts:
            role=part['role']
            row=part.get('row',0)
            if role=='rcInside' or part.get('internal'):continue
            if role=='pipe':
                if self.project(part['n'])[2]<=.00001:
                    r=part['diam']/2.
                    start,end=part['c'],VU.offset(part['c'],part['n'],part['d'])
                    def ring(c):
                        return [self.project((c[0],c[1]+r*math.cos(j*math.pi/12.),c[2]+r*math.sin(j*math.pi/12.))) for j in range(24)]
                    nozzles.append((self.project(end)[2],ring(start),ring(end),part,part.get('flow',row)))
                continue
            hit=(part['end_key'],part.get('flow',row)) if 'end_key' in part else None
            if role=='end' and part['n'][1]:
                track=rows[row][0]
                ix=0 if part['n'][1]*VU.direction(track)<0 else len(track['sections'])-1
                flow,idx=VU.section_source(track,ix,row)
                hit=(idx,flow)
            if role=='end' and part['n'][2]:continue
            if role in ('blade','body','fabric','divider') and not part.get('holes'):continue
            # Продольные балки закрывают концы внутренних перемычек.
            if role=='frame' and part['b']<=rows[row][0]['frame_profile'] and self.project((0,0,1))[2]<0 and abs(self.project((1,0,0))[2])>.25:continue
            if role=='damper' and self.project((1,0,0))[2]>=0:continue
            axes=[part[k] for k in ('u','v','n')]
            dims=[part[k] for k in ('a','b','d')]
            far=role in ('stub','fabric','valve') and part.get('holes') and self.project(part['n'])[2]>0
            for j in range(3):
                n=axes[j]
                u,v=axes[j-2],axes[j-1]
                nz=self.project(n)[2]
                if abs(nz)<0.001:continue
                o=VU.offset(part['c'],n,(-1 if nz>0 else 1)*dims[j]/2.)
                q=rect(o,u,v,dims[j-2],dims[j-1])
                faces.append((sum(p[2] for p in q)/4.,q,'far' if far else role,hit,abs(nz)))
                if j==2 and nz<0:
                    for x,y,a,b in part.get('holes',[]):
                        mid=shifted(o,u,x,v,y)
                        faces.append((self.project(o)[2]-.01,rect(mid,u,v,a,b),'hole',hit,1.))
        panels={}
        for row,(track,dy,z) in enumerate(rows):
            W,H,D=track['W'],track['H'],track['D']
            for i,(sec,y0,y1) in enumerate(VU.section_spans(track)):
                mid=(y1+y0)/2.+dy
                flow,idx=VU.section_source(track,i,row)
                role='body' if flow==0 else 'return'
                if sec['type']==VU.HX:role='hx'
                if sec['type']==VU.RC:role='rc'
                front=self.project((1,0,0))[2]
                if abs(front)>.001:
                    o=((1 if front<0 else -1)*W/2.,mid,z)
                    q=rect(o,(0,1,0),(0,0,1),y1-y0,H)
                    faces.append((self.project(o)[2],q,role,(idx,flow),abs(front)))
                    if track.get('case_profile'):
                        l,r,b,t=VU.panel_bounds(track,i,y0,y1,False,paired)
                        panels[id(q)]=rect((o[0],mid,z+(b+t)/2.),(0,1,0),(0,0,1),r-l,t-b)
                look=self.project((0,0,1))[2]
                o=(0,mid,z+(1 if look<0 else -1)*H/2.)
                if abs(look)>.001:
                    q=rect(o,(0,1,0),(1,0,0),y1-y0,W)
                    faces.append((self.project(o)[2],q,role,(idx,flow),abs(look)))
                    if look<0 and track.get('case_profile'):
                        l,r,b,t=VU.panel_bounds(track,i,y0,y1,True)
                        panels[id(q)]=rect(o,(0,1,0),(1,0,0),r-l,t-b)
        allpts=[pt for f in faces for pt in f[1]]
        for depth,base,cap,part,row in nozzles:allpts.extend(cap)
        xs,ys=[p[0] for p in allpts],[p[1] for p in allpts]
        k=min((width-72)/max(1,max(xs)-min(xs)),max(10,height-160)/max(1,max(ys)-min(ys)))*self.zoom
        def screen(q):
            return Point(width/2.+(q[0]-(min(xs)+max(xs))/2.)*k,height/2.+(q[1]-(min(ys)+max(ys))/2.)*k)
        colors={'rc':(174,184,214),'return':(201,176,136),'hx':(150,184,171),'far':STUB_RGB,'valve':(193,196,171),'frame':FRAME_RGB,'body':BODY_RGB,'stub':STUB_RGB,'fabric':(87,121,139),'end':BODY_RGB,
                'damper':DAMP_RGB,'hole':(33,50,59)}
        for depth,q,role,i,light in sorted(faces,key=lambda item:(-1 if item[2]=='far' else 2 if item[2]=='damper' else 1 if item[2] in ('stub','hole','fabric','valve') else 0,-item[0])):
            pg=Polygon()
            for pt in q:pg.Points.Add(screen(pt))
            active=self.cbInst.SelectedIndex if paired else 0
            is_port=i is not None and i[0] in ('inlet','outlet')
            chosen=(self.target==(i[1],i[0])) if is_port else (self.target is None and i==(sel,active))
            pg.Fill=shade((117,217,169) if chosen and role!='hole' else colors[role],.68+.32*light)
            pg.Stroke=brush(28,55,61)
            pg.StrokeThickness=1
            if i is not None:
                pg.Tag=('port' if is_port else 'section',i[0],i[1])
                if chosen and is_port:
                    pg.Stroke=brush(91,236,163)
                    pg.StrokeThickness=1.6
            cv.Children.Add(pg)
            if id(q) in panels:
                panel=Polygon()
                for pt in panels[id(q)]:panel.Points.Add(screen(pt))
                panel.Fill=pg.Fill
                panel.Tag=pg.Tag
                panel.Stroke=pg.Stroke
                panel.StrokeThickness=1.
                pg.Fill=shade((166,189,193),.74+.26*light)
                cv.Children.Add(panel)
        for o,n,u,v,prims,idx in (VU.pair_marks(pair) if paired else VU.marks(c)):
            if self.project(n)[2]>-.035:continue
            for pr in prims:
                line=Polyline()
                if pr[0]=='E':
                    x,y,rx,ry,a,b=pr[1:]
                    pts=[(x-ry*math.sin(t),y+rx*math.cos(t)) for t in (a+(b-a)*j/96. for j in range(97))]
                elif pr[0]=='L':pts=[pr[1:3],pr[3:5]]
                else:
                    if pr[0]=='C':x,y,r=pr[1:4];a,b=0.,2*math.pi
                    else:
                        x,y,r=pr[7:10]
                        a,b,m=[math.atan2(pr[j+1]-y,pr[j]-x) for j in (1,3,5)]
                        b=a+(b-a)%(2*math.pi)
                        if (m-a)%(2*math.pi)>b-a:b-=2*math.pi
                    pts=[(x+r*math.cos(t),y+r*math.sin(t)) for t in (a+(b-a)*j/40. for j in range(41))]
                for x,y in pts:line.Points.Add(screen(self.project(shifted(o,u,x,v,y))))
                line.Stroke=brush(18,46,53)
                line.StrokeThickness=1.6
                line.IsHitTestVisible=False
                cv.Children.Add(line)
        # Оболочка по касательным к двум проекциям окружности, торец и ободок.
        for depth,base,cap,part,row in sorted(nozzles,key=lambda it:-it[0]):
            tag=('section',part['section'],row)
            hue=(65,165,185) if part['inlet'] else (132,155,164) if part['system']=='Sanitary' else (229,157,83)
            def paint(points,color):
                shape=Polygon()
                for pt in points:shape.Points.Add(screen(pt))
                shape.Fill=brush(*color)
                shape.Stroke=brush(21,51,59)
                shape.StrokeThickness=1.
                shape.Tag=tag
                shape.ToolTip=part['name']+u'  ·  Ø%s × %s мм'%(VU.fmt(part['diam']),VU.fmt(part['d']))
                cv.Children.Add(shape)
            dx,dy=cap[0][0]-base[0][0],cap[0][1]-base[0][1]
            j=max(range(24),key=lambda j:dx*base[j][1]-dy*base[j][0])
            m=(j+12)%24
            paint(base,hue)
            paint([base[j],base[m],cap[m],cap[j]],hue)
            paint(cap,hue)
            mid=self.project(VU.offset(part['c'],part['n'],part['d']))
            paint([(mid[0]+(p[0]-mid[0])*.66,mid[1]+(p[1]-mid[1])*.66) for p in cap],(27,57,65))
        for i,(track,dy,z) in enumerate(rows):
            arrow=u'→' if VU.direction(track)*self.project((0,1,0))[0]>0 else u'←'
            if abs(self.project((0,1,0))[0])<.12:arrow=u''
            i=VU.INSTALL_TYPES.index(track['inst'])
            label=u'%s  %s   ·   %s мм   ·   %d секц.'%((u'Приток',u'Вытяжка')[i],arrow,VU.fmt(track['D']),len(track['sections']))
            if paired and pair.get('crossed'):
                name=u'Верхний ярус' if i else u'Нижний ярус'
                ends=(u'Вход притока',u'Вход вытяжки') if i else (u'Выход вытяжки',u'Выход притока')
                if VU.direction(track)*self.project((0,1,0))[0]<0:ends=ends[::-1]
                route=(u'%s  →  ◇  ←  %s' if i else u'%s  ←  ◇  →  %s')%ends
                label=u'%s   ·   %s мм     %s'%(name,VU.fmt(track['D']),route)
            if not paired:
                total=track['D']+sum(p['depth'] for p in VU.ports(track) if p['n'][1])
                self.label(u'Длина с узлами  %s мм'%VU.fmt(total),18,height-70,C_TXT,14)
            self.label(label,18,18 if i else height-40,brush(249,214,155) if i else brush(149,219,239),15)
        if VC is not None:VC.draw(cv,self.yaw,self.pitch,self.roll,dark=True)


    def view_name(self):
        if abs(self.pitch) > 80:
            return u'сверху' if self.pitch > 0 else u'снизу'
        if abs(self.yaw) < 45:
            return u'спереди'
        if abs(self.yaw) > 135:
            return u'сзади'
        if self.yaw < 0:
            return u'справа'
        return u'слева'

    def label(self, txt, x, y, br, size, center=False):
        from System.Windows.Controls import TextBlock
        from System.Windows import Size
        t = TextBlock()
        t.Text, t.Foreground, t.FontSize = txt, br, size
        t.IsHitTestVisible = False
        if center:
            t.Measure(Size(1e4, 1e4))
            x -= t.DesiredSize.Width / 2.0
            y -= t.DesiredSize.Height / 2.0
        Canvas.SetLeft(t, x)
        Canvas.SetTop(t, y)
        self.cv.Children.Add(t)

    # ------------------------------------------------------------ мышь
    def on_down(self, sender, e):
        if e.ClickCount == 2:
            self.yaw,self.pitch,self.roll,self.zoom=-68.,23.,0.,1.
            self.draw()
            return
        self.drag = (e.GetPosition(self.cv), self.yaw, self.pitch, e.OriginalSource)
        self.cv.CaptureMouse()

    def on_move(self, sender, e):
        if not self.drag:
            return
        p0, yw, pt = self.drag[0], self.drag[1], self.drag[2]
        p = e.GetPosition(self.cv)
        dx, dy = p.X - p0.X, p.Y - p0.Y
        if abs(dx) + abs(dy) < 3:
            return
        self.yaw = yw - dx * 0.5
        self.pitch = max(-89.9, min(89.9, pt + dy * 0.5))
        self.draw()

    def on_up(self, sender, e):
        if not self.drag:
            return
        p0, src = self.drag[0], self.drag[3]
        self.drag = None
        self.cv.ReleaseMouseCapture()
        p = e.GetPosition(self.cv)
        if abs(p.X - p0.X) + abs(p.Y - p0.Y) < 3:
            tag = getattr(src, 'Tag', None)
            if isinstance(tag,tuple) and tag and tag[0] in ('section','port'):
                self.pick(tag)
            elif isinstance(tag, tuple) and tag and tag[0] == 'cube':
                self.yaw, self.pitch, self.roll = VC.look_from(tag[1], self.yaw)
                self.draw()
            elif isinstance(tag, tuple) and tag and tag[0] == 'roll':
                self.roll = (self.roll + tag[1]) % 360.0
                self.draw()

    def pick(self,tag):
        kind,index,row=tag
        if self.mode==2 and self.cbInst.SelectedIndex!=row:
            self.cbInst.SelectedIndex=row
        if kind=='section':
            self.on_select(index)
            if self.cfg['sections'][index]['type'] in (VU.HX,VU.RC):self.reveal(self.hxPanel)
        else:
            self.target=(row,index)
            self.show_target()
            self.draw()
            self.reveal(self.gbPorts)

    def on_wheel(self, sender, e):
        self.zoom = max(0.3, min(5.0, self.zoom * (1.15 if e.Delta > 0 else 1 / 1.15)))
        self.draw()

    # ------------------------------------------------------------ создать
    def on_create(self, sender, e):
        self.validate()
        if not self.btnCreate.IsEnabled:return
        c=self.cfg
        self.load_project = bool(self.cbLoad.IsChecked)
        self.result = copy.deepcopy(self.pair())
        self.Close()


def _open_family_3d(path):
    # build_family уже сохранил и закрыл фоновый документ семейства.
    family_ui = uidoc.Application.OpenAndActivateDocument(path)
    fd = family_ui.Document
    view = family_ui.ActiveView
    if not isinstance(view, DB.View3D):
        view = next((v for v in DB.FilteredElementCollector(fd).OfClass(DB.View3D)
                     if not v.IsTemplate and not v.IsPerspective), None)
        if view is None:
            raise RuntimeError(u'В семействе нет доступного 3D-вида.')
        family_ui.ActiveView = view
    for window in family_ui.GetOpenUIViews():
        if window.ViewId == view.Id:
            window.ZoomToFit()
            break


def main():

    w = VentUstWindow()
    w.ShowDialog()
    cfg = w.result
    if not cfg:
        return
    import tempfile
    code=VU.config_hash(cfg)
    base=VU.family_name(cfg)
    fam, name = VU.pick_family(doc,base,code) if w.load_project else (None,base)
    if fam is None:
        try:
            if not os.path.isdir(OUT_DIR):os.makedirs(OUT_DIR)
            folder=tempfile.mkdtemp(prefix=code[:8]+u'_',dir=OUT_DIR)
            path=os.path.join(folder,name+u'.rfa')
            ok,msg,fam=VU.build_family(cfg,name,VU.type_name(cfg),path,app,doc,FOP,load_into_project=w.load_project)
        except Exception as ex:
            forms.alert(u'Не удалось завершить сборку.\n%s'%ex)
            return
        if not w.load_project:
            try:
                _open_family_3d(path)
            except Exception as ex:
                forms.alert(u'RFA сохранён, но показать его в 3D не удалось.\n%s\n%s\n%s'%(path,ex,msg),title=u'ПВУ')
                return
            if msg:
                forms.alert(u'Замечания при создании семейства\n%s\n%s'%(path,msg),title=u'ПВУ')
            return
        if msg:
            forms.alert(u'Семейство сохранено\n%s\n%s'%(path,msg),title=u'ПВУ')
    if fam is None:
        forms.alert(u'Revit не загрузил семейство в проект.')
        return
    sym=doc.GetElement(next(iter(fam.GetFamilySymbolIds())))
    if not sym.IsActive:
        with revit.Transaction(u'Вент. установка — активация'):sym.Activate()
    from Autodesk.Revit.Exceptions import OperationCanceledException
    try:
        uidoc.PromptForFamilyInstancePlacement(sym)
    except OperationCanceledException:
        return
    except Exception as ex:
        forms.alert(u'Семейство загружено. Разместить на текущем виде не удалось.\n%s'%ex)



