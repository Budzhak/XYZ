# -*- coding: utf-8 -*-
"""Probe a few wall and floor sections in the host and its loaded links.

All public coordinates in world mm. Only solid intersections produce a
dimension. A bounding box is never treated as a face or a support.
"""
from __future__ import unicode_literals

_MM = 304.8
_MARGIN = 250./_MM
_REACH = 6000.
_LIMIT = 24
_TOL = .5


def _point(axis, s, x, z):
    return (s, x, z) if axis == 0 else (x, s, z)


def _probes(axis, stations, low, high, z, top):
    walls, floors = [], []
    for s in stations:
        walls.append((_point(axis, s, low-_REACH, z), _point(axis, s, high+_REACH, z)))
        for x in (low, (low+high)*.5, high):
            floors.append((_point(axis, s, x, top-1.), _point(axis, s, x, top+_REACH)))
    return walls, floors


def _resolve(walls, floors, low, high, top, notes):
    """Keep only opposite faces present at every sampled beam station."""
    result = dict(low=None, high=None, slab=None, notes=notes)
    ends = []
    for segments in walls:
        if any(b > low+_TOL and a < high-_TOL for a, b in segments):
            notes.append('Стена пересекает габарит на уровне балки.')
            break
        left = [b for a, b in segments if b <= low+_TOL]
        right = [a for a, b in segments if a >= high-_TOL]
        if not left or not right:
            notes.append('На части осей нет пары стен в пределах 6 м.' if ends else
                         'Пара стен не подтверждена на всех осях в пределах 6 м.')
            break
        ends.append((max(left), min(right)))
    if walls and len(ends) == len(walls):
        l, r = zip(*ends)
        if max(l)-min(l) <= _TOL and max(r)-min(r) <= _TOL:
            result.update(low=max(l), high=min(r))
        else:
            notes.append('Грани стен на осях расходятся. Уточните пролёты.')
    if floors:
        levels = [min(a for a, b in segments) for segments in floors if segments]
        if levels and min(levels) < top-.01:
            notes.append('Верх габарита попал внутрь перекрытия.')
        elif len(levels) != len(floors):
            notes.append('Низ перекрытия не подтверждён на всех вертикалях в пределах 6 м.')
        elif max(levels)-min(levels) > _TOL:
            notes.append('Низ перекрытия на вертикалях имеет разные отметки.')
        else:
            result['slab'] = min(levels)
    return result


def _objects(doc, db, notes):
    yield doc, db.Transform.Identity
    skipped = 0
    for link in db.FilteredElementCollector(doc).OfClass(db.RevitLinkInstance):
        try:
            linked = link.GetLinkDocument()
            if linked is not None:
                yield linked, link.GetTotalTransform()
                continue
        except Exception:
            pass
        skipped += 1
    if skipped:
        notes.append('Недоступно связей — %d.' % skipped)


def _limits(points):
    axes = list(zip(*[(p.X, p.Y, p.Z) for p in points]))
    return [min(a)-_MARGIN for a in axes], [max(a)+_MARGIN for a in axes]


def _intersects(bounds, limits):
    # Revit Element.get_BoundingBox(None) is aligned with the document axes.
    if not bounds:
        return True
    lo, hi = limits
    a, b = bounds.Min, bounds.Max
    return (lo[0] <= b.X and lo[1] <= b.Y and lo[2] <= b.Z and
            hi[0] >= a.X and hi[1] >= a.Y and hi[2] >= a.Z)


def _walk(db, geo, tr):
    for obj in geo:
        if isinstance(obj, db.GeometryInstance):
            child = tr.Multiply(obj.Transform)
            for entry in _walk(db, obj.GetSymbolGeometry(), child):
                yield entry
        elif isinstance(obj, db.Solid) and obj.Faces.Size:
            yield obj, tr
        elif isinstance(obj, db.Mesh) and obj.NumTriangles:
            yield obj, tr


def _coordinate(p, axis):
    return (p.X, p.Y, p.Z)[axis]*_MM


def _mesh_blockers(mesh, tr, probes, active, uncertain):
    """Keep possible obstructions, never take a mesh box for the soffit."""
    if mesh.NumTriangles > 40000:
        raise ValueError('mesh limit')
    pts = [tr.OfPoint(v) for v in mesh.Vertices]
    axes = list(zip(*[(p.X*_MM, p.Y*_MM, p.Z*_MM) for p in pts]))
    x, y, z = [(min(a)-_TOL, max(a)+_TOL) for a in axes]
    for i in active:
        start, end = probes[i]
        if (x[0] <= start[0] <= x[1] and y[0] <= start[1] <= y[1]
                and z[1] >= start[2] and z[0] <= end[2]):
            uncertain[i] = min(uncertain.get(i, float('inf')), z[0])


