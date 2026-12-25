# -*- coding: utf-8 -*-
"""Чей фильтр: какие фильтры вида действуют на выбранный элемент.

Выделите элемент (или ничего — тогда укажете его щелчком, в том числе в связи)
и нажмите кнопку. Окно покажет фильтры активного вида в порядке приоритета:
какие из них ловят элемент, по каким правилам, что делают с графикой — и даст
сразу выключить фильтр (флажок «Вкл.») или его видимость («Видим.»).
Изменения применяются кнопкой «Применить» одним шагом (Ctrl+Z).
Если фильтрами вида управляет шаблон — меняется шаблон (об этом пишет окно).
v3 · 22.10.2026: строки «Категория …» — видимость и графика категории элемента (вкладка категорий
«Видимость/Графика»); если ими управляет шаблон вида — правится шаблон. Владелец (шаблон/вид)
определяется отдельно для фильтров и для категорий.
v2 · 14.10.2026: «Графика ▾» — линии, штриховки, прозрачность, полутон фильтра прямо в окне
(как строка в «Видимость/Графика»); «Применить» — сразу на виде, окно не закрывается.
v2.2: «Блёклость» 0–100 — элементы фильтра бледнеют к белому, каждая система в своём цвете
(служебные фильтры «zz_блёк …», lib/xyz_fade.py)."""
import sys
from pyrevit import revit
import xyz_forms as forms
from Autodesk.Revit.DB import (BuiltInParameter, ElementId, RevitLinkInstance, Transaction, Color,
                               OverrideGraphicSettings, FilteredElementCollector, FillPatternElement,
                               FillPatternTarget, LinePatternElement, FilterElement)
from Autodesk.Revit.UI import (ColorSelectionDialog, ItemSelectionDialogResult, FilterDialog,
                               RevitCommandId, PostableCommand)
from Autodesk.Revit.UI.Selection import ObjectType
from Autodesk.Revit.Exceptions import OperationCanceledException
import System
from System.Windows import (Thickness, TextWrapping, VerticalAlignment, HorizontalAlignment,
                            FontWeights, GridLength, GridUnitType, Visibility, SizeToContent, SystemParameters)
from System.Windows.Controls import (Border, StackPanel, TextBlock, CheckBox, ScrollViewer,
                                     ScrollBarVisibility, Grid, ColumnDefinition, Orientation,
                                     Button, ComboBox, ComboBoxItem, Slider, WrapPanel, DockPanel, Dock,
                                     TextBox, ListBox, ListBoxItem)
from System.Windows.Input import Cursors, Keyboard, ModifierKeys

sys.modules.pop('xyz_filters', None)
import xyz_filters as hf
sys.modules.pop('xyz_fade', None)
import xyz_fade
sys.modules.pop('xyz_fill_preview', None)
import xyz_fill_preview

doc = revit.doc
uidoc = revit.uidoc
view = doc.ActiveView
TITLE = u'Чей фильтр'


def editor_filter_id(fid):
    # Revit 2025 может отвергнуть InvalidElementId даже при наличии фильтров.
    if fid is not None and isinstance(doc.GetElement(fid), FilterElement):
        return fid
    for r in rows:
        if r['kind'] == 'flt' and isinstance(doc.GetElement(r['fid']), FilterElement):
            return r['fid']
    for f in FilteredElementCollector(doc).OfClass(FilterElement):
        if not xyz_fade.is_helper(f):
            return f.Id
    return None


def go_filters(fid=None):
    """Закрыть окно XYZ до запуска штатного редактора в том же контексте Revit."""
    if pending() and forms.alert(u'Есть неприменённые изменения. Применить их перед переходом в «Фильтры»?',
                                 title=TITLE, yes=True, no=True):
        if not apply_changes():
            return
    selected = editor_filter_id(fid)
    if selected is None:
        # Без фильтров в проекте запускаем штатную команду после выхода из XYZ.
        # Перегрузка FilterDialog(doc, name) создала бы лишний фильтр.
        try:
            cmd = RevitCommandId.LookupPostableCommandId(PostableCommand.Filters)
            if not uidoc.Application.CanPostCommand(cmd):
                forms.alert(u'Команда «Фильтры» сейчас недоступна в Revit.', title=TITLE)
                return
            uidoc.Application.PostCommand(cmd)
        except Exception as ex:
            forms.alert(u'Не удалось открыть «Фильтры» Revit.\n%s' % ex, title=TITLE)
            return
    dlg.Tag = selected
    dlg.Close()


def edit_filter(fid):
    try:
        editor = FilterDialog(doc, fid)
        try:
            editor.Show()
        finally:
            editor.Dispose()
    except OperationCanceledException:
        pass
    except Exception as ex:
        forms.alert(u'Не удалось открыть «Фильтры» Revit.\n%s' % ex, title=TITLE)


def _iv(eid):
    try:
        return eid.Value
    except Exception:
        return eid.IntegerValue


# ------------------------------------------------------------ графика фильтра: OverrideGraphicSettings <-> dict
def _col(c):
    try:
        return (int(c.Red), int(c.Green), int(c.Blue)) if (c is not None and c.IsValid) else None
    except Exception:
        return None


def _rc(t):
    return Color(System.Byte(t[0]), System.Byte(t[1]), System.Byte(t[2]))


EMPTY = dict(pl_color=None, pl_weight=-1, pl_pat=-1,
             sfg_vis=True, sfg_pat=-1, sfg_color=None, sbg_vis=True, sbg_pat=-1, sbg_color=None, transp=0,
             cl_color=None, cl_weight=-1, cl_pat=-1,
             cfg_vis=True, cfg_pat=-1, cfg_color=None, cbg_vis=True, cbg_pat=-1, cbg_color=None, halftone=False)


def read_ogs(o):
    w = lambda v: v if v > 0 else -1
    return dict(pl_color=_col(o.ProjectionLineColor), pl_weight=w(o.ProjectionLineWeight),
                pl_pat=_iv(o.ProjectionLinePatternId),
                sfg_vis=bool(o.IsSurfaceForegroundPatternVisible), sfg_pat=_iv(o.SurfaceForegroundPatternId),
                sfg_color=_col(o.SurfaceForegroundPatternColor),
                sbg_vis=bool(o.IsSurfaceBackgroundPatternVisible), sbg_pat=_iv(o.SurfaceBackgroundPatternId),
                sbg_color=_col(o.SurfaceBackgroundPatternColor),
                transp=int(o.Transparency),
                cl_color=_col(o.CutLineColor), cl_weight=w(o.CutLineWeight), cl_pat=_iv(o.CutLinePatternId),
                cfg_vis=bool(o.IsCutForegroundPatternVisible), cfg_pat=_iv(o.CutForegroundPatternId),
                cfg_color=_col(o.CutForegroundPatternColor),
                cbg_vis=bool(o.IsCutBackgroundPatternVisible), cbg_pat=_iv(o.CutBackgroundPatternId),
                cbg_color=_col(o.CutBackgroundPatternColor),
                halftone=bool(o.Halftone))


IDS = {}    # int -> ElementId образцов (без конструктора ElementId(int))


def _eid(v):
    return IDS.get(v, ElementId.InvalidElementId)


