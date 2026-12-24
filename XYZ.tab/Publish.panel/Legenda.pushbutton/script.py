# -*- coding: utf-8 -*-
"""Легенда обозначений: что видно на видах выбранных листов → ведомость условных обозначений в легенде.

Сценарий работы — два шага, всё в одном окне:
1. «Сканировать листы» — читает виды отмеченных листов (планы, разрезы, 3D) и заполняет
   предпросмотр без записи в проект. Строки редактируются прямо в предпросмотре.
2. «Создать легенду» — сборка по тем же настройкам и строкам в одной транзакции.

Разделы (Вентиляция / Кондиционирование) — не обязательны: комбо «Разделы» переключает режим
(без разделов / по ключевым словам / как ведомость Revit). Стиль текста, начертание и кегль —
штатным «Тип текстового примечания» Revit, по умолчанию выбирается некурсивный тип из проекта.

Логика — lib/xyz_legend.py (collect — только чтение, plan_sections — разделы, build — сборка).
"""
import io
import json
import os
import sys
import time

from pyrevit import revit, DB
import xyz_forms as forms

sys.modules.pop('xyz_legend', None)
import xyz_legend as L
sys.modules.pop('xyz_legend_preview', None)
import xyz_legend_preview as P
from System.Windows import Visibility

try:
    import xyz_settings as S
except Exception:
    S = None

import clr
clr.AddReference('System.Data')
import System
from System.Data import DataTable
from System.Windows import Thickness, HorizontalAlignment
from System.Windows.Controls import Canvas, CheckBox, ComboBoxItem, Button, DataGridLength
from System.Windows import RoutedEventHandler

doc = revit.doc
uidoc = revit.uidoc
TITLE = u'Легенда обозначений'
KEY = 'legend'
SWATCHES = ('square', 'circle', 'model')
INSULATION = ('square', 'duct', 'off')
ROW_GROUPS = ('series', 'width', 'name', 'none')


def row_grouping(cfg):
    # Прежние галочки сохранялись автоматически, даже если их не трогали.
    # После первого выбора в новом списке запоминаем выбранный режим.
    value = cfg.get('row_grouping')
    return value if value in ROW_GROUPS else 'series'

# --- оценка времени сборки (06.12.2026) ---------------------------------
# Замер инженера: 49 строк / 4 проекции → 196 компонентов → сборка 171 с.
# Ориентир: ≈0,8 с на компонент (строка × проекция) + надбавка на транзакцию.
SEC_PER_COMP = 0.8
SEC_OVERHEAD = 15.0

# --- границы ширин колонок и масштаб окна --------------------------------------
GRIP_PX = 8.0          # ширина полоски-разделителя у правого края заголовка
MIN_COL_W = 40.0       # минимальная ширина колонки после автоподбора
MAX_COL_W = 420.0      # максимальная ширина колонки после автоподбора
ZOOM_MIN = 0.6         # масштаб окна: 60 %
ZOOM_MAX = 1.6         # масштаб окна: 160 %
ZOOM_STEP = 0.05       # шаг масштаба окна за щелчок колеса

XAML = u'''<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
 xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml" Title="Легенда обозначений"
 Width="1380" Height="800" MinWidth="1020" MinHeight="620" WindowStartupLocation="CenterScreen"
 ShowInTaskbar="False" FontFamily="Segoe UI" FontSize="13">
 <Grid x:Name="root" Margin="8">
  <Grid.RowDefinitions><RowDefinition Height="*"/></Grid.RowDefinitions>
  <Grid.ColumnDefinitions>
   <ColumnDefinition x:Name="colL" Width="320" MinWidth="260"/>
   <ColumnDefinition Width="Auto"/>
   <ColumnDefinition Width="*" MinWidth="600"/>
  </Grid.ColumnDefinitions>

  <!-- Что собирать — диспетчер на всю высоту окна -->
  <Border Grid.Column="0" BorderBrush="#DDE3DE" BorderThickness="1" CornerRadius="4" Padding="8">
   <Grid>
    <Grid.RowDefinitions>
     <RowDefinition Height="Auto"/><RowDefinition Height="Auto"/><RowDefinition Height="Auto"/>
     <RowDefinition Height="Auto"/>
     <RowDefinition Height="*" MinHeight="120"/><RowDefinition Height="Auto"/>
    </Grid.RowDefinitions>
    <TextBlock Grid.Row="0" Text="Что собирать" FontWeight="SemiBold" Margin="0,0,0,8"/>
    <StackPanel Grid.Row="1">
     <Button x:Name="bCur" HorizontalContentAlignment="Stretch" Margin="0,0,0,6" Padding="10,4">
      <TextBlock x:Name="tCur" Text="Текущий лист" TextTrimming="CharacterEllipsis" FontWeight="SemiBold"/>
     </Button>
     <ComboBox x:Name="cbColl" MinHeight="26" Margin="0,0,0,6"/>
    </StackPanel>
    <StackPanel Grid.Row="2" Orientation="Horizontal" Margin="0,0,0,6">
     <Button x:Name="bAll" Content="Все" MinWidth="52" Margin="0,0,4,0"/>
     <Button x:Name="bNone" Content="Ничего" MinWidth="66"/>
     <TextBlock x:Name="tSheets" VerticalAlignment="Center" Margin="8,0,0,0" Foreground="#7A847C"/>
    </StackPanel>
    <Grid Grid.Row="3" Margin="0,0,0,6">
     <Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="Auto"/></Grid.ColumnDefinitions>
     <TextBox x:Name="tbFind" Grid.Column="0" MinHeight="24" ToolTip="Поиск листа по номеру или наименованию"/>
     <Button x:Name="bFindClear" Grid.Column="1" Content="Очистить" MinWidth="64" Margin="4,0,0,0" Padding="6,1"
             ToolTip="Очистить строку поиска"/>
    </Grid>
    <ListBox x:Name="lbSheets" Grid.Row="4" ScrollViewer.HorizontalScrollBarVisibility="Disabled"
             BorderBrush="#E7ECE7" Background="#FAFCFA" Padding="2" MinHeight="120"/>
    <StackPanel Grid.Row="5" Margin="0,10,0,0">
     <TextBlock Text="Что из отмеченных листов" FontSize="11" Foreground="#7A847C" Margin="0,0,0,2"/>
     <ComboBox x:Name="cbMode" MinHeight="24" Margin="0,0,0,8"/>
     <TextBlock Text="Параметр наименования" FontSize="11" Foreground="#7A847C" Margin="0,0,0,2"/>
     <TextBox x:Name="tbParam" MinHeight="24" Margin="0,0,0,8"/>
     <TextBlock Text="Максимум строк (0 — без ограничения)" FontSize="11" Foreground="#7A847C" Margin="0,0,0,2" TextWrapping="Wrap"/>
     <TextBox x:Name="tbMax" Width="70" MinHeight="26" HorizontalAlignment="Left"/>
    </StackPanel>
   </Grid>
  </Border>

  <GridSplitter Grid.Column="1" Width="8" HorizontalAlignment="Center" VerticalAlignment="Stretch"
                Background="Transparent" ResizeDirection="Columns"/>

  <Grid Grid.Column="2">
   <Grid.RowDefinitions>
    <RowDefinition Height="Auto"/><RowDefinition Height="Auto"/><RowDefinition Height="*" MinHeight="200"/>
    <RowDefinition Height="Auto"/><RowDefinition Height="Auto"/>
   </Grid.RowDefinitions>

   <ScrollViewer x:Name="scTop" VerticalScrollBarVisibility="Auto" HorizontalScrollBarVisibility="Disabled">
    <TabControl x:Name="tabsOptions" SelectedIndex="0" BorderBrush="#CDDAD0">
     <TabItem Header="Структура и проекции" Padding="12,6">
     <StackPanel Margin="10,8">
      <DockPanel Margin="0,0,0,8">
       <TextBlock DockPanel.Dock="Left" VerticalAlignment="Center" Text="Доработка существующей легенды" Margin="0,0,10,0"/>
       <ComboBox x:Name="cbLegend" MinHeight="26" ToolTip="При доработке выбранный вид будет обновлён на месте"/>
      </DockPanel>
     <Grid>
      <Grid.ColumnDefinitions>
       <ColumnDefinition Width="*"/><ColumnDefinition Width="*"/><ColumnDefinition Width="*"/>
      </Grid.ColumnDefinitions>
      <StackPanel Margin="0,0,16,0">
       <TextBlock Text="Разделы" FontSize="11" Foreground="#7A847C"/><ComboBox x:Name="cbSecMode" MinHeight="24" Margin="0,0,0,6"/>
       <TextBlock Text="Расположение разделов" FontSize="11" Foreground="#7A847C"/><ComboBox x:Name="cbLayout" MinHeight="24" Margin="0,0,0,6"/>
       <TextBlock Text="Группировать по" FontSize="11" Foreground="#7A847C"/><ComboBox x:Name="cbGroup" MinHeight="24" Margin="0,0,0,6"/>
       <TextBlock Text="Слова раздела (через ;)" FontSize="11" Foreground="#7A847C"/><TextBox x:Name="tbSec" MinHeight="24"/>
      </StackPanel>
      <StackPanel Grid.Column="1" Margin="0,0,16,0">

       <TextBlock Text="Проекции в строке" FontSize="11" Foreground="#7A847C"/><ComboBox x:Name="cbProj" MinHeight="24" Margin="0,0,0,6"/>
       <Grid Margin="0,0,0,6">
        <Grid.ColumnDefinitions><ColumnDefinition Width="2*"/><ColumnDefinition Width="3*"/></Grid.ColumnDefinitions>
        <StackPanel Margin="0,0,8,0">
         <TextBlock Text="Детализация" FontSize="11" Foreground="#7A847C"/>
         <ComboBox x:Name="cbDetail" MinHeight="24"/>
        </StackPanel>
        <StackPanel Grid.Column="1">
         <TextBlock Text="Визуальный стиль" FontSize="11" Foreground="#7A847C"/>
         <ComboBox x:Name="cbVisual" MinHeight="24" ToolTip="Стиль всех проекций в предпросмотре и на виде легенды.">
          <ComboBoxItem Content="Скрытая линия"/>
          <ComboBoxItem Content="Каркас"/>
         </ComboBox>
        </StackPanel>
       </Grid>
       <StackPanel Orientation="Horizontal" Margin="0,0,0,6">
        <TextBlock Text="Масштаб 1 :" FontSize="11" Foreground="#7A847C" VerticalAlignment="Center" Margin="0,0,6,0"/>
        <TextBox x:Name="tbScale" Width="54" MinHeight="24"/>
        <ComboBox x:Name="cbScale" Width="84" MinHeight="24" Margin="4,0,0,0"/>
       </StackPanel>
       <TextBlock Text="Объединение строк" FontSize="11" Foreground="#7A847C"/>
       <ComboBox x:Name="cbRows" MinHeight="24" ToolTip="В одной строке серии показан один образец и суммарное количество. Для просмотра исходных марок выберите строку и наведите на её заголовок.">
        <ComboBoxItem Content="По сериям — одна строка на серию"/>
        <ComboBoxItem Content="По сериям с учётом ширины щели и исполнения"/>
        <ComboBoxItem Content="По одинаковым названиям в семействе"/>
        <ComboBoxItem Content="Без объединения — все типоразмеры"/>
       </ComboBox>
      </StackPanel>
      <StackPanel Grid.Column="2">
       <TextBlock Text="Ширина на листе, мм" FontWeight="SemiBold" Margin="0,0,0,8"/>
       <DockPanel Margin="0,0,0,6"><TextBox DockPanel.Dock="Right" x:Name="tbWDesc" Width="68"/><TextBlock VerticalAlignment="Center" Text="Описание"/></DockPanel>
       <DockPanel Margin="0,0,0,6"><TextBox DockPanel.Dock="Right" x:Name="tbWMark" Width="68"/><TextBlock VerticalAlignment="Center" Text="Марка"/></DockPanel>
       <DockPanel Margin="0,0,0,6"><TextBox DockPanel.Dock="Right" x:Name="tbWGraf" Width="68"/><TextBlock VerticalAlignment="Center" Text="Проекция, мин."/></DockPanel>
       <DockPanel><TextBox DockPanel.Dock="Right" x:Name="tbPadText" Width="68"/><TextBlock VerticalAlignment="Center" Text="Отступ текста"/></DockPanel>
      </StackPanel>
     </Grid>
     </StackPanel>
     </TabItem>
     <TabItem Header="Оформление и примечание" Padding="12,6">
     <Grid Margin="10,8">
      <Grid.ColumnDefinitions>
       <ColumnDefinition Width="*"/><ColumnDefinition Width="*"/><ColumnDefinition Width="*"/>
      </Grid.ColumnDefinitions>
      <StackPanel><TextBlock FontWeight="SemiBold" Foreground="#244936" Text="Таблица" Margin="0,0,0,7"/>
       <CheckBox x:Name="ckGrid" Content="Границы таблицы" Margin="0,0,0,6"/>
       <CheckBox x:Name="ckFrame" Content="Внешняя рамка" Margin="0,0,0,6"/>
       <CheckBox x:Name="ckHLines" Content="Горизонтальные линии" Margin="0,0,0,6"/>
       <CheckBox x:Name="ckVLines" Content="Вертикальные линии" Margin="0,0,0,6"/>
       <DockPanel Margin="0,0,12,0">
        <TextBlock DockPanel.Dock="Left" VerticalAlignment="Center" Margin="0,0,8,0" Text="Изоляция"/>
        <ComboBox x:Name="cbInsulation" MinHeight="24" ToolTip="По материалу видимых сетей, включая скрытую на виде изоляцию"/>
       </DockPanel>
      </StackPanel>
      <StackPanel Grid.Column="1"><TextBlock FontWeight="SemiBold" Foreground="#244936" Text="Графика" Margin="0,0,0,7"/>
       <CheckBox x:Name="ckHead" Content="Шапка таблицы" Margin="0,0,0,6"/>
       <CheckBox x:Name="ckProjectionTitles" Content="Заголовки проекций" Margin="0,0,0,6"
                 ToolTip="Подписать графы отдельно по направлениям вместо общей надписи «Графический вид»"/>
       <CheckBox x:Name="ckHeadRule" Content="Линия под шапкой" Margin="0,0,0,6"/>
       <CheckBox x:Name="ckGfxSep" Content="Разделители проекций" Margin="0,0,0,6"/>
       <CheckBox x:Name="ckGfxBorder" Content="Рамка каждой проекции" Margin="0,0,0,6"/>
      </StackPanel>
      <StackPanel Grid.Column="2"><TextBlock FontWeight="SemiBold" Foreground="#244936" Text="Подписи и примечания" Margin="0,0,0,7"/>
       <CheckBox x:Name="ckView" Content="Столбец «Вид»" Margin="0,0,0,6"/>
       <CheckBox x:Name="ckBr" Content="Скобки однотипных" Margin="0,0,0,6"/>
       <CheckBox x:Name="ckSys" Content="Системы" Margin="0,0,0,6"/>
       <CheckBox x:Name="ckCnt" Content="Количество" Margin="0,0,0,6"/>
       <DockPanel LastChildFill="True">
       <TextBlock DockPanel.Dock="Left" VerticalAlignment="Center" Margin="0,0,8,0" Text="Цвета систем"/>
       <ComboBox x:Name="cbSwatch" MinHeight="24" ToolTip="Форма образца цвета системы"/>
       </DockPanel>
      </StackPanel>
     </Grid>
     </TabItem>
     <TabItem Header="Текст и название" Padding="12,6">
      <StackPanel Margin="10,8">
       <Grid Margin="0,0,0,10">
        <Grid.ColumnDefinitions><ColumnDefinition/><ColumnDefinition/><ColumnDefinition/></Grid.ColumnDefinitions>
        <StackPanel Margin="0,0,12,0"><TextBlock Text="Тип текста из проекта" Height="24"/><ComboBox x:Name="cbText" MinHeight="26"/></StackPanel>
        <StackPanel Grid.Column="1" Margin="0,0,12,0"><CheckBox x:Name="ckTitle" Content="Заголовок над таблицей" Height="24"/><TextBox x:Name="tbTitle" MinHeight="26"/></StackPanel>
        <StackPanel Grid.Column="2"><TextBlock Text="Имя легенды" Height="24"/><TextBox x:Name="tbName" MinHeight="26"/></StackPanel>
       </Grid>
       <CheckBox x:Name="ckOpen" Content="Открыть легенду после создания"/>
      </StackPanel>
     </TabItem>
    </TabControl>
   </ScrollViewer>
   <GridSplitter Grid.Row="1" Height="6" HorizontalAlignment="Stretch" VerticalAlignment="Center"
                 Background="Transparent" ResizeBehavior="PreviousAndNext" ResizeDirection="Rows"/>

   <Grid x:Name="workspace" Grid.Row="2" Background="#F4F7F5">
    <Grid.RowDefinitions>
     <RowDefinition Height="Auto"/><RowDefinition Height="*"/><RowDefinition Height="Auto"/>
    </Grid.RowDefinitions>
    <DockPanel Margin="6,3,6,5">
       <Button DockPanel.Dock="Left" x:Name="bRows" Content="Все строки ▾" Margin="0,0,8,0" ToolTip="Список строк, категории, виды и исключённые позиции"/>
       <Button DockPanel.Dock="Left" x:Name="bUndoHide" Content="Вернуть" Visibility="Collapsed" Margin="0,0,8,0" ToolTip="Вернуть последние исключённые строки"/>
       <StackPanel DockPanel.Dock="Right" Orientation="Horizontal">
        <Button x:Name="bJump" Content="К цветам" Visibility="Collapsed" Margin="0,0,10,0" ToolTip="Перейти к образцам систем или вернуться к началу таблицы"/>
        <Button x:Name="bLess" Content="−" Width="38" ToolTip="Уменьшить"/>
        <Button x:Name="bFit" Content="По ширине" MinWidth="94" Margin="4,0" ToolTip="Уместить по ширине"/>
        <Button x:Name="bMore" Content="+" Width="38" ToolTip="Увеличить"/>
       </StackPanel>
       <ComboBox x:Name="cbPage" Width="130" Margin="0,0,8,0" Visibility="Collapsed"/>
       <TextBlock x:Name="tPicked" DockPanel.Dock="Right" VerticalAlignment="Center" Margin="8,0,12,0"
                  Foreground="#0064AE" FontWeight="SemiBold"/>
       <TextBlock x:Name="tPaper" ToolTip="Очертания построены по доступной геометрии. Скрытые линии и переносы текста в Revit могут отличаться." VerticalAlignment="Center" Foreground="#365242" TextTrimming="CharacterEllipsis" Margin="0,0,8,0"/>
      </DockPanel>
      <Grid Grid.Row="1" x:Name="stage" Background="#E5EBE7" ClipToBounds="True">
       <Grid.RowDefinitions><RowDefinition Height="*"/><RowDefinition Height="Auto"/></Grid.RowDefinitions>
       <ScrollViewer x:Name="paperScroll" HorizontalScrollBarVisibility="Auto" VerticalScrollBarVisibility="Auto" CanContentScroll="False">
        <Grid x:Name="paperHost" HorizontalAlignment="Center" VerticalAlignment="Top" Background="Transparent">
         <Image x:Name="paper" Stretch="Fill" Margin="10"/>
         <Canvas x:Name="marks" IsHitTestVisible="False" ClipToBounds="True"/>
        </Grid>
       </ScrollViewer>
       <TextBlock x:Name="tEmpty" VerticalAlignment="Center" HorizontalAlignment="Center" TextAlignment="Center"
          FontSize="15" Foreground="#415B4E" TextWrapping="Wrap" Margin="18" Text="Выберите листы и нажмите «Сканировать листы»"/>
       <Border x:Name="rowTools" VerticalAlignment="Top" HorizontalAlignment="Center" Visibility="Collapsed"
               Background="White" BorderBrush="#599AC7" BorderThickness="1" CornerRadius="7" Padding="10,6">
        <ScrollViewer x:Name="toolScroll" VerticalScrollBarVisibility="Auto" HorizontalScrollBarVisibility="Disabled">
         <StackPanel>
          <DockPanel>
           <Button DockPanel.Dock="Right" x:Name="bDeselect" Content="×" ToolTip="Снять выделение (Esc)" Width="28" Padding="0"/>
           <Button DockPanel.Dock="Right" x:Name="bExclude" Content="Исключить" Margin="0,0,8,0" Padding="8,1" ToolTip="Убрать выделенные строки из легенды"/>
           <Button DockPanel.Dock="Right" x:Name="bDown" Content="↓" ToolTip="Ниже в разделе" Width="30" Padding="0" Margin="0,0,6,0"/>
           <Button DockPanel.Dock="Right" x:Name="bUp" Content="↑" ToolTip="Выше в разделе" Width="30" Padding="0" Margin="0,0,3,0"/>
           <Button DockPanel.Dock="Right" x:Name="bEdit" Content="Текст" Padding="8,1" Margin="0,0,6,0"/>
           <Button DockPanel.Dock="Right" x:Name="bActions" Content="Строки ▾" Padding="8,1" Margin="0,0,6,0"/>
           <TextBlock x:Name="tRow" FontWeight="SemiBold" Foreground="#164A68" VerticalAlignment="Center" TextTrimming="CharacterEllipsis" Margin="0,0,10,0"/>
          </DockPanel>
          <WrapPanel x:Name="checks" Margin="0,6,0,3"/>
          <TextBlock x:Name="tRowHint" Foreground="#51645E" FontSize="11" TextWrapping="Wrap"/>
          <Grid x:Name="editLine" Visibility="Collapsed" Margin="0,6,0,2">
           <Grid.ColumnDefinitions><ColumnDefinition Width="1.2*"/><ColumnDefinition Width="2.6*"/><ColumnDefinition Width="1.6*"/></Grid.ColumnDefinitions>
           <StackPanel Margin="0,0,5,0"><TextBlock Text="Марка"/><TextBox x:Name="edMark"/></StackPanel>
           <StackPanel Grid.Column="1" Margin="0,0,5,0"><TextBlock Text="Описание"/><TextBox x:Name="edName"/></StackPanel>
           <StackPanel Grid.Column="2"><TextBlock Text="Примечание"/><TextBox x:Name="edNote"/></StackPanel>
          </Grid>
         </StackPanel>
        </ScrollViewer>
       </Border>
      </Grid>
    <Border Grid.Row="2" x:Name="rowList" Visibility="Collapsed" BorderBrush="#CDDAD0" Background="White" BorderThickness="1" CornerRadius="4" Padding="6">
    <Grid>
     <Grid.RowDefinitions>
      <RowDefinition Height="Auto"/><RowDefinition Height="*"/>
     </Grid.RowDefinitions>
     <ScrollViewer x:Name="rowFilters" VerticalScrollBarVisibility="Auto">
    <Grid>
     <Grid.RowDefinitions>
      <RowDefinition Height="Auto"/><RowDefinition Height="Auto"/>
      <RowDefinition Height="Auto"/><RowDefinition Height="Auto"/>

     </Grid.RowDefinitions>
     <DockPanel Grid.Row="0" Margin="0,0,0,2" LastChildFill="False">
      <CheckBox x:Name="ckFields" Content="Категория, семейство и тип" VerticalAlignment="Center"/>
      <CheckBox x:Name="ckShowAll" DockPanel.Dock="Right" Content="Показать исключённые строки" VerticalAlignment="Center" Margin="8,0,0,0"
                ToolTip="По умолчанию в таблице только то, что пойдёт в легенду"/>
     </DockPanel>
     <ScrollViewer Grid.Row="2" MaxHeight="40" VerticalScrollBarVisibility="Auto" Margin="0,0,0,4"><WrapPanel x:Name="wpCats"/></ScrollViewer>
     <!-- Виды (названия видов модели): галочка = вид включён в легенду целиком -->
     <DockPanel Grid.Row="3" Margin="0,0,0,4">
      <TextBlock DockPanel.Dock="Left" Text="Виды" FontSize="11" Foreground="#7A847C"
                 VerticalAlignment="Center" Margin="0,0,8,0"/>
      <Button DockPanel.Dock="Right" x:Name="bViewsAll" Content="Все виды" MinWidth="82" Margin="8,0,0,0" Padding="6,1"/>
      <Button DockPanel.Dock="Right" x:Name="bViewsNone" Content="Ни одного" MinWidth="86" Margin="8,0,0,0" Padding="6,1"/>
      <ScrollViewer MaxHeight="34" VerticalScrollBarVisibility="Auto" HorizontalScrollBarVisibility="Disabled"
                    VerticalAlignment="Center">
       <WrapPanel x:Name="wpViews"/>
      </ScrollViewer>
     </DockPanel>
     </Grid>
     </ScrollViewer>
     <DataGrid x:Name="grid" Grid.Row="1" AutoGenerateColumns="False" CanUserAddRows="False" CanUserDeleteRows="False"
               HeadersVisibility="Column" GridLinesVisibility="Horizontal" HorizontalGridLinesBrush="#DDE3DE"
               Background="White" BorderBrush="#DDE3DE" RowHeaderWidth="0" SelectionUnit="FullRow" SelectionMode="Extended">
      <DataGrid.Resources>
       <SolidColorBrush x:Key="{x:Static SystemColors.InactiveSelectionHighlightBrushKey}" Color="#CDE9FF"/>
       <SolidColorBrush x:Key="{x:Static SystemColors.InactiveSelectionHighlightTextBrushKey}" Color="#063C65"/>
      </DataGrid.Resources>
     </DataGrid>
    </Grid>
   </Border>
   </Grid>
   <DockPanel Grid.Row="3" Margin="0,6,0,0" LastChildFill="False">
    
    <Button x:Name="bClose" DockPanel.Dock="Right" Content="Закрыть" MinWidth="90" Margin="8,0,0,0" IsCancel="True"/>
    <Button x:Name="bApply" DockPanel.Dock="Right" Content="Создать легенду" MinWidth="170" Margin="8,0,0,0" IsEnabled="False"/>
    <Button x:Name="bSave" DockPanel.Dock="Right" Content="Сохранить настройки" MinWidth="160" Margin="8,0,0,0" ToolTip="Запомнить настройки выбранной легенды в постоянном хранилище"/>
    <Button x:Name="bScan" DockPanel.Dock="Right" Content="Сканировать листы" MinWidth="170" Margin="8,0,0,0" Background="#2C793B" Foreground="White" FontWeight="SemiBold"/>
   </DockPanel>
   <TextBlock x:Name="tStatus" Grid.Row="4" Margin="0,6,0,0" Foreground="#7A847C" TextWrapping="Wrap"
              Text="Настройте вид таблицы в предпросмотре. Изменения попадут в проект только после подтверждения."/>
  </Grid>
 </Grid>
</Window>'''

