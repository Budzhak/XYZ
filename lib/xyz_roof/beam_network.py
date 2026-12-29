# -*- coding: utf-8 -*-
"""Read-only network candidates for the XYZ beam editor (Revit 2025).

Call discover() within a valid Revit API context. The returned rows contain
plain values, no live Revit objects. Connectivity never assigns a load.
"""
try:
    _text = unicode
except NameError:
    _text = str

_MAX_HOPS = 4
_MAX_NEIGHBORS = 36
_LAYERS = ('OST_DuctInsulations', 'OST_PipeInsulations', 'OST_DuctLinings')
_HOSTS = ('OST_DuctCurves', 'OST_DuctFitting', 'OST_DuctAccessory',
          'OST_PipeCurves', 'OST_PipeFitting', 'OST_PipeAccessory',
          'OST_FlexDuctCurves', 'OST_FlexPipeCurves')


def _api():
    # Keep module importable in a standalone WPF preview without RevitAPI.
    from . import frame_selection
    return frame_selection


def _eid(db, value):
    if hasattr(db.ElementId, 'InvalidElementId') and hasattr(db.ElementId.InvalidElementId, 'Value'):
        from System import Int64
        return db.ElementId(Int64(value))
    return db.ElementId(int(value))


def _param(owners, keys):
    for key in keys:
        for obj in owners:
            try:
                p = obj.LookupParameter(key)
                if p and p.HasValue:
                    try:
                        text = p.AsString()
                    except Exception:
                        text = None
                    s = (text or p.AsValueString() or u'').strip()
                    if s:
                        return u' '.join(s.split())
            except Exception:
                pass
    return u''


def _length(owners, keys, db):
    for key in keys:
        for obj in owners:
            try:
                p = obj.LookupParameter(key)
                if (p and p.HasValue and p.StorageType == db.StorageType.Double
                        and p.Definition.GetDataType().Equals(db.SpecTypeId.Length)
                        and p.AsDouble() > 0):
                    return p.AsDouble() * 304.8
            except Exception:
                pass
    return None


def _mm(n):
    return (u'%.1f' % n).rstrip('0').rstrip('.').replace('.', ',')


def _size(conn, db):
    try:
        if conn.Shape == db.ConnectorProfileType.Round:
            return u'Ø' + _mm(2.0 * conn.Radius * 304.8)
        return _mm(conn.Width * 304.8) + u'×' + _mm(conn.Height * 304.8)
    except Exception:
        return u''


def _dimensions(e, typ, ports, db, layer):
    owners = (e, typ)
    if layer:
        thick = getattr(e, 'Thickness', None)
        if thick and thick > 0:
            return u'Толщина %s мм' % _mm(thick * 304.8)
        return _param(owners, (u'Толщина изоляции', u'Толщина', 'Thickness'))
    length = None
    curve = getattr(getattr(e, 'Location', None), 'Curve', None)
    if curve is not None:
        length = curve.Length * 304.8
    if not length:
        length = _length(owners, (u'ADSK_Размер_Длина', u'Длина', 'Length'), db)
    w = _length(owners, (u'ADSK_Размер_Ширина', u'Ширина', 'Width'), db)
    h = _length(owners, (u'ADSK_Размер_Высота', u'Высота', 'Height'), db)
    values = []
    if length and w and h:
        values.append(u'×'.join(_mm(q) for q in (length, w, h)) + u' мм')
    else:
        if length:
            values.append(u'L %s мм' % _mm(length))
        if w and h:
            values.append(u'%s×%s мм' % (_mm(w), _mm(h)))
    sizes = []
    for c in ports:
        size = _size(c, db)
        if size and size not in sizes:
            sizes.append(size)
    if sizes:
        values.append(u'Патрубки ' + u', '.join(sizes) + u' мм')
    elif not values:
        values.append(_param(owners, (u'Размер', 'Size')))
    return u' · '.join(v for v in values if v)


def _run_length(doc, e, kind, layer, fs, kinds):
    """Centerline length for straight/flexible runs only, never for fittings."""
    try:
        if layer:
            e = doc.GetElement(e.HostElementId)
            kind = kinds.get(fs._id(e.Category.Id))
        if kind in ('OST_DuctCurves', 'OST_FlexDuctCurves', 'OST_PipeCurves', 'OST_FlexPipeCurves'):
            length = e.Location.Curve.Length * 304.8
            return length if length > 0 else None
    except Exception:
        pass
    return None


def _label(e, typ, layer):
    name = _param((e, typ), (u'ADSK_Наименование',))
    mark = _param((e, typ), (u'ADSK_Марка', u'Марка', 'Mark'))
    raw = getattr(e, 'Name', u'') or getattr(typ, 'FamilyName', u'')
    cat = getattr(e.Category, 'Name', u'')
    if layer:
        return u' · '.join(t for t in (cat, raw or name) if t)
    name = name or raw or cat
    if raw == name and raw.lower() in (u'стандарт', u'стандартное', 'standard', 'default'):
        name = getattr(typ, 'FamilyName', u'') or cat
    return u'%s · %s' % (name, mark) if mark and mark not in name else name


def _mass(e, typ, fs):
    notes = []
    kg = fs._mass_kg(e, typ, notes)
    if kg is not None:
        where = u'экземпляр' if fs._mass_kg(e, None) is not None else u'тип'
        return float(kg), u'Масса из параметра (%s)' % where
    if not notes:
        return None, u'Масса не найдена'
    # Keep reported numbers with their explicit warning, never infer kg.
    msg = notes[0].split(u'. ', 1)[-1].replace(u'Уточните массу вручную.', u'')
    return None, msg.strip().rstrip(u'.')


