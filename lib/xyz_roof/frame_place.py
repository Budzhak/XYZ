# -*- coding: utf-8 -*-
u"""Размещение авторской рамы db после подтверждения пользователем."""

import math
from Autodesk.Revit import DB
from Autodesk.Revit.DB.Structure import StructuralType
from System import Int32
import os
import shutil
from . import profile_stock, native


_FAMILY = u'db_Termoclip_Рама кровельная'
_DIMS = native.DIMS
_COUNT = native.COUNT
_LOWER = u'db_Длина нижнего профиля'
_MM = 304.8
_TOL = 0.1  # мм


def _param(element, key, kind):
    p = element.LookupParameter(key)
    if p is None or p.StorageType != kind:
        raise ValueError(u'Загрузите исправленную раму db. Проверьте параметр «%s».' % key)
    return p


def _dimensions(sym):
    return tuple(_param(sym, k, DB.StorageType.Double).AsDouble() * _MM for k in _DIMS)


def _close(values, expected, tolerance=_TOL):
    return all(abs(a - b) <= tolerance for a, b in zip(values, expected))


def _name(sym):
    return sym.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM).AsString()


def _symbol(doc, symbols, dims):
    name = u'х'.join((u'%.6f' % v).rstrip(u'0').rstrip(u'.') for v in dims)
    sizes = [(_dimensions(s), s) for s in symbols]
    matches = [s for size, s in sizes if _close(size, dims, 0.001)]
    if matches:
        return next((s for s in matches if _name(s) == name), matches[0])
    if any(_name(s) == name for s in symbols):
        raise ValueError(u'Тип «%s» уже есть, но его размеры отличаются. Проверьте тип.' % name)

    # Меняем только копию. Сначала пересчитываем высоту, затем оси в плане.
    def distance(item):
        size = item[0]
        return (abs(size[2] - dims[2]), abs(size[0] - dims[0]) + abs(size[1] - dims[1]))
    source = min(sizes, key=distance)[1]
    new = source.Duplicate(name)
    for k in (2, 1, 0):
        p = _param(new, _DIMS[k], DB.StorageType.Double)
        if abs(p.AsDouble() * _MM - dims[k]) <= 0.001:
            continue
        if p.IsReadOnly or not p.Set(dims[k] / _MM):
            raise ValueError(u'Не удалось задать «%s» для типа «%s».' % (_DIMS[k], name))
        doc.Regenerate()
    if not _close(_dimensions(new), dims, 0.001):
        raise ValueError(u'Revit изменил размеры нового типа «%s».' % name)
    return new


def _top_center(instance, dims):
    # Начало локальных координат семейства в углу осей. Location.Point
    # привязан к середине одной из сторон и не совпадает с этим началом.
    l, b, h = dims
    return instance.GetTransform().OfPoint(DB.XYZ(l / 2 / _MM, -b / 2 / _MM, h / _MM))


def _existing(doc, name):
    return [s for s in DB.FilteredElementCollector(doc).OfClass(DB.FamilySymbol)
            .OfCategory(DB.BuiltInCategory.OST_MechanicalEquipment) if s.FamilyName == name]


def _legacy(doc):
    return [s for s in _existing(doc, _FAMILY)
            if s.LookupParameter(u'db_Ось продольного профиля') is not None]


def availability(doc):
    # Открытие окна и предпросмотр не изменяют проект.
    if doc.IsReadOnly:
        return False, False, u'Проект открыт только для чтения.'
    if _legacy(doc):
        return True, False, u'Используется рама db из проекта. Проверьте опирание и нагрузку.'
    if int(doc.Application.VersionNumber) < 2025 or not os.path.isfile(native.FILE):
        return False, False, u'Встроенной раме нужны Revit 2025 или новее и полная поставка XYZ.'
    return True, True, u'Рама db загрузится автоматически при установке. Проверьте опирание и нагрузку.'


def _check_position(doc, target):
    # Проверяем весь документ, включая рамы вне активного вида.
    pad = DB.XYZ(1., 1., 1.).Multiply(100. / _MM)
    box = DB.Outline(target.Subtract(pad), target.Add(pad))
    nearby = DB.FilteredElementCollector(doc).OfClass(DB.FamilyInstance).WherePasses(
        DB.BoundingBoxIntersectsFilter(box))
    for inst in nearby:
        if inst.Symbol.FamilyName != _FAMILY and not inst.Symbol.FamilyName.startswith(native.PREFIX):
            continue
        existing = _dimensions(inst.Symbol)
        if _top_center(inst, existing).DistanceTo(target) * _MM <= 1.:
            raise ValueError(u'В этой точке уже стоит рама db, ID %s.' % inst.Id.Value)
        point = inst.GetTransform().Inverse.OfPoint(target)
        if (-.001 <= point.X <= existing[0] / _MM + .001 and
                -existing[1] / _MM - .001 <= point.Y <= .001 and
                abs(point.Z * _MM - existing[2]) < 100.):
            raise ValueError(u'Центр попадает на существующую раму db, ID %s. Проверьте положение.' % inst.Id.Value)


