# -*- coding: utf-8 -*-
"""Выноски по оси: марка относительно точки привязки -> строго вертикальная
или строго горизонтальная выноска.

Правило: марка выше/ниже точки привязки -> выноска строго вертикальная,
марка левее/правее -> выноска строго горизонтальная (по преобладанию смещения,
как в «Сбросе марок» и «Выноске по оси»).

Точка привязки не уезжает, расстояние от неё до марки сохраняется (своё у
каждой марки), излом выноски снимается. Марка встаёт так, что линия выноски
идёт в ближний край марки - текст не задевается.

    import xyz_leadaxis
    xyz_leadaxis.align(doc, uidoc, tags)   # tags - список IndependentTag
"""
from Autodesk.Revit.DB import (IndependentTag, LeaderEndCondition, Transaction,
                               TransactionGroup)

FT_MM = 304.8


def _first_ref(tag):
    """Первый элемент, на который ссылается марка."""
    try:
        for r in tag.GetTaggedReferences():
            return r
    except Exception:
        pass
    return None


def _is_elev_mark(doc, tag):
    """Марки-отметки взрыв-схемы ведёт свой обработчик - их не трогаем."""
    try:
        sym = doc.GetElement(tag.GetTypeId())
        return u'Отметка_Схемы' in (sym.FamilyName or u'')
    except Exception:
        return False


def _side_and_gap(R, U, old_head, p, rel):
    """Сторона марки относительно точки привязки и расстояние до её ближнего края.

    Сторона - по преобладанию смещения: |сдвиг по горизонтали| >= |сдвиг по
    вертикали| -> марка сбоку (выноска горизонтальная), иначе - сверху/снизу
    (выноска вертикальная). Расстояние - текущее, по этой же оси, в единицах вида.
    """
    u0, v0, u1, v1 = rel
    oh_u, oh_v = old_head.DotProduct(R), old_head.DotProduct(U)
    p_u, p_v = p.DotProduct(R), p.DotProduct(U)
    du, dv = oh_u - p_u, oh_v - p_v
    if abs(du) >= abs(dv):
        if du >= 0:
            return 'right', (oh_u + u0) - p_u
        return 'left', p_u - (oh_u + u1)
    if dv >= 0:
        return 'up', (oh_v + v0) - p_v
    return 'down', p_v - (oh_v + v1)


