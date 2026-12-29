# -*- coding: utf-8 -*-
"""Read-only Revit snapshot for beam_network rows. World coordinates in mm.

No inferred thickness, joint, density or load. All fields are plain data.
"""
from __future__ import unicode_literals

import itertools
from . import beam_network as net

_MM = 304.8
_KINDS = {
    'OST_DuctCurves': 'duct', 'OST_FlexDuctCurves': 'flex',
    'OST_DuctFitting': 'fit', 'OST_DuctAccessory': 'accessory',
    'OST_MechanicalEquipment': 'equipment', 'OST_ElectricalEquipment': 'equipment',
    'OST_DuctInsulations': 'insulation', 'OST_DuctLinings': 'lining',
    'OST_PipeInsulations': 'insulation', 'OST_PipeCurves': 'pipe',
    'OST_FlexPipeCurves': 'pipe', 'OST_PipeAccessory': 'pipe', 'OST_PipeFitting': 'pipe',
}
_LAYERS = ('insulation', 'lining')
_CLEARANCE = ('maintenance space', 'maintanance space', 'maintenance zone', 'service space',
              'service clearance', 'зона обслужив', 'зона для обслужив', 'пространство для обслужив')
_JOINT = {'фланец': 'flange', 'фланцевое': 'flange', 'flanged': 'flange', 'flange': 'flange',
          'ниппель': 'nipple', 'ниппельное': 'nipple', 'nipple': 'nipple',
          'прямое': 'direct', 'direct': 'direct'}


def _kind(e, kinds):
    return kinds.get(_id(e.Category.Id), 'other') if e and e.Category else 'other'


def _id(key):
    return int(key.Value if hasattr(key, 'Value') else key.IntegerValue)


def _xyz(p):
    return [p.X*_MM, p.Y*_MM, p.Z*_MM]


def _corners(box, db, parent=None):
    tr = box.Transform
    if parent is not None:
        tr = parent.Multiply(tr)
    for x, y, z in itertools.product((box.Min.X, box.Max.X), (box.Min.Y, box.Max.Y),
                                     (box.Min.Z, box.Max.Z)):
        yield _xyz(tr.OfPoint(db.XYZ(x, y, z)))


def _solids(doc, geo, tr, db, cache, errors):
    for obj in geo:
        try:
            if not isinstance(obj, (db.GeometryInstance, db.Solid)):
                continue
            sid = obj.GraphicsStyleId
            key = _id(sid)
            if key not in cache:
                style = doc.GetElement(sid) if key >= 0 else None
                name = (getattr(style, 'Name', '') or '').lower().replace('_', ' ')
                cache[key] = any(s in name for s in _CLEARANCE)
            if cache[key]:
                continue
            if isinstance(obj, db.GeometryInstance):
                nested = tr.Multiply(obj.Transform)
                for p in _solids(doc, obj.GetSymbolGeometry(), nested, db, cache, errors):
                    yield p
            elif obj.Faces.Size:
                volume = abs(obj.Volume)
                if volume > 1.e-12:
                    yield volume, list(_corners(obj.GetBoundingBox(), db, tr))
        except Exception:
            errors.add('геометрия')


def _extent(points):
    axes = list(zip(*points))
    limits = [fn(a) for fn in (min, max) for a in axes]
    return limits, [(limits[i]+limits[i+3])*.5 for i in range(3)]


def _bounds(doc, e, fs, cache, errors, row):
    db = fs.DB
    try:
        solids = list(_solids(doc, e.get_Geometry(fs._options()), db.Transform.Identity,
                              db, cache, errors))
    except Exception:
        solids = []
    approx = not solids or 'геометрия' in errors
    if approx:
        errors.add('габарит ориентировочный')
        try:
            points = list(_corners(e.get_BoundingBox(None), db))
        except Exception:
            return
    else:
        points = [p for _, pts in solids for p in pts]
    row['approx_bounds'] = approx
    row['bounds_mm'], row['xyz'] = _extent(points)
    row['body_bounds_mm'], row['body_xyz'] = row['bounds_mm'], row['xyz']
    if not approx and row['kind'] == 'equipment' and len(solids) > 1:
        # A separate reference envelope for the probable casing. Never discard
        # pipes, wires and other protrusions from the full collision envelope.
        volume, main = max(solids, key=lambda s: s[0])
        if volume >= .90*sum(v for v, _ in solids):
            row['body_bounds_mm'], row['body_xyz'] = _extent(main)
            row['body_estimated'] = True


