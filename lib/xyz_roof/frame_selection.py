# -*- coding: utf-8 -*-
"""Снимок выделения без транзакций. Геометрия в мм, начало в футах Revit."""
from __future__ import unicode_literals

import heapq
import math
import re

from Autodesk.Revit import DB

try:
    _text = unicode
except NameError:
    _text = str

_MM = 304.8
_MAX_FACES = 30000
_KINDS = {
    'OST_MechanicalEquipment': 'Оборудование',
    'OST_DuctCurves': 'Воздуховод',
    'OST_FlexDuctCurves': 'Гибкий воздуховод',
    'OST_DuctAccessory': 'Арматура воздуховода',
    'OST_DuctFitting': 'Фасонная деталь воздуховода',
    'OST_DuctTerminal': 'Воздухораспределитель',
    'OST_PipeCurves': 'Труба',
    'OST_FlexPipeCurves': 'Гибкая труба',
    'OST_PipeAccessory': 'Арматура трубы',
    'OST_PipeFitting': 'Фасонная деталь трубы',
    'OST_CableTray': 'Кабельный лоток',
    'OST_CableTrayFitting': 'Фасонная деталь лотка',
    'OST_Conduit': 'Короб',
    'OST_ConduitFitting': 'Фасонная деталь короба',
    'OST_ElectricalEquipment': 'Электрооборудование',
}
_EQUIPMENT = ('OST_MechanicalEquipment', 'OST_ElectricalEquipment')
_CATEGORIES = dict((int(getattr(DB.BuiltInCategory, k)), k)
                   for k in _KINDS if hasattr(DB.BuiltInCategory, k))
_MASS = re.compile(r'^(?:(?:adsk|db)[_ ])?(?:масса|вес|mass|weight|(?:net|unit)\s+weight)(?: оборудования)?'
                   r'(?:[\s,_\[(]*(кг|kg)\s*[\])]?)?$', re.I)
_KG = re.compile(r'^\s*(\d+(?:[.,]\d+)?)\s*(кг|kg)?\s*$', re.I)


def _id(eid):
    return int(eid.Value if hasattr(eid, 'Value') else eid.IntegerValue)


def _is_frame(typ):
    family = getattr(typ, 'FamilyName', '') or ''
    return family.strip().lower().startswith(('db_termoclip_рама кровельная', 'db_рама xyz_'))


def _part_of_frame(element, typ):
    while element is not None:
        if _is_frame(typ):
            return True
        element = getattr(element, 'SuperComponent', None)
        if element is not None:
            typ = element.Symbol
    return False


def _mass_kg(element, typ, warnings=None):
    # Безразмерные числа участвуют только в проверке совпадения.
    found = []
    for owner, source in ((element, 'экземпляр'), (typ, 'тип')):
        if owner is None:
            continue
        for p in getattr(owner, 'Parameters', ()):
            try:
                name = p.Definition.Name.strip()
                match = _MASS.match(name)
                if not match or not p.HasValue:
                    continue
                units = bool(match.group(1))
                if p.StorageType == DB.StorageType.Double:
                    spec = p.Definition.GetDataType()
                    if spec.Equals(DB.SpecTypeId.Mass):
                        kg = DB.UnitUtils.ConvertFromInternalUnits(
                            p.AsDouble(), DB.UnitTypeId.Kilograms)
                        units = True
                    elif spec.Equals(DB.SpecTypeId.Number):
                        kg = p.AsDouble()
                    else:
                        continue
                elif p.StorageType == DB.StorageType.String:
                    value = _KG.match(p.AsString() or '')
                    if not value:
                        continue
                    units = units or bool(value.group(2))
                    kg = float(value.group(1).replace(',', '.'))
                elif p.StorageType == DB.StorageType.Integer:
                    kg = p.AsInteger()
                else:
                    continue
                if kg > 0 and not math.isinf(kg):
                    found.append((float(kg), units, name, source))
            except Exception:
                continue
    numbers = [v[0] for v in found]
    if numbers and max(numbers) - min(numbers) >= .0001:
        reason = 'Значения массы расходятся'
    elif found:
        for value, units, name, source in found:
            if units:
                return value
        reason = 'Не указаны единицы массы'
    else:
        reason = 'Масса не найдена'
    if warnings is not None:
        details = ', '.join('%s (%s) = %s %s' %
                           (name, source, ('%.10g' % value).replace('.', ','),
                            'кг' if units else 'без единиц')
                           for value, units, name, source in found)
        warnings.append('Элемент %s. %s. %sУточните массу вручную.' %
                        (_id(element.Id), reason, details + '. ' if details else ''))
    return None


