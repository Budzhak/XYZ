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
import math
import re
import time
from Autodesk.Revit.DB import (XYZ, ElementId, FilteredElementCollector, BuiltInCategory, BuiltInParameter,
                               ElementTransformUtils, CopyPasteOptions, Transform, TextNote, TextNoteOptions,
                               TextNoteType, View, ViewType, ViewDuplicateOption, ViewDetailLevel, Line,
                               ParameterFilterElement, ElementMulticategoryFilter, CategoryType, Element,
                               ElementTypeGroup, HorizontalTextAlignment, Viewport, ViewSheet, FamilySymbol)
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
# Набор проекций по эталону «Условные обозначения»: план → фасад → сбоку → 3D
PROJ_PLAN, PROJ_FRONT, PROJ_SIDE, PROJ_3D = -8, -7, -10, -3
PROJ_ETALON = (PROJ_PLAN, PROJ_FRONT, PROJ_SIDE, PROJ_3D)
PROJ_SETS = ((u'Одна — как раньше (вид по умолчанию)', (PROJ_PLAN,)),
             (u'Две — план и фасад', (PROJ_PLAN, PROJ_FRONT)),
             (u'Три — план, фасад, 3D', (PROJ_PLAN, PROJ_FRONT, PROJ_3D)),
             (u'Четыре — план, фасад, сбоку, 3D (по эталону)', PROJ_ETALON))
# фигурная скобка — семейство-аннотация из эталонного проекта Бересты
BRACE_FAMILY = u'ТипАн_Фигурная скобка'
BRACE_PARAM = u'Ширина'
# параметры длины штриха скобки — ищем по любому из имён (в проекте имя может отличаться)
BRACE_PARAMS = (u'Ширина', u'Ширина штриха', u'Длина', u'Длина штриха', u'Width', u'Length')
# ---- КАК ПОКАЗЫВАТЬ НАЗВАНИЕ ВИДА В ЛЕГЕНДЕ (переключается в одном месте) ----
#   u'column' — отдельная колонка «Вид» рядом с графикой (по умолчанию, решение инженера);
#   u'header' — название вида — заголовком над графикой;
#   u'both'   — и колонка, и заголовок;
#   u'none'   — не показывать (как было до 05.12.2026).
VIEW_NAME_MODE = u'column'
# ширина колонки «Вид», мм на листе
VIEW_COL_W = 50.0
# ---- ГДЕ СТАВИТЬ ОПИСАНИЕ ГРУППЫ ОДНОТИПНЫХ (в скобках) --------------------
#   u'prev'  — на строку ПРЕДЫДУЩЕЙ записи: описание группы должно встать в одну
#               строку с текстом предыдущей графы (требование инженера);
#   u'first' — на первую строку группы (как было раньше).
GROUP_DESC_PLACE = u'prev'
# марка изделия — для колонки «Описание» (эталон: марка + наименование)
MARK_PARAMS = (u'ADSK_Марка', u'Марка', u'ADSK_Обозначение')
# Расстановка компонентов: копия со смещением дешевле MoveElement (~0,16 с на элемент по замеру
# 05.12.2026), но если копия дольше этого порога — возвращаемся к MoveElement.
T_COPY_MAX = 0.12
DETAIL = ((u'Высокий', 'Fine'), (u'Средний', 'Medium'), (u'Низкий', 'Coarse'))
# группировка строк для режима «как ведомость Revit»: (подпись, признак строки)
GROUP_FIELDS = ((u'Семейство', 'family'), (u'Тип', 'type'), (u'Марка', 'mark'),
                (u'Наименование', 'name'), (u'Категория', 'category'))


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


def _mark(el):
    """Марка изделия (ADSK_Марка и т.п.) — для колонки «Описание»."""
    for p in MARK_PARAMS:
        v = _pstr(el, p)
        if v:
            return v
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
                             mark=_mark(t), main=cid in MAIN_IDS)
                    rows[key] = r
                r['ids'].add(idv(el.Id))
                r['sheets'].add(num)
                r['views'].add(v.Name)
                if not r.get('mark'):
                    r['mark'] = _mark(el)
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
        r['view_text'] = u', '.join(sorted(r['views'], key=nat_key))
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
            m['views'] = set(r.get('views') or [])
            m['merged'] = 1
            seen[k] = m
            out.append(m)
        else:
            m['ids'] |= r['ids']
            m['systems'] |= r['systems']
            m['sheets'] |= r['sheets']
            m['views'] |= set(r.get('views') or [])
            m['merged'] += 1
            m['main'] = m['main'] or r['main']
    for m in out:
        m['count'] = len(m['ids'])
        m['sys_text'] = u', '.join(sorted(m['systems'], key=nat_key))
        m['sheet_text'] = u', '.join(sorted(m['sheets'], key=nat_key))
        m['view_text'] = u', '.join(sorted(m.get('views') or [], key=nat_key))
    return out


def note_text(r, systems=True, count=False):
    parts = []
    if systems and r.get('sys_text'):
        parts.append(r['sys_text'])
    if count:
        parts.append(u'%d шт.' % r['count'])
    return u'; '.join(parts)


# ------------------------------------------------------------------ легенда

# -*- coding: utf-8 -*-
# ---- легенда: помощники и сборка (заменяет хвост файла) -------------------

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


def _italic_of(t):
    """Курсив ли у типа текста: True / False / None (неизвестно).

    В Revit 2025 у BuiltInParameter нет TEXT_ITALIC/TEXT_BOLD — курсив лежит в параметре
    типа «Курсив» (Yes/No), поэтому ищем его по имени.
    """
    try:
        p = t.get_Parameter(BuiltInParameter.TEXT_ITALIC)
        if p is not None and p.HasValue:
            return bool(p.AsInteger())
    except Exception:
        pass
    try:
        for p in t.Parameters:
            try:
                if p.Definition.Name in (u'Курсив', u'Italic') and p.HasValue:
                    return bool(p.AsInteger())
            except Exception:
                continue
    except Exception:
        pass
    return None


def _tt_info(t):
    """Сведения о типе текстового примечания: имя, курсив, кегль, рамка, выноска, фон, шрифт."""
    size = None
    try:
        p = t.get_Parameter(BuiltInParameter.TEXT_SIZE)
        if p is not None and p.HasValue:
            size = p.AsDouble() * FT
    except Exception:
        size = None
    box = None
    try:
        p = t.get_Parameter(BuiltInParameter.TEXT_BOX_VISIBILITY)
        if p is not None and p.HasValue:
            box = bool(p.AsInteger())
    except Exception:
        box = None
    leader = False
    bg = False
    font = u''
    try:
        for p in t.Parameters:
            try:
                nm = p.Definition.Name
            except Exception:
                continue
            try:
                if nm in (u'Стрелка выноски', u'Leader'):
                    eid = p.AsElementId()
                    leader = (eid is not None and idv(eid) >= 0)
            except Exception:
                pass
            try:
                if nm in (u'Фон', u'Background'):
                    bg = (p.AsValueString() or u'').lower().find(u'непрозрачн') >= 0
            except Exception:
                pass
            try:
                if nm in (u'Шрифт текста', u'Text Font', u'Шрифт'):
                    font = p.AsString() or u''
            except Exception:
                pass
    except Exception:
        pass
    return dict(name=_name(t), id=t.Id, italic=_italic_of(t), size=size, box=box,
                leader=leader, bg=bg, font=font)


def text_type_info(doc):
    """Типы текстового примечания проекта: [{'name','id','italic','size','box','leader','bg','font'}].

    size — кегль в мм, box — видима ли рамка текста, leader — стрелка выноски, bg — непрозрачный фон.
    """
    res = []
    for t in FilteredElementCollector(doc).OfClass(TextNoteType):
        res.append(_tt_info(t))
    res.sort(key=lambda x: nat_key(x['name']))
    return res


def _text_rank(i, want_font):
    """Чем меньше значение — тем лучше тип текста по умолчанию (0 — лучший)."""
    r = 0
    if i['italic']:
        r += 100
    if i['box']:
        r += 40
    if i['leader']:
        r += 20
    if i['bg']:
        r += 8
    if want_font and i['font'] and i['font'] != want_font:
        r += 4
    r += min(20, int(abs((i['size'] or 0.0) - 2.5) * 10))
    return r


def default_text_type(doc):
    """Тип текста по умолчанию: без курсива, без рамки, без выноски, кегль ~2.5 мм,
    шрифт — как у типа по умолчанию проекта. Если в проекте есть некурсивный тип — выбирается он.

    Детали шрифта — штатными средствами Revit (тип текстового примечания), своих костылей нет.
    """
    infos = text_type_info(doc)
    want_font = u''
    try:
        t = doc.GetElement(doc.GetDefaultElementTypeId(ElementTypeGroup.TextNoteType))
        if t is not None:
            want_font = _tt_info(t)['font']
    except Exception:
        pass
    best = None
    for i in infos:
        r = _text_rank(i, want_font)
        k = (r, nat_key(i['name']))
        if best is None or k < best[0]:
            best = (k, i)
    return best[1]['name'] if best else u''


def unique_name(doc, name):
    used = set(v.Name for v in FilteredElementCollector(doc).OfClass(View))
    if name not in used:
        return name
    i = 2
    while u'%s (%d)' % (name, i) in used:
        i += 1
    return u'%s (%d)' % (name, i)


def _pick_component(doc, ids):
    """Среди скопированных элементов — сам компонент легенды; привязанные размеры убрать."""
    lc = int(BuiltInCategory.OST_LegendComponents)
    c, extra = None, []
    for i in ids:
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
    return c


def _set_type(c, type_id):
    """Задать тип компонента легенды. False — Revit не принял тип."""
    try:
        p = c.get_Parameter(BuiltInParameter.LEGEND_COMPONENT)
        p.Set(ElementId(type_id))
        return idv(p.AsElementId()) == type_id
    except Exception:
        return False