def _built(e, db, key):
    try:
        return e.get_Parameter(getattr(db.BuiltInParameter, key))
    except Exception:
        return None


def _measure(p, db, unit):
    # Do not silently interpret an ADSK number as a physical quantity.
    try:
        if p and p.HasValue and p.StorageType == db.StorageType.Double:
            target = getattr(db.UnitTypeId, unit)
            if db.UnitUtils.IsValidUnit(p.Definition.GetDataType(), target):
                v = db.UnitUtils.ConvertFromInternalUnits(p.AsDouble(), target)
                if 0. < v < float('inf'):
                    return float(v)
    except Exception:
        pass
    return None


def _value(owners, names, db, unit, errors):
    values = []
    for owner in owners:
        for key in names:
            try:
                value = _measure(owner.LookupParameter(key), db, unit)
                if value:
                    values.append(value)
            except Exception:
                continue
    if values and max(values)-min(values) > 1.e-7:
        errors.add('разные значения параметра «%s»' % names[0])
        return None
    return values[0] if values else None


def _description(e, typ):
    parts = []
    for obj, attr in ((typ, 'FamilyName'), (e, 'Name'), (typ, 'Name')):
        try:
            value = getattr(obj, attr, '')
            if value and value not in parts:
                parts.append(value)
        except Exception:
            pass
    for obj in (e, typ):
        for key in ('ADSK_Наименование', 'Описание', 'Description'):
            value = net._param((obj,), (key,))
            if value and value not in parts:
                parts.append(value)
    return ' · '.join(parts)


def _ports(e, db, kinds, errors):
    ports = []
    for c in net._ports(e, db, errors):
        try:
            if c.Domain != db.Domain.DomainHvac:
                continue
            p = dict(key=net._text(c.Id), xyz=_xyz(c.Origin), w=None, h=None, d=None,
                     other='', other_kind='', other_key='', joint='', shape='')
            ports.append(p)
            if c.Shape == db.ConnectorProfileType.Round:
                p.update(d=2.*c.Radius*_MM, shape='round')
            elif c.Shape == db.ConnectorProfileType.Rectangular:
                p.update(w=c.Width*_MM, h=c.Height*_MM, shape='rect')
            else:
                p['shape'] = 'oval' if c.Shape == db.ConnectorProfileType.Oval else 'unknown'
                errors.add('нестандартное сечение')
            try:
                p['joint'] = _JOINT.get((c.Description or '').strip().lower(), '')
            except Exception:
                pass
            if not c.IsConnected:
                continue
            refs = set()
            for other in c.AllRefs:
                try:
                    if not net._physical(other, db) or other.Domain != c.Domain:
                        continue
                    owner = other.Owner
                    if (not owner or isinstance(owner, (db.MEPSystem, db.InsulationLiningBase))
                            or _id(owner.Id) == _id(e.Id) or not other.IsConnected
                            or not c.IsConnectedTo(other)):
                        continue
                    kind = _kind(owner, kinds)
                    if kind not in _LAYERS:
                        refs.add((net._text(_id(owner.Id)), kind, net._text(other.Id)))
                except Exception:
                    errors.add('соединения')
            if len(refs) == 1:
                p['other'], p['other_kind'], p['other_key'] = refs.pop()
            elif len(refs) > 1:
                errors.add('несколько стыков на одном патрубке')
        except Exception:
            errors.add('патрубки')
    return sorted(ports, key=lambda p: p['key'])


