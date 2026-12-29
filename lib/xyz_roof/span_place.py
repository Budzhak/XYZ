# -*- coding: utf-8 -*-
"""Place the suspended frame draft. The caller owns an open TransactionGroup.

One DirectShape per kit item, including composite brackets. The live schedule
counts model elements. The member key survives reordering of the input list.
"""
from __future__ import unicode_literals

import math
import os
import tempfile
from contextlib import contextmanager

try:
    from Autodesk.Revit import DB
    from System import Guid, Int32
    from System.Collections.Generic import List
except ImportError:
    DB = None  # Geometry and descriptor tests run outside Revit.

_MM = 304.8
_APP = 'db.XYZ.Span.v1'
_STEEL = 'XYZ · Рама · Сталь'
_WARNING = 'Эскиз подвеса. Расчёт на момент создания в ведомости рамы.'
_MARK_GUID = '45bb969d-3b1f-4307-8f49-01b40755ff72'
_KEYS = (
    ('frame', 'Марка', _MARK_GUID),
    ('node', 'Узел', 'ae903084-963b-4725-95eb-18cb48002004'),
    ('pos', 'Позиция', '78c02514-ef7e-4166-a367-74edc6126a38'),
    ('name', 'Наименование', '1885ef09-59a9-409e-94cd-b6e6133b876f'),
    ('sku', 'Артикул', '93edb693-7501-4a77-b02c-06a43984613f'),
    ('length', 'Длина', '609af7da-c7a9-484f-8952-793b361544fb'),
    ('kg', 'Масса_кг', 'a0530bd4-5750-40ab-89b7-7f887a29e63b'),
    ('key', 'Ключ_детали', '4339f9ca-6927-4264-8342-8cf586c24355'),
    ('links', 'Связи', 'd4c9a868-db20-430e-95b4-9aa0438eea92'),
    ('uid', 'ID', 'cf87b8a0-63ec-4e58-bbbe-5351e4156e9e'),
    ('stock', 'Изделие_каталога', 'da42e4dd-7c85-4a05-815e-de509d29f9c2'),
    ('purchase', 'Учитывать_заготовку', '8dd08fa6-3260-46af-a64b-0d8cdd534ab5'),
    ('batch', 'Заготовка', 'e738e99c-a3ee-4614-a5da-bbcff4198061'),
    ('basis', 'Статус_подбора', 'caf144dd-043e-479e-8675-668e9d72ba59'),
)
_COLUMNS = (('frame', 'Рама', 25), ('node', 'Узел', 36), ('pos', 'Поз.', 15),
            ('name', 'Наименование', 76), ('sku', 'Артикул', 29),
            ('length', 'L, мм', 22), ('count', 'Кол., шт.', 20), ('kg', 'Масса всего, кг', 29),
            ('basis', 'Подбор', 38))
_KINDS = ('profile', 'plate', 'angle', 'saddle', 'bolt', 'rod', 'tie', 'anchor', 'washer', 'nut')


def schedule_name(mark):
    return 'db_Рама_%s · Предварительная ведомость' % mark


def mark_used(doc, mark):
    """Look up the persistent member parameter even if the schedule is gone."""
    mark = mark.strip()
    from . import span_order
    names = (schedule_name(mark).lower(),span_order.schedule_name(mark).lower())
    if any(v.Name.strip().lower() in names for v in DB.FilteredElementCollector(doc).OfClass(DB.ViewSchedule)):
        return True
    field = DB.SharedParameterElement.Lookup(doc, Guid(_MARK_GUID))
    if field is None:
        return False
    rule = DB.ParameterFilterRuleFactory.CreateEqualsRule(field.Id, mark)
    found = (DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_GenericModel)
             .WhereElementIsNotElementType().WherePasses(DB.ElementParameterFilter(rule)).FirstElementId())
    return found != DB.ElementId.InvalidElementId


def _world(axis, origin, point):
    s, x, z = (float(v) for v in point)
    if not all(abs(v) < float('inf') for v in (s, x, z, origin)):
        raise ValueError('Некорректная координата детали.')
    return (s, x+origin, z) if axis == 0 else (x+origin, s, z)


