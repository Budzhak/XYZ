# -*- coding: utf-8 -*-
"""Восстановление одиночных размеров корпуса при смене семейства."""

from __future__ import unicode_literals

from Autodesk.Revit import DB
from System.Collections.Generic import List

_TOL = 0.1 / 304.8
_TEXT = ('Prefix', 'Suffix', 'Above', 'Below', 'ValueOverride')


class RetryDimensions(ValueError):
    """Первая попытка полностью отменена. Можно проверить перенос привязок."""


class Cancelled(Exception):
    pass


def _dependent(item):
    return item.GetDependentElements(DB.ElementClassFilter(DB.Dimension))


def _ordinary(dim, item):
    if (
        not dim.Category
        or dim.Category.Id != DB.ElementId(DB.BuiltInCategory.OST_Dimensions)
        or getattr(dim, 'MultiReferenceAnnotationId', DB.ElementId.InvalidElementId)
        != DB.ElementId.InvalidElementId
        or not dim.ViewSpecific
        or dim.Pinned
        or dim.GroupId != DB.ElementId.InvalidElementId
        or dim.DimensionType.StyleType != DB.DimensionStyleType.Linear
        or dim.NumberOfSegments
        or dim.IsLocked
        or not dim.IsValid
        or dim.GetEntitySchemaGuids().Count
        or not isinstance(dim.Curve, DB.Line)
    ):
        return False
    # Для закрытого вида AreReferencesAvailable может быть False даже у
    # корректного размера. Проверяем сами объекты, на которые он ссылается.
    refs = list(dim.References)
    return len(refs) == 2 and all(
        r.ElementId == item.Id
        and r.ElementReferenceType == DB.ElementReferenceType.REFERENCE_TYPE_SURFACE
        and isinstance(item.GetGeometryObjectFromReference(r), DB.PlanarFace)
        for r in refs
    )


def _protected(doc):
    ids = set()
    if DB.GlobalParametersManager.AreGlobalParametersAllowed(doc):
        for key in DB.GlobalParametersManager.GetAllGlobalParameters(doc):
            ids.update(doc.GetElement(key).GetLabeledDimensions())
    return ids


def _planes(geometry, transform):
    # GetInstanceGeometry возвращает копии, непригодные для NewDimension.
    for obj in geometry:
        if isinstance(obj, DB.GeometryInstance):
            nested = transform.Multiply(obj.Transform)
            for plane in _planes(obj.GetSymbolGeometry(), nested):
                yield plane
        elif isinstance(obj, DB.Solid) and obj.Visibility == DB.Visibility.Visible:
            for face in obj.Faces:
                if isinstance(face, DB.PlanarFace) and face.Reference and face.Area > 0:
                    yield (
                        transform.OfPoint(face.Origin),
                        transform.OfVector(face.FaceNormal),
                        face.Area,
                        face.Reference,
                    )


def _faces(item):
    opt = DB.Options()
    opt.ComputeReferences = True
    opt.DetailLevel = DB.ViewDetailLevel.Fine
    return [p for p in _planes(item.get_Geometry(opt), DB.Transform.Identity) if p[3].ElementId == item.Id]


def _match(planes, pt, axis):
    # Строго в плоскости старой риски. У соосных панелей берём наиболее
    # крупную грань. Не тянем размер к соседнему шву другой секции.
    choices = [
        (area, ref)
        for origin, normal, area, ref in planes
        if abs(normal.DotProduct(axis)) >= 1.0 - 1.0e-8
        and abs(origin.Subtract(pt).DotProduct(axis)) <= _TOL
    ]
    return max(choices, key=lambda x: x[0])[1] if choices else None