def _trace(db, docs, category, probes, axis, options, intersection):
    lines = [db.Line.CreateBound(db.XYZ(*(v/_MM for v in a)), db.XYZ(*(v/_MM for v in b)))
             for a, b in probes]
    hits = [[] for _ in probes]
    uncertain = {}
    remaining = 120
    for doc, link in docs:
        inv = link.Inverse
        # Rigidly transform every end, including for mirrored/rotated links.
        local = [[inv.OfPoint(line.GetEndPoint(j)) for j in (0, 1)] for line in lines]
        lo, hi = _limits([p for pair in local for p in pair])
        bounds = [_limits(pair) for pair in local]
        outline = db.Outline(db.XYZ(*lo), db.XYZ(*hi))
        candidates = (db.FilteredElementCollector(doc).OfCategory(category)
                      .WhereElementIsNotElementType()
                      .WherePasses(db.BoundingBoxIntersectsFilter(outline)))
        for e in candidates:
            box = e.get_BoundingBox(None)
            active = [i for i, limits in enumerate(bounds) if _intersects(box, limits)]
            if not active:
                continue
            remaining -= 1
            if remaining < 0:
                raise ValueError('limit')
            geo = e.get_Geometry(options)
            if geo is None:
                raise ValueError('geometry')
            for solid, tr in _walk(db, geo, link):
                if isinstance(solid, db.Mesh):
                    if axis != 2:
                        raise ValueError('mesh')
                    _mesh_blockers(solid, tr, probes, active, uncertain)
                    continue
                inverse = tr.Inverse
                for i in active:
                    section = solid.IntersectWithCurve(lines[i].CreateTransformed(inverse), intersection)
                    try:
                        for k in range(section.SegmentCount):
                            seg = section.GetCurveSegment(k)
                            a, b = sorted(_coordinate(tr.OfPoint(seg.GetEndPoint(j)), axis)
                                          for j in (0, 1))
                            if b-a > .01:
                                hits[i].append((a, b))
                    finally:
                        section.Dispose()
    # IFC often represents the floor finish with meshes above the structural
    # slab. Reject only if a sampled ray could encounter a mesh first.
    for i, level in uncertain.items():
        if not hits[i] or level <= min(a for a, b in hits[i]):
            raise ValueError('mesh')
    return hits


def survey(doc, axis, stations, low, high, z, top):
    """Sample clear span and slab soffit. No Revit writes or inferred supports."""
    notes = []
    empty = dict(low=None, high=None, slab=None, notes=notes)
    try:
        stations = sorted(set(float(s) for s in stations))
        low, high, z, top = map(float, (low, high, z, top))
        if (doc is None or axis not in (0, 1) or not stations or low >= high or
                not all(abs(v) < float('inf') for v in stations+[low, high, z, top])):
            raise ValueError('input')
    except Exception:
        notes.append('Уточните оси, габарит и высоту для обмера.')
        return empty
    n = len(stations)
    if n > _LIMIT:
        stations = [stations[i*(n-1)//(_LIMIT-1)] for i in range(_LIMIT)]
        notes.append('Проверено осей выборочно — %d из %d.' % (_LIMIT, n))
    elif n == 1:
        notes.append('Обмер только по одной оси.')
    try:
        from . import frame_selection as fs
        db = fs.DB
        docs = list(_objects(doc, db, notes))
        options, intersection = fs._options(), db.SolidCurveIntersectionOptions()
        walls, floors = _probes(axis, stations, low, high, z, top)
    except Exception:
        notes.append('Обмер модели недоступен.')
        return empty
    checked = []
    try:
        for category, probes, direction, label in (
                (db.BuiltInCategory.OST_Walls, walls, 1-axis, 'стен'),
                (db.BuiltInCategory.OST_Floors, floors, 2, 'перекрытий')):
            try:
                checked.append(_trace(db, docs, category, probes, direction, options, intersection))
            except Exception as exc:
                reason = str(exc.args[0]) if isinstance(exc, ValueError) and exc.args else ''
                if reason.startswith('mesh'):
                    notes.append('Сетка IFC мешает подтвердить грани %s.' % label)
                elif reason == 'limit':
                    notes.append('Превышен лимит проверки %s. Сузьте выборку.' % label)
                else:
                    notes.append('Не удалось проверить все сечения %s.' % label)
                checked.append([])
    finally:
        intersection.Dispose()
        options.Dispose()
    return _resolve(checked[0], checked[1], low, high, top, notes)
