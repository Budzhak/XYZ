# -*- coding: utf-8 -*-
"""Панель «XYZ» на контекстной вкладке «Изменить | …».

Revit показывает вкладку «Изменить | <категория>» (Id «Modify»), когда что-то выделено.
Через AdWindows добавляем туда свою панель с копиями наших кнопок. Кнопка запускает
команду pyRevit так же, как с ленты: UIApplication.PostCommand(<Id кнопки>).
Обработчик — свой ICommand (у копий родной обработчик Revit делает кнопки серыми): при нажатии
находит такую же «живую» кнопку на вкладке XYZ и вызывает её родной обработчик — как щелчок мышью.
PostCommand — только запасной путь (после Reload pyRevit для части кнопок молча не срабатывал).
Ставится из startup.py (ensure — раз в 3 с проверяет, что панель на месте).

    import xyz_ctxpanel
    xyz_ctxpanel.install(uiapp)          # из startup.py
"""
import clr
clr.AddReference('AdWindows')
clr.AddReference('PresentationCore')
from System.Windows.Input import ICommand
import Autodesk.Windows as aw
from Autodesk.Revit.UI import RevitCommandId
from Autodesk.Revit import DB

PANEL_ID = u'XYZ_ctx'
TAB_ID = u'Modify'
XYZ_TAB = u'XYZ'
# какие кнопки (окончание Id «...%<папка кнопки>»), по порядку
# «По красоте» завершает ряд больших кнопок перед мини-иконками выносок.
BUTTONS = (u'Analis', u'LinkOpacity', u'WhoFilter', u'TypeFilter', u'MEPAlign', u'Cut3D', u'Align')
# кнопки только для 3D-вида (db 06.11.2026: «Подрезать 3D» на планах не нужна)
VIEW3D_ONLY = (u'Cut3D',)
VA_KEY = u'XYZ_ctx_viewactivated'
SELECTION_KEY = u'XYZ_ctx_selectionchanged'
# панель «Оформить» (19.12.2026): малые кнопки без подписи, стопками по 3 —
# тот же состав, что и в панели «Оформить» на вкладке XYZ.
COMPACT = ((u'Reset', u'Merge', u'Declutter'),        # марки
           (u'AlignV', u'AlignH', u'Measure'),        # раскладка
           (u'Stack', u'Reverse', u'LeadAxis'),      # колонка
           (u'Axis', u'LeadLen', u'Snap'),        # выноски
           (u'Straight', u'Spread', u'Untagged'),         # форма выноски
           (u'NumClick', u'NumClock', u'Uchastki'))    # нумерация
COMPACT_PANEL = (u'Оформить', u'Annotate', u'Annotate2')   # название панели (ru / en)


def _walk(items):
    """Все кнопки, в т.ч. внутри стопок (RibbonRowPanel) и выпадающих."""
    for it in items:
        yield it
        sub = getattr(it, 'Items', None)
        if sub is not None:
            try:
                for x in _walk(sub):
                    yield x
            except Exception:
                pass


def _walk_stacked(items, in_stack=False):
    """Кнопки панели с признаком «в стопке» (внутри RibbonRowPanel)."""
    for it in items:
        sub = getattr(it, 'Items', None)
        stacked = in_stack or isinstance(it, aw.RibbonRowPanel)
        yield it, stacked
        if sub is not None:
            try:
                for x in _walk_stacked(sub, stacked):
                    yield x
            except Exception:
                pass