def _physical(c, db):
    return (c.ConnectorType in (db.ConnectorType.End, db.ConnectorType.Curve,
                                db.ConnectorType.Physical)
            and c.Domain in (db.Domain.DomainHvac, db.Domain.DomainPiping))


def _ports(e, db, errors):
    ports = []
    try:
        cm = getattr(e, 'ConnectorManager', None)
        if cm is None:
            cm = getattr(getattr(e, 'MEPModel', None), 'ConnectorManager', None)
        if cm is not None:
            for c in cm.Connectors:
                try:
                    if _physical(c, db):
                        ports.append(c)
                except Exception:
                    errors.add(u'патрубки')
    except Exception:
        errors.add(u'патрубки')
    return ports


def _neighbors(ports, db, errors):
    for c in ports:
        try:
            if not c.IsConnected:
                continue
            for other in c.AllRefs:
                try:
                    if (not _physical(other, db) or c.Domain != other.Domain
                            or not other.IsConnected or not c.IsConnectedTo(other)):
                        continue
                    owner = other.Owner
                    if owner is not None and not isinstance(owner, db.MEPSystem):
                        yield owner.Id
                except Exception:
                    errors.add(u'соединения')
        except Exception:
            errors.add(u'соединения')


def _layers(doc, e, kind, db, errors):
    if kind not in _HOSTS:
        return
    methods = ['GetInsulationIds']
    if 'Duct' in kind:
        methods.append('GetLiningIds')
    for method in methods:
        try:
            for eid in getattr(db.InsulationLiningBase, method)(doc, e.Id):
                yield eid
        except Exception as exc:
            # Several categories contain types that cannot host insulation.
            if type(exc).__name__ != 'ArgumentException':
                errors.add(u'изоляция')


def discover(doc, items, selected_only=False):
    """Return (rows, warning) for selected elements and nearby candidates.

    Multi-source BFS counts connector hops only. Add insulation as a leaf
    attached directly to its host. The 36-row neighbor cap includes layers.
    Skip nested components rather than counting them beside their assembly.
    """
    if doc is None or not items:
        return [], u'Для поиска выберите элементы в открытом проекте Revit.'
    try:
        fs = _api()
        db = fs.DB
    except Exception:
        return [], u'Поиск подключённых элементов доступен только в Revit.'
    if isinstance(items, dict):
        items = items.get('items') or []
    kinds = dict(fs._CATEGORIES)
    for k in _LAYERS:
        cat = getattr(db.BuiltInCategory, k, None)
        if cat is not None:
            kinds[int(cat)] = k
    selected, seen, errors = set(), set(), set()
    queue, rows = [], []
    for item in items:
        try:
            key = int(item['id'])
            if key not in selected:
                queue.append((_eid(db, key), 0, None, item.get('uid')))
                selected.add(key)
        except Exception:
            errors.add(u'идентификаторы')
    # Register all seeds before expansion so a selected neighbor stays a seed.
    seen.update(selected)
    index, count, nested = 0, 0, 0
    truncated = False
    while index < len(queue):
        eid, depth, via, uid = queue[index]
        index += 1
        if not selected_only and via is not None and count >= _MAX_NEIGHBORS:
            truncated = True
            break
        try:
            e = doc.GetElement(eid)
            if e is None or (uid and uid != e.UniqueId):
                errors.add(u'элементы выделения' if via is None else u'соседи')
                continue
            if getattr(e, 'SuperComponent', None) is not None:
                nested += 1
                continue
            kind = kinds.get(fs._id(e.Category.Id)) if e.Category else None
            if not kind or isinstance(e, db.ElementType):
                continue
            typ = doc.GetElement(e.GetTypeId())
            if fs._part_of_frame(e, typ):
                continue
            key = _text(fs._id(e.Id))
            layer = kind in _LAYERS or isinstance(e, db.InsulationLiningBase)
            ports = [] if layer else _ports(e, db, errors)
            name = _label(e, typ, layer)
            model = _param((e, typ), (u'ADSK_Марка', u'Модель', 'Model'))
            maker = _param((e, typ), (u'ADSK_Завод-изготовитель', u'Изготовитель',
                                      'Manufacturer'))
        except Exception:
            errors.add(u'свойства элементов')
            continue
        try:
            kg, mass = _mass(e, typ, fs)
        except Exception:
            kg, mass = None, u'Ошибка чтения массы'
            errors.add(u'масса')
        try:
            size = _dimensions(e, typ, ports, db, layer)
        except Exception:
            size = u''
            errors.add(u'размеры')
        length = _run_length(doc, e, kind, layer, fs, kinds)
        if length and layer:
            size += u' · По оси основы %s мм' % _mm(length)
        info = u' · '.join(v for v in (size, mass) if v)
        rows.append(dict(id=key, name=name, info=info, mass_kg=kg,
                         model=model, maker=maker, selected=via is None, via=via, run_mm=length))
        if via is not None:
            count += 1
        if layer:
            continue
        def add(ids, level):
            for entry in sorted(ids, key=fs._id):
                target = fs._id(entry)
                if target not in seen:
                    seen.add(target)
                    queue.append((entry, level, key, None))
        add(_layers(doc, e, kind, db, errors), depth)
        if not selected_only and depth < _MAX_HOPS:
            add(_neighbors(ports, db, errors), depth + 1)

    notes = [u'Воздуховоды и трубы · до 4 соединений · до 36 соседей с изоляцией.',
             u'Связь не означает передачу нагрузки.']
    if selected_only:
        notes = []
    if truncated:
        notes.append(u'Достигнут предел списка.')
    if nested:
        notes.append(u'Вложенные компоненты пропущены (%d).' % nested)
    if errors:
        notes.append(u'Прочитано не полностью — %s.' % u', '.join(sorted(errors)))
    return rows, u' '.join(notes)
