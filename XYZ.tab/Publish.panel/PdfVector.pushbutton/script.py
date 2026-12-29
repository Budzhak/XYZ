# -*- coding: utf-8 -*-
"""PDF экспорт. Отмеченные листы печатаются целиком в растр без замены графики.
В гибридном режиме снимки связей используются там, где их можно разместить.
Временные изменения графики откатываются перед сборкой альбома.
"""
import os
import io
import re
import json
import time
import datetime
import clr
# Revit 2025 (.NET 8): Process живёт в отдельной сборке — подключить явно
for _asm in ('System.Diagnostics.Process', 'System.ComponentModel.Primitives'):
    try:
        clr.AddReference(_asm)
    except Exception:
        pass
from System.Diagnostics import Process, ProcessStartInfo

from pyrevit import revit, DB
from System.Collections.Generic import List
import xyz_forms as forms
import sys
sys.modules.pop('xyz_snap', None)
import xyz_snap

doc = revit.doc
uidoc = revit.uidoc
TITLE = u'PDF экспорт'

# параметры «Графика» (Параметры отображения графики) — всё, что может включить растр
# «Модель» (стиль, рёбра, силуэты…) НЕ берём из шаблона: в ней хранится, что видно на схемах;
# стиль и прозрачность модели правим у самого вида (или у его шаблона).
GDO = (DB.BuiltInParameter.GRAPHIC_DISPLAY_OPTIONS_SHADOWS,
       DB.BuiltInParameter.GRAPHIC_DISPLAY_OPTIONS_SKETCHY_LINES,
       DB.BuiltInParameter.GRAPHIC_DISPLAY_OPTIONS_FOG,
       DB.BuiltInParameter.GRAPHIC_DISPLAY_OPTIONS_LIGHTING,
       DB.BuiltInParameter.GRAPHIC_DISPLAY_OPTIONS_PHOTO_EXPOSURE,
       DB.BuiltInParameter.GRAPHIC_DISPLAY_OPTIONS_BACKGROUND)
SHADED = (DB.DisplayStyle.Shading, DB.DisplayStyle.ShadingWithEdges,
          DB.DisplayStyle.Realistic, DB.DisplayStyle.RealisticWithEdges)
LIB = os.path.normpath(os.path.join(os.path.dirname(__file__), u'..', u'..', u'..', u'lib'))


def iv(eid):
    try:
        return eid.Value
    except AttributeError:
        return eid.IntegerValue


def nat_key(text):
    return [(0, int(p), u'') if p.isdigit() else (1, 0, p.lower()) for p in re.split(u'(\\d+)', text or u'') if p]


def safe(name):
    return re.sub(u'[\\\\/:*?"<>|]+', u'_', name).strip() or u'лист'


def collection(sheet):
    try:
        el = doc.GetElement(sheet.SheetCollectionId)
        return el.Name if el is not None else u''
    except Exception:
        return u''


# ---------------------------------------------------------------- выбор листов
def pick_sheets():
    sel = [doc.GetElement(i) for i in uidoc.Selection.GetElementIds()]
    sel = [s for s in sel if isinstance(s, DB.ViewSheet)]
    allsh = [s for s in DB.FilteredElementCollector(doc).OfClass(DB.ViewSheet) if not s.IsPlaceholder]
    allsh.sort(key=lambda s: (nat_key(collection(s)), nat_key(s.SheetNumber)))
    if sel:
        sel.sort(key=lambda s: (nat_key(collection(s)), nat_key(s.SheetNumber)))
        res = forms.CommandSwitchWindow.show([u'Выделенные листы (%d)' % len(sel), u'Выбрать из списка'],
                                             title=TITLE, message=u'Какие листы выгрузить?')
        if not res:
            return None
        if res.startswith(u'Выделенные'):
            return sel
    labels = []
    for s in allsh:
        c = collection(s)
        labels.append(u'%s%s - %s' % (u'[%s]  ' % c if c else u'', s.SheetNumber, s.Name))
    picked = forms.SelectFromList.show(labels, multiselect=True, title=u'Листы для PDF', button_name=u'Дальше')
    if not picked:
        return None
    ps = set(picked)
    return [s for s, l in zip(allsh, labels) if l in ps]


