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

        <Button x:Name="btnCatalog" Content="Шаблон  ·  Breezart 6000 Aqua RP F-BC" HorizontalAlignment="Left"
                ToolTip="Загрузить оба потока. Текущие настройки можно вернуть кнопкой «Назад». Привязки патрубков предварительные."/>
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
            <Grid Margin="2,1,3,5">
              <Grid.ColumnDefinitions><ColumnDefinition Width="165"/><ColumnDefinition/></Grid.ColumnDefinitions>
              <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="Auto"/></Grid.RowDefinitions>
              <TextBlock Text="Сторона обслуживания" VerticalAlignment="Center"/>
              <ComboBox Grid.Column="1" x:Name="cbService" Margin="0,1,0,3" ToolTip="По ходу воздуха, для ПВУ — по притоку. Определяет сторону приводов и труб без ручного выбора."/>
              <TextBlock Grid.Row="1" x:Name="lblAxis" VerticalAlignment="Center"/>
              <ComboBox Grid.Column="1" Grid.Row="1" x:Name="cbAxis" Margin="0,1,0,2" ToolTip="Порядок секций на виде спереди. В ПВУ вытяжка направлена навстречу притоку."/>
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
        <CheckBox x:Name="cbStraight" Content="Без смены ярусов" Margin="145,0,0,5"
                  ToolTip="Приток проходит по нижнему ярусу, вытяжка по верхнему. В обычной схеме оба входа сверху, оба выхода снизу."/>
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
              <WrapPanel x:Name="coolOptions" Visibility="Collapsed">
                <CheckBox x:Name="chDX" Content="Фреоновый" ToolTip="Вход жидкости и выход газа. Соединители с глобальной классификацией. Укажите диаметры труб, мм." Margin="0,3,18,3"/>
                <CheckBox x:Name="chDrain" Content="Дренаж" ToolTip="Добавить патрубок и соединитель слива на секцию охладителя" Margin="0,3,0,3"/>
              </WrapPanel>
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
        <GroupBox x:Name="gbFrame" Header="Опоры, мм">
          <StackPanel>
          <ComboBox x:Name="cbFrameKind" ToolTip="Выберите общую раму или отдельные ножки под каждой секцией."/>
          <TextBlock x:Name="lblFeet" TextWrapping="Wrap" Margin="0,0,0,5" Visibility="Collapsed"/>
          <Grid>
            <Grid.ColumnDefinitions><ColumnDefinition/><ColumnDefinition/><ColumnDefinition/><ColumnDefinition/></Grid.ColumnDefinitions>
            <Grid.RowDefinitions><RowDefinition/><RowDefinition/><RowDefinition/><RowDefinition/></Grid.RowDefinitions>
            <TextBlock x:Name="lblFrameMode" Text="Габариты" Grid.ColumnSpan="2"/>
            <ComboBox x:Name="cbFrame" Grid.Row="1" Grid.ColumnSpan="2">
              <ComboBoxItem Content="По корпусу"/>
              <ComboBoxItem Content="Задать вручную"/>
            </ComboBox>
            <TextBlock x:Name="lblInset" Text="Отступ сбоку" Grid.Column="2" Grid.ColumnSpan="2"/>
            <TextBox x:Name="tbInset" Grid.Row="1" Grid.ColumnSpan="2" Grid.Column="2" ToolTip="От края нижнего корпуса с каждой стороны"/>
            <TextBlock x:Name="lblProfile" Text="Профиль" Grid.Row="2" Grid.Column="3"/>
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
        <Canvas x:Name="cv" Focusable="True" ClipToBounds="True" Background="Transparent" Cursor="SizeAll"/>
      </Border>
      <TextBlock Grid.Row="2" Foreground="#7A847C" FontSize="11" Margin="0,4,0,0" TextWrapping="Wrap"
                 Text="Щёлкните узел или трубу, затем размер в мм. Enter — применить, Esc — отменить. Мышь — поворот, колесо — масштаб."/>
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
                    u'Выберите секцию, воздуховод или трубу. Размеры привязок можно менять прямо на модели.',
                    merge=False)
        from System.Windows import SystemParameters
        self.Width=min(self.Width,SystemParameters.WorkArea.Width-24)
        self.Height=min(self.Height,SystemParameters.WorkArea.Height-30)
        self.mode=0
        self.cache={}
        self.pipe_role=None
        self.dim_boxes=[]
        self.dim_busy=False
        self.target=None
        self.cfg=VU.default_cfg()
        self.controls={}
        self.air_ui={}
        self.pipe_fields={}
        for name in VU.PIPE_MODES:self.cbPipeMode.Items.Add(name)
        self.chDX.Click+=self.on_cool_option
        self.chDrain.Click+=self.on_cool_option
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
        for it in VU.FRAME_KINDS:self.cbFrameKind.Items.Add(it)
        for it in VU.TEMPLATES:self.cbTmpl.Items.Add(it[0])
        for item in VU.HX_KINDS:self.cbHX.Items.Add(item)
        self.cbHX.Items.Add(u'Без рекуператора')
        for item in VU.SERVICE_SIDES:self.cbService.Items.Add(item)
        for item in (u'Слева направо  →',u'Справа налево  ←'):self.cbAxis.Items.Add(item)
        self.cbService.SelectionChanged+=self.on_orientation
        self.cbAxis.SelectionChanged+=self.on_orientation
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
        self.cbStraight.Click+=self.on_plate_layout
        self.cbFrameKind.SelectionChanged+=self.on_frame_kind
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
        self.btnCatalog.Click += self.on_breezart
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
        return copy.deepcopy(dict(cfg=self.cfg,sel=self.sel,drafts=self.drafts,mode=self.mode,cache=self.cache,target=self.target,pipe_role=self.pipe_role))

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
            self.target=st.get('target')
            self.pipe_role=st.get('pipe_role')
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
        self.dim_boxes=[]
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
            self.cbFrameKind.SelectedIndex=base.get('frame_kind',0)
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
        if self.mode==2:self.sync_pair()
        self.read_air()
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
        self.pipe_role=None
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
        return self.mode==2 and not self.rows()[0].get('plate_straight') and VU.plate_pair(*self.rows())

    def on_plate_layout(self,sender,e):
        if self.busy or self.mode!=2 or not VU.plate_pair(*self.rows()):return
        self.record()
        base=self.rows()[0]
        if sender.IsChecked:base['plate_straight']=True
        else:base.pop('plate_straight',None)
        self.push_to_fields()
        self.refresh_sections()
        self.validate()
        self.record()
        self.reveal(self.hxPanel)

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

    def on_orientation(self,sender,e):
        if self.busy or sender.SelectedIndex<0:return
        self.record()
        self.validate()
        self.refresh_pipes(True)
        self.record()

    def port_face(self,side,i,k):
        if side.SelectedIndex==0:
            axis=(-1 if self.cbAxis.SelectedIndex else 1)*(-1 if i else 1)
            return VU.end_side(axis,k)
        return {u'Сверху':VU.CONN_SIDES[2],u'Слева':VU.CONN_SIDES[3],u'Справа':VU.CONN_SIDES[4]}[side.SelectedItem]

    def build_ports(self):
        from System.Windows.Controls import TextBox,ComboBox,CheckBox,StackPanel
        self.controls={}
        self.air_ui={}
        self.ties={}
        self.flex_ui={}
        self.portGrid.Children.Clear()
        rows=self.rows()
        axis=VU.direction(rows[0])
        self.cbAxis.SelectedIndex=int(axis<0)
        self.cbService.SelectedIndex=int(VU.service_sign(rows[0])!=axis)
        self.lblAxis.Text=u'Направление притока' if self.mode==2 else u'Направление потока'
        def text_hint(label):
            title=TextBlock()
            title.Text=label
            title.Margin=Thickness(2,1,2,2)
            return title
        def tick(key,label,value):
            cb=CheckBox()
            cb.Content=label
            cb.IsChecked=bool(value)
            cb.Margin=Thickness(2,3,3,3)
            cb.Tag=key
            cb.Click+=self.on_tie
            self.ties[key]=cb
            return cb
        self.portGrid.Children.Add(text_hint(u'Слева и справа — по ходу воздуха каждого потока.'))
        if self.mode==2:
            self.portGrid.Children.Add(tick('body',u'Корпус вытяжки как у притока (Ш × В)',rows[0].get('same_body')))
            if self.crossed():
                self.portGrid.Children.Add(text_hint(u'Оба входа на верхнем ярусе, выходы на нижнем.'))
            g=StackPanel()
            from System.Windows.Controls import Orientation
            g.Orientation=Orientation.Horizontal
            for key,caption in (('inlet',u'Равные входы'),('outlet',u'Равные выходы')):
                k='match_'+key
                g.Children.Add(tick(k,caption,rows[0]['conn'].get(k)))
            self.portGrid.Children.Add(g)
        for row,track in enumerate(rows):
            name=u'Приток' if track['inst']==VU.INSTALL_TYPES[0] else u'Вытяжка'
            c=track['conn']
            self.portGrid.Children.Add(tick(row,(name+u'   ·   ' if self.mode==2 else u'')+u'Сечение выхода как у входа',c.get('same')))
            for key,label in (('inlet',u'Вход'),('outlet',u'Выход')):
                data=c[key]
                tag=(row,key)
                line=StackPanel()
                line.Margin=Thickness(0,2,0,3)
                def cellrow(widths,fields,parent=None):
                    g=Grid()
                    for i,(px,obj) in enumerate(zip(widths,fields)):
                        col=ColumnDefinition()
                        col.Width=GridLength(px) if px else GridLength(1,GridUnitType.Star)
                        g.ColumnDefinitions.Add(col)
                        Grid.SetColumn(obj,i)
                        obj.Margin=Thickness(2,2,3,2)
                        obj.VerticalAlignment=VerticalAlignment.Center
                        g.Children.Add(obj)
                    (line if parent is None else parent).Children.Add(g)
                    return g
                def text(txt):
                    t=TextBlock()
                    t.Text=txt
                    return t
                def combo(opts,idx):
                    t=ComboBox()
                    t.FontSize=12
                    for it in opts:t.Items.Add(it)
                    t.SelectedIndex=idx
                    return t
                def number(x):
                    t=TextBox()
                    t.Text=VU.fmt(x)
                    t.Padding=Thickness(4,3,3,3)
                    t.PreviewKeyDown+=self.on_num_key
                    return t
                allow_top=self.mode!=2 or (key=='inlet' if self.crossed() else row==1)
                face=VU.side_of(c,key)
                choices=[u'Торец']+([u'Сверху'] if allow_top else [])+[u'Слева',u'Справа']
                place=dict(zip(VU.CONN_SIDES[2:],(u'Сверху',u'Слева',u'Справа'))).get(face,u'Торец')
                side=combo(choices,choices.index(place) if place in choices else 0)
                shape=combo((u'Прямоуг.',u'Круглое'),int(data.get('round',False)))
                tw,th=number(data['w']),number(data['h'])
                cb=combo(VU.ENDS,data['kind'])
                title=text(label)
                title.Foreground=brush(27,89,61)
                cap,by=text(u'Ш'),text(u'×')
                manual=CheckBox()
                manual.Content=u'Вручную'
                manual.IsChecked=bool(data.get('manual'))
                manual.ToolTip=u'Выключено — по центру. Включено — от края грани до края отверстия.'
                cellrow((49,87,98,19,0,16,0),(title,side,shape,cap,tw,by,th))
                cellrow((49,0,105),(text(u'Узел'),cb,manual))
                top=side.SelectedItem==u'Сверху'
                gu,gv=VU.air_gaps(track,key)
                uref=combo((u'Слева',u'Справа') if VU.lateral(face) else (u'Спереди',u'Сзади'),int(data.get('back',False)))
                vref=combo((u'Слева',u'Справа') if top else (u'Снизу',u'Сверху'),int(data.get('reverse',False)))
                du,dv=number(data.get('du',gu)),number(data.get('dv',gv))
                pos=StackPanel()
                pos.Margin=Thickness(2,2,2,1)
                line.Children.Add(pos)
                for ref,dist in ((uref,du),(vref,dv)):
                    cellrow((92,0,78,27),(text(u'От края'),ref,dist,text(u'мм')),pos)
                hint=text(u'От края секции до края отверстия, мм')
                hint.Margin=Thickness(3,0,0,3)
                line.Children.Add(hint)
                self.controls[tag]=(line,side,tw,th,cb,name+u' · '+label)
                self.air_ui[tag]=(shape,cap,by,manual,pos,uref,du,vref,dv)
                for obj,hint in zip((side,tw,th,cb,shape,manual,uref,du,vref,dv),
                        (u'Сверху и сбоку добавляется свободная секция. Слева и справа — по ходу воздуха.',u'Ширина или диаметр, мм',u'Высота, мм',u'От корпуса наружу',
                         u'Форма воздушного сечения',manual.ToolTip,u'Край по ширине',u'До края отверстия, мм',
                         u'Второй край секции',u'До края отверстия, мм')):
                    obj.Tag=tag
                    obj.ToolTip=hint
                    obj.GotKeyboardFocus+=self.on_port_focus
                    if isinstance(obj,ComboBox):obj.SelectionChanged+=self.on_conn
                    elif isinstance(obj,CheckBox):obj.Click+=self.on_conn
                    else:obj.TextChanged+=self.on_conn
                flex=number(data.get('flex_length',100.))
                inside=CheckBox()
                inside.Content=u'Клапан внутри'
                inside.IsChecked=bool(data.get('internal_valve'))
                inside.ToolTip=u'Встроенные лопатки за прямоугольной торцевой вставкой'
                box=cellrow((115,70,30,0),(text(u'Длина вставки'),flex,text(u'мм'),inside))
                box.Visibility=Visibility.Visible if data['kind'] in (1,3,4) else Visibility.Collapsed
                self.flex_ui[tag]=box,flex,inside
                flex.Tag=inside.Tag=tag
                flex.TextChanged+=self.on_conn
                inside.Click+=self.on_conn
                self.portGrid.Children.Add(line)
        self.show_target()

    def on_tie(self,sender,e):
        if self.busy:return
        self.record()
        rows=self.rows()
        k=sender.Tag
        if k=='body':rows[0]['same_body']=bool(sender.IsChecked)
        elif k in ('match_inlet','match_outlet'):rows[0]['conn'][k]=bool(sender.IsChecked)
        else:rows[k]['conn']['same']=bool(sender.IsChecked)
        self.validate()
        self.refresh_pipes()
        self.record()

    def face_for_port(self,i,k):
        rows=self.rows()
        q=rows[i]
        if self.crossed():
            host=rows[1 if k=='inlet' else 0]
            return dict(q,W=host['W'],H=host['H'])
        return q

    def read_air(self):
        rows=self.rows()
        axis=-1 if self.cbAxis.SelectedIndex else 1
        service=-axis if self.cbService.SelectedIndex else axis
        for i,q in enumerate(rows):
            VU.orient(q,-axis if i else axis,service)
        for (i,k),fields in self.controls.items():
            line,side,tw,th,cb,title=fields
            shape,cap,by,manual,pos,uref,du,vref,dv=self.air_ui[i,k]
            c=rows[i]['conn']
            p=c[k]
            box,flex,inside=self.flex_ui[i,k]
            box.Visibility=Visibility.Visible if cb.SelectedIndex in (1,3,4) else Visibility.Collapsed
            inside.Visibility=Visibility.Visible if cb.SelectedIndex==1 and side.SelectedIndex==0 and shape.SelectedIndex==0 else Visibility.Collapsed
            length=VU.num(flex.Text)
            if length!=100.:p['flex_length']=length
            else:p.pop('flex_length',None)
            if inside.IsChecked:p['internal_valve']=True
            else:p.pop('internal_valve',None)
            face=self.port_face(side,i,k)
            if face!=p.get('side'):p.pop('chamber',None)
            p.update(w=VU.num(tw.Text),h=VU.num(th.Text),round=shape.SelectedIndex==1,
                     kind=cb.SelectedIndex,side=face,manual=bool(manual.IsChecked))
            if not side.SelectedIndex or not p['manual']:p.pop('chamber',None)
            if k=='outlet':c['side']=face
            p.update(back=uref.SelectedIndex==1,reverse=vref.SelectedIndex==1)
            if p['manual']:
                p.update(du=VU.num(du.Text),dv=VU.num(dv.Text))
        links=VU.sync_sizes(rows)
        old=self.busy
        self.busy=True
        try:
            locked=self.mode==2 and rows[0].get('same_body') and self.cfg is rows[1]
            self.tbW.IsEnabled=self.tbH.IsEnabled=not locked
            if locked:
                self.tbW.Text=VU.fmt(self.cfg['W'])
                self.tbH.Text=VU.fmt(self.cfg['H'])
            for (i,k),fields in self.controls.items():
                line,side,tw,th,cb,title=fields
                shape,cap,by,manual,pos,uref,du,vref,dv=self.air_ui[i,k]
                p=rows[i]['conn'][k]
                own=links[i,k]==(i,k)
                shape.IsEnabled=tw.IsEnabled=th.IsEnabled=own
                if not own:
                    tw.Text=VU.fmt(p['w'])
                    th.Text=VU.fmt(p['h'])
                    shape.SelectedIndex=int(p['round'])
                cap.Text=u'Ø' if p['round'] else u'Ш'
                th.Visibility=by.Visibility=Visibility.Collapsed if p['round'] else Visibility.Visible
                Grid.SetColumnSpan(tw,3 if p['round'] else 1)
                pos.Visibility=Visibility.Visible if p['manual'] else Visibility.Collapsed
                hint=line.Children[3]
                hint.Visibility=pos.Visibility
                lr=(u'Слева',u'Справа')
                uopts=lr if VU.lateral(p['side']) else (u'Спереди',u'Сзади')
                vopts=lr if p['side']==VU.CONN_SIDES[2] else (u'Снизу',u'Сверху')
                for axis,caption in enumerate((u'По длине' if VU.lateral(p['side']) else u'По ширине',u'По длине' if p['side']==VU.CONN_SIDES[2] else u'По высоте')):
                    pos.Children[axis].Children[0].Text=caption
                hint.Text=u'От края секции до '+(u'касательной круга' if p.get('round') else u'края отверстия')+u'.'
                hint.TextWrapping=TextWrapping.Wrap
                for ref,opts in ((uref,uopts),(vref,vopts)):
                    if ref.Items[0]!=opts[0]:
                        idx=ref.SelectedIndex
                        ref.Items.Clear()
                        for item in opts:ref.Items.Add(item)
                        ref.SelectedIndex=idx
            for q in rows:
                current=q['sections'][self.sel] if q is self.cfg and self.sel<len(q['sections']) else None
                if VU.sync_roof(q) and q is self.cfg:
                    self.sel=next((j for j,s in enumerate(q['sections']) if s is current),0)
                    self.tbD.Text=VU.fmt(q['D'])
                    self.lblD.Text=u'Длина (Д) — расчёт'
                    self.refresh_sections()
                    self.busy=True
            for (i,k),fields in self.air_ui.items():
                if not rows[i]['conn'][k].get('manual'):
                    gu,gv=VU.air_gaps(self.face_for_port(i,k),k)
                    fields[6].Text,fields[8].Text=VU.fmt(gu),VU.fmt(gv)
            self.show_frame()
        finally:self.busy=old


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
        self.pipe_role=None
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
        feet=base.get('frame_kind',0)==1
        self.lblFrameMode.Visibility=self.cbFrame.Visibility=Visibility.Collapsed if feet else Visibility.Visible
        self.lblFeet.Visibility=Visibility.Visible if feet else Visibility.Collapsed
        if feet:
            self.lblFeet.Text=u'По 4 ножки на секцию нижнего корпуса. Всего %d шт.'%(len(self.base_row()['sections'])*4)
        self.lblProfile.Text=u'Полка' if feet else u'Профиль'
        self.tbProfile.ToolTip=u'Ширина полки ножки в месте крепления к корпусу' if feet else u'Ширина профиля рамы'
        self.tbInset.IsEnabled=auto and not feet
        self.lblInset.Visibility=self.tbInset.Visibility=Visibility.Visible if auto and not feet else Visibility.Collapsed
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

    def on_frame_kind(self,sender,e):
        kind=sender.SelectedIndex
        if self.busy or kind<0:return
        base=self.rows()[0]
        previous=base.get('frame_kind',0)
        if previous==kind:return
        self.record()
        # Отдельные настройки вариантов храним в окне, вне кода конфигурации RFA.
        keys=[key for key in base if key.startswith('frame_')]
        self.cache['supports',self.mode,previous]=dict((k,base.pop(k)) for k in keys)
        profile=dict(frame_auto=True,frame_inset=0.,frame_profile=130.,frame_h=160.,frame_D=0.,frame_W=0.,frame_kind=1)
        if not kind:
            profile=dict((k,v) for k,v in VU.default_cfg().items() if k.startswith('frame_'))
        base.update(self.cache.pop(('supports',self.mode,kind),profile))
        self.push_to_fields()
        self.validate()
        self.record()
        self.svLeft.ScrollToBottom()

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
        self.validate()
        self.refresh_pipes()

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
        fields=self.air_ui[row,key]
        if sender in (fields[5],fields[7]):
            # При смене базового края сохраняем физическое положение отверстия.
            axis=0 if sender==fields[5] else 1
            tb=fields[6+2*axis]
            q=self.face_for_port(row,key)
            gap=VU.air_gaps(q,key)[axis]
            face=VU.side_of(q['conn'],key)
            if (axis and face==VU.CONN_SIDES[2]) or (not axis and VU.lateral(face)):
                # При смене базы не сжимать вручную удлинённую камеру.
                sec=q['sections'][0 if key=='inlet' else -1]
                q['conn'][key]['chamber']=sec['len']
            self.busy=True
            try:tb.Text=VU.fmt(2.*gap-VU.num(tb.Text))
            finally:self.busy=False
        if sender==fields[0] and sender.SelectedIndex==1:
            # При первом переходе на круг берём меньшую сторону, чтобы он помещался.
            tw,th=self.controls[row,key][2:4]
            self.busy=True
            try:tw.Text=VU.fmt(min(VU.num(tw.Text),VU.num(th.Text)))
            finally:self.busy=False
        if sender==self.controls[row,key][1]:
            # Не переносим расстояние от другой грани на новую ось.
            q=self.face_for_port(row,key)
            face=self.port_face(sender,row,key)
            prev=VU.side_of(q['conn'],key)
            if fields[3].IsChecked and face!=prev:
                self.busy=True
                try:
                    if VU.lateral(face)!=VU.lateral(prev):
                        gap=VU.roof_margin(q,q['conn'][key]) if VU.lateral(face) else (q['W']-q['conn'][key]['w'])/2.
                        fields[6].Text=VU.fmt(gap)
                    if (face==VU.CONN_SIDES[2])!=(prev==VU.CONN_SIDES[2]):
                        gap=VU.roof_margin(q,q['conn'][key]) if face==VU.CONN_SIDES[2] else (q['H']-q['conn'][key]['h'])/2.
                        fields[8].Text=VU.fmt(gap)
                finally:self.busy=False
        self.validate()

    # ------------------------------------------------------------ секции

    def move_section(self, delta):
        secs = self.cfg['sections']
        i,j = self.sel,self.sel+delta
        if not 0 <= j < len(secs) or secs[i].get('auto_end') or secs[j].get('auto_end'):return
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
            self.cbStraight.Visibility=Visibility.Visible if self.mode==2 and VU.plate_pair(*self.rows()) else Visibility.Collapsed
            self.cbStraight.IsChecked=bool(self.rows()[0].get('plate_straight'))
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
        fixed=bool(secs and secs[sel].get('auto_end'))
        self.btnUp.IsEnabled = sel>0 and not fixed and not secs[sel-1].get('auto_end')
        self.btnDown.IsEnabled = sel+1<len(secs) and not fixed and not secs[sel+1].get('auto_end')
        self.btnSecDel.IsEnabled=not fixed
        self.tbSecLen.IsEnabled=not fixed
        if fixed:
            self.cbSecType.IsEnabled=self.tbSecQty.IsEnabled=False
            self.gbSec.Header=VU.section_label(secs[sel])+u' · авто'
        self.tbSecLen.ToolTip=u'Размер по сечению и отступам присоединения' if fixed else u'Длина секции, мм'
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
            self.pipe_role=None
            self.pipe_fields={}
            self.pipeGrid.Children.Clear()
            return
        busy=self.busy
        self.busy=True
        try:
            mode=sec.get('pipe_mode',0)
            self.coolOptions.Visibility=Visibility.Visible if sec['type']==u'Охлаждение' else Visibility.Collapsed
            self.chDX.IsChecked=bool(sec.get('dx'))
            self.chDrain.IsChecked=not sec.get('no_drain')
            self.chDrain.IsEnabled=mode!=2
            self.cbPipeMode.SelectedIndex=mode
            show_supply=mode==0 and sec['type'] in (u'Нагрев',u'Охлаждение')
            self.supplyRow.Visibility=Visibility.Visible if show_supply else Visibility.Collapsed
            self.cbSupply.SelectedIndex=1 if sec.get('supply_top') else 0
            hints={u'Нагрев':u'Вход и выход симметричны по высоте.',
                   u'Охлаждение':u'Вход и выход симметричны по высоте. Дренаж у низа.',
                   u'Увлажнитель':u'Вход и дренаж симметричны по высоте.'}
            if sec.get('no_drain'):hints[u'Охлаждение']=u'Вход и выход симметричны по высоте. Дренаж отключён.'
            self.pipeHint.Text=(hints[sec['type']],u'Размеры до оси, мм. Выберите трубу на модели или её строку слева.',
                                u'Трубные соединители этой секции отключены.')[mode]
            items=VU.pipe_layout(self.pipe_cfg(),self.sel) if mode!=2 else []
            if rebuild or set(self.pipe_fields)!=set(p['role'] for p in items):
                self.pipeGrid.Children.Clear()
                self.pipe_fields={}
                if not items:return
                def line():
                    g=Grid()
                    for value in ((65,106,0,0) if mode==1 else (55,88,0,0,0,0)):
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
                for j,label in enumerate((u'Узел',u'Сторона',u'Ø',u'Длина',u'Слева',u'Снизу')[:4 if mode==1 else 6]):
                    t=TextBlock()
                    t.Text=label
                    t.FontSize=11.
                    t.Foreground=C_DIM
                    put(header,t,j)
                for p in items:
                    role=p['role']
                    row=line()
                    label=TextBlock()
                    label.Text=({u'Вход':u'Жидкость',u'Выход':u'Газ'}.get(role,role) if sec.get('dx') else role)
                    label.FontSize=12
                    label.Foreground=brush(20,117,129) if role==u'Вход' else brush(155,91,36) if role==u'Выход' else brush(77,94,105)
                    put(row,label,0)
                    fields={}
                    self.pipe_fields[role]=fields
                    for j,(key,hint) in enumerate(zip(('side','diam','length','y','z'),(u'Грань корпуса',u'Диаметр, мм',u'От корпуса до торца, мм',u'От левого края секции, мм',u'От низа секции, мм')),1):
                        if mode==1 and key in ('y','z'):continue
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
                        t.GotKeyboardFocus+=self.focus_pipe
                        put(row,t,j)
                        fields[key]=t
                    if mode==1:
                        data=sec['pipes'][role]
                        g=Grid()
                        for j,(edge,key,opts) in enumerate((('right','y',(u'Слева',u'Справа')),('upper','z',(u'Снизу',u'Сверху')))):
                            for size in (92,0):
                                col=ColumnDefinition()
                                col.Width=GridLength(size) if size else GridLength(1,GridUnitType.Star)
                                g.ColumnDefinitions.Add(col)
                            ref=ComboBox()
                            ref.FontSize=12.
                            for name in opts:ref.Items.Add(name)
                            ref.Tag=(role,edge)
                            ref.SelectedIndex=int(data.get(edge,False))
                            ref.SelectionChanged+=self.on_pipe
                            ref.GotKeyboardFocus+=self.focus_pipe
                            put(g,ref,j*2)
                            dist=TextBox()
                            dist.Text=VU.fmt(data[key])
                            dist.Tag=(role,key)
                            dist.ToolTip=u'От края секции до оси трубы, мм'
                            dist.PreviewKeyDown+=self.on_num_key
                            dist.TextChanged+=self.on_pipe
                            dist.GotKeyboardFocus+=self.focus_pipe
                            put(g,dist,j*2+1)
                            fields[edge],fields[key]=ref,dist
                        g.Margin=Thickness(0,0,0,6)
                        self.pipeGrid.Children.Add(g)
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

    def on_cool_option(self,sender,e):
        if self.busy:return
        sec=self.cfg['sections'][self.sel]
        if sec['type']!=u'Охлаждение':return
        self.record()
        for flag,enabled in (('dx',self.chDX.IsChecked),('no_drain',not self.chDrain.IsChecked)):
            if enabled:sec[flag]=True
            else:sec.pop(flag,None)
        self.pipe_role=None
        self.refresh_pipes(True)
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
        self.target=None
        self.show_target()
        self.pipe_role=VU.PIPE_TYPES[sec['type']][0] if sender.SelectedIndex==1 else None
        sec['pipe_mode']=sender.SelectedIndex
        self.refresh_pipes(True)
        self.validate()
        self.record()

    def on_pipe(self,sender,e):
        if self.busy:return
        role,key=sender.Tag
        self.pipe_role=role
        self.target=None
        self.show_target()
        sec=self.cfg['sections'][self.sel]
        data=sec.setdefault('pipes',{}).setdefault(role,{})
        if key in ('right','upper'):
            coord='y' if key=='right' else 'z'
            q=self.pipe_cfg()
            _,lo,hi=VU.section_spans(q)[self.sel]
            size=hi-lo if key=='right' else q['H']
            data[key]=sender.SelectedIndex==1
            data[coord]=size-data[coord]
            self.busy=True
            try:self.pipe_fields[role][coord].Text=VU.fmt(data[coord])
            finally:self.busy=False
        else:data[key]=sender.SelectedIndex if key=='side' else VU.num(sender.Text)
        if key=='diam':self.refresh_pipes()
        self.validate()


    def make_select(self, i):
        def handler(s, e):
            self.on_select(i)
        return handler

    def on_select(self, i):
        self.target=None
        self.pipe_role=None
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
        if s.get('auto_end'):return
        if sender == self.cbSecType and self.cbSecType.SelectedItem:
            if s['type']!=self.cbSecType.SelectedItem:
                s.pop('pipes',None)
                s.pop('pipe_mode',None)
                s.pop('supply_top',None)
                s.pop('dx',None)
                s.pop('no_drain',None)
            was_crossed=self.crossed()
            s['type']=self.cbSecType.SelectedItem
            if s['type']==VU.HX:s['hx']=self.cbHX.SelectedItem if self.cbHX.SelectedItem in VU.HX_KINDS else VU.HX_KINDS[0]
            else:s.pop('hx',None)
            if self.crossed()!=was_crossed:
                self.busy=True
                try:self.build_ports()
                finally:self.busy=False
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
        secs=self.cfg['sections']
        self.sel=len(secs)-int(bool(secs and secs[-1].get('auto_end')=='outlet'))
        secs.insert(self.sel,sec)
        self.recalc_len()
        self.refresh_sections(self.sel)
        self.validate()

    def on_sec_del(self, sender, e):
        secs = self.cfg['sections']
        if not secs:
            return
        i = max(0, min(self.sel, len(secs) - 1))
        if secs[i].get('auto_end'):return
        if self.mode==2 and secs[i]['type'] in (VU.RC,VU.HX):
            self.set_shared(secs[i]['type'],False)
            return
        del secs[i]
        self.sel = max(0, min(i, len(secs) - 1))
        self.recalc_len()
        self.refresh_sections(self.sel)
        self.validate()

    def on_breezart(self,sender,e):
        self.record()
        if self.mode!=2:self.cache[self.mode]=(self.cfg,self.drafts,self.sel)
        for key in (2,('supports',2,0),('supports',2,1)):self.cache.pop(key,None)
        self.mode=2
        self.cfg,exhaust=VU.breezart_6000()
        self.drafts={VU.INSTALL_TYPES[1]:exhaust}
        self.sel=0
        self.target=self.pipe_role=None
        self.push_to_fields()
        self.refresh_sections(0)
        self.validate()
        self.record()
        self.svLeft.ScrollToTop()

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
        for tag,fields in self.controls.items():
            box,flex,inside=self.flex_ui[tag]
            if box.Visibility==Visibility.Visible:numeric.append(flex)
            shape,cap,by,manual,pos,uref,du,vref,dv=self.air_ui[tag]
            if shape.IsEnabled:
                numeric.append(fields[2])
                if shape.SelectedIndex==0:numeric.append(fields[3])
            if manual.IsChecked:numeric.extend([du,dv])
        for fields in self.pipe_fields.values():
            numeric.extend(t for key,t in fields.items() if key not in ('side','right','upper') and t.IsEnabled)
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
        if not errs and self.mode==2 and self.rows()[0].get('breezart6000'):
            if VU._is_standard_6000(pair):
                lines.append(u'Вставки 150 мм. Привязки штуцеров и слив Ø32 у F85 предварительные.')
            else:lines.append(u'Сборка изменена. Сверьте с подбором Breezart.')
        if warns:
            lines.extend(warns)
        self.tbStatus.Text = u'\n'.join(lines)
        self.btnCreate.IsEnabled = not errs
        self.tbChoice.Text = u''
        if errs:
            self.dim_boxes=[]
            self.cv.Children.Clear()
            self.tbView.Text=u'Проверьте параметры'
        else:self.draw()

    # ------------------------------------------------------------ 3D
    def project(self, p):
        return VU.project(p, self.yaw, self.pitch, self.roll)

    def draw(self):
        from System.Windows.Shapes import Polygon,Polyline
        cv=self.cv
        self.dim_boxes=[]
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
            self.tbChoice.Text=u'%s   ·   %s   ·   %s мм   ·   %s'%(self.controls[self.target][-1],self.controls[self.target][1].SelectedItem,VU.air_label(u0),VU.ENDS[u0['kind']])
        else:self.tbChoice.Text=u'%02d   %s   ·   %s мм   ·   %s шт.'%(sel+1,VU.section_label(sec),VU.fmt(sec['len']),sec['qty'])
        dim=VU.air_label
        rows=VU.layout(pair) if paired else [(c,0.,0.)]
        self.tbView.Text=u'    |    '.join(u'%s    %s → %s мм'%(q['inst'],dim(q['conn']['inlet']),dim(q['conn']['outlet'])) for q in self.rows())
        parts,_=VU.pair_solids(pair) if paired else VU.solids_plan(c)
        faces=[]
        panels={}
        foot_holes={}
        nozzles=[]
        def shifted(o,u,a,v,b):return VU.offset(VU.offset(o,u,a),v,b)
        def circle(o,u,v,d):
            return [self.project(shifted(o,u,d*.5*math.cos(j*math.pi/20.),v,d*.5*math.sin(j*math.pi/20.))) for j in range(40)]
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
            if role=='frame' and 'foot_polygon' in part:
                u,v,n=part['u'],part['v'],part['n']
                nz=self.project(n)[2]
                if abs(nz)<.001:continue
                o=VU.offset(part['c'],n,(-1 if nz>0 else 1)*part['d']/2.)
                q=[self.project(shifted(o,u,x,v,y)) for x,y in part['foot_polygon']]
                if part.get('foot_hole'):
                    x,y,r=part['foot_hole']
                    foot_holes[id(q)]=circle(shifted(o,u,x,v,y),u,v,2.*r)
                faces.append((self.project(o)[2],q,role,None,abs(nz)))
                continue
            # Продольные балки закрывают концы внутренних перемычек.
            if role=='frame' and part['b']<=rows[row][0]['frame_profile'] and self.project((0,0,1))[2]<0 and abs(self.project((1,0,0))[2])>.25:continue
            if role=='damper' and (part['drive']*self.project(part['u'])[2]>=0 or self.project(part['n'])[2]>0):continue
            axes=[part[k] for k in ('u','v','n')]
            dims=[part[k] for k in ('a','b','d')]
            far=role in ('stub','fabric','valve') and part.get('holes') and self.project(part['n'])[2]>0
            if part.get('round'):
                u,v,n=axes
                nz=self.project(n)[2]
                start=VU.offset(part['c'],n,-part['d']/2.)
                end=VU.offset(part['c'],n,part['d']/2.)
                ring1,ring2=[circle(o,u,v,part['a']) for o in (start,end)]
                dx,dy=ring2[0][0]-ring1[0][0],ring2[0][1]-ring1[0][1]
                j=max(range(40),key=lambda j:dx*ring1[j][1]-dy*ring1[j][0])
                m=(j+20)%40
                face='far' if far else role
                if abs(nz)<.99999:
                    near,dist=(ring2,ring1) if nz<0 else (ring1,ring2)
                    # Внешняя половина дальнего эллипса образует силуэт цилиндра.
                    step=1
                    pt=dist[(j+10)%40]
                    if (pt[0]-dist[j][0])*(near[j][0]-dist[j][0])+(pt[1]-dist[j][1])*(near[j][1]-dist[j][1])>0:step=-1
                    path=[dist[(j+step*z)%40] for z in range(21)]
                    faces.append((self.project(part['c'])[2],path+[near[m],near[j]],face,hit,.78))
                if abs(nz)>.001:
                    mid=end if nz<0 else start
                    depth=self.project(mid)[2]
                    faces.append((depth,ring2 if nz<0 else ring1,face,hit,abs(nz)))
                    if nz<0 and 'port' in part:
                        faces.append((depth-.01,circle(mid,u,v,part['holes'][0][2]),'hole',hit,1.))
                continue
            for j in range(3):
                n=axes[j]
                u,v=axes[j-2],axes[j-1]
                nz=self.project(n)[2]
                if abs(nz)<0.001:continue
                o=VU.offset(part['c'],n,(-1 if nz>0 else 1)*dims[j]/2.)
                q=rect(o,u,v,dims[j-2],dims[j-1])
                faces.append((sum(p[2] for p in q)/4.,q,'far' if far else role,hit,abs(nz)))
                if j==2 and nz<0:
                    if role=='end' and track.get('case_profile'):
                        pw,ph=VU.end_panel(track)
                        panels[id(q)]=rect(o,u,v,pw,ph)
                    for x,y,a,b in part.get('holes',[]):
                        mid=shifted(o,u,x,v,y)
                        faces.append((self.project(o)[2]-.01,(circle(mid,u,v,a) if part.get('round_hole') else rect(mid,u,v,a,b)),'hole',hit,1.))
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
        cx,cy=(min(xs)+max(xs))/2.,(min(ys)+max(ys))/2.
        def screen(q):
            return Point(width/2.+(q[0]-cx)*k,height/2.+(q[1]-cy)*k)
        def perforated(q,hole):
            from System.Windows.Media import PathGeometry,PathFigure,PolyLineSegment,FillRule
            from System.Windows.Shapes import Path
            line=Path()
            geom=PathGeometry()
            geom.FillRule=FillRule.EvenOdd
            for boundary in (q,hole):
                fig=PathFigure()
                fig.StartPoint=screen(boundary[0])
                fig.IsClosed=True
                segment=PolyLineSegment()
                for pt in boundary[1:]:segment.Points.Add(screen(pt))
                fig.Segments.Add(segment)
                geom.Figures.Add(fig)
            line.Data=geom
            return line
        colors={'rc':(174,184,214),'return':(201,176,136),'hx':(150,184,171),'far':STUB_RGB,'valve':(193,196,171),'frame':FRAME_RGB,'body':BODY_RGB,'stub':STUB_RGB,'fabric':(87,121,139),'end':BODY_RGB,
                'damper':DAMP_RGB,'hole':(33,50,59)}
        on_top=[]
        for depth,q,role,i,light in sorted(faces,key=lambda item:(-1 if item[2]=='far' else 2 if item[2]=='damper' else 1 if item[2] in ('stub','hole','fabric','valve') else 0,-item[0])):
            if id(q) in foot_holes:
                pg=perforated(q,foot_holes[id(q)])
            else:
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
            if is_port and role!='far':on_top.append(pg)
            else:cv.Children.Add(pg)
            if id(q) in panels:
                panel=Polygon()
                for pt in panels[id(q)]:panel.Points.Add(screen(pt))
                panel.Fill=pg.Fill
                panel.Tag=pg.Tag
                panel.Stroke=pg.Stroke
                panel.StrokeThickness=1.
                pg.Fill=shade((166,189,193),.74+.26*light)
                cv.Children.Add(panel)
        signs=[]
        for o,n,u,v,prims,idx in (VU.pair_marks(pair) if paired else VU.marks(c)):
            if self.project(n)[2]>-.035:continue
            if paired and n[2]>.9 and o[2]<pair['H']/2.:
                # Верхний ярус перекрывает часть рисунка на крышке нижней секции.
                upper,dy,dz=rows[1]
                along=-self.project((0,1,0))[2]
                if abs(along)>1.e-6:
                    edge=dy-(1 if along>0 else -1)*upper['D']/2.
                    dist=(edge-o[1])/along
                    if dist>0. and abs(o[0]-dist*self.project((1,0,0))[2])<upper['W']/2.+.05*upper['W'] and o[2]-dist*self.project((0,0,1))[2]<pair['H']/2.:continue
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
                if idx==-1:signs.append(line)
                else:cv.Children.Add(line)
        for obj in on_top+signs:cv.Children.Add(obj)
        for ring in parts:
            port=ring.get('port')
            if not port or not port.get('inside') or self.project(port['n'])[2]>=-.05:continue
            for i in range(4):
                o=VU.offset(port['c'],port['n'],port['depth'])
                line=Polyline()
                for x in (-.48,.48):
                    line.Points.Add(screen(self.project(shifted(o,port['u'],x*port['w'],port['v'],((i+.5)/4.-.5)*port['h']))))
                line.Stroke=brush(126,154,166)
                line.StrokeThickness=1.6
                line.IsHitTestVisible=False
                cv.Children.Add(line)
        # Оболочка по касательным к двум проекциям окружности, торец и ободок.
        for depth,base,cap,part,row in sorted(nozzles,key=lambda it:-it[0]):
            tag=('pipe',part['section'],row,part['pipe_role'])
            hue=(65,165,185) if part['inlet'] else (132,155,164) if part['system']=='Sanitary' else (229,157,83)
            def paint(points,color):
                shape=Polygon()
                for pt in points:shape.Points.Add(screen(pt))
                shape.Fill=brush(*color)
                shape.Stroke=brush(21,51,59)
                shape.StrokeThickness=1.
                if self.target is None and part['section']==sel and row==(self.cbInst.SelectedIndex if paired else 0) and part['pipe_role']==self.pipe_role:
                    shape.Stroke=brush(107,255,194)
                    shape.StrokeThickness=2.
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
        spec=self.dim_spec(rows,parts)
        if spec:self.draw_dims(spec,screen)


    # Размеры строятся в плоскости отверстия по фактическому ярусу.
    def dim_spec(self,rows,parts):
        if self.target in self.controls:
            flow,key=self.target
            item=next((x for x in parts if x.get('end_key')==key and x.get('flow',0)==flow and 'port' in x),None)
            if item is None:return
            port=item['port']
            q=self.face_for_port(flow,key)
            p=q['conn'][key]
            fields=self.air_ui[self.target]
            w,h=VU.section_dims(q,key)
            low=(bool(p.get('back')) if not port['n'][0] else not p.get('back'),not p.get('reverse'))
            return dict(c=port['c'],n=port['n'],axes=(port['u'],port['v']),size=(w,h),low=low,
                        delta=VU.air_offsets(q,key),hole=(port['w'],port['h']),circle=port['round'],
                        labels=(fields[5].SelectedItem,fields[7].SelectedItem),target=self.target,
                        title=self.controls[self.target][-1]+u'  ·  до края отверстия')
        if not self.pipe_fields or not 0<=self.sel<len(self.cfg['sections']):return
        sec=self.cfg['sections'][self.sel]
        if sec.get('pipe_mode',0)==2 or sec['type'] not in VU.PIPE_TYPES:return
        role=self.pipe_role
        if role not in self.pipe_fields:
            if sec.get('pipe_mode')!=1:return
            role=VU.PIPE_TYPES[sec['type']][0]
        flow=self.cbInst.SelectedIndex if self.mode==2 else 0
        part=next((x for x in parts if x.get('pipe_role')==role and x.get('flow',0)==flow and x['section']==self.sel),None)
        if part is None:return
        q,dy,dz=rows[part.get('row',0)]
        j=next(j for j in range(len(q['sections'])) if VU.section_source(q,j,part.get('row',0))==(flow,self.sel))
        _,lo,hi=VU.section_spans(q)[j]
        info=sec.get('pipes',{}).get(role,{}) if sec.get('pipe_mode')==1 else {}
        right,upper=bool(info.get('right')),bool(info.get('upper'))
        return dict(c=part['c'],n=part['n'],axes=((0,1,0),(0,0,1)),size=(hi-lo,q['H']),
                    low=(not right,not upper),delta=(part['c'][1]-dy-(lo+hi)/2.,part['c'][2]-dz),
                    hole=(0.,0.),circle=True,diam=part['diam'],target=role,
                    labels=((u'Слева',u'Справа')[right],(u'Снизу',u'Сверху')[upper]),
                    title=sec['type']+u'  ·  '+({u'Вход':u'Жидкость',u'Выход':u'Газ'}.get(role,role) if sec.get('dx') else role)+u'  ·  до оси трубы')

    def focus_pipe(self,sender,e):
        if self.busy or sender.Tag[0] not in self.pipe_fields:return
        self.pipe_role=sender.Tag[0]
        self.target=None
        self.show_target()
        self.draw()

    def dim_commit(self,field,submit=True):
        if field not in self.dim_boxes or self.dim_busy:return
        spec,axis,original=field.Tag
        if not submit or field.Text.strip()==original:
            field.Text=original
            return
        value=VU.num(field.Text,None)
        if value is None or value<0 or not field.Text.strip():
            field.Text=original
            self.tbStatus.Foreground=C_BAD
            self.tbStatus.Text=u'Введите расстояние в миллиметрах. Предыдущий размер сохранён.'
            return
        self.dim_busy=True
        try:
            self.record()
            key=spec['target']
            pipe='diam' in spec
            self.hist[self.hpos].update(sel=self.sel,target=self.target,pipe_role=self.pipe_role)
            if pipe:
                sec=self.cfg['sections'][self.sel]
                if sec.get('pipe_mode')!=1:
                    # При первом изменении фиксируем реальные оси остальных патрубков.
                    for p in VU.pipe_layout(self.pipe_cfg(),self.sel):
                        opt=sec.setdefault('pipes',{}).setdefault(p['role'],{})
                        opt.update(y=p['y'],z=p['z'],right=False,upper=False)
                    sec['pipe_mode']=1
                sec['pipes'][key][('y','z')[axis]]=value
                self.pipe_role=key
                self.refresh_pipes(True)
            else:
                fields=self.air_ui[key]
                self.busy=True
                try:
                    fields[3].IsChecked=True
                    fields[6+2*axis].Text=VU.fmt(value)
                finally:self.busy=False
            self.validate()
            if not self.btnCreate.IsEnabled:
                message=self.tbStatus.Text
                self.restore(self.hist[self.hpos])
                if not pipe:
                    self.target=key
                    self.show_target()
                else:self.pipe_role=key
                self.draw()
                self.tbStatus.Foreground=C_BAD
                self.tbStatus.Text=message+u' Предыдущий размер сохранён.'
            else:self.record()
        finally:self.dim_busy=False

    def dim_key(self,sender,e):
        if e.Key in (Key.Enter,Key.Return,Key.Escape):
            e.Handled=True
            self.dim_commit(sender,e.Key!=Key.Escape)
            self.cv.Focus()

    def draw_dims(self,d,screen):
        from System.Windows.Controls import TextBox,Border
        from System.Windows.Shapes import Polyline
        from System.Windows import TextAlignment,FontWeights
        from System.Windows.Input import Cursors
        width,height=self.cv.ActualWidth,self.cv.ActualHeight
        if width<240 or height<180:return
        def put(obj,x,y):
            Canvas.SetLeft(obj,x)
            Canvas.SetTop(obj,y)
            self.cv.Children.Add(obj)
        def path(points,color,thick):
            line=Polyline()
            for xy in points:line.Points.Add(Point(*xy))
            line.Stroke=color
            line.StrokeThickness=thick
            line.IsHitTestVisible=False
            self.cv.Children.Add(line)
        def xy(pt):
            p=screen(self.project(pt))
            return p.X,p.Y
        def add(a,b,f=1.):return (a[0]+b[0]*f,a[1]+b[1]*f)
        def norm(v):return max(.0001,math.hypot(*v))
        def unit(v):return (v[0]/norm(v),v[1]/norm(v))
        def clamp(x,a,b):return max(a,min(b,x))
        c=xy(d['c'])
        axes=[add(xy(VU.offset(d['c'],ax,1.)),c,-1) for ax in d['axes']]
        W,H=d['size']
        u,v=d['delta']
        w,h=d['hole']
        ink=brush(16,39,47)
        mint=brush(104,255,201)
        gold=brush(255,217,115)
        def point(x,y):return add(add(c,axes[0],x),axes[1],y)
        def frame():
            pts=[point(i*W/2.-u,j*H/2.-v) for i,j in [(-1,-1),(1,-1),(1,1),(-1,1)]]
            return pts+[pts[0]]
        # Если выбранный узел с обратной стороны или вне кадра, даём проекцию его грани.
        inset=(self.project(d['n'])[2]>-.23 or min(norm(axes[0])*W,norm(axes[1])*H)<54
               or any(not(2<x<width-2 and 10<y<height-10) for x,y in frame()))
        if inset:
            bw,bh=min(width-24.,355.),min(height-34.,308.)
            left=12. if c[0]>width/2 else width-bw-12.
            top=max(12.,(height-bh)/2.)
            box=Border()
            box.Width,box.Height=bw,bh
            box.Background=brush(18,37,41,249)
            box.BorderBrush=brush(76,118,123)
            box.BorderThickness=Thickness(1)
            box.IsHitTestVisible=False
            put(box,left,top)
            k=min((bw-179.)/(H if d['n'][2] else W),(bh-152.)/(W if d['n'][2] else H))
            nx,ny,nz=d['n']
            axes=[(-ny*k,0.),(0.,-k)] if ny else ([(0.,k),(k,0.)] if nz else [(nx*k,0.),(0.,-k)])
            c=add(add((left+bw/2.,top+bh/2.+8.),axes[0],u),axes[1],v)
            self.label(d['title'],left+12.,top+9.,C_TXT,12)
        else:
            self.label(d['title'],18.,42. if self.mode==2 else 16.,C_TXT,13)
        def stroke(pts,color,t=1.4):
            path(pts,ink,t+2.)
            path(pts,color,t)
        stroke(frame(),brush(194,230,232),1.)
        if d['circle']:
            radius=d.get('diam',w)/2.
            contour=[point(radius*math.cos(j*math.pi/24.),radius*math.sin(j*math.pi/24.)) for j in range(49)]
        else:contour=[point(i*w/2.,j*h/2.) for i,j in [(-1,-1),(1,-1),(1,1),(-1,1),(-1,-1)]]
        stroke(contour,mint)
        if 'diam' in d:
            for a in axes:stroke([add(c,unit(a),-9),add(c,unit(a),9)],mint)
        taken=[]
        xb=(left+44.,left+bw-44.) if inset else (44.,width-44.)
        yb=(top+48.,top+bh-20.) if inset else (24.,height-24.)
        for i in (0,1):
            j=1-i
            edge=(-1 if d['low'][i] else 1)
            start=edge*d['size'][i]/2.-d['delta'][i]
            end=edge*d['hole'][i]/2.
            value=VU.fmt(abs(start-end))
            # Выносные линии от базы и касательной отверстия (для трубы — от оси).
            def score(sign):
                edgept=add(c,axes[j],sign*d['size'][j]/2.-d['delta'][j])
                return ((2000 if not (xb[0]+34<edgept[0]<xb[1]-34 and yb[0]+34<edgept[1]<yb[1]-34) else 0)
                        +abs(sign*d['size'][j]/2.-d['delta'][j]))
            across=min((1,-1),key=score)
            near=across*d['size'][j]/2.-d['delta'][j]
            along=unit(axes[i])
            normal=(-along[1],along[0])
            if (normal[0]*axes[j][0]+normal[1]*axes[j][1])*across<0:normal=(-normal[0],-normal[1])
            base=add(c,axes[i],start)
            obj=add(c,axes[i],end)
            off=add((0.,0.),axes[j],near)
            a=add(add(base,off),normal,20.)
            b=add(add(obj,off),normal,20.)
            stroke([add(base,off),add(a,normal,5.)],gold,1.)
            stroke([obj,add(obj,off),add(b,normal,5.)],gold,1.)
            stroke([add(a,along,edge*6.),add(b,along,-edge*6.)],gold)
            for pt in (a,b):
                tick=add(along,normal)
                stroke([add(pt,tick,-4.),add(pt,tick,4.)],gold)
            mid=add(a,add(b,a,-1),.5)
            pos=add(mid,normal,25.+abs(normal[0])*22.)
            def label_location():
                for step in (0,-1,1,-2,2,-3,3):
                    px,py=add(pos,along,step*(40.+abs(along[0])*40.))
                    x,y=clamp(px,*xb),clamp(py,*yb)
                    if taken and abs(x-taken[0][0])<82 and abs(y-taken[0][1])<36:continue
                    if not inset and ((x<280 and y>height-76) or (x>width-125 and y<102)):continue
                    if abs(mid[0]-x)>45 or abs(mid[1]-y)>20:return x,y
                return clamp(pos[0],*xb),clamp(pos[1],*yb)
            x,y=label_location()
            taken.append((x,y))
            stroke([mid,(x,y)],gold,1.)
            field=TextBox()
            field.Tag=(d,i,value)
            field.Text=value
            field.MinWidth=0.
            field.MinHeight=0.
            field.Width,field.Height=74.,28.
            field.FontSize=13.
            field.FontWeight=FontWeights.SemiBold
            field.TextAlignment=TextAlignment.Center
            field.VerticalContentAlignment=VerticalAlignment.Center
            field.Padding=Thickness(1)
            field.Margin=Thickness(0)
            field.Cursor=Cursors.IBeam
            field.Foreground=ink
            field.Background=brush(255,244,200)
            field.BorderBrush=gold
            field.BorderThickness=Thickness(1.5)
            field.ToolTip=d['title']+u' · '+d['labels'][i]+u', мм. Enter — применить, Esc — отменить.'
            field.GotKeyboardFocus+=lambda s,e:s.SelectAll()
            field.PreviewMouseLeftButtonDown+=self.dim_click
            field.PreviewKeyDown+=self.dim_key
            field.LostKeyboardFocus+=self.dim_blur
            self.dim_boxes.append(field)
            put(field,x-37.,y-14.)

    def dim_click(self,sender,e):
        if not sender.IsKeyboardFocusWithin:
            e.Handled=True
            axis=sender.Tag[1]
            sender.Focus()
            # Предыдущее поле могло применить правку и пересоздать оба размера.
            if len(self.dim_boxes)==2:
                target=self.dim_boxes[axis]
                if target!=sender:target.Focus()
                target.SelectAll()

    def dim_blur(self,sender,e):
        self.dim_commit(sender)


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
        from System.Windows.Media import VisualTreeHelper,Visual
        obj=e.OriginalSource
        while obj is not None and obj!=self.cv:
            if obj in self.dim_boxes:return
            if not isinstance(obj,Visual):break
            obj=VisualTreeHelper.GetParent(obj)
        if self.cv.IsKeyboardFocusWithin:self.cv.Focus()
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
        self.yaw = yw + dx * 0.5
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
            if isinstance(tag,tuple) and tag and tag[0] in ('section','port','pipe'):
                self.pick(tag)
            elif isinstance(tag, tuple) and tag and tag[0] == 'cube':
                self.yaw, self.pitch, self.roll = VC.look_from(tag[1], self.yaw)
                self.draw()
            elif isinstance(tag, tuple) and tag and tag[0] == 'roll':
                self.roll = (self.roll + tag[1]) % 360.0
                self.draw()

    def pick(self,tag):
        kind,index,row=tag[:3]
        if self.mode==2 and self.cbInst.SelectedIndex!=row:
            self.cbInst.SelectedIndex=row
        if kind=='pipe':
            self.target=None
            self.pipe_role=tag[3]
            self.sel=index
            self.show_target()
            self.refresh_sections(index)
            self.draw()
            self.reveal(self.pipePanel)
        elif kind=='section':
            self.on_select(index)
            if self.cfg['sections'][index]['type'] in (VU.HX,VU.RC):self.reveal(self.hxPanel)
        else:
            self.target=(row,index)
            self.show_target()
            self.draw()
            self.reveal(self.gbPorts)

    def on_wheel(self, sender, e):
        if self.cv.IsKeyboardFocusWithin:self.cv.Focus()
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



