# -*- coding: utf-8 -*-
"""Воздушный баланс помещений — логика кнопки «Сделать → Воздушный баланс» (идея db 03.11.2026).

По пространствам MEP: приток и вытяжка из воздухораспределителей модели (параметр «Расход») против
расчётных значений в параметрах пространства; небаланс каждого помещения; через какие двери
(в т.ч. из связей, IFC) и переточные решётки он уходит к соседям.

Чтение (ничего не меняет): spaces_by_level, flow_params, terminals, compute, openings, transfer.
Запись (только в транзакции кнопки): paint — фильтры вида «db_Баланс_<состояние>» по номерам
пространств (без поэлементных переопределений и без новых параметров); place_arrows — стрелки
семейства «db_Воздушный поток» у дверей одного помещения.

Переток считается как в сети равных сопротивлений: каждая дверь — одинаковая «труба», небаланс
помещения (приток − вытяжка) расходится по дверям так, чтобы сумма квадратов расходов была наименьшей.
Это оценка направления и порядка величины, а не аэродинамический расчёт.
"""
import math

from Autodesk.Revit.DB import (BuiltInCategory, BuiltInParameter, ElementId, FilteredElementCollector,
                               FamilyInstance, FamilySymbol, Family, LocationPoint, XYZ, Line, StorageType,
                               RevitLinkInstance, Domain, SpecTypeId, ParameterFilterElement,
                               ParameterFilterRuleFactory, ElementParameterFilter, FilterRule, ElementFilter,
                               LogicalOrFilter, OverrideGraphicSettings, Color, FillPatternElement,
                               ElementTransformUtils, FilteredWorksetCollector, WorksetKind)
from Autodesk.Revit.DB.Mechanical import DuctSystemType
from Autodesk.Revit.DB.Structure import StructuralType
from System.Collections.Generic import List

M3H = 101.94064776          # фут³/с → м³/ч
FT = 304.8                  # мм в футе
PREFIX = u'db_Баланс_'
ARROW_FAMILY = u'db_Воздушный поток'
DEF_SUP = u'ADSK_Расчетный приток'
DEF_EXH = u'ADSK_Расчетная вытяжка'
DEF_SKIP = u'наружн; воздухозабор; выброс'
# состояние: (подпись, цвет заливки) — по убыванию важности
STATES = [('noterm', u'Нет распределителей', '#AA00FF'),
          ('less', u'Меньше расчёта', '#D50000'),
          ('more', u'Больше расчёта', '#FF6D00'),
          ('nocalc', u'Нет расчёта', '#2962FF'),
          ('ok', u'Сходится', '#00C853'),
          ('none', u'Без вентиляции', None)]
LABEL = dict((k, t) for k, t, c in STATES)
COLOR = dict((k, c) for k, t, c in STATES)
RANK = dict((k, i) for i, (k, t, c) in enumerate(STATES))
OUT = u'наружу / нет пространства'


def _iv(eid):
    try:
        return eid.Value
    except Exception:
        return eid.IntegerValue


def _name(el):
    try:
        from Autodesk.Revit.DB import Element
        return Element.Name.GetValue(el) or u''
    except Exception:
        return u''


def _r(x):
    return int(round(x))


# ------------------------------------------------------------------ пространства
def all_spaces(doc):
    out = []
    for sp in FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_MEPSpaces).WhereElementIsNotElementType():
        try:
            if sp.Area > 0:
                out.append(sp)
        except Exception:
            pass
    return out


def level_name(doc, sp):
    try:
        lv = sp.Level
        return lv.Name if lv is not None else u''
    except Exception:
        return u''


def spaces_by_level(doc):
    """[(имя уровня, отметка мм, [пространства])] по отметке."""
    d = {}
    for sp in all_spaces(doc):
        lv = sp.Level
        k = lv.Name if lv is not None else u''
        d.setdefault(k, [lv.Elevation * FT if lv is not None else 0.0, []])[1].append(sp)
    return sorted([(k, v[0], v[1]) for k, v in d.items()], key=lambda x: (x[1], x[0]))


def flow_params(sps, limit=30):
    """Имена параметров пространств с типом «Воздушный поток» — для списков «расчётный приток/вытяжка»."""
    names = []
    seen = set()
    for sp in sps[:limit]:
        for p in sp.Parameters:
            try:
                if p.StorageType != StorageType.Double:
                    continue
                n = p.Definition.Name
                if n in seen:
                    continue
                if p.Definition.GetDataType() == SpecTypeId.AirFlow:
                    seen.add(n)
                    names.append(n)
            except Exception:
                pass
    return sorted(names)