def _pack_runs(items):
    """При Reload pyRevit добавляет одиночную новую кнопку вне старых стопок."""
    loose = next((it for it in items if isinstance(it, aw.RibbonButton)
                  and (it.Id or u'').endswith(u'%Untagged')), None)
    if loose is None:
        return
    rows = [it.Items for it in items if isinstance(it, aw.RibbonRowPanel)]
    layout = tuple(tuple((it.Id or u'').split(u'%')[-1] for it in row
                         if isinstance(it, aw.RibbonButton)) for row in rows)
    # Меняем только прежнюю раскладку 2+3+3. Сохраняем родные команды Revit.
    if layout[2:5] != ((u'Stack', u'Reverse'), (u'Axis', u'LeadLen', u'LeadAxis'),
                       (u'Straight', u'Spread', u'Snap')):
        return
    a, b, c = rows[2:5]
    if (a.Count, b.Count, c.Count) != (3, 5, 5):
        return
    loose.Size = aw.RibbonItemSize.Standard
    loose.Orientation = a[0].Orientation
    a.Add(aw.RibbonRowBreak())
    for dest, src, button in ((a, b, b[4]), (b, c, c[4]), (c, items, loose)):
        src.Remove(button)
        dest.Add(button)


def compact(uiapp=None):
    """Убрать подписи у кнопок в стопках панели «Оформить» — только значки.

    Крупная кнопка «По красоте» (в корне панели, не в стопке) подпись сохраняет.
    """
    xyz_tab = _tab(title=XYZ_TAB)
    if xyz_tab is None:
        return 0
    n = 0
    for p in _live_panels(xyz_tab):
        if p.Source is None or p.Source.Title not in COMPACT_PANEL:
            continue
        try:
            _pack_runs(p.Source.Items)
        except Exception as ex:
            _log(u'pack runs: %s' % ex)
        for it, stacked in _walk_stacked(p.Source.Items):
            if stacked and isinstance(it, aw.RibbonButton) and it.ShowText:
                it.ShowText = False
                n += 1
    return n

_keep = []      # держим ссылки, чтобы сборщик мусора не удалил обработчики


def _log(msg):
    try:
        import io, os, tempfile
        with io.open(os.path.join(tempfile.gettempdir(), u'xyz_ctxpanel_log.txt'), 'a', encoding='utf-8') as f:
            f.write(u'%s\n' % msg)
    except Exception:
        pass
    # и в общую облачную папку: состояние ПК Глаголево видно отсюда
    try:
        import io, os, time
        cloud = u'D:\\Yandex.Disk\\REVIT\\Приложения и плагины\\pyRevit\\_status'
        if os.path.isdir(cloud):
            pc = os.environ.get('COMPUTERNAME', '?')
            with io.open(os.path.join(cloud, 'xyz_ctxpanel.log'), 'a', encoding='utf-8') as f:
                f.write(u'%s [%s] %s\n' % (time.strftime(u'%d.%m.%Y %H:%M:%S'), pc, msg))
    except Exception:
        pass


def _err(ex):
    """Текст ошибки вместе с внутренним исключением.

    .NET прячет причину в InnerException: без него в журнале остаётся только
    «Exception has been thrown by the target of an invocation» (21.12.2026).
    """
    try:
        inner = getattr(ex, 'InnerException', None)
        if inner is not None:
            return u'%s | %s' % (ex, inner)
    except Exception:
        pass
    return u'%s' % ex


class _Post(ICommand):
    """Запуск команды по её Id (Id кнопки pyRevit)."""
    def __init__(self, uiapp):
        self.uiapp = uiapp

    def add_CanExecuteChanged(self, handler):
        pass

    def remove_CanExecuteChanged(self, handler):
        pass

    def CanExecute(self, parameter):
        return True

    def Execute(self, parameter):
        # AdWindows передаёт сюда саму кнопку (RibbonButton), Id команды — в её CommandParameter
        try:
            cmd_id = getattr(parameter, 'CommandParameter', None) or parameter
            # 1) как обычное нажатие: живая кнопка на вкладке XYZ и её родной обработчик Revit
            #    (PostCommand после Reload pyRevit для части кнопок молча не срабатывал)
            orig = _find_live(u'%s' % cmd_id)
            if orig is not None and orig.CommandHandler is not None:
                h = orig.CommandHandler
                if h.CanExecute(orig):
                    h.Execute(orig)
                    return
            cid = RevitCommandId.LookupCommandId(u'%s' % cmd_id)
            if cid is None:
                _log(u'нет команды %s' % cmd_id)
                return
            if hasattr(self.uiapp, 'PostCommand'):
                self.uiapp.PostCommand(cid)
        except Exception as ex:
            _log(u'ошибка: %s' % ex)