def _profiles(geometry, transform, bodies=False):
    # Габарит семейства включает служебные плоскости. Замеряем сами тела
    # в системе координат рамы, в том числе при произвольном повороте.
    for g in geometry:
        if isinstance(g, DB.GeometryInstance):
            for profile in _profiles(g.GetSymbolGeometry(), transform.Multiply(g.Transform), bodies):
                yield profile
        elif isinstance(g, DB.Solid) and g.Faces.Size and g.Volume > 1e-7:
            points = [transform.OfPoint(p) for edge in g.Edges for p in edge.Tessellate()]
            if not points:
                continue
            coords = ([p.X for p in points], [p.Y for p in points], [p.Z for p in points])
            sizes = tuple((max(q) - min(q)) * _MM for q in coords)
            if bodies or max(sizes[:2]) > 100.:
                yield sizes + tuple((min(q) + max(q)) * _MM / 2 for q in coords)


def _check_profiles(profiles, l, b, h, n):
    # Размеры и центры реальных тел исправленного семейства 41×41.
    long_cut,cross_cut,_=profile_stock.db_cuts(l,b,h)
    expected = [(long_cut, 41., 41., l / 2., y, h - 68.) for y in (0., -b)]
    expected.extend((41., cross_cut, 41., 55. + k * (l - 110.) / (n - 1), -b / 2., h - 27.)
                    for k in range(n))
    remaining = list(profiles)
    for index, want in enumerate(expected):
        found = next((p for p in remaining if _close(p, want)), None)
        if found is None:
            kind = u'продольный профиль' if index < 2 else u'верхнюю траверсу'
            raise ValueError(u'Проверьте %s в семействе db. Ожидается длина %g мм, '
                             u'центр по осям рамы (%g, %g, %g) мм.' %
                             (kind, max(want[:2]), want[3], want[4], want[5]))
        remaining.remove(found)
    if remaining:
        raise ValueError(u'У рамы обнаружены лишние профили.')


def _verify(inst, dims, n, level, target, direction):
    tr = inst.GetTransform()
    bb = inst.get_BoundingBox(None)
    if inst.LevelId != level.Id or not _close(_dimensions(inst.Symbol), dims):
        raise ValueError(u'Проверьте уровень и размеры рамы.')
    if inst.Mirrored or tr.BasisX.DistanceTo(direction) > 1e-7 or tr.BasisZ.DistanceTo(DB.XYZ.BasisZ) > 1e-7:
        raise ValueError(u'Не удалось совместить оси рамы с оборудованием.')
    if (bb is None or abs(bb.Max.Z - target.Z) * _MM > _TOL or
            _top_center(inst, dims).DistanceTo(target) * _MM > _TOL):
        raise ValueError(u'Верх рамы не совпал с заданной точкой установки.')
    if inst.Symbol.FamilyName.startswith(native.PREFIX):
        native.validate(inst.Symbol, n)
        opt = DB.Options()
        opt.DetailLevel = DB.ViewDetailLevel.Fine
        bodies = list(_profiles(inst.get_Geometry(opt), tr.Inverse, True))
        beams = [p for p in bodies if max(p[:2]) > 100. and _close((min(p[:2]), p[2]), (41., 41.))]
        _check_profiles(beams, dims[0], dims[1], dims[2], n)
        native.check_bodies(bodies, dims, n, _close)
        return
    if _param(inst, _COUNT, DB.StorageType.Integer).AsInteger() != n:
        raise ValueError(u'Не совпало количество верхних траверс.')
    long_cut,_,post_cut=profile_stock.db_cuts(*dims)
    posts=[]
    for element_id in inst.GetSubComponentIds():
        child=inst.Document.GetElement(element_id)
        code=child.Symbol.LookupParameter(u'ADSK_Код изделия')
        if code and code.AsString() in profile_stock.STOCK[41]:
            if profile_stock.sku(41,post_cut,code.AsString())!=code.AsString():
                raise ValueError(u'Для стойки длиннее 3000 мм требуется артикул 09369003 во вложенном семействе.')
            posts.append(_param(child,u'Длина',DB.StorageType.Double).AsDouble()*_MM)
    if len(posts)!=4 or not _close(posts,[post_cut]*4):
        raise ValueError(u'Проверьте длины четырёх стоек рамы db.')
    lower = _param(inst, _LOWER, DB.StorageType.Double)
    if not lower.IsReadOnly or abs(lower.AsDouble() * _MM - long_cut) > _TOL:
        raise ValueError(u'Проверьте формулу длины нижнего профиля в исправленной раме db.')
    opt = DB.Options()
    opt.DetailLevel = DB.ViewDetailLevel.Fine
    _check_profiles(_profiles(inst.get_Geometry(opt), tr.Inverse), dims[0], dims[1], dims[2], n)