class _Measure(object):
    def __init__(self, doc, dim):
        self.key = dim.Id
        self.view = doc.GetElement(dim.OwnerViewId)
        self.typ = dim.GetTypeId()
        self.value = dim.Value
        self.label = dim.ValueString
        self.axis = dim.Curve.Direction
        self.center = dim.Origin
        self.text = {k: getattr(dim, k) for k in _TEXT}
        self.leader = dim.HasLeader
        self.pos = dim.TextPosition if dim.IsTextPositionAdjustable() else None
        self.hidden = dim.IsHidden(self.view)
        self.graphics = self.view.GetElementOverrides(self.key)
        self.created = None

    def description(self):
        actual = ('%.2f' % (self.value * 304.8)).rstrip('0').rstrip('.').replace('.', ',')
        text = actual + ' мм'
        if self.label and self.label not in (actual, text):
            text = self.label + ' (фактически ' + text + ')'
        return '«%s» · %s · ID %s' % (self.view.Name, text, self.key)

    def rebuild(self, doc, planes):
        refs = DB.ReferenceArray()
        delta = self.axis.Multiply(self.value * 0.5)
        for end in (self.center.Subtract(delta), self.center.Add(delta)):
            ref = _match(planes, end, self.axis)
            if ref is None:
                return False
            refs.Append(ref)
        line = DB.Line.CreateUnbound(self.center, self.axis)
        dim = doc.Create.NewDimension(self.view, line, refs, doc.GetElement(self.typ))
        if dim is None:
            raise ValueError('Не удалось восстановить размер. ' + self.description())
        self.created = dim.Id
        for key, value in self.text.items():
            if value:
                setattr(dim, key, value)
        if dim.HasLeader != self.leader:
            dim.HasLeader = self.leader
        if self.pos is not None and dim.TextPosition.DistanceTo(self.pos) > _TOL:
            dim.TextPosition = self.pos
        self.view.SetElementOverrides(dim.Id, self.graphics)
        if self.hidden:
            self.view.HideElements(List[DB.ElementId]([dim.Id]))
        return True

    def check(self, doc, item, key, exact):
        d = doc.GetElement(key)
        if (
            d is None
            or not d.IsValid
            or d.OwnerViewId != self.view.Id
            or d.GetTypeId() != self.typ
            or d.NumberOfSegments
            or d.Value is None
            or d.Value <= 0
            or (exact and (abs(d.Value - self.value) > _TOL or d.Origin.DistanceTo(self.center) > _TOL))
            or abs(d.Curve.Direction.DotProduct(self.axis)) < 1.0 - 1.0e-8
            or d.References.Size != 2
            or any(
                r.ElementId != item.Id
                or not isinstance(item.GetGeometryObjectFromReference(r), DB.PlanarFace)
                for r in d.References
            )
            or d.HasLeader != self.leader
            or d.IsHidden(self.view) != self.hidden
            or any((getattr(d, k) or '') != (v or '') for k, v in self.text.items())
            or (exact and self.pos is not None and d.TextPosition.DistanceTo(self.pos) > _TOL)
        ):
            raise RetryDimensions('Изменились привязки размера. ' + self.description())


class Dimensions(object):
    def __init__(self, doc, item):
        self.family_id = item.Symbol.Family.Id
        self.ids = set(_dependent(item))
        self.simple = []
        self.missing = []
        if not self.ids:
            return
        protected = _protected(doc)
        for key in self.ids - protected:
            d = doc.GetElement(key)
            if _ordinary(d, item):
                self.simple.append(_Measure(doc, d))

    def detach(self, doc):
        if len(self.simple) != len(self.ids):
            raise ValueError(
                'У элемента есть сложный или защищённый размер. '
                'Проверьте его привязки вручную. Замена отменена.'
            )
        for dim in self.simple:
            if set(doc.Delete(dim.key)) != {dim.key}:
                raise ValueError('От размера зависят другие элементы. Замена отменена.')
        doc.Regenerate()

    def rebuild(self, doc, item):
        planes = _faces(item)
        self.missing = [d for d in self.simple if not d.rebuild(doc, planes)]
        doc.Regenerate()

    def verify(self, doc, item, retry, confirm):
        if not self.ids:
            return
        if not retry and not self.ids.issubset(set(_dependent(item))):
            raise RetryDimensions('При замене исчез размер. Замена отменена.')
        # Внутри семейства размер может закономерно измениться вместе с типом.
        # В другом семействе Revit иногда молча подменяет плоскости рёбрами
        # и выдаёт даже нулевую длину при IsValid == True.
        exact = retry or item.Symbol.Family.Id != self.family_id
        for d in self.simple:
            if not retry or d.created is not None:
                d.check(doc, item, d.created if retry else d.key, exact)
        if not self.missing:
            return
        message = (
            'Для части размеров не найдены совпадающие грани.\n'
            'Можно восстановить %d из %d. При замене будут удалены следующие размеры\n\n%s'
            % (
                len(self.simple) - len(self.missing),
                len(self.simple),
                '\n'.join(sorted(d.description() for d in self.missing)),
            )
        )
        if confirm is None:
            raise ValueError(message + '\nЗамена отменена.')
        if not confirm(message, len(self.missing)):
            raise Cancelled()