def _axis(e):
    try:
        curve = e.Location.Curve
        v = curve.GetEndPoint(1).Subtract(curve.GetEndPoint(0))
        if math.hypot(v.X, v.Y) > 1e-8:
            return 1, math.atan2(v.Y, v.X)
    except AttributeError:
        pass
    except Exception:
        pass
    try:
        x = e.GetTransform().BasisX
        if math.hypot(x.X, x.Y) > 1e-8:
            return 2, math.atan2(x.Y, x.X)
    except Exception:
        pass
    return 3, 0.0


def _geometry(geo, tr, errors):
    for obj in geo:
        try:
            if isinstance(obj, DB.GeometryInstance):
                if hasattr(obj, 'GetSymbolGeometryId'):
                    symbol_id = obj.GetSymbolGeometryId().SymbolId
                    if _is_frame(obj.GetDocument().GetElement(symbol_id)):
                        continue
                nested = tr.Multiply(obj.Transform)
                for child in _geometry(obj.GetSymbolGeometry(), nested, errors):
                    yield child
            elif isinstance(obj, DB.Solid) and obj.Faces.Size:
                for face in obj.Faces:
                    try:
                        yield face.Triangulate(0.35), tr
                    except Exception:
                        errors.append(1)
            elif isinstance(obj, DB.Mesh):
                yield obj, tr
        except Exception:
            errors.append(1)


def _area2(a, b, c):
    x, y, z = b[0]-a[0], b[1]-a[1], b[2]-a[2]
    u, v, w = c[0]-a[0], c[1]-a[1], c[2]-a[2]
    return (y*w-z*v)**2 + (z*u-x*w)**2 + (x*v-y*u)**2


def _read_mesh(e, options, angle, limit, warnings):
    # Габарит по всем точкам. В большое превью в первую очередь попадают
    # наружные панели, затем детали меньшей площади.
    co, si = math.cos(angle), math.sin(angle)
    lo, hi = [float('inf')] * 3, [-float('inf')] * 3
    heap, errors, count = [], [], 0
    for mesh, tr in _geometry(e.get_Geometry(options), DB.Transform.Identity, errors):
        try:
            if mesh.NumTriangles == 0:
                continue
            points = []
            for vertex in mesh.Vertices:
                q = tr.OfPoint(vertex)
                xyz = (q.X*co+q.Y*si, q.Y*co-q.X*si, q.Z)
                points.append(xyz)
                for j in (0, 1, 2):
                    if xyz[j] < lo[j]:
                        lo[j] = xyz[j]
                    if xyz[j] > hi[j]:
                        hi[j] = xyz[j]
            flip = tr.HasReflection
            for i in range(mesh.NumTriangles):
                tri = mesh.get_Triangle(i)
                a, b, c = (points[tri.get_Index(j)] for j in (0, 1, 2))
                area = _area2(a, b, c)
                if area <= 0:
                    continue
                count += 1
                entry = (area, count, (a, c, b) if flip else (a, b, c))
                if len(heap) < limit:
                    heapq.heappush(heap, entry)
                elif area > heap[0][0]:
                    heapq.heapreplace(heap, entry)
        except Exception:
            errors.append(1)
    if errors:
        warnings.append('Элемент %s. Часть геометрии не прочитана, проверьте размеры.' % _id(e.Id))
    if count > limit:
        warnings.append('Элемент %s. Для показа оставлено %d из %d граней.' %
                        (_id(e.Id), limit, count))
    return lo + hi, [h[2] for h in heap]


def _options():
    opt = DB.Options()
    opt.DetailLevel = DB.ViewDetailLevel.Fine
    opt.IncludeNonVisibleObjects = False
    opt.ComputeReferences = False
    return opt


