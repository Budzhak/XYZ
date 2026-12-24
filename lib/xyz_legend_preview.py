# -*- coding: utf-8 -*-
"""Read-only projections and vector sheet drawing for the legend dialog."""
from __future__ import division

from System.Globalization import CultureInfo
from System.Windows.Media import SolidColorBrush, Color
from System.Windows import (Point, Rect, FlowDirection, FontWeights, FontStyles,
                            FontStretches, TextAlignment, TextDecorations)
from System.Windows.Media import (DrawingGroup, DrawingImage, Geometry, Brushes,
                                  Pen, FontFamily, Typeface, FormattedText, Matrix,
                                  MatrixTransform)
from pyrevit import DB


def _edges(objects, local, model):
    for obj in objects:
        if obj.Visibility != DB.Visibility.Visible:
            continue
        if isinstance(obj, DB.GeometryInstance):
            nested = obj.GetSymbolGeometry() if local else obj.GetInstanceGeometry()
            for edge in _edges(nested, False, model):
                yield edge
        elif isinstance(obj, DB.Solid):
            if model.solver is not None:
                for face in obj.Faces:
                    if model.faces >= 16000:
                        model.partial = True
                        break
                    try:
                        model.mesh(face.Triangulate(), not isinstance(face, DB.PlanarFace))
                    except Exception:
                        model.partial = True
            for edge in obj.Edges:
                yield edge.Tessellate()
        elif isinstance(obj, DB.Curve):
            yield obj.Tessellate()
        elif isinstance(obj, DB.PolyLine):
            yield obj.GetCoordinates()
        elif isinstance(obj, DB.Mesh):
            if model.solver is not None:
                model.mesh(obj)
            for i in range(obj.NumTriangles):
                tri = obj.get_Triangle(i)
                yield [tri.get_Vertex(j) for j in (0, 1, 2, 0)]


def _project(x, y, z, cv):
    if cv == -8:
        return x, y
    if cv == -7:
        return x, z
    if cv == -6:
        return -x, z
    if cv == -10:
        return -y, z
    if cv == -9:
        return y, z
    return (x + y) * 0.707107, (y - x + 2 * z) * 0.408248


def _shape(paths, cv):
    lines, points = set(), []
    for path in paths:
        prev = None
        for p in path:
            x, y = _project(p[0], p[1], p[2], cv)
            pt = (round(x, 5), round(y, 5))
            if prev is not None and pt != prev:
                lines.add((min(prev, pt), max(prev, pt)))
                points.append(pt)
                points.append(prev)
            prev = pt
    if not lines:
        return None
    xs, ys = zip(*points)
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    cx, cy = min(xs) + w / 2, min(ys) + h / 2
    path = ' '.join('M%.5f,%.5fL%.5f,%.5f' % (a - cx, cy - b, c - cx, cy - d)
                    for (a, b), (c, d) in lines)
    geo = Geometry.Parse(path)
    geo.Freeze()
    return w, h, geo


def _projection_type():
    """Compile in memory once per source revision, using pyRevit's own compiler."""
    import os
    import clr
    from System import Array, String, AppDomain, Object
    from System.IO import File
    from System.Reflection import Assembly
    path = os.path.join(os.path.dirname(__file__), 'xyz_legend_hlr.cs')
    name = 'XYZLegendHLR_' + str(File.GetLastWriteTimeUtc(path).Ticks)
    for asm in AppDomain.CurrentDomain.GetAssemblies():
        if asm.GetName().Name == name:
            return clr.GetPythonType(asm.GetType('LegendProjection', True))
    clr.AddReference('pyRevitLabs.Common')
    from pyRevitLabs.Common import CodeCompiler
    refs = [clr.GetClrType(Object).Assembly.Location]
    if 'CoreLib' in refs[0]:
        refs += [Assembly.Load(n).Location for n in ('System.Runtime', 'System.Collections')]
    strings = Array[String]
    asm, messages = CodeCompiler.CompileCSharpToAssembly(
        strings([path]), name, strings(refs), strings([]), False)
    if asm is None:
        raise ValueError('\n'.join(messages))
    return clr.GetPythonType(asm.GetType('LegendProjection', True))


