# -*- coding: utf-8 -*-
"""«Легенда обозначений» (lib/xyz_legend.py): что реально видно на видах выбранных листов → построчная
ведомость условных обозначений (обозначение — наименование — примечание) в виде-легенде Revit.

  collect(doc, sheets, name_param)  — только чтение: строки «категория · семейство · тип» с количеством,
                                      системами, листами и наименованием;
  build(doc, rows, opt)             — создаёт легенду (вызывать внутри транзакции): компонент легенды каждого
                                      типа + тексты по строкам + рамка таблицы.

Ограничения Revit API: вид-легенду и компонент легенды нельзя создать «с нуля» — только копией существующих.
Поэтому в проекте должна быть хотя бы одна легенда и хотя бы один компонент легенды (любой): он копируется,
а его «Тип компонента» меняется на нужный. Типы, которые Revit не пускает в легенду, остаются строкой без
картинки (в отчёте — «без обозначения»).
"""
from __future__ import division
import re
from Autodesk.Revit.DB import (XYZ, ElementId, FilteredElementCollector, BuiltInCategory, BuiltInParameter,
                               ElementTransformUtils, CopyPasteOptions, Transform, TextNote, TextNoteOptions,
                               TextNoteType, View, ViewType, ViewDuplicateOption, ViewDetailLevel, Line,
                               ParameterFilterElement, ElementMulticategoryFilter, CategoryType, Element,
                               ElementTypeGroup, HorizontalTextAlignment, Viewport, ViewSheet)
from System.Collections.Generic import List

FT = 304.8
PREFIX = u'db_Легенда_Обозначения'
MODEL_VIEWS = ('FloorPlan', 'CeilingPlan', 'EngineeringPlan', 'AreaPlan', 'Section', 'Elevation', 'Detail', 'ThreeD')

# категории, которые не бывают условным обозначением
_SKIP = ('OST_RvtLinks', 'OST_Lines', 'OST_Cameras', 'OST_VolumeOfInterest', 'OST_MEPSpaces', 'OST_Rooms',
         'OST_HVAC_Zones', 'OST_Areas', 'OST_DetailComponents', 'OST_IOSModelGroups', 'OST_SectionBox',
         'OST_DuctSystem', 'OST_PipingSystem', 'OST_Mass', 'OST_Levels', 'OST_Grids', 'OST_CLines',
         'OST_ProjectBasePoint', 'OST_SharedBasePoint', 'OST_Viewers', 'OST_Views', 'OST_Sheets')
# отмечены по умолчанию (оборудование и арматура) — остальное инженер включает сам
_MAIN = ('OST_MechanicalEquipment', 'OST_DuctTerminal', 'OST_DuctAccessory', 'OST_PipeAccessory',
         'OST_PlumbingFixtures', 'OST_Sprinklers', 'OST_PlumbingEquipment')
_ORDER = ('OST_MechanicalEquipment', 'OST_PlumbingEquipment', 'OST_DuctTerminal', 'OST_DuctAccessory',
          'OST_DuctCurves', 'OST_FlexDuctCurves', 'OST_DuctFitting', 'OST_DuctInsulations', 'OST_DuctLinings',
          'OST_PipeAccessory', 'OST_PlumbingFixtures', 'OST_Sprinklers', 'OST_PipeCurves', 'OST_FlexPipeCurves',
          'OST_PipeFitting', 'OST_PipeInsulations')
# «Направление взгляда» компонента легенды
COMP_VIEWS = ((u'План', -8), (u'Спереди', -7), (u'Сзади', -6), (u'Слева', -10), (u'Справа', -9), (u'3D', -3))
DETAIL = ((u'Высокий', 'Fine'), (u'Средний', 'Medium'), (u'Низкий', 'Coarse'))


def _bic(name):
    try:
        return int(getattr(BuiltInCategory, name))
    except Exception:
        return None


SKIP_IDS = set(x for x in (_bic(n) for n in _SKIP) if x is not None)
MAIN_IDS = set(x for x in (_bic(n) for n in _MAIN) if x is not None)
ORDER = dict((v, i) for i, v in enumerate(_bic(n) for n in _ORDER) if v is not None)


def idv(eid):
    try:
        return eid.Value
    except AttributeError:
        return eid.IntegerValue


def nat_key(text):
    parts = re.split(u'(\\d+)', text or u'')
    return [(0, int(p), u'') if p.isdigit() else (1, 0, p.lower()) for p in parts if p != u'']