def _find_live(cmd_id):
    xyz_tab = _tab(title=XYZ_TAB)
    if xyz_tab is None:
        return None
    for p in _live_panels(xyz_tab):
        for it in _walk(p.Source.Items):
            if it.Id == cmd_id:
                return it
    return None


def _live_panels(tab):
    """Панели вкладки, из которых копируем кнопки.

    После Reload pyRevit старые панели (до переименования) остаются в ленте
    скрытыми — их кнопки не берём. Если видимых нет (лента ещё не собралась) —
    берём все: копии всё равно нужно создать, а ссылки на кнопки обновляются
    по Id.
    """
    all_p = [p for p in tab.Panels if p.Source is not None]
    vis = [p for p in all_p if p.IsVisible]
    return vis if vis else all_p


def _panel_priority(p):
    """Панель из текущего бандла (Annotate2) — первая: её кнопки актуальны."""
    try:
        return 0 if p.Source.Title in COMPACT_PANEL else 1
    except Exception:
        return 1


def _tab(tid=None, title=None):
    for t in aw.ComponentManager.Ribbon.Tabs:
        if (tid and t.Id == tid) or (title and t.Title == title):
            return t
    return None


def _is3d_view(view):
    try:
        from Autodesk.Revit.DB import View3D
        return isinstance(view, View3D)
    except Exception:
        return True


def _set_3d_visible(is3d):
    mod = _tab(TAB_ID)
    if mod is None:
        return
    ids = set(u'XYZ_ctx_' + b for b in VIEW3D_ONLY)
    for p in mod.Panels:
        if p.Source is None or p.Source.Id != PANEL_ID:
            continue
        for it in _walk(p.Source.Items):
            if getattr(it, 'Id', None) in ids:
                it.IsVisible = bool(is3d)


def _has_link(doc, ids):
    if doc is None or not ids.Count:
        return False
    if ids.Count == 1:
        return isinstance(doc.GetElement(next(iter(ids))), DB.RevitLinkInstance)
    # При рамочном выделении фильтруем только выбранные ID на стороне Revit.
    collector = DB.FilteredElementCollector(doc, ids)
    try:
        return collector.OfClass(DB.RevitLinkInstance).FirstElementId() != DB.ElementId.InvalidElementId
    finally:
        collector.Dispose()


def _selected_link(uiapp):
    try:
        uidoc = uiapp.ActiveUIDocument
        return uidoc is not None and _has_link(uidoc.Document, uidoc.Selection.GetElementIds())
    except Exception:
        # При закрытии документа панель должна собраться и без выделения.
        return False


def _show_link(visible):
    mod = _tab(TAB_ID)
    if mod is None:
        return
    for panel in mod.Panels:
        src = panel.Source
        if src is None or src.Id != PANEL_ID:
            continue
        for item in src.Items:
            if getattr(item, 'Id', None) == u'XYZ_ctx_LinkOpacity':
                if item.IsVisible != visible:
                    item.IsVisible = visible
                return


def _on_selection(sender, e):
    try:
        _show_link(_has_link(e.GetDocument(), e.GetSelectedElements()))
    except Exception as ex:
        _log(u'selection: %s' % _err(ex))


def hook_selection(uiapp):
    # Подписываемся из startup, даже если Revit ещё не создал вкладку Modify.
    from System import AppDomain, EventHandler
    from Autodesk.Revit.UI.Events import SelectionChangedEventArgs
    domain = AppDomain.CurrentDomain
    old = domain.GetData(SELECTION_KEY)
    if old is not None:
        uiapp.SelectionChanged -= old
        domain.SetData(SELECTION_KEY, None)
    handler = EventHandler[SelectionChangedEventArgs](_on_selection)
    uiapp.SelectionChanged += handler
    domain.SetData(SELECTION_KEY, handler)