def _flow_of(el, name):
    if not name:
        return 0.0
    p = el.LookupParameter(name)
    if p is None or p.StorageType != StorageType.Double:
        return 0.0
    try:
        return p.AsDouble() * M3H
    except Exception:
        return 0.0


# ------------------------------------------------------------------ воздухораспределители
QSRC = [('conn', u'сумма по соединителям'), ('flow', u'параметр «Расход»'), ('adsk', u'ADSK_Расход воздуха')]


def _term_flow(fi, src='conn'):
    """Расход распределителя, м³/ч. У многосекционных диффузоров «Расход» — это расход ОДНОГО соединителя,
    поэтому по умолчанию складываются расходы всех воздушных соединителей."""
    q = 0.0
    if src == 'conn':
        try:
            cm = fi.MEPModel.ConnectorManager
            if cm is not None:
                for c in cm.Connectors:
                    if c.Domain == Domain.DomainHvac:
                        q += c.Flow * M3H
        except Exception:
            q = 0.0
    if src == 'adsk':
        q = _flow_of(fi, u'ADSK_Расход воздуха')
    if q <= 0.5 and src != 'adsk':
        p = fi.get_Parameter(BuiltInParameter.RBS_DUCT_FLOW_PARAM)
        if p is not None and p.StorageType == StorageType.Double:
            q = p.AsDouble() * M3H
    if q <= 0.5 and src != 'adsk':
        q = _flow_of(fi, u'ADSK_Расход воздуха')
    return q


def _fam(fi):
    try:
        return fi.Symbol.FamilyName or u''
    except Exception:
        return u''


NO_SYS = u'(без системы)'
DIRN = {'sup': u'приток', 'exh': u'вытяжка', 'tr': u'переток', '?': u'?'}


def _dir_by_type(stype):
    """Направление по названию типа системы: его задаёт инженер, а соединитель в семействе бывает перепутан."""
    low = (stype or u'').lower()
    for w in (u'приток', u'подач', u'кмо', u'supply'):
        if w in low:
            return 'sup'
    for w in (u'вытяж', u'забор', u'_мо', u'удален', u'exhaust', u'return'):
        if w in low:
            return 'exh'
    return None


def recirc_guess(stype):
    """Похоже на рециркуляцию кондиционера (шаблон ADSK: «ADSK_К_…») — по умолчанию не в балансе."""
    low = (stype or u'').lower()
    return (u'_к_' in low) or (u'рецирк' in low) or (u'кондиц' in low)


def system_types(terms):
    """[(тип системы, штук, приток м³/ч, вытяжка м³/ч)] — для галочек «что считать»."""
    d = {}
    for t in terms:
        if t['dir'] not in ('sup', 'exh'):
            continue
        x = d.setdefault(t['stype'], [0, 0.0, 0.0])
        x[0] += 1
        x[1 if t['dir'] == 'sup' else 2] += t['q']
    return sorted([(k, v[0], v[1], v[2]) for k, v in d.items()])


def direction(fi):
    """'sup' | 'exh' | 'tr' (переточная) | '?'. Сначала соединитель, потом имя семейства."""
    low = _fam(fi).lower()
    if u'ереточ' in low:
        return 'tr'
    try:
        cm = fi.MEPModel.ConnectorManager
        if cm is not None:
            for c in cm.Connectors:
                if c.Domain != Domain.DomainHvac:
                    continue
                t = c.DuctSystemType
                if t == DuctSystemType.SupplyAir:
                    return 'sup'
                if t == DuctSystemType.ExhaustAir or t == DuctSystemType.ReturnAir:
                    return 'exh'
    except Exception:
        pass
    for w in (u'прит', u'_sup', u'supply'):
        if w in low:
            return 'sup'
    for w in (u'вытяж', u'_ret', u'exhaust', u'return'):
        if w in low:
            return 'exh'
    return '?'


def space_at(doc, pt, down=3.0, up=1.0):
    """Пространство в точке; если точка выше потолка пространства (диффузор в запотолочье) — ниже по вертикали."""
    steps = [0.0]
    z = 0.3
    while z <= down + 1e-6:
        steps.append(-z)
        z += 0.3
    z = 0.3
    while z <= up + 1e-6:
        steps.append(z)
        z += 0.3
    for dz in steps:
        try:
            sp = doc.GetSpaceAtPoint(XYZ(pt.X, pt.Y, pt.Z + dz / 0.3048))
        except Exception:
            sp = None
        if sp is not None:
            return sp
    return None