def _set_view(c, cview):
    """Направление взгляда: cview, а если Revit его не берёт — план или фасад (как раньше)."""
    for cv in (cview, PROJ_PLAN, PROJ_FRONT):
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


def _place(doc, seed, lg, type_id, cview):
    """Копия образца из чужой легенды с типом type_id. None — Revit не принял тип (нет картинки)."""
    ids = ElementTransformUtils.CopyElements(doc.GetElement(seed.OwnerViewId), List[ElementId]([seed.Id]), lg,
                                             Transform.Identity, CopyPasteOptions())
    c = _pick_component(doc, ids)
    if c is None:
        return None
    if not _set_type(c, type_id):
        try:
            doc.Delete(c.Id)
        except Exception:
            pass
        return None
    _set_view(c, cview)
    return c


def _place_like(doc, master, type_id, cview):
    """Копия уже стоящего в этой легенде компонента с типом type_id и направлением cview.

    Копирование внутри одного вида заметно дешевле копирования из чужой легенды, поэтому так
    создаются все компоненты, кроме первого. None — Revit не принял тип (нет картинки).
    """
    view = doc.GetElement(master.OwnerViewId)
    ids = ElementTransformUtils.CopyElements(view, List[ElementId]([master.Id]), view,
                                             Transform.Identity, CopyPasteOptions())
    c = _pick_component(doc, ids)
    if c is None:
        return None
    if not _set_type(c, type_id):
        try:
            doc.Delete(c.Id)
        except Exception:
            pass
        return None
    _set_view(c, cview)
    return c


def _copy_same(doc, src, shift=None):
    """Точная копия компонента внутри легенды — тип и направление уже заданы.

    shift — XYZ смещения: копия сразу встаёт на место, MoveElement не нужен.
    """
    view = doc.GetElement(src.OwnerViewId)
    tr = Transform.Identity
    if shift is not None:
        tr = Transform.CreateTranslation(shift)
    ids = ElementTransformUtils.CopyElements(view, List[ElementId]([src.Id]), view,
                                             tr, CopyPasteOptions())
    return _pick_component(doc, ids)


def _drop(doc, ids, errs, what):
    """Удалить элементы пачкой (одним вызовом Revit дешевле); если пачка не прошла — по одному."""
    ids = [i for i in ids if i is not None and doc.GetElement(i) is not None]
    if not ids:
        return 0
    try:
        doc.Delete(List[ElementId](ids))
        return len(ids)
    except Exception:
        n = 0
        for i in ids:
            try:
                if doc.GetElement(i) is not None:
                    doc.Delete(i)
                    n += 1
            except Exception as ex:
                if len(errs) < 8:
                    errs.append(u'%s: %s' % (what, ex))
        return n


def _bb(el, lg):
    """Габариты элемента в системе координат вида. Текстовые заметки читаются только по виду."""
    try:
        b = el.get_BoundingBox(lg)
        if b is not None:
            return b.Min.X, b.Min.Y, b.Max.X, b.Max.Y
    except Exception:
        pass
    try:
        b = el.get_BoundingBox(None)
        if b is not None:
            return b.Min.X, b.Min.Y, b.Max.X, b.Max.Y
    except Exception:
        pass
    return None


def _sec_of(r, sections):
    """Номер раздела строки: 0 — основной, 1.. — по ключевым словам (эталон: Вентиляция / Кондиционирование)."""
    if not sections or len(sections) < 2:
        return 0
    hay = u' '.join([r.get('name') or u'', r.get('mark') or u'', r.get('family') or u'',
                     r.get('cat') or u'']).lower()
    for i in range(1, len(sections)):
        for k in (sections[i][1] or ()):
            if k and k.lower() in hay:
                return i
    return 0


def _grp_key(r):
    """Ключ группировки для скобок: первые знаки марки (эталон: ARUM…, ARUN…)."""
    m = (r.get('mark') or u'').strip()
    if m:
        return u'm:' + m[:4].lower()
    return u'n:' + (r.get('name') or u'').strip().lower()


def _fam_of(name):
    """Семейство из наименования «Семейство : Тип»."""
    n = (name or u'').strip()
    i = n.find(u' : ')
    return n[:i] if i > 0 else u''


def clear_legend(doc, lg):
    """Очистить вид-легенду от содержимого (для пересборки черновика)."""
    ids = [e.Id for e in FilteredElementCollector(doc, lg.Id).WhereElementIsNotElementType()
           if e.Category is not None and e.Id != lg.Id]
    n = 0
    for i in ids:
        try:
            if doc.GetElement(i) is not None:
                doc.Delete(i)
                n += 1
        except Exception:
            pass
    return n


def brace_symbol(doc):
    """Символ семейства-аннотации «фигурная скобка» — как в эталоне Бересты.

    Сначала — точное имя BRACE_FAMILY, потом любое семейство, в названии которого
    есть «скобк» или «brace»: имя в проекте инженера может отличаться, а без
    семейства скобки рисуются простыми линиями (не то, что просил инженер).
    """
    best = None
    for fs in FilteredElementCollector(doc).OfClass(FamilySymbol):
        try:
            if fs.Category is None:
                continue
            nm = fs.FamilyName or u''
            if nm == BRACE_FAMILY:
                return fs
            low = nm.lower()
            if u'скобк' in low or u'brace' in low:
                cat = u''
                try:
                    cat = (fs.Category.Name or u'').lower()
                except Exception:
                    cat = u''
                if u'аннотац' in cat or u'annotation' in cat:
                    return fs              # аннотация — годится сразу
                if best is None:
                    best = fs
        except Exception:
            pass
    return best


def _brace_param(inst):
    """Параметр длины штриха скобки («Ширина» и похожие имена)."""
    try:
        for p in inst.Parameters:
            try:
                nm = p.Definition.Name or u''
                if nm in BRACE_PARAMS and not p.IsReadOnly:
                    return p
            except Exception:
                pass
    except Exception:
        pass
    return None


_brace_factor = {}      # {(id символа, масштаб): (k, c, толщина)} — длина штриха скобки (футы) от «Ширины» (футы)


def _brace_calibrate(doc, lg, sym, errs, scale):
    """Как длина штриха скобки зависит от её «Ширины»: L = k·w + c (w — футы модели).

    В эталоне «Ширина» задаёт ДЛИНУ штриха, а не высоту: скобка повёрнута на 90° и растёт
    вертикально на всю высоту группы. Калибруем по ширине пробного экземпляра (это длина штриха).
    Зависимость от масштаба вида: в легенде 1:75 длина = 75·«Ширина», в 1:50 — 50·«Ширина».
    """
    key = (idv(sym.Id), int(scale))
    if key in _brace_factor:
        return _brace_factor[key]
    probes = []
    try:
        for wm in (0.05, 0.10):                   # метры
            wf = wm / 0.3048                      # → футы модели
            inst = doc.Create.NewFamilyInstance(XYZ(-100.0, -100.0, 0), sym, lg)
            p = _brace_param(inst)
            if p is None:
                raise Exception(u'нет параметра «%s»' % BRACE_PARAM)
            p.Set(wf)
            probes.append((inst, wf))
        doc.Regenerate()
        ls, th = [], 0.0
        for inst, wf in probes:
            b = _bb(inst, lg)
            ls.append((b[2] - b[0]) if b else 0.0)        # ширина = длина штриха
            th = max(th, (b[3] - b[1]) if b else 0.0)     # толщина — постоянная
        if ls[1] > ls[0]:
            k = (ls[1] - ls[0]) / (probes[1][1] - probes[0][1])
            c = ls[0] - k * probes[0][1]
        else:
            k, c = 0.0, 0.0
        _brace_factor[key] = (k, c, th)
    except Exception as ex:
        if len(errs) < 6:
            errs.append(u'скобка: %s' % ex)
        _brace_factor[key] = (0.0, 0.0, 0.0)
    finally:
        for inst, w in probes:
            try:
                doc.Delete(inst.Id)
            except Exception:
                pass
        try:
            doc.Regenerate()
        except Exception:
            pass
    return _brace_factor[key]


def _brace_width_ft(k, c, target_ft):
    """«Ширина» скобки (футы модели) под нужную длину штриха в футах."""
    if not k:
        return 0.1
    w = (target_ft - c) / k
    return max(0.01, min(10.0, w))


def _brace_place(doc, lg, sym, w_ft, point):
    """Экземпляр скобки заданной длины, повёрнутый вертикально (как в эталоне)."""
    inst = doc.Create.NewFamilyInstance(point, sym, lg)
    p = _brace_param(inst)
    if p is not None:
        p.Set(w_ft)
    try:
        ElementTransformUtils.RotateElement(doc, inst.Id,
                                            Line.CreateBound(point, point + XYZ.BasisZ),
                                            math.pi / 2.0)
    except Exception:
        pass
    return inst


def merge_identical(rows):
    """Одинаковые строки (категория, семейство, тип, марка, наименование) — одна строка."""
    out, seen = [], {}
    for r in rows:
        k = (r.get('cat') or u'', r.get('family') or u'', r.get('type') or u'',
             (r.get('mark') or u'').strip().lower(), (r.get('name') or u'').strip().lower())
        m = seen.get(k)
        if m is None:
            m = dict(r)
            m['merged'] = r.get('merged', 1)
            seen[k] = m
            out.append(m)
        else:
            m['merged'] = m.get('merged', 1) + 1
            m['count'] = m.get('count', 0) + r.get('count', 0)
            notes = []
            for x in ((m.get('note') or u''), (r.get('note') or u'')):
                if x and x not in notes:
                    notes.append(x)
            m['note'] = u'; '.join(notes)
    return out


def row_key(r):
    """Устойчивый ключ строки (категория | тип | лист) — по нему хранится порядок инженера.

    Работает и для строки сканирования (sheet_num), и для строки сборки (sheet).
    """
    try:
        return u'%d|%d|%s' % (int(r.get('cat_id') or 0), int(r.get('type_id') or 0),
                              r.get('sheet_num') or r.get('sheet') or u'')
    except Exception:
        return u''