def read_selection(doc, ids):
    """Начало в центре низа общего габарита. Поворот от X проекта в радианах."""
    items, warnings, candidates, seen = [], [], [], set()
    result = dict(items=items, warnings=warnings, origin=(0., 0., 0.), angle=0.)
    for eid in ids:
        try:
            e = doc.GetElement(eid)
            key = _id(e.Id)
            if key in seen:
                continue
            seen.add(key)
            cat = e.Category
            kind = _CATEGORIES.get(_id(cat.Id)) if cat else None
            if not kind or isinstance(e, DB.ElementType):
                warnings.append('Пропущен %s (%s).' % (key, cat.Name if cat else 'без категории'))
                continue
            typ = doc.GetElement(e.GetTypeId())
            if _part_of_frame(e, typ):
                warnings.append('Пропущен %s. Рама или её деталь.' % key)
                continue
            family = getattr(typ, 'FamilyName', '') or ''
            name = ('%s %s' % (family, e.Name)).strip()
            equip = kind in _EQUIPMENT
            priority, angle = _axis(e)
            try:uid=e.UniqueId or ''
            except Exception:uid=''
            candidates.append((0 if equip else priority, angle, e, typ,
                               dict(id=key, uid=uid, name=name, kind=_KINDS[kind], equipment=equip)))
        except Exception as exc:
            warnings.append('Не прочитан элемент %s (%s).' % (eid, exc))
    if not candidates:
        return result
    opt = _options()
    limit = max(1, min(12000, _MAX_FACES // len(candidates)))
    angle = 0.
    for priority, direction, e, typ, info in sorted(candidates, key=lambda x: x[0]):
        try:
            if not items:
                angle = direction
            box, triangles = _read_mesh(e, opt, angle, limit, warnings)
            if not triangles:
                warnings.append('Пропущен %s. Нет физической геометрии.' % info['id'])
                continue
            if not items and priority != 1 and box[4]-box[1] > box[3]-box[0]:
                angle += math.pi / 2
                box = [box[1], -box[3], box[2], box[4], -box[0], box[5]]
                triangles = [tuple((y, -x, z) for x, y, z in tri) for tri in triangles]
            kg = _mass_kg(e, typ, warnings)
            info.update(triangles=triangles, bounds=box, mass_kg=kg)
            items.append(info)
        except Exception as exc:
            warnings.append('Пропущен %s (%s).' % (info['id'], exc))
    if not items:
        return result
    # У трассы длинная сторона вентилятора может идти поперёк воздуховода.
    # Выбираем длинную сторону всей сборки, сохраняя инвариант мировых точек.
    if len(items) > 1:
        span = [max(i['bounds'][k+3] for i in items) - min(i['bounds'][k] for i in items)
                for k in (0, 1)]
        if span[1] > span[0]:
            angle += math.pi / 2.
            for info in items:
                b = info['bounds']
                info['bounds'] = [b[1],-b[3],b[2],b[4],-b[0],b[5]]
                info['triangles'] = [tuple((y,-x,z) for x,y,z in tri)
                                     for tri in info['triangles']]
    x, y = [(min(it['bounds'][i] for it in items) +
             max(it['bounds'][i+3] for it in items)) * .5 for i in (0, 1)]
    z = min(it['bounds'][2] for it in items)
    co, si = math.cos(angle), math.sin(angle)
    result.update(origin=(x*co-y*si, x*si+y*co, z), angle=angle)

    def local(q):
        return ((q[0]-x)*_MM, (q[1]-y)*_MM, (q[2]-z)*_MM)

    for info in items:
        box = info['bounds']
        info['bounds'] = local(box[:3]) + local(box[3:])
        info['triangles'] = [tuple(local(p) for p in tri) for tri in info['triangles']]
    return result


def roof_gap_mm(doc, origin):
    """Только горизонтальная верхняя грань реальной кровли текущего файла."""
    x, y, z = origin
    nearest, horizontal = None, False
    try:
        column = DB.Outline(DB.XYZ(x-.001, y-.001, z-1000.), DB.XYZ(x+.001, y+.001, z+.001))
        roofs = (DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_Roofs)
                 .WhereElementIsNotElementType().WherePasses(DB.BoundingBoxIntersectsFilter(column)))
        ray = DB.Line.CreateBound(DB.XYZ(x, y, z+.01), DB.XYZ(x, y, z-1000.))
        options = _options()
        query = DB.SolidCurveIntersectionOptions()
        for roof in roofs:
            for solid in roof.get_Geometry(options):
                if not isinstance(solid, DB.Solid) or not solid.Faces.Size:
                    continue
                hits = solid.IntersectWithCurve(ray, query)
                for i in range(hits.SegmentCount):
                    segment = hits.GetCurveSegment(i)
                    top = max((segment.GetEndPoint(j) for j in (0, 1)), key=lambda p: p.Z)
                    gap = z - top.Z
                    if gap < -1e-7:
                        return None
                    if nearest is not None and gap >= nearest:
                        continue
                    nearest, horizontal = gap, False
                    for face in solid.Faces:
                        if isinstance(face, DB.PlanarFace) and face.FaceNormal.Z > 1.-1e-9:
                            hit = face.Project(top)
                            if hit is not None and hit.Distance < 1e-7:
                                horizontal = True
                                break
    except Exception:
        return None
    return max(0., nearest)*_MM if horizontal else None
