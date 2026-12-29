# -*- coding: utf-8 -*-
"""Смена типа с контролем осей и реальных стыков. Только вне транзакции."""

from __future__ import unicode_literals
import math
from xyz_replace_dimensions import Dimensions, RetryDimensions
from Autodesk.Revit import DB
from Autodesk.Revit.DB.Structure import StructuralType

_FT = 0.1 / 304.8  # допуск координат 0,1 мм
_COS = 1.0 - 1.0e-8
_HVAC = DB.Domain.DomainHvac
_PIPE = DB.Domain.DomainPiping


class _Failures(DB.IFailuresPreprocessor):
    def __init__(self):
        self.errors = []
        self.dimensions = set()
        self.other = False

    def PreprocessFailures(self, accessor):
        for f in accessor.GetFailureMessages():
            if f.GetSeverity() != DB.FailureSeverity.Warning:
                self.errors.append(f.GetDescriptionText())
                df = DB.BuiltInFailures.DimensionFailures
                bad = list(f.GetFailingElementIds())
                if bad and f.GetFailureDefinitionId() in (
                    df.LinearConstraintNotParallel,
                    df.DimensionReferencesInvalid,
                ):
                    self.dimensions.update(bad)
                else:
                    self.other = True
        if self.errors:
            return DB.FailureProcessingResult.ProceedWithRollBack
        return DB.FailureProcessingResult.Continue


def _manager(e):
    m = e.MEPModel if isinstance(e, DB.FamilyInstance) else e
    return getattr(m, 'ConnectorManager', None)


def _ends(e):
    cm = _manager(e)
    if not cm:
        return []
    return [c for c in cm.Connectors if c.ConnectorType != DB.ConnectorType.Logical]


def _refs(c):
    return [
        r
        for r in c.AllRefs
        if r.Owner.Id != c.Owner.Id and r.ConnectorType != DB.ConnectorType.Logical and c.IsConnectedTo(r)
    ]


def _port(c):
    shape = c.Shape
    cs = c.CoordinateSystem
    dims = (
        (c.Radius,)
        if shape == DB.ConnectorProfileType.Round
        else (c.Width, c.Height)
        if shape in (DB.ConnectorProfileType.Rectangular, DB.ConnectorProfileType.Oval)
        else ()
    )
    try:
        flow = c.Direction
    except Exception:
        flow = DB.FlowDirectionType.Bidirectional
    return dict(
        id=c.Id, domain=c.Domain, p=c.Origin, z=cs.BasisZ, x=cs.BasisX, shape=shape, size=dims, flow=flow
    )


def _equal(a, b):
    return a.DistanceTo(b) <= _FT


def _external(c, target_id):
    return set((r.Owner.Id, r.Id) for r in _refs(c) if r.Owner.Id != target_id)


def _snapshot(e):
    mep = getattr(e, 'MEPModel', None)
    if mep:
        for method in ('GetElectricalSystems', 'GetAssignedElectricalSystems'):
            read = getattr(mep, method, None)
            if read and read():
                raise ValueError('У элемента есть электрическая цепь. Замена отменена.')
    all_ports, linked = [], []
    for c in _ends(e):
        refs = _refs(c)
        if c.Domain not in (_HVAC, _PIPE):
            if refs or (c.Domain == DB.Domain.DomainElectrical and c.MEPSystem is not None):
                raise ValueError(
                    'У элемента есть подключение к другой сети. Для замены требуется сохранить и её.'
                )
            continue
        a = _port(c)
        if not refs and c.MEPSystem is not None:
            raise ValueError(
                'У свободного патрубка осталась связь с системой. Проверьте подключения перед заменой.'
            )
        all_ports.append(a)
        if not refs:
            continue
        if len(refs) != 1:
            raise ValueError('На одном патрубке несколько стыков. Автоматическая замена отменена.')
        r = refs[0]
        if not _equal(a['p'], r.Origin):
            raise ValueError('Патрубок и ответная часть уже смещены. Проверьте стык.')
        a['peer'] = (r.Owner.Id, r.Id)
        a['system'] = c.MEPSystem.Id if c.MEPSystem else None
        a['neighbours'] = [
            dict(_port(p), external=_external(p, e.Id)) for p in _ends(r.Owner) if p.Domain == c.Domain
        ]
        linked.append(a)
    if linked:
        return linked
    # Для свободного оборудования приоритет имеет воздух, затем трубопроводы.
    for domain in (_HVAC, _PIPE):
        ports = [p for p in all_ports if p['domain'] == domain]
        if ports:
            return ports
    return []