def apply_order(rows, keys):
    """Порядок инженера: строки идут по сохранённым ключам, остальные — в конец в исходном порядке."""
    rows = list(rows or [])
    if not keys:
        return rows
    pos = dict((k, i) for i, k in enumerate(keys))
    return sorted(rows, key=lambda r: (0, pos[row_key(r)]) if row_key(r) in pos else (1, 0))


def schedule_sections(rows, group_by, keep_order=False):
    """Разделы как в ведомости Revit: группы по выбранному признаку, одинаковые строки объединены.

    group_by — 'family' | 'type' | 'mark' | 'name' | 'category'.
    keep_order — не сортировать: разделы и строки внутри — в порядке инженера (opt['user_order']).
    """
    label, key = u'Семейство', u'family'
    for lbl, k in GROUP_FIELDS:
        if k == group_by:
            label, key = lbl, k
            break
    src_key = u'cat' if key == u'category' else key
    groups, order = {}, []
    for r in rows:
        gv = (r.get(src_key) or u'').strip()
        if gv not in groups:
            groups[gv] = []
            order.append(gv)
        groups[gv].append(r)
    if not keep_order:
        order.sort(key=nat_key)
    out = []
    for gv in order:
        rws = merge_identical(groups[gv])
        if not keep_order:
            rws.sort(key=lambda r: (nat_key(r.get('mark') or u''), nat_key(r.get('name') or u'')))
        out.append((u'%s: %s' % (label, gv) if gv else u'%s: (не задано)' % label, rws))
    return out


def _sections_in_order(rows, titles):
    """Разделы по порядку инженера: раздел появляется при первой своей строке, строки — как в списке."""
    groups, order = {}, []
    for r in rows:
        i = _sec_of(r, titles)
        if i not in groups:
            groups[i] = []
            order.append(i)
        groups[i].append(r)
    out = []
    for i in order:
        t = titles[i]
        out.append((t[0] if isinstance(t, (tuple, list)) else t, groups[i]))
    return out


def plan_sections(rows, opt):
    """Разделы легенды: [(заголовок, строки)].

    section_mode:
      'flat'     — одна плоская легенда, без разделов;
      'keywords' — разделы по ключевым словам («Вентиляция» / «Кондиционирование»);
      'schedule' — как ведомость Revit: группировка по выбранному признаку.
    opt['user_order'] — порядок строк и разделов задаёт инженер (как в таблице окна), а не сортировка.
    """
    mode = opt.get('section_mode') or u''
    if not mode:
        mode = u'keywords' if opt.get('sections') else u'flat'
    keep = bool(opt.get('user_order'))
    if mode == u'schedule':
        return schedule_sections(rows, opt.get('group_by') or u'family', keep_order=keep)
    if mode == u'keywords':
        titles = list(opt.get('sections') or [])
        if not titles:
            titles = [(u'ВЕНТИЛЯЦИЯ', ()), (u'КОНДИЦИОНИРОВАНИЕ', tuple(opt.get('words') or ()))]
        if keep:
            return _sections_in_order(rows, titles)
    else:
        titles = [(u'', ())]
    out = []
    for i, t in enumerate(titles):
        title = t[0] if isinstance(t, (tuple, list)) else t
        rws = [r for r in rows if _sec_of(r, titles) == i]
        out.append((title, rws))
    return out


def contiguous_groups(rows):
    """Подряд идущие однотипные строки: ([(ключ, [номера строк])], {строка: ключ}).

    Ключ — по эталону: первые знаки марки, иначе наименование.
    """
    groups, g_of = [], {}
    for i, r in enumerate(rows):
        gk = _grp_key(r)
        if groups and groups[-1][0] == gk:
            groups[-1][1].append(i)
        else:
            groups.append([gk, [i]])
    for gk, idxs in groups:
        if len(idxs) > 1:
            for i in idxs:
                g_of[i] = gk
    return groups, g_of


def _rect_loop(xa, ya, xb, yb):
    """Замкнутый прямоугольник (CurveLoop) в координатах вида: ya — верх, yb — низ."""
    from Autodesk.Revit.DB import CurveLoop
    cl = CurveLoop()
    for p, q in (((xa, ya), (xb, ya)), ((xb, ya), (xb, yb)), ((xb, yb), (xa, yb)), ((xa, yb), (xa, ya))):
        cl.Append(Line.CreateBound(XYZ(p[0], p[1], 0), XYZ(q[0], q[1], 0)))
    return cl


def _gfx_frames(doc, lg, rects, t, errs):
    """Рамки вокруг графов — обычными линиями.

    db, 07.12.2026 (голосовое в видео): цветовые области («заливки») в легенде не нужны,
    границы ячеек делаем линиями. Заливка убрана из алгоритма совсем.
    """
    n = 0
    for (xa, ya, xb, yb) in rects:
        if xb - xa <= 1e-6 or ya - yb <= 1e-6:
            continue
        for p, q in (((xa, ya), (xb, ya)), ((xb, ya), (xb, yb)), ((xb, yb), (xa, yb)), ((xa, yb), (xa, ya))):
            try:
                doc.Create.NewDetailCurve(lg, Line.CreateBound(XYZ(p[0], p[1], 0), XYZ(q[0], q[1], 0)))
                n += 1
            except Exception as ex:
                if len(errs) < 8:
                    errs.append(u'рамка графа: %s' % ex)
    return n


def _filled_type(doc):
    """Тип заливки проекта — для рамок графов и линий-полос."""
    try:
        from Autodesk.Revit.DB import FilledRegionType
        for x in FilteredElementCollector(doc).OfClass(FilledRegionType):
            return x
    except Exception:
        pass
    return None


def _poly_loop(poly):
    """Замкнутый контур по списку точек (CurveLoop)."""
    from Autodesk.Revit.DB import CurveLoop
    cl = CurveLoop()
    n = len(poly)
    for i in range(n):
        p = poly[i]
        q = poly[(i + 1) % n]
        cl.Append(Line.CreateBound(XYZ(p[0], p[1], 0), XYZ(q[0], q[1], 0)))
    return cl


def _band_loop(c1, c2, c3, c4):
    """Замкнутый контур-полоса по четырём точкам (CurveLoop)."""
    return _poly_loop((c1, c2, c3, c4))


def _band(doc, lg, xa, ya, xb, yb, t, errs):
    """Линия-полоса — обычной линией.

    db, 07.12.2026 (голосовое в видео): заливок в легенде нет — только линии.
    """
    dx, dy = xb - xa, yb - ya
    if math.sqrt(dx * dx + dy * dy) <= 1e-9:
        return 0
    try:
        doc.Create.NewDetailCurve(lg, Line.CreateBound(XYZ(xa, ya, 0), XYZ(xb, yb, 0)))
        return 1
    except Exception as ex:
        if len(errs) < 8:
            errs.append(u'полоса: %s' % ex)
    return 0


def _dline(doc, lg, xa, ya, xb, yb, errs):
    """Линия в легенде (DetailCurve) — тонкая, стилем вида.

    Разделители между графическими видами и черту под шапкой рисуем линиями,
    а не заливкой: заливка видна как цветная полоса, а не как линия (db, 06.12.2026).
    """
    try:
        doc.Create.NewDetailCurve(lg, Line.CreateBound(XYZ(xa, ya, 0), XYZ(xb, yb, 0)))
        return 1
    except Exception as ex:
        if len(errs) < 8:
            errs.append(u'линия: %s' % ex)
    return 0


def _qbez(p0, c, p1, n):
    """Точки квадратичной кривой Безье (n отрезков) — аппроксимация штриха скобки."""
    out = []
    for i in range(n + 1):
        t = i / float(n)
        u = 1.0 - t
        out.append((u * u * p0[0] + 2 * u * t * c[0] + t * t * p1[0],
                    u * u * p0[1] + 2 * u * t * c[1] + t * t * p1[1]))
    return out


def brace_points(x_right, y_top, y_bot, w, n=6):
    """Точки фигурной скобки (ломаная) — по точкам квадратичных кривых Безье.

    Форма — классическая «{»: кончики (верх и низ) и середина справа, выпуклость уходит
    влево (в сторону графики). x_right — положение кончиков, w — ширина выпуклости,
    всё в футах модели. Пустой список — размеры не годятся.
    """
    h = y_top - y_bot
    if h <= 0 or w <= 0:
        return []
    sx = w / 10.0
    sy = h / 60.0
    segs = (((10.0, 0.0), (0.0, 0.0), (0.0, 10.0)),
            ((0.0, 10.0), (0.0, 20.0), (10.0, 30.0)),
            ((10.0, 30.0), (0.0, 40.0), (0.0, 50.0)),
            ((0.0, 50.0), (0.0, 60.0), (10.0, 60.0)))
    pts = []
    for p0, c, p1 in segs:
        q = _qbez(p0, c, p1, n)
        if pts:
            q = q[1:]
        for (x, y) in q:
            pts.append((x_right + (x - 10.0) * sx, y_top - y * sy))
    return pts


def brace_curve(x_right, y_top, y_bot, w, n=6):
    """Фигурная скобка собственными кривыми Revit: CurveArray из отрезков по точкам.

    x_right — положение кончиков, w — ширина выпуклости (футы модели). None — не вышло.
    """
    from Autodesk.Revit.DB import CurveArray
    pts = brace_points(x_right, y_top, y_bot, w, n)
    if not pts:
        return None
    ca = CurveArray()
    for i in range(len(pts) - 1):
        ca.Append(Line.CreateBound(XYZ(pts[i][0], pts[i][1], 0), XYZ(pts[i + 1][0], pts[i + 1][1], 0)))
    return ca