def _on_view(sender, e):
    try:
        _set_3d_visible(_is3d_view(e.CurrentActiveView))
        _show_link(_selected_link(sender))
    except Exception as ex:
        _log(u'view: %s' % ex)


def _delegate():
    """Обработчик как .NET-делегат — снимать его потом можно тем же объектом.

    Раньше в AppDomain клалась функция Python: при снятии .NET не узнавал
    обработчик («Exception has been thrown by the target of an invocation»),
    и на каждом Reload их копилось всё больше.
    """
    try:
        from System import EventHandler
        from Autodesk.Revit.UI.Events import ViewActivatedEventArgs
        return EventHandler[ViewActivatedEventArgs](_on_view)
    except Exception as ex:
        _log(u'hook_view: делегат не собрать: %s' % _err(ex))
        return None


def hook_view(uiapp):
    """Показывать кнопки VIEW3D_ONLY только на 3D-виде: событие ViewActivated.

    Один обработчик на сессию: старый снимаем ТЕМ ЖЕ делегатом, которым ставили.
    Каждый шаг — в своём try/except: падение снятия не должно мешать поставить
    новый обработчик (21.12.2026, ПК Глаголево).
    """
    from System import AppDomain
    try:
        old = AppDomain.CurrentDomain.GetData(VA_KEY)
        if old is not None:
            try:
                uiapp.ViewActivated -= old
            except Exception:
                # после пересборки сессии старый UIApplication мёртв — снять
                # обработчик с него нельзя, это не ошибка (21.12.2026)
                pass
        d = _delegate()
        if d is None:
            return
        try:
            uiapp.ViewActivated += d
        except Exception as ex:
            _log(u'hook_view: событие смены вида не подключилось (%s) — '
                 u'видимость 3D-кнопок по таймеру' % _err(ex))
            return
        AppDomain.CurrentDomain.SetData(VA_KEY, d)
        _keep.append(d)
        _log(u'hook_view: обработчик события установлен')
    except Exception as ex:
        _log(u'hook_view: %s' % _err(ex))


def ensure(uiapp):
    """Поставить панель, если её нет (вызывать по таймеру: вкладка XYZ появляется не сразу)."""
    mod = _tab(TAB_ID)
    if mod is None or _tab(title=XYZ_TAB) is None:
        return False
    try:
        compact()
    except Exception as ex:
        _log(u'compact: %s' % ex)
    for p in mod.Panels:
        if p.Source is not None and p.Source.Id == PANEL_ID:
            # панель поставлена раньше, чем появились кнопки «Оформить», — переставить
            have = set(getattr(it, 'Id', None) for it in _walk(p.Source.Items))
            want = set(u'XYZ_ctx_' + b for b in BUTTONS)
            want |= set(u'XYZ_ctx_' + b for g in COMPACT for b in g)
            if not want.issubset(have):
                return install(uiapp) > 0
            _sync(p.Source)
            _vis3d(uiapp)
            _show_link(_selected_link(uiapp))
            return True
    return install(uiapp) > 0


def _vis3d(uiapp):
    """Видимость кнопок «только для 3D» — по событию И по таймеру.

    Запасной путь: если обработчик ViewActivated не встал, «Подрезать 3D»
    всё равно не должна светиться на планах (21.12.2026, ПК Глаголево).
    """
    try:
        _set_3d_visible(_is3d_view(uiapp.ActiveUIDocument.ActiveView))
    except Exception as ex:
        _log(u'vis3d: %s' % _err(ex))


def _sync(src):
    """Подписи и подсказки копий — как у живых кнопок (после Reload заголовок мог смениться)."""
    try:
        for it in _walk(src.Items):
            cp = getattr(it, 'CommandParameter', None)
            if not cp:
                continue
            o = _find_live(u'%s' % cp)
            if o is not None and o.Text != it.Text:
                it.Text = o.Text
                it.ToolTip = o.ToolTip if o.ToolTip is not None else o.Text
                it.Image = o.Image
                it.LargeImage = o.LargeImage
    except Exception as ex:
        _log(u'sync: %s' % ex)