def _peer(doc, a):
    owner, number = a['peer']
    e = doc.GetElement(owner)
    c = _manager(e).Lookup(number) if e else None
    if not c:
        raise ValueError('Revit изменил ответную часть. Замена отменена.')
    return c


def _fits(a, b):
    if a['domain'] != b['domain'] or a['shape'] != b['shape']:
        return False
    if a['flow'] != b['flow'] and DB.FlowDirectionType.Bidirectional not in (a['flow'], b['flow']):
        return False
    return all(abs(x - y) <= _FT for x, y in zip(a['size'], b['size']))


def _turned(v, theta):
    co, si = math.cos(theta), math.sin(theta)
    return DB.XYZ(v.X * co - v.Y * si, v.X * si + v.Y * co, v.Z)


def _theta(a, b):
    return math.atan2(b.X * a.Y - b.Y * a.X, b.X * a.X + b.Y * a.Y)


def _rotation(a, b):
    if abs(a['z'].Z) < 0.999999:
        return _theta(a['z'], b['z'])
    if len(a['size']) == 2:
        t = _theta(a['x'], b['x'])
        return min((t, t - math.pi, t + math.pi), key=abs)
    return 0.0


def _aligned(a, b, angle):
    if _turned(b['z'], angle).DotProduct(a['z']) < _COS:
        return False
    return len(a['size']) != 2 or abs(_turned(b['x'], angle).DotProduct(a['x'])) >= _COS


def _solve(ports, candidates):
    # Номера коннекторов между семействами не переносим. Для каждой
    # возможной пары проверяем один жёсткий поворот и перенос всех стыков.
    def compatible(a):
        return [b for b in candidates if _fits(a, b)]

    first = min(ports, key=lambda a: (len(compatible(a)), abs(a['z'].Z)))
    answers = []
    for ref in compatible(first):
        theta = _rotation(first, ref)
        if not _aligned(first, ref, theta):
            continue
        mapping = {}
        for a in ports:
            choices = [
                b
                for b in compatible(a)
                if b['id'] not in mapping.values()
                and _aligned(a, b, theta)
                and _equal(a['p'].Subtract(first['p']), _turned(b['p'].Subtract(ref['p']), theta))
            ]
            if len(choices) != 1:
                break
            mapping[a['id']] = choices[0]['id']
        if len(mapping) == len(ports):
            answers.append(
                (abs(theta), ref['p'].DistanceTo(first['p']), theta, ref['p'], first['p'], mapping)
            )
    if not answers:
        raise ValueError(
            'Патрубки не совмещаются. Проверьте размеры, направление и расстояние между ними. Исходные подключения сохранены.'
        )
    return min(answers, key=lambda x: x[:2])[2:]


def _free_axis(ports, candidates):
    # У несоединённого прибора длина и сечение могут измениться.
    # Ось задают центры двух противоположных патрубков, а не габарит,
    # в который часто включена зона обслуживания.
    if len(ports) != 2 or ports[0]['z'].DotProduct(ports[1]['z']) > -_COS:
        return None
    other = [b for b in candidates if b['domain'] == ports[0]['domain']]
    if len(other) != 2 or other[0]['z'].DotProduct(other[1]['z']) > -_COS:
        return None
    first, last = ports
    direction = last['p'].Subtract(first['p']).Normalize()
    if abs(direction.DotProduct(first['z'])) < _COS:
        return None
    choices = []
    for b, c in (other, other[::-1]):
        theta = _rotation(first, b)
        newdir = c['p'].Subtract(b['p']).Normalize()
        if (
            _turned(newdir, theta).DotProduct(direction) < _COS
            or _turned(b['z'], theta).DotProduct(first['z']) < _COS
        ):
            continue
        if any(
            x['flow'] != y['flow'] and DB.FlowDirectionType.Bidirectional not in (x['flow'], y['flow'])
            for x, y in ((first, b), (last, c))
        ):
            continue
        mismatch = sum(int(not _fits(x, y)) for x, y in ((first, b), (last, c)))
        choices.append((mismatch, abs(theta), theta, b, c))
    if not choices:
        raise ValueError('Не удалось совместить продольные оси и направления патрубков.')
    _, _, theta, b, c = min(choices, key=lambda x: x[:2])
    center = b['p'].Add(c['p']).Multiply(0.5)
    dest = first['p'].Add(last['p']).Multiply(0.5)
    for a, new in ((first, b), (last, c)):
        a['p'] = dest.Add(_turned(new['p'].Subtract(center), theta))
        a['size'], a['shape'] = new['size'], new['shape']
        a['x'] = _turned(new['x'], theta)
    return theta, center, dest, {first['id']: b['id'], last['id']: c['id']}