def _stroke_poly(pts, t):
    """Контур штриха по ломаной: левая сторона вперёд + правая сторона назад."""
    n = len(pts)
    left, right = [], []
    for i in range(n):
        if i == 0:
            dx, dy = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
        elif i == n - 1:
            dx, dy = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
        else:
            dx, dy = pts[i + 1][0] - pts[i - 1][0], pts[i + 1][1] - pts[i - 1][1]
        L = math.sqrt(dx * dx + dy * dy)
        if L < 1e-12:
            dx, dy, L = 1.0, 0.0, 1.0
        nx, ny = -dy / L * t / 2.0, dx / L * t / 2.0
        left.append((pts[i][0] + nx, pts[i][1] + ny))
        right.append((pts[i][0] - nx, pts[i][1] - ny))
    return left + right[::-1]


def _brace_fill(doc, lg, pts, t, errs):
    """Штрих скобки — обычными линиями (db, 07.12.2026: заливок в легенде нет).

    Имя функции оставлено — на неё ссылается build().
    """
    if not pts or len(pts) < 2:
        return 0
    n = 0
    for i in range(len(pts) - 1):
        try:
            doc.Create.NewDetailCurve(lg, Line.CreateBound(XYZ(pts[i][0], pts[i][1], 0),
                                                           XYZ(pts[i + 1][0], pts[i + 1][1], 0)))
            n += 1
        except Exception as ex:
            if len(errs) < 8:
                errs.append(u'скобка (линии): %s' % ex)
    return n


def _gfx_grid(doc, lg, comps, y0=0.0):
    """Разложить компоненты по простой сетке — только для превью (без текстов и рамок).

    Каждый компонент — на своём месте: картинки вырезаются по своим габаритам
    и не наезжают друг на друга. Возвращает (сколько поставили, занятая высота).
    """
    ncol = 0
    for row in comps:
        ncol = max(ncol, len(row))
    widths = [0.0] * ncol
    heights = []
    for row in comps:
        h = 0.0
        for j, c in enumerate(row):
            if c is None:
                continue
            b = _bb(c, lg)
            if not b:
                continue
            widths[j] = max(widths[j], b[2] - b[0])
            h = max(h, b[3] - b[1])
        heights.append(h)
    gap = 0.5
    xs = []
    x = 0.0
    for j in range(ncol):
        xs.append(x)
        x += widths[j] + gap
    n = 0
    ytop = y0
    for i, row in enumerate(comps):
        h = heights[i]
        for j, c in enumerate(row):
            if c is None or j >= len(xs):
                continue
            b = _bb(c, lg)
            if not b:
                continue
            try:
                ElementTransformUtils.MoveElement(doc, c.Id, XYZ(xs[j] - b[0], (ytop - h) - b[1], 0))
                n += 1
            except Exception:
                pass
        ytop -= (h + gap)
    return n, (y0 - ytop)


def frame_lines(frames, sec_w, x_gr, x_desc, x_view=None, wv=0.0,
                f_outer=True, f_h=True, f_v=True):
    """Линии рамки таблицы — по трём флагам (05.12.2026).

    f_outer — внешняя рамка блока: верх, низ, левая и правая вертикали;
    f_h     — внутренние горизонтали (границы между строками и шапкой);
    f_v     — внутренние вертикали (границы колонок: графика/описание/вид).

    frames — [(x0, верх, низ, [горизонтали])], как собирает build().
    Возвращает список отрезков [(x1, y1, x2, y2)] — сначала горизонтали, потом вертикали.
    """
    out = []
    for x0, top, bot, hl in frames:
        hl = list(hl or [])
        if f_outer:
            out.append((x0, top, x0 + sec_w, top))          # верх рамки
            if bot != top:
                out.append((x0, bot, x0 + sec_w, bot))      # низ рамки
        if f_h:
            for yy in hl[1:-1]:                              # внутренние горизонтали
                out.append((x0, yy, x0 + sec_w, yy))
        vx = []
        if f_outer:
            vx += [x0, x0 + sec_w]                          # левая и правая
        if f_v:
            vx += [x0 + x_gr, x0 + x_desc]                  # границы колонок
            if x_view is not None:
                vx += [x0 + x_view, x0 + x_view + wv]
        for xx in vx:
            out.append((xx, top, xx, bot))
    return out