# ---------------------------------------------------------------- листы «растром» (помечает db)
def pick_raster(sheets, selected=None):
    from pyrevit import forms as _pf
    selected = selected or set()
    items = []
    for s in sheets:
        c = collection(s)
        it = _pf.TemplateListItem(u'%s%s - %s' % (u'[%s]  ' % c if c else u'', s.SheetNumber, s.Name),
                                  checked=iv(s.Id) in selected)
        it.sheet = s
        items.append(it)
    res = forms.SelectFromList.show(items, multiselect=True, title=u'Отдельные листы растром',
                                    button_name=u'Готово', return_all=True)
    if res is None:
        return None
    return set(iv(it.sheet.Id) for it in res if it.state)


# ---------------------------------------------------------------- тяжёлые листы
PLAN_TYPES = (DB.ViewType.FloorPlan, DB.ViewType.CeilingPlan, DB.ViewType.EngineeringPlan, DB.ViewType.AreaPlan,
              DB.ViewType.Section, DB.ViewType.Elevation, DB.ViewType.Detail)


def direct_views(sheets):
    """Виды для прямой печати. Значение — число PDF, ноль при наличии скрытых изображений."""
    by_owner = {}
    image_owners = set()
    types = {}
    for im in DB.FilteredElementCollector(doc).OfClass(DB.ImageInstance):
        image_owners.add(iv(im.OwnerViewId))
        tid = im.GetTypeId()
        key = iv(tid)
        if key not in types:
            it = doc.GetElement(tid)
            names = []
            for element in (im, it):
                try:
                    names.append(DB.Element.Name.GetValue(element))
                except Exception:
                    names.append(getattr(element, 'Name', None))
            try:
                names.append(it.Path)
            except Exception:
                pass  # импортированный PDF может не иметь доступного пути
            types[key] = any((n or u'').lower().endswith(u'.pdf') for n in names)
        if types[key]:
            by_owner.setdefault(iv(im.OwnerViewId), set()).add(iv(im.Id))
    result = {}
    rc = DB.ElementId(DB.BuiltInCategory.OST_RasterImages)
    checked = set()
    for sh in sheets:
        for vid in sh.GetAllPlacedViews():
            k = iv(vid)
            if k in checked:
                continue
            checked.add(k)
            v = doc.GetElement(vid)
            if v is None or v.ViewType not in PLAN_TYPES:
                continue
            # У основного вида и зависимых видов могут быть общие изображения.
            # При скрытой категории не включать их вместе со снимком связей.
            primary = v.GetPrimaryViewId()
            parent = v if primary == DB.ElementId.InvalidElementId else doc.GetElement(primary)
            owners = {k, iv(parent.Id)}
            owners.update(iv(dep) for dep in parent.GetDependentViewIds())
            if v.GetCategoryHidden(rc):
                if not owners.isdisjoint(image_owners):
                    result[k] = 0
                continue
            ids = set()
            for owner in owners:
                ids.update(by_owner.get(owner, ()))
            if not ids:
                continue
            try:
                count = sum(1 for im in DB.FilteredElementCollector(doc, vid).OfClass(DB.ImageInstance)
                            if iv(im.Id) in ids and not im.IsHidden(v))
            except Exception:
                count = len(ids)  # при сомнении сохраняем штатную графику вида
            if count:
                result[k] = count
    return result


# ---------------------------------------------------------------- подготовка видов
def clean_template():
    """Временный шаблон, управляющий только «Графикой»: всё выключено (берётся у нового 3D-вида)."""
    vft = [t for t in DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType)
           if t.ViewFamily == DB.ViewFamily.ThreeDimensional][0]
    v = DB.View3D.CreateIsometric(doc, vft.Id)
    v.ViewTemplateId = DB.ElementId.InvalidElementId
    v.DisplayStyle = DB.DisplayStyle.HLR
    m = v.GetViewDisplayModel()
    m.Transparency = 0
    m.SmoothEdges = False
    v.SetViewDisplayModel(m)
    t = v.CreateViewTemplate()
    keep = set(int(g) for g in GDO)
    t.SetNonControlledTemplateParameterIds(List[DB.ElementId]([i for i in t.GetTemplateParameterIds() if iv(i) not in keep]))
    return t