def _name(el):
    try:
        return Element.Name.GetValue(el) or u''
    except Exception:
        return u''


def _pstr(el, name):
    if el is None or not name:
        return u''
    try:
        p = el.LookupParameter(name)
        if p is not None and p.HasValue:
            return (p.AsString() or p.AsValueString() or u'').strip()
    except Exception:
        pass
    return u''


# ------------------------------------------------------------------ чтение
def sheet_views(doc, sheet):
    """Виды модели на листе (планы, разрезы, 3D) — без легенд, чертёжных видов и спецификаций."""
    res, seen = [], set()
    for vpid in sheet.GetAllViewports():
        vp = doc.GetElement(vpid)
        v = doc.GetElement(vp.ViewId) if vp is not None else None
        if v is None or idv(v.Id) in seen or str(v.ViewType) not in MODEL_VIEWS:
            continue
        seen.add(idv(v.Id))
        res.append(v)
    return res


def hidden_by_filters(doc, view):
    """Id элементов, скрытых фильтрами вида (коллектор по виду фильтры видимости не учитывает)."""
    hid = set()
    try:
        fids = list(view.GetFilters())
    except Exception:
        return hid
    for fid in fids:
        try:
            if view.GetFilterVisibility(fid):
                continue
            try:
                if not view.GetIsFilterEnabled(fid):
                    continue
            except Exception:
                pass
            pfe = doc.GetElement(fid)
            if not isinstance(pfe, ParameterFilterElement):
                continue
            col = FilteredElementCollector(doc, view.Id).WherePasses(ElementMulticategoryFilter(pfe.GetCategories()))
            ef = pfe.GetElementFilter()
            if ef is not None:
                col = col.WherePasses(ef)
            for i in col.ToElementIds():
                hid.add(idv(i))
        except Exception:
            continue
    return hid


_TAIL = (u'из', u'с', u'со', u'для', u'на', u'по', u'и', u'в', u'от', u'до', u'длина', u'длиной', u'мм', u'цвет')


def common_name(names, fallback):
    """Одно наименование на строку: единственное, иначе общее начало (без хвоста с размером)."""
    names = [n for n in names if n]
    if not names:
        return fallback
    if len(set(names)) == 1:
        return names[0]
    a, b = min(names), max(names)
    i = 0
    while i < len(a) and i < len(b) and a[i] == b[i]:
        i += 1
    pref = a[:i]
    if i < len(a) or i < len(b):            # оборвали посреди слова/числа — откатиться до пробела
        j = pref.rfind(u' ')
        pref = pref[:j] if j > 0 else u''
    while True:                             # хвост без смысла: «Воздуховод из», «…, длина»
        pref = pref.rstrip(u' ,;:-–—xх×øØ∅⌀=(')
        j = pref.rfind(u' ')
        if j > 0 and pref[j + 1:].lower() in _TAIL:
            pref = pref[:j]
        else:
            break
    return pref if len(pref) >= 4 else fallback