def build(doc, rows, opt):
    """Легенда по эталону «Условные обозначения» (Береста): у каждой строки колонка «Графический вид»
    (проекции плана/фасада/сбоку/3D — свои для каждой строки) и колонка «Описание» (марка +
    наименование + примечание); фигурные скобки однотипных.

    opt: name, title, scale, detail, text_type, views (направления по умолчанию),
    section_mode ('flat' | 'keywords' | 'schedule'), words (ключевые слова разделов),
    group_by (признак группировки в режиме 'schedule'), sections [(заголовок, слова)] —
    старый способ, brackets, w_desc, w_mark, grid, head, into (существующий вид),
    frame_outer / lines_h / lines_v (части рамки таблицы: внешняя, горизонтали, вертикали —
    по умолчанию всё включено, как раньше рисовалось целиком),
    w_graf (мм, минимальная ширина колонки графа; 0 — по естественной ширине компонента),
    gfx_border / gfx_border_w (рамка вокруг графы и её толщина в мм),
    user_order (порядок строк и разделов задаёт инженер, а не сортировка),
    layout ('stack' — разделы столбиком, 'row' — рядом), timing (замер по этапам, по умолчанию вкл.),
    fast_place (расстановка компонентов копией со смещением вместо MoveElement, по умолчанию вкл.;
    при дорогой копии сборка сама возвращается к MoveElement).
    Новые опции (06.12.2026):
    gfx_sep (bool) — вертикальные разделители столбцов проекций (план/фасад/сбоку/3D)
    внутри колонки «Графический вид», на всю высоту графической части блока; толщина —
    как у линий рамки (gfx_border_w);
    pad_text (float, мм на листе, по умолчанию 0) — отступ текста от границы колонки
    в колонках «Описание», «Марка» и «Вид»;
    head_rule (bool) — отдельная горизонтальная черта ПОД шапкой (не горизонтали строк);
    show_title (bool, по умолчанию True) — заголовок легенды рисуется только при True
    и непустом title;
    keep_name (bool) — при opt['into'] (доработка существующей легенды) вид не переименовывать.
    Вызывать внутри открытой транзакции.
    Возвращает dict(view=…, name=…, placed=n, rows=n, nosym=[…], errors=[…], timing=[(этап, с)],
    place=dict(copy=…, move=…, t_copy=…) — сколько компонентов поставлено копией/перемещением)."""
    errs, nosym = [], []
    timing = []
    t_mark = [time.time()]

    def mark(name):
        """Замер этапа сборки: opt['timing'] = False — не меряем."""
        if opt.get('timing', True):
            now = time.time()
            timing.append((name, now - t_mark[0]))
            t_mark[0] = now

    seed = opt.get('seed') or find_seed(doc)
    draft = bool(opt.get('draft'))
    into = opt.get('into')
    if into is not None:
        lg = into
        if not opt.get('gfx_only'):
            clear_legend(doc, lg)       # превью дописывает в свой вид — не чистим
    else:
        lgs = legends(doc)
        if not lgs:
            raise Exception(u'В проекте нет ни одной легенды. Revit API не создаёт легенду с нуля: создай пустую '
                            u'(Вид → Легенды → Легенда) и запусти снова.')
        src = None
        empty = False
        if opt.get('gfx_only'):
            # черновик превью: копия ПУСТОЙ легенды — без удалений (дешевле и безопаснее)
            for v in lgs:
                if (v.Name or u'').startswith(u'db_Черновик'):
                    continue
                try:
                    if not [e for e in FilteredElementCollector(doc, v.Id).WhereElementIsNotElementType()
                            if e.Id != v.Id]:
                        src = v
                        empty = True
                        break
                except Exception:
                    continue
        if src is None:
            src = doc.GetElement(seed.OwnerViewId) if seed is not None else lgs[0]
        lg = doc.GetElement(src.Duplicate(ViewDuplicateOption.Duplicate))
        if not empty:
            clear_legend(doc, lg)
    # «доработка существующей легенды» (opt['into']): по opt['keep_name'] имя вида не трогаем
    keep_name = bool(opt.get('keep_name')) and into is not None
    if draft:
        # черновик предпросмотра: имя предсказуемое, unique_name не нужен
        nm = opt.get('name') or (PREFIX + u' Черновик')
        if not keep_name:
            try:
                if lg.Name != nm:
                    lg.Name = nm
            except Exception as ex:
                errs.append(u'имя черновика: %s' % ex)
    elif not keep_name:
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

    k = S / FT                       # 1 мм листа → футы модели
    pad = 2.0 * k
    default_views = [int(v) for v in (opt.get('views') or [PROJ_PLAN])]
    w_desc = float(opt.get('w_desc') or 90)      # мм на листе
    w_mark = float(opt.get('w_mark') or 30)
    w_graf = float(opt.get('w_graf') or 0)       # мм на листе; 0 — по естественной ширине компонента
    # название вида в легенде: как показывать (переключатель — VIEW_NAME_MODE вверху файла)
    view_mode = (opt.get('view_name_mode') or VIEW_NAME_MODE)
    view_col = view_mode in (u'column', u'both')
    view_head = view_mode in (u'header', u'both')
    w_view = float(opt.get('w_view') or VIEW_COL_W)    # колонка «Вид», мм на листе
    border = bool(opt.get('gfx_border'))          # рамка вокруг графы
    border_w = max(0.05, float(opt.get('gfx_border_w') or 0.5))
    brackets = bool(opt.get('brackets'))
    # ---- новые опции сборки (06.12.2026) ----------------------------------
    gfx_sep = bool(opt.get('gfx_sep'))             # вертикальные разделители столбцов проекций
    head_rule = bool(opt.get('head_rule'))         # отдельная горизонтальная черта ПОД шапкой
    show_title = bool(opt.get('show_title', True)) # заголовок легенды рисуется только при True
    try:
        pad_text = float(opt.get('pad_text') or 0.0)   # отступ текста от границы колонки, мм на листе
    except Exception:
        pad_text = 0.0
    pad_x = pad_text * k                          # отпуск в футах модели (1 мм листа = k футов)
    # ---- разделы: режим выбирает инженер (без разделов / по словам / как ведомость) --
    # opt['plan'] — готовый план разделов (предпросмотр передаёт свой, чтобы порядок
    # строк черновика и предпросмотра совпадал); без него — как раньше
    plan = opt.get('plan') or plan_sections(rows, opt)
    sections, sec_rows, new_rows = [], {}, []
    for si, (title, rws) in enumerate(plan):
        sections.append((title, ()))
        idxs = []
        for r in rws:
            idxs.append(len(new_rows))
            new_rows.append(r)
        if idxs:
            sec_rows[si] = idxs
    rows = new_rows
    sec_of_row = {}
    for si, idxs in sec_rows.items():
        for i in idxs:
            sec_of_row[i] = si
    nsec = len(sections)

    # ---- направления по строкам: план → средние → 3D (как в эталоне) --------
    def row_dirs(r):
        vs = r.get('views') or default_views
        vs = [int(v) for v in vs]
        plan = [v for v in vs if v == PROJ_PLAN]
        mid = [v for v in vs if v != PROJ_PLAN and v != PROJ_3D]
        three = [v for v in vs if v == PROJ_3D]
        return plan + mid + three

    dirs = [row_dirs(r) for r in rows]
    max_mid = 0
    has3d = False
    for d in dirs:
        mid = [v for v in d if v != PROJ_PLAN and v != PROJ_3D]
        max_mid = max(max_mid, len(mid))
        if PROJ_3D in d:
            has3d = True
    ncols = 1 + max_mid + (1 if has3d else 0)

    # ---- разделы: рисуем только непустые -------------------------------------
    active = [s for s in range(nsec) if sec_rows.get(s)]

    # ---- скобки: только своими линиями ---------------------------------------
    # db, 07.12.2026 (голосовое в видео): «элементы узлов» — аннотационное семейство
    # «ТипАн_Фигурная скобка» — в легенде не используем. Скобка рисуется линиями.
    brace_sym = None
    bk = bc = bth = 0.0

    def slots_of(d):
        """Направление → номер колонки: план — 1-я, средние — по порядку, 3D — последняя."""
        res = []
        if PROJ_PLAN in d:
            res.append((PROJ_PLAN, 0))
        mid = [v for v in d if v != PROJ_PLAN and v != PROJ_3D]
        for i, v in enumerate(mid):
            res.append((v, 1 + i))
        if PROJ_3D in d:
            res.append((PROJ_3D, ncols - 1))
        return res

    # ---- группировка однотипных — ВНУТРИ раздела (скобки эталона) ------------
    #        группа не должна переходить через разделы: иначе теряются описания
    #        строк, подписи групп и сами скобки
    groups, g_of = [], {}
    if brackets:
        for s in active:
            idxs = sec_rows.get(s, [])
            if not idxs:
                continue
            gs, go = contiguous_groups([rows[i] for i in idxs])
            for gk, sub in gs:
                gi = [idxs[j] for j in sub]
                ukey = u'%s#%d' % (gk, gi[0])
                groups.append((ukey, gi))
                if len(gi) > 1:
                    for i in gi:
                        g_of[i] = ukey

    # ---- 1) компоненты: по копии на каждое направление взгляда --------------
    #        Первый компонент — копия образца из чужой легенды, остальные — копии уже
    #        стоящих в этой легенде (это заметно дешевле). Одинаковые «тип + направление»
    #        переиспользуются, а отказ Revit по типу запоминается, чтобы не повторять его.
    comps = []
    comp_map = []
    master = None
    done, refused = {}, set()
    by_type = {}                            # тип → первый компонент этого типа (копия без смены типа)
    for i, r in enumerate(rows):
        row = [None] * ncols
        crow = []
        for cv, slot in slots_of(dirs[i]):
            c = None
            key = (r['type_id'], cv)
            if seed is not None and key not in refused:
                try:
                    if key in done:
                        c = _copy_same(doc, done[key])
                    elif r['type_id'] in by_type:
                        # тип уже стоит в легенде: копия без set_type (смена типа — самая дорогая часть),
                        # меняем только направление взгляда
                        c = _copy_same(doc, by_type[r['type_id']])
                        if c is not None:
                            _set_view(c, cv)
                    elif master is not None:
                        c = _place_like(doc, master, r['type_id'], cv)
                    else:
                        c = _place(doc, seed, lg, r['type_id'], cv)
                except Exception as ex:
                    errs.append(u'%s: %s' % (r.get('name'), ex))
                if c is None and master is not None:
                    try:                      # запасной путь — копия образца из чужой легенды
                        c = _place(doc, seed, lg, r['type_id'], cv)
                    except Exception as ex:
                        errs.append(u'%s: %s' % (r.get('name'), ex))
                if c is None:
                    refused.add(key)
                else:
                    done[key] = c
                    if r['type_id'] not in by_type:
                        by_type[r['type_id']] = c
                    if master is None:
                        master = c
            row[slot] = c
            adir = cv
            if c is not None:
                try:
                    pv = c.get_Parameter(BuiltInParameter.LEGEND_COMPONENT_VIEW)
                    if pv is not None and pv.HasValue:
                        adir = int(pv.AsInteger())
                except Exception:
                    adir = cv
            crow.append([slot, cv, adir, c])   # список, а не кортеж: расстановка подменяет элемент на копию
        if seed is None or not any(row):
            nosym.append(r.get('name') or u'')
        comps.append(row)
        comp_map.append(crow)
    doc.Regenerate()
    mark(u'компоненты')

    if opt.get('gfx_only'):
        # ---- только графика (превью): без текстов, рамок и скобок -------------
        # Компоненты созданы тем же кодом, что и в итоговой легенде, значит картинка
        # в превью — ровно та, что попадёт в легенду.
        placed, gfx_h = _gfx_grid(doc, lg, comps, float(opt.get('gfx_y0') or 0.0))
        doc.Regenerate()
        mark(u'графика')
        return dict(view=lg, name=lg.Name, placed=placed, nosym=nosym, errors=errs, rows=len(rows),
                    cols=ncols, comp_map=comp_map, row_data=rows, timing=timing, gfx_h=gfx_h,
                    place=dict(copy=0, move=placed, t_copy=None))

    # ---- замеры (bbox считается один раз на элемент) ----------------------
    _cache = {}

    def size(el):
        if el is None:
            return (0.0, 0.0, None)
        key = idv(el.Id)
        if key in _cache:
            return _cache[key]
        b = _bb(el, lg)
        res = ((b[2] - b[0], b[3] - b[1], b) if b else (0.0, 0.0, None))
        _cache[key] = res
        return res

    colw = []
    for j in range(ncols):
        w = 0.0
        for row in comps:
            if row[j] is not None:
                w = max(w, size(row[j])[0])
        cw = w + 2 * pad
        if w_graf > 0:
            cw = max(cw, w_graf * k)      # «Ширина графа»: колонка не уже заданного, компонент — по центру
        colw.append(cw)
    x_gr = sum(colw)                 # ширина графической части
    wm = w_mark * k                  # колонка марки
    wd = w_desc * k                  # колонка описания
    # зазор между графикой и текстом — там стоит фигурная скобка; зазор шире
    # прежнего 1 мм, чтобы скобка не слипалась с вертикалью рамки таблицы
    gap_b = ((bth + 3.0 * k) if (bk and bth) else 3.0 * k)
    if view_col:
        x_view = x_gr + gap_b        # левая граница колонки «Вид»
        wv = w_view * k
        x_mark = x_view + wv + 1.0 * k
    else:
        x_view = None
        wv = 0.0
        x_mark = x_gr + gap_b
    x_desc = x_mark + wm
    # ---- отступ текста от границы колонки (opt['pad_text'], мм на листе) ----
    def _eff(w):
        """Ширина колонки под отступ: если отступ не влезает — колонка остаётся как есть."""
        return (w - pad_x) if (pad_x > 0 and w - pad_x > 0) else w
    wd_e, wm_e, wv_e = _eff(wd), _eff(wm), _eff(wv)
    p_desc = pad_x if wd_e < wd else 0.0
    p_mark = pad_x if wm_e < wm else 0.0
    p_view = pad_x if wv_e < wv else 0.0
    sec_w = x_desc + wd
    gap = 8.0 * k
    # ---- раскладка разделов: 'stack' — столбиком (по умолчанию), 'row' — рядом ----
    stack = (opt.get('layout') or u'stack') != u'row'
    if stack:
        sec_x = dict((s, 0.0) for s in active)
        x_right = sec_w
    else:
        sec_x, xx = {}, 0.0
        for s in active:
            sec_x[s] = xx
            xx += sec_w + gap
        x_right = (xx - gap) if active else sec_w

    # ---- 2) тексты ---------------------------------------------------------
    #        Заметка создаётся сразу в конечной точке, а не «в (0,0,0) + MoveElement»:
    #        перемещение стоит ~0,16 с, создание заметки — тысячные доли секунды.
    #        Высота заметки известна только после создания, поэтому сначала делаем
    #        пробную заметку в (0,0,0), замеряем габариты и удаляем пробные пачкой.
    class _Note(object):
        """Заготовка текстовой заметки: содержимое + габариты пробной заметки."""

        def __init__(self, text, w_model, align):
            self.text = text
            self.w_model = w_model
            self.align = align
            self.bb = None
            self.id = None

        def h(self):
            return (self.bb[3] - self.bb[1]) if self.bb else 0.0

    def note_create(text, w_model, align, pos):
        """Текстовая заметка шириной w_model футов модели (Revit ждёт ширину в футах ЛИСТА)."""
        o = TextNoteOptions(tt_id)
        o.HorizontalAlignment = align if align is not None else HorizontalTextAlignment.Left
        w = w_model / S
        try:
            w = max(TextNote.GetMinimumAllowedWidth(doc, tt_id),
                    min(w, TextNote.GetMaximumAllowedWidth(doc, tt_id)))
        except Exception:
            pass
        return TextNote.Create(doc, lg.Id, pos, w, text, o)

    pending = []                             # все заготовки: замер габаритов и удаление пробных заметок

    def mk(w_model, text, align=None):
        n = _Note(text, w_model, align)
        pending.append(n)
        try:
            n.id = note_create(text, w_model, align, XYZ(0, 0, 0)).Id
        except Exception as ex:
            if len(errs) < 8:
                errs.append(u'текст: %s' % ex)
        return n

    descs, marks = [], []
    gfirst = {}
    for gk, idxs in groups:
        if len(idxs) > 1:
            gfirst[idxs[0]] = gk
    for i, r in enumerate(rows):
        name = (r.get('name') or u'—').strip()
        note = (r.get('note') or u'').strip()
        if i in gfirst:
            fam = _fam_of(name)
            descs.append(mk(wd_e, (fam or name) + (u'\n(' + note + u')' if note else u'')))
        elif i in g_of:
            descs.append(None)          # описание группы — на первой строке группы
        else:
            descs.append(mk(wd_e, name + (u'\n(' + note + u')' if note else u'')))
        mval = (r.get('mark') or u'').strip()
        marks.append(mk(wm_e, mval) if (mval and i not in g_of) else None)
    # ---- название вида: колонка «Вид» и/или заголовок над графикой ---------
    vnotes, vheads = [], []
    for r in rows:
        vt = (r.get('view_text') or u'').strip() or u'—'
        vnotes.append(mk(wv_e, vt) if (view_col and wv > 0) else None)
        vheads.append(mk(x_gr, vt, HorizontalTextAlignment.Center) if view_head else None)
    # ---- где стоит описание группы (инженер: в строку предыдущей записи) ----
    #      описание группы переносится на строку над группой — туда же, где стоял
    #      текст предыдущей графы; если там уже есть своё описание (предыдущая
    #      запись не из группы) — описание остаётся на первой строке группы.
    gdesc_row = {}
    for gk, idxs in groups:
        if len(idxs) < 2:
            continue
        i0 = idxs[0]
        prev = i0 - 1
        if GROUP_DESC_PLACE == u'prev' and prev >= 0 and descs[prev] is None \
                and sec_of_row.get(prev) == sec_of_row.get(i0):
            gdesc_row[i0] = prev
        else:
            gdesc_row[i0] = i0
    gdesc_extra = {}                   # строка -> описания групп, вставшие на её линию
    for gk, idxs in groups:
        if len(idxs) < 2:
            continue
        i0 = idxs[0]
        tgt = gdesc_row.get(i0, i0)
        if tgt != i0 and descs[i0] is not None:
            gdesc_extra.setdefault(tgt, []).append(descs[i0])
    glabels = {}
    for gk, idxs in (groups if brackets else []):
        if len(idxs) < 2:
            continue
        lab = (rows[idxs[0]].get('mark') or u'').strip()
        if len(lab) > 4:
            lab = lab[:4]
        lab = (lab + u'…') if lab else (rows[idxs[0]].get('name') or u'').strip()[:13] + u'…'
        glabels[gk] = mk(wm_e, lab)
    titles, hgr, hds, hvw = {}, {}, {}, {}
    head_gr = head_ds = head_vw = None
    for s in active:
        if sections[s][0]:
            titles[s] = mk(sec_w, sections[s][0], HorizontalTextAlignment.Center)
        if opt.get('head', True) and not stack:
            hgr[s] = mk(x_gr, u'Графический вид', HorizontalTextAlignment.Center)
            hds[s] = mk(wd, u'Описание', HorizontalTextAlignment.Center)
            if view_col:
                hvw[s] = mk(wv, u'Вид', HorizontalTextAlignment.Center)
    if opt.get('head', True) and stack:        # столбиком — шапка одна на всю таблицу
        head_gr = mk(x_gr, u'Графический вид', HorizontalTextAlignment.Center)
        head_ds = mk(wd, u'Описание', HorizontalTextAlignment.Center)
        if view_col:
            head_vw = mk(wv, u'Вид', HorizontalTextAlignment.Center)
    # заголовок легенды — только при opt['show_title'] и непустом opt['title']
    main_title = mk(x_right, opt['title']) if (show_title and opt.get('title')) else None
    doc.Regenerate()
    probes = []
    for n in pending:
        if n.id is None:
            continue
        el = doc.GetElement(n.id)
        n.bb = _bb(el, lg) if el is not None else None
        probes.append(n.id)
        n.id = None
    _drop(doc, probes, errs, u'пробные тексты')
    mark(u'тексты')

    # ---- 3) расстановка ----------------------------------------------------
    def note_at(n, pos):
        """Создать заметку сразу в конечной точке; если Revit не взял — как раньше: (0,0,0) + MoveElement."""
        try:
            note_create(n.text, n.w_model, n.align, pos)
        except Exception as ex:
            if len(errs) < 8:
                errs.append(u'текст: %s' % ex)
            try:
                el = note_create(n.text, n.w_model, n.align, XYZ(0, 0, 0))
                ElementTransformUtils.MoveElement(doc, el.Id, pos)
            except Exception as ex2:
                if len(errs) < 8:
                    errs.append(u'текст (запасной): %s' % ex2)

    def put(n, x, ytop, h_row, center_x=None):
        """Текст: по вертикали — в середину строки, по горизонтали — от x или по центру."""
        b = n.bb
        if b is None:
            return
        tx = (center_x - (b[0] + b[2]) / 2.0) if center_x is not None else (x + pad - b[0])
        ty = (ytop - h_row / 2.0) - (b[1] + b[3]) / 2.0
        note_at(n, XYZ(tx, ty, 0))

    def put_top(n, x, ytop):
        """Текст верхней границей в ytop."""
        b = n.bb
        if b is None:
            return
        note_at(n, XYZ(x - b[0], ytop - b[3], 0))

    stale = []                               # оригиналы компонентов в (0,0,0) — удаляем пачкой после расстановки
    fp = dict(on=bool(opt.get('fast_place', True)), t=None, copy=0, move=0)

    def put_comp(c, x, ytop, h_row, center_x):
        """Компонент: по вертикали — в середину строки, по горизонтали — по центру графы.

        Копия сразу со смещением — MoveElement не нужен, оригинал в (0,0,0) идёт под удаление.
        Если копия оказалась дороже перемещения (замер на второй копии), дальше возвращаемся
        к MoveElement. Возвращает элемент, который стоит на месте.
        """
        w, h, b = size(c)
        if b is None:
            return c
        tx = center_x - (b[0] + b[2]) / 2.0
        ty = (ytop - h_row / 2.0) - (b[1] + b[3]) / 2.0
        if abs(tx) < 1e-6 and abs(ty) < 1e-6:
            return c                          # уже на месте — Revit дорог на перемещения
        shift = XYZ(tx, ty, 0)
        if fp['on']:
            t0 = time.time()
            c2 = None
            try:
                c2 = _copy_same(doc, c, shift)
            except Exception as ex:
                if len(errs) < 8:
                    errs.append(u'копия компонента: %s' % ex)
            dt = time.time() - t0
            if c2 is not None:
                fp['copy'] += 1
                if fp['copy'] <= 2:
                    # первые две копии: проверяем, что Revit применил смещение, и меряем цену копии
                    b2 = _bb(c2, lg)
                    if b2 is None or abs(b2[0] - (b[0] + tx)) > 1e-3 or abs(b2[1] - (b[1] + ty)) > 1e-3:
                        fp['on'] = False       # смещение не применилось — дальше MoveElement
                    elif fp['copy'] == 2:
                        fp['t'] = dt
                        if dt > T_COPY_MAX:
                            fp['on'] = False    # копия дороже перемещения
                    if not fp['on']:
                        _drop(doc, [c2.Id], errs, u'лишняя копия')
                        ElementTransformUtils.MoveElement(doc, c.Id, shift)
                        fp['move'] += 1
                        return c
                stale.append(c.Id)
                return c2
        ElementTransformUtils.MoveElement(doc, c.Id, shift)
        fp['move'] += 1
        return c

    placed = 0
    row_top, row_bot = {}, {}
    frames = []                              # рамки: (x0, верх, низ, [горизонтали])
    gfx_frames = []                          # рамки графов: (x0, верх, x1, низ)
    head_rules = []                          # черта ПОД шапкой: (x1, y, x2, y)
    gfx_seps = []                            # разделители столбцов проекций: (x, верх, низ)

    y0 = 0.0
    if main_title is not None:
        th = main_title.h()
        put_top(main_title, 0.0, 0.0)
        y0 = -(th + 2 * pad)

    ys = y0
    if head_gr is not None:                  # столбиком: шапка одна, сразу под заголовком легенды
        hh = max(head_gr.h(), head_ds.h(), (head_vw.h() if head_vw is not None else 0.0)) + 2 * pad
        put(head_gr, 0.0, ys, hh, center_x=x_gr / 2.0)
        put(head_ds, x_desc, ys, hh, center_x=x_desc + wd / 2.0)
        if head_vw is not None:
            put(head_vw, x_view, ys, hh, center_x=x_view + wv / 2.0)
        ys -= hh
        if head_rule:                        # отдельная черта ПОД шапкой (не горизонталь строк)
            head_rules.append((0.0, ys, sec_w, ys))
    hlines = [0.0] if stack else []          # столбиком: верх всей таблицы — по заголовку легенды

    for s in active:
        x0 = sec_x[s]
        if not stack:
            ys = y0
            hlines = [y0]
        if s in titles:
            th = titles[s].h()
            put_top(titles[s], x0, ys)
            ys -= th + 2 * pad
            hlines.append(ys)
        if s in hgr:
            hh = max(hgr[s].h(), hds[s].h(), (hvw[s].h() if s in hvw else 0.0)) + 2 * pad
            put(hgr[s], x0, ys, hh, center_x=x0 + x_gr / 2.0)
            put(hds[s], x0 + x_desc, ys, hh, center_x=x0 + x_desc + wd / 2.0)
            if s in hvw:
                put(hvw[s], x0 + x_view, ys, hh, center_x=x0 + x_view + wv / 2.0)
            ys -= hh
            if head_rule:                    # отдельная черта ПОД шапкой (не смешивать с горизонталями строк)
                head_rules.append((x0, ys, x0 + sec_w, ys))
            else:
                hlines.append(ys)
        gfx_top_s = None
        for i in sec_rows.get(s, []):
            if gfx_top_s is None:
                gfx_top_s = ys            # верх графической части блока
            hr = 2 * pad
            vh = 0.0
            if vheads[i] is not None:            # заголовок над графикой — своя полоса
                vh = vheads[i].h() + pad
                hr = max(hr, vh + 2 * pad)
            for c in comps[i]:
                if c is not None:
                    hr = max(hr, size(c)[1] + 2 * pad)
            # тексты, которые стоят ИМЕННО на этой строке
            here = []
            if descs[i] is not None and gdesc_row.get(i, i) == i:
                here.append(descs[i])
            if marks[i] is not None:
                here.append(marks[i])
            if vnotes[i] is not None:
                here.append(vnotes[i])
            for t in here:
                hr = max(hr, t.h() + 2 * pad)
            for t in gdesc_extra.get(i, []):     # описание группы, вставшее на эту строку
                hr = max(hr, t.h() + 2 * pad)
            if border:
                for cv, slot in slots_of(dirs[i]):
                    x = x0 + sum(colw[:slot])
                    gfx_frames.append((x, ys, x + colw[slot], ys - hr))
            for j, c in enumerate(comps[i]):
                if c is not None:
                    x = x0 + sum(colw[:j])
                    c2 = put_comp(c, x, ys - vh, hr - vh, center_x=x + colw[j] / 2.0)
                    if c2 is not c:          # на месте стоит копия — comp_map должен знать её
                        comps[i][j] = c2
                        for rec in comp_map[i]:
                            if rec[0] == j:
                                rec[3] = c2
                    placed += 1
            if descs[i] is not None:
                ytop = ys
                tgt = gdesc_row.get(i, i)
                if tgt != i and tgt in row_top:
                    ytop = row_top[tgt]     # описание группы — на строке предыдущей записи
                put_top(descs[i], x0 + x_desc + p_desc, ytop)
            if marks[i] is not None:
                put_top(marks[i], x0 + x_mark + p_mark, ys)
            if vnotes[i] is not None and x_view is not None:
                put_top(vnotes[i], x0 + x_view + p_view, ys)
            if vheads[i] is not None:
                put_top(vheads[i], x0, ys)
            row_top[i] = ys
            row_bot[i] = ys - hr
            ys -= hr
            hlines.append(ys)
        if gfx_sep and gfx_top_s is not None:
            # разделители столбцов проекций (план/фасад/сбоку/3D) — на всю высоту
            # графической части блока; границы колонок считаем по ширинам colw
            acc = 0.0
            last_x = None
            for j in range(1, ncols):
                acc += colw[j - 1]
                xx = x0 + acc
                if last_x is not None and abs(xx - last_x) < 1e-6:
                    continue               # пустой столбец — границы совпали
                last_x = xx
                gfx_seps.append((xx, gfx_top_s, ys))
        if not stack:
            frames.append((x0, y0, ys, hlines))
    if stack:
        frames.append((0.0, 0.0, ys, hlines))
    mark(u'расстановка')
    if border and gfx_frames:                 # границы графов — по контуру ячейки, толщина в мм
        _gfx_frames(doc, lg, gfx_frames, border_w * k, errs)
        mark(u'рамки графов')
    if head_rules:                            # черта под шапкой — линия, а не заливка
        for seg in head_rules:
            _dline(doc, lg, seg[0], seg[1], seg[2], seg[3], errs)
        mark(u'черта шапки')
    if gfx_seps:                              # разделители столбцов проекций — линиями
        for seg in gfx_seps:
            _dline(doc, lg, seg[0], seg[1], seg[0], seg[2], errs)
        mark(u'разделители проекций')
    if stale:                                # оригиналы компонентов в (0,0,0) больше не нужны
        _drop(doc, stale, errs, u'оригиналы компонентов')
    mark(u'чистка')

    # ---- 4) фигурные скобки группировки однотипных -------------------------
    #        Скобка нужна ВСЕГДА: есть семейство «ТипАн_Фигурная скобка» — экземпляр
    #        с калибровкой длины по «Ширине», нет — собственные кривые Revit (ломаная
    #        по точкам). Прежде скобок не было видно: при найденном семействе, но
    #        неудачном перемещении (габариты не читаются) экземпляр оставался в (0,0,0),
    #        а запасной путь с прямыми линиями при этом не срабатывал.
    if brackets:
        done_br = set()                   # группы, у которых скобка уже нарисована

        def _br_target(gk, idxs):
            """(раздел, верх, низ) группы скобок; None — группа не годится."""
            if len(idxs) < 2 or gk not in glabels:
                return None
            secs = set(sec_of_row[i] for i in idxs)
            if len(secs) != 1:
                return None
            s = list(secs)[0]
            return (s, row_top[idxs[0]], row_bot[idxs[-1]])

        # ---- скобка — своими кривыми (линиями) ---------------------------------
        for gk, idxs in groups:
            if gk in done_br:
                continue
            t = _br_target(gk, idxs)
            if t is None:
                continue
            s, yt, yb = t
            x_r = sec_x[s] + x_gr + gap_b - 0.5 * k    # кончики скобки — у текста
            w = 0.55 * gap_b                           # выпуклость — в сторону графики
            ok = 0
            err_curve = None
            try:                                       # свои кривые Revit — линии
                ca = brace_curve(x_r, yt, yb, w)
                if ca is None:
                    raise Exception(u'пустая кривая')
                doc.Create.NewDetailCurve(lg, ca)
                ok = 1
            except Exception as ex:
                err_curve = u'скобки (свои кривые): %s' % ex
            if not ok:                                  # запасной путь — та же ломаная линиями
                if _brace_fill(doc, lg, brace_points(x_r, yt, yb, w), border_w * k, errs):
                    ok = 1
            if not ok:                                  # последний шанс — прямая линия
                if _band(doc, lg, x_r, yt, x_r, yb, border_w * k, errs):
                    ok = 1
            if ok:
                done_br.add(gk)
            elif len(errs) < 8:
                errs.append(err_curve or u'скобки: не нарисовалась (группа %s)' % gk)
        # ---- подписи групп — в колонке марки (всегда) ------------------------
        for gk, idxs in groups:
            t = _br_target(gk, idxs)
            if t is None:
                continue
            s, yt, yb = t
            put_top(glabels[gk], sec_x[s] + x_mark + p_mark, (yt + yb) / 2.0 + glabels[gk].h() / 2.0)

    mark(u'скобки')
    # ---- рамка таблицы -----------------------------------------------------
    # Рамка сплошная: вертикали — от верха блока до низа последней строки, горизонтали —
    # верх, низ и все границы между строками. Столбиком — одна рамка на всю таблицу,
    # рядом — своя рамка у каждого блока (блоки разнесены по X и не наезжают).
    # Три флага (05.12.2026): внешняя рамка, внутренние горизонтали, внутренние вертикали.
    if opt.get('grid', False):
        def ln2(xa, ya, xb2, yb2):
            try:
                doc.Create.NewDetailCurve(lg, Line.CreateBound(XYZ(xa, ya, 0), XYZ(xb2, yb2, 0)))
            except Exception as ex:
                if len(errs) < 5:
                    errs.append(u'линия: %s' % ex)
        for seg in frame_lines(frames, sec_w, x_gr, x_desc, x_view, wv,
                               bool(opt.get('frame_outer', True)),
                               bool(opt.get('lines_h', True)),
                               bool(opt.get('lines_v', True))):
            ln2(seg[0], seg[1], seg[2], seg[3])
    mark(u'рамка')

    doc.Regenerate()
    return dict(view=lg, name=lg.Name, placed=placed, nosym=nosym, errors=errs, rows=len(rows),
                cols=ncols, comp_map=comp_map, row_data=rows, timing=timing,
                place=dict(copy=fp['copy'], move=fp['move'], t_copy=fp['t']))