def prepare_views(sheets, flat, direct):
    tmpl = None
    protected = set(iv(doc.GetElement(vid).ViewTemplateId) for sh in sheets
                    for vid in sh.GetAllPlacedViews() if iv(vid) in direct)
    protected.discard(iv(DB.ElementId.InvalidElementId))
    keep = [DB.ElementId(g) for g in GDO]
    freed = set(); done = set(); n = 0; nshade = 0
    for sh in sheets:
        for vid in sh.GetAllPlacedViews():
            if iv(vid) in direct or iv(vid) in done:
                continue
            done.add(iv(vid))
            v = doc.GetElement(vid)
            if v is None or isinstance(v, DB.ViewSchedule) or v.ViewType in (DB.ViewType.Legend, DB.ViewType.DraftingView):
                continue
            if tmpl is None:
                tmpl = clean_template()
            ds = v.DisplayStyle      # как сейчас видно на листе (с учётом шаблона)
            tid = v.ViewTemplateId
            # Общий шаблон нельзя править через соседний вид с тем же шаблоном.
            if iv(tid) in protected:
                v.ViewTemplateId = DB.ElementId.InvalidElementId
                tid = v.ViewTemplateId
            if isinstance(v, DB.View3D):
                # 3D-схемы: шаблон «Графики» не применять — после него на схемах проявляется
                # скрытая архитектура (стены, перекрытия). Достаточно «Одноцветного» стиля.
                owner = v
                if iv(tid) > 0:
                    T = doc.GetElement(tid)
                    mid = int(DB.BuiltInParameter.GRAPHIC_DISPLAY_OPTIONS_MODEL)
                    if not any(iv(i) == mid for i in T.GetNonControlledTemplateParameterIds()):
                        owner = T
                try:
                    if ds in SHADED:
                        if flat:
                            owner.DisplayStyle = DB.DisplayStyle.FlatColors
                        nshade += 1
                except Exception:
                    pass
                n += 1
                continue
            if iv(tid) > 0 and iv(tid) not in freed:
                T = doc.GetElement(tid)
                nc = list(T.GetNonControlledTemplateParameterIds())
                have = set(iv(i) for i in nc)
                for k in keep:
                    if iv(k) not in have:
                        nc.append(k)
                T.SetNonControlledTemplateParameterIds(List[DB.ElementId](nc))
                freed.add(iv(tid))
            try:
                v.ApplyViewTemplateParameters(tmpl)
            except Exception:
                continue
            try:
                dc = v.GetDepthCueing()
                if dc.EnableDepthCueing:
                    dc.EnableDepthCueing = False
                    v.SetDepthCueing(dc)
            except Exception:
                pass
            # стиль и прозрачность модели — там, где они заданы (шаблон или сам вид)
            owner = v
            if iv(tid) > 0:
                T = doc.GetElement(tid)
                mid = int(DB.BuiltInParameter.GRAPHIC_DISPLAY_OPTIONS_MODEL)
                if not any(iv(i) == mid for i in T.GetNonControlledTemplateParameterIds()):
                    owner = T
            try:
                if ds in SHADED:
                    if flat:
                        owner.DisplayStyle = DB.DisplayStyle.FlatColors
                    nshade += 1
                m = owner.GetViewDisplayModel()
                if m.Transparency or m.SmoothEdges:
                    m.Transparency = 0
                    m.SmoothEdges = False
                    owner.SetViewDisplayModel(m)
            except Exception:
                pass
            n += 1
    return n, nshade


# Сетка листа: стили линий, которые на экране есть, а в PDF — нет. Только точные имена из настройки
# pdf_hide_styles (xyz_settings.json), только линии самих листов (db 31.10.2026: прежний поиск по слову
# «Невидим» скрывал и вспомогательные линии на видах чертежей).
HIDE_STYLES_DEFAULT = [u'db_Сетка листа', u'db_Сетка листа_Красная']