def _read(doc, row, fs, kinds, cache, errors):
    db = fs.DB
    e = doc.GetElement(net._eid(db, row['id']))
    if not e:
        errors.add('элемент не найден')
        return
    kind = row['kind'] = _kind(e, kinds)
    typ = doc.GetElement(e.GetTypeId())
    owners = (e, typ)
    row['description'] = _description(e, typ)
    system = _built(e, db, 'RBS_SYSTEM_NAME_PARAM')
    row['system'] = (system.AsString() if system and system.HasValue else '') or ''
    _bounds(doc, e, fs, cache, errors, row)
    row['area_m2'] = _measure(_built(e, db, 'RBS_CURVE_SURFACE_AREA'), db, 'SquareMeters')
    if row['area_m2']:
        row['area_source'] = 'RBS_CURVE_SURFACE_AREA'
    if not row['area_m2']:
        row['area_m2'] = _value((e,), ('Площадь', 'Area'), db, 'SquareMeters', errors)
        if row['area_m2']:
            row['area_source'] = 'Площадь'
    for key in ('ADSK_Размер_Площадь', 'ADSK_Площадь поверхности', 'ADSK_Размер_Площадь поверхности',
                'ADSK_Площадь'):
        area = _value((e,), (key,), db, 'SquareMeters', errors)
        if area:
            row['adsk_area_m2'] = area
            if not row['area_m2'] and kind in ('duct', 'fit', 'flex'):
                row['area_m2'], row['area_source'] = area, key
                errors.add('Площадь по «%s». Проверьте запас.' % key)
            break
    row['density'] = _value(owners, ('Плотность материала', 'ADSK_Плотность', 'Material Density',
                                     'Плотность', 'Density'), db, 'KilogramsPerCubicMeter', errors)
    if kind in _LAYERS:
        try:
            thickness = float(e.Thickness)*_MM
            if 0. < thickness < float('inf'):
                row['thickness_mm'] = thickness
        except Exception:
            errors.add('толщина слоя')
        host = doc.GetElement(e.HostElementId)
        if host:
            row['host'] = net._text(_id(host.Id))
            row['host_kind'] = _kind(host, kinds)
            if not row['system']:
                p = _built(host, db, 'RBS_SYSTEM_NAME_PARAM')
                row['system'] = (p.AsString() if p and p.HasValue else '') or ''
        else:
            errors.add('основа изоляции не найдена')
    else:
        row['ports'] = _ports(e, db, kinds, errors)
        if kind in ('duct', 'fit', 'pipe'):
            row['thickness_mm'] = _value(owners, ('Толщина стенки', 'Толщина металла',
                'ADSK_Размер_Толщина стенки', 'Wall Thickness', 'Sheet Metal Thickness'),
                db, 'Millimeters', errors)


def enrich(doc, rows):
    """Return one independent, serializable row per source, even on partial reads."""
    cache, kinds, result = {}, {}, []
    fs = None
    if doc is not None:
        try:
            fs = net._api()
            kinds = dict((int(getattr(fs.DB.BuiltInCategory, k)), v)
                         for k, v in _KINDS.items() if hasattr(fs.DB.BuiltInCategory, k))
        except Exception:
            fs = None
    for source in rows or ():
        row, errors = dict(source or {}), set()
        row.update(id=net._text(row.get('id') or ''), via=net._text(row.get('via') or ''),
                   kind='other', system='', xyz=None, bounds_mm=None, approx_bounds=True,
                   body_bounds_mm=None, body_xyz=None, body_estimated=False,
                   host=None, host_kind='', area_m2=None, adsk_area_m2=None, area_source='', thickness_mm=None,
                   density=None, ports=[], description='', run_mm=row.get('run_mm'))
        if fs is None or not row['id']:
            errors.add('нет документа или идентификатора')
        else:
            try:
                _read(doc, row, fs, kinds, cache, errors)
            except Exception:
                errors.add('неполные данные элемента')
        row['warnings'] = list(row.get('warnings') or []) + sorted(errors)
        result.append(row)
    return result