def build_ogs(d):
    o = OverrideGraphicSettings()
    if d['pl_color']:
        o.SetProjectionLineColor(_rc(d['pl_color']))
    if d['pl_weight'] > 0:
        o.SetProjectionLineWeight(d['pl_weight'])
    if d['pl_pat'] > 0 or d['pl_pat'] in IDS:
        o.SetProjectionLinePatternId(_eid(d['pl_pat']))
    if d['cl_color']:
        o.SetCutLineColor(_rc(d['cl_color']))
    if d['cl_weight'] > 0:
        o.SetCutLineWeight(d['cl_weight'])
    if d['cl_pat'] > 0 or d['cl_pat'] in IDS:
        o.SetCutLinePatternId(_eid(d['cl_pat']))
    for p, pat, col, vis in (('sfg', o.SetSurfaceForegroundPatternId, o.SetSurfaceForegroundPatternColor,
                              o.SetSurfaceForegroundPatternVisible),
                             ('sbg', o.SetSurfaceBackgroundPatternId, o.SetSurfaceBackgroundPatternColor,
                              o.SetSurfaceBackgroundPatternVisible),
                             ('cfg', o.SetCutForegroundPatternId, o.SetCutForegroundPatternColor,
                              o.SetCutForegroundPatternVisible),
                             ('cbg', o.SetCutBackgroundPatternId, o.SetCutBackgroundPatternColor,
                              o.SetCutBackgroundPatternVisible)):
        if d[p + '_pat'] > 0:
            pat(_eid(d[p + '_pat']))
        if d[p + '_color']:
            col(_rc(d[p + '_color']))
        if not d[p + '_vis']:
            vis(False)
    if d['transp'] > 0:
        o.SetSurfaceTransparency(d['transp'])
    if d['halftone']:
        o.SetHalftone(True)
    return o


NOCH = u'— без изменений'
WEIGHTS = [(-1, u'—')] + [(i, u'%d' % i) for i in range(1, 17)]
_samples = xyz_fill_preview.Samples()
FILLS = [(-1, NOCH)]
_fl = []
for fp in FilteredElementCollector(doc).OfClass(FillPatternElement):
    try:
        pat = fp.GetFillPattern()
        model = pat.Target == FillPatternTarget.Model
        key = _iv(fp.Id)
        label = fp.Name + (u'  (модель)' if model else u'')
        _fl.append((0 if pat.IsSolidFill else 1, model, fp.Name.lower(), key, label))
        IDS[key] = fp.Id
        _samples.add(key, label, pat, model)
    except Exception:
        pass
FILLS += [(v, lbl) for _, _, _, v, lbl in sorted(_fl)]
LINEPATS = [(-1, NOCH)]
try:
    _sid = LinePatternElement.GetSolidPatternId()
    IDS[_iv(_sid)] = _sid
    LINEPATS.append((_iv(_sid), u'Сплошная'))
except Exception:
    pass
for lp in sorted(FilteredElementCollector(doc).OfClass(LinePatternElement), key=lambda x: x.Name.lower()):
    IDS[_iv(lp.Id)] = lp.Id
    LINEPATS.append((_iv(lp.Id), lp.Name))


# ------------------------------------------------------------ 1. какие элементы
targets = []      # (элемент, документ связи или None, подпись)
links_sel = []    # выделенные целиком экземпляры связей
for eid in uidoc.Selection.GetElementIds():
    el = doc.GetElement(eid)
    if isinstance(el, RevitLinkInstance):
        links_sel.append(el)
    elif el is not None and el.Category is not None:
        targets.append((el, None, u''))
# v3.1 · 22.10.2026: элемент связи, выделенный Tab, — сразу в окно, без вопроса «что указать?»
try:
    for ref in uidoc.Selection.GetReferences():
        if _iv(ref.LinkedElementId) <= 0:
            continue
        inst = doc.GetElement(ref.ElementId)
        ldoc = inst.GetLinkDocument() if isinstance(inst, RevitLinkInstance) else None
        lel = ldoc.GetElement(ref.LinkedElementId) if ldoc is not None else None
        if lel is not None and lel.Category is not None:
            targets.append((lel, ldoc, u'связь «%s»' % ldoc.Title))
except Exception:
    pass
if not targets and links_sel:
    # выделена связь целиком — сразу указать элемент в ней
    try:
        ref = uidoc.Selection.PickObject(ObjectType.LinkedElement, u'Укажите элемент в связи')
        inst = doc.GetElement(ref.ElementId)
        ldoc = inst.GetLinkDocument()
        targets.append((ldoc.GetElement(ref.LinkedElementId), ldoc, u'связь «%s»' % ldoc.Title))
    except OperationCanceledException:
        raise SystemExit
if not targets:
    ch = forms.CommandSwitchWindow.show([u'Элемент проекта', u'Элемент в связи'],
                                        message=u'Чей фильтр: что указать?')
    if not ch:
        raise SystemExit
    try:
        if ch == u'Элемент в связи':
            ref = uidoc.Selection.PickObject(ObjectType.LinkedElement, u'Укажите элемент в связи')
            inst = doc.GetElement(ref.ElementId)
            ldoc = inst.GetLinkDocument()
            el = ldoc.GetElement(ref.LinkedElementId)
            targets.append((el, ldoc, u'связь «%s»' % ldoc.Title))
        else:
            ref = uidoc.Selection.PickObject(ObjectType.Element, u'Укажите элемент')
            targets.append((doc.GetElement(ref.ElementId), None, u''))
    except OperationCanceledException:
        raise SystemExit
targets = targets[:200]

# ------------------------------------------------------------ 2. где живут настройки (вид или шаблон)
# v3 · 22.10.2026: всё, чем управляет шаблон вида (фильтры, видимость/графика категорий), правится
# в шаблоне; то, что шаблон не держит, — на самом виде. Владелец определяется отдельно для каждой настройки.
TPL = doc.GetElement(view.ViewTemplateId) if _iv(view.ViewTemplateId) > 0 else None
_NON = set()
if TPL is not None:
    try:
        _NON = set(_iv(x) for x in TPL.GetNonControlledTemplateParameterIds())
    except Exception:
        _NON = set()


def owner_for(bip):
    """Где менять настройку: шаблон, если он её держит, иначе вид."""
    if TPL is not None and _iv(ElementId(bip)) not in _NON:
        return TPL
    return view


owner = owner_for(BuiltInParameter.VIS_GRAPHICS_FILTERS)
tpl_notes = []
if owner is not view:
    tpl_notes.append(u'фильтры')


def cat_owner(cat):
    from Autodesk.Revit.DB import CategoryType
    try:
        ct = cat.CategoryType
    except Exception:
        ct = None
    bip = BuiltInParameter.VIS_GRAPHICS_MODEL
    if ct == CategoryType.Annotation:
        bip = BuiltInParameter.VIS_GRAPHICS_ANNOTATION
    elif ct == CategoryType.AnalyticalModel:
        bip = BuiltInParameter.VIS_GRAPHICS_ANALYTICAL_MODEL
    return owner_for(bip)