COLS = [u'Вкл', u'Категория', u'Семейство', u'Тип', u'Марка', u'Наименование', u'Примечание', u'Кол', u'Листы', u'Вид',
        u'План', u'Спереди', u'Сзади', u'Слева', u'Справа', u'3D', u'_i']
# переключатели видов для каждой строки (эталон: план → вид2 → вид3 → 3D)
VIEWCOLS = (u'План', u'Спереди', u'Сзади', u'Слева', u'Справа', u'3D')
VIEWDIR = {u'План': -8, u'Спереди': -7, u'Сзади': -6, u'Слева': -10, u'Справа': -9, u'3D': -3}
# обратная карта: направление взгляда → колонка таблицы строк
DIR_COL = dict((v, k) for k, v in VIEWDIR.items())
# редактируемые колонки: «Вкл», наименование, примечание и галочки видов
EDIT = (u'Вкл', u'Наименование', u'Примечание') + VIEWCOLS
# Что собирать: 0 — одна сводная легенда по выбранным листам,
# 1 — отдельная легенда на каждый выбранный лист, 2 — общая легенда по всем листам.
MODES = [u'Выбранные листы — одна сводная легенда',
         u'Выбранные листы — отдельная легенда на каждый лист',
         u'Все листы — общая легенда']
# Разделы — не обязательны: 0 — без разделов (одна плоская легенда),
# 1 — по ключевым словам, 2 — как ведомость Revit (группировка по признаку).
SEC_MODES = [u'Без разделов — одна плоская легенда',
             u'По ключевым словам',
             u'По полю, как в ведомости']
SEC_MODE_KEYS = [u'flat', u'keywords', u'schedule']
# Расположение разделов: 0 — столбиком (по умолчанию), 1 — рядом, как в эталоне Бересты.
LAYOUTS = [u'Друг под другом',
           u'Рядом по горизонтали']
LAYOUT_KEYS = [u'stack', u'row']
# группировка для режима «как ведомость Revit»: (подпись, признак строки)
GROUP_ITEMS = [(u'Семейство', u'family'), (u'Тип', u'type'), (u'Марка', u'mark'),
                (u'Наименование', u'name'), (u'Категория', u'category')]
# пресеты масштаба (последний — «Другой», значение из поля «Масштаб 1 :»)
SCALES = [u'20', u'50', u'75', u'100', u'200', u'Другой']
# --- единая таблица: колонки и шаблоны ячеек --------------------------------
# Таблица одна: то, что пойдёт в легенду, в порядке легенды. Колонки строим сами
# (AutoGenerateColumns=False) — ради кнопок порядка и набора проекций в одной ячейке.
_XNS = u"xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation'"
TPL_CHECK = (u"<DataTemplate " + _XNS + u">"
             u"<CheckBox IsChecked='{Binding Path=%s, Mode=TwoWay, UpdateSourceTrigger=PropertyChanged}' "
             u"HorizontalAlignment='Center' VerticalAlignment='Center'/></DataTemplate>")
TPL_MOVE = (u"<DataTemplate " + _XNS + u">"
            u"<StackPanel Orientation='Horizontal' HorizontalAlignment='Center'>"
            u"<Button Content='↑' Width='20' Height='20' Padding='0' Margin='0,0,2,0' Tag='{Binding _i}'/>"
            u"<Button Content='↓' Width='20' Height='20' Padding='0' Tag='{Binding _i}'/>"
            u"</StackPanel></DataTemplate>")