def align(doc, uidoc, tags):
    """Выровнять выноски марок по оси. Возвращает (короткая строка, отчёт).

    Меняет только положение марки (TagHeadPosition) и излом выноски; точка
    привязки (конец выноски) остаётся там, где была. Всё - в одной группе
    транзакций, откат - одним Ctrl+Z.
    """
    import xyz_axis
    stack_tags = xyz_axis.stack_tags_mod()

    view = doc.ActiveView
    R, U = view.RightDirection, view.UpDirection
    mm = view.Scale / FT_MM
    head_for = xyz_axis.reset_tags_mod().head_for

    items = []
    skipped = 0
    tg = TransactionGroup(doc, u"Выноски по оси")
    tg.Start()
    try:
        # 1. Точка привязки и снятие излома
        t = Transaction(doc, u"Выноски по оси: подготовка")
        t.Start()
        for tag in tags:
            ref = _first_ref(tag)
            if ref is None or _is_elev_mark(doc, tag):
                skipped += 1
                continue
            try:
                if not tag.HasLeader:
                    skipped += 1
                    continue
                old_head = tag.TagHeadPosition
                p = tag.GetLeaderEnd(ref)
                items.append((tag, ref, p, old_head))
            except Exception:
                skipped += 1
        # РР·Р»РѕРј СЃРЅРёРјР°РµС‚СЃСЏ Сѓ РІСЃРµС… РјР°СЂРѕРє СЂР°Р·РѕРј: РґРІР° РїРµСЂРµСЃС‡С‘С‚Р° РЅР° РІСЃСЋ РІС‹Р±РѕСЂРєСѓ,
        # Р° РЅРµ РЅР° РєР°Р¶РґСѓСЋ РјР°СЂРєСѓ - РЅР° 227 РјР°СЂРєР°С… СЌС‚Рѕ РјРёРЅСѓС‚С‹ РІРјРµСЃС‚Рѕ СЃРµРєСѓРЅРґ.
        for (tag, ref, p, old_head) in items:
            try:
                tag.HasLeader = False
            except Exception:
                pass
        doc.Regenerate()
        for (tag, ref, p, old_head) in items:
            try:
                tag.HasLeader = True
                tag.LeaderEndCondition = LeaderEndCondition.Free
            except Exception:
                pass
        doc.Regenerate()
        for (tag, ref, p, old_head) in items:
            try:
                tag.SetLeaderEnd(ref, p)
            except Exception:
                pass
        t.Commit()
        if not items:
            tg.RollBack()
            return u'', u"Нет марок с выноской - выравнивать нечего."

        # 2. Точный габарит голов марок (транзакция откатывается)
        rels = stack_tags.measure_exact(doc, view, [it[0] for it in items], R, U, mm)

        # 3. Расстановка
        t = Transaction(doc, u"Выноски по оси")
        t.Start()
        vert = 0
        horiz = 0
        bad = 0
        sides = []
        for (tag, ref, p, old_head), rel in zip(items, rels):
            if rel is None:
                rel = (-6 * mm, -2.5 * mm, 6 * mm, 2.5 * mm)
            side, gap = _side_and_gap(R, U, old_head, p, rel)
            gap = max(gap, 0.0)
            p_u, p_v = p.DotProduct(R), p.DotProduct(U)
            hu, hv = head_for(side, p_u, p_v, rel, gap, True, old_head.DotProduct(R))
            head = p + R * (hu - p_u) + U * (hv - p_v)
            tag.TagHeadPosition = head
            tag.SetLeaderEnd(ref, p)
            # Излом - на самой оси выноски: точка присоединения выноски это
            # середина ближнего края марки, а она строго по оси от точки
            # привязки. Излом в середине отрезка «точка - точка присоединения»
            # оставляет линию прямой, без перелома.
            if side == 'right':
                att = p + R * gap
            elif side == 'left':
                att = p - R * gap
            elif side == 'up':
                att = p + U * gap
            else:
                att = p - U * gap
            try:
                tag.SetLeaderElbow(ref, p + (att - p) * 0.5)
            except Exception:
                bad += 1
            sides.append(side)
            if side in ('up', 'down'):
                vert += 1
            else:
                horiz += 1
        t.Commit()

        # 4. Проверка: конец выноски на месте, излом строго на оси
        strict = 0
        checked = 0
        tol = 0.05 * mm
        for (tag, ref, p, old_head), side in zip(items, sides):
            try:
                end = tag.GetLeaderEnd(ref)
                elbow = tag.GetLeaderElbow(ref)
            except Exception:
                continue
            checked += 1
            du = elbow.DotProduct(R) - p.DotProduct(R)
            dv = elbow.DotProduct(U) - p.DotProduct(U)
            on_axis = (abs(du) < tol) if side in ('up', 'down') else (abs(dv) < tol)
            keep = (abs((end - p).DotProduct(R)) < tol
                    and abs((end - p).DotProduct(U)) < tol)
            if on_axis and keep:
                strict += 1
        tg.Assimilate()
    except Exception:
        try:
            if tg.HasStarted() and not tg.HasEnded():
                tg.RollBack()
        except Exception:
            pass
        raise

    msg = u"Выровнено марок: {}".format(len(items))
    msg += u"\nСтрого вертикальных выносок: {}".format(vert)
    msg += u"\nСтрого горизонтальных выносок: {}".format(horiz)
    msg += u"\nПроверено строго по оси: {} из {}".format(strict, checked)
    if bad:
        msg += u"\nИзлом не поставился у {} марок".format(bad)
    if skipped:
        msg += u"\nПропущено (без выноски, без элемента, отметки взрыв-схемы): {}".format(skipped)
    short = u"выровнено {} (верт. {}, гор. {}), строго по оси {} из {}".format(
        len(items), vert, horiz, strict, checked)
    return short, msg


def tags_in_view(doc, view):
    """Все марки вида."""
    from Autodesk.Revit.DB import FilteredElementCollector
    return [e for e in FilteredElementCollector(doc, view.Id).OfClass(IndependentTag)]


def selected_tags(doc, uidoc):
    """Выделенные марки."""
    tags = [doc.GetElement(i) for i in uidoc.Selection.GetElementIds()]
    return [t for t in tags if isinstance(t, IndependentTag)]