def _last_phase(doc):
    ph = None
    try:
        for x in doc.Phases:
            ph = x
    except Exception:
        pass
    return ph


def _space_of(doc, fi, ph=None):
    """→ (пространство, точно ли). «Точно» — распределитель сам внутри пространства; «неточно» — пространство
    найдено ниже/выше по вертикали (диффузор в запотолочье, но и решётка на кровле над высоким залом)."""
    sp = None
    try:
        sp = fi.get_Space(ph) if ph is not None else None      # fi.Space в IronPython — индексатор
    except Exception:
        sp = None
    if sp is not None and hasattr(sp, 'Number'):
        return sp, True
    loc = fi.Location
    pt = loc.Point if isinstance(loc, LocationPoint) else None
    if pt is None:
        bb = fi.get_BoundingBox(None)
        if bb is None:
            return None, False
        pt = XYZ((bb.Min.X + bb.Max.X) / 2.0, (bb.Min.Y + bb.Max.Y) / 2.0, bb.Min.Z)
    sp = space_at(doc, pt, down=0.0, up=0.0)
    if sp is not None:
        return sp, True
    return space_at(doc, pt), False


def terminals(doc, skip_words=DEF_SKIP, qsrc='conn'):
    """Воздухораспределители с расходом. → (список словарей, счётчики пропусков)."""
    words = [w.strip().lower() for w in (skip_words or u'').replace(u',', u';').split(u';') if w.strip()]
    tid = _iv(ElementId(BuiltInCategory.OST_DuctTerminal))
    out = []
    stat = {'all': 0, 'noflow': 0, 'nested': 0, 'skipped': 0}
    ph = _last_phase(doc)
    for fi in FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_DuctTerminal).WhereElementIsNotElementType():
        if not isinstance(fi, FamilyInstance):
            continue
        stat['all'] += 1
        fam = _fam(fi)
        low = fam.lower()
        d = direction(fi)
        q = _term_flow(fi, qsrc)
        if d != 'tr':
            if q <= 0.5:
                stat['noflow'] += 1
                continue
            try:
                sc = fi.SuperComponent
            except Exception:
                sc = None
            if sc is not None and sc.Category is not None and _iv(sc.Category.Id) == tid and _term_flow(sc, qsrc) > 0.5:
                stat['nested'] += 1
                continue
        sp, exact = _space_of(doc, fi, ph)
        if not exact and d != 'tr' and [w for w in words if w in low]:
            stat['skipped'] += 1          # наружная решётка не внутри пространства — не замечание
            continue
        sysn = fi.get_Parameter(BuiltInParameter.RBS_SYSTEM_NAME_PARAM)
        st_ = fi.get_Parameter(BuiltInParameter.RBS_DUCT_SYSTEM_TYPE_PARAM)
        stype = (st_.AsValueString() or u'') if st_ is not None else u''
        if not stype or (st_ is not None and _iv(st_.AsElementId()) < 0):
            stype = NO_SYS
        note = u''
        if d != 'tr':
            d2 = _dir_by_type(stype)
            if d2 and d2 != d:
                note = u'соединитель семейства — %s, тип системы — %s; взято по типу системы' % (DIRN[d], DIRN[d2])
                d = d2
            elif d == '?':
                note = u'направление не определено — в баланс не входит'
        out.append({'id': _iv(fi.Id), 'el': fi, 'fam': fam, 'type': _name(fi), 'dir': d, 'q': q,
                    'space': _iv(sp.Id) if sp is not None else None,
                    'sys': (sysn.AsString() or u'') if sysn is not None else u'', 'stype': stype, 'note': note})
    return out, stat


# ------------------------------------------------------------------ расчёт баланса
def _side(c, m, tol_abs, tol_pct):
    if c <= 0.5 and m <= 0.5:
        return 'none'
    if c <= 0.5:
        return 'nocalc'
    if m <= 0.5:
        return 'noterm'
    if abs(m - c) <= max(tol_abs, c * tol_pct / 100.0):
        return 'ok'
    return 'less' if m < c else 'more'