def read_rows():
    try:
        fids = list(owner.GetOrderedFilters())
    except Exception:
        fids = list(owner.GetFilters())

    # ------------------------------------------------------------ 3. проверка
    rows = []
    fids = [i for i in fids if not xyz_fade.is_helper(doc.GetElement(i))]
    for k, fid in enumerate(fids, start=1):
        f = doc.GetElement(fid)
        hits, unknown, why = 0, 0, set()
        caches = {}
        for el, ldoc, _ in targets:
            ok, reason = hf.applies(doc, f, el, ldoc, caches.setdefault(id(ldoc), {}))
            if ok:
                hits += 1
            elif ok is None:
                unknown += 1
            if reason:
                why.add(reason)
        try:
            enabled = owner.GetIsFilterEnabled(fid)
        except Exception:
            enabled = True
        visible = owner.GetFilterVisibility(fid)
        ogs = owner.GetFilterOverrides(fid)
        cats = hf.category_names(doc, f) if hasattr(f, 'GetCategories') else []
        rows.append(dict(order=k, fid=fid, f=f, name=f.Name, hits=hits, unknown=unknown, why=why,
                         enabled=enabled, visible=visible, ogs=hf.overrides_text(ogs),
                         color=hf.swatch_color(ogs), cats=cats, rules=hf.filter_rules_text(doc, f),
                         orig=read_ogs(ogs), cur=read_ogs(ogs)))
        fd = xyz_fade.current(doc, owner, f) if hasattr(f, 'GetCategories') else 0
        rows[-1].update(fade_orig=fd, fade_cur=fd, fade_n=len(xyz_fade.helpers(doc, owner, f)) if fd else 0,
                        kind='flt', own=owner)

    # ---- строки категорий выбранных элементов («Видимость/Графика» → вкладка категорий)
    _seen = set()
    for el, ldoc, _ in targets:
        cat = el.Category
        if cat is None:
            continue
        cats_chain = [cat]
        try:
            if cat.Parent is not None:
                cats_chain.insert(0, cat.Parent)     # сначала родительская категория, потом подкатегория
        except Exception:
            pass
        for c in cats_chain:
            key = _iv(c.Id)
            if key in _seen or len(_seen) >= 6:
                continue
            cid = c.Id
            if ldoc is not None:                     # категория связи: встроенные id совпадают с проектом
                pc = doc.Settings.Categories
                try:
                    pcat = None
                    for pcc in pc:
                        if _iv(pcc.Id) == key:
                            pcat = pcc
                            break
                    if pcat is None and c.Parent is not None:
                        par = pc.get_Item(c.Parent.Name)
                        pcat = par.SubCategories.get_Item(c.Name) if par is not None else None
                    if pcat is None:
                        continue
                    cid = pcat.Id
                except Exception:
                    continue
            _seen.add(key)
            co = cat_owner(c)
            try:
                ogs = co.GetCategoryOverrides(cid)
                hidden = co.GetCategoryHidden(cid)
            except Exception:
                continue
            if co is not view and u'видимость/графику категорий' not in tpl_notes:
                tpl_notes.append(u'видимость/графику категорий')
            can_hide = True
            try:
                can_hide = co.CanCategoryBeHidden(cid)
            except Exception:
                pass
            rows.append(dict(order=u'Кат.', fid=cid, f=None, name=u'Категория «%s»' % (
                (c.Parent.Name + u' : ' + c.Name) if c.Parent is not None else c.Name),
                hits=1, unknown=0, why=set(), enabled=True, visible=not hidden, ogs=hf.overrides_text(ogs),
                color=hf.swatch_color(ogs), cats=[], rules=u'настройка категории в «Видимость/Графика»'
                + (u' (шаблон «%s»)' % co.Name if co is not view else u' (вид)'),
                orig=read_ogs(ogs), cur=read_ogs(ogs), fade_orig=0, fade_cur=0, fade_n=0,
                kind='cat', own=co, can_hide=can_hide))

    if not rows:
        forms.alert(u'На виде «%s» нет фильтров, и у элемента не нашлось категории.' % view.Name, title=TITLE)
        raise SystemExit

    # ---- «Графика элемента» на самом виде (не фильтр) — только показать
    el_notes = []
    for el, ldoc, _ in targets[:50]:
        if ldoc is not None:
            continue
        try:
            if hf.overrides_text(view.GetElementOverrides(el.Id)):
                el_notes.append(_iv(el.Id))
        except Exception:
            pass
    tpl_note = u''
    if tpl_notes:
        tpl_note = (u'Шаблоном «%s» управляются %s — изменения запишутся в шаблон и коснутся всех видов '
                    u'с этим шаблоном.' % (TPL.Name, u' и '.join(tpl_notes)))
    if el_notes:
        tpl_note += (u'\nУ элемента задана «Графика элемента» на самом виде (id %s) — она главнее фильтров и '
                     u'категорий; здесь не меняется.' % u', '.join(str(x) for x in el_notes[:5]))
        tpl_note = tpl_note.strip()
    return rows, tpl_note


# Отчёт по применённым настройкам (К-И20). Черновики в него не попадают.
def _report_text():
    import datetime
    L = []
    L.append(u'Чей фильтр · %s' % datetime.datetime.now().strftime('%d.%m.%Y %H:%M'))
    L.append(u'Модель: %s' % doc.Title)
    L.append(u'Вид: %s (id %s)%s' % (view.Name, _iv(view.Id), (u' · шаблон «%s»' % TPL.Name) if TPL else u''))
    for el, ldoc, lab in targets[:50]:
        try:
            from Autodesk.Revit.DB import Element as _El
            tn = _El.Name.GetValue((ldoc or doc).GetElement(el.GetTypeId()))
        except Exception:
            tn = u''
        L.append(u'Элемент: id %s · %s · %s%s' % (_iv(el.Id), el.Category.Name if el.Category else u'?', tn,
                                                   (u' · ' + lab) if lab else u''))
    if len(targets) > 50:
        L.append(u'… и ещё элементов: %d' % (len(targets) - 50))
    if tpl_note:
        L.append(u'')
        L.append(tpl_note)
    L.append(u'')
    fills = dict(FILLS)
    for r in rows:
        if r['kind'] == 'flt':
            act = u'ДЕЙСТВУЕТ' if r['hits'] else (u'неизвестно' if r['unknown'] else u'не действует')
            if not r['enabled']:
                act = u'выключен'
            L.append(u'[%s] Фильтр «%s» — %s (элементов: %d из %d)' % (r['order'], r['name'], act, r['hits'], len(targets)))
        else:
            L.append(u'[%s] %s' % (r['order'], r['name']))
        L.append(u'    вкл.: %s · видимость: %s' % (u'да' if r['enabled'] else u'нет', u'да' if r['visible'] else u'нет'))
        if r.get('cats'):
            L.append(u'    категории: %s' % u', '.join(r['cats']))
        if r.get('rules'):
            L.append(u'    правила: %s' % r['rules'])
        if r.get('ogs'):
            g = r['ogs']
            L.append(u'    графика: %s' % (u', '.join(g) if isinstance(g, (list, tuple)) else g))
        for key, label in ((u'sfg', u'Поверхность, передний план'), (u'sbg', u'Поверхность, фон'),
                           (u'cfg', u'Сечение, передний план'), (u'cbg', u'Сечение, фон')):
            d = r['orig']
            pat, color = d[key + '_pat'], d[key + '_color']
            if pat > 0 or color or not d[key + '_vis']:
                detail = [fills.get(pat, str(pat))] if pat > 0 else []
                if color:
                    detail.append(u'RGB %d,%d,%d' % color)
                if not d[key + '_vis']:
                    detail.append(u'скрыто')
                L.append(u'    %s: %s' % (label, u', '.join(detail)))
        if r.get('fade_orig'):
            L.append(u'    блёклость: %s%%' % r['fade_orig'])
        if r.get('why'):
            L.append(u'    почему: %s' % u'; '.join(sorted(r['why'])))
    return u'\n'.join(L) + u'\n'


def _write_report(path):
    import io
    import os
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    report = _report_text()
    with io.open(path, 'w', encoding='utf-8-sig') as fh:
        fh.write(report)
    return path


def _last_report():
    import os
    try:
        _write_report(os.path.join(System.IO.Path.GetTempPath(), u'xyz_whofilter_last.txt'))
    except Exception:
        pass  # Недоступный TEMP не должен блокировать работу с видом.


def _prune(folder, keep=10):
    """Ограничиваем только историю, созданную этой командой."""
    import os
    import re
    import io
    pattern = re.compile(r'^XYZ_WhoFilter_\d{8}_\d{6}_\d{6}_.+\.txt$')
    count = 0
    for name in sorted(os.listdir(folder), reverse=True):
        if not pattern.match(name):
            continue
        path = os.path.join(folder, name)
        try:
            with io.open(path, 'r', encoding='utf-8-sig') as f:
                own = f.readline(80).startswith(u'Чей фильтр · ')
            if own:
                count += 1
                if count > keep:
                    os.remove(path)
        except (IOError, OSError, UnicodeError):
            pass


def on_to_file(s, e):
    import os
    import re
    import datetime
    try:
        base = os.path.join(System.Environment.GetFolderPath(System.Environment.SpecialFolder.MyDocuments),
                            u'XYZ', u'Чей фильтр')
        nm = re.sub(r'[\\/:*?"<>|]+', u'_', view.Name)[:60]
        stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        path = _write_report(os.path.join(base, u'XYZ_WhoFilter_%s_%s.txt' % (stamp, nm)))
    except Exception as ex:
        forms.alert(u'Не удалось сохранить отчёт:\n%s' % ex, title=TITLE)
        return
    try:
        _prune(base)
        System.Diagnostics.Process.Start(u'explorer.exe', u'/select,"%s"' % path)
    except Exception:
        forms.alert(u'Отчёт сохранён:\n%s' % path, title=TITLE)