def collect(doc, sheets, name_param=u'ADSK_Наименование', progress=None):
    """sheets — ViewSheet. Возвращает (rows, info): rows — список словарей (по типу), отсортирован;
    info — {'views': n, 'elements': n, 'hidden': n}. Модель не меняет."""
    rows, types = {}, {}
    n_views = n_el = n_hid = 0
    for si, sh in enumerate(sheets):
        num = (sh.SheetNumber or u'').strip()
        for v in sheet_views(doc, sh):
            n_views += 1
            hid = hidden_by_filters(doc, v)
            for el in FilteredElementCollector(doc, v.Id).WhereElementIsNotElementType():
                cat = el.Category
                if cat is None:
                    continue
                cid = idv(cat.Id)
                if cid in SKIP_IDS:
                    continue
                try:
                    if cat.CategoryType != CategoryType.Model:
                        continue
                except Exception:
                    continue
                tid = el.GetTypeId()
                if tid is None or idv(tid) < 0:
                    continue
                if idv(el.Id) in hid:
                    n_hid += 1
                    continue
                n_el += 1
                key = (cid, idv(tid))
                r = rows.get(key)
                if r is None:
                    t = doc.GetElement(tid)
                    fam = u''
                    try:
                        fam = t.FamilyName or u''
                    except Exception:
                        pass
                    r = dict(key=key, cat=cat.Name, cat_id=cid, type_id=idv(tid), family=fam, type=_name(t),
                             ids=set(), sheets=set(), views=set(), systems=set(), names={}, tname=_pstr(t, name_param),
                             main=cid in MAIN_IDS)
                    rows[key] = r
                r['ids'].add(idv(el.Id))
                r['sheets'].add(num)
                r['views'].add(v.Name)
                try:
                    p = el.get_Parameter(BuiltInParameter.RBS_SYSTEM_NAME_PARAM)
                    s = p.AsString() if p is not None else None
                    if s:
                        for x in s.split(u','):
                            if x.strip():
                                r['systems'].add(x.strip())
                except Exception:
                    pass
                if not r['tname'] and len(r['names']) < 40:
                    n = _pstr(el, name_param)
                    if n:
                        r['names'][n] = 1
        if progress:
            progress(si + 1, len(sheets))
    out = []
    for r in rows.values():
        fb = r['type'] if (not r['family'] or r['family'] == r['type']) else u'%s : %s' % (r['family'], r['type'])
        r['name'] = r['tname'] or common_name(list(r['names'].keys()), fb)
        if r['name'].startswith(u'!'):      # «! Не учитывать» — служебные семейства, в легенду не идут
            r['main'] = False
        r['count'] = len(r['ids'])
        r['sys_text'] = u', '.join(sorted(r['systems'], key=nat_key))
        r['sheet_text'] = u', '.join(sorted(r['sheets'], key=nat_key))
        out.append(r)
    out.sort(key=lambda r: (ORDER.get(r['cat_id'], 99), r['cat'], nat_key(r['family']), nat_key(r['type'])))
    return out, dict(views=n_views, elements=n_el, hidden=n_hid)


def merge_same(rows):
    """Типы одного семейства с одинаковым наименованием — одной строкой (обозначение — первого типа)."""
    out, seen = [], {}
    for r in rows:
        k = (r['cat_id'], r['family'], (r.get('name') or u'').strip().lower())
        m = seen.get(k)
        if m is None:
            m = dict(r)
            m['ids'] = set(r['ids'])
            m['systems'] = set(r['systems'])
            m['sheets'] = set(r['sheets'])
            m['merged'] = 1
            seen[k] = m
            out.append(m)
        else:
            m['ids'] |= r['ids']
            m['systems'] |= r['systems']
            m['sheets'] |= r['sheets']
            m['merged'] += 1
            m['main'] = m['main'] or r['main']
    for m in out:
        m['count'] = len(m['ids'])
        m['sys_text'] = u', '.join(sorted(m['systems'], key=nat_key))
        m['sheet_text'] = u', '.join(sorted(m['sheets'], key=nat_key))
    return out


def note_text(r, systems=True, count=False):
    parts = []
    if systems and r.get('sys_text'):
        parts.append(r['sys_text'])
    if count:
        parts.append(u'%d шт.' % r['count'])
    return u'; '.join(parts)


# ------------------------------------------------------------------ легенда
def find_seed(doc):
    """Любой компонент легенды проекта — образец для копирования (API не создаёт компонент с нуля)."""
    for e in FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_LegendComponents).WhereElementIsNotElementType():
        if doc.GetElement(e.OwnerViewId) is not None:
            return e
    return None


def legends(doc):
    return [v for v in FilteredElementCollector(doc).OfClass(View) if v.ViewType == ViewType.Legend and not v.IsTemplate]


def text_types(doc):
    """[(имя, Id)] типов текста; первым — тип по умолчанию без рамки."""
    res = []
    for t in FilteredElementCollector(doc).OfClass(TextNoteType):
        res.append((_name(t), t.Id))
    res.sort(key=lambda x: nat_key(x[0]))
    return res


def default_text_type(doc):
    try:
        t = doc.GetElement(doc.GetDefaultElementTypeId(ElementTypeGroup.TextNoteType))
        if t is not None and t.get_Parameter(BuiltInParameter.TEXT_BOX_VISIBILITY).AsInteger() == 0:
            return _name(t)
    except Exception:
        pass
    best = None
    for t in FilteredElementCollector(doc).OfClass(TextNoteType):
        try:
            if t.get_Parameter(BuiltInParameter.TEXT_BOX_VISIBILITY).AsInteger() != 0:
                continue
            h = t.get_Parameter(BuiltInParameter.TEXT_SIZE).AsDouble() * FT
        except Exception:
            continue
        if best is None or abs(h - 2.5) < best[0]:
            best = (abs(h - 2.5), _name(t))
    return best[1] if best else u''