TPL_VIEWS = (u"<DataTemplate " + _XNS + u">"
             u"<Grid Margin='2,1'>"
             u"<Grid.ColumnDefinitions><ColumnDefinition Width='*'/><ColumnDefinition Width='*'/>"
             u"<ColumnDefinition Width='*'/></Grid.ColumnDefinitions>"
             u"<Grid.RowDefinitions><RowDefinition Height='Auto'/><RowDefinition Height='Auto'/></Grid.RowDefinitions>"
             + u''.join(u"<CheckBox Grid.Row='%d' Grid.Column='%d' Content='%s' FontSize='10' Margin='1,0' "
                        u"VerticalAlignment='Center' "
                        u"IsChecked='{Binding Path=%s, Mode=TwoWay, UpdateSourceTrigger=PropertyChanged}'/>"
                        % (i // 3, i % 3, c, c) for i, c in enumerate(VIEWCOLS))
             + u"</Grid></DataTemplate>")
# Текст в ячейке обрезается по краю колонки: значение не вылезает за границу
# и не наезжает на соседнюю колонку (иначе таблица читается неверно).
TPL_TEXT = (u"<DataTemplate " + _XNS + u">"
            u"<TextBlock Text='{Binding %s}' TextTrimming='CharacterEllipsis' Padding='3,0' "
            u"VerticalAlignment='Center'/></DataTemplate>")
# колонки, которых нет в данных строки, но которые нужны таблице
SERVICE_COLS = ((u'_n', System.String), (u'_ord', System.Int32))


def col_specs(with_fields):
    """Колонки единой таблицы: (заголовок, колонка данных, вид, ширина).

    Все ширины — фиксированные: колонки не «разъезжаются» ни при прокрутке,
    ни при изменении размера окна. Текст, который не влезает в свою колонку,
    обрезается многоточием (см. TPL_TEXT) и НЕ заезжает на соседние колонки.
    """
    specs = [(u'№', u'_n', 'text', 30), (u'⇅', u'_i', 'move', 46),
             (u'Вкл', u'Вкл', 'check', 34),
             (u'Марка', u'Марка', 'edit', 76), (u'Описание', u'Наименование', 'edit', 230),
             (u'Примечание', u'Примечание', 'edit', 130), (u'Кол', u'Кол', 'text', 44),
             (u'Листы', u'Листы', 'text', 78), (u'Вид', u'Вид', 'text', 150),
             (u'Проекции', u'План', 'views', 176)]
    if with_fields:
        specs += [(u'Категория', u'Категория', 'text', 84), (u'Семейство', u'Семейство', 'text', 106),
                  (u'Тип', u'Тип', 'text', 94)]
    return specs


def xaml_reader():
    """XamlReader.Parse — шаблоны ячеек таблицы."""
    import clr
    clr.AddReference('PresentationFramework')
    clr.AddReference('PresentationCore')
    clr.AddReference('System.Xaml')
    try:
        import System.Windows.Markup
        return System.Windows.Markup.XamlReader
    except Exception:
        from System import Type, String
        t = Type.GetType('System.Windows.Markup.XamlReader, PresentationFramework')
        if t is None:
            raise Exception(u'не найден XamlReader')
        for m in t.GetMethods():
            try:
                ps = m.GetParameters()
                if m.Name == 'Parse' and len(ps) == 1 and ps[0].ParameterType == String:
                    return (lambda mm: (lambda x: mm.Invoke(None, [x])))(m)
            except Exception:
                pass
        raise Exception(u'нет XamlReader.Parse')


def trim_style(base=None):
    """Стиль ячейки-текста: текст обрезается по краю колонки (не наезжает на соседние).

    base — стиль колонки по умолчанию: его установки сохраняются, добавляется
    только обрезка.
    """
    from System.Windows import Style, TextTrimming, Setter
    from System.Windows.Controls import TextBlock
    st = Style()
    st.TargetType = TextBlock
    if base is not None:
        try:
            for old in base.Setters:
                s2 = Setter()
                s2.Property = old.Property
                s2.Value = old.Value
                st.Setters.Add(s2)
        except Exception:
            pass
    sn = Setter()
    sn.Property = TextBlock.TextTrimmingProperty
    sn.Value = TextTrimming.CharacterEllipsis
    st.Setters.Add(sn)
    return st


def mint_brush():
    """Мятная подложка выделения колонок (как в «Пульте»)."""
    try:
        from System.Windows.Media import SolidColorBrush, Color
        br = SolidColorBrush(Color.FromRgb(0xD9, 0xEF, 0xE3))
        br.Freeze()
        return br
    except Exception:
        return None


def header_box(title):
    """Заголовок колонки — рамка: в ней подсвечивается выделение колонок."""
    try:
        from System.Windows.Controls import Border, TextBlock
        from System.Windows import FontWeights
        br = Border()
        br.Padding = Thickness(4.0, 1.0, 4.0, 1.0)
        br.Margin = Thickness(1.0, 2.0, 1.0, 2.0)
        tb = TextBlock()
        tb.Text = title
        tb.FontWeight = FontWeights.SemiBold
        br.Child = tb
        return br
    except Exception:
        return title


def project_key():
    try:
        return doc.ProjectInformation.UniqueId
    except Exception:
        return None


def cfg_load():
    d = {}
    if S is not None:
        try:
            d = dict(S.get(KEY) or {})
        except Exception:
            d = {}
    if not d.get('sample_project') or d.get('sample_project') != project_key():
        d.pop('manual_groups', None)
        d.pop('samples', None)
    return d


def cfg_save(d):
    d = dict(d, sample_project=project_key())
    if S is None:
        return
    try:
        if dict(S.get(KEY) or {}) != d:
            S.set(KEY, d)
    except Exception:
        pass


def fit_screen(win):
    """Не выходить за экран: окно должно помещаться на ноутбук 1366×768."""
    try:
        from System.Windows import SystemParameters
        wa = SystemParameters.WorkArea
        win.Width = min(float(win.Width), wa.Width - 8.0)
        win.Height = min(float(win.Height), wa.Height - 8.0)
    except Exception:
        pass


def report_detail(res):
    """Подробности отчёта: строки без обозначения, замечания и замер этапов сборки."""
    parts = []
    if res.get('nosym'):
        parts.append(u'\n'.join([u'Без обозначения:'] + res['nosym']))
    if res.get('errors'):
        parts.append(u'Замечания:\n' + u'\n'.join(res['errors']))
    stages = []
    for m in (res.get('made') or [res]):
        if m.get('timing'):
            stages.append(u'Этапы «%s»: ' % (m.get('name') or u'') +
                          u', '.join(u'%s %.2f с' % (n, v) for n, v in m['timing']))
        pl = m.get('place')
        if pl:
            line = u'Расстановка «%s»: копией %d, перемещением %d' % (m.get('name') or u'',
                                                                      pl.get('copy') or 0, pl.get('move') or 0)
            if pl.get('t_copy') is not None:
                line += u' (копия %.3f с)' % pl['t_copy']
            stages.append(line)
    if res.get('cfg_errors'):
        parts.append(u'Настройки легенды НЕ сохранены:\n' + u'\n'.join(res['cfg_errors']))
    if stages:
        parts.append(u'\n'.join(stages))
    return u'\n\n'.join(parts) or None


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
        num = (sh.SheetNumber or u'').strip()
        name = (sh.Name or u'').strip()
        if num and name:
            label = u'%s — %s' % (num, name)
        elif num:
            label = u'%s — (без названия)' % num
        elif name:
            label = u'(без номера) %s' % name
        else:
            label = u'(лист без номера и названия)'
        res.append((sh, coll, label))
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


def current_sheet_ids():
    """Лист Revit или все листы, где размещён активный вид."""
    av = doc.ActiveView
    if av is None:
        return set()
    if isinstance(av, DB.ViewSheet):
        return {L.idv(av.Id)}
    return set(L.idv(sh.Id) for sh in L.legend_sheets(doc, av))


def open_sheet_ids():
    try:
        return set(L.idv(w.ViewId) for w in uidoc.GetOpenUIViews())
    except Exception:
        return set()


def sheet_key(sh):
    return u'uid:' + sh.UniqueId


def sheet_matches(sh, keys, allow_legacy=True):
    # Старые версии сохраняли только номер и название.
    return (sheet_key(sh) in keys or
            (allow_legacy and u'%s|%s' % ((sh.SheetNumber or u'').strip(), sh.Name or u'') in keys))


# ------------------------------------------------------------------ легенды и оценка

LEG_CFG_PREFIX = u'legend_cfg_'


def script_legends(doc):
    """Легенды проекта, созданные этим скриптом — только они попадают в список.

    Своя легенда: имя равно префиксу скрипта, префикс + «_…» или префикс + « (N)»
    (так скрипт их называет). Чужие легенды («db_УО_*», «db_Легенда_Обозначения Общая»
    и прочие) в список не попадают, и доработать их нельзя.
    Шаблоны легенд (IsTemplate) в список не попадают — как и в L.legends(doc).
    """
    out = []
    for v in DB.FilteredElementCollector(doc).OfClass(DB.View):
        try:
            if v.ViewType != DB.ViewType.Legend:
                continue
            if v.IsTemplate:
                continue
            nm = v.Name or u''
        except Exception:
            continue
        if not is_script_legend(nm):
            continue
        out.append(v)
    out.sort(key=lambda v: L.nat_key(v.Name or u''))
    return out


def is_script_legend(name):
    """Имя вида — легенда, созданная этим скриптом?"""
    nm = name or u''
    if u'Черновик' in nm:
        return False
    if nm == L.PREFIX:
        return True
    if nm.startswith(L.PREFIX + u'_'):
        return True
    if nm.startswith(L.PREFIX + u' ('):
        return True
    return False


def _id_str(view_id):
    """ElementId (или число) → строка для ключа настроек."""
    try:
        return unicode(L.idv(view_id))
    except Exception:
        try:
            return unicode(view_id)
        except Exception:
            return u''


def legend_cfg_key(view_id):
    """Ключ настроек легенды в постоянном хранилище: 'legend_cfg_<id>'."""
    return u'%s%s' % (LEG_CFG_PREFIX, _id_str(view_id))


def legend_cfg_load(view_id):
    """Сохранённые настройки легенды (пустой словарь — если их нет).

    В хранилище кладём словарь; старые записи — JSON-строка, поэтому
    понимаем и то, и другое.
    """
    if S is None:
        return {}
    try:
        raw = S.get(legend_cfg_key(view_id))
    except Exception:
        return {}
    if not raw:
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        d = json.loads(raw)
    except Exception:
        return {}
    return d if isinstance(d, dict) else {}


def _json_safe(v):
    """Значение, которое json.dumps точно возьмёт; всё остальное — строкой.

    Раньше legend_cfg_save глотала ошибку сериализации, и настройки легенды могли
    молча не попасть в хранилище. Теперь приводим всё к безопасному виду.
    """
    if v is None or isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, (str, unicode)):
        return v
    if isinstance(v, dict):
        return dict((unicode(k), _json_safe(x)) for k, x in v.items())
    if isinstance(v, (list, tuple, set)):
        return [_json_safe(x) for x in v]
    try:
        return unicode(v)
    except Exception:
        return u''


def cfg_log(text):
    """Журнал рядом с настройками — чтобы ошибка сохранения не потерялась."""
    try:
        path = os.path.join(os.environ.get('APPDATA', ''), 'pyRevit', 'xyz_legend.log')
        with io.open(path, 'a', encoding='utf-8') as fh:
            fh.write(u'%s %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), text))
    except Exception:
        pass


def legend_cfg_save(view_id, cfg, name=None):
    """Сохранить настройки легенды в постоянное хранилище (JSON-строка).

    Возвращает (True, '') или (False, 'причина'). После записи ключ читается обратно:
    не совпало — значит, настройки не сохранились, и об этом надо сказать.
    """
    if S is None:
        return (False, u'модуль настроек xyz_settings недоступен')
    if view_id is None:
        return (False, u'нет id легенды')
    try:
        raw = dict(cfg or {})
        raw.pop('into', None)                 # вид в JSON не пишем
        saved = _json_safe(raw)
        if name:
            saved['name'] = name
        key = legend_cfg_key(view_id)
        S.set(key, saved)                     # словарь — JSON пишет сам xyz_settings
        back = S.get(key)
        if not isinstance(back, dict) or back.get('name') != saved.get('name'):
            return (False, u'ключ %s не прочитался после записи' % key)
        return (True, u'')
    except Exception as ex:
        return (False, u'%s' % ex)


def save_legend_cfgs(res, o):
    """Сохранить настройки сборки под id получившихся легенд.

    Ошибки не глотаем: они попадают в res['cfg_errors'] (видны в отчёте) и в журнал.
    """
    errs = []
    try:
        if res.get('made'):
            for m in res['made']:
                ok, err = legend_cfg_save(m.get('view_id'), o, m.get('name'))
                if not ok:
                    errs.append(u'%s: %s' % (m.get('name') or u'', err))
        else:
            ok, err = legend_cfg_save(res.get('view_id'), o, (o or {}).get('name'))
            if not ok:
                errs.append(u'%s: %s' % ((o or {}).get('name') or u'', err))
    except Exception as ex:
        errs.append(u'%s' % ex)
    res['cfg_errors'] = errs
    if errs:
        cfg_log(u'Настройки легенды не сохранены: %s' % u'; '.join(errs))
    return errs


def estimate_components(rows_data, default_views=0):
    """Сколько компонентов (граф) получится: сумма проекций по строкам.

    Если у строки галочки проекций сняты, сборка всё равно ставит проекции
    по умолчанию (opt['views']) — считаем их, иначе оценка занизилась бы.
    """
    n = 0
    for r in (rows_data or []):
        v = r.get('views') or []
        n += len(v) if v else int(default_views or 0)
    return n


def estimate_seconds(rows_data, default_views=0, legends=1):
    """Оценка времени сборки, с: ≈0,8 с на компонент + надбавка на сборку.

    Замер (06.12.2026): 49 строк / 4 проекции → 196 компонентов → 171 с.
    legends — сколько легенд собирается (в режиме «на каждый лист» — по числу листов).
    """
    comps = estimate_components(rows_data, default_views)
    n = max(1, int(legends or 1))
    return int(round(comps * SEC_PER_COMP + SEC_OVERHEAD * n))


def row_state_key(r):
    """Ключ строки легенды для сохранения настроек: категория | тип | лист.

    Группа хранит правки отдельно от исходных типоразмеров.
    """
    try:
        if len(r.get('_keys') or []) > 1:
            prefix = u'manual:' if r.get('manual') else (u'sizes:' if r.get('members') else u'name:')
            return prefix + u';'.join(sorted(r['_keys']))
        return L.row_key(r)
    except Exception:
        return u''


# что как называется в строке статуса (чтение настроек из готовой легенды)
CFG_LABELS = ((u'show_title', u'заголовок'), (u'gfx_sep', u'разделители'),
              (u'head_rule', u'черта под шапкой'), (u'pad_text', u'отступ'))
UNK_LABELS = CFG_LABELS + ((u'title_raw', u'текст заголовка'),)


def read_summary(cfg):
    """Что именно прочитано из легенды — человеческим языком, для строки статуса."""
    parts = []
    for key, label in CFG_LABELS:
        if key not in (cfg or {}):
            continue
        v = cfg[key]
        if key == u'pad_text':
            try:
                parts.append(u'%s — %s' % (label, (u'%g' % float(v)).replace(u'.', u',')))
            except Exception:
                parts.append(u'%s — %s' % (label, v))
        else:
            parts.append(u'%s — %s' % (label, u'да' if v else u'нет'))
    return u', '.join(parts) if parts else u'ничего'


def unk_text(unk):
    """Что восстановить не удалось — явной строкой, а не молча."""
    names = [label for key, label in UNK_LABELS if key in (unk or [])]
    if not names:
        return u''
    return u' Что восстановить не удалось: %s.' % u', '.join(names)


class Win(forms.WPFWindow):
    def __init__(self):
        forms.WPFWindow.__init__(self, XAML, literal_string=True)
        forms.theme(self, TITLE, u'Что видно на листах → ведомость условных обозначений в легенде')
        forms.adaptive(self, KEY, min_w=1020, min_h=620)
        fit_screen(self)
        self._closed = False
        self._deferred = []
        self.init_scroll()
        self.cfg = cfg_load()
        self.samples, self.manual_groups = {}, []
        self.colors = []
        self.rows = []          # как собрано (по типам)
        self.shown = []         # как в таблице (после объединения)
        self.info = {}
        self.created = None
        self.result = None
        self._fill = False
        self._busy = False
        self.name_auto = True
        self.t_collect = 0.0
        self.table = None
        self.scanned = None
        self.auto_notes = {}
        self.edits = {}
        # --- единая таблица: порядок строк ---
        # --- выбор колонок и автоподбор по ширине содержимого (как в Excel) ---
        self._hdrs = []       # рамки заголовков колонок (по порядку колонок)
        self._col_anchor = None   # закреплённая колонка (обычный клик по заголовку)
        self._col_sel = []        # выделенные колонки (диапазон по Shift)
        self._grip = None         # разделитель, зажатый мышью (idx, ширина до перетаскивания)
        self.saved_order = list(self.cfg.get('order') or [])
        # виды (названия видов модели): включение/выключение вида целиком
        self.views_off = set(self.cfg.get('views_off') or [])
        self.view_state = {}
        self.view_boxes = []
        # доработка существующей легенды (06.12.2026)
        self.legend_view = None      # выбранная легенда проекта (None — новая)
        self.legend_items = []       # легенды проекта, созданные этим скриптом
        self.row_ovr = {}            # сохранённые настройки строк: ключ → состояние
        # --- комбо: заполняем списки (значения выставит apply_cfg) ---
        for i, (n, v) in enumerate(L.PROJ_SETS):
            self.cbProj.Items.Add(n)
        for i, (n, v) in enumerate(L.DETAIL):
            self.cbDetail.Items.Add(n)
        # --- тип текста: список типов проекта (выбор — в apply_cfg) ---
        infos = L.text_type_info(doc)
        self.text_infos = infos
        self.text_names = [i['name'] for i in infos]
        self.new_text_type = L.default_text_type(doc, infos)
        for inf in infos:
            label = inf['name']
            if inf['size']:
                label += u' · %s мм' % (u'%g' % (round(inf['size'] * 10.0) / 10.0)).replace('.', u',')
            if inf['italic']:
                label += u' · курсив'
            if inf['box']:
                label += u' · рамка'
            if inf['leader']:
                label += u' · выноска'
            self.cbText.Items.Add(label)
        for i, m in enumerate(MODES):
            self.cbMode.Items.Add(m)
        for i, m in enumerate(SEC_MODES):
            self.cbSecMode.Items.Add(m)
        for m in LAYOUTS:
            self.cbLayout.Items.Add(m)
        for lbl, key in GROUP_ITEMS:
            self.cbGroup.Items.Add(lbl)
        for s in SCALES:
            self.cbScale.Items.Add(s)
        # листы и коллекции
        self.sheets = sheet_items()
        pre = preselected()
        self.sheet_state = {}
        self.boxes = []
        colls = []
        for sh, coll, text in self.sheets:
            self.sheet_state[L.idv(sh.Id)] = L.idv(sh.Id) in pre
            if coll not in colls:
                colls.append(coll)
        self.colls = colls
        self.cbColl.Items.Add(u'Все коллекции листов')
        for n in colls:
            self.cbColl.Items.Add(n or u'(без коллекции)')
        # --- настройки: общие плагина или сохранённые легенды ---
        for title in (u'Квадрат', u'Круг', u'Воздуховод / труба', u'Не показывать'):
            self.cbSwatch.Items.Add(title)
        for title in (u'Квадрат', u'На воздуховоде', u'Не показывать'):
            self.cbInsulation.Items.Add(title)
        self.apply_cfg(dict(self.cfg, scale=100, coll=None, text_type=self.new_text_type))
        self.init_current_sheet()
        if pre and self.cbMode.SelectedIndex == 2:
            self.cbMode.SelectedIndex = 0
        # --- легенды проекта, созданные этим скриптом ---
        self.legend_items = script_legends(doc)
        self.cbLegend.Items.Add(u'(новая легенда)')
        for v in self.legend_items:
            self.cbLegend.Items.Add(v.Name or u'')
        self.cbLegend.SelectedIndex = 0
        self.cbColl.SelectionChanged += self.guard(self.on_coll)
        self.on_coll(None, None)
        self.bAll.Click += self.guard(lambda s, e: self.set_all(True))
        self.bNone.Click += self.guard(lambda s, e: self.set_all(False))
        self.bFindClear.Click += self.guard(lambda s, e: self.on_find_clear())
        self.tbFind.TextChanged += self.guard(self.on_find)
        self.bViewsAll.Click += self.guard(lambda s, e: self.set_all_views(True))
        self.bViewsNone.Click += self.guard(lambda s, e: self.set_all_views(False))
        self.bCur.Click += self.guard(self.on_current)
        self.cbMode.SelectionChanged += self.guard(self.on_mode)
        self.cbProj.SelectionChanged += self.guard(self.on_preset)
        self.cbLegend.SelectionChanged += self.guard(self.on_legend)
        self.cbSecMode.SelectionChanged += self.guard(self.on_secmode)
        self.cbScale.SelectionChanged += self.guard(self.on_scale)
        self.bScan.Click += self.guard(self.on_scan)
        self.bApply.Click += self.guard(self.on_apply)
        self.bSave.Visibility = Visibility.Collapsed
        self.bSave.Click += self.guard(self.on_save)
        self.bClose.Click += self.guard(lambda s, e: self.Close())
        for ck in (self.ckSys, self.ckCnt):
            ck.Click += self.guard(lambda s, e: self.fill_table())
        self.cbSwatch.SelectionChanged += self.guard(self.on_row_options)
        self.cbInsulation.SelectionChanged += self.guard(self.on_row_options)
        self.cbRows.SelectionChanged += self.guard(self.on_row_options)
        # галка «поля» меняет состав колонок таблицы
        self.ckFields.Click += self.guard(lambda s, e: self.build_columns())
        self.ckShowAll.Click += self.guard(self.on_showall)
        # кнопки ↑/↓ в ячейках таблицы — одно событие на всю таблицу
        self.grid.AddHandler(Button.ClickEvent, RoutedEventHandler(self.guard(self.on_row_button)))
        # выбор колонок (Shift+клик) и автоподбор по разделителю — как в Excel
        try:
            self.grid.PreviewMouseLeftButtonDown += self.on_grid_down
            self.grid.PreviewMouseLeftButtonUp += self.on_grid_up
        except Exception:
            pass
        # масштаб окна: Ctrl+колесо — масштаб, Ctrl+0 — 100 %
        try:
            self.PreviewMouseWheel += self.on_zoom_wheel
            self.PreviewKeyDown += self.on_zoom_key
        except Exception:
            pass
        self.build_columns()
        self.Closing += self.on_closing
        self.tbName.TextChanged += self.on_name
        self.suggest_name()
        self.on_secmode(None, None)
        self.init_preview()

    def init_preview(self):
        from System.Windows.Threading import DispatcherTimer
        self.selected_key = None
        self.selection = set()
        self.anchor = None
        self.row_boxes = []
        self.image_size = (0, 0)
        self.sections = []
        self.undo_keys = set()
        self.sync_grid = False
        self.edit_key = None
        self.edit_loading = False
        self._docked = False
        self.active_boxes = []
        self.tool_checks = []
        self.Deactivated += self.restore_tools
        self.stage.SizeChanged += self.on_stage_size
        self.workspace.SizeChanged += self.on_workspace_size
        self.rowTools.SizeChanged += self.position_tools
        self.paperScroll.ScrollChanged += self.position_tools
        self.PreviewKeyDown += self.on_pick_key
        self.PreviewKeyUp += self.on_pick_key
        self.bRows.Click += self.guard(self.toggle_list)
        self.bUndoHide.Click += self.guard(self.undo_exclude)
        self.bDeselect.Click += self.guard(lambda s, e: self.clear_selection())
        self.bExclude.Click += self.guard(self.exclude)
        self.bEdit.Click += self.guard(self.toggle_edit)
        self.bActions.Click += self.guard(self.action_menu)
        self.bUp.Click += self.guard(lambda s, e: self.move_selected(-1))
        self.bDown.Click += self.guard(lambda s, e: self.move_selected(1))
        for name in VIEWCOLS:
            cb = CheckBox()
            cb.Tag = name
            cb.Margin = Thickness(0, 0, 13, 3)
            cb.Click += self.guard(self.change_projection)
            self.tool_checks.append(cb)
            self.checks.Children.Add(cb)
        for field, column in ((self.edMark, u'Марка'), (self.edName, u'Наименование'), (self.edNote, u'Примечание')):
            field.Tag = column
            field.TextChanged += self.guard(self.edit_value)
        self.grid.SelectionChanged += self.guard(self.on_grid_selection)
        self.paperHost.MouseLeftButtonDown += self.guard(self.on_paper_click)
        self.preview_cache = P.Projections(doc)
        self.preview_zoom = 1.0
        self.preview_pages = []
        self.updating_pages = False
        self.timer = DispatcherTimer()
        self.timer.Interval = System.TimeSpan.FromMilliseconds(150)
        self.timer.Tick += self.redraw
        for ck in (self.ckHead, self.ckGrid, self.ckBr, self.ckFrame, self.ckHLines,
                   self.ckVLines, self.ckGfxSep, self.ckGfxBorder, self.ckHeadRule, self.ckProjectionTitles,
                   self.ckView, self.ckTitle):
            ck.Click += self.queue_preview
        for cb in (self.cbSecMode, self.cbLayout, self.cbGroup, self.cbProj,
                   self.cbDetail, self.cbVisual, self.cbText, self.cbPage):
            cb.SelectionChanged += self.queue_preview
        for tb in (self.tbSec, self.tbScale, self.tbWDesc, self.tbWMark, self.tbWGraf,
                   self.tbPadText, self.tbTitle, self.tbMax):
            tb.TextChanged += self.queue_preview
        self.tbParam.TextChanged += self.source_changed
        self.stage.SizeChanged += self.resize_paper
        self.jump_point = None
        self.bJump.Click += self.guard(self.jump_colors)
        self.bLess.Click += self.guard(lambda s, e: self.change_zoom(0.8))
        self.bMore.Click += self.guard(lambda s, e: self.change_zoom(1.25))
        self.bFit.Click += self.guard(lambda s, e: self.change_zoom(0))
        self.queue_preview()

    def on_workspace_size(self, sender=None, event=None):
        self.rowList.Height = min(320, max(115, self.workspace.ActualHeight * 0.43))
        self.rowFilters.MaxHeight = self.rowList.Height * 0.43

    def toggle_list(self, sender, event):
        if self.rowList.Visibility == Visibility.Visible:
            self.grid.CommitEdit()
            self.grid.CommitEdit()
            self.rowList.Visibility = Visibility.Collapsed
            self.bRows.Content = u'Все строки ▾'
        else:
            self.on_workspace_size()
            self.rowList.Visibility = Visibility.Visible
            self.bRows.Content = u'Свернуть список ▴'
            self.defer(self.restore_grid_selection)

    def keys_for(self, dr):
        r = self.shown[int(dr[u'_i'])]
        return r.get('_keys') or [L.row_key(r)]

    def remember_row(self, i):
        row = self.shown[i]
        self.selected_key = self.anchor = L.row_key(row)
        self.selection = set(row.get('_keys') or [self.selected_key])

    def on_grid_selection(self, sender, event):
        if self._busy or self.sync_grid or event.OriginalSource != self.grid:
            return
        if self.rowList.Visibility != Visibility.Visible or not self.grid.SelectedItems.Count:
            return
        self.selection = set(k for it in self.grid.SelectedItems for k in self.keys_for(it.Row))
        item = event.AddedItems[0] if event.AddedItems.Count else self.grid.SelectedItem
        self.selected_key = self.anchor = self.keys_for(item.Row)[0]
        self.edit_key = None
        if self.cbPage.Visibility == Visibility.Visible:
            self.queue_preview()
        else:
            self.highlight_row()
            self.defer(self.reveal_row)

    def restore_grid_selection(self):
        if self.table is None or self.rowList.Visibility != Visibility.Visible:
            return
        grid = self.grid
        self.sync_grid = True
        try:
            grid.SelectedItems.Clear()
            target = None
            for item in grid.Items:
                keys = self.keys_for(item.Row)
                if self.selection.isdisjoint(keys):
                    continue
                grid.SelectedItems.Add(item)
                if target is None or self.selected_key in keys:
                    target = item
            if target is not None:
                scroll = grid.Template.FindName('DG_ScrollViewer', grid) if grid.Template else None
                if scroll and scroll.CanContentScroll and scroll.ExtentHeight == grid.Items.Count:
                    index = grid.Items.IndexOf(target)
                    if not scroll.VerticalOffset <= index < scroll.VerticalOffset + scroll.ViewportHeight:
                        scroll.ScrollToVerticalOffset(max(0, index - int(scroll.ViewportHeight / 2)))
                else:
                    grid.ScrollIntoView(target)
        finally:
            self.sync_grid = False

    def clear_selection(self):
        self.selection.clear()
        self.selected_key = self.anchor = self.edit_key = None
        self.editLine.Visibility = Visibility.Collapsed
        self.highlight_row()
        self.restore_grid_selection()

    def restore_tools(self, sender, event):
        self.rowTools.Opacity = 1.0
        self.rowTools.IsHitTestVisible = True

    def on_pick_key(self, sender, event):
        from System.Windows.Input import Key
        if event.Key == Key.Escape and event.IsDown and self.selection and not self.grid.IsKeyboardFocusWithin:
            self.clear_selection()
            event.Handled = True
        elif event.Key in (Key.LeftCtrl, Key.RightCtrl, Key.LeftShift, Key.RightShift):
            if event.IsDown and self.editLine.IsKeyboardFocusWithin:
                return
            # Позволяем попасть в соседние строки под панелью.
            self.rowTools.Opacity = 0.0 if event.IsDown else 1.0
            self.rowTools.IsHitTestVisible = not event.IsDown

    def on_paper_click(self, sender, event):
        from System.Windows.Input import Keyboard, ModifierKeys
        if self.paper.Source is None or not self.paper.ActualWidth:
            return
        self.grid.CommitEdit()
        self.grid.CommitEdit()
        self.paperScroll.Focus()
        pt = event.GetPosition(self.paper)
        scale = self.paper.ActualWidth / self.image_size[0]
        mods = int(Keyboard.Modifiers)
        self.select_at(pt.X / scale, pt.Y / scale,
                       bool(mods & int(ModifierKeys.Control)), bool(mods & int(ModifierKeys.Shift)))
        event.Handled = True

    def select_at(self, px, py, ctrl=False, shift=False):
        for i, (keys, x, y, width, height) in enumerate(self.row_boxes):
            if x - 24 <= px < x + width and y <= py < y + height:
                break
        else:
            if not ctrl and not shift:
                self.clear_selection()
            return
        self.selection, self.anchor, self.selected_key = L.select_rows(
            self.row_boxes, self.selection, self.anchor, i, ctrl, shift)
        self.editLine.Visibility = Visibility.Collapsed
        self.edit_key = None
        self.highlight_row()
        self.restore_grid_selection()

    def highlight_row(self):
        from System.Windows.Controls import Border
        from System.Windows.Media import SolidColorBrush, Color
        self._docked = False
        self.marks.Children.Clear()
        self.active_boxes = []
        self.tPicked.Text = u''
        if not self.selection or self.paper.Source is None:
            self.rowTools.Visibility = Visibility.Collapsed
            if self.paper.Source is not None:
                self.tPicked.Text = u'Ctrl · Shift' if self.workspace.ActualWidth < 920 else u'Ctrl — выбор · Shift — диапазон'
            return
        scale = self.paper.Width / self.image_size[0]
        for keys, x, y, width, height in self.row_boxes:
            if self.selection.isdisjoint(keys):
                continue
            left = max(0.0, x * scale - 8)
            box = Border()
            box.BorderBrush = SolidColorBrush(Color.FromRgb(0, 120, 212))
            box.BorderThickness = Thickness(5, 1, 1, 1)
            box.Background = SolidColorBrush(Color.FromArgb(32, 0, 120, 212))
            Canvas.SetLeft(box, left + 10)
            Canvas.SetTop(box, y * scale + 10)
            box.Width = (x + width) * scale - left
            box.Height = height * scale
            self.marks.Children.Add(box)
            self.active_boxes.append((keys, box))
        if not self.active_boxes:
            self.rowTools.Visibility = Visibility.Collapsed
            self.tPicked.Text = u'Выделение вне легенды'
            return
        self.update_tools()

    def selected_rows(self):
        keys = set(k for group, box in self.active_boxes for k in group)
        return [dr for dr in self.ordered_rows() if dr[u'Вкл'] and not keys.isdisjoint(self.keys_for(dr))]

    def selected_items(self):
        return [dict(self.shown[int(dr[u'_i'])], mark=unicode(dr[u'Марка']),
                     name=unicode(dr[u'Наименование'])) for dr in self.selected_rows()]

    def regroup(self, combine):
        items = self.selected_items()
        keys = [k for r in items for k in (r.get('_keys') or [L.row_key(r)])]
        if not keys:
            return
        groups = [g for g in self.manual_groups if set(g['keys']).isdisjoint(keys)]
        if combine:
            try:
                group = L.manual_group(items)
            except ValueError as ex:
                self.tRowHint.Text = unicode(ex)
                return
            groups.append(group)
            flags = [any(dr[c] for dr in self.selected_rows()) for c in VIEWCOLS]
            key = row_state_key(dict(manual=True, _keys=keys))
            self.edits[key] = dict(on=True, flags=flags)
        self.manual_groups = groups
        self.saved_order = self.order_keys()
        self.selection = set(keys)
        self.selected_key = self.anchor = keys[0]
        self.fill_table()

    def set_sample(self, mode):
        for r in self.selected_items():
            if not (r.get('rgb') or r.get('insulation')):
                continue
            key = L.row_key(r)
            if mode:
                self.samples[key] = mode
            else:
                self.samples.pop(key, None)
        self.fill_table()

    def action_menu(self, sender, event):
        items = self.selected_items()
        menu = System.Windows.Controls.ContextMenu()
        def action(label, command):
            item = System.Windows.Controls.MenuItem()
            item.Header = label
            item.Click += self.guard(lambda s,e: command())
            menu.Items.Add(item)
        if items and (all(r.get('rgb') for r in items) or all(r.get('insulation') for r in items)):
            modes = [('square', u'Квадрат')]
            if items[0].get('insulation'):
                modes.append(('duct', u'Штриховка на воздуховоде'))
            else:
                modes.append(('circle', u'Круг'))
                if all(r.get('round_id') for r in items):
                    modes.append(('round', u'Труба' if all(r.get('pipe') for r in items) else u'Круглое сечение'))
                if all(r.get('rect_id') for r in items):
                    modes.append(('rect', u'Прямоугольный воздуховод'))
            for mode, label in modes + [(None, u'Как в настройках')]:
                action(label, lambda value=mode: self.set_sample(value))
        elif not any(r.get('rgb') or r.get('insulation') for r in items):
            if len(items) > 1:
                action(u'Объединить', lambda: self.regroup(True))
            if any(r.get('manual') for r in items):
                action(u'Разъединить', lambda: self.regroup(False))
        if menu.Items.Count:
            menu.PlacementTarget = sender
            menu.Placement = System.Windows.Controls.Primitives.PlacementMode.Bottom
            menu.IsOpen = True
        return menu

    def projectable(self, rows):
        return [dr for dr in rows if self.shown[int(dr[u'_i'])].get('sample', 'model') == 'model']

    def update_tools(self):
        rows = self.selected_rows()
        if not rows:
            self.rowTools.Visibility = Visibility.Collapsed
            return
        one = len(rows) == 1
        dr = rows[0]
        self.tPicked.Text = (u'Строка № %s' % dr[u'_n'] if one else u'Выбрано строк · %d' % len(rows))
        self.tRow.Text = (u'№ %s  ·  %s' % (dr[u'_n'], dr[u'Марка'] or dr[u'Наименование']) if one
                          else u'Выбрано строк · %d' % len(rows))
        self.tRow.ToolTip = dr[u'Наименование'] if one else self.tRow.Text
        if one:
            members = self.shown[int(dr[u'_i'])].get('members', [])
            if len(members) > 1:
                self.tRow.Text += u'  ·  Типов %d' % len(members)
                self.tRow.ToolTip = u'\n'.join(members)
        self.bEdit.Visibility = Visibility.Visible if one else Visibility.Collapsed
        items = self.selected_items()
        samples = all(r.get('rgb') for r in items) or all(r.get('insulation') for r in items)
        groupable = not any(r.get('rgb') or r.get('insulation') for r in items)
        self.bActions.Visibility = (Visibility.Visible if samples or
            (groupable and (not one or items[0].get('manual'))) else Visibility.Collapsed)
        self.bActions.Content = u'Образец ▾' if samples else u'Строки ▾'
        key = self.keys_for(dr)[0] if one else None
        if key != self.edit_key or not one:
            self.editLine.Visibility = Visibility.Collapsed
            self.edit_key = None
        targets = self.projectable(rows)
        self.checks.Visibility = Visibility.Visible if targets else Visibility.Collapsed
        for cb in self.tool_checks:
            count = sum(1 for r in targets if r[cb.Tag])
            mixed = 0 < count < len(targets)
            cb.Content = cb.Tag + (u' (часть)' if mixed else u'')
            cb.IsChecked = bool(count) and not mixed
            cb.ToolTip = u'Включено у %d из %d. Изменить у всех выбранных элементов.' % (count, len(targets))
        if all(r.get('insulation') for r in items):
            names = sorted(set(layer[2] for r in items for layer in r.get('layers', [])))
            self.tRowHint.Text = (u'Штриховка материала · ' + u', '.join(names) if names else
                                  u'У материала нет чертёжной штриховки. Показан контур.')
        elif not targets:
            self.tRowHint.Text = u'Для цветовых образцов проекции не нужны.'
        elif len(targets) < len(rows):
            self.tRowHint.Text = u'Проекции изменятся только у элементов без цветовых образцов.'
        else:
            self.tRowHint.Text = u'Ctrl — добавить или убрать строку    ·    Shift — выделить диапазон'
        self.rowTools.Visibility = Visibility.Visible
        self.position_tools()

    def on_stage_size(self, sender, event):
        self.rowTools.Width = max(100, min(660, self.stage.ActualWidth - 32))
        self.toolScroll.MaxHeight = max(50, self.stage.ActualHeight * 0.48 - 14)
        self.position_tools()

    def position_tools(self, sender=None, event=None):
        from System.Windows.Controls import Grid
        tool, sc = self.rowTools, self.paperScroll
        if tool.Visibility == Visibility.Collapsed or not self.active_boxes:
            return
        h = tool.ActualHeight
        if h <= 0 or self.stage.ActualHeight <= 0:
            return
        height = self.stage.ActualHeight - 18
        spans = []
        for keys, box in self.active_boxes:
            top = Canvas.GetTop(box) - sc.VerticalOffset
            bottom = top + box.Height
            if bottom > 0 and top < height:
                spans.append((top, bottom))
        if not spans:
            tool.Visibility = Visibility.Hidden
            return
        if tool.Visibility == Visibility.Hidden:
            tool.Visibility = Visibility.Visible
        first = min(p[0] for p in spans)
        last = max(p[1] for p in spans)
        # Если группа заполняет экран, выделяем панели отдельную полосу снизу.
        if Grid.GetRow(tool) == 1 and self._docked:
            return
        if first >= h + 8:
            y = first - h - 6
        elif height - last >= h + 8:
            y = last + 6
        else:
            y = None
        target = 1 if y is None else 0
        self._docked = bool(target)
        if Grid.GetRow(tool) != target:
            Grid.SetRow(tool, target)
        # Сдвиг без повторного измерения высоты панели и без цикла SizeChanged.
        from System.Windows.Media import TranslateTransform
        offset = round(y) if y is not None else 0
        if not isinstance(tool.RenderTransform, TranslateTransform) or tool.RenderTransform.Y != offset:
            tool.RenderTransform = TranslateTransform(0, offset)

    def reveal_row(self):
        if not self.active_boxes:
            return
        box = next((b for keys, b in self.active_boxes if self.selected_key in keys), self.active_boxes[0][1])
        sc = self.paperScroll
        top, left = Canvas.GetTop(box), Canvas.GetLeft(box)
        if top < sc.VerticalOffset or top + box.Height > sc.VerticalOffset + sc.ViewportHeight:
            sc.ScrollToVerticalOffset(max(0, top + (box.Height - sc.ViewportHeight) / 2))
        if left + box.Width <= sc.HorizontalOffset or left >= sc.HorizontalOffset + sc.ViewportWidth:
            sc.ScrollToHorizontalOffset(max(0, left - 10))
        self.position_tools()

    def change_projection(self, sender, event):
        targets = self.projectable(self.selected_rows())
        col = sender.Tag
        state = bool(sender.IsChecked)
        if not state and any(not any(r[c] for c in VIEWCOLS if c != col) for r in targets):
            self.update_tools()
            self.tRowHint.Text = u'Оставьте хотя бы одну проекцию. Чтобы убрать строку, нажмите «Исключить».'
            return
        self._busy = True
        try:
            for dr in targets:
                dr[col] = state
        finally:
            self._busy = False
        self.update_tools()
        self.queue_preview()

    def toggle_edit(self, sender, event):
        rows = self.selected_rows()
        if len(rows) != 1 or self.editLine.Visibility == Visibility.Visible:
            self.editLine.Visibility = Visibility.Collapsed
            self.edit_key = None
            return
        dr = rows[0]
        self.edit_key = self.keys_for(dr)[0]
        self.edit_loading = True
        try:
            for field in (self.edMark, self.edName, self.edNote):
                field.Text = unicode(dr[field.Tag])
        finally:
            self.edit_loading = False
        self.editLine.Visibility = Visibility.Visible
        self.edName.Focus()

    def edit_value(self, sender, event):
        if not self.edit_key or self.edit_loading or self._busy:
            return
        for dr in self.selected_rows():
            if self.edit_key in self.keys_for(dr):
                dr[sender.Tag] = sender.Text
                break

    def exclude(self, sender, event):
        rows = self.selected_rows()
        if not rows:
            return
        self.undo_keys = set(k for dr in rows for k in self.keys_for(dr))
        self._busy = True
        try:
            for dr in rows:
                dr[u'Вкл'] = False
        finally:
            self._busy = False
        self.clear_selection()
        self.bUndoHide.Content = u'Вернуть (%d)' % len(rows)
        self.bUndoHide.Visibility = Visibility.Visible
        self.finish_row_changes()

    def undo_exclude(self, sender, event):
        if not self.undo_keys or self.table is None:
            return
        self._busy = True
        try:
            for dr in self.table.Rows:
                if not self.undo_keys.isdisjoint(self.keys_for(dr)):
                    dr[u'Вкл'] = True
        finally:
            self._busy = False
        self.selection = self.undo_keys
        self.undo_keys = set()
        self.selected_key = self.anchor = next(iter(self.selection))
        self.bUndoHide.Visibility = Visibility.Collapsed
        self.finish_row_changes()

    def finish_row_changes(self):
        self.renumber()
        enabled = set(dr[u'Категория'] for dr in self.table.Rows if dr[u'Вкл'])
        for cb in self.wpCats.Children:
            cb.IsChecked = cb.Tag in enabled
        self.defer(self.restore_grid_selection)
        self.queue_preview()

    def move_selected(self, direction):
        rows = self.ordered_rows()
        by_key = dict((key, dr) for dr in rows for key in self.keys_for(dr))
        self._busy = True
        try:
            for section in self.sections:
                groups = []
                for keys in section:
                    unique = dict((int(by_key[k][u'_ord']), by_key[k]) for k in keys if k in by_key)
                    groups.append([unique[pos] for pos in sorted(unique)])
                slots = sorted(int(dr[u'_ord']) for group in groups for dr in group)
                moved = L.move_groups(groups, [not self.selection.isdisjoint(keys) for keys in section], direction)
                for pos, dr in zip(slots, (dr for group in moved for dr in group)):
                    dr[u'_ord'] = pos
        finally:
            self._busy = False
        self.saved_order = self.order_keys()
        self.finish_row_changes()

    def jump_colors(self, s, e):
        if self.cbSwatch.SelectedIndex == len(SWATCHES):
            self.cbSwatch.SelectedIndex = 2
            self.redraw()
        if self.jump_point is None and self.colors:
            self.status(u'Проверьте исключённые строки «Цвета систем», виды и ограничение числа строк.', True)
            return
        if self.jump_point is None or self.paper.Source is None:
            return
        scale = self.paper.Width / self.image_size[0]
        target = max(0, self.jump_point.Y * scale - 12)
        sc = self.paperScroll
        if abs(sc.VerticalOffset - min(target, sc.ScrollableHeight)) < 2 and sc.VerticalOffset > 0:
            sc.ScrollToHome()
        else:
            sc.ScrollToVerticalOffset(target)
            sc.ScrollToHorizontalOffset(max(0, self.jump_point.X * scale - sc.ViewportWidth / 3))

    def change_zoom(self, factor):
        self.preview_zoom = max(0.25, min(8.0, self.preview_zoom * factor)) if factor else 1.0
        self.resize_paper()

    def resize_paper(self, sender=None, event=None):
        if event is not None and not event.WidthChanged:
            return
        iw, ih = self.image_size
        if self.paper.Source is not None and iw > 0:
            width = max(100.0, self.stage.ActualWidth - 40) * self.preview_zoom
            self.paper.Width = width
            self.paper.Height = width * ih / iw
            self.highlight_row()
            if self.selected_key:
                self.defer(self.reveal_row)
            self.bFit.Content = u'По ширине' if self.preview_zoom == 1 else u'%d %%' % round(self.preview_zoom * 100)

    def source_key(self):
        mode = self.cbMode.SelectedIndex
        sheets = [sh for sh, coll, text in self.coll_sheets()] if mode == 2 else self.picked_sheets()
        return (mode, self.tbParam.Text.strip(), tuple(L.idv(sh.Id) for sh in sheets))

    def source_changed(self, sender=None, event=None):
        if self.scanned is not None and self.source_key() != self.scanned:
            self.reset_scan()
            self.status(u'Состав листов или параметр изменился. Сканируйте листы заново.')

    def reset_scan(self):
        self.clear_selection()
        self.undo_keys.clear()
        self.bUndoHide.Visibility = Visibility.Collapsed
        self.scanned = None
        self.timer.Stop()
        if self.table is not None:
            self.saved_order = self.order_keys()
        self.edits = {}
        self.table = None
        self.rows, self.shown, self.colors = [], [], []
        self.grid.ItemsSource = None
        self.wpCats.Children.Clear()
        self.wpViews.Children.Clear()
        self.view_boxes = []
        self.preview_pages = []
        self.cbPage.Items.Clear()
        self.cbPage.Visibility = Visibility.Collapsed
        self.empty_paper(u'Выберите листы и нажмите «Сканировать листы»')

    def empty_paper(self, message):
        self.bJump.Visibility = Visibility.Collapsed
        self.sections = []
        self.paper.Source = None
        self.row_boxes = []
        self.highlight_row()
        self.tEmpty.Text = message
        self.tPaper.Text = u''
        self.bApply.IsEnabled = False

    def queue_preview(self, sender=None, event=None):
        if self._closed or self._busy or self.updating_pages:
            return
        if sender == self.cbPage:
            self.clear_selection()
        for ck in (self.ckFrame, self.ckHLines, self.ckVLines):
            ck.IsEnabled = bool(self.ckGrid.IsChecked)
        self.ckHeadRule.IsEnabled = bool(self.ckHead.IsChecked)
        self.ckProjectionTitles.IsEnabled = bool(self.ckHead.IsChecked)
        self.tbTitle.IsEnabled = bool(self.ckTitle.IsChecked)
        self.cbLayout.IsEnabled = self.sec_mode() != u'flat'
        self.timer.Stop()
        self.bApply.IsEnabled = False
        if self.table is not None and self.scanned is not None:
            self.timer.Start()

    def redraw(self, sender=None, event=None):
        self.timer.Stop()
        try:
            if self.table is None or self.scanned is None:
                return
            rows = self.picked_rows(commit=False)
            options = self.options()
            pages = {}
            order = []
            for row in rows:
                key = row['sheet'] if options['mode'] == 1 else u''
                if key not in pages:
                    order.append(key)
                    pages[key] = []
                pages[key].append(row)
            self.updating_pages = True
            try:
                if order != self.preview_pages:
                    old = self.cbPage.SelectedIndex
                    key = self.preview_pages[old] if old >= 0 else None
                    self.cbPage.Items.Clear()
                    self.preview_pages = order
                    for num in order:
                        self.cbPage.Items.Add(u'Лист ' + num)
                    if order:
                        self.cbPage.SelectedIndex = order.index(key) if key in order else 0
                if self.selected_key and len(order) > 1:
                    for index, key in enumerate(order):
                        if any(self.selected_key in r['_keys'] for r in pages[key]):
                            self.cbPage.SelectedIndex = index
                            break
                self.cbPage.Visibility = Visibility.Visible if len(order) > 1 else Visibility.Collapsed
            finally:
                self.updating_pages = False
            if not rows:
                self.empty_paper(u'Нет выбранных строк. Проверьте категории и виды в списке «Все строки».')
                return
            data = pages[order[max(0, self.cbPage.SelectedIndex)]]
            sheet = P.Sheet(self.preview_cache, options, self.text_style())
            plan = L.plan_sections(data, options)
            options['plan'] = plan
            image = L.layout(data, options, options['scale'], preview=sheet)
            self.image_size = (image.Width, image.Height)
            self.paper.Source = image
            self.row_boxes = sheet.row_boxes
            self.sections = [[r['_keys'] for r in group] for _, group in plan]
            self.resize_paper()
            self.tEmpty.Text = u''
            self.jump_point = sheet.anchors[0] if sheet.anchors else None
            self.bJump.Visibility = Visibility.Visible if self.colors else Visibility.Collapsed
            self.bJump.Content = (u'К цветам' if sheet.anchors else
                                  (u'Цвета не попали в легенду' if options['colors'] else u'Добавить цвета систем'))
            self.tPaper.Text = u'Строк %d   ·   1:%d   ·   %s' % (
                sum(len(group) for _, group in plan), options['scale'], self.cbVisual.SelectedItem.Content)
            if sheet.fallback:
                self.tPaper.Text += u'   ·   В каркасе: %d' % sheet.fallback
            self.tPaper.ToolTip = (u'Для части проекций нет доступных граней или не удалось рассчитать видимость. '
                                   u'Стиль готовой легенды задаёт Revit.' if sheet.fallback else None)
            if sheet.missing:
                self.tPaper.Text += u'   ·   Без контура %d' % sheet.missing
            if sheet.partial:
                self.tPaper.Text += u'   ·   Упрощено %d' % sheet.partial
            ncolors = sum(1 for r in data if r.get('rgb'))
            if options['colors']:
                self.tPaper.Text += u'   ·   Цвета систем %d' % ncolors
            self.bApply.IsEnabled = True
        except Exception as ex:
            self.empty_paper(u'Не удалось построить предпросмотр. %s' % ex)
            import traceback
            cfg_log(traceback.format_exc())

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
        """Отмеченные листы коллекции — поиск по номеру их не отменяет.

        Состояние галочек живёт в self.sheet_state, поэтому скрытый строкой поиска
        лист остаётся отмеченным и попадает в сборку.
        """
        out = []
        for sh, coll, text in self.coll_sheets():
            if self.sheet_state.get(L.idv(sh.Id)):
                out.append(sh)
        return out

    def coll_sheets(self):
        """Листы текущей коллекции (поиск по номеру на состав не влияет)."""
        i = self.cbColl.SelectedIndex
        want = None if i <= 0 else self.colls[i - 1]
        if want is None:
            return list(self.sheets)
        return [(sh, coll, text) for sh, coll, text in self.sheets if coll == want]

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

    # место, которое верхний блок настроек обязан оставить нижнему блоку
    # «Строки легенды», кнопкам и строке статуса
    RESERVE = 280.0

    def init_scroll(self):
        """Верхний блок настроек не должен выпирать: при нехватке места
        он скроллится сам, нижний блок со строками легенды не сжимается."""
        try:
            self.scTop.MaxHeight = 520.0
            self.Loaded += self.on_loaded
            self.root.SizeChanged += self.on_resize
        except Exception:
            pass

    def on_loaded(self, s, e):
        """Окно показали — пересчитать высоту блока под реальный размер."""
        self.on_resize(s, e)
        self.scroll_to_sheet()

    def on_resize(self, s, e):
        """Пересчитать высоту блока настроек под текущий размер окна."""
        try:
            h = self.root.ActualHeight
            if h > 0:
                self.scTop.MaxHeight = max(220.0, h - self.RESERVE)
        except Exception:
            pass

    def on_sheet(self, cb):
        self.remember_sheet(cb)
        self.count_sheets()

    def remember_sheet(self, cb):
        """Запомнить галочку листа — список пересобирается при смене коллекции."""
        for c, sh in self.boxes:
            if c is cb:
                self.sheet_state[L.idv(sh.Id)] = bool(cb.IsChecked)
                return

    def count_sheets(self):
        self.source_changed()
        self.tSheets.Text = u'отмечено: %d' % len(self.picked_sheets())
        self.suggest_name()

    def on_coll(self, s, e):
        """Сменили коллекцию — пересобрать список листов (без пустых строк)."""
        self.build_sheet_list()
        self.count_sheets()

    def build_sheet_list(self):
        """Список листов: выбранная коллекция + поиск по номеру/наименованию.

        Список пересобирается целиком (скрытых листов в нём не остаётся — нет
        пустых строк), но галочки при этом не теряются: состояние хранится в
        self.sheet_state по id листа, а не в самих CheckBox. Поэтому поиск
        прячет строки, но не снимает отметки и не меняет счётчик «отмечено».
        """
        q = self.find_text()
        self.lbSheets.Items.Clear()
        self.boxes = []
        for sh, coll, text in self.coll_sheets():
            if not self.sheet_match(sh, q):
                continue
            cb = CheckBox()
            cb.Content = text
            cb.ToolTip = (coll + u' · ' if coll else u'') + text
            cb.IsChecked = bool(self.sheet_state.get(L.idv(sh.Id)))
            cb.Margin = Thickness(0, 2, 0, 2)
            cb.HorizontalAlignment = HorizontalAlignment.Stretch
            cb.Tag = coll
            cb.Click += self.guard(lambda s, e, c=cb: self.on_sheet(c))
            self.boxes.append((cb, sh))
            self.lbSheets.Items.Add(cb)

    def set_all(self, state):
        for cb, sh in self.boxes:
            cb.IsChecked = state
            self.sheet_state[L.idv(sh.Id)] = bool(state)
        self.count_sheets()

    def find_text(self):
        """Строка поиска листа — в нижнем регистре, без пробелов по краям."""
        return (self.tbFind.Text or u'').strip().lower()

    def sheet_match(self, sh, q):
        """Совпадение листа с поиском — по номеру и по наименованию (подстрока)."""
        if not q:
            return True
        try:
            num = (sh.SheetNumber or u'').strip().lower()
            nm = (sh.Name or u'').strip().lower()
        except Exception:
            return False
        return (q in num) or (q in nm)

    def on_find(self, s, e):
        """Поиск по листу: пересобрать список; галочки и счётчик не трогаем."""
        self.build_sheet_list()
        self.count_sheets()

    def on_find_clear(self):
        """Очистить строку поиска."""
        self.tbFind.Text = u''
        self.build_sheet_list()
        self.count_sheets()

    def restore_sheets(self, keys):
        """Восстановить точный набор листов, включая одноимённые в разных коллекциях."""
        want = set(keys or [])
        ids = set()
        i = self.cbColl.SelectedIndex
        for sh, coll, text in self.sheets:
            if sheet_matches(sh, want, i <= 0 or coll == self.colls[i - 1]):
                ids.add(L.idv(sh.Id))
        self.show_sheets(ids)

    def show_sheets(self, ids):
        for key in self.sheet_state:
            self.sheet_state[key] = (key in ids)
        if ids:
            self.tbFind.Text = u''
            self.reveal_collection(ids)
        self.build_sheet_list()
        self.count_sheets()
        if ids:
            self.defer(self.scroll_to_sheet)


    # ------------------------------------------------- настройки и доработка легенды
    def apply_cfg(self, c, restore_sheets=False):
        """Разложить настройки (словарь) по элементам окна.

        Один и тот же разбор и для общих настроек плагина, и для настроек
        конкретной легенды (доработка) — отсюда один источник правды.
        """
        c = c or {}
        # --- поля и флажки ---
        self.tbParam.Text = c.get('param', u'ADSK_Наименование')
        self.tbScale.Text = unicode(c.get('scale', 100))
        # заголовок над таблицей по умолчанию выключен — поле показываем вместе с флажком
        self.ckTitle.IsChecked = bool(c.get('show_title', False))
        self.tbTitle.Text = c.get('title_raw') or ((c.get('title') or u'') if bool(c.get('show_title')) else u'')
        self.tbWDesc.Text = unicode(c.get('w_desc', 90))
        self.tbWMark.Text = unicode(c.get('w_mark', 30))
        self.tbWGraf.Text = unicode(c.get('w_graf', 30))
        self.ckView.IsChecked = c.get('view_name_mode', L.VIEW_NAME_MODE) != u'none'
        self.tbPadText.Text = unicode(c.get('pad_text', 0))
        self.ckGfxBorder.IsChecked = bool(c.get('gfx_border', False))
        self.ckGfxSep.IsChecked = bool(c.get('gfx_sep', False))
        self.ckHeadRule.IsChecked = bool(c.get('head_rule', False))
        self.ckProjectionTitles.IsChecked = bool(c.get('projection_titles', False))
        self.ckShowAll.IsChecked = bool(c.get('show_all', False))
        kind = c.get('swatch')
        insulation = c.get('insulation', 'square')
        self.cbInsulation.SelectedIndex = INSULATION.index(insulation) if insulation in INSULATION else 0
        self.manual_groups = list(c.get('manual_groups') or [])
        self.samples = dict(c.get('samples') or {})
        self.cbSwatch.SelectedIndex = ((SWATCHES.index(kind) if kind in SWATCHES else 0)
                                       if c.get('colors', True) else len(SWATCHES))
        self.ckSys.IsChecked = bool(c.get('sys', True))
        self.ckCnt.IsChecked = bool(c.get('cnt', False))
        self.cbRows.SelectedIndex = ROW_GROUPS.index(row_grouping(c))
        self.ckGrid.IsChecked = bool(c.get('grid', False))
        self.ckHead.IsChecked = bool(c.get('head', True))
        self.ckFields.IsChecked = bool(c.get('fields', True))
        self.ckBr.IsChecked = bool(c.get('brackets', c.get('br', True)))
        # границы таблицы (05.12.2026): по умолчанию всё включено — как рисовалось раньше
        self.ckFrame.IsChecked = bool(c.get('frame_outer', True))
        self.ckHLines.IsChecked = bool(c.get('lines_h', True))
        self.ckVLines.IsChecked = bool(c.get('lines_v', True))
        self.ckOpen.IsChecked = bool(c.get('open', True))
        self.tbSec.Text = c.get('secwords') or u'Х3;Х4;Х5;Т8;фреон;кондицион;VRF'
        self.tbMax.Text = unicode(c.get('maxrows', 0) or 0)
        # --- комбо ---
        pi = int(c.get('proj', 3) or 0)
        if pi < 0 or pi >= len(L.PROJ_SETS):
            pi = 3
        self.cbProj.SelectedIndex = pi
        di = 0
        for i, (n, v) in enumerate(L.DETAIL):
            if v == (c.get('detail') or 'Fine'):
                di = i
        self.cbDetail.SelectedIndex = di
        self.cbVisual.SelectedIndex = 1 if c.get('display_style') == 'Wireframe' else 0
        self.select_text_type(c.get('text_type'))
        self.mode = int(c.get('mode', 0) or 0)
        if self.mode >= len(MODES):
            self.mode = 0
        self.cbMode.SelectedIndex = self.mode
        want = c.get('section_mode') or (u'keywords' if c.get('sec') is not False else u'flat')
        mi = 0
        for i, k in enumerate(SEC_MODE_KEYS):
            if k == want:
                mi = i
        self.cbSecMode.SelectedIndex = mi
        want = c.get('layout') or u'stack'
        li = 0
        for i, k in enumerate(LAYOUT_KEYS):
            if k == want:
                li = i
        self.cbLayout.SelectedIndex = li
        gi = 0
        want = c.get('group_by') or u'family'
        for i, (lbl, key) in enumerate(GROUP_ITEMS):
            if key == want:
                gi = i
        self.cbGroup.SelectedIndex = gi
        sv = unicode(c.get('scale', 100))
        self.cbScale.SelectedIndex = SCALES.index(sv) if sv in SCALES else SCALES.index(u'Другой')
        # --- коллекция листов ---
        want = c.get('coll')
        self.cbColl.SelectedIndex = (self.colls.index(want) + 1) if want in self.colls else 0
        # --- масштаб окна (Ctrl+колесо, Ctrl+0) ---
        try:
            self._zoom = max(ZOOM_MIN, min(ZOOM_MAX, float(c.get('zoom', 1.0))))
        except Exception:
            self._zoom = 1.0
        self.apply_zoom()
        # --- порядок строк и выключенные виды ---
        self.saved_order = list(c.get('order') or [])
        self.views_off = set(c.get('views_off') or [])
        self.view_state = {}
        # --- отмеченные листы ---
        if restore_sheets:
            self.restore_sheets(c.get('sheets') or [])

    def legend_title(self):
        """Заголовок над таблицей: пусто, если флажок снят или поле пустое."""
        if not bool(self.ckTitle.IsChecked):
            return u''
        return (self.tbTitle.Text or u'').strip()

    def row_state(self):
        """Состояние строк таблицы — сохраняется вместе с легендой."""
        out = []
        if self.table is None:
            return out
        for dr in self.ordered_rows():
            try:
                r = self.shown[int(dr[u'_i'])]
            except Exception:
                continue
            out.append(dict(key=row_state_key(r),
                            on=bool(dr[u'Вкл']), note=self.custom_note(dr),
                            name=unicode(dr[u'Наименование']),
                            mark=unicode(dr[u'Марка']),
                            flags=[bool(dr[c]) for c in VIEWCOLS]))
        return out

    def on_legend(self, s, e):
        """Выбрана легенда проекта — подставить её настройки и наполнить таблицу.

        Приоритет источников настроек: сохранённые в хранилище → прочитанные из самой
        легенды → текущие настройки окна. Строки таблицы берём с листов, на которых
        эта легенда размещена.
        """
        self.reset_scan()
        self.row_ovr, self.edits = {}, {}
        self.manual_groups, self.samples = [], {}
        i = self.cbLegend.SelectedIndex
        self.cbMode.IsEnabled = i <= 0
        self.bSave.Visibility = Visibility.Visible if i > 0 else Visibility.Collapsed
        if i <= 0:
            self.legend_view = None
            self.select_text_type(self.new_text_type)
            self.bApply.Content = u'Создать легенду'
            self.name_auto = True
            self.suggest_name()
            self.status(u'Новая легенда: будет создана новая легенда.')
            return
        try:
            v = self.legend_items[i - 1]
        except Exception:
            self.legend_view = None
            return
        self.legend_view = v
        self.bApply.Content = u'Доработать легенду'
        self.name_auto = False
        self.tbName.Text = v.Name or u''
        nm = v.Name or u''
        c = legend_cfg_load(v.Id)
        from_legend = not c          # настроек в хранилище нет — читаем из самой легенды
        self.row_ovr = {}
        if c:
            for r in (c.get('rows') or []):
                self.row_ovr[r.get('key')] = r
            self.apply_cfg(c, restore_sheets=True)
            cfg, unk = {}, []
            src = u'настройки подставлены из хранилища'
        else:
            try:
                read = L.read_legend_settings(doc, v)
            except Exception as ex:
                read = dict(c={}, unknown=[u'show_title', u'title_raw', u'gfx_sep',
                                          u'head_rule', u'pad_text'])
                cfg_log(u'Не удалось прочитать настройки легенды «%s»: %s' % (nm, ex))
            cfg = read.get('c') or {}
            unk = list(read.get('unknown') or [])
            # ставим только то, что прочитано; остальное окно не трогаем
            self.select_text_type(cfg.get('text_type'))
            if cfg.get('scale'):
                sv = unicode(cfg['scale'])
                self.tbScale.Text = sv
                self.cbScale.SelectedIndex = SCALES.index(sv) if sv in SCALES else SCALES.index(u'Другой')
            if 'show_title' in cfg:
                self.ckTitle.IsChecked = bool(cfg['show_title'])
            if 'title_raw' in cfg:
                self.tbTitle.Text = cfg['title_raw'] or u''
            if 'projection_titles' in cfg:
                self.ckProjectionTitles.IsChecked = bool(cfg['projection_titles'])
            if 'display_style' in cfg:
                self.cbVisual.SelectedIndex = 1 if cfg['display_style'] == 'Wireframe' else 0
            if 'gfx_sep' in cfg:
                self.ckGfxSep.IsChecked = bool(cfg['gfx_sep'])
            if 'head_rule' in cfg:
                self.ckHeadRule.IsChecked = bool(cfg['head_rule'])
            if 'pad_text' in cfg:
                self.tbPadText.Text = unicode(cfg['pad_text'])
            src = u'настройки прочитаны из самой легенды (%s)' % read_summary(cfg)
            # прочитанное — сразу в хранилище: в следующий раз настройки придут оттуда
            try:
                o = self.options()
                o.update(cfg)
                legend_cfg_save(v.Id, o, nm)
            except Exception as ex:
                cfg_log(u'Не удалось записать настройки легенды «%s» в хранилище: %s' % (nm, ex))
        self.cbMode.SelectedIndex = 0
        self.queue_preview()
        # листы, на которых размещена легенда: по ним наполняется таблица
        # при чтении из легенды берём именно её листы, а не то, что отмечено в окне
        sheets = [] if from_legend else self.picked_sheets()
        if not sheets:
            found = L.legend_sheets(doc, v)
            ids = set(L.idv(sh.Id) for sh in found)
            self.show_sheets(ids)
            sheets = self.picked_sheets()
            if found and not sheets:
                self.status(u'Доработка легенды «%s»: %s. Легенда стоит на листе, которого нет в '
                            u'списке листов окна — строки показать не откуда.%s'
                            % (nm, src, unk_text(unk)), True)
                return
        if not sheets:
            self.status(u'Доработка легенды «%s»: %s. Легенда не размещена на листе — '
                        u'строки показать не откуда.%s' % (nm, src, unk_text(unk)), True)
            return
        self.on_scan(None, None)
        nums = u', '.join([((sh.SheetNumber or u'').strip() or u'?') for sh in sheets])
        self.status(u'Доработка легенды «%s»: %s; лист: %s; строк: %d.%s'
                    % (nm, src, nums, len(self.shown or []), unk_text(unk)), bool(unk))

    def on_save(self, s, e):
        """Запомнить настройки выбранной легенды — без пересборки.

        Настройки существующих легенд должны лежать в постоянном хранилище:
        иначе при следующем открытии окна их приходится заново читать из
        содержимого легенды, а часть настроек оттуда не читается.
        """
        v = self.legend_view
        if v is None:
            self.status(u'Выбери легенду в списке «Доработка легенды» — сохранять нечего.', True)
            return
        o = self.options()
        o['rows'] = self.row_state()
        ok, err = legend_cfg_save(v.Id, o, v.Name or u'')
        if ok:
            self.status(u'Настройки легенды «%s» сохранены в хранилище.' % (v.Name or u''))
        else:
            cfg_log(u'Настройки легенды не сохранены: %s: %s' % (v.Name or u'', err))
            self.status(u'Настройки не сохранены: %s' % err, True)

    def pump_ui(self):
        """Показать текст статуса ДО долгой сборки.

        Revit API работает в потоке окна: во время сборки статус обновить нельзя.
        Поэтому честный текст ставим заранее и прогоняем очередь WPF — так он виден
        инженеру сразу, а окно «отвисает» уже с понятным обещанием по времени.
        """
        try:
            self.UpdateLayout()
        except Exception:
            pass
        try:
            import System.Windows.Threading as W
            self.Dispatcher.Invoke(W.DispatcherPriority.Background, System.Action(lambda: None))
        except Exception:
            pass

    def on_mode(self, s, e):
        if self.cbMode.SelectedIndex == 2:
            self.set_all(True)
        self.source_changed()
        self.status(u'Режим: %s. Отметь листы и нажми «Сканировать листы».' % MODES[max(0, self.cbMode.SelectedIndex)])

    def init_current_sheet(self):
        ids = current_sheet_ids()
        self.current = [item for item in self.sheets if L.idv(item[0].Id) in ids]
        label = u'Текущий лист'
        if not self.current:
            opened = open_sheet_ids()
            self.current = [item for item in self.sheets if L.idv(item[0].Id) in opened]
            label = u'Открытые листы'
        if not self.current:
            self.tCur.Text = u'Текущий вид не на листе'
            self.bCur.IsEnabled = False
            return
        if len(self.current) == 1:
            sh, coll, text = self.current[0]
            if not ids:
                label = u'Открытый лист'
            self.tCur.Text = label + u' · ' + text
            self.bCur.ToolTip = u'Выбрать только этот лист\n' + (coll + u' · ' if coll else u'') + text
        else:
            self.tCur.Text = (u'Листы текущего вида' if ids else label) + u' (%d)  ▾' % len(self.current)
            self.bCur.ToolTip = u'Выбрать один лист из списка'

    def reveal_collection(self, ids):
        collections = set(coll for sh, coll, text in self.sheets if L.idv(sh.Id) in ids)
        self.cbColl.SelectedIndex = (self.colls.index(next(iter(collections))) + 1
                                     if len(collections) == 1 else 0)

    def scroll_to_sheet(self):
        for cb, sh in self.boxes:
            if cb.IsChecked:
                self.lbSheets.SelectedItem = cb
                self.lbSheets.ScrollIntoView(cb)
                break

    def choose_sheet(self, sh):
        if self.cbMode.SelectedIndex == 2:
            self.cbMode.SelectedIndex = 0
        self.show_sheets({L.idv(sh.Id)})
        self.status(u'Выбран лист %s — %s' % (sh.SheetNumber, sh.Name))

    def on_current(self, s, e):
        if not self.current:
            return
        if len(self.current) == 1:
            self.choose_sheet(self.current[0][0])
            return
        menu = System.Windows.Controls.ContextMenu()
        for sh, coll, text in self.current:
            item = System.Windows.Controls.MenuItem()
            item.Header = (coll or u'(без коллекции)') + u' · ' + text
            item.Click += self.guard(lambda sender, event, sheet=sh: self.choose_sheet(sheet))
            menu.Items.Add(item)
        menu.PlacementTarget = self.bCur
        menu.Placement = System.Windows.Controls.Primitives.PlacementMode.Bottom
        menu.IsOpen = True

    # ------------------------------------------------------------- режимы
    def sec_mode(self):
        i = self.cbSecMode.SelectedIndex
        if i < 0 or i >= len(SEC_MODE_KEYS):
            return u'flat'
        return SEC_MODE_KEYS[i]

    def group_by(self):
        i = self.cbGroup.SelectedIndex
        if i < 0 or i >= len(GROUP_ITEMS):
            return u'family'
        return GROUP_ITEMS[i][1]

    def layout(self):
        i = self.cbLayout.SelectedIndex
        if i < 0 or i >= len(LAYOUT_KEYS):
            return u'stack'
        return LAYOUT_KEYS[i]

    def select_text_type(self, name):
        if name not in self.text_names:
            name = self.new_text_type
        self.cbText.SelectedIndex = self.text_names.index(name) if name in self.text_names else -1

    def text_type_name(self):
        i = self.cbText.SelectedIndex
        if i < 0 or i >= len(self.text_names):
            return u''
        return self.text_names[i]

    def num(self, tb, default):
        try:
            v = float((tb.Text or u'').replace(u',', u'.').strip())
            return v if 0 <= v <= 10000 else float(default)
        except Exception:
            return float(default)

    def on_secmode(self, s, e):
        m = self.sec_mode()
        self.cbGroup.IsEnabled = (m == u'schedule')
        self.tbSec.IsEnabled = (m == u'keywords')

    def on_scale(self, s, e):
        v = self.cbScale.SelectedItem
        if v is not None and unicode(v) != u'Другой':
            self.tbScale.Text = unicode(v)

    def options(self):
        try:
            scale = int(float((self.tbScale.Text or u'100').replace(u',', u'.')))
        except Exception:
            scale = 100
        scale = max(1, min(5000, scale))
        i = self.cbColl.SelectedIndex
        words = [w.strip() for w in (self.tbSec.Text or u'').replace(u',', u';').split(u';') if w.strip()]
        return dict(param=(self.tbParam.Text or u'').strip(), scale=scale,
                    views=list(L.PROJ_SETS[max(0, self.cbProj.SelectedIndex)][1]),
                    section_mode=self.sec_mode(), words=words, group_by=self.group_by(),
                    layout=self.layout(),
                    brackets=bool(self.ckBr.IsChecked),
                    detail=L.DETAIL[max(0, self.cbDetail.SelectedIndex)][1],
                    display_style='Wireframe' if self.cbVisual.SelectedIndex == 1 else 'HLR',
                    text_type=self.text_type_name(), title=self.legend_title(),
                    show_title=bool(self.ckTitle.IsChecked),
                    title_raw=(self.tbTitle.Text or u'').strip(),
                    colors=self.cbSwatch.SelectedIndex < len(SWATCHES),
                    insulation=INSULATION[max(0,self.cbInsulation.SelectedIndex)],
                    manual_groups=self.manual_groups, samples=self.samples,
                    swatch=SWATCHES[self.cbSwatch.SelectedIndex] if 0 <= self.cbSwatch.SelectedIndex < len(SWATCHES) else 'square',
                    row_grouping=ROW_GROUPS[max(0, self.cbRows.SelectedIndex)],
                    group_sizes=self.cbRows.SelectedIndex in (0, 1), merge=self.cbRows.SelectedIndex == 2,
                    sys=bool(self.ckSys.IsChecked), cnt=bool(self.ckCnt.IsChecked),
                    grid=bool(self.ckGrid.IsChecked), head=bool(self.ckHead.IsChecked), open=bool(self.ckOpen.IsChecked),
                    coll=(self.colls[i - 1] if i > 0 else None),
                    w_desc=self.num(self.tbWDesc, 90), w_mark=self.num(self.tbWMark, 30),
                    w_graf=self.num(self.tbWGraf, 30),
                    gfx_border=bool(self.ckGfxBorder.IsChecked),
                    view_name_mode=u'column' if self.ckView.IsChecked else u'none',
                    maxrows=self.max_rows(),
                    mode=max(0, min(len(MODES) - 1, self.cbMode.SelectedIndex)),
                    # эти ключи нужны для Shift+щелчка (сборка без окна) и для сохранения настроек
                    proj=max(0, self.cbProj.SelectedIndex), secwords=(self.tbSec.Text or u'').strip(),
                    fields=bool(self.ckFields.IsChecked), sheets=self.sheet_keys(),
                    order=self.order_keys(), show_all=bool(self.ckShowAll.IsChecked),
                    # границы таблицы: внешняя рамка, горизонтали, вертикали (05.12.2026)
                    frame_outer=bool(self.ckFrame.IsChecked),
                    lines_h=bool(self.ckHLines.IsChecked),
                    lines_v=bool(self.ckVLines.IsChecked),
                    # новое оформление (06.12.2026): разделители, отчёркивание, отступ текста
                    projection_titles=bool(self.ckProjectionTitles.IsChecked),
                    gfx_sep=bool(self.ckGfxSep.IsChecked),
                    head_rule=bool(self.ckHeadRule.IsChecked),
                    pad_text=self.num(self.tbPadText, 0),
                    zoom=float(self._zoom),
                    views_off=[nm for nm in self.all_view_names() if not self.view_on(nm)],
                    user_order=True)

    def sheet_keys(self):
        """Номер и название могут совпадать у листов разных коллекций."""
        out = []
        for sh in self.picked_sheets():
            try:
                out.append(sheet_key(sh))
            except Exception:
                pass
        return out

    def max_rows(self):
        try:
            return max(0, int(float((self.tbMax.Text or u'0').replace(u',', u'.'))))
        except Exception:
            return 0

    def on_closing(self, s, e):
        self._closed = True
        self._busy = True
        self.timer.Stop()
        for op in self._deferred:
            try:
                op.Abort()
            except Exception:
                pass
        self._deferred = []
        self.timer.Tick -= self.redraw
        self.stage.SizeChanged -= self.resize_paper
        self.stage.SizeChanged -= self.on_stage_size
        self.workspace.SizeChanged -= self.on_workspace_size
        self.rowTools.SizeChanged -= self.position_tools
        self.paperScroll.ScrollChanged -= self.position_tools
        self.active_boxes = []
        self.rowTools.Visibility = Visibility.Collapsed
        self.paper.Source = None
        cfg_save(self.options())

    # ---------------------------------------------------------------- таблица
    def build_columns(self):
        """Колонки единой таблицы (AutoGenerateColumns=False): текст, галочки, графика, кнопки порядка.

        Ширины — фиксированные. Текстовые ячейки обрезаются по краю колонки:
        значение не выходит за границу и не наезжает на соседнюю колонку.
        """
        self.colerr = None
        try:
            xr = xaml_reader()          # подгружает PresentationFramework
            from System.Windows.Controls import (DataGridTemplateColumn, DataGridTextColumn,
                                                 DataGridLength)
            from System.Windows.Data import Binding
        except Exception as ex:
            self.colerr = u'колонки таблицы: %s' % ex
            return
        cols = []
        self._hdrs = []
        try:
            for title, name, kind, w in col_specs(bool(self.ckFields.IsChecked)):
                hdr = header_box(title)     # рамка заголовка — в ней подсветка выделения
                self._hdrs.append(hdr)
                if kind == 'text':
                    c = DataGridTemplateColumn()
                    c.Header = hdr
                    c.IsReadOnly = True
                    c.CellTemplate = xr.Parse(TPL_TEXT % name)
                    c.Width = DataGridLength(float(w))
                elif kind == 'edit':
                    c = DataGridTextColumn()
                    c.Header = hdr
                    c.Binding = Binding(name)
                    c.IsReadOnly = False
                    try:
                        c.ElementStyle = trim_style(c.ElementStyle)
                    except Exception:
                        pass
                    c.Width = DataGridLength(float(w))
                else:
                    c = DataGridTemplateColumn()
                    c.Header = hdr
                    c.Width = DataGridLength(float(w))
                    c.IsReadOnly = False        # иначе первый клик только выбирает ячейку
                    if kind == 'check':
                        c.CellTemplate = xr.Parse(TPL_CHECK % name)
                    elif kind == 'move':
                        c.CellTemplate = xr.Parse(TPL_MOVE)
                    elif kind == 'views':
                        c.CellTemplate = xr.Parse(TPL_VIEWS)
                cols.append(c)
        except Exception as ex:
            self.colerr = u'колонки таблицы: %s' % ex
            return
        try:
            self.grid.Columns.Clear()
            for c in cols:
                self.grid.Columns.Add(c)
        except Exception as ex:
            self.colerr = u'колонки таблицы: %s' % ex

    def ordered_rows(self):
        """Строки таблицы в порядке инженера (по служебной колонке «_ord»)."""
        if self.table is None:
            return []
        rows = [self.table.Rows[i] for i in range(self.table.Rows.Count)]
        rows.sort(key=lambda r: int(r[u'_ord']))
        return rows

    def row_visible(self, r):
        return bool(self.ckShowAll.IsChecked) or bool(r[u'Вкл'])

    def apply_filter(self):
        """По умолчанию в таблице только то, что пойдёт в легенду."""
        if self.table is None:
            return
        try:
            self.table.DefaultView.RowFilter = u'' if bool(self.ckShowAll.IsChecked) else u'Вкл = true'
            self.table.DefaultView.Sort = u'_ord'
        except Exception:
            try:
                self.table.DefaultView.RowFilter = u''
            except Exception:
                pass

    def renumber(self):
        """«№» — порядковый номер строки в легенде."""
        if self.table is None:
            return
        prev = self._busy
        self._busy = True
        try:
            n = 0
            for r in self.ordered_rows():
                if r[u'Вкл']:
                    n += 1
                    r[u'_n'] = unicode(n)
                else:
                    r[u'_n'] = u''
        finally:
            self._busy = prev

    def order_keys(self):
        """Ключи строк в текущем порядке — сохраняются в настройках."""
        if self.table is None:
            return list(self.saved_order or [])
        out = []
        for r in self.ordered_rows():
            try:
                out.extend(self.keys_for(r))
            except Exception:
                pass
        return out

    def on_showall(self, s, e):
        self.apply_filter()
        self.renumber()
        self.defer(self.restore_grid_selection)

    def on_row_button(self, s, e):
        """↑/↓ в строке таблицы — переставить строку в порядке легенды."""
        if self.table is None:
            return
        try:
            i = int(s.Tag)
        except Exception:
            return
        up = (unicode(s.Content) == u'↑')
        vis = [r for r in self.ordered_rows() if self.row_visible(r)]
        src = None
        for r in vis:
            if int(r[u'_i']) == i:
                src = r
                break
        if src is None:
            return
        self.remember_row(i)
        k = vis.index(src)
        j = k - 1 if up else k + 1
        if j < 0 or j >= len(vis):
            self.status(u'Строка уже на краю списка.')
            return
        dst = vis[j]
        prev = self._busy
        self._busy = True
        try:
            a, b = int(src[u'_ord']), int(dst[u'_ord'])
            src[u'_ord'] = b
            dst[u'_ord'] = a
        finally:
            self._busy = prev
        self.renumber()
        self.queue_preview()
        self.defer(self.restore_grid_selection)
        self.saved_order = self.order_keys()      # пересканирование не должно терять порядок
        self.status(u'Порядок строк изменён: %s' % (u'выше' if up else u'ниже'))

    # ---------------------------------------------------------------- масштаб окна
    def apply_zoom(self):
        """Масштаб всего окна: LayoutTransform (не RenderTransform) — всё содержимое перестраивается."""
        try:
            from System.Windows.Media import ScaleTransform
            z = max(ZOOM_MIN, min(ZOOM_MAX, float(self._zoom)))
            self._zoom = z
            self.root.LayoutTransform = ScaleTransform(z, z)
        except Exception:
            pass
    def on_zoom_wheel(self, s, e):
        """Ctrl+колесо — масштаб окна (60…160 %). Без Ctrl колесо работает как обычно."""
        try:
            from System.Windows.Input import Keyboard, ModifierKeys
            if Keyboard.Modifiers & ModifierKeys.Control == ModifierKeys.Control:
                step = ZOOM_STEP if e.Delta > 0 else -ZOOM_STEP
                self._zoom = round(max(ZOOM_MIN, min(ZOOM_MAX, self._zoom + step)), 2)
                self.apply_zoom()
                e.Handled = True
        except Exception:
            pass

    def on_zoom_key(self, s, e):
        """Ctrl+0 — 100 %."""
        try:
            from System.Windows.Input import Keyboard, ModifierKeys, Key
            if Keyboard.Modifiers & ModifierKeys.Control == ModifierKeys.Control and e.Key in (Key.D0, Key.NumPad0):
                self._zoom = 1.0
                self.apply_zoom()
                e.Handled = True
        except Exception:
            pass

    # ---------------------------------------------------------------- выбор колонок и автоподбор
    def column_range(self, index, shift=False):
        """Выбор колонок: обычный клик — якорь, Shift+клик — диапазон (как в Excel).

        Возвращает список выделенных номеров колонок.
        """
        if index is None or index < 0:
            return []
        if shift and self._col_anchor is not None:
            a = self._col_anchor
            lo = a if a < index else index
            hi = a if a > index else index
            sel = list(range(lo, hi + 1))
        else:
            self._col_anchor = index
            sel = [index]
        self._col_sel = sel
        self.paint_col_sel()
        return sel

    def paint_col_sel(self):
        """Подсветить выбранные заголовки колонок (мятная подложка)."""
        sel = set(self._col_sel or [])
        for i, br in enumerate(self._hdrs or []):
            try:
                if i in sel:
                    br.Background = mint_brush()
                else:
                    br.Background = None
            except Exception:
                pass

    def autofit_columns(self, indices=None):
        """Подогнать ширины колонок под содержимое (Excel: клик по разделителю).

        Ширина меряется штатным способом WPF (Auto → UpdateLayout → ActualWidth) и
        ограничивается: не уже 40 px и не шире 420 px. Колонки вне выделения не трогаем.
        """
        if indices is None:
            indices = self._col_sel
        n = 0
        for i in (indices or []):
            try:
                col = self.grid.Columns[i]
            except Exception:
                continue
            try:
                col.Width = DataGridLength.Auto
                self.grid.UpdateLayout()
                w = float(col.ActualWidth)
            except Exception:
                w = 0.0
            if w <= 0.0:
                continue
            w = max(MIN_COL_W, min(MAX_COL_W, w))
            try:
                col.Width = DataGridLength(w)
                n += 1
            except Exception:
                pass
        return n

    def header_index_of_source(self, src):
        """Номер колонки по элементу, по которому кликнули (-1 — не заголовок)."""
        try:
            from System.Windows.Controls.Primitives import DataGridColumnHeader
            from System.Windows.Media import VisualTreeHelper
            el = src
            while el is not None:
                if isinstance(el, DataGridColumnHeader):
                    for i, br in enumerate(self._hdrs or []):
                        try:
                            if el.Content is br:
                                return i
                        except Exception:
                            pass
                    return -1
                el = VisualTreeHelper.GetParent(el)
        except Exception:
            pass
        return -1

    def header_right(self, index):
        """Правая граница заголовка колонки в координатах таблицы (там разделитель)."""
        try:
            br = (self._hdrs or [])[index]
        except Exception:
            return None
        try:
            from System.Windows.Controls.Primitives import DataGridColumnHeader
            from System.Windows.Media import VisualTreeHelper
            from System.Windows import Point
            el = br
            while el is not None:
                if isinstance(el, DataGridColumnHeader):
                    p = el.TransformToAncestor(self.grid).Transform(Point(0.0, 0.0))
                    return float(p.X) + float(el.ActualWidth)
                el = VisualTreeHelper.GetParent(el)
        except Exception:
            pass
        # запасной путь: ширины колонок слева (если визуальное дерево недоступно)
        try:
            w = 0.0
            for k in range(index + 1):
                col = self.grid.Columns[k]
                aw = 0.0
                try:
                    aw = float(col.ActualWidth or 0.0)
                except Exception:
                    aw = 0.0
                if aw <= 0.0:
                    try:
                        aw = float(col.Width.Value or 0.0)
                    except Exception:
                        aw = 0.0
                w += aw
            return w if w > 0.0 else None
        except Exception:
            return None

    def on_grid_down(self, s, e):
        """Клик по шапке таблицы: обычный — якорь, Shift — диапазон колонок.

        Клик по разделителю (у правого края заголовка) перехватываем только для автоподбора;
        обычное перетаскивание разделителя (ручной размер колонки) не ломаем.
        """
        try:
            idx = self.header_index_of_source(e.OriginalSource)
            if idx < 0:
                self._grip = None
                # Вложенные флажки и стрелки могут перехватить клик до DataGrid.
                from System.Windows.Controls import ItemsControl, DataGridRow
                container = ItemsControl.ContainerFromElement(self.grid, e.OriginalSource)
                from System.Windows.Input import Keyboard
                if isinstance(container, DataGridRow) and not container.IsSelected and not int(Keyboard.Modifiers):
                    self.grid.SelectedItem = container.Item
                return
            x = None
            try:
                x = float(e.GetPosition(self.grid).X)
            except Exception:
                x = None
            right = self.header_right(idx)
            if x is not None and right is not None and x >= right - GRIP_PX:
                try:
                    self._grip = (idx, float(self.grid.Columns[idx].ActualWidth))
                except Exception:
                    self._grip = (idx, 0.0)
                return              # перетаскивание разделителя не перехватываем
            shift = False
            try:
                from System.Windows.Input import Key
                shift = bool(e.KeyboardDevice.IsKeyDown(Key.LeftShift))
            except Exception:
                try:
                    from System.Windows.Input import Keyboard, ModifierKeys
                    shift = bool(int(Keyboard.Modifiers) & int(ModifierKeys.Shift))
                except Exception:
                    shift = False
            if shift:
                self.column_range(idx, True)
                try:
                    e.Handled = True
                except Exception:
                    pass
            else:
                self.column_range(idx, False)
        except Exception:
            pass

    def on_grid_up(self, s, e):
        """Отпускание мыши: клик по разделителю (без перетаскивания) — автоподбор колонок."""
        g = self._grip
        self._grip = None
        if not g:
            return
        idx, w0 = g
        try:
            col = self.grid.Columns[idx]
            if abs(float(col.ActualWidth) - float(w0)) > 0.5:
                return              # ширину тянули — ручной размер оставляем
        except Exception:
            return
        sel = list(self._col_sel or [])
        if idx not in sel:
            sel = [idx]
        try:
            self.autofit_columns(sel)
        except Exception:
            pass

    def defer(self, fn):
        if self._closed:
            return
        done = [False]

        def once():
            if self._closed or done[0]:
                return
            done[0] = True
            try:
                fn()
            except Exception as ex:
                self.status(u'Ошибка: %s' % ex, True)

        try:
            import System.Windows.Threading as W
            self._deferred = [op for op in self._deferred if op.Status == W.DispatcherOperationStatus.Pending]
            op = self.Dispatcher.BeginInvoke(W.DispatcherPriority.Background, System.Action(once))
            self._deferred.append(op)
        except Exception:
            once()

    # ---------------------------------------------------------------- сканирование
    def on_scan(self, s, e):
        sheets = self.picked_sheets()
        o = self.options()
        if o['mode'] == 2:
            sheets = [sh for sh, coll, text in self.coll_sheets()]
            if not sheets:
                self.status(u'В коллекции листов нет листов.', True)
                return
        elif not sheets:
            self.status(u'Не отмечено ни одного листа.', True)
            return
        self.bApply.IsEnabled = False
        self.timer.Stop()
        self.scanned = None
        self.empty_paper(u'Сканирование листов…')
        self.preview_cache = P.Projections(doc)
        self.colors = []
        t0 = time.time()
        if o['mode'] == 1:
            allrows = []
            info = dict(views=0, elements=0, hidden=0)
            for sh in sheets:
                rows, inf = L.collect(doc, [sh], o['param'] or u'ADSK_Наименование')
                num = (sh.SheetNumber or u'').strip()
                for r in inf['colors']:
                    r['sheet_num'] = num
                    self.colors.append(r)
                for r in rows:
                    r['sheet_num'] = num
                    allrows.append(r)
                for k in info:
                    info[k] += inf.get(k, 0)
            self.rows = allrows
            self.info = info
        else:
            self.rows, self.info = L.collect(doc, sheets, o['param'] or u'ADSK_Наименование')
            self.colors = self.info['colors']
        self.t_collect = time.time() - t0
        if not self.rows:
            self.reset_scan()
            self.empty_paper(u'На выбранных листах нет подходящих элементов.')
            self.status(u'Измените выбор листов и повторите сканирование.')
            return
        self.scanned = self.source_key()
        self.undo_keys.clear()
        self.bUndoHide.Visibility = Visibility.Collapsed
        self.paperScroll.ScrollToTop()
        self.fill_table()

    def custom_note(self, dr):
        value = unicode(dr[u'Примечание'])
        return value if value != self.auto_notes.get(int(dr[u'_i'])) else None

    def on_row_options(self, sender, event):
        if self.scanned is not None and not self._busy:
            self.fill_table()

    def fill_table(self):
        if not self.rows:
            return
        o = self.options()
        self._busy = True
        try:
            if self.table is not None:
                self.grid.CommitEdit()
                self.grid.CommitEdit()
                for state in self.row_state():
                    self.edits[state['key']] = state
            self.auto_notes = {}
            # Не возвращать исключённый тип в количество и системы группы.
            excluded = set()
            if o['group_sizes']:
                for item in self.rows:
                    k = L.row_key(item)
                    state = self.edits.get(k) or self.row_ovr.get(k)
                    if state and not state.get('on', True):
                        excluded.add(k)
            rows = L.legend_rows(self.rows, o, excluded)
            if o['colors']:
                rows.extend(self.colors)
            rows = [L.sample_row(r, o) for r in rows]
            rows = L.apply_order(rows, self.saved_order)      # порядок инженера — он и есть порядок легенды
            t = DataTable()
            for c in COLS:
                t.Columns.Add(c, System.Boolean if (c == u'Вкл' or c in VIEWCOLS)
                              else (System.Int32 if c in (u'Кол', u'_i') else System.String))
            for cname, ctype in SERVICE_COLS:
                t.Columns.Add(cname, ctype)
            for i, r in enumerate(rows):
                key = row_state_key(r)
                ov = self.edits.get(key) or self.row_ovr.get(key) or {}
                on = bool(ov.get('on', r['main']))
                name = ov.get('name', r['name'])
                mark = ov.get('mark', r.get('mark', u''))
                default = tuple(VIEWDIR[c] == L.PROJ_3D for c in VIEWCOLS) if r.get('rgb') else self.preset_flags()
                flags = ov.get('flags') or default
                if len(flags) != len(VIEWCOLS):
                    flags = self.preset_flags()
                self.auto_notes[i] = L.note_text(r, o['sys'], o['cnt'])
                note = ov.get('note')
                if note is None:
                    note = self.auto_notes[i]
                vlist = self.enabled_views(r)
                vtext = u', '.join(vlist) if vlist else (
                    (r.get('view_text', u'') + u' (выкл)') if r.get('view_text') else u'—')
                t.Rows.Add(on, r['cat'], r['family'], r['type'] if r.get('merged', 1) == 1 else u'%s (+%d)' % (r['type'], r['merged'] - 1),
                           mark, name, note, r['count'], r['sheet_text'],
                           vtext, flags[0], flags[1], flags[2], flags[3], flags[4], flags[5], i,
                           u'', i)
            self.shown = rows
            self.table = t
            self.edit_key = None
            try:
                t.ColumnChanged += self.on_colchanged
            except Exception:
                pass
            self.apply_filter()
            self.grid.ItemsSource = t.DefaultView
            self.renumber()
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
            # виды: список названий видов с галочками (вид включён целиком)
            self.build_view_list()
        finally:
            self._busy = False
        self.queue_preview()
        if self.rowList.Visibility == Visibility.Visible:
            self.defer(self.restore_grid_selection)
        n_on = sum(1 for dr in self.table.Rows if dr[u'Вкл'])
        self.status(u'Сканировано: видов %d, элементов %d (скрыто фильтрами %d) → строк %d, отмечено в легенду %d. '
                    u'Чтение %.1f с. Модель не менялась.%s'
                    % (self.info.get('views', 0), self.info.get('elements', 0), self.info.get('hidden', 0),
                       len(self.shown), n_on, getattr(self, 't_collect', 0.0),
                       (u' ' + self.colerr) if getattr(self, 'colerr', None) else u''))

    def on_colchanged(self, s, e):
        """Изменили ячейку таблицы."""
        if self._busy:
            return
        try:
            n = unicode(e.Column.ColumnName)
        except Exception:
            n = u''
        self.queue_preview()
        if n == u'Вкл':
            self.renumber()


    def on_cat(self, s, e):
        prev = self._busy
        self._busy = True
        try:
            for dr in self.table.Rows:
                if unicode(dr[u'Категория']) == s.Tag:
                    dr[u'Вкл'] = bool(s.IsChecked)
        finally:
            self._busy = prev
        self.renumber()
        self.defer(self.restore_grid_selection)
        self.queue_preview()

    # ---------------------------------------------------------------- виды (названия видов модели)
    def all_view_names(self):
        """Все названия видов, где встречаются элементы (по данным сканирования)."""
        names = []
        for r in self.rows:
            for v in (r.get('views') or []):
                if v and v not in names:
                    names.append(v)
        names.sort(key=L.nat_key)
        return names

    def view_on(self, name):
        """Включён ли вид инженером (галка в списке «Виды»)."""
        if name in self.view_state:
            return bool(self.view_state[name])
        return name not in self.views_off

    def enabled_views(self, r):
        """Виды строки, включённые инженером (пусто — вид выключен)."""
        return sorted([v for v in (r.get('views') or []) if self.view_on(v)], key=L.nat_key)

    def build_view_list(self):
        """Список видов с галочками: включён вид — все его строки идут в легенду."""
        try:
            self.wpViews.Children.Clear()
        except Exception:
            return
        self.view_boxes = []
        for nm in self.all_view_names():
            cb = CheckBox()
            cb.Content = nm
            cb.IsChecked = self.view_on(nm)
            cb.Margin = Thickness(0, 0, 12, 2)
            cb.Tag = nm
            cb.Click += self.guard(lambda s, e, c=cb: self.on_view(c))
            self.view_boxes.append((cb, nm))
            self.wpViews.Children.Add(cb)

    def on_view(self, cb):
        """Включили/выключили вид — пересчитать колонку «Вид» и состав легенды."""
        try:
            nm = cb.Tag
        except Exception:
            return
        self.view_state[nm] = bool(cb.IsChecked)
        self.apply_views()
        self.status(u'Вид «%s» %s' % (nm, u'включён' if cb.IsChecked else u'выключен'))

    def set_all_views(self, state):
        """Включить или выключить все виды разом."""
        for cb, nm in self.view_boxes:
            cb.IsChecked = state
            self.view_state[nm] = bool(state)
        self.apply_views()

    def apply_views(self):
        """Проставить в таблице включённые виды (колонка «Вид»)."""
        if self.table is None:
            return
        prev = self._busy
        self._busy = True
        try:
            for dr in self.table.Rows:
                try:
                    r = self.shown[int(dr[u'_i'])]
                except Exception:
                    continue
                vlist = self.enabled_views(r)
                if vlist:
                    dr[u'Вид'] = u', '.join(vlist)
                else:
                    dr[u'Вид'] = ((r.get('view_text', u'') + u' (выкл)')
                                  if r.get('view_text') else u'—')
        finally:
            self._busy = prev

        self.queue_preview()

    def picked_rows(self, commit=True):
        """Строки, которые пойдут в легенду, — в порядке инженера (он и есть порядок легенды)."""
        if self.table is None:
            return []
        if commit:
            self.grid.CommitEdit()
            self.grid.CommitEdit()
        out = []
        for dr in self.ordered_rows():
            if not dr[u'Вкл']:
                continue
            r = self.shown[int(dr[u'_i'])]
            vlist = self.enabled_views(r)
            if r.get('views') and not vlist:
                continue          # все виды строки выключены — в легенду она не идёт
            out.append(dict(type_id=r['type_id'], sample_id=r.get('sample_id'), name=unicode(dr[u'Наименование']),
                            mark=unicode(dr[u'Марка']), note=unicode(dr[u'Примечание']),
                            family=r.get('family', u''), cat=r.get('cat', u''), type=r.get('type', u''),
                            rgb=r.get('rgb'), system_id=r.get('system_id'), sample=r.get('sample', 'model'),
                            rect=r.get('rect'), insulation=r.get('insulation'), layers=r.get('layers'),
                            cat_id=r.get('cat_id', 0), key=L.row_key(r),
                            _keys=r.get('_keys') or [L.row_key(r)],
                            count=r.get('count', 0), sheet_text=r.get('sheet_text', u''),
                            view_text=(u', '.join(vlist) if vlist else r.get('view_text', u'')),
                            views=[VIEWDIR[c] for c in VIEWCOLS if dr[c]],
                            sheet=r.get('sheet_num', u''), _row=int(dr[u'_i'])))
        m = self.max_rows()
        if m:
            out = out[:m]
        return out

    # ---------------------------------------------------------------- виды
    def preset_flags(self):
        """Галочки видов по комбо «Проекции в строке» (применяется ко всем строкам)."""
        dirs = list(L.PROJ_SETS[max(0, self.cbProj.SelectedIndex)][1])
        return tuple((VIEWDIR[c] in dirs) for c in VIEWCOLS)

    def on_preset(self, s, e):
        if self.table is None:
            return
        flags = self.preset_flags()
        prev = self._busy
        self._busy = True
        try:
            for dr in self.table.Rows:
                if self.shown[int(dr[u'_i'])].get('rgb'):
                    continue
                for j, c in enumerate(VIEWCOLS):
                    dr[c] = flags[j]
        finally:
            self._busy = prev
        self.status(u'Проекции элементов: ' + u', '.join(
            [c for j, c in enumerate(VIEWCOLS) if flags[j]]))

    def text_style(self):
        """Шрифт и кегль выбранного типа текста — как пойдёт в легенду."""
        name = self.text_type_name()
        for i in (self.text_infos or []):
            if i['name'] == name:
                return i
        return {}

    def checked_grid_rows(self):
        """Номера строк таблицы, которые идут в легенду (в порядке легенды)."""
        out = []
        if self.table is None:
            return out
        for j, dr in enumerate(self.ordered_rows()):
            try:
                if dr[u'Вкл']:
                    out.append(j)
            except Exception:
                pass
        return out

    # ---------------------------------------------------------------- отчёт
    def on_excel(self, s, e):
        self.grid.CommitEdit()
        folder = os.path.join(os.environ.get('TEMP', ''), 'XYZ_legend')
        if not os.path.isdir(folder):
            os.makedirs(folder)
        path = os.path.join(folder, u'Легенда обозначений %s.csv' % time.strftime('%Y-%m-%d %H-%M-%S'))
        with io.open(path, 'w', encoding='utf-8-sig') as f:
            f.write(u';'.join([u'В легенду'] + COLS[1:-1]) + u'\n')
            for dr in self.ordered_rows():
                vals = [u'да' if dr[u'Вкл'] else u''] + \
                      [(u'да' if dr[c] else u'') if c in VIEWCOLS else unicode(dr[c]) for c in COLS[1:-1]]
                f.write(u';'.join(u'"%s"' % v.replace(u'"', u'""') for v in vals) + u'\n')
        os.startfile(path)
        self.status(u'Отчёт по сборке: %s' % path)

    # ---------------------------------------------------------------- применить
    def on_apply(self, s, e):
        self.source_changed()
        if self.scanned is None:
            return
        if self.timer.IsEnabled or self.paper.Source is None:
            self.redraw()
            return
        data = self.picked_rows()
        if not data:
            self.status(u'Не отмечено ни одной строки.', True)
            return
        o = self.options()
        if o.get('maxrows'):
            if len(data) > o['maxrows']:
                data = data[:o['maxrows']]
                self.status(u'Взято первые %d строк из отмеченных.' % len(data))
        if any(r.get('sample', 'model') == 'model' for r in data) and L.find_seed(doc) is None:
            if any(r.get('rgb') and r.get('sample') == 'model' for r in data):
                self.status(u'Добавьте один компонент в любую легенду Revit или выберите квадрат либо круг для цветов систем.', True)
                return
            if not forms.alert(u'В проекте нет ни одного компонента легенды — Revit API не умеет создавать его с нуля, '
                               u'только копировать.\n\nПоложи в любую легенду один компонент (Аннотации → Компонент → '
                               u'Компонент легенды) и запусти снова — или продолжи: будет таблица без обозначений.',
                               title=TITLE, yes=True, no=True):
                return
        # сколько легенд собирается: в режиме «отдельная легенда на каждый лист» — по числу листов
        n_leg = 1
        if o.get('mode') == 1:
            n_leg = len(set([d.get('sheet') or u'' for d in data]))
        comps = estimate_components(data, len(o.get('views') or []))
        est = estimate_seconds(data, len(o.get('views') or []), n_leg)
        # подтверждаем по ожидаемому времени, а не по числу строк: 49 строк — это уже ~3 минуты
        if est >= 60 and not forms.alert(u'В легенду пойдёт %d строк (%d компонентов) — это около %d с. '
                                         u'Продолжить?'
                                         % (len(data), comps, est),
                                         title=TITLE, yes=True, no=True):
            return
        o['name'] = (self.tbName.Text or u'').strip() or L.PREFIX
        o['rows'] = self.row_state()
        into = self.legend_view
        if into is not None:
            # доработка существующей легенды: перерисовываем её на месте, имя не меняем
            o['into'] = into
            o['keep_name'] = True
            o['mode'] = 0
            o['name'] = into.Name or o['name']
        # честный статус ДО сборки: инженер видит, что идёт, сколько и сколько ждать
        self.status(u'Идёт сборка: строк %d, компонентов ~%d, ожидаемое время ≈ %d с. '
                    u'Revit занят — окно не отвечает, это нормально.'
                    % (len(data), comps, est))
        self.pump_ui()
        t0 = time.time()
        t = DB.Transaction(doc, u'XYZ: Легенда обозначений')
        t.Start()
        try:
            if o['mode'] == 1:
                groups, order = {}, []
                for d in data:
                    num = d.get('sheet') or u''
                    if num not in groups:
                        groups[num] = []
                        order.append(num)
                    groups[num].append(d)
                made = []
                for num in order:
                    o2 = dict(o)
                    if o['name'].startswith(L.PREFIX):
                        o2['name'] = L.PREFIX + u'_Лист ' + num
                    else:
                        o2['name'] = o['name'] + u' — ' + num
                    r = L.build(doc, groups[num], o2)
                    made.append(dict(name=r['name'], rows=r['rows'], placed=r['placed'],
                                     view_id=r['view'].Id, nosym=r['nosym'], errors=r['errors'],
                                     timing=r.get('timing'), place=r.get('place')))
                res = dict(name=u', '.join([m['name'] for m in made]),
                           rows=sum(m['rows'] for m in made), placed=sum(m['placed'] for m in made),
                           nosym=[n for m in made for n in m['nosym']],
                           errors=[e for m in made for e in m['errors']],
                           made=made, many=True, view_id=made[0]['view_id'] if made else None)
            else:
                res = L.build(doc, data, o)
                res['view_id'] = res['view'].Id
                if into is not None:
                    # имя существующей легенды не меняем (keep_name может не поддерживаться)
                    try:
                        if res['view'].Name != o['name']:
                            res['view'].Name = o['name']
                    except Exception:
                        pass
                    res['name'] = o['name']
                    res['edited'] = True
            if t.Commit() != DB.TransactionStatus.Committed:
                raise Exception(u'Revit отменил создание легенды.')
        except Exception:
            if t.HasStarted() and not t.HasEnded():
                t.RollBack()
            raise
        res['time'] = time.time() - t0
        res['open'] = o['open']
        # настройки сборки — под id получившейся легенды
        save_legend_cfgs(res, o)
        self.result = res
        self.Close()


def shift_click():
    """Shift+щелчок по кнопке (pyRevit) — действие без окна, как в «Под копирку»."""
    try:
        return bool(__shiftclick__)     # noqa: F821
    except NameError:
        try:
            return bool(globals().get('__shiftclick__', False))
        except Exception:
            return False
    except Exception:
        return False


def options_from_cfg(c):
    """Настройки из сохранённой конфигурации — для сборки без окна (Shift+щелчок)."""
    proj = int(c.get('proj', 3) or 0)
    if proj < 0 or proj >= len(L.PROJ_SETS):
        proj = 3
    words = [w.strip() for w in (c.get('secwords') or u'').replace(u',', u';').split(u';') if w.strip()]
    try:
        scale = max(1, min(5000, int(float(c.get('scale', 100) or 100))))
    except Exception:
        scale = 100
    try:
        maxrows = max(0, int(float(c.get('maxrows', 0) or 0)))
    except Exception:
        maxrows = 0
    try:
        w_desc = float(c.get('w_desc', 90) or 90)
        w_mark = float(c.get('w_mark', 30) or 30)
        w_graf = float(c.get('w_graf', 30) or 30)
        gfx_border_w = float(c.get('gfx_border_w', 0.5) or 0.5)
    except Exception:
        w_desc, w_mark, w_graf, gfx_border_w = 90.0, 30.0, 30.0, 0.5
    try:
        pad_text = float(c.get('pad_text', 0) or 0)
    except Exception:
        pad_text = 0.0
    return dict(param=(c.get('param') or u'ADSK_Наименование').strip(), scale=scale,
                views=list(L.PROJ_SETS[proj][1]), section_mode=c.get('section_mode') or u'flat',
                words=words, group_by=c.get('group_by') or u'family',
                layout=c.get('layout') or u'stack', view_name_mode=c.get('view_name_mode', L.VIEW_NAME_MODE),
                brackets=bool(c.get('brackets', c.get('br', True))), detail=c.get('detail') or 'Fine',
                display_style='Wireframe' if c.get('display_style') == 'Wireframe' else 'HLR',
                text_type=c.get('text_type') or u'',
                title=(c.get('title') or u'').strip() if c.get('show_title') else u'',
                show_title=bool(c.get('show_title', False)),
                sys=bool(c.get('sys', True)), cnt=bool(c.get('cnt', False)),
                merge=row_grouping(c) == 'name', grid=bool(c.get('grid', False)),
                head=bool(c.get('head', True)), open=bool(c.get('open', True)),
                coll=c.get('coll'), w_desc=w_desc, w_mark=w_mark, maxrows=maxrows,
                w_graf=w_graf, gfx_border=bool(c.get('gfx_border', False)),
                gfx_border_w=gfx_border_w,
                mode=int(c.get('mode', 0) or 0), proj=proj,
                secwords=c.get('secwords') or u'', fields=bool(c.get('fields', True)),
                frame_outer=bool(c.get('frame_outer', True)),
                lines_h=bool(c.get('lines_h', True)), lines_v=bool(c.get('lines_v', True)),
                sheets=list(c.get('sheets') or []), order=list(c.get('order') or []),
                views_off=list(c.get('views_off') or []),
                colors=bool(c.get('colors', True)), swatch=c.get('swatch', 'square'),
                samples=c.get('samples') or {}, insulation=c.get('insulation', 'square'),
                manual_groups=c.get('manual_groups') or [],
                row_grouping=row_grouping(c), group_sizes=row_grouping(c) in ('series', 'width'),
                projection_titles=bool(c.get('projection_titles', False)),
                gfx_sep=bool(c.get('gfx_sep', False)),
                head_rule=bool(c.get('head_rule', False)),
                pad_text=pad_text,
                user_order=True)


def sheets_by_keys(keys, collection=None):
    """Листы по сохранённым идентификаторам или старым ключам."""
    want = set(keys or [])
    if not want:
        return []
    out = []
    for sh, coll, text in sheet_items():
        if sheet_matches(sh, want, collection is None or coll == collection):
            out.append(sh)
    return out


def all_sheets():
    out = []
    for sh in DB.FilteredElementCollector(doc).OfClass(DB.ViewSheet):
        try:
            if not sh.IsPlaceholder:
                out.append(sh)
        except Exception:
            pass
    return out


def build_legend_now(data, o, name):
    """Собрать легенду в модели — как по кнопке «Создать легенду»."""
    if any(r.get('sample', 'model') == 'model' for r in data) and L.find_seed(doc) is None:
        forms.alert(u'В проекте нет ни одного компонента легенды — Revit API не умеет создавать его с нуля, '
                    u'только копировать.\n\nПоложи в любую легенду один компонент (Аннотации → Компонент → '
                    u'Компонент легенды) и запусти снова.', title=TITLE)
        return None
    o = dict(o)
    o['name'] = name
    t = DB.Transaction(doc, u'XYZ: Легенда обозначений')
    t.Start()
    try:
        if o.get('mode') == 1:
            groups, order = {}, []
            for d in data:
                num = d.get('sheet') or u''
                if num not in groups:
                    groups[num] = []
                    order.append(num)
                groups[num].append(d)
            made = []
            for num in order:
                o2 = dict(o)
                if o['name'].startswith(L.PREFIX):
                    o2['name'] = L.PREFIX + u'_Лист ' + num
                else:
                    o2['name'] = o['name'] + u' — ' + num
                r = L.build(doc, groups[num], o2)
                made.append(dict(name=r['name'], rows=r['rows'], placed=r['placed'],
                                 view_id=r['view'].Id, nosym=r['nosym'], errors=r['errors'],
                                 timing=r.get('timing'), place=r.get('place')))
            res = dict(name=u', '.join([m['name'] for m in made]),
                       rows=sum(m['rows'] for m in made), placed=sum(m['placed'] for m in made),
                       nosym=[n for m in made for n in m['nosym']],
                       errors=[e for m in made for e in m['errors']],
                       made=made, many=True, view_id=made[0]['view_id'] if made else None)
        else:
            res = L.build(doc, data, o)
            res['view_id'] = res['view'].Id
        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u'Revit отменил создание легенды.')
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    save_legend_cfgs(res, o)
    return res


def run_shift():
    """Shift+щелчок: собрать легенду сразу по сохранённым настройкам, без окна.

    True — сборка выполнена (или невозможна — с сообщением);
    False — сохранённых листов нет, надо открыть окно как обычно.
    """
    c = cfg_load()
    sheets = sheets_by_keys(c.get('sheets'), c.get('coll'))
    if not sheets:
        return False
    o = options_from_cfg(c)
    if o.get('mode') == 2:
        sheets = all_sheets()
        if not sheets:
            forms.alert(u'В проекте нет листов.', title=TITLE)
            return True
    try:
        rows = []
        batches = [[sh] for sh in sheets] if o['mode'] == 1 else [sheets]
        for batch in batches:
            items, info = L.collect(doc, batch, o['param'] or u'ADSK_Наименование')
            if o['colors']:
                items.extend(info['colors'])
            if o['mode'] == 1:
                for r in items:
                    r['sheet_num'] = batch[0].SheetNumber.strip()
            rows.extend(items)
    except Exception as ex:
        forms.alert(u'Не удалось прочитать листы: %s' % ex, title=TITLE)
        return True
    rows = L.legend_rows(rows, o)
    off = set(o.get('views_off') or [])
    data = []
    for r in rows:
        if not r.get('main'):
            continue
        r = L.sample_row(r, o)
        vs = sorted([v for v in (r.get('views') or []) if v not in off], key=L.nat_key)
        if r.get('views') and not vs:
            continue              # вид выключен — строка в легенду не идёт
        # номер листа: для режима «отдельная легенда на каждый лист»
        num = r.get('sheet_num') or u''
        if not num:
            shs = sorted(r.get('sheets') or [])
            num = shs[0] if shs else u''
        data.append(dict(type_id=r['type_id'], name=r.get('name', u''), mark=r.get('mark', u''),
                         note=L.note_text(r, o['sys'], o['cnt']), family=r.get('family', u''),
                         cat=r.get('cat', u''), type=r.get('type', u''), count=r.get('count', 0),
                         cat_id=r.get('cat_id', 0), key=L.row_key(r),
                         sheet_text=r.get('sheet_text', u''),
                         view_text=(u', '.join(vs) if vs else r.get('view_text', u'')),
                         rgb=r.get('rgb'), system_id=r.get('system_id'), sample=r.get('sample','model'),
                         rect=r.get('rect'), insulation=r.get('insulation'), layers=r.get('layers'),
                         views=[L.PROJ_3D] if r.get('rgb') else list(o['views']), sheet=num))
    data = L.apply_order(data, o.get('order'))      # порядок инженера из настроек
    if o.get('maxrows'):
        data = data[:o['maxrows']]
    if not data:
        forms.alert(u'На сохранённых листах нечего собирать.', title=TITLE)
        return True
    nums = [(sh.SheetNumber or u'').strip() for sh in sheets]
    tail = u'_Лист ' + u', '.join(nums[:6]) + (u'…' if len(nums) > 6 else u'') if nums else u''
    name = L.PREFIX + tail
    t0 = time.time()
    try:
        res = build_legend_now(data, o, name)
    except Exception as ex:
        forms.alert(u'Сборка не удалась: %s' % ex, title=TITLE)
        return True
    if not res:
        return True
    if res.get('many'):
        msg = u'Создано легенд: %d.\n' % len(res['made'])
        for m in res['made']:
            msg += u'• %s — строк %d, с обозначением %d.\n' % (m['name'], m['rows'], m['placed'])
    else:
        msg = u'Создана легенда «%s».\n\nСтрок: %d, с обозначением: %d.' % (res['name'], res['rows'], res['placed'])
    if res['nosym']:
        msg += u'\nБез обозначения (Revit не пускает тип в легенду): %d' % len(res['nosym'])
    for warning in set(res.get('errors') or []):
        if warning.startswith(u'Визуальный стиль'):
            msg += u'\n' + warning
    msg += u'\nВремя: %d с. Отмена — Ctrl+Z.' % int(round(time.time() - t0))
    detail = report_detail(res)
    forms.alert(msg, title=TITLE, expanded=detail or None)
    if o.get('open'):
        try:
            uidoc.ActiveView = doc.GetElement(res['view_id'])
        except Exception:
            pass
    return True


def main():
    if not L.legends(doc):
        forms.alert(u'В проекте нет ни одной легенды. Revit API не создаёт легенду с нуля — только копией.\n\n'
                    u'Создай пустую: Вид → Легенды → Легенда, и запусти кнопку снова.', title=TITLE)
        return
    # Shift+щелчок — собрать легенду сразу по сохранённым настройкам, без окна
    if shift_click():
        if run_shift():
            return
    w = Win()
    w.ShowDialog()
    res = w.result
    if not res:
        return
    if res.get('many'):
        msg = u'Создано легенд: %d.\n' % len(res['made'])
        for m in res['made']:
            msg += u'• %s — строк %d, с обозначением %d.\n' % (m['name'], m['rows'], m['placed'])
    elif res.get('edited'):
        msg = u'Доработана легенда «%s» (перерисована на месте).\n\nСтрок: %d, с обозначением: %d.' % (
            res['name'], res['rows'], res['placed'])
    else:
        msg = u'Создана легенда «%s».\n\nСтрок: %d, с обозначением: %d.' % (res['name'], res['rows'], res['placed'])
    if res['nosym']:
        msg += u'\nБез обозначения (Revit не пускает тип в легенду): %d' % len(res['nosym'])
    for warning in set(res.get('errors') or []):
        if warning.startswith(u'Визуальный стиль'):
            msg += u'\n' + warning
    msg += u'\nВремя: %d с. Отмена — Ctrl+Z.' % int(round(res['time']))
    detail = report_detail(res)
    forms.alert(msg, title=TITLE, expanded=detail or None)
    if res.get('open'):
        try:
            uidoc.ActiveView = doc.GetElement(res['view_id'])
        except Exception:
            pass


if __name__ == '__main__':
    main()