def _side_note(title, c, m, n, st):
    if st == 'none':
        return u''
    if st == 'ok':
        return u'%s %d = расчёт' % (title, _r(m))
    if st == 'nocalc':
        return u'%s %d (%d шт.), расчёта нет' % (title, _r(m), n)
    if st == 'noterm':
        return u'%s: расчёт %d, распределителей нет' % (title, _r(c))
    return u'%s %d из %d (%+d)' % (title, _r(m), _r(c), _r(m - c))


def compute(doc, sps, terms, p_sup=DEF_SUP, p_exh=DEF_EXH, tol_abs=5.0, tol_pct=5.0, off_types=None):
    """Строки по пространствам. Только чтение."""
    by = {}
    off = set(off_types or [])
    for t in terms:
        if t['stype'] in off:
            continue
        if t['space'] is not None and t['dir'] in ('sup', 'exh'):
            by.setdefault(t['space'], []).append(t)
    rows = []
    for sp in sps:
        sid = _iv(sp.Id)
        ts = by.get(sid, [])
        ms = sum(t['q'] for t in ts if t['dir'] == 'sup')
        me = sum(t['q'] for t in ts if t['dir'] == 'exh')
        ns = len([t for t in ts if t['dir'] == 'sup'])
        ne = len([t for t in ts if t['dir'] == 'exh'])
        cs = _flow_of(sp, p_sup)
        ce = _flow_of(sp, p_exh)
        ss = _side(cs, ms, tol_abs, tol_pct)
        se = _side(ce, me, tol_abs, tol_pct)
        st = ss if RANK[ss] <= RANK[se] else se
        note = u'; '.join([x for x in (_side_note(u'приток', cs, ms, ns, ss),
                                         _side_note(u'вытяжка', ce, me, ne, se)) if x])
        rows.append({'id': sid, 'sp': sp, 'num': sp.Number or u'', 'name': _name(sp),
                     'level': level_name(doc, sp),
                     'cs': cs, 'ce': ce, 'ms': ms, 'me': me, 'ns': ns, 'ne': ne,
                     'ds': ms - cs, 'de': me - ce, 'bal_m': ms - me, 'bal_c': cs - ce,
                     'ss': ss, 'se': se, 'state': st, 'note': note,
                     'bad': st in ('noterm', 'less', 'more', 'nocalc'),
                     'dev': max(abs(ms - cs), abs(me - ce))})
    rows.sort(key=lambda r: (r['level'], _numkey(r['num'])))
    return rows


def _numkey(s):
    out = []
    for part in (s or u'').replace(u',', u'.').split(u'.'):
        try:
            out.append((0, int(part), u''))
        except Exception:
            out.append((1, 0, part))
    return out


def summary(rows):
    d = {}
    for r in rows:
        d[r['state']] = d.get(r['state'], 0) + 1
    return d


def top(rows, n=10):
    bad = [r for r in rows if r['bad']]
    bad.sort(key=lambda r: -r['dev'])
    return bad[:n]


# ------------------------------------------------------------------ двери и переточные решётки
def _door_name(d):
    for n in (u'IfcName',):
        p = d.LookupParameter(n)
        if p is not None and p.StorageType == StorageType.String and p.AsString():
            return p.AsString()
    try:
        return d.Name or u''
    except Exception:
        return u''


SIDE_OFFS = (0.4, 0.7, 1.0, 1.3)      # м от центра габарита проёма


def _sides(doc, c, n, half=0.0):
    """Пространства по обе стороны проёма. Дверь в связи IFC бывает нарисована открытой — её габарит
    шире стены и смещён, поэтому точки берутся на нескольких расстояниях по нормали, вдоль и по диагоналям.
    1) первая пара «два разных пространства» (от ближних точек к дальним, сначала по осям);
    2) иначе наружная дверь: с одной стороны пространство, с другой пусто — на двух дальних расстояниях.
    → (id со стороны +d, id со стороны −d, d) или None."""
    px = XYZ(-n.Y, n.X, 0)
    dirs = (n, px, (n + px).Normalize(), (n - px).Normalize())
    got = {}
    for off in SIDE_OFFS:
        for k, d in enumerate(dirs):
            a = space_at(doc, c + d * (off / 0.3048), down=0.9, up=0.0)
            b = space_at(doc, c - d * (off / 0.3048), down=0.9, up=0.0)
            ia = _iv(a.Id) if a is not None else None
            ib = _iv(b.Id) if b is not None else None
            got[(off, k)] = (ia, ib)
            if ia is not None and ib is not None and ia != ib:
                return ia, ib, d
    for k, d in enumerate(dirs[:2]):
        p1, p2 = got[(SIDE_OFFS[-2], k)], got[(SIDE_OFFS[-1], k)]
        if p1 == p2 and (p1[0] is None) != (p1[1] is None):
            return p1[0], p1[1], d
    return None