def _sections(width, height):
    """Approximate folded profile. 82 and 124 are paired back to back."""
    paired = height in (82., 124.)
    depth = height/2. if paired else height
    t = 2.5 if depth == 62. else 2.
    h, w = depth*.5, width*.5
    if w < 15. or h < 8.:
        raise ValueError('Не определено сечение профиля.')
    contour = [(-w,-h),(w,-h),(w,h),(10.,h),(10.,h-8.),(10.+t,h-8.),
               (10.+t,h-t),(w-t,h-t),(w-t,t-h),(t-w,t-h),(t-w,h-t),
               (-10.-t,h-t),(-10.-t,h-8.),(-10.,h-8.),(-10.,h),(-w,h)]
    if not paired:
        return [contour]
    return [[(x, sign*(y+h)) for x, y in contour] for sign in (1., -1.)]


def _parts(kit):
    if kit.get('blocked'):
        raise ValueError('Создание рамы заблокировано. Проверьте замечания к комплектации.')
    parts = list(kit['parts'])
    if not parts or kit.get('axis') not in (0, 1):
        raise ValueError('Нет деталей или не задано направление рамы.')
    keys, groups = set(), {}
    for part in parts:
        key = part['key']
        if not key or key in keys:
            raise ValueError('Пустой или повторный ключ детали «%s».' % key)
        keys.add(key)
        if (part['kind'] not in _KINDS or not part['name'] or not part['node']
                or not part['pos']):
            raise ValueError('Неполные данные детали «%s».' % key)
        length = float(part.get('length') or 0.)
        if not 0. <= length < float('inf'):
            raise ValueError('Некорректная длина детали «%s».' % key)
        if part.get('kg') is None or not 0. < float(part['kg']) < float('inf'):
            raise ValueError('Некорректная масса детали «%s».' % key)
        group = (part['node'], part['pos'], length, part['name'])
        if groups.setdefault(group, part.get('sku')) != part.get('sku'):
            raise ValueError('Разные артикулы в позиции %s узла %s.' % (part['pos'], part['node']))
    return parts


def _axes(axis, origin, body):
    a = DB.XYZ(*_world(axis, origin, body['a'])).Multiply(1./_MM)
    b = DB.XYZ(*_world(axis, origin, body['b'])).Multiply(1./_MM)
    v = b.Subtract(a)
    length = v.GetLength()
    if length <= 1.e-7:
        raise ValueError('Нулевая длина тела.')
    n = v.Normalize()
    ref = DB.XYZ.BasisY if axis else DB.XYZ.BasisX
    if body.get('normal'):
        ref = DB.XYZ(*_world(axis, 0., body['normal']))
    elif abs(n.DotProduct(ref)) > .999:
        ref = DB.XYZ.BasisX if axis else DB.XYZ.BasisY
    u = ref.Subtract(n.Multiply(n.DotProduct(ref))).Normalize()
    w = n.CrossProduct(u)
    if w.Z < 0:
        w = w.Negate()
    return a, n, u, w, length


def _loop(center, u, v, polygon=None, diameter=None):
    loop = DB.CurveLoop()
    if diameter is not None:
        r = diameter/(2.*_MM)
        x, y = u.Multiply(r), v.Multiply(r)
        a, b = center.Add(x), center.Subtract(x)
        loop.Append(DB.Arc.Create(a, b, center.Add(y)))
        loop.Append(DB.Arc.Create(b, a, center.Subtract(y)))
    else:
        pts = [center.Add(u.Multiply(x/_MM)).Add(v.Multiply(y/_MM)) for x, y in polygon]
        for i, p in enumerate(pts):
            loop.Append(DB.Line.CreateBound(pts[i-1], p))
    return loop


def _hex(d):
    return [(d*.5*math.cos(i*math.pi/3.), d*.5*math.sin(i*math.pi/3.)) for i in range(6)]