# ------------------------------------------------------------------ чтение настроек готовой легенды
# Окно «Доработка легенды» должно показывать настройки существующей легенды, даже если
# они не сохранялись в хранилище. Всё, что build() рисует в легенде, однозначно читается
# обратно — по этому и восстанавливаем. Чего прочитать нельзя — не выдумываем, а кладём
# в unknown (окно такие поля не трогает и пишет о них в статусе).

# подписи колонок, которые пишет build() — по ним находится шапка таблицы
HEAD_TEXTS = (u'Графический вид', u'Описание', u'Вид')
# отступ текста от границы строки в build(): pad = 2.0 * k (2 мм листа в футах модели)
NOTE_PAD_MM = 2.0


def _seg_of(b, k):
    """Габариты (x0, y0, x1, y1) → ('h' | 'v', xa, ya, xb, yb) для линии/полосы.

    Линия и полоса-заливка отличаются от прочего содержимого легенды тем, что один
    из габаритов — толщина (не больше 2 мм листа), а второй — длина. None — не линия.
    """
    w, h = b[2] - b[0], b[3] - b[1]
    lim = 2.0 * k
    if w <= lim and h > 5.0 * max(w, 1e-9):
        return ('v', b[0], b[1], b[2], b[3])
    if h <= lim and w > 5.0 * max(h, 1e-9):
        return ('h', b[0], b[1], b[2], b[3])
    return None