class _Model(object):
    """Read each sample once, retaining numeric geometry only."""
    def __init__(self, objects, engine, local=False):
        self.paths = []
        self.solver = engine() if engine else None
        self.partial = False
        self.faces = 0
        count = 0
        for edge in _edges(objects, local, self):
            path = [(p.X, p.Y, p.Z) for p in edge]
            self.paths.append(path)
            if self.solver is not None:
                for a, b in zip(path, path[1:]):
                    self.solver.Edge(*(a+b))
            count += len(path)
            if count >= 12000:
                self.partial = True
                break

    def mesh(self, mesh, curved=False):
        add = self.solver.CurvedFace if curved else self.solver.Face
        for i in range(mesh.NumTriangles):
            if self.faces >= 16000:
                self.partial = True
                break
            tri = mesh.get_Triangle(i)
            a, b, c = [tri.get_Vertex(j) for j in (0, 1, 2)]
            add(a.X, a.Y, a.Z, b.X, b.Y, b.Z, c.X, c.Y, c.Z)
            self.faces += 1

    def shape(self, cv, hidden):
        fallback = False
        if hidden and self.faces:
            values = self.solver.Visible(cv)
            segments = (((values[i], values[i+1], 0), (values[i+2], values[i+3], 0))
                        for i in xrange(0, len(values), 4))
            shape = _shape(segments, -8)
            if shape:
                return shape, self.partial, False
            fallback = True
        elif hidden:
            fallback = True
        return _shape(self.paths, cv), self.partial, fallback


class Projections(object):
    """Cache numeric vertices and frozen outlines only for the lifetime of the dialog."""
    def __init__(self, doc):
        self.doc = doc
        self.models, self.shapes = {}, {}
        self.references = None
        self.engine = None
        self.error = None

    def index_components(self):
        self.references = {}
        col = DB.FilteredElementCollector(self.doc).OfCategory(DB.BuiltInCategory.OST_LegendComponents)
        for c in col.WhereElementIsNotElementType():
            try:
                view = self.doc.GetElement(c.OwnerViewId)
                typ = c.get_Parameter(DB.BuiltInParameter.LEGEND_COMPONENT).AsElementId()
                cv = c.get_Parameter(DB.BuiltInParameter.LEGEND_COMPONENT_VIEW).AsInteger()
                key = (typ.Value if hasattr(typ, 'Value') else typ.IntegerValue, unicode(view.DetailLevel), cv)
                self.references.setdefault(key, c)
            except Exception:
                continue

    def reference(self, component, hidden):
        opts = DB.Options()
        opts.View = self.doc.GetElement(component.OwnerViewId)
        model = _Model(component.get_Geometry(opts), self.engine if hidden else None)
        if model.partial or (hidden and not model.faces):
            return None
        shape, partial, fallback = model.shape(-8, hidden)
        if fallback:
            return None
        return shape

    def get(self, row, detail, cv, style):
        hidden = style != 'Wireframe'
        key = (row['type_id'], row.get('sample_id'), detail)
        sid = (key, cv, hidden)
        if sid in self.shapes:
            return self.shapes[sid]
        if hidden and self.engine is None and self.error is None:
            try:
                self.engine = _projection_type()
            except Exception as ex:
                self.error = unicode(ex)
        if self.references is None:
            self.index_components()
        ref = self.references.get((row['type_id'], detail, cv))
        if ref is not None:
            try:
                shape = self.reference(ref, hidden)
                if shape:
                    self.shapes[sid] = shape, False, False
                    return self.shapes[sid]
            except Exception:
                pass
        model = self.models.get(key)
        if model is None or (hidden and self.engine and model.solver is None):
            try:
                opts = DB.Options()
                opts.DetailLevel = getattr(DB.ViewDetailLevel, detail)
                el = self.doc.GetElement(DB.ElementId(row['sample_id']))
                model = _Model(el.get_Geometry(opts), self.engine if hidden else None, True)
                self.models[key] = model
            except Exception:
                if model is None:
                    model = _Model([], None)
        if not model.paths and ref is not None and hidden:
            try:
                self.shapes[sid] = self.reference(ref, False), False, True
                return self.shapes[sid]
            except Exception:
                pass
        self.shapes[sid] = model.shape(cv, hidden)
        return self.shapes[sid]