def openings(doc, terms=None, links=True, miss=None):
    """Двери модели и загруженных связей + переточные решётки. → [{'id','name','src','kind','pt','a','b','dir'}]
    a, b — id пространств по сторонам (None — пространства нет). Только чтение."""
    out = []
    srcs = [(doc, None, u'')]
    if links:
        for li in FilteredElementCollector(doc).OfClass(RevitLinkInstance):
            ld = li.GetLinkDocument()
            if ld is not None:
                srcs.append((ld, li.GetTotalTransform(), ld.Title))
    for d_, tr, title in srcs:
        for dr in FilteredElementCollector(d_).OfCategory(BuiltInCategory.OST_Doors).WhereElementIsNotElementType():
            bb = dr.get_BoundingBox(None)
            if bb is None:
                continue
            dx, dy = bb.Max.X - bb.Min.X, bb.Max.Y - bb.Min.Y
            c = XYZ((bb.Min.X + bb.Max.X) / 2.0, (bb.Min.Y + bb.Max.Y) / 2.0, bb.Min.Z + 1.0 / 0.3048)
            n = XYZ(1, 0, 0) if dx <= dy else XYZ(0, 1, 0)
            if min(dx, dy) > 0.7 * max(dx, dy):          # дверь под углом: габарит почти квадратный
                n = XYZ(1, 1, 0).Normalize()
            if tr is not None:
                c = tr.OfPoint(c)
                n = tr.OfVector(n)
            n = XYZ(n.X, n.Y, 0).Normalize()
            s = _sides(doc, c, n)
            if s is None:
                if miss is not None:
                    miss.append({'id': _iv(dr.Id), 'name': _door_name(dr), 'src': title, 'pt': c,
                                 'dx': dx * FT, 'dy': dy * FT})
                continue
            out.append({'id': _iv(dr.Id), 'name': _door_name(dr), 'src': title, 'kind': u'дверь',
                        'pt': c, 'a': s[0], 'b': s[1], 'dir': s[2], 'zmin': c.Z - 1.0 / 0.3048})
    for t in (terms or []):
        if t['dir'] != 'tr':
            continue
        fi = t['el']
        loc = fi.Location
        if not isinstance(loc, LocationPoint):
            continue
        try:
            n = fi.FacingOrientation
            n = XYZ(n.X, n.Y, 0)
            n = n.Normalize() if n.GetLength() > 1e-6 else XYZ(1, 0, 0)
        except Exception:
            n = XYZ(1, 0, 0)
        s = _sides(doc, loc.Point, n)
        if s is None:
            continue
        out.append({'id': t['id'], 'name': t['fam'], 'src': u'', 'kind': u'переточная решётка',
                    'pt': loc.Point, 'a': s[0], 'b': s[1], 'dir': s[2], 'zmin': loc.Point.Z})
    return out


# ------------------------------------------------------------------ переток
def _solve(a, b):
    n = len(b)
    for i in range(n):
        piv = i
        mx = abs(a[i][i])
        for k in range(i + 1, n):
            if abs(a[k][i]) > mx:
                mx = abs(a[k][i])
                piv = k
        if mx < 1e-12:
            continue
        if piv != i:
            a[i], a[piv] = a[piv], a[i]
            b[i], b[piv] = b[piv], b[i]
        ai = a[i]
        d = ai[i]
        for k in range(i + 1, n):
            ak = a[k]
            f = ak[i] / d
            if f != 0.0:
                for j in range(i, n):
                    ak[j] -= f * ai[j]
                b[k] -= f * b[i]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        s = b[i]
        ai = a[i]
        for j in range(i + 1, n):
            s -= ai[j] * x[j]
        x[i] = s / ai[i] if abs(ai[i]) > 1e-12 else 0.0
    return x