# ------------------------------------------------------------ 4. окно
B = forms._brush
n_t = len(targets)
el0, ld0, lab0 = targets[0]
try:
    tname = doc.GetElement(el0.GetTypeId()).Name if ld0 is None else ld0.GetElement(el0.GetTypeId()).Name
except Exception:
    tname = u''
head = u'%s · %s%s' % (el0.Category.Name, tname, (u' · ' + lab0) if lab0 else u'')
if n_t > 1:
    head = u'Выделено элементов: %d (первый: %s)' % (n_t, head)

# ---- мелкие элементы управления редактора графики
def _hex(c):
    return '#%02X%02X%02X' % c


def pick_color(cur):
    """Окно выбора цвета Revit (как в «Видимость/Графика»); если не открылось — стандартное Windows."""
    try:
        d = ColorSelectionDialog()
        if cur:
            d.SetDialogInitialColor(_rc(cur))
        if d.Show() == ItemSelectionDialogResult.Confirmed:
            c = d.SelectedColor
            return (int(c.Red), int(c.Green), int(c.Blue))
        return None
    except Exception:
        from System.Windows.Forms import ColorDialog, DialogResult
        from System.Drawing import Color as DColor
        d = ColorDialog()
        d.FullOpen = True
        if cur:
            d.Color = DColor.FromArgb(cur[0], cur[1], cur[2])
        if d.ShowDialog() == DialogResult.OK:
            return (int(d.Color.R), int(d.Color.G), int(d.Color.B))
        return None


def color_btn(cur, on_change):
    b = Button()
    b.MinWidth = 0
    b.Width = 46
    b.Height = 24
    b.Padding = Thickness(3)
    b.Margin = Thickness(4, 1, 0, 1)
    b.ToolTip = u'Цвет: щелчок — выбрать, правый щелчок — без переопределения'
    sw = Border()
    sw.Width = 34
    sw.Height = 14
    sw.BorderBrush = B(forms.LINE)
    sw.BorderThickness = Thickness(1)
    lab = TextBlock()
    lab.FontSize = 10
    lab.HorizontalAlignment = HorizontalAlignment.Center
    sw.Child = lab
    b.Content = sw
    val = [cur]

    def paint():
        if val[0]:
            sw.Background = B(_hex(val[0]))
            lab.Text = u''
        else:
            sw.Background = B('#FFFFFF')
            lab.Text = u'—'
    paint()

    def click(s, e):
        c = pick_color(val[0])
        if c:
            val[0] = c
            paint()
            on_change(c)

    def clear(s, e):
        val[0] = None
        paint()
        on_change(None)
    b.Click += click
    b.MouseRightButtonUp += clear
    return b


def combo(items, cur, width, on_change, tip=None):
    cb = ComboBox()
    cb.Width = width
    cb.Margin = Thickness(4, 1, 0, 1)
    if tip:
        cb.ToolTip = tip
    fills = items is FILLS
    if fills:
        _samples.configure(cb)
    vals = [v for v, _ in items]
    if cur not in vals:
        items = list(items) + [(cur, u'(id %s)' % cur)]
    sel = 0
    for i, (v, lbl) in enumerate(items):
        it = ComboBoxItem()
        it.Content = lbl
        it.Tag = v
        if fills:
            _samples.decorate(it, v, lbl)
        cb.Items.Add(it)
        if v == cur:
            sel = i
    cb.SelectedIndex = sel
    if fills:
        cb.ToolTip = items[sel][1]

    def changed(s, e):
        if s.SelectedItem is not None:
            if fills:
                s.ToolTip = items[s.SelectedIndex][1]
            on_change(s.SelectedItem.Tag)
    cb.SelectionChanged += changed
    return cb


def check(cur, text, on_change, tip=None):
    c = CheckBox()
    c.Content = text
    c.IsChecked = bool(cur)
    c.VerticalAlignment = VerticalAlignment.Center
    c.Margin = Thickness(4, 1, 4, 1)
    if tip:
        c.ToolTip = tip

    def ch(s, e):
        on_change(bool(s.IsChecked))
    c.Checked += ch
    c.Unchecked += ch
    return c


def matches_name(name, query):
    name = name.lower()
    return all(word in name for word in query.lower().split())


def sample_caption(text, size=12):
    label = TextBlock()
    label.Text = text
    label.FontSize = size
    label.TextWrapping = TextWrapping.Wrap
    label.VerticalAlignment = VerticalAlignment.Center
    return label


def sample_keys(d, side, part):
    # В отдельных ячейках видны даже отключённые настройки.
    if part:
        return [side + part]
    return [side + layer for layer in ('bg', 'fg') if d[side + layer + '_vis']]


def sample_patch(d, side, part):
    line = 'pl' if side == 's' else 'cl'
    keys = sample_keys(d, side, part)
    off = not keys or (part and not d[keys[0] + '_vis'])
    frame = Border()
    frame.Height = 24
    frame.Margin = Thickness(4, 0, 4, 0)
    frame.BorderThickness = Thickness(1)
    stroke = d[line + '_color'] if not part else None
    frame.BorderBrush = B(_hex(stroke) if stroke else '#ABB6AE')
    frame.Background = B('#FFFFFF')
    layers = Grid()
    frame.Child = layers
    tip = []
    for key in ([side + part] if part else [side + 'fg', side + 'bg']):
        pat, color = d[key + '_pat'], d[key + '_color']
        title = u'Передний план' if key.endswith('fg') else u'Фон'
        name = _samples.rows[pat].Item1 if pat in _samples.rows else NOCH
        tip.append(u'%s — %s%s%s' % (title, name, (u' ' + _hex(color)) if color else u'',
                                      u'' if d[key + '_vis'] else u' (выкл.)'))
    for key in keys:
        pat = d[key + '_pat']
        if pat not in _samples.masks:
            continue
        color = d[key + '_color'] or (0, 0, 0)
        layer = Border()
        layer.Background = B(_hex(color))
        layer.OpacityMask = _samples.masks[pat].Value
        if part and min(color) >= 220 and layer.OpacityMask != System.Windows.Media.Brushes.Black:
            frame.Background = B('#69766F')
            tip.append(u'Серая подложка для просмотра светлых линий')
        layers.Children.Add(layer)
    if not layers.Children.Count:
        note = sample_caption(u'Выкл.' if off else u'—', 11)
        note.Foreground = B(forms.MUTE)
        note.HorizontalAlignment = HorizontalAlignment.Center
        layers.Children.Add(note)
    elif off:
        layers.Opacity = 0.45
        content = StackPanel()
        content.Children.Add(frame)
        label = sample_caption(u'Выкл.', 11)
        label.HorizontalAlignment = HorizontalAlignment.Center
        content.Children.Add(label)
        content.ToolTip = u'\n'.join(tip)
        return content
    frame.ToolTip = u'\n'.join(tip)
    return frame


def sample_grid(first, d=None):
    """Одинаковая сетка для шапки и строк, ширина зависит от окна."""
    grid = Grid()
    for weight in (36, 32, 32):
        column = ColumnDefinition()
        column.Width = GridLength(weight, GridUnitType.Star)
        grid.ColumnDefinitions.Add(column)
    grid.Children.Add(first)
    for i, (side, title) in enumerate((('s', u'Проекция'), ('c', u'Сечение')), 1):
        group = StackPanel()
        group.Margin = Thickness(6, 0, 6, 0)
        group.VerticalAlignment = VerticalAlignment.Center
        if d is None:
            heading = sample_caption(title, 13)
            heading.TextAlignment = System.Windows.TextAlignment.Center
            heading.FontWeight = FontWeights.SemiBold
            heading.Foreground = B(forms.GREEN)
            heading.Margin = Thickness(0, 0, 0, 3)
            group.Children.Add(heading)
        cells = Grid()
        for j, (part, caption, weight) in enumerate((
                ('fg', u'Передний план', 34), ('bg', u'Фон', 26), ('', u'Итог', 40))):
            column = ColumnDefinition()
            column.Width = GridLength(weight, GridUnitType.Star)
            cells.ColumnDefinitions.Add(column)
            if d is None:
                cell = sample_caption(caption, 11)
                cell.TextAlignment = System.Windows.TextAlignment.Center
                if not part:
                    cell.FontWeight = FontWeights.SemiBold
            else:
                cell = sample_patch(d, side, part)
                cell.VerticalAlignment = VerticalAlignment.Top
            Grid.SetColumn(cell, j)
            cells.Children.Add(cell)
        group.Children.Add(cells)
        Grid.SetColumn(group, i)
        grid.Children.Add(group)
    return grid