def _curve_seg(el):
    """Линия элемента (DetailCurve) — ('h' | 'v', ...) по её геометрии.

    У кривых get_BoundingBox часто пустой, поэтому линии-разделители читаем
    прямо по координатам концов.
    """
    try:
        gc = el.GeometryCurve
    except Exception:
        return None
    if gc is None:
        return None
    try:
        from Autodesk.Revit.DB import Line
        if not isinstance(gc, Line):
            return None
        p = gc.GetEndPoint(0)
        q = gc.GetEndPoint(1)
    except Exception:
        return None
    x1, y1, x2, y2 = p.X, p.Y, q.X, q.Y
    if abs(x1 - x2) < 1e-6 and abs(y1 - y2) > 1e-6:
        return ('v', x1, y1, x1, y2)
    if abs(y1 - y2) < 1e-6 and abs(x1 - x2) > 1e-6:
        return ('h', x1, y1, x2, y1)
    return None


def _note_of(el, lg):
    """Текстовое примечание: текст, габариты в виде, ширина (футы листа), выравнивание."""
    b = _bb(el, lg)
    if b is None:
        return None
    txt = u''
    try:
        txt = el.Text or u''
    except Exception:
        txt = u''
    width = None
    try:
        width = float(el.Width)
    except Exception:
        width = None
    align = None
    try:
        align = unicode(el.HorizontalAlignment)
    except Exception:
        align = None
    wrap = None
    try:
        wrap = bool(el.IsTextWrappingActive)
    except Exception:
        wrap = None
    return dict(text=txt, bb=b, width=width, align=align, wrap=wrap)