def hide_style_names():
    try:
        import xyz_settings
        names = xyz_settings.get('pdf_hide_styles')
        if names is None:
            names = list(HIDE_STYLES_DEFAULT)
            try:
                xyz_settings.set('pdf_hide_styles', names)   # чтобы db видел ключ в файле и мог дополнить
            except Exception:
                pass
    except Exception:
        names = list(HIDE_STYLES_DEFAULT)
    if isinstance(names, basestring):
        names = [names]
    return set((n or u'').strip() for n in names if (n or u'').strip())


def guide_styles():
    """Подкатегории «Линии» с ТОЧНЫМ именем из списка pdf_hide_styles."""
    names = hide_style_names()
    cat = doc.Settings.Categories.get_Item(DB.BuiltInCategory.OST_Lines)
    res = []
    for c in cat.SubCategories:
        if (c.Name or u'') in names:
            res.append(c.Id)
    return res


def hide_guides(sheets):
    """Скрыть стили сетки листа на самих листах (не на видах; вызывать в откатываемой группе). Возвращает число листов."""
    ids = guide_styles()
    if not ids:
        return 0
    n = 0
    for sh in sheets:
        hit = False
        for cid in ids:
            try:
                if sh.CanCategoryBeHidden(cid) and not sh.GetCategoryHidden(cid):
                    sh.SetCategoryHidden(cid, True)
                    hit = True
            except Exception:
                pass
        if hit:
            n += 1
    return n