def _move(doc, inst, ports):
    candidates = [_port(c) for c in _ends(inst) if c.Domain in (_HVAC, _PIPE)]
    free = 'peer' not in ports[0]
    fit = _free_axis(ports, candidates) if free else None
    if free and not fit and len(ports) == 1:
        others = [p for p in candidates if p['domain'] == ports[0]['domain']]
        if len(others) == 1:
            ports[0]['size'], ports[0]['shape'] = others[0]['size'], others[0]['shape']
    angle, center, dest, mapping = fit or _solve(ports, candidates)
    if abs(angle) > 1.0e-9:
        axis = DB.Line.CreateBound(center, center.Add(DB.XYZ.BasisZ))
        DB.ElementTransformUtils.RotateElement(doc, inst.Id, axis, angle)
        doc.Regenerate()
    if not _equal(center, dest):
        DB.ElementTransformUtils.MoveElement(doc, inst.Id, dest.Subtract(center))
        doc.Regenerate()
    return mapping


def _verify(doc, e, ports, mapping, level_id, host_id, typ, check_links):
    if e is None or e.GetTypeId() != typ or e.LevelId != level_id:
        raise ValueError('Не удалось сохранить тип или уровень элемента.')
    if host_id is not None and (not e.Host or e.Host.Id != host_id):
        raise ValueError('При замене изменилась основа элемента.')
    for a in ports:
        c = _manager(e).Lookup(mapping[a['id']])
        if not c:
            raise ValueError('После замены пропал патрубок.')
        b = _port(c)
        if not _equal(a['p'], b['p']) or not _fits(a, b) or not _aligned(a, b, 0.0):
            raise ValueError('При замене сдвинулся патрубок. Проверьте семейство.')
        if 'peer' not in a:
            continue
        r = _peer(doc, a)
        for ref in a['neighbours']:
            neighbour = _manager(r.Owner).Lookup(ref['id'])
            if not neighbour:
                raise ValueError('Изменились патрубки соседнего элемента.')
            if check_links and _external(neighbour, e.Id) != ref['external']:
                raise ValueError('Изменились подключения соседней детали сети.')
            q = _port(neighbour)
            if (
                not _equal(ref['p'], q['p'])
                or not _aligned(ref, q, 0.0)
                or ref['shape'] != q['shape']
                or any(abs(u - v) > _FT for u, v in zip(ref['size'], q['size']))
            ):
                raise ValueError('При замене изменилась соседняя деталь сети.')
        if check_links:
            if not c.IsConnectedTo(r) or len(_refs(c)) != 1:
                raise ValueError('Не удалось восстановить исходный стык.')
            if a['system'] is not None and (not c.MEPSystem or c.MEPSystem.Id != a['system']):
                raise ValueError('При замене изменилась инженерная система.')


def _free_copy(doc, old, symbol, point):
    if (
        point is None
        or old.Host is not None
        or not doc.GetElement(old.LevelId)
        or symbol.Family.FamilyPlacementType != DB.FamilyPlacementType.OneLevelBased
    ):
        raise ValueError('Эти типы нельзя заменить с сохранением основы и отметки.')
    new = doc.Create.NewFamilyInstance(
        point, symbol, doc.GetElement(old.LevelId), StructuralType.NonStructural
    )
    doc.Regenerate()
    for attr, flag, method in (
        ('FacingFlipped', 'CanFlipFacing', 'flipFacing'),
        ('HandFlipped', 'CanFlipHand', 'flipHand'),
    ):
        if getattr(old, attr) != getattr(new, attr) and getattr(new, flag):
            getattr(new, method)()
    doc.Regenerate()
    angle = old.Location.Rotation - new.Location.Rotation
    if abs(angle) > 1.0e-9:
        DB.ElementTransformUtils.RotateElement(
            doc, new.Id, DB.Line.CreateBound(point, point.Add(DB.XYZ.BasisZ)), angle
        )
    doc.Regenerate()
    if not _equal(point, new.Location.Point):
        DB.ElementTransformUtils.MoveElement(doc, new.Id, point.Subtract(new.Location.Point))
    old_id = old.Id
    removed = doc.Delete(old_id)
    if any(i != old_id for i in removed):
        raise ValueError('Замена удаляет зависимые элементы. Операция отменена.')
    return new