def transfer(rows, ops, use='model', min_flow=1.0):
    """Переток по проёмам. use: 'model' — небаланс по диффузорам, 'calc' — по расчётным параметрам.
    → (потоки [{'op','from','to','q'}], по помещению {id: {'doors': n, 'resid': x, 'group': n}})."""
    key = 'bal_m' if use == 'model' else 'bal_c'
    bal = dict((r['id'], r[key]) for r in rows)
    ids = set(bal.keys())
    edges = []
    for o in ops:
        a = o['a'] if o['a'] in ids else None
        b = o['b'] if o['b'] in ids else None
        if a is None and b is None:
            continue
        edges.append((a, b, o))
    # связные группы помещений
    par = dict((i, i) for i in ids)

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x
    for a, b, o in edges:
        if a is not None and b is not None:
            ra, rb = find(a), find(b)
            if ra != rb:
                par[ra] = rb
    groups = {}
    for i in ids:
        groups.setdefault(find(i), []).append(i)
    flows = []
    info = {}
    for g in groups.values():
        g.sort()
        idx = dict((sid, k) for k, sid in enumerate(g))
        n = len(g)
        ge = [(a, b, o) for a, b, o in edges if (a in idx) or (b in idx)]
        has_out = any(a is None or b is None for a, b, o in ge)
        rhs = [bal[sid] for sid in g]
        resid = 0.0
        if not has_out:
            resid = sum(rhs)
            rhs = [x - resid / n for x in rhs]
        mat = [[0.0] * n for _ in range(n)]
        for a, b, o in ge:
            if a is not None:
                mat[idx[a]][idx[a]] += 1.0
            if b is not None:
                mat[idx[b]][idx[b]] += 1.0
            if a is not None and b is not None:
                mat[idx[a]][idx[b]] -= 1.0
                mat[idx[b]][idx[a]] -= 1.0
        if not has_out:
            mat[0] = [0.0] * n
            mat[0][0] = 1.0
            rhs[0] = 0.0
        p = _solve(mat, rhs) if ge else [0.0] * n
        cnt = {}
        for a, b, o in ge:
            pa = p[idx[a]] if a is not None else 0.0
            pb = p[idx[b]] if b is not None else 0.0
            q = pa - pb
            for s in (a, b):
                if s is not None:
                    cnt[s] = cnt.get(s, 0) + 1
            if abs(q) < min_flow:
                continue
            if q > 0:
                flows.append({'op': o, 'from': a, 'to': b, 'q': q, 'sign': 1})
            else:
                flows.append({'op': o, 'from': b, 'to': a, 'q': -q, 'sign': -1})
        for sid in g:
            info[sid] = {'doors': cnt.get(sid, 0), 'resid': resid, 'group': n, 'out': has_out}
    return flows, info


def flow_rows(rows, flows):
    """Таблица перетока для окна и Excel: [(помещение-источник, куда, проём, вид, связь, м³/ч, id проёма)]."""
    num = dict((r['id'], u'%s %s' % (r['num'], r['name'])) for r in rows)
    out = []
    for f in flows:
        o = f['op']
        other = lambda sid, raw: num.get(sid) if sid is not None else (u'вне выборки' if raw is not None else OUT)
        raw_from = o['a'] if f['sign'] > 0 else o['b']
        raw_to = o['b'] if f['sign'] > 0 else o['a']
        out.append((other(f['from'], raw_from), other(f['to'], raw_to), o['name'], o['kind'], o['src'],
                    _r(f['q']), o['id']))
    out.sort(key=lambda x: (x[0], x[1]))
    return out


# ------------------------------------------------------------------ раскраска вида фильтрами
def hexrgb(h):
    h = h.lstrip('#')
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def view_block(doc, view):
    """Почему вид нельзя раскрасить фильтрами (текст) или None."""
    try:
        if not view.AreGraphicsOverridesAllowed():
            return u'На виде «%s» переопределения графики недоступны.' % view.Name
    except Exception:
        pass
    tid = view.ViewTemplateId
    if tid is not None and _iv(tid) > 0:
        tpl = doc.GetElement(tid)
        free = [_iv(i) for i in tpl.GetNonControlledTemplateParameterIds()]
        if int(BuiltInParameter.VIS_GRAPHICS_FILTERS) not in free:
            return (u'Фильтрами вида «%s» управляет шаблон «%s». Раскрасьте копию вида без шаблона '
                    u'или снимите в шаблоне галочку «Фильтры».' % (view.Name, tpl.Name))
    return None


def _eq(pid, value):
    try:
        return ParameterFilterRuleFactory.CreateEqualsRule(pid, value)
    except Exception:
        return ParameterFilterRuleFactory.CreateEqualsRule(pid, value, True)