def pick_export(sheets):
    import xyz_settings
    from System.Windows import Thickness, FontWeights, Visibility
    from System.Windows.Controls import RadioButton, CheckBox, StackPanel, TextBlock, Button

    marked = set((xyz_settings.get('pdf_raster') or {}).get(doc.Title, []))
    subset = set(iv(s.Id) for s in sheets if s.UniqueId in marked)
    if len(subset) == len(sheets):
        subset.clear()
    dpi = 600 if xyz_settings.get('pdf_vector_dpi') == 600 else 300
    dlg = forms._Dialog(TITLE, width=506)
    dlg._s.Visibility = Visibility.Visible

    def option(parent, group, title, hint, value):
        radio = RadioButton()
        radio.GroupName = group
        radio.Tag = value
        radio.Margin = Thickness(0, 9, 0, 1)
        lines = StackPanel()
        head = TextBlock()
        head.Text = title
        head.FontWeight = FontWeights.SemiBold
        lines.Children.Add(head)
        if hint:
            note = TextBlock()
            note.Text = hint
            note.FontSize = 12
            note.Foreground = forms._brush('#48594D')
            note.Margin = Thickness(0, 2, 0, 0)
            lines.Children.Add(note)
        radio.Content = lines
        parent.Children.Add(radio)
        return radio

    dlg.add_text(u'Режим экспорта', size=14).FontWeight = FontWeights.SemiBold
    raster_mode = option(dlg.body, 'mode', u'Растровый  ·  самый быстрый для первого выпуска',
                         u'Лист одной картинкой. Файл обычно меньше, поиск по тексту недоступен.', 'raster')
    hybrid_mode = option(dlg.body, 'mode', u'Гибридный  ·  баланс скорости и качества',
                         u'Связи — фоном. Если к ним привязаны размеры, вид печатается с исходными связями.', 'hybrid')
    vector_mode = option(dlg.body, 'mode', u'Векторный  ·  максимум деталей, самая долгая печать',
                         u'Для мелких деталей и штриховок, которые важно видеть при увеличении.', 'vector')
    modes = (raster_mode, hybrid_mode, vector_mode)
    quality = StackPanel()
    quality.Margin = Thickness(0, 14, 0, 0)
    dlg.body.Children.Add(quality)
    label = TextBlock()
    label.Text = u'Качество векторной части'
    label.FontSize = 14
    label.FontWeight = FontWeights.SemiBold
    quality.Children.Add(label)
    fast = option(quality, 'dpi', u'Быстрая печать  ·  300 dpi', u'Для обычных планов и промежуточных выпусков.', 300)
    high = option(quality, 'dpi', u'Максимальная детализация  ·  600 dpi', u'Для мелких деталей и плотных штриховок. Печать дольше.', 600)
    fast.IsChecked = dpi == 300
    high.IsChecked = dpi == 600
    refresh = CheckBox()
    refresh.Content = u'Обновить снимки связей'
    refresh.Margin = Thickness(0, 13, 0, 0)
    dlg.body.Children.Add(refresh)
    help_text = dlg.add_text(u'Включите, если изменились связи или их видимость. С готовыми снимками печать быстрее.', size=12)
    help_text.Margin = Thickness(23, 3, 0, 0)
    mixed = Button()
    mixed.Margin = Thickness(0, 13, 0, 0)
    dlg.body.Children.Add(mixed)

    def update(sender=None, event=None):
        raster = bool(raster_mode.IsChecked)
        quality.Visibility = Visibility.Collapsed if raster else Visibility.Visible
        refresh.Visibility = help_text.Visibility = Visibility.Visible if hybrid_mode.IsChecked else Visibility.Collapsed
        mixed.Visibility = Visibility.Visible if not raster and len(sheets) > 1 else Visibility.Collapsed
        mixed.Content = u'Отдельные листы растром…   (%d из %d)' % (len(subset), len(sheets))
        dlg._s.Text = u'Выбрано листов — %d   ·   Растром целиком — %d' % (
            len(sheets), len(sheets) if raster else len(subset))

    def edit_subset(sender, event):
        selected = pick_raster(sheets, subset)
        if selected is not None:
            subset.clear()
            if len(selected) == len(sheets):
                raster_mode.IsChecked = True
            else:
                subset.update(selected)
            update()

    mixed.Click += edit_subset
    for radio in modes:
        radio.Checked += update
    raster_mode.IsChecked = True
    dlg.add_button(u'Отмена', False, cancel=True)
    dlg.add_button(u'Выгрузить', True, primary=True)
    forms.adaptive(dlg, 'pdf_export', size=False)
    dlg.ShowDialog()
    if not dlg.response:
        return None
    mode = next(r.Tag for r in modes if r.IsChecked)
    dpi = 600 if high.IsChecked else 300
    try:
        if mode != 'raster':
            xyz_settings.set('pdf_vector_dpi', dpi)
            if len(sheets) > 1:
                allm = xyz_settings.get('pdf_raster') or {}
                marked.difference_update(s.UniqueId for s in sheets)
                marked.update(s.UniqueId for s in sheets if iv(s.Id) in subset)
                allm[doc.Title] = sorted(marked)
                xyz_settings.set('pdf_raster', allm)
    except Exception:
        pass  # Не прерывать выпуск, если настройки недоступны.
    return mode, dpi, bool(mode == 'hybrid' and refresh.IsChecked), subset


def export_plan(sheets, mode, subset, protected_dimensions=None):
    ras = set(iv(s.Id) for s in sheets if mode == 'raster' or iv(s.Id) in subset)
    vector = [s for s in sheets if iv(s.Id) not in ras]
    pdf = direct_views(vector) if vector else {}
    direct = set(pdf)
    direct.update(iv(v) for s in sheets if iv(s.Id) in ras for v in s.GetAllPlacedViews())
    links, plan = [], []
    if mode == 'hybrid' and vector:
        links = list(DB.FilteredElementCollector(doc).OfClass(DB.RevitLinkInstance))
        candidates = [(s, v) for s in vector for v in xyz_snap.link_views(doc, s, links, direct)]
        # Сохранить исходный полутон связей, защитить общие шаблоны от prepare_views.
        for sheet, view in candidates:
            vid = iv(view.Id)
            direct.add(vid)
            reason = xyz_snap.dimension_guard(doc, view, links)
            if reason:
                if protected_dimensions is not None:
                    protected_dimensions[vid] = u'лист %s, вид «%s» — %s' % (sheet.SheetNumber, view.Name, reason)
            else:
                plan.append((sheet, view))
    return ras, vector, pdf, direct, links, plan