def place(doc, origin, angle, l, b, h, n, dx=0., dy=0., dz=0., dry_run=False):
    u"""origin — XYZ центра верха в футах, угол в радианах, размеры и локальные
    смещения в мм. Возвращает ID. При dry_run ID аннулируется при откате.
    Вызывать после подтверждения, вне открытой транзакции.
    """
    if doc.IsFamilyDocument or doc.IsReadOnly or doc.IsModifiable:
        raise ValueError(u'Нужен доступный для записи проект без открытой транзакции.')
    angle, l, b, h, n, dx, dy, dz = map(float, (angle, l, b, h, n, dx, dy, dz))
    if any(math.isnan(x) or math.isinf(x) for x in
           (angle, l, b, h, n, dx, dy, dz, origin.X, origin.Y, origin.Z)):
        raise ValueError(u'Проверьте размеры и координаты рамы.')
    if l < 480. or b + 81.1 < 480. or h <= 88.5 or n not in (2, 3, 4):
        raise ValueError(u'Проверьте размеры рамы и выберите 2, 3 или 4 верхние траверсы.')
    profile_stock.db_cuts(l,b,h)
    n = int(n)
    dims = (l, b, h)
    c, s = math.cos(angle), math.sin(angle)
    target = origin.Add(DB.XYZ(c * dx - s * dy, s * dx + c * dy, dz).Multiply(1. / _MM))
    _check_position(doc, target)
    symbols = _legacy(doc)
    bundled = not symbols
    if bundled:
        symbols = _existing(doc, native.name(dims, n))
    levels = list(DB.FilteredElementCollector(doc).OfClass(DB.Level))
    if not levels:
        raise ValueError(u'В проекте нет уровней для установки рамы.')
    bottom = target.Z - h / _MM
    level = min(levels, key=lambda x: (abs(x.ProjectElevation - bottom), x.ProjectElevation))
    tx = DB.Transaction(doc, u'Установить раму db')
    folder = None
    try:
        if not symbols:
            folder, path = native.prepare(doc.Application, dims, n)
        if tx.Start() != DB.TransactionStatus.Started:
            raise ValueError(u'Не удалось начать установку рамы.')
        tx.SetFailureHandlingOptions(tx.GetFailureHandlingOptions().SetClearAfterRollback(True))
        if folder:
            doc.LoadFamily(path)
            doc.Regenerate()
            symbols = _existing(doc, native.name(dims, n))
        if bundled:
            if len(symbols) != 1 or not _close(_dimensions(symbols[0]), dims, 0.001):
                raise ValueError(u'Не найден точный типоразмер встроенной рамы db.')
            sym = symbols[0]
            native.validate(sym, n)
        else:
            sym = _symbol(doc, symbols, dims)
        if not sym.IsActive:
            sym.Activate()
            doc.Regenerate()
        inst = doc.Create.NewFamilyInstance(DB.XYZ(target.X, target.Y, bottom),
                                            sym, level, StructuralType.NonStructural)
        if inst is None:
            raise ValueError(u'Revit не смог разместить раму на выбранном уровне.')
        doc.Regenerate()
        if not bundled:
            _param(inst, _LOWER, DB.StorageType.Double)
            count = _param(inst, _COUNT, DB.StorageType.Integer)
            if count.AsInteger() != n:
                if count.IsReadOnly or not count.Set(Int32(n)):
                    raise ValueError(u'У рамы не удалось изменить количество траверс.')
                doc.Regenerate()
        p = inst.Location.Point
        if abs(angle) > 1e-10:
            axis = DB.Line.CreateBound(p, p.Add(DB.XYZ.BasisZ))
            DB.ElementTransformUtils.RotateElement(doc, inst.Id, axis, angle)
            doc.Regenerate()
        delta = target.Subtract(_top_center(inst, dims))
        if delta.GetLength() > 1e-9:
            DB.ElementTransformUtils.MoveElement(doc, inst.Id, delta)
            doc.Regenerate()
        _verify(inst, dims, n, level, target, DB.XYZ(c, s, 0.))
        result = int(inst.Id.Value)
        if dry_run:
            if tx.RollBack() != DB.TransactionStatus.RolledBack:
                raise ValueError(u'Revit не подтвердил откат проверки.')
        elif tx.Commit() != DB.TransactionStatus.Committed:
            raise ValueError(u'Revit не подтвердил установку рамы.')
        return result
    finally:
        if tx.GetStatus() == DB.TransactionStatus.Started:
            tx.RollBack()
        tx.Dispose()
        if folder:
            shutil.rmtree(folder, ignore_errors=True)