def _proj_columns(doc, lg, x_gr):
    """Сколько колонок проекций в графической части (по центрам компонентов легенды).

    В build() все компоненты одной колонки стоят по одному центру, поэтому число
    разных центров = число колонок. None — компонентов нет, посчитать нечего.
    """
    try:
        lc = int(BuiltInCategory.OST_LegendComponents)
    except Exception:
        return None
    xs = []
    for e in FilteredElementCollector(doc, lg.Id).WhereElementIsNotElementType():
        try:
            cat = e.Category
            if cat is None or idv(cat.Id) != lc:
                continue
        except Exception:
            continue
        b = _bb(e, lg)
        if b is None:
            continue
        xc = (b[0] + b[2]) / 2.0
        if xc >= x_gr:
            continue
        if not any(abs(xc - x) < 1e-3 for x in xs):
            xs.append(xc)
    return len(xs) if xs else None


def read_legend_settings(doc, lg):
    """Настройки уже готовой легенды, прочитанные из её содержимого. Модель не меняет.

    Возвращает dict(c=..., unknown=[...]):
      c       — те же ключи, что читает apply_cfg окна: show_title, title_raw, title,
                gfx_sep, head_rule, pad_text — но только те, что удалось определить;
      unknown — ключи, которые определить не удалось.

    Что как определяется (всё — по тому, что именно рисует build()):
      show_title / title_raw — отдельное примечание над таблицей: build() ставит его
        верхней границей в y=0, а шапку — ниже. Если выше шапки ничего нет — заголовка
        не было. Заголовок раздела стоит НИЖЕ шапки — по этому они и различаются.
      head_rule — горизонтальная черта сразу под шапкой (в build() она отдельной
        полосой, в рамку таблицы не входит).
      gfx_sep — вертикальные разделители столбцов проекций: вертикали ВНУТРИ графической
        части. Их отсутствие значит «нет» только если колонок проекций хотя бы две.
      pad_text — отступ текста колонки «Описание» от границы колонки, мм на листе.
    """
    keys = (u'show_title', u'title_raw', u'gfx_sep', u'head_rule', u'pad_text')
    out = dict(c={}, unknown=[])
    try:
        S = int(lg.Scale)
    except Exception:
        S = 0
    if S <= 0:                       # без масштаба не перевести футы модели в мм листа
        out['unknown'] = list(keys)
        return out
    k = S / FT                       # 1 мм листа → футы модели (как в build)
    notes, segs = [], []
    try:
        els = list(FilteredElementCollector(doc, lg.Id).WhereElementIsNotElementType())
    except Exception:
        els = []
    for e in els:
        if e is None:
            continue
        try:
            if idv(e.Id) == idv(lg.Id):
                continue
        except Exception:
            pass
        if isinstance(e, TextNote):
            n = _note_of(e, lg)
            if n is not None:
                notes.append(n)
            continue
        s = _curve_seg(e)                   # линию читаем по геометрии: bbox у кривых бывает пустым
        if s is None:
            b = _bb(e, lg)
            if b is None:
                continue
            s = _seg_of(b, k)               # заливка-полоса — по габаритам
        if s is not None:
            segs.append(s)
    if not notes:                    # легенда без текстов — настроек в ней не прочитать
        out['unknown'] = list(keys)
        return out
    heads = [n for n in notes if (n['text'] or u'').strip() in HEAD_TEXTS]
    hor = [s for s in segs if s[0] == 'h']
    ver = [s for s in segs if s[0] == 'v']
    c, unk = out['c'], out['unknown']
    if not heads and not hor:        # ни шапки, ни рамки — это не наша таблица, гадать нельзя
        out['unknown'] = list(keys)
        return out

    # ---- заголовок легенды ------------------------------------------------
    top = max(n['bb'][3] for n in notes)
    cand = [n for n in notes if n['bb'][3] >= top - 1e-6]
    cand.sort(key=lambda n: (n['bb'][0], -n['bb'][3]))
    first = cand[0]
    if (first['text'] or u'').strip() in HEAD_TEXTS:
        c['show_title'] = False      # выше шапки ничего нет — заголовка не было
    elif heads:
        if any(h['bb'][3] > first['bb'][3] + 1e-6 for h in heads):
            c['show_title'] = False  # шапка выше — это заголовок раздела
        else:
            c['show_title'] = True
            c['title_raw'] = (first['text'] or u'').strip()
            c['title'] = c['title_raw']
    else:
        al = (first['align'] or u'').lower()
        if u'left' in al:            # build() слева ставит только заголовок легенды
            c['show_title'] = True
            c['title_raw'] = (first['text'] or u'').strip()
            c['title'] = c['title_raw']
        elif u'center' in al:        # по центру — заголовки разделов
            c['show_title'] = False
        else:
            unk.append(u'show_title')
            unk.append(u'title_raw')

    # ---- черта ПОД шапкой -------------------------------------------------
    if heads:
        hb = min(h['bb'][1] for h in heads)        # низ самой высокой заметки шапки
        pad = NOTE_PAD_MM * k
        hit = [s for s in hor if hb - 2.5 * pad <= (s[2] + s[4]) / 2.0 <= hb + 0.5 * pad]
        c['head_rule'] = bool(hit)
    else:
        unk.append(u'head_rule')

    # ---- разделители столбцов проекций ------------------------------------
    gr = [h for h in heads if (h['text'] or u'').strip() == u'Графический вид']
    if gr:
        gr.sort(key=lambda h: (h['bb'][0] + h['bb'][2]) / 2.0)
        x_gr = gr[0]['bb'][0] + gr[0]['bb'][2]      # 2 * центр = ширина графической части
        inner = [s for s in ver if 1e-3 < s[1] < x_gr - 1e-3]
        if inner:
            c['gfx_sep'] = True
        else:
            ncols = _proj_columns(doc, lg, x_gr)
            if ncols is not None and ncols >= 2:
                c['gfx_sep'] = False
            else:
                unk.append(u'gfx_sep')              # одна колонка — разделителей не бывает
    else:
        unk.append(u'gfx_sep')

    # ---- отступ текста в колонке «Описание» -------------------------------
    ds = [h for h in heads if (h['text'] or u'').strip() == u'Описание']
    if ds and hor:
        ds.sort(key=lambda h: (h['bb'][0] + h['bb'][2]) / 2.0)
        last = ds[-1]                               # последний блок: его правый край — общий максимум
        xr = max(max(s[1], s[3]) for s in hor)
        x_desc = 2.0 * (last['bb'][0] + last['bb'][2]) / 2.0 - xr   # левая граница колонки «Описание»
        vals, wpair = [], []
        for n in notes:
            if n is last or (n['text'] or u'').strip() in HEAD_TEXTS:
                continue
            d = n['bb'][0] - x_desc
            if d < -1e-4 or d > 0.5 * (xr - x_desc):
                continue
            vals.append(d)
            wpair.append((n['width'], n['wrap']))
        if vals:
            vals.sort()
            med = vals[len(vals) // 2]
            pad_geom = med * FT / S                  # футы модели → мм листа
            ok = ((vals[-1] - vals[0]) * FT / S) <= 0.5   # заметки стоят одинаково
            # проверка вторым способом: ширина заметки против ширины колонки (футы листа).
            # Годится только при включённом переносе — иначе Revit подгоняет ширину под текст.
            ws = [w for w, wr in wpair if w is not None and wr]
            if ok and last['width'] is not None and last['wrap'] and ws:
                ws.sort()
                pad_w = (last['width'] - ws[len(ws) // 2]) * FT
                if abs(pad_w - pad_geom) > 0.5:
                    ok = False
            if ok:
                c['pad_text'] = round(pad_geom, 2) + 0.0     # без «минус нуля»
            else:
                unk.append(u'pad_text')
        else:
            unk.append(u'pad_text')
    else:
        unk.append(u'pad_text')
    return out


def legend_sheets(doc, view):
    """Листы, на которых размещена легенда: виды-порты, у которых View — эта легенда."""
    out, seen = [], set()
    try:
        vps = list(FilteredElementCollector(doc).OfClass(Viewport))
    except Exception:
        vps = []
    for vp in vps:
        try:
            if idv(vp.ViewId) != idv(view.Id):
                continue
            sh = doc.GetElement(vp.SheetId)
        except Exception:
            continue
        if sh is None or idv(sh.Id) in seen:
            continue
        seen.add(idv(sh.Id))
        out.append(sh)
    return out