def export_options(dpi):
    o = DB.PDFExportOptions()
    o.Combine = True
    o.HideCropBoundaries = True
    o.HideReferencePlane = True
    o.HideScopeBoxes = True
    o.ZoomType = DB.ZoomType.Zoom
    o.ZoomPercentage = 100
    o.ColorDepth = DB.ColorDepthType.Color
    o.RasterQuality = DB.RasterQualityType.High
    o.ExportQuality = DB.PDFExportQualityType.DPI600 if dpi == 600 else DB.PDFExportQualityType.DPI300
    o.AlwaysUseRaster = False
    return o


def mmss(sec):
    sec = int(round(sec))
    m, s_ = divmod(sec, 60)
    return (u'%d мин %d с' % (m, s_)) if m else (u'%d с' % s_)


def run(exe, args, wait=True):
    psi = ProcessStartInfo(exe, args)
    psi.UseShellExecute = False
    psi.CreateNoWindow = True
    if wait:
        psi.RedirectStandardOutput = True
        psi.RedirectStandardError = False
    p = Process.Start(psi)
    if not wait:
        return p, None
    out = p.StandardOutput.ReadToEnd()
    p.WaitForExit()
    return p, out


def find_py():
    for c in (u'py', u'python'):
        try:
            p, out = run(c, u'-c "import pikepdf, importlib.util; print(2 if importlib.util.find_spec(\'PIL\') else 1)"')
            if p.ExitCode == 0 and out.strip() in ('1', '2'):
                return c, out.strip() == '2'
        except Exception:
            pass
    return None, False


def export_image_pdf(sheet, path, py, log):
    rect = sheet.Outline
    w = (rect.Max.U - rect.Min.U) * 12.0
    h = (rect.Max.V - rect.Min.V) * 12.0
    if min(w, h) <= 0 or max(w, h) * 200 > 15000 or w * h * 40000 > 80000000:
        raise ValueError(u'нестандартный размер листа')
    folder = os.path.join(os.path.dirname(path), os.path.basename(path) + u'_img')
    os.mkdir(folder)
    o = DB.ImageExportOptions()
    o.ExportRange = DB.ExportRange.SetOfViews
    o.SetViewsAndSheets(List[DB.ElementId]([sheet.Id]))
    o.FilePath = os.path.join(folder, u'page')
    o.HLRandWFViewsFileType = DB.ImageFileType.PNG
    o.ShadowViewsFileType = DB.ImageFileType.PNG
    o.ImageResolution = DB.ImageResolution.DPI_300
    o.ZoomType = DB.ZoomFitType.FitToPage
    o.FitDirection = DB.FitDirectionType.Horizontal
    o.PixelSize = int(round(w * 200))
    doc.ExportImage(o)
    pngs = [f for f in os.listdir(folder) if f.lower().endswith('.png')]
    if len(pngs) != 1:
        raise ValueError(u'нет изображения листа')
    png = os.path.join(folder, pngs[0])
    args = u'"%s" --raster "%s" "%s" %s %s' % (os.path.join(LIB, u'xyz_pdfslim.py'), png,
                                                path, str(w * 72), str(h * 72))
    proc, output = run(py, args)
    if proc.ExitCode or not os.path.isfile(path):
        raise ValueError(u'ошибка упаковки PNG в PDF')
    log(u'Лист целиком, 200 dpi, без JPEG и наложений')