def unique_name(doc, name):
    used = set(v.Name for v in FilteredElementCollector(doc).OfClass(View))
    if name not in used:
        return name
    i = 2
    while u'%s (%d)' % (name, i) in used:
        i += 1
    return u'%s (%d)' % (name, i)


def _place(doc, seed, lg, type_id, cview):
    """Копия образца в легенду с типом type_id. None — Revit не принял тип (нет картинки)."""
    ids = ElementTransformUtils.CopyElements(doc.GetElement(seed.OwnerViewId), List[ElementId]([seed.Id]), lg,
                                             Transform.Identity, CopyPasteOptions())
    c, extra = None, []
    lc = int(BuiltInCategory.OST_LegendComponents)
    for i in ids:                         # вместе с образцом копируются привязанные размеры — убрать
        e = doc.GetElement(i)
        if c is None and e is not None and e.Category is not None and idv(e.Category.Id) == lc:
            c = e
        else:
            extra.append(i)
    if extra:
        try:
            doc.Delete(List[ElementId](extra))
        except Exception:
            pass
    if c is None:
        return None
    ok = False
    try:
        p = c.get_Parameter(BuiltInParameter.LEGEND_COMPONENT)
        p.Set(ElementId(type_id))
        ok = idv(p.AsElementId()) == type_id
    except Exception:
        ok = False
    if not ok:
        try:
            doc.Delete(c.Id)
        except Exception:
            pass
        return None
    for cv in (cview, -8, -7):
        try:
            pv = c.get_Parameter(BuiltInParameter.LEGEND_COMPONENT_VIEW)
            if pv.AsInteger() == cv or pv.Set(cv):
                break
        except Exception:
            continue
    try:
        c.get_Parameter(BuiltInParameter.LEGEND_COMPONENT_DETAIL_LEVEL).Set(0)      # «От вида»
    except Exception:
        pass
    return c


def _text(doc, lg, x, y, w_sheet, text, tt_id):
    o = TextNoteOptions(tt_id)
    o.HorizontalAlignment = HorizontalTextAlignment.Left
    w = w_sheet
    try:
        w = max(TextNote.GetMinimumAllowedWidth(doc, tt_id), min(w, TextNote.GetMaximumAllowedWidth(doc, tt_id)))
    except Exception:
        pass
    return TextNote.Create(doc, lg.Id, XYZ(x, y, 0), w, text, o)


def _bb(el, lg):
    try:
        b = el.get_BoundingBox(lg)
        if b is not None:
            return b.Min.X, b.Min.Y, b.Max.X, b.Max.Y
    except Exception:
        pass
    return None


