# -*- coding: utf-8 -*-
"""Автономное семейство рамы db для Revit 2025 и новее."""
from __future__ import unicode_literals

import os
import shutil
import tempfile
from Autodesk.Revit import DB
from . import frame_solids

PREFIX = 'db_Рама XYZ_'
FILE = os.path.join(os.path.dirname(__file__), 'XYZ_Frame.rfa')
DIMS = ('Рама_Длина', 'Рама_Ширина', 'Рама_Высота')
COUNT = 'Количество верхних траверс'
MARKER = 'db_Компоновка XYZ'
REV = 'XYZ_FRAME_1'
PRESET = (3000., 775., 700., 4)
_MATERIALS = {'steel': ('Сталь', (150, 160, 169)), 'red': ('Вставка', (195, 13, 45)),
              'black': ('Опора', (46, 49, 53))}


def _number(value):
    return ('%.6f' % value).rstrip('0').rstrip('.')


def name(dims, n):
    return PREFIX + 'x'.join(_number(d) for d in dims) + '_%dТ' % n


def validate(sym, n):
    p = sym.LookupParameter(MARKER)
    count = sym.LookupParameter(COUNT)
    if not p or p.AsString() != REV or not count or count.AsInteger() != n:
        raise ValueError('Имя «%s» уже занято другим семейством. Оно не изменено.' % sym.FamilyName)


def _extrude(fd, part, materials):
    role, material, origin, axis_u, axis_v, polygon, depth = part
    o = DB.XYZ(*[x / 304.8 for x in origin])
    u, v = DB.XYZ(*axis_u), DB.XYZ(*axis_v)
    sp = DB.SketchPlane.Create(fd, DB.Plane.CreateByOriginAndBasis(o, u, v))
    pts = [o.Add(u.Multiply(x / 304.8)).Add(v.Multiply(y / 304.8)) for x, y in polygon]
    contour = DB.CurveArray()
    for i, point in enumerate(pts):
        contour.Append(DB.Line.CreateBound(pts[i-1], point))
    profile = DB.CurveArrArray()
    profile.Append(contour)
    ext = fd.FamilyCreate.NewExtrusion(True, profile, sp, depth / 304.8)
    ext.get_Parameter(DB.BuiltInParameter.MATERIAL_ID_PARAM).Set(materials[material])


def _draw(fd, dims, n, seed=False):
    parts = frame_solids.parts(dims[0], dims[1], dims[2], n)
    tx = DB.Transaction(fd, 'Собрать раму XYZ')
    try:
        tx.Start()
        fm = fd.FamilyManager
        title = name(dims, n)[len(PREFIX):]
        if seed:
            fm.NewType(title)
            for k in DIMS:
                fm.AddParameter(k, DB.GroupTypeId.Geometry, DB.SpecTypeId.Length, False)
            fm.AddParameter(COUNT, DB.GroupTypeId.Geometry, DB.SpecTypeId.Int.Integer, False)
            fm.AddParameter(MARKER, DB.GroupTypeId.IdentityData, DB.SpecTypeId.String.Text, False)
            fm.Set(fm.get_Parameter(MARKER), REV)
            for k, s in ((DB.BuiltInParameter.ALL_MODEL_MANUFACTURER, 'XYZ'),
                         (DB.BuiltInParameter.ALL_MODEL_DESCRIPTION, 'Опорная рама для оборудования')):
                p = fm.get_Parameter(k)
                if p is not None and not p.IsReadOnly:
                    fm.Set(p, s)
        else:
            if fm.CurrentType.AsString(fm.get_Parameter(MARKER)) != REV:
                raise ValueError('Проверьте версию встроенного семейства XYZ.')
            fm.RenameCurrentType(title)
            # Удаляем тела только в одноразовой копии ресурса из поставки.
            ids = DB.FilteredElementCollector(fd).OfClass(DB.Extrusion).ToElementIds()
            fd.Delete(ids)
        for key, d in zip(DIMS, dims):
            fm.SetFormula(fm.get_Parameter(key), _number(d))
        fm.SetFormula(fm.get_Parameter(COUNT), '%d' % n)
        existing = dict((m.Name, m.Id) for m in DB.FilteredElementCollector(fd).OfClass(DB.Material))
        materials = {}
        for key, (title, color) in _MATERIALS.items():
            label = 'XYZ · Рама · ' + title
            mid = existing.get(label) or DB.Material.Create(fd, label)
            fd.GetElement(mid).Color = DB.Color(*color)
            materials[key] = mid
        for part in parts:
            _extrude(fd, part, materials)
        if tx.Commit() != DB.TransactionStatus.Committed:
            raise ValueError('Не удалось собрать семейство XYZ.')
    finally:
        if tx.GetStatus() == DB.TransactionStatus.Started:
            tx.RollBack()
        tx.Dispose()


def prepare(app, dims, n):
    """Формируем копию до транзакции проекта. Возвращаем папку и путь для LoadFamily."""
    if not os.path.isfile(FILE) or int(app.VersionNumber) < 2025:
        raise ValueError('Для встроенной рамы нужны Revit 2025 или новее и файл XYZ_Frame.rfa из поставки XYZ.')
    if dims[2] < frame_solids.MIN_HEIGHT:
        raise ValueError('Для встроенной рамы db нужна высота не менее 275 мм.')
    folder = tempfile.mkdtemp(prefix='XYZ_frame_')
    try:
        path = os.path.join(folder, name(dims, n) + '.rfa')
        if tuple(dims) + (n,) == PRESET:
            shutil.copyfile(FILE, path)
        else:
            source = os.path.join(folder, 'base.rfa')
            shutil.copyfile(FILE, source)
            fd = app.OpenDocumentFile(source)
            try:
                if not fd.IsFamilyDocument:
                    raise ValueError('Не удалось открыть встроенное семейство XYZ.')
                _draw(fd, dims, n)
                fd.SaveAs(path)
            finally:
                fd.Close(False)
        return folder, path
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def check_bodies(bodies, dims, n, close):
    # Проверяем наличие всех тел, включая седла и крепёж, по габаритам в локальных осях.
    remaining = list(bodies)
    for role, material, origin, u, v, polygon, depth in frame_solids.parts(dims[0], dims[1], dims[2], n):
        lo, hi = [], []
        for i in range(3):
            dz = depth * (u[i-2] * v[i-1] - u[i-1] * v[i-2])
            coords = [origin[i] + u[i]*x + v[i]*y for x, y in polygon]
            lo.append(min(coords) + min(0., dz))
            hi.append(max(coords) + max(0., dz))
        want = [b-a for a, b in zip(lo, hi)] + [(a+b)/2. for a, b in zip(lo, hi)]
        match = next((p for p in remaining if close(p, want)), None)
        if not match:
            raise ValueError('Геометрия встроенной рамы db отличается от эскиза. Проверьте семейство.')
        remaining.remove(match)
    if remaining:
        raise ValueError('Во встроенной раме db есть лишние тела.')