def _geometry(kit, part, solid_options):
    shapes = List[DB.GeometryObject]()
    composite = part.get('pieces')
    kind = 'plate' if composite else part['kind']
    for body in composite or [part]:
        a, n, u, v, length = _axes(kit['axis'], float(kit['origin']), body)
        w, h = (float(x) for x in body['size'])
        if not all(0. < x < float('inf') for x in (w, h)):
            raise ValueError('Неверные размеры сечения.')

        def extrude(outline, bore=0., direction=n, depth=length):
            loops = List[DB.CurveLoop]()
            loops.Add(outline)
            if bore:
                loops.Add(_loop(a, u, v, diameter=bore))
            shapes.Add(DB.GeometryCreationUtilities.CreateExtrusionGeometry(
                loops, direction, depth, solid_options))

        if kind == 'profile':
            for polygon in _sections(w, h):
                extrude(_loop(a, u, v, polygon))
        elif kind in ('plate', 'angle', 'saddle'):
            extrude(_loop(a, u, v, [(-w/2.,-h/2.), (w/2.,-h/2.), (w/2.,h/2.), (-w/2.,h/2.)]))
        elif kind in ('nut', 'washer'):
            bore = float(part.get('bore') or 0.)
            if not 0. <= bore < w*(math.sqrt(.75) if kind == 'nut' else 1.):
                raise ValueError('Отверстие не помещается в гайке или шайбе.')
            outline = _loop(a, u, v, _hex(w)) if kind == 'nut' else _loop(a, u, v, diameter=w)
            extrude(outline, bore)
        else:
            extrude(_loop(a, u, v, diameter=w))
            if kind == 'bolt':
                extrude(_loop(a, u, v, _hex(1.8*w)), direction=n.Negate(), depth=.65*w/_MM)
    return shapes


@contextmanager
def _transaction(doc, name):
    tx = DB.Transaction(doc, name)
    try:
        if tx.Start() != DB.TransactionStatus.Started:
            raise ValueError('Revit не начал операцию «%s».' % name)
        tx.SetFailureHandlingOptions(tx.GetFailureHandlingOptions().SetClearAfterRollback(True))
        yield
        if tx.Commit() != DB.TransactionStatus.Committed:
            raise ValueError('Revit не завершил операцию «%s».' % name)
    finally:
        if tx.GetStatus() == DB.TransactionStatus.Started:
            tx.RollBack()
        tx.Dispose()


def _steel(doc):
    for m in DB.FilteredElementCollector(doc).OfClass(DB.Material):
        if m.Name == _STEEL:
            return m.Id
    mid = DB.Material.Create(doc, _STEEL)
    doc.GetElement(mid).Color = DB.Color(150, 160, 169)
    return mid


def _parameters(doc, cat):
    """Add only our missing GUIDs. Do not edit unrelated definitions or bindings."""
    app = doc.Application
    fields, missing = {}, []
    for key, label, guid in _KEYS:
        dtype = {'length': DB.SpecTypeId.Length, 'kg': DB.SpecTypeId.Mass}.get(key, DB.SpecTypeId.String.Text)
        name, uid = 'db_Рама_'+label, Guid(guid)
        existing = DB.SharedParameterElement.Lookup(doc, uid)
        if existing:
            definition = existing.GetDefinition()
            binding = doc.ParameterBindings.get_Item(definition)
            if (definition.Name != name or not definition.GetDataType().Equals(dtype)
                    or not isinstance(binding, DB.InstanceBinding) or not binding.Categories.Contains(cat)):
                raise ValueError('Проверьте привязку параметра «%s».' % name)
        else:
            missing.append((name, uid, dtype))
        fields[key] = uid
    if not missing:
        return fields
    old = app.SharedParametersFilename
    scratch = os.environ.get('XYZ_TEMP_DIR','')
    fd, path = tempfile.mkstemp(prefix='xyz_span_', suffix='.txt',
                                dir=scratch if os.path.isdir(scratch) else None)
    os.close(fd)
    try:
        app.SharedParametersFilename = path
        spf = app.OpenSharedParameterFile()
        group = spf.Groups.Create('db_Рама')
        cats = app.Create.NewCategorySet()
        cats.Insert(cat)
        for name, uid, dtype in missing:
            opt = DB.ExternalDefinitionCreationOptions(name, dtype)
            opt.GUID = uid
            opt.UserModifiable = False
            opt.HideWhenNoValue = True
            opt.Description = _WARNING
            definition = group.Definitions.Create(opt)
            binding = app.Create.NewInstanceBinding(cats)
            if not doc.ParameterBindings.Insert(definition, binding, DB.GroupTypeId.IdentityData):
                raise ValueError('Не создан параметр «%s». Проверьте одноимённые параметры.' % name)
    finally:
        try:
            app.SharedParametersFilename = old or ''
        finally:
            os.remove(path)
    doc.Regenerate()
    return fields