def sample_item(r):
    item = ListBoxItem()
    item.Tag = r
    labels = StackPanel()
    labels.VerticalAlignment = VerticalAlignment.Center
    title = sample_caption(u'%s. %s' % (r['order'], r['name']), 13)
    title.FontWeight = FontWeights.SemiBold
    labels.Children.Add(title)
    en, vi = state[_iv(r['fid'])]
    info = []
    if not en:
        info.append(u'Фильтр выключен')
    if not vi:
        info.append(u'Элементы скрыты')
    if r['cur']['halftone']:
        info.append(u'Полутон')
    if r['cur']['transp']:
        info.append(u'Прозрачность %d %%' % r['cur']['transp'])
    if r['fade_cur']:
        info.append(u'Блёклость %d %%' % r['fade_cur'])
    if r['cur'] == EMPTY:
        info.append(u'Без переопределений графики')
    if info:
        labels.Children.Add(sample_caption(u'  ·  '.join(info), 11))
    item.Content = sample_grid(labels, r['cur'])
    return item


def sample_dialog(target):
    win = forms._Dialog(u'Графика по образцу', width=min(1100, SystemParameters.WorkArea.Width * 0.92))
    win.SizeToContent = SizeToContent.Manual
    win.Height = min(650, SystemParameters.WorkArea.Height * 0.88)
    win.Owner = dlg
    win.WindowStartupLocation = System.Windows.WindowStartupLocation.CenterOwner
    win._s.Text = u'Куда копируем  ·  %s' % target['name']
    win._s.Visibility = Visibility.Visible
    win.add_text(u'Поиск по названию фильтра', size=12)
    search = TextBox()
    search.Margin = Thickness(0, 4, 0, 10)
    win.body.Children.Add(search)
    count = sample_caption(u'')
    header = sample_grid(count)
    header.Margin = Thickness(14, 0, 14 + SystemParameters.VerticalScrollBarWidth, 5)
    win.body.Children.Add(header)
    win.body.Margin = Thickness(18, 12, 18, 0)
    DockPanel.SetDock(win.body, Dock.Top)

    options = StackPanel()
    options.Margin = Thickness(18, 8, 18, 10)
    switches = CheckBox()
    switches.Content = u'Также перенести «Вкл.» и «Видим.»'
    options.Children.Add(switches)
    hint = sample_caption(u'Правила и порядок сохранятся. Для записи нажмите «Применить» или «ОК» в основном окне.')
    hint.Margin = Thickness(0, 4, 0, 0)
    options.Children.Add(hint)
    DockPanel.SetDock(options, Dock.Bottom)
    win.Content.Children.Add(options)

    listing = ListBox()
    listing.Margin = Thickness(18, 0, 18, 0)
    ScrollViewer.SetHorizontalScrollBarVisibility(listing, ScrollBarVisibility.Disabled)
    ScrollViewer.SetVerticalScrollBarVisibility(listing, ScrollBarVisibility.Visible)
    win.Content.Children.Add(listing)
    items = [sample_item(r) for r in rows if r['kind'] == 'flt' and r is not target]
    win.add_button(u'Отмена', None, cancel=True)
    accept = Button()
    accept.Content = u'Скопировать'
    accept.IsDefault = True
    accept.IsEnabled = False
    accept.Margin = Thickness(8, 0, 0, 0)
    win.footer.Children.Add(accept)

    def choose(s, e):
        if listing.SelectedItem is not None:
            win.response = (listing.SelectedItem.Tag, bool(switches.IsChecked))
            win.Close()

    def selection(s, e):
        accept.IsEnabled = listing.SelectedItem is not None

    def search_changed(s, e):
        listing.Items.Clear()
        for item in items:
            if matches_name(item.Tag['name'], search.Text):
                listing.Items.Add(item)
        n = listing.Items.Count
        count.Text = u'Фильтры вида или шаблона  ·  %d' % n if n else u'Нет совпадений'
        if n:
            listing.ScrollIntoView(listing.Items[0])
            if n == 1:
                listing.SelectedIndex = 0

    accept.Click += choose
    listing.SelectionChanged += selection
    for item in items:
        item.MouseDoubleClick += choose
    search.TextChanged += search_changed
    search_changed(None, None)
    win.Loaded += lambda s, e: search.Focus()
    forms.adaptive(win, 'whofilter_sample', min_w=760, min_h=420)
    return win


def copy_sample(target, source, switches):
    # Редактируем только черновик. Сами правила и данные связанного файла не меняем.
    target['cur'] = dict(source['cur'])
    if hasattr(target['f'], 'GetCategories'):
        target['fade_cur'] = source['fade_cur']
    if switches:
        for cb, value in zip(target['switches'], state[_iv(source['fid'])]):
            cb.IsChecked = value
    fill_editor(target['ed'], target)
    target['ed'].Visibility = Visibility.Visible
    mark_dirty(target)


def take_sample(target):
    win = sample_dialog(target)
    win.ShowDialog()
    if win.response:
        copy_sample(target, *win.response)