def paint(doc, view, rows, states=None, transparency=0):
    """В транзакции. Фильтры «db_Баланс_<состояние>» на категории «Пространства»: правило — номер из списка
    (и уровень, если номер повторяется). Прежние фильтры баланса с вида снимаются. → (на виде, создано).
    Заливку пространства («Внутренний») Revit рисует бледной при любой прозрачности — поэтому цвета яркие."""
    states = states or ['noterm', 'less', 'more', 'nocalc']
    cats = List[ElementId]()
    cats.Add(ElementId(BuiltInCategory.OST_MEPSpaces))
    pnum = ElementId(BuiltInParameter.ROOM_NUMBER)
    plev = ElementId(BuiltInParameter.ROOM_LEVEL_ID)
    solid = None
    for fp in FilteredElementCollector(doc).OfClass(FillPatternElement):
        if fp.GetFillPattern().IsSolidFill:
            solid = fp.Id
            break
    existing = dict((f.Name, f) for f in FilteredElementCollector(doc).OfClass(ParameterFilterElement))
    for fid in list(view.GetFilters()):
        f = doc.GetElement(fid)
        if f is not None and f.Name.startswith(PREFIX):
            view.RemoveFilter(fid)
    # номера, которые встречаются в модели больше одного раза, уточняются уровнем
    cnt = {}
    for sp in all_spaces(doc):
        cnt[sp.Number] = cnt.get(sp.Number, 0) + 1
    # пространства и их заливка («Внутренний») должны быть видны на виде
    for bic in (BuiltInCategory.OST_MEPSpaces, BuiltInCategory.OST_MEPSpaceInteriorFillVisibility):
        try:
            cid = ElementId(bic)
            if view.CanCategoryBeHidden(cid) and view.GetCategoryHidden(cid):
                view.SetCategoryHidden(cid, False)
        except Exception:
            pass
    on_view = created = 0
    for st in states:
        rs = [r for r in rows if r['state'] == st]
        if not rs or COLOR.get(st) is None:
            continue
        fl = List[ElementFilter]()
        for r in rs:
            rules = List[FilterRule]()
            rules.Add(_eq(pnum, r['num']))
            if cnt.get(r['num'], 0) > 1:
                try:
                    rules.Add(ParameterFilterRuleFactory.CreateEqualsRule(plev, r['sp'].LevelId))
                except Exception:
                    pass
            fl.Add(ElementParameterFilter(rules))
        ef = LogicalOrFilter(fl) if fl.Count > 1 else fl[0]
        name = PREFIX + LABEL[st]
        pf = existing.get(name)
        if pf is None:
            pf = ParameterFilterElement.Create(doc, name, cats, ef)
            created += 1
        else:
            pf.SetCategories(cats)
            pf.SetElementFilter(ef)
        r_, g_, b_ = hexrgb(COLOR[st])
        col = Color(r_, g_, b_)
        ogs = OverrideGraphicSettings()
        if solid is not None:
            ogs.SetSurfaceForegroundPatternId(solid)
            ogs.SetCutForegroundPatternId(solid)
        ogs.SetSurfaceForegroundPatternColor(col)
        ogs.SetCutForegroundPatternColor(col)
        ogs.SetSurfaceTransparency(int(transparency))
        ogs.SetProjectionLineColor(col)
        ogs.SetCutLineColor(col)
        view.AddFilter(pf.Id)
        view.SetFilterOverrides(pf.Id, ogs)
        view.SetFilterVisibility(pf.Id, True)
        on_view += 1
    return on_view, created


def painted(doc, view):
    return [doc.GetElement(i).Name for i in view.GetFilters()
            if doc.GetElement(i) is not None and doc.GetElement(i).Name.startswith(PREFIX)]


# ------------------------------------------------------------------ стрелки перетока
def arrow_symbol(doc):
    for s in FilteredElementCollector(doc).OfClass(FamilySymbol):
        try:
            if s.FamilyName == ARROW_FAMILY and _name(s) == u'Воздушный поток':
                return s
        except Exception:
            pass
    for s in FilteredElementCollector(doc).OfClass(FamilySymbol):
        try:
            if s.FamilyName == ARROW_FAMILY:
                return s
        except Exception:
            pass
    return None


def _sample_arrow(doc, sym):
    """Уже стоящая стрелка этого типа — образец для «Не учитывать», здания и рабочего набора."""
    for fi in FilteredElementCollector(doc).OfClass(FamilyInstance):
        try:
            if _iv(fi.GetTypeId()) == _iv(sym.Id):
                return fi
        except Exception:
            pass
    return None