def _has_live(name):
    xyz_tab = _tab(title=XYZ_TAB)
    if xyz_tab is None:
        return False
    for p in _live_panels(xyz_tab):
        for it in _walk(p.Source.Items):
            if (getattr(it, 'Id', None) or u'').endswith(u'%' + name):
                return True
    return False


def remove():
    mod = _tab(TAB_ID)
    if mod is None:
        return 0
    old = [p for p in mod.Panels if p.Source is not None and p.Source.Id == PANEL_ID]
    for p in old:
        mod.Panels.Remove(p)
    return len(old)


def install(uiapp, buttons=BUTTONS):
    """Поставить (или переставить) панель. Возвращает число кнопок."""
    mod = _tab(TAB_ID)
    xyz_tab = _tab(title=XYZ_TAB)
    if mod is None or xyz_tab is None:
        return 0
    compact()
    remove()
    found = {}
    names = list(buttons) + [b for g in COMPACT for b in g]
    panels = sorted(_live_panels(xyz_tab), key=_panel_priority)
    for p in panels:
        for it in _walk(p.Source.Items):
            iid = getattr(it, 'Id', None) or u''
            for b in names:
                # первая подходящая панель выигрывает: текущая — важнее старой
                if iid.endswith(u'%' + b) and b not in found:
                    if b == u'Untagged' and p.Source.Title not in COMPACT_PANEL:
                        continue
                    found[b] = it
    if not found:
        _log(u'кнопки XYZ на вкладке не найдены (панелей %d)' % len(panels))
    cmd = _Post(uiapp)
    _keep.append(cmd)
    src = aw.RibbonPanelSource()
    src.Title = XYZ_TAB
    src.Id = PANEL_ID
    n = 0
    for b in buttons:
        o = found.get(b)
        if o is None:
            continue
        nb = aw.RibbonButton()
        nb.Id = u'XYZ_ctx_' + b
        nb.Text = o.Text
        nb.Image = o.Image
        nb.LargeImage = o.LargeImage
        nb.ToolTip = o.ToolTip
        nb.Size = o.Size
        nb.Orientation = o.Orientation
        nb.ShowText = True
        nb.ShowImage = True
        nb.CommandHandler = cmd
        nb.CommandParameter = o.Id
        nb.IsEnabled = True
        if b == u'LinkOpacity':
            nb.IsVisible = _selected_link(uiapp)
        if b in VIEW3D_ONLY:
            try:
                nb.IsVisible = _is3d_view(uiapp.ActiveUIDocument.ActiveView)
            except Exception:
                pass
        src.Items.Add(nb)
        n += 1
    # стопки малых кнопок «Оформить» — только значки
    for grp in COMPACT:
        rp = aw.RibbonRowPanel()
        k = 0
        for b in grp:
            o = found.get(b)
            if o is None:
                continue
            if k:
                rp.Items.Add(aw.RibbonRowBreak())
            nb = aw.RibbonButton()
            nb.Id = u'XYZ_ctx_' + b
            nb.Text = o.Text
            nb.Image = o.Image
            nb.LargeImage = o.LargeImage
            nb.ToolTip = o.ToolTip if o.ToolTip is not None else o.Text
            nb.Size = aw.RibbonItemSize.Standard
            nb.ShowText = False
            nb.ShowImage = True
            nb.CommandHandler = cmd
            nb.CommandParameter = o.Id
            nb.IsEnabled = True
            rp.Items.Add(nb)
            k += 1
            n += 1
        if k:
            src.Items.Add(rp)
    pan = aw.RibbonPanel()
    pan.Source = src
    mod.Panels.Add(pan)
    _keep.append(pan)
    if not _hooked:
        hook_view(uiapp)
        _hooked.append(1)
    return n


_hooked = []