def fill_editor(host, r):
    """Редактор графики фильтра (как строка в «Видимость/Графика»)."""
    host.Children.Clear()
    d = r['cur']

    def setter(key):
        def f(v):
            d[key] = v
            mark_dirty(r)
        return f

    wrap = WrapPanel()

    def group(title, lines):
        bd = Border()
        bd.BorderBrush = B(forms.LINE)
        bd.BorderThickness = Thickness(1)
        bd.Padding = Thickness(8, 4, 8, 6)
        bd.Margin = Thickness(0, 0, 8, 6)
        bd.Background = B('#FAFAFA')
        sp = StackPanel()
        h = TextBlock()
        h.Text = title
        h.FontWeight = FontWeights.SemiBold
        h.Margin = Thickness(0, 0, 0, 2)
        sp.Children.Add(h)
        for lbl, ctrls, keys in lines:
            row = StackPanel()
            row.Orientation = Orientation.Horizontal
            tb = TextBlock()
            tb.Text = lbl
            tb.Width = 112
            tb.VerticalAlignment = VerticalAlignment.Center
            tb.FontSize = 12
            row.Children.Add(tb)
            for c in ctrls:
                row.Children.Add(c)
            row.Children.Add(reset_btn(keys, lbl))
            sp.Children.Add(row)
        bd.Child = sp
        wrap.Children.Add(bd)

    def reset_btn(keys, lbl):
        """↺ — сбросить только эту строку (без переопределения), остальные настройки не трогать."""
        b = Button()
        b.Content = u'↺'
        b.MinWidth = 0
        b.Width = 26
        b.Height = 24
        b.Padding = Thickness(0)
        b.Margin = Thickness(6, 1, 0, 1)
        b.ToolTip = u'Сбросить только «%s» (без переопределения)' % lbl
        changed = any(d[k] != EMPTY[k] for k in keys)
        b.IsEnabled = changed
        b.Opacity = 1.0 if changed else 0.35

        def click(s, e):
            for k in keys:
                d[k] = EMPTY[k]
            mark_dirty(r)
            fill_editor(host, r)
        b.Click += click
        return b

    def lines_row(p):
        return (u'Линии', [color_btn(d[p + '_color'], setter(p + '_color')),
                           combo(WEIGHTS, d[p + '_weight'], 52, setter(p + '_weight'), u'Вес линий'),
                           combo(LINEPATS, d[p + '_pat'], 128, setter(p + '_pat'), u'Образец линий')],
                (p + '_color', p + '_weight', p + '_pat'))

    def pat_row(p, lbl):
        return (lbl, [check(d[p + '_vis'], u'', setter(p + '_vis'), u'Видимость штриховки'),
                      combo(FILLS, d[p + '_pat'], 194, setter(p + '_pat'), u'Образец штриховки'),
                      color_btn(d[p + '_color'], setter(p + '_color'))],
                (p + '_vis', p + '_pat', p + '_color'))

    sl = Slider()
    sl.Minimum = 0
    sl.Maximum = 100
    sl.Width = 150
    sl.IsSnapToTickEnabled = True
    sl.TickFrequency = 5
    sl.Value = d['transp']
    sl.Margin = Thickness(4, 3, 0, 1)
    sl_t = TextBlock()
    sl_t.Text = u'%d %%' % d['transp']
    sl_t.Margin = Thickness(6, 0, 0, 0)
    sl_t.VerticalAlignment = VerticalAlignment.Center

    def sl_ch(s, e):
        v = int(round(s.Value))
        sl_t.Text = u'%d %%' % v
        if v != d['transp']:
            d['transp'] = v
            mark_dirty(r)
    sl.ValueChanged += sl_ch

    group(u'Проекция / поверхность', [lines_row('pl'), pat_row('sfg', u'Штриховка: перед.'),
                                      pat_row('sbg', u'Штриховка: задн.'), (u'Прозрачность', [sl, sl_t], ('transp',))])
    group(u'Сечение', [lines_row('cl'), pat_row('cfg', u'Штриховка: перед.'), pat_row('cbg', u'Штриховка: задн.')])
    host.Children.Add(wrap)

    bottom = StackPanel()
    bottom.Orientation = Orientation.Horizontal
    bottom.Children.Add(check(d['halftone'], u'Полутон', setter('halftone')))
    if hasattr(r['f'], 'GetCategories'):
        fl = TextBlock()
        fl.Text = u'Блёклость'
        fl.Margin = Thickness(14, 0, 0, 0)
        fl.VerticalAlignment = VerticalAlignment.Center
        tip = (u'Насколько бледнее: 0 — как сейчас, 100 — белый (не видно).\n'
               u'Каждая система бледнеет в своём цвете: на каждую — служебный фильтр «zz_блёк …» '
               u'в конце списка фильтров вида. Цвета берутся с вида в момент «Применить».')
        fl.ToolTip = tip
        bottom.Children.Add(fl)
        fs = Slider()
        fs.Minimum = 0
        fs.Maximum = 100
        fs.Width = 150
        fs.IsSnapToTickEnabled = True
        fs.TickFrequency = 5
        fs.Value = r['fade_cur']
        fs.Margin = Thickness(6, 3, 0, 1)
        fs.ToolTip = tip
        fs_t = TextBlock()
        fs_t.Text = u'%d %%' % r['fade_cur']
        fs_t.Margin = Thickness(6, 0, 0, 0)
        fs_t.VerticalAlignment = VerticalAlignment.Center

        def fs_ch(s, e):
            v = int(round(s.Value))
            fs_t.Text = u'%d %%' % v
            if v != r['fade_cur']:
                r['fade_cur'] = v
                mark_dirty(r)
        fs.ValueChanged += fs_ch
        bottom.Children.Add(fs)
        bottom.Children.Add(fs_t)
    rb = Button()
    rb.Content = u'Сбросить всю графику'
    rb.MinWidth = 0
    rb.Padding = Thickness(10, 2, 10, 2)
    rb.Margin = Thickness(16, 0, 0, 0)
    rb.ToolTip = u'Убрать все переопределения графики этого фильтра (применится кнопкой «Применить»)'

    def reset(s, e):
        d.update(EMPTY)
        mark_dirty(r)
        fill_editor(host, r)
    rb.Click += reset
    bottom.Children.Add(rb)
    host.Children.Add(bottom)


def mark_dirty(r):
    dirty = has_changes(r)
    arrow = u'▴' if r['ed'].Visibility == Visibility.Visible else u'▾'
    r['tb_edit'].Text = u'Графика ' + arrow + (u' (не применено)' if dirty else u'')
    r['tb_g'].Visibility = Visibility.Collapsed if r['cur'] != r['orig'] else Visibility.Visible


def g_text(r, ogs):
    txt = hf.overrides_text(ogs)
    if r['fade_orig']:
        txt.append(u'блёклость %d%% (систем: %d)' % (r['fade_orig'], r['fade_n']))
    return txt


def cur_ogs(r):
    if r['kind'] == 'cat':
        return r['own'].GetCategoryOverrides(r['fid'])
    return r['own'].GetFilterOverrides(r['fid'])


def paint_row(r):
    """Обновить подпись «Графика: …» и цветной квадрат после применения."""
    ogs = cur_ogs(r)
    r['ogs'] = hf.overrides_text(ogs)
    txt = g_text(r, ogs)
    r['tb_g'].Text = u'Графика: ' + (u', '.join(txt) if txt else u'без переопределений')
    c = hf.swatch_color(ogs)
    r['sw'].Background = B(_hex(c)) if c else B('#FFFFFF')


def update_title(r):
    en, vi = state[_iv(r['fid'])]
    hidden = not vi and (r['kind'] == 'cat' or (r['hits'] and en))
    label = r['title']
    label.Text = r['title_text']
    if hidden:
        label.Text += u' — СКРЫТА' if r['kind'] == 'cat' else u' — СКРЫВАЕТ'
    label.Foreground = B(forms.RED if hidden else (
        forms.GREEN if r['kind'] == 'flt' and r['hits'] else forms.INK))