def _identity(el, fields, part, mark, frame_id, index, summary=_WARNING):
    el.ApplicationId = _APP
    el.ApplicationDataId = '%s/%s' % (frame_id, part['key'])
    el.SetName('%s · %s · %s' % (mark, part['pos'], part['name']))
    values = dict(frame=mark, uid=frame_id, pos=part['pos'], node=part['node'],
                  name=part['name'], sku=part.get('sku') or '—',
                  kg=DB.UnitUtils.ConvertToInternalUnits(float(part['kg']), DB.UnitTypeId.Kilograms))
    if part.get('length'):
        values['length'] = float(part['length'])/_MM
    values.update(key=part['key'], links=', '.join(part.get('links', ())) or '—')
    values.update(stock=part.get('stock') or '—', purchase=part.get('purchase','0'),
                  batch=part.get('batch') or '—',basis='Каталог' if part.get('stock') else 'Вне заказа')
    for key, value in values.items():
        p = el.get_Parameter(fields[key])
        if p is None or p.IsReadOnly or not p.Set(value):
            raise ValueError('Не записан параметр %s.' % key)
    p = el.get_Parameter(DB.BuiltInParameter.ALL_MODEL_MARK)
    if p and not p.IsReadOnly:
        p.Set('%s · %s · %s · %03d' % (mark, part['node'], part['pos'], index))
    p = el.get_Parameter(DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
    if p and not p.IsReadOnly:
        p.Set(summary+' '+(part.get('reason') or part.get('stock') or '')+
              (' Источники нагрузки, ID '+', '.join(part['sources']) if part.get('sources') else ''))
    for name, value in (('AS_НЕ включать в СО', 1), ('db_Специфицировать', 0)):
        p = el.LookupParameter(name)
        if (p and not p.IsReadOnly and p.StorageType == DB.StorageType.Integer
                and p.Definition.GetDataType().Equals(DB.SpecTypeId.Boolean.YesNo)):
            p.Set(Int32(value))


def _schedule(doc, cat, fields, mark, frame_id):
    schedule = DB.ViewSchedule.CreateSchedule(doc, cat.Id)
    schedule.ViewTemplateId = DB.ElementId.InvalidElementId
    schedule.Name = schedule_name(mark)
    definition = schedule.Definition
    definition.ShowTitle = definition.ShowHeaders = definition.ShowGridLines = True
    if definition.IncludeLinkedFiles:
        definition.IncludeLinkedFiles = False
    available = dict((int(f.ParameterId.Value), f) for f in definition.GetSchedulableFields()
                     if f.FieldType == DB.ScheduleFieldType.Instance)
    added = {}
    for key, label, width in _COLUMNS + (('uid', 'ID', 0),):
        if key == 'count':
            f = definition.AddField(DB.ScheduleFieldType.Count)
        else:
            pid = DB.SharedParameterElement.Lookup(doc, fields[key]).Id
            if int(pid.Value) not in available:
                raise ValueError('Ведомости недоступно поле «%s».' % label)
            f = definition.AddField(available[int(pid.Value)])
        added[key] = f
        if key == 'uid':
            f.IsHidden = True
            definition.AddFilter(DB.ScheduleFilter(f.FieldId, DB.ScheduleFilterType.Equal, frame_id))
            continue
        f.ColumnHeading = label
        f.SheetColumnWidth = width/_MM
        if key != 'name':
            f.HorizontalAlignment = DB.ScheduleHorizontalAlignment.Center
        if key in ('length', 'kg'):
            fmt = DB.FormatOptions()
            fmt.UseDefault = False
            fmt.SetUnitTypeId(DB.UnitTypeId.Kilograms if key == 'kg' else DB.UnitTypeId.Millimeters)
            fmt.Accuracy = .001 if key == 'kg' else .1
            f.SetFormatOptions(fmt)
            if key == 'kg':
                f.DisplayType = DB.ScheduleFieldDisplayType.Totals
    for key in ('node', 'pos', 'length', 'name'):
        definition.AddSortGroupField(DB.ScheduleSortGroupField(added[key].FieldId))
    definition.IsItemized = False
    added['count'].DisplayType = DB.ScheduleFieldDisplayType.Totals
    definition.ShowGrandTotal = True
    definition.ShowGrandTotalTitle = True
    definition.GrandTotalTitle = 'Итого'
    return schedule


def place(doc, kit, mark):
    """Run inside the caller's TransactionGroup. Caller rolls it back on any error."""
    if doc.IsReadOnly or doc.IsModifiable or doc.IsFamilyDocument:
        raise ValueError('Для сборки нужен проект без открытой транзакции.')
    parts = _parts(kit)
    a = kit.get('assessment')
    summary = 'Эскиз на момент создания. '+a['title']+' · '+a['short']+'.' if a else _WARNING
    from . import span_catalog, span_order
    mark = (mark or '').strip()
    if not mark:
        raise ValueError('Укажите марку рамы.')
    if mark_used(doc, mark):
        raise ValueError('Рама или ведомость с маркой «%s» уже существует.' % mark)
    span_catalog.validate(kit)
    cat = DB.Category.GetCategory(doc, DB.BuiltInCategory.OST_GenericModel)
    frame_id = Guid.NewGuid().ToString('N')
    members, nodes, keys = List[DB.ElementId](), {}, {}
    assembly = group = None
    with _transaction(doc, 'Рама · Элементы подвеса'):
        fields = _parameters(doc, cat)
        options = DB.SolidOptions(_steel(doc), DB.ElementId.InvalidElementId)
        for index, part in enumerate(parts, 1):
            try:
                shapes = _geometry(kit, part, options)
                el = DB.DirectShape.CreateElement(doc, cat.Id)
                el.SetShape(shapes)
                _identity(el, fields, part, mark, frame_id, index, summary)
                members.Add(el.Id)
                keys[part['key']] = el.Id
                nodes.setdefault(part['node'], []).append(el.Id)
            except Exception as exc:
                raise ValueError('Деталь %s, узел %s. %s' % (part['key'], part['node'], exc))
        doc.Regenerate()
        if (DB.AssemblyInstance.AreElementsValidForAssembly(doc, members, DB.ElementId.InvalidElementId)
                and DB.AssemblyInstance.IsValidNamingCategory(doc, cat.Id, members)):
            assembly = DB.AssemblyInstance.Create(doc, members, cat.Id)
        else:
            group = doc.Create.NewGroup(members)
    with _transaction(doc, 'Рама · Ведомость подвеса'):
        name = 'db_Рама_'+mark
        if assembly:
            # Identical assemblies may share a type. Never rename an existing one.
            others = DB.FilteredElementCollector(doc).OfClass(DB.AssemblyInstance)
            if not any(x.Id != assembly.Id and x.GetTypeId() == assembly.GetTypeId() for x in others):
                assembly.AssemblyTypeName = name
            p = assembly.get_Parameter(DB.BuiltInParameter.ALL_MODEL_MARK)
            if p and not p.IsReadOnly:
                p.Set(mark)
        else:
            group.GroupType.Name = name
        schedule = _schedule(doc, cat, fields, mark, frame_id)
        order = span_order.create(doc,kit,mark,frame_id,keys,fields)
        from . import span_saved
        span_saved.save(schedule, assembly or group, kit, mark, frame_id, order)
    expected = set(int(eid.Value) for eid in members)
    if order:
        saved = span_saved.load(doc,order)
        if not saved or len(saved[1])!=len(members):
            raise ValueError('Не удалось проверить сохранённые детали и каталог.')
    actual = DB.FilteredElementCollector(doc, schedule.Id).WhereElementIsNotElementType().ToElementIds()
    if expected != set(int(eid.Value) for eid in actual):
        raise ValueError('Состав ведомости не совпал с деталями рамы.')
    if expected != set(int(eid.Value) for eid in (assembly or group).GetMemberIds()):
        raise ValueError('Не все детали попали в сборку.')
    return dict(ids=list(members), schedule=schedule, order_schedule=order, assembly=assembly, group=group,
                mark=mark, frame_id=frame_id, nodes=nodes, keys=keys)