def place_arrows(doc, flows, base_angle=0.0, step=5.0):
    """В транзакции. Стрелка «db_Воздушный поток» в центре каждого проёма из flows, по направлению перетока,
    расход — в ADSK_Расход воздуха (округление до step м³/ч). base_angle — куда смотрит стрелка семейства
    при повороте 0 (градусы от оси X). → список созданных ElementId."""
    sym = arrow_symbol(doc)
    if sym is None:
        raise Exception(u'В модели нет семейства «%s».' % ARROW_FAMILY)
    if not sym.IsActive:
        sym.Activate()
        doc.Regenerate()
    sample = _sample_arrow(doc, sym)
    made = []
    for f in flows:
        o = f['op']
        # _sides: a — сторона +dir, b — сторона −dir; sign > 0 — поток из a в b
        d = o['dir'].Negate() if f['sign'] > 0 else o['dir']
        sp = None
        for sid in (f['from'], f['to']):
            if sid is not None:
                sp = doc.GetElement(ElementId(sid))
                break
        lv = sp.Level if sp is not None else None
        if lv is None:
            continue
        pt = XYZ(o['pt'].X, o['pt'].Y, lv.Elevation)
        fi = doc.Create.NewFamilyInstance(pt, sym, lv, StructuralType.NonStructural)
        ang = math.atan2(d.Y, d.X) - math.radians(base_angle)
        if abs(ang) > 1e-9:
            ElementTransformUtils.RotateElement(doc, fi.Id, Line.CreateBound(pt, pt + XYZ.BasisZ), ang)
        q = round(f['q'] / step) * step if step else f['q']
        p = fi.LookupParameter(u'ADSK_Расход воздуха')
        if p is not None and not p.IsReadOnly:
            p.Set(q / M3H)
        if sample is not None:
            for n in (u'ADSK_Наименование', u'ADSK_Номер здания'):
                a, b = sample.LookupParameter(n), fi.LookupParameter(n)
                if a is not None and b is not None and not b.IsReadOnly and a.StorageType == StorageType.String:
                    b.Set(a.AsString() or u'')
            try:
                wa = sample.get_Parameter(BuiltInParameter.ELEM_PARTITION_PARAM)
                wb = fi.get_Parameter(BuiltInParameter.ELEM_PARTITION_PARAM)
                if wa is not None and wb is not None and not wb.IsReadOnly:
                    wb.Set(wa.AsInteger())
            except Exception:
                pass
        made.append(fi.Id)
    return made


# ------------------------------------------------------------------ Excel (SpreadsheetML: один файл, лист на вкладку)
def _x(v):
    return (u'%s' % v).replace(u'&', u'&amp;').replace(u'<', u'&lt;').replace(u'>', u'&gt;').replace(u'"', u'&quot;')


def excel_xml(sheets):
    """sheets — [(имя листа, [заголовки], [строки])]. Числа пишутся числами. → текст файла .xml для Excel."""
    out = [u'<?xml version="1.0" encoding="UTF-8"?>', u'<?mso-application progid="Excel.Sheet"?>',
           u'<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" '
           u'xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">',
           u'<Styles><Style ss:ID="h"><Font ss:Bold="1"/><Interior ss:Color="#E8F5E9" ss:Pattern="Solid"/></Style></Styles>']
    for name, head, rows in sheets:
        nm = _x(name)
        for ch in u'\\/?*[]:':
            nm = nm.replace(ch, u' ')
        out.append(u'<Worksheet ss:Name="%s"><Table>' % nm[:31])
        out.append(u'<Row>' + u''.join(u'<Cell ss:StyleID="h"><Data ss:Type="String">%s</Data></Cell>' % _x(h)
                                       for h in head) + u'</Row>')
        for r in rows:
            cells = []
            for v in r:
                if v is None:
                    cells.append(u'<Cell/>')
                elif isinstance(v, (int, long, float)) and not isinstance(v, bool):
                    cells.append(u'<Cell><Data ss:Type="Number">%s</Data></Cell>' % repr(v))
                else:
                    cells.append(u'<Cell><Data ss:Type="String">%s</Data></Cell>' % _x(v))
            out.append(u'<Row>' + u''.join(cells) + u'</Row>')
        out.append(u'</Table></Worksheet>')
    out.append(u'</Workbook>')
    return u'\n'.join(out)