def make_row(r):
    g = Grid()
    for w in (GridLength(30), GridLength(1, GridUnitType.Star), GridLength.Auto):
        cd = ColumnDefinition()
        cd.Width = w
        g.ColumnDefinitions.Add(cd)
    sw = Border()
    sw.Width = 18
    sw.Height = 18
    sw.VerticalAlignment = VerticalAlignment.Top
    sw.Margin = Thickness(0, 2, 0, 0)
    sw.BorderBrush = B(forms.LINE)
    sw.BorderThickness = Thickness(1)
    if r['color']:
        sw.Background = B(_hex(r['color']))
    r['sw'] = sw
    g.Children.Add(sw)
    txt = StackPanel()
    t1 = TextBlock()
    mark = u''
    if r['kind'] == 'cat':
        mark = u''
    elif r['hits']:
        mark = u'  ✔ действует' + (u' (%d из %d)' % (r['hits'], n_t) if n_t > 1 else u'')
    elif r['unknown']:
        mark = u'  ? не проверить'
    t1.Text = u'%s. %s%s' % (r['order'], r['name'], mark)
    t1.FontWeight = FontWeights.SemiBold
    t1.TextWrapping = TextWrapping.Wrap
    r['title'], r['title_text'] = t1, t1.Text
    txt.Children.Add(t1)
    for key, s_, sz in ((None, u'Категории: ' + u', '.join(r['cats'][:12]) + (u' …' if len(r['cats']) > 12 else u''), 11.5),
                        (None, u'Правила: ' + r['rules'], 11.5),
                        ('tb_g', u'Графика: ' + (u', '.join(g_text(r, cur_ogs(r))) or u'без переопределений'), 11.5),
                        (None, u'; '.join(sorted(r['why'])) if (r['why'] and not r['hits']) else u'', 11)):
        if not s_:
            continue
        tb = TextBlock()
        tb.Text = s_
        tb.TextWrapping = TextWrapping.Wrap
        tb.FontSize = sz
        tb.Foreground = B(forms.MUTE)
        txt.Children.Add(tb)
        if key:
            r[key] = tb
    # раскрывашка редактора графики
    te = TextBlock()
    te.Text = u'Графика ▾'
    te.Foreground = B(forms.GREEN)
    te.FontWeight = FontWeights.SemiBold
    te.FontSize = 12
    te.Cursor = Cursors.Hand
    te.Margin = Thickness(0, 3, 0, 0)
    te.HorizontalAlignment = HorizontalAlignment.Left
    te.ToolTip = u'Линии, штриховки, прозрачность, полутон этого фильтра'
    actions = WrapPanel()
    te.VerticalAlignment = VerticalAlignment.Center
    actions.Children.Add(te)
    txt.Children.Add(actions)
    r['tb_edit'] = te
    if r['kind'] == 'flt':
        if n_flt > 1:
            sample = Button()
            sample.Content = u'По образцу…'
            sample.Margin = Thickness(12, 3, 0, 0)
            sample.Padding = Thickness(10, 2, 10, 2)
            sample.ToolTip = (u'Взять графику другого фильтра этого вида или шаблона, '
                              u'даже если он не действует на выбранный элемент')
            sample.Click += lambda s, e: take_sample(r)
            actions.Children.Add(sample)
        tf = TextBlock()
        tf.Text = u'Изменить фильтр в Revit ▸'
        tf.Foreground = B(forms.MUTE)
        tf.FontSize = 11.5
        tf.Cursor = Cursors.Hand
        tf.Margin = Thickness(12, 3, 0, 0)
        tf.VerticalAlignment = VerticalAlignment.Center
        tf.HorizontalAlignment = HorizontalAlignment.Left
        tf.ToolTip = u'Открыть окно Revit «Фильтры» (категории, правила). После «ОК» или «Отмена» это окно откроется снова.'
        tf.MouseLeftButtonUp += lambda s, e, fid=r['fid']: go_filters(fid)
        actions.Children.Add(tf)
    ed = StackPanel()
    ed.Visibility = Visibility.Collapsed
    ed.Margin = Thickness(0, 6, 0, 2)
    txt.Children.Add(ed)
    r['ed'] = ed

    def toggle(s, e):
        if ed.Visibility == Visibility.Visible:
            ed.Visibility = Visibility.Collapsed
        else:
            if not ed.Children.Count:
                fill_editor(ed, r)
            ed.Visibility = Visibility.Visible
        mark_dirty(r)
    te.MouseLeftButtonUp += toggle

    Grid.SetColumn(txt, 1)
    g.Children.Add(txt)
    box = StackPanel()
    box.Orientation = Orientation.Horizontal
    box.VerticalAlignment = VerticalAlignment.Top
    box.Margin = Thickness(10, 0, 0, 0)
    st = state.setdefault(_iv(r['fid']), [r['enabled'], r['visible']])
    update_title(r)
    r['switches'] = []
    for i, lbl in ((0, u'Вкл.'), (1, u'Видим.')):
        if r['kind'] == 'cat' and (i == 0 or not r.get('can_hide', True)):
            continue
        cb = CheckBox()
        cb.Content = lbl
        cb.IsChecked = st[i]
        cb.Margin = Thickness(8, 0, 0, 0)

        def ch(s, e, i=i, st=st):
            st[i] = bool(s.IsChecked)
            update_title(r)
            mark_dirty(r)
        cb.Checked += ch
        cb.Unchecked += ch
        box.Children.Add(cb)
        r['switches'].append(cb)
    Grid.SetColumn(box, 2)
    g.Children.Add(box)
    bd = Border()
    bd.Padding = Thickness(10, 6, 10, 6)
    bd.BorderBrush = B(forms.LINE)
    bd.BorderThickness = Thickness(0, 0, 0, 1)
    bd.Background = B('#F3F6FB') if r['kind'] == 'cat' else (B('#F1F8F2') if r['hits'] else B('#FFFFFF'))
    bd.Child = g
    panel.Children.Add(bd)
    row_borders.append((bd, r))


def refresh(s=None, e=None):
    allv = bool(show_all.IsChecked)
    query = find_filter.Text.strip()
    show_all.IsEnabled = not query
    shown = 0
    for bd, r in row_borders:
        vis = matches_name(r['name'], query) if query else (allv or r['hits'] or r['unknown'])
        bd.Visibility = Visibility.Visible if vis else Visibility.Collapsed
        shown += 1 if vis else 0
    no_result.Visibility = Visibility.Collapsed if shown else Visibility.Visible
    if s is find_filter:
        sv.ScrollToTop()
    if not shown and not query and not allv:
        show_all.IsChecked = True


# ------------------------------------------------------------ 5. применить (окно остаётся открытым)
def has_changes(r):
    return (state[_iv(r['fid'])] != [r['enabled'], r['visible']] or r['cur'] != r['orig']
            or r['fade_cur'] != r['fade_orig'])


def pending():
    return [r for r in rows if has_changes(r)]


FADE_LIMIT = 25


def apply_changes():
    changes = pending()
    if not changes:
        return True
    for r in changes:
        if r['fade_cur'] and r['fade_cur'] != r['fade_orig'] and not r['fade_orig']:
            n = xyz_fade.count(doc, view, r['f'])
            if n > FADE_LIMIT and not forms.alert(
                    u'Для блёклости «%s» понадобится служебных фильтров: %d (по одному на систему).\n\n'
                    u'Много фильтров может замедлить перерисовку вида. Продолжить?' % (r['name'], n),
                    title=TITLE, yes=True, no=True):
                r['fade_cur'] = r['fade_orig']
                if r['ed'].Children.Count:
                    fill_editor(r['ed'], r)
                mark_dirty(r)
    changes = pending()
    if not changes:
        return True
    # цвет линий/штриховки у самого фильтра перекрывает блёклость (в Revit главнее фильтр выше в списке,
    # а служебные стоят в конце) — предложить убрать
    CK = ('pl_color', 'cl_color', 'sfg_color', 'sbg_color', 'cfg_color', 'cbg_color')
    for r in changes:
        if r['fade_cur'] and any(r['cur'][c] for c in CK):
            if forms.alert(u'У фильтра «%s» задан свой цвет линий или штриховки — он перекроет блёклость, '
                           u'и все его системы будут этого цвета.\n\nУбрать цвета у фильтра (полутон и прозрачность '
                           u'останутся)?' % r['name'], title=TITLE, yes=True, no=True):
                for c in CK:
                    r['cur'][c] = None
                if r['ed'].Children.Count:
                    fill_editor(r['ed'], r)
    notes = []
    t = Transaction(doc, TITLE + (u': шаблон «%s»' % TPL.Name if any(r['own'] is not view for r in changes) else u': фильтры вида'))
    t.Start()
    try:
        for r in changes:
            en, vi = state[_iv(r['fid'])]
            o = r['own']
            if r['kind'] == 'cat':
                if vi != r['visible']:
                    o.SetCategoryHidden(r['fid'], not vi)
                if r['cur'] != r['orig']:
                    o.SetCategoryOverrides(r['fid'], build_ogs(r['cur']))
                continue
            if en != r['enabled']:
                o.SetIsFilterEnabled(r['fid'], en)
            if vi != r['visible']:
                o.SetFilterVisibility(r['fid'], vi)
            if r['cur'] != r['orig']:
                o.SetFilterOverrides(r['fid'], build_ogs(r['cur']))
        # блёклость — после остальных изменений (цвета берутся из настроек фильтров, перерисовка не нужна)
        for r in changes:
            if r['kind'] == 'flt' and (r['fade_cur'] != r['fade_orig'] or (r['fade_cur'] and r['cur'] != r['orig'])):
                n, nt = xyz_fade.apply(doc, view, owner, r['f'], r['fade_cur'], hf)
                r['fade_n'] = n
                notes.extend(u'«%s»: %s' % (r['name'], x) for x in nt)
                if r['fade_cur'] and not n:
                    notes.append(u'«%s»: на виде нет элементов этого фильтра — блёклость не задана' % r['name'])
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        import traceback
        forms.alert(u'Не удалось применить:\n\n' + traceback.format_exc(), title=TITLE)
        return False
    for r in changes:
        r['enabled'], r['visible'] = state[_iv(r['fid'])]
        r['orig'] = dict(r['cur'])
        r['fade_orig'] = r['fade_cur']
        paint_row(r)
        mark_dirty(r)
    _last_report()
    try:
        uidoc.RefreshActiveView()
    except Exception:
        pass
    if notes:
        forms.alert(u'\n'.join(notes[:20]), title=TITLE)
    return True


