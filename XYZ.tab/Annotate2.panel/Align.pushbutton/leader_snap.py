# -*- coding: utf-8 -*-
"""
«Конец выноски — в центр элемента» — команда кнопки «По красоте».

У выделенных марок с выноской «Со свободным концом» конец выноски
переносится в центр элемента, на который указывает марка:
  - труба, воздуховод, лоток, короб — в середину участка (на оси);
  - всё остальное (воздухораспределители, решётки, клапаны, арматура) — в центр
    ВИДИМОЙ геометрии элемента на виде: точка вставки у таких семейств стоит
    у края или сбоку от контура, а инженеру нужен центр того, что видно.
    Если видимой геометрии нет — в центр габарита, и только затем в точку
    вставки.
Работает и на взрыв-схемах: учитывается смещение набора разноса.
Голова марки и излом выноски не двигаются.

Вызов из script.py:   leader_snap.run(doc, uidoc, tags)
Ядро (нужна открытая транзакция): snap_tags(doc, view, tags) -> (n, skipped)
"""
from Autodesk.Revit.DB import (
    Curve, DisplacementElement, ElementId, FilteredElementCollector,
    LeaderEndCondition, LocationCurve, LocationPoint, Line, Options, Transaction,
    ViewDetailLevel, XYZ,
)



def _iv(eid):
    try:
        return eid.Value
    except Exception:
        return eid.IntegerValue


def _disp_map(doc, view):
    out = {}
    try:
        for de in FilteredElementCollector(doc, view.Id).OfClass(DisplacementElement):
            d = de.GetAbsoluteDisplacement()
            for i in de.GetDisplacedElementIds():
                out[_iv(i)] = d
    except Exception:
        pass
    return out


_CENTERS = {}


def _bbox(el, view):
    """Габарит элемента. В Revit 2025 get_BoundingBox требует вид, раньше - нет."""
    for args in ((view,), (None,), ()):
        try:
            bb = el.get_BoundingBox(*args)
        except Exception:
            continue
        if bb is not None:
            return bb
    return None


def _face_edges(face):
    """Рёбра грани. В Revit 2025 у Face нет Edges - есть EdgeLoops."""
    out = []
    try:
        loops = face.EdgeLoops
    except Exception:
        try:
            for e in face.Edges:
                out.append(e)
        except Exception:
            pass
        return out
    try:
        for lp in loops:
            try:
                for e in lp:
                    out.append(e)
            except Exception:
                pass
    except Exception:
        pass
    return out


def _curve_pts(c):
    """Точки кривой: концы и середина."""
    try:
        pts = [c.GetEndPoint(0), c.GetEndPoint(1)]
    except Exception:
        return []
    try:
        pts.append(c.Evaluate(0.5, True))
    except Exception:
        pass
    return pts


def _geo_points(el):
    """Точки видимой геометрии элемента (мировые координаты).

    Собираются: тела (рёбра граней), вложенные семейства и плоские кривые.
    """
    try:
        opts = Options()
        opts.ComputeReferences = False
        opts.IncludeNonVisibleObjects = False
        opts.DetailLevel = ViewDetailLevel.Fine
        geo = el.get_Geometry(opts)
    except Exception:
        return []
    pts = []

    def walk(items):
        for obj in items:
            faces = None
            try:
                faces = obj.Faces
            except Exception:
                faces = None
            if faces is not None:
                for f in faces:
                    for e in _face_edges(f):
                        try:
                            c = e.AsCurve()
                        except Exception:
                            c = None
                        if c is not None:
                            pts.extend(_curve_pts(c))
                continue
            inst = None
            try:
                inst = obj.GetInstanceGeometry()
            except Exception:
                inst = None
            if inst is not None:
                try:
                    walk(inst)
                    continue
                except Exception:
                    pass
            try:
                for q in obj:
                    try:
                        if isinstance(q, Curve):
                            pts.extend(_curve_pts(q))
                    except Exception:
                        pass
            except Exception:
                pass
    try:
        walk(geo)
    except Exception:
        pass
    return pts