def replace(doc, sample, target, confirm=None):
    if not isinstance(sample, DB.FamilyInstance) or not isinstance(target, DB.FamilyInstance):
        raise ValueError('Выберите два экземпляра семейств.')
    sample_id, target_id = sample.Id, target.Id
    try:
        return _attempt(doc, sample, target, False, None)
    except RetryDimensions:
        # Revit уже отменил первую группу. После отката ссылки на прежние
        # экземпляры и коннекторы могут стать недействительными.
        return _attempt(doc, doc.GetElement(sample_id), doc.GetElement(target_id), True, confirm)


def _attempt(doc, sample, target, retry, confirm):
    if sample.Id == target.Id or sample.GetTypeId() == target.GetTypeId():
        raise ValueError('Уже выбран тот же тип. Изменений нет.')
    if target.Pinned or target.GroupId != DB.ElementId.InvalidElementId:
        raise ValueError('Элемент закреплён или входит в группу. Замена отменена.')
    if target.Location is None or not hasattr(target.Location, 'Point'):
        raise ValueError('Для замены нужен экземпляр с точкой вставки.')
    sym = sample.Symbol
    level = target.LevelId
    host = target.Host.Id if target.Host else None
    pt = getattr(target.Location, 'Point', None)
    if sample.Category is None or target.Category is None:
        raise ValueError('У выбранного элемента отсутствует категория.')
    same = sample.Category.Id == target.Category.Id and sym.Id in target.GetValidTypes()
    ports = _snapshot(target)
    if ports and 'peer' not in ports[0] and not any(c.Domain == ports[0]['domain'] for c in _ends(sample)):
        ports = []
    connected = [a for a in ports if 'peer' in a]
    if not same and (connected or _manager(target) and any(c.MEPSystem for c in _ends(target))):
        raise ValueError('Нельзя заменить подключённый элемент другим классом без потери связей.')
    dims = Dimensions(doc, target)
    group = DB.TransactionGroup(doc, 'Как у тебя')
    tx = DB.Transaction(doc, 'Замена по образцу')
    failure = _Failures()
    try:
        if group.Start() != DB.TransactionStatus.Started or tx.Start() != DB.TransactionStatus.Started:
            raise ValueError('Не удалось начать замену.')
        opts = tx.GetFailureHandlingOptions()
        tx.SetFailureHandlingOptions(
            opts.SetClearAfterRollback(True).SetForcedModalHandling(True).SetFailuresPreprocessor(failure)
        )
        if retry:
            dims.detach(doc)
        if not sym.IsActive:
            sym.Activate()
            doc.Regenerate()
        for a in connected:
            _manager(target).Lookup(a['id']).DisconnectFrom(_peer(doc, a))
        if connected:
            doc.Regenerate()
        if same:
            new_id = target.ChangeTypeId(sym.Id)
            if new_id != DB.ElementId.InvalidElementId:
                target = doc.GetElement(new_id)
        else:
            target = _free_copy(doc, target, sym, pt)
        doc.Regenerate()
        ident = target.Id
        mapping = _move(doc, target, ports) if ports else {}
        if not ports and pt is not None and not _equal(pt, target.Location.Point):
            DB.ElementTransformUtils.MoveElement(doc, ident, pt.Subtract(target.Location.Point))
            doc.Regenerate()
        _verify(doc, target, ports, mapping, level, host, sym.Id, False)
        for a in connected:
            c = _manager(target).Lookup(mapping[a['id']])
            r = _peer(doc, a)
            if not c.IsConnectedTo(r):
                c.ConnectTo(r)
        doc.Regenerate()
        _verify(doc, target, ports, mapping, level, host, sym.Id, True)
        if retry:
            dims.rebuild(doc, target)
        if tx.Commit() != DB.TransactionStatus.Committed:
            if (
                not retry
                and not failure.other
                and failure.dimensions
                and failure.dimensions.issubset(dims.ids)
            ):
                raise RetryDimensions(failure.errors[0])
            if failure.errors:
                raise ValueError(
                    'Revit отклонил замену. Исходный элемент сохранён. Причина от Revit — '
                    + failure.errors[0]
                )
            raise ValueError('Revit отменил замену.')
        target = doc.GetElement(ident)
        _verify(doc, target, ports, mapping, level, host, sym.Id, True)
        if not ports and pt is not None and not _equal(pt, target.Location.Point):
            raise ValueError('При замене изменилась точка вставки.')
        dims.verify(doc, target, retry, confirm)
        if group.Assimilate() != DB.TransactionStatus.Committed:
            raise ValueError('Revit не подтвердил замену.')
        return ident, len(connected)
    finally:
        if tx.GetStatus() == DB.TransactionStatus.Started:
            tx.RollBack()
        if group.GetStatus() == DB.TransactionStatus.Started:
            group.RollBack()
        tx.Dispose()
        group.Dispose()