def on_apply(s, e):
    apply_changes()


def on_ok(s, e):
    if apply_changes():
        dlg.Close()


def on_close(s, e):
    if pending() and forms.alert(u'Есть неприменённые изменения. Применить их?', title=TITLE, yes=True, no=True):
        apply_changes()
    dlg.Close()


def on_unfade(s, e):
    n = sum(1 for i in owner.GetFilters() if xyz_fade.is_helper(doc.GetElement(i)))
    if not n:
        forms.alert(u'На этом виде блёклости нет.', title=TITLE)
        return
    if not forms.alert(u'Убрать всю блёклость с вида (служебных фильтров: %d)?' % n, title=TITLE, yes=True, no=True):
        return
    t = Transaction(doc, TITLE + u': убрать блёклость')
    t.Start()
    xyz_fade.remove_all(doc, owner)
    t.Commit()
    for r in rows:
        r['fade_orig'] = r['fade_cur'] = r['fade_n'] = 0
        if r['ed'].Children.Count:
            fill_editor(r['ed'], r)
        paint_row(r)
        mark_dirty(r)
    _last_report()
    try:
        uidoc.RefreshActiveView()
    except Exception:
        pass


def scroll_list(sender, e):
    # Ctrl+колесо обрабатывает forms.adaptive. Закрытые списки графики
    # не должны менять выбранную штриховку или толщину при прокрутке.
    if e.Handled or (Keyboard.Modifiers & ModifierKeys.Control) == ModifierKeys.Control or not e.Delta:
        return
    if sender.ScrollableHeight > 0:
        lines = SystemParameters.WheelScrollLines
        step = sender.ViewportHeight if lines < 0 else lines * 16.0
        sender.ScrollToVerticalOffset(sender.VerticalOffset - step * e.Delta / 120.0)
        e.Handled = True


keep_all, offset, query_text = False, 0.0, u''
while True:
    rows, tpl_note = read_rows()
    _last_report()
    dlg = forms._Dialog(TITLE, width=min(1010, SystemParameters.WorkArea.Width * 0.92))
    dlg.SizeToContent = SizeToContent.Manual
    dlg.Height = min(820, SystemParameters.WorkArea.Height * 0.9)
    dlg.Tag = None
    n_hit = sum(1 for r in rows if r['hits'] and r['kind'] == 'flt')
    n_flt = sum(1 for r in rows if r['kind'] == 'flt')
    dlg._s.Text = u'%s · вид «%s» · действуют фильтров: %d из %d' % (head, view.Name, n_hit, n_flt)
    dlg._s.Visibility = Visibility.Visible
    if tpl_note:
        t = TextBlock()
        t.Text = tpl_note
        t.TextWrapping = TextWrapping.Wrap
        t.Foreground = B(forms.RED)
        t.Margin = Thickness(0, 0, 0, 8)
        dlg.body.Children.Add(t)
    hint = TextBlock()
    hint.Text = (u'Приоритет у фильтров выше в списке. «Вкл.» включает фильтр, «Видим.» показывает его элементы. '
                 u'«Применить» обновляет вид и оставляет окно открытым.')
    if not n_hit:
        hint.Text += (u' Если нет подходящего фильтра, выделите элемент и нажмите «Зафильтровать тип элемента». '
                      u'В строке нового фильтра выберите «По образцу…», чтобы перенести графику.')
    hint.TextWrapping = TextWrapping.Wrap
    hint.Foreground = B(forms.MUTE)
    hint.FontSize = 11.5
    hint.Margin = Thickness(0, 0, 0, 8)
    dlg.body.Children.Add(hint)
    tools = DockPanel()
    tools.Margin = Thickness(0, 0, 0, 8)
    tf_b = Button()
    tf_b.Content = u'В файл'
    tf_b.MinWidth = 75
    tf_b.Margin = Thickness(12, 0, 0, 0)
    tf_b.ToolTip = (u'Сохранить применённые настройки всех фильтров в «Документы\\XYZ\\Чей фильтр». '
                    u'Хранятся 10 последних отчётов. Для записи текущих правок сначала нажмите «Применить».')
    tf_b.Click += on_to_file
    DockPanel.SetDock(tf_b, Dock.Right)
    tools.Children.Add(tf_b)
    show_all = CheckBox()
    show_all.Content = u'Показать все фильтры'
    show_all.VerticalAlignment = VerticalAlignment.Center
    show_all.Margin = Thickness(18, 0, 0, 0)
    show_all.IsChecked = keep_all
    DockPanel.SetDock(show_all, Dock.Right)
    tools.Children.Add(show_all)
    caption = sample_caption(u'Поиск по всем фильтрам')
    caption.Margin = Thickness(0, 0, 8, 0)
    tools.Children.Add(caption)
    find_filter = TextBox()
    find_filter.Text = query_text
    find_filter.ToolTip = u'Ищет по названию без учёта регистра, включая фильтры, которые не действуют на элемент'
    tools.Children.Add(find_filter)
    dlg.body.Children.Add(tools)

    panel = StackPanel()
    no_result = sample_caption(u'Совпадений нет. Измените запрос или очистите поле поиска.')
    no_result.Margin = Thickness(12)
    panel.Children.Add(no_result)
    sv = ScrollViewer()
    sv.VerticalScrollBarVisibility = ScrollBarVisibility.Auto
    sv.HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled
    sv.CanContentScroll = False
    sv.PreviewMouseWheel += scroll_list
    sv.Content = panel
    frame = Border()
    frame.BorderBrush = B(forms.LINE)
    frame.BorderThickness = Thickness(1)
    frame.Background = B('#FFFFFF')
    frame.Child = sv
    # StackPanel измеряет детей с бесконечной высотой. Отдаём списку остаток
    # DockPanel между заголовком и кнопками, в том числе при масштабировании.
    DockPanel.SetDock(dlg.body, Dock.Top)
    dlg.body.Margin = Thickness(18, 14, 18, 0)
    frame.Margin = Thickness(18, 0, 18, 14)
    dlg.Content.Children.Add(frame)

    state = {}       # fid -> [enabled, visible]
    row_borders = []


    for r in rows:
        make_row(r)


    show_all.Checked += refresh
    show_all.Unchecked += refresh
    find_filter.TextChanged += refresh
    refresh()


    fb = Button()
    fb.Content = u'Фильтры…'
    fb.Margin = Thickness(0, 0, 8, 0)
    fb.MinWidth = 90
    fb.ToolTip = u'Открыть категории и правила фильтров в Revit'
    fb.Click += lambda s, e: go_filters(None)
    dlg.footer.Children.Add(fb)
    ub = Button()
    ub.Content = u'Убрать всю блёклость'
    ub.Margin = Thickness(0, 0, 24, 0)
    ub.MinWidth = 90
    ub.ToolTip = u'Удалить все служебные фильтры «zz_блёк …» с этого вида (или шаблона)'
    ub.Click += on_unfade
    dlg.footer.Children.Add(ub)

    for text, handler, primary, cancel in ((u'Закрыть', on_close, False, True), (u'Применить', on_apply, False, False),
                                           (u'ОК', on_ok, True, False)):
        b = Button()
        b.Content = text
        b.Margin = Thickness(8, 0, 0, 0)
        b.MinWidth = 90
        b.IsDefault = primary
        b.IsCancel = cancel
        b.Click += handler
        dlg.footer.Children.Add(b)

    forms.adaptive(dlg, 'whofilter', min_w=680, min_h=420)
    sv.ScrollToVerticalOffset(offset)
    dlg.ShowDialog()
    if dlg.Tag is None:
        break
    keep_all, offset, query_text = bool(show_all.IsChecked), sv.VerticalOffset, find_filter.Text
    edit_filter(dlg.Tag)