def _visible_center(el, view):
    """Центр видимой геометрии элемента в плоскости вида -> XYZ или None.

    Точка вставки у семейств (воздухораспределители, решётки, клапаны) часто
    стоит у края или вообще сбоку от видимого контура - поэтому берём центр
    того, что реально видно на виде. None - геометрии нет.
    """
    key = (_iv(el.Id), view.Id.Value)
    if key in _CENTERS:
        return _CENTERS[key]
    R, U, V = view.RightDirection, view.UpDirection, view.ViewDirection
    res = None
    pts = _geo_points(el)
    if pts:
        us = [p.DotProduct(R) for p in pts]
        vs = [p.DotProduct(U) for p in pts]
        ws = [p.DotProduct(V) for p in pts]
        p0 = pts[0]
        u = (min(us) + max(us)) * 0.5
        v = (min(vs) + max(vs)) * 0.5
        w = sum(ws) / len(ws)
        res = (p0 + R * (u - p0.DotProduct(R)) + U * (v - p0.DotProduct(U))
               + V * (w - p0.DotProduct(V)))
    if res is None:
        bb = _bbox(el, view)
        if bb is not None:
            try:
                tr = bb.Transform
                res = (tr.OfPoint(bb.Min) + tr.OfPoint(bb.Max)) * 0.5
            except Exception:
                res = None
    if res is None:
        loc = el.Location
        if isinstance(loc, LocationPoint):
            res = loc.Point
    _CENTERS[key] = res
    return res


def _center(view, el, end, d):
    """Точка центра элемента (в положении на виде, т.е. со смещением d)."""
    loc = el.Location
    if isinstance(loc, LocationCurve):
        # середина участка (не ближайшая точка: конец выноски у тройника так и
        # оставался у тройника — инженер ждёт центр участка)
        return loc.Curve.Evaluate(0.5, True) + d
    # трубы/воздуховоды разобрали выше, остальное - по видимой геометрии:
    # точка вставки у воздухораспределителей стоит у края, а нужен центр.
    c = _visible_center(el, view)
    if c is not None:
        return c + d
    return None


def snap_tags(doc, view, tags):
    _CENTERS.clear()
    dmap = _disp_map(doc, view)
    n, skipped = 0, []
    for t in tags:
        try:
            if not t.HasLeader or t.LeaderEndCondition != LeaderEndCondition.Free:
                skipped.append((t, u"выноска не «Со свободным концом»"))
                continue
        except Exception:
            skipped.append((t, u"нет выноски"))
            continue
        moved = False
        for r in t.GetTaggedReferences():
            try:
                if _iv(r.LinkedElementId) > 0:
                    continue                      # элемент связи — не трогаем
            except Exception:
                pass
            el = doc.GetElement(r.ElementId)
            if el is None:
                continue
            try:
                end = t.GetLeaderEnd(r)
            except Exception:
                continue
            p = _center(view, el, end, dmap.get(_iv(el.Id), XYZ.Zero))
            if p is None:
                continue
            t.SetLeaderEnd(r, p)
            moved = True
        if moved:
            n += 1
        else:
            skipped.append((t, u"не удалось найти центр элемента"))
    return n, skipped


def run(doc, uidoc, tags):
    import xyz_forms as forms
    view = doc.ActiveView
    if not tags:
        forms.alert(u"Выделите марки с выноской «Со свободным концом».",
                    title=u"Конец выноски — в центр элемента")
        return
    t = Transaction(doc, u"Конец выноски — в центр элемента")
    t.Start()
    try:
        n, skipped = snap_tags(doc, view, tags)
        t.Commit()
    except Exception:
        t.RollBack()
        raise
    msg = u"Перенесено концов выносок: {} из {}.".format(n, len(tags))
    if skipped:
        why = {}
        for _, w in skipped:
            why[w] = why.get(w, 0) + 1
        msg += u"\n\nПропущено:\n" + u"\n".join(u"  {} — {}".format(k, v) for k, v in why.items())
        try:
            from System.Collections.Generic import List
            uidoc.Selection.SetElementIds(List[ElementId]([x.Id for x, _ in skipped]))
            msg += u"\n(пропущенные марки выделены)"
        except Exception:
            pass
    # Отчёт - без окна (db, 20.12.2026): модальное окно после команды тормозит
    # работу (Revit стоит, пока не нажмёшь ОК, и каждое окно тянет тему XAML).
    # Полный текст - в журнал Revit, короткая строка - в служебный лог.
    import xyz_report
    xyz_report.report(uidoc, msg + u"\n\nОтменить — Ctrl+Z.",
                      short=msg.split(u"\n")[0],
                      title=u"Конец выноски — в центр элемента")