def system_outline(cv, wire=False, rect=False, flex=False):
    if rect:
        if cv == -3:
            path = ('M-1.591,-0.025 L-1.591,-0.975 -0.53,-1.325 1.591,-0.025 '
                    '1.591,0.975 0.53,1.325 Z M-1.591,-0.975 L0.53,0.325 1.591,-0.025 M0.53,0.325 V1.325')
            if wire:
                path += ' M-1.591,-0.025 L-0.53,-0.375 1.591,0.975 M-0.53,-0.375 V-1.325'
            return 3.182, 2.65, Geometry.Parse(path)
        w, h = ((1.5, 1.) if cv in (-9,-10) else (3., 1.5 if cv == -8 else 1.))
        return w,h,Geometry.Parse('M%f,%f h%f v%f h%f Z' % (-w/2,-h/2,w,h,-w))
    # Ось компонента Revit (3 фута) проецируется под 30°. Сначала строим
    # цилиндр вдоль X, чтобы обе образующие касались эллипсов точно в полюсах.
    if cv == -3:
        path = ('M1.22474487,-0.75 A0.43301270,0.75 0 0,1 1.22474487,0.75 '
                'A0.43301270,0.75 0 0,1 1.22474487,-0.75 '
                'H-1.22474487 A0.43301270,0.75 0 0,0 -1.22474487,0.75 H1.22474487')
        if wire:
            path += ' M-1.22474487,-0.75 A0.43301270,0.75 0 0,1 -1.22474487,0.75'
        if flex:
            path += ''.join(' M%f,-0.75 a0.433,0.75 0 0,0 0,1.5' % (i * 0.245) for i in range(-4,5))
        shape = Geometry.Parse(path).Clone()
        shape.Transform = MatrixTransform(Matrix(0.866025404, 0.5, -0.5, 0.866025404, 0, 0))
        shape.Freeze()
        return 3.18198052, 2.59390031, shape
    elif cv in (-9, -10):
        path = 'M0.75,0 A0.75,0.75 0 1,1 -0.75,0 A0.75,0.75 0 1,1 0.75,0'
        w = h = 1.5
    else:
        path = 'M-1.5,-0.75 H1.5 V0.75 H-1.5 Z'
        w, h = 3.0, 1.5
        if flex:
            path += ''.join(' M%f,-0.75 v1.5' % (i * 0.25) for i in range(-5,6))
    return w, h, Geometry.Parse(path)