def build(doc, rows, opt):
    """Создать легенду. rows — [{'type_id', 'name', 'note'}]. opt: name, title, scale, cview, detail ('Fine'…),
    text_type (имя), w_name / w_note (мм на листе), grid (рамка), head (шапка).
    Вызывать внутри открытой транзакции. Возвращает dict(view=…, name=…, placed=n, nosym=[…], errors=[…])."""
    errs, nosym = [], []
    seed = find_seed(doc)
    lgs = legends(doc)
    if not lgs:
        raise Exception(u'В проекте нет ни одной легенды. Revit API не создаёт легенду с нуля: создай пустую '
                        u'(Вид → Легенды → Легенда) и запусти снова.')
    src = doc.GetElement(seed.OwnerViewId) if seed is not None else lgs[0]
    lg = doc.GetElement(src.Duplicate(ViewDuplicateOption.Duplicate))
    junk = [e.Id for e in FilteredElementCollector(doc, lg.Id).WhereElementIsNotElementType()
            if e.Category is not None and e.Id != lg.Id]
    for i in junk:
        try:
            if doc.GetElement(i) is not None:
                doc.Delete(i)
        except Exception:
            pass
    lg.Name = unique_name(doc, opt.get('name') or PREFIX)
    S = int(opt.get('scale') or 50)
    try:
        lg.Scale = S
    except Exception as ex:
        errs.append(u'масштаб: %s' % ex)
        S = lg.Scale
    try:
        lg.DetailLevel = getattr(ViewDetailLevel, opt.get('detail') or 'Fine')
    except Exception:
        pass
    tt_id = None
    for n, i in text_types(doc):
        if n == opt.get('text_type'):
            tt_id = i
    if tt_id is None:
        dn = default_text_type(doc)
        for n, i in text_types(doc):
            if n == dn:
                tt_id = i
    if tt_id is None:
        tt_id = doc.GetDefaultElementTypeId(ElementTypeGroup.TextNoteType)

    k = S / FT                              # мм на листе → футы модели
    pad = 2.0 * k
    w_name = float(opt.get('w_name') or 90)
    w_note = float(opt.get('w_note') or 45)
    cview = int(opt.get('cview') or -8)

    # 1) компоненты и тексты — в черновых местах, потом замер и расстановка
    items = []
    for r in rows:
        c = None
        if seed is not None:
            try:
                c = _place(doc, seed, lg, r['type_id'], cview)
            except Exception as ex:
                errs.append(u'%s: %s' % (r.get('name'), ex))
        if c is None:
            nosym.append(r.get('name') or u'')
        tn = _text(doc, lg, 0, 0, w_name / FT, r.get('name') or u'—', tt_id)
        tq = _text(doc, lg, 0, 0, w_note / FT, r['note'], tt_id) if r.get('note') else None
        items.append([r, c, tn, tq])
    heads = None
    if opt.get('head', True):
        heads = [_text(doc, lg, 0, 0, 40 / FT, u'Обозначение', tt_id),
                 _text(doc, lg, 0, 0, w_name / FT, u'Наименование', tt_id),
                 _text(doc, lg, 0, 0, w_note / FT, u'Примечание', tt_id)]
    title = _text(doc, lg, 0, 0, (40 + w_name + w_note) / FT, opt['title'], tt_id) if opt.get('title') else None
    doc.Regenerate()

    def size(el):
        b = _bb(el, lg) if el is not None else None
        return (b[2] - b[0], b[3] - b[1], b) if b else (0.0, 0.0, None)

    w_sym = 30.0 * k
    for it in items:
        w, h, b = size(it[1])
        w_sym = max(w_sym, w + 2 * pad)
    if heads:
        w_sym = max(w_sym, size(heads[0])[0] + 2 * pad)
    x1 = w_sym
    x2 = x1 + w_name * k + 2 * pad
    x3 = x2 + w_note * k + 2 * pad
    has_note = any(it[3] is not None for it in items)
    xr = x3 if has_note else x2

    def put(el, x, ytop, h_row, center_x=None):
        """Поставить элемент: по вертикали — в середину строки, по горизонтали — от x (или по центру колонки)."""
        w, h, b = size(el)
        if b is None:
            return
        tx = (center_x - (b[0] + b[2]) / 2.0) if center_x is not None else (x + pad - b[0])
        ty = (ytop - h_row / 2.0) - (b[1] + b[3]) / 2.0
        ElementTransformUtils.MoveElement(doc, el.Id, XYZ(tx, ty, 0))

    y = 0.0
    ys = [y]
    if title is not None:
        w, h, b = size(title)
        put(title, 0, h + 2 * pad, h + pad)
    if heads:
        hh = max(size(t)[1] for t in heads) + 2 * pad
        put(heads[0], 0, y, hh, center_x=w_sym / 2.0)
        put(heads[1], x1, y, hh)
        if has_note:
            put(heads[2], x2, y, hh)
        else:
            doc.Delete(heads[2].Id)
        y -= hh
        ys.append(y)
    placed = 0
    for r, c, tn, tq in items:
        hr = max(size(c)[1], size(tn)[1], size(tq)[1], 6.0 * k) + 2 * pad
        if c is not None:
            put(c, 0, y, hr, center_x=w_sym / 2.0)
            placed += 1
        put(tn, x1, y, hr)
        if tq is not None:
            put(tq, x2, y, hr)
        y -= hr
        ys.append(y)
    # 2) рамка таблицы
    if opt.get('grid', True):
        def ln(xa, ya, xb, yb):
            try:
                doc.Create.NewDetailCurve(lg, Line.CreateBound(XYZ(xa, ya, 0), XYZ(xb, yb, 0)))
            except Exception as ex:
                if len(errs) < 5:
                    errs.append(u'линия: %s' % ex)
        for yy in ys:
            ln(0, yy, xr, yy)
        for xx in [0, x1, x2] + ([x3] if has_note else []):
            ln(xx, ys[0], xx, ys[-1])
    doc.Regenerate()
    return dict(view=lg, name=lg.Name, placed=placed, nosym=nosym, errors=errs, rows=len(items))
