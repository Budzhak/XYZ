# -*- coding: utf-8 -*-
"""WPF previews of Revit fill grids. One cache per command, shared across all four fields."""
import math
from System import Func, Lazy, String, Tuple
from System.Windows import Point, Rect
from System.Windows.Controls import TextSearch, ScrollViewer, VirtualizingPanel
from System.Windows.Markup import XamlReader
from System.Windows.Media import (Brush, Brushes, BrushMappingMode, DrawingBrush, DrawingGroup,
                                  Pen, StreamGeometry, Stretch)

# Selected item has little room. Only rows in the popup expand to full width.
_TEMPLATE = XamlReader.Parse("""
<DataTemplate xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
              xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation">
  <DockPanel x:Name="row" Width="166" Height="20" LastChildFill="True">
    <Border DockPanel.Dock="Right" x:Name="sample" Width="70" Height="15" Margin="6,0,0,0"
            BorderThickness="1" BorderBrush="#737B80" Background="{Binding Item2.Value}"/>
    <TextBlock Text="{Binding Item1}" VerticalAlignment="Center" TextTrimming="CharacterEllipsis"/>
  </DockPanel>
  <DataTemplate.Triggers>
    <DataTrigger Binding="{Binding RelativeSource={RelativeSource FindAncestor, AncestorType={x:Type ComboBoxItem}}, Path=Focusable, FallbackValue=False}"
                 Value="True">
      <Setter TargetName="row" Property="Width" Value="384"/>
      <Setter TargetName="sample" Property="Width" Value="132"/>
    </DataTrigger>
  </DataTemplate.Triggers>
</DataTemplate>""")
_PANEL = XamlReader.Parse("""
<ItemsPanelTemplate xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation">
  <VirtualizingStackPanel/>
</ItemsPanelTemplate>""")
_LazyBrush = Lazy[Brush]
_Row = Tuple[String, _LazyBrush]


def _lines(grids, model, width=130.0, height=13.0):
    # Revit uses feet and Y up. Use one scale for the entire pattern so that
    # stagger, angles and intersections stay aligned, even for model patterns.
    steps = sorted(abs(g[1]) for g in grids if abs(g[1]) > 1e-10)
    if not steps:
        return
    spacing = steps[len(steps) // 2]
    scale = max(3.0 / spacing, min(11.0 / spacing, 304.8 * (0.055 if model else 4.0)))
    # Many tiny staggered dashes (e.g. honeycomb) can merge to solid black.
    # Limit total ink density, counting only the drawn part of each repeat.
    density = 0.0
    for _, pitch, _, _, _, parts in grids:
        if abs(pitch) > 1e-10:
            repeat = sum(abs(x) for x in parts)
            duty = sum(abs(x) for x in parts[::2]) / repeat if repeat else 1.0
            density += duty / abs(pitch)
    scale = max(scale, density * 3.0)
    # Centre on a real stroke so sparse patterns never show only the gaps.
    u0, v0 = grids[0][3:5]
    cx, cy = width / 2.0, height / 2.0
    budget = 6000
    for angle, offset, shift, u, v, segments in grids:
        u, v = u - u0, v - v0
        dx, dy = math.cos(angle), math.sin(angle)
        pitch = offset * scale
        if abs(pitch) < 1e-8:
            continue
        across = (v * dx - u * dy) * scale
        along = (u * dx + v * dy) * scale
        reach = abs(dy) * cx + abs(dx) * cy + 0.5
        a, b = (-reach - across) / pitch, (reach - across) / pitch
        first, last = int(math.ceil(min(a, b))), int(math.floor(max(a, b)))
        stride = max(1, (last - first + 255) // 256)
        lengths = [abs(x) * scale for x in segments]
        period = sum(lengths)
        for k in range(first, last + 1, stride):
            dist = across + k * pitch
            x, y = cx - dy * dist, cy - dx * dist
            # Clip along the line before repeating any dashes.
            lo, hi = -width, width
            for base, delta, size in ((x, dx, width), (y, -dy, height)):
                if abs(delta) < 1e-9:
                    if base < 0 or base > size:
                        hi = lo
                    continue
                a, b = -base / delta, (size - base) / delta
                lo, hi = max(lo, min(a, b)), min(hi, max(a, b))
            if hi <= lo:
                continue
            if period < 0.75:
                yield x + dx * lo, y - dy * lo, x + dx * hi, y - dy * hi
                budget -= 1
            else:
                start = along + k * shift * scale
                t = lo - ((lo - start) % period)
                while t < hi:
                    for j, length in enumerate(lengths):
                        if j % 2 == 0:
                            a, b = max(t, lo), min(t + max(length, 0.85), hi)
                            if b > a:
                                yield x + dx * a, y - dy * a, x + dx * b, y - dy * b
                                budget -= 1
                                if budget <= 0:
                                    return
                        t += length
            if budget <= 0:
                return


def _draw(grids, model, mask=False):
    height = 22.0 if mask else 13.0
    geom = StreamGeometry()
    ctx = geom.Open()
    try:
        for x1, y1, x2, y2 in _lines(grids, model, height=height):
            ctx.BeginFigure(Point(x1, y1), False, False)
            ctx.LineTo(Point(x2, y2), True, False)
    finally:
        ctx.Close()
    geom.Freeze()
    group = DrawingGroup()
    dc = group.Open()
    try:
        if not mask:
            dc.DrawRectangle(Brushes.White, None, Rect(0, 0, 130, height))
        dc.DrawGeometry(None, Pen(Brushes.Black, 0.85), geom)
    finally:
        dc.Close()
    brush = DrawingBrush(group)
    brush.ViewboxUnits = BrushMappingMode.Absolute
    brush.Viewbox = Rect(0, 0, 130, height)
    brush.Stretch = Stretch.UniformToFill
    brush.Freeze()
    return brush


def _lazy(pattern, model, mask=False):
    # GetFillPattern returns a copy. Read its grids only for visible rows.
    def make():
        try:
            if pattern.IsSolidFill:
                return Brushes.Black
            grids = []
            for grid in pattern.GetFillGrids():
                origin = grid.Origin
                grids.append((grid.Angle, grid.Offset, grid.Shift, origin.U, origin.V,
                              tuple(grid.GetSegments())))
            return _draw(grids, model, mask) if grids else Brushes.Transparent
        except Exception:
            return Brushes.Transparent  # Leave the name selectable.
    return _LazyBrush(Func[Brush](make))


class Samples(object):
    def __init__(self):
        self.rows = {}
        self.masks = {}

    def add(self, key, label, pattern, model):
        self.rows[key] = _Row(label, _lazy(pattern, model))
        # Transparent strokes allow a coloured foreground over a separate fill.
        self.masks[key] = _lazy(pattern, model, True)

    def configure(self, combo):
        ScrollViewer.SetCanContentScroll(combo, True)
        VirtualizingPanel.SetIsVirtualizing(combo, True)
        combo.ItemsPanel = _PANEL
        combo.MaxDropDownHeight = 414

    def decorate(self, item, key, label):
        if key in self.rows:
            item.ContentTemplate = _TEMPLATE
            item.Content = self.rows[key]
            item.ToolTip = label
            TextSearch.SetText(item, label)