class Sheet(object):
    """One unit in layout is one model foot, Y points up. Draw at 5 DIP per paper mm."""
    def __init__(self, cache, options, style):
        self.cache = cache
        self.detail = options['detail']
        self.style = options.get('display_style', 'HLR')
        self.fallback = 0
        self.f = 5.0 * 304.8 / options['scale']
        self.face = Typeface(FontFamily(style.get('font') or 'Arial'),
                             FontStyles.Italic if style.get('italic') else FontStyles.Normal,
                             FontWeights.Bold if style.get('bold') else FontWeights.Normal,
                             FontStretches.Normal)
        # Revit specifies the height of capitals on paper. WPF expects an em size.
        self.em = 5.0 * (style.get('size') or 2.5) / (self.face.CapsHeight or 0.75)
        self.stretch = style.get('width_scale') or 1.0
        # GOST Common: measured against single and multi-line Revit TextNotes.
        self.line_height = None
        if (style.get('font') or '').strip().lower() == 'gost common':
            self.stretch *= 1.01
            self.line_height = 5.0 * (style.get('size') or 2.5) * 1.6933
        self.underline = style.get('underline')
        self.color = SolidColorBrush(Color.FromRgb(*style.get('color', (0, 0, 0))))
        self.frame = Pen(self.color, 0.9) if style.get('box') else None
        self.margin = 5.0 * (style.get('border_mm') or 0.0) if self.frame else 0.0
        self.frame_inset_mm = self.margin / 5.0 + 0.25 if self.frame else 0.0
        self.background = Brushes.White if style.get('bg') else None
        self.ink = Pen(Brushes.Black, 1.0)
        self.group = DrawingGroup()
        self.dc = self.group.Open()
        self.anchors = []
        self.row_boxes = []
        self.missing = self.partial = 0

    def point(self, x, y):
        return Point(x * self.f, -y * self.f)

    def register_row(self, keys, x, y, width, height):
        pt = self.point(x, y)
        self.row_boxes.append((keys, pt.X, pt.Y, width * self.f, height * self.f))

    def line(self, x, y, x1, y1):
        self.dc.DrawLine(self.ink, self.point(x, y), self.point(x1, y1))

    def polyline(self, pts):
        for a, b in zip(pts, pts[1:]):
            self.line(a[0], a[1], b[0], b[1])

    def swatch(self, rgb, kind, x, y, radius):
        brush = SolidColorBrush(Color.FromRgb(*rgb))
        p, r = self.point(x, y), radius * self.f
        if kind == 'circle':
            self.dc.DrawEllipse(brush, None, p, r, r)
        else:
            self.dc.DrawRectangle(brush, None, Rect(p.X - r, p.Y - r, 2 * r, 2 * r))

    def segment(self, seg):
        if len(seg) == 2:
            return self.line(*(seg[0] + seg[1]))
        a, b, c = [self.point(x, y) for x, y in seg]
        r = max(abs(a.X - c.X), abs(a.Y - c.Y))
        sweep = int((b.X - a.X) * (c.Y - a.Y) > (b.Y - a.Y) * (c.X - a.X))
        g = Geometry.Parse('M%f,%f A%f,%f 0 0,%d %f,%f' % (a.X, a.Y, r, r, sweep, c.X, c.Y))
        self.dc.DrawGeometry(None, self.ink, g)

    def insulation(self, border, edges, layers):
        from xyz_fill_preview import _lines
        pts = [self.point(x,y) for x,y in border]
        geom = Geometry.Parse('M' + ' L'.join('%f,%f' % (p.X,p.Y) for p in pts) + ' Z')
        b = geom.Bounds
        self.dc.PushClip(geom)
        try:
            for pid,rgb,label in reversed(layers):
                fp = self.cache.doc.GetElement(DB.ElementId(pid)).GetFillPattern()
                brush = SolidColorBrush(Color.FromRgb(*rgb))
                if fp.IsSolidFill:
                    self.dc.DrawRectangle(brush, None, b)
                    continue
                grids = [(g.Angle, g.Offset, g.Shift, g.Origin.U, g.Origin.V, list(g.GetSegments()))
                         for g in fp.GetFillGrids()]
                pen = Pen(brush, 0.85)
                for x,y,u,v in _lines(grids, False, b.Width, b.Height):
                    self.dc.DrawLine(pen,Point(b.X+x,b.Y+y), Point(b.X+u,b.Y+v))
        finally:
            self.dc.Pop()
        self.dc.DrawGeometry(None,self.ink,geom)
        for path in edges:
            for a,b in zip(path,path[1:]):
                self.line(a[0],a[1],b[0],b[1])

    def component(self, row, cv):
        if row.get('rgb'):
            return system_outline(cv, self.style == 'Wireframe', row.get('rect')) + (SolidColorBrush(Color.FromRgb(*row['rgb'])),)
        if row.get('cat_id') in (int(DB.BuiltInCategory.OST_FlexDuctCurves), int(DB.BuiltInCategory.OST_FlexPipeCurves)):
            self.partial += 1
            return system_outline(cv, self.style == 'Wireframe', row.get('rect'), True)
        shape, partial, fallback = self.cache.get(row, self.detail, cv, self.style)
        if shape is None:
            self.missing += 1
            return 65.0 / self.f, 24.0 / self.f, None
        if partial:
            self.partial += 1
        if fallback:
            self.fallback += 1
        return shape

    def draw_component(self, component, x, y):
        p = self.point(x, y)
        if component[2] is None:
            label = self.label(u'нет контура', 10.0, Brushes.SlateGray)
            self.dc.DrawText(label, Point(p.X - label.Width / 2, p.Y - label.Height / 2))
            return
        f = self.f
        self.dc.PushTransform(MatrixTransform(Matrix(f, 0, 0, f, p.X, p.Y)))
        brush = component[3] if len(component) > 3 else Brushes.Black
        self.dc.DrawGeometry(None, Pen(brush, 0.9 / f), component[2])
        self.dc.Pop()

    def label(self, value, em, brush):
        return FormattedText(value, CultureInfo.CurrentCulture, FlowDirection.LeftToRight,
                             self.face, em, brush, 1.0)

    def measure(self, note):
        label = self.label(note.text, self.em, self.color)
        label.MaxTextWidth = max(1.0, note.w_model * self.f / self.stretch)
        if self.line_height:
            label.LineHeight = self.line_height
        if self.underline:
            label.SetTextDecorations(TextDecorations.Underline)
        note.label = label
        if note.align is not None:
            label.TextAlignment = TextAlignment.Center
        margin = self.margin / self.f
        return -margin, -label.Height / self.f - margin, note.w_model + margin, margin

    def text(self, note, x, y):
        p = self.point(x, y)
        if self.frame or self.background:
            gap = self.margin
            self.dc.DrawRectangle(self.background, self.frame,
                                  Rect(p.X - gap, p.Y - gap, note.w_model * self.f + 2 * gap,
                                       note.label.Height + 2 * gap))
        self.dc.PushTransform(MatrixTransform(Matrix(self.stretch, 0, 0, 1, p.X, p.Y)))
        self.dc.DrawText(note.label, Point(0, 0))
        self.dc.Pop()

    def finish(self, width, height):
        self.dc.Close()
        page = DrawingGroup()
        with_bg = page.Open()
        with_bg.DrawRectangle(Brushes.White, None, Rect(-24, -24, width * self.f + 48, height * self.f + 48))
        with_bg.DrawDrawing(self.group)
        with_bg.Close()
        # DrawingImage measures from the actual drawing bounds, including the paper margin.
        b = page.Bounds
        self.row_boxes = [(keys, x - b.X, y - b.Y, w, h)
                          for keys, x, y, w, h in self.row_boxes]
        self.anchors = [Point(pt.X - b.X, pt.Y - b.Y) for pt in self.anchors]
        image = DrawingImage(page)
        image.Freeze()
        return image