# ---------------------------------------------------------------- главное
def main():
    sheets = pick_sheets()
    if not sheets:
        return
    if forms._test_log():
        mode = forms._test_answer('raster')
        if mode not in ('hybrid', 'vector', 'raster'):
            return
        choice = (mode, 300, False, set())
    else:
        choice = pick_export(sheets)
    if choice is None:
        return
    mode, dpi, fresh, subset = choice
    protected_dimensions = {}
    ras, vector, pdf, direct, links, plan = export_plan(sheets, mode, subset, protected_dimensions)
    heavy = set(iv(s.Id) for s, v in plan)
    flat = True
    slim = True
    one = True

    title = safe(doc.Title)
    stamp = datetime.datetime.now().strftime('%Y-%m-%d_%H%M%S')
    from System import Environment
    outdir = os.path.join(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), u'%s_PDF_%s' % (title, stamp))
    if os.path.exists(outdir):
        import tempfile
        outdir = tempfile.mkdtemp(prefix=os.path.basename(outdir) + u'_', dir=os.path.dirname(outdir))
    rawdir = os.path.join(outdir, u'_raw')
    os.makedirs(rawdir)
    py, fast = find_py()            # доводка нужна всегда: текст ведомостей (db 19.10)

    t0 = time.time(); raw = []; text = {}; rasters = []
    logp = os.path.join(outdir, u'%s_лог_Revit.txt' % title)     # рядом с PDF: _raw доводка удаляет (27.10.2026)

    def log(msg):
        try:
            with io.open(logp, 'a', encoding='utf-8') as f:
                f.write(u'%s  %s\n' % (datetime.datetime.now().strftime('%H:%M:%S'), msg))
        except Exception:
            pass

    def stop_asked():
        try:
            return any(f.upper().startswith(u'СТОП') or f.upper().startswith(u'STOP') for f in os.listdir(outdir))
        except Exception:
            return False
    nsnap = [0, 0]      # сделано, из кэша
    for vid, reason in sorted(protected_dimensions.items()):
        log(u'%s. Печать с исходными связями без снимка (вид %s).' % (reason, vid))
    fallback = set()    # листы, где снимок не вышел → растр
    nviews = nshade = 0
    err = None
    tg = DB.TransactionGroup(doc, u'XYZ: PDF экспорт (откат)')
    tg.Start()
    try:
        t = DB.Transaction(doc, u'Подготовка видов к векторному PDF')
        t.Start()
        try:
            for vid, count in pdf.items():
                if count:
                    log(u'вид %s: подложек PDF %d, штатная печать без снимка' % (vid, count))
            if vector:
                nviews, nshade = prepare_views(sheets, flat, direct)
            nguide = hide_guides(sheets)
            t.Commit()
            log(u'сетка листа скрыта на листах: %d' % nguide)
        except Exception as ex:
            # транзакцию закрыть ДО отката группы — иначе Revit падает
            if t.GetStatus() == DB.TransactionStatus.Started:
                t.RollBack()
            raise
        # подложки связей — снимком (до экспорта, в той же откатываемой группе)
        if heavy:
            log(u'снимки подложек: листов %d' % len(heavy))
            for sheet in vector:
                if iv(sheet.Id) not in heavy:
                    continue
                try:
                    pending = []
                    for owner, v in plan:
                        if iv(owner.Id) != iv(sheet.Id):
                            continue
                        if stop_asked():
                            raise Exception(u'остановлено файлом СТОП')
                        png, cached = xyz_snap.snapshot(doc, v, links, dpi=200, force=fresh, log=log)
                        if png is None:
                            raise ValueError(cached)
                        pending.append((v, png))
                        nsnap[1 if cached is True else 0] += 1
                    # Одна транзакция на лист. При неудаче на втором виде не оставить
                    # на первом подмену связей перед резервной печатью листа целиком.
                    t = DB.Transaction(doc, u'Подложки связей снимком')
                    t.Start()
                    try:
                        for v, png in pending:
                            xyz_snap.place(doc, v, png, links, log=log)
                        if t.Commit() != DB.TransactionStatus.Committed:
                            raise ValueError(u'не удалось разместить снимки')
                    except Exception:
                        if t.GetStatus() == DB.TransactionStatus.Started:
                            t.RollBack()
                        raise
                except Exception as ex:
                    if stop_asked() or doc.IsModifiable or type(ex).__name__ == 'OperationCanceledException':
                        raise
                    fallback.add(iv(sheet.Id))
                    log(u'лист %s: %s — резервная растровая печать' % (sheet.SheetNumber, ex))
            log(u'снимков: новых %d, из кэша %d, %.1f с' % (nsnap[0], nsnap[1], time.time() - t0))
        raster_ids = ras | fallback
        opts = export_options(dpi)
        ropts = export_options(300)
        ropts.AlwaysUseRaster = True
        ropts.RasterQuality = DB.RasterQualityType.Medium
        # Revit может объединять только листы с одинаковыми параметрами печати.
        jobs = [[s] for s in sheets]
        if py is None and (not raster_ids or len(raster_ids) == len(sheets)):
            jobs = [sheets]
        for i, batch in enumerate(jobs):
            s = batch[0]
            if stop_asked():
                raise Exception(u'остановлено файлом СТОП (готово листов: %d)' % i)
            name = u'%02d_%s' % (i + 1, safe(s.SheetNumber)) if len(batch) == 1 else title
            ts = time.time()
            is_raster = iv(s.Id) in raster_ids
            path = os.path.join(rawdir, name + u'.pdf')
            log(u'лист %s «%s»: %s' % (s.SheetNumber, s.Name, u'растр' if is_raster else (u'гибрид, %d dpi' if iv(s.Id) in heavy else u'вектор, %d dpi') % dpi))
            made = False
            if is_raster and fast:
                try:
                    export_image_pdf(s, path, py, log)
                    made = True
                except Exception as ex:
                    if type(ex).__name__ == 'OperationCanceledException':
                        raise
                    log(u'Снимок целого листа не получен (%s). Штатный растр Revit.' % ex)
            if not made:
                o = ropts if is_raster else opts
                o.FileName = name
                if not doc.Export(rawdir, List[DB.ElementId]([x.Id for x in batch]), o):
                    raise Exception(u'Revit не выгрузил лист %s' % s.SheetNumber)
            if not os.path.isfile(path) or not os.path.getsize(path):
                raise Exception(u'Нет PDF листа %s' % s.SheetNumber)
            log(u'лист %s готов, %.1f с, %.2f МБ' % (
                s.SheetNumber, time.time() - ts, os.path.getsize(path) / 1e6))
            raw.append(path)
            if py is None:
                continue
            if is_raster:
                rasters.append(path)
            else:
                text[path] = [int(iv(x.Id)) for x in DB.FilteredElementCollector(doc, s.Id)
                              .OfClass(DB.ScheduleSheetInstance)]
    except Exception as ex:
        err = ex
    finally:
        if tg.GetStatus() == DB.TransactionStatus.Started:
            tg.RollBack()
    if err is not None:
        forms.alert(u'Экспорт прерван, модель возвращена как была.\n\n%s' % err, title=TITLE)
        return
    t_exp = time.time() - t0

    if py is None:
        if len(raw) == 1:
            os.rename(raw[0], os.path.join(outdir, title + u'.pdf'))
            if not os.listdir(rawdir):
                os.rmdir(rawdir)
        folder = outdir if len(raw) == 1 else rawdir
        forms.alert(u'Готово листов: %d за %s. Файлов: %d. Без Python с pikepdf доводка недоступна.\n%s'
                    % (len(sheets), mmss(t_exp), len(raw), folder), title=TITLE)
        run(u'explorer.exe', u'"%s"' % outdir, wait=False)
        return
    job = {'raw': raw, 'out': os.path.join(outdir, title + u'.pdf'), 'slim': slim, 'combine': one,
           'raster': rasters, 'white': False,
           'text': dict((k, v) for k, v in text.items() if v), 'text_fx': 0.96,
           'tol_mm': 0.02, 'speck_mm': 0.05, 'title': TITLE, 'keep_raw': False, 't_export': t_exp}
    jp = os.path.join(outdir, u'_job.json')
    with io.open(jp, 'w', encoding='utf-8') as f:
        f.write(json.dumps(job, ensure_ascii=False))
    run(py, u'"%s" "%s"' % (os.path.join(LIB, u'xyz_pdfslim.py'), jp), wait=False)
    forms.alert(u'Revit закончил: %d листов за %s (растром: %d; видов подготовлено: %d, из них тонированных: %d).\n\n'
                u'Доводка PDF идёт в фоне — Revit свободен. Когда закончится, откроется папка:\n%s'
                % (len(sheets), mmss(t_exp), len(rasters), nviews, nshade, outdir), title=TITLE)


main()
