# -*- coding: utf-8 -*-
"""Починка живой ленты XYZ после Reload pyRevit.

Reload pyRevit не пересоздаёт элементы ленты, а переиспользует созданные
ранее: после переезда папок кнопок (Annotate.panel -> Annotate2.panel)
часть кнопок «Оформить» осталась привязана к чужим скриптам, а панели,
которых больше нет в бандле, остались на ленте.

Главная беда (db, 21.12.2026): панели остаются в модели Revit
(GetRibbonPanels их видит), но бывают отвязаны от вкладки — в самой ленте
(AdWindows) у вкладки XYZ панелей 0, и вкладка выглядит пустой. Виновник —
снятие панели с вкладки: Remove в AdWindows уносит с вкладки и остальные
панели. Поэтому здесь после каждой загрузки сессии:

  * наши панели возвращаются на вкладку (RibbonPanelCollection.Add);
  * кнопки наших панелей показываются, кнопки чужих (карантин) прячутся;
  * кнопки «Оформить» приводятся к бандлу (имя кнопки -> класс);
  * чужие панели снимаются с вкладки, но только ПОСЛЕ того, как наши
    панели вернулись, и наши возвращаются ещё раз после снятия.

Класс подставляется, только если он есть в загруженной сборке: если
инженер переименует папки кнопок, ничего не сломается.

Запуск (из startup.py):
    import xyz_ribbonfix
    xyz_ribbonfix.repair(__revit__)
"""

import io
import os
import time
import traceback

TAB_ID = u'XYZ'
LOG_PATH = os.path.join(os.environ.get('APPDATA', u'.'), u'pyRevit',
                        u'xyz_ribbonfix.log')
DIAG_PATH = os.path.join(os.environ.get('APPDATA', u'.'), u'pyRevit',
                         u'zb_ribbon.log')
# общая папка на обоих ПК: туда кладём снимок ленты, если она поломалась
CLOUD_DIR = u'D:\\Yandex.Disk\\REVIT\\Приложения и плагины\\pyRevit\\_status'
# карантин прошлой сборки — чужая панель: её кнопки прячем, панель снимаем
QUARANTINE = u'xyz_xyz_quarantine'

# Ожидаемая привязка кнопок панели «Оформить»: имя кнопки -> класс в сборке.
EXPECTED = {
    u'Align': u'xyz_xyz_annotate2_align',
    u'Stack': u'xyz_xyz_annotate2_columns_stack',
    u'Reverse': u'xyz_xyz_annotate2_columns_reverse',
    u'AlignV': u'xyz_xyz_annotate2_layout_alignv',
    u'AlignH': u'xyz_xyz_annotate2_layout_alignh',
    u'Measure': u'xyz_xyz_annotate2_layout_measure',
    u'Straight': u'xyz_xyz_annotate2_leaderform_straight',
    u'Spread': u'xyz_xyz_annotate2_leaderform_spread',
    u'Snap': u'xyz_xyz_annotate2_leaderform_snap',
    u'Axis': u'xyz_xyz_annotate2_leaders_axis',
    u'LeadLen': u'xyz_xyz_annotate2_leaders_leadlen',
    u'LeadAxis': u'xyz_xyz_annotate2_leadaxis',
    u'Reset': u'xyz_xyz_annotate2_marks_reset',
    u'Merge': u'xyz_xyz_annotate2_marks_merge',
    u'Declutter': u'xyz_xyz_annotate2_marks_declutter',
    u'NumClick': u'xyz_xyz_annotate2_numbers_numclick',
    u'NumClock': u'xyz_xyz_annotate2_numbers_numclock',
    u'Uchastki': u'xyz_xyz_annotate2_numbers_uchastki',
}

_state = {'last': None}


def _log(msg):
    try:
        with io.open(LOG_PATH, 'a', encoding='utf-8') as f:
            f.write(u'%s %s\n' % (time.strftime(u'%d.%m.%Y %H:%M:%S'), msg))
    except Exception:
        pass


def _append(path, text):
    try:
        with io.open(path, 'a', encoding='utf-8') as f:
            f.write(text)
    except Exception:
        pass


def _stamp(loc):
    """Время сборки (файла .dll) — чем свежее, тем новее сессия."""
    try:
        import os
        return os.path.getmtime(loc)
    except Exception:
        return 0


def _current_build(panels=None):
    """Путь и список классов сборки, на которую ссылаются живые кнопки.

    При Reload pyRevit компилирует новую сборку, а предыдущие остаются в папке
    сессии — в памяти их десятки, и во всех один и тот же набор классов.
    Поэтому выбираем не по числу классов, а по свежести: самая свежая .dll
    и есть сборка текущей сессии.
    """
    try:
        from System import AppDomain
    except Exception:
        return None, set()
    counts = {}
    if panels:
        for p in panels:
            try:
                items = list(p.GetItems())
            except Exception:
                continue
            for it in items:
                try:
                    cls = it.ClassName or u''
                    ap = it.AssemblyName
                except Exception:
                    continue
                if cls in EXPECTED.values() and ap:
                    counts[ap] = counts.get(ap, 0) + 1
    live = None
    live_n = 0
    for ap in counts:
        if counts[ap] > live_n:
            live_n = counts[ap]
            live = ap
    best_path = None
    best_names = set()
    best_hits = -1
    best_stamp = -1
    for a in AppDomain.CurrentDomain.GetAssemblies():
        try:
            if u'XYZ' not in a.GetName().Name:
                continue
        except Exception:
            continue
        try:
            names = set(t.Name for t in a.GetTypes())
        except Exception:
            continue
        hits = 0
        for c in EXPECTED.values():
            if c in names:
                hits += 1
        try:
            loc = a.Location
        except Exception:
            loc = None
        stamp = _stamp(loc)
        if hits > best_hits or (hits == best_hits and stamp > best_stamp):
            best_hits = hits
            best_names = names
            best_path = loc
            best_stamp = stamp
    if best_hits < 0:
        # ни одной подходящей сборки нет — ориентируемся на «живую»
        if live is None:
            return None, set()
        for a in AppDomain.CurrentDomain.GetAssemblies():
            try:
                if u'XYZ' not in a.GetName().Name:
                    continue
                names = set(t.Name for t in a.GetTypes())
            except Exception:
                continue
            if live in names:
                return live, names
        return live, set()
    return best_path, best_names


def _adw_panel(rp):
    """AdWindows-панель панели Revit (приватное поле m_RibbonPanel)."""
    try:
        from System.Reflection import BindingFlags
        fld = rp.GetType().GetField('m_RibbonPanel',
                                    BindingFlags.Instance | BindingFlags.NonPublic)
        if fld is not None:
            return fld.GetValue(rp)
    except Exception:
        pass
    return None


def _tab():
    """Живая вкладка ленты (AdWindows)."""
    try:
        import clr
        clr.AddReference('AdWindows')
        from Autodesk.Windows import ComponentManager
        ribbon = ComponentManager.Ribbon
        if ribbon is None:
            return None
        for tab in ribbon.Tabs:
            try:
                if tab.Id == TAB_ID:
                    return tab
            except Exception:
                continue
    except Exception:
        pass
    return None


def _classes(rp):
    """Классы кнопок панели (Revit API)."""
    out = []
    try:
        for it in rp.GetItems():
            cn = u''
            try:
                cn = it.ClassName or u''
            except Exception:
                pass
            out.append(cn)
    except Exception:
        pass
    return out


def _is_ours(rp):
    """Наша панель: есть кнопка из бандла (класс xyz_xyz_*, не карантин)."""
    classes = _classes(rp)
    for cn in classes:
        if cn.startswith(u'xyz_xyz_') and not cn.startswith(QUARANTINE):
            return True
    return False


def _is_foreign(rp):
    """Чужая панель прошлой сборки: все кнопки из карантина."""
    classes = _classes(rp)
    if not classes:
        return False
    for cn in classes:
        if not cn.startswith(QUARANTINE):
            return False
    return True


def _in_tab(tab, adw):
    """Есть ли эта панель на вкладке."""
    try:
        for pnl in list(tab.Panels):
            if pnl is adw or pnl == adw:
                return True
    except Exception:
        pass
    return False


def _attach_ours(rev_panels):
    """Вернуть наши панели на вкладку.

    Reload может оставить панели в модели Revit, но отвязать их от вкладки —
    тогда вкладка выглядит пустой. Возвращаем через Add: панель из модели
    Revit и панель AdWindows — один и тот же объект.
    """
    tab = _tab()
    if tab is None:
        return 0
    added = 0
    for rp in rev_panels:
        if not _is_ours(rp):
            continue
        adw = _adw_panel(rp)
        if adw is None:
            continue
        if _in_tab(tab, adw):
            continue
        try:
            tab.Panels.Add(adw)
            added += 1
            _log(u'panel attached: ' + rp.Name)
        except Exception:
            _log(u'attach panel: ' + traceback.format_exc())
    return added


def _visibility(rev_panels):
    """Показать кнопки наших панелей, спрятать кнопки чужих."""
    shown = 0
    hidden = 0
    for rp in rev_panels:
        adw = _adw_panel(rp)
        if adw is None:
            continue
        ours = _is_ours(rp)
        try:
            for it in adw.Source.Items:
                try:
                    if ours and not it.IsVisible:
                        it.IsVisible = True
                        shown += 1
                    elif not ours and it.IsVisible:
                        it.IsVisible = False
                        hidden += 1
                except Exception:
                    pass
        except Exception:
            pass
    return shown, hidden


def _detach_foreign(rev_panels):
    """Снять с вкладки чужие панели (карантин прошлой сборки).

    ВНИМАНИЕ: Remove в AdWindows иногда уносит с вкладки остальные панели
    (21.12.2026 — вкладка XYZ осталась пустой). Поэтому наши панели
    возвращаются на вкладку ДО снятия чужих и ещё раз ПОСЛЕ.
    """
    tab = _tab()
    if tab is None:
        return 0
    removed = 0
    for rp in rev_panels:
        if _is_ours(rp) or not _is_foreign(rp):
            continue
        adw = _adw_panel(rp)
        if adw is None:
            continue
        try:
            for pnl in list(tab.Panels):
                if pnl is adw or pnl == adw:
                    tab.Panels.Remove(pnl)
                    removed += 1
                    _log(u'foreign panel removed: ' + rp.Name)
                    break
        except Exception:
            _log(u'remove panel: ' + traceback.format_exc())
    return removed


def _panel_rows(p):
    """Строки состояния панели: имя кнопки, класс, сборка, видимость."""
    rows = []
    try:
        title = p.Title or u''
    except Exception:
        title = u''
    try:
        pid = p.Id or u''
    except Exception:
        pid = u''
    try:
        for it in p.Source.Items:
            cn = an = vis = u''
            try:
                cn = it.ClassName or u''
            except Exception:
                pass
            try:
                an = it.AssemblyName or u''
            except Exception:
                pass
            try:
                vis = str(it.IsVisible)
            except Exception:
                vis = u'?'
            nm = u''
            try:
                nm = it.Name or u''
            except Exception:
                pass
            rows.append((nm, cn, an, vis))
    except Exception:
        pass
    return title, pid, rows


def dump(reason=u'', revit_panels=None):
    """Снимок состояния ленты: журнал на ПК + (при поломке) общий облачный.

    Пишем только когда состояние изменилось: repair() дёргается таймером
    каждые 3 с, иначе журнал забьётся одинаковыми снимками.
    """
    lines = []
    broken = False
    visible_panels = 0
    minimized = False
    try:
        import clr
        clr.AddReference('AdWindows')
        from Autodesk.Windows import ComponentManager
        ribbon = ComponentManager.Ribbon
        if ribbon is None:
            lines.append(u'ribbon: НЕТ')
            broken = True
        else:
            try:
                minimized = bool(ribbon.Minimized)
                lines.append(u'лента свёрнута: %s' % str(minimized))
            except Exception:
                pass
            for tab in ribbon.Tabs:
                try:
                    panels = list(tab.Panels)
                except Exception:
                    panels = []
                ours = (tab.Id == TAB_ID)
                lines.append(u'ВКЛАДКА [%s] %r панелей=%d%s' % (
                    tab.Id, tab.Title, len(panels),
                    u'  <== наша' if ours else u''))
                if not ours:
                    continue
                for p in panels:
                    title, pid, rows = _panel_rows(p)
                    vis_rows = [r for r in rows if r[3] == 'True']
                    if vis_rows:
                        visible_panels += 1
                    lines.append(u'  ПАНЕЛЬ %r id=%r кнопок=%d видимых=%d' % (
                        title, pid, len(rows), len(vis_rows)))
                    for (nm, cn, an, vis) in rows:
                        lines.append(u'     - %s | %s | %s | видима=%s' % (
                            nm, cn, an, vis))
            # свёрнутая лента — не поломка: вкладка может быть не видна, но она жива
            if visible_panels == 0 and not minimized:
                broken = True
    except Exception:
        lines.append(u'snapshot error: ' + traceback.format_exc())

    # классы кнопок со стороны Revit API (у AdWindows их нет)
    if revit_panels:
        for p in revit_panels:
            try:
                lines.append(u'  REVIT ПАНЕЛЬ %r' % p.Name)
                for it in p.GetItems():
                    cn = an = u''
                    try:
                        cn = it.ClassName or u''
                    except Exception:
                        pass
                    try:
                        an = it.AssemblyName or u''
                    except Exception:
                        pass
                    lines.append(u'     - %s | %s | %s' % (it.Name, cn, an))
            except Exception:
                continue

    body = u'\n'.join(lines) + u'\n'
    if body == _state['last']:
        return body, broken, visible_panels, minimized
    _state['last'] = body
    text = u'=== %s | ПК %s | %s\n%s' % (
        time.strftime(u'%d.%m.%Y %H:%M:%S'),
        os.environ.get('COMPUTERNAME', u'?'), reason or u'', body)
    _append(DIAG_PATH, text)
    if broken:
        _cloud_dump(text, reason)
    return text, broken, visible_panels, minimized


def _cloud_dump(text, reason):
    """Снимок поломанной ленты — в общую облачную папку (видно с другого ПК)."""
    try:
        if not os.path.isdir(CLOUD_DIR):
            return
        pc = os.environ.get('COMPUTERNAME', u'?')
        name = u'ribbon_%s_%s.txt' % (pc, time.strftime(u'%Y-%m-%d_%H-%M-%S'))
        with io.open(os.path.join(CLOUD_DIR, name), 'w', encoding='utf-8') as f:
            f.write(u'причина: %s\n' % (reason or u''))
            f.write(text)
        _log(u'снимок ленты в облаке: ' + name)
    except Exception:
        pass


def repair(uiapp):
    """Привести ленту в порядок. Возвращает список сделанного."""
    done = []
    try:
        panels = uiapp.GetRibbonPanels(TAB_ID)
    except Exception:
        _log(u'repair: нет вкладки ' + TAB_ID)
        return done
    asm_path, asm_names = _current_build(panels)
    if not asm_names:
        _log(u'repair: не найдена сборка XYZ со свежими классами')

    # 1) привязка кнопок «Оформить» — по имени кнопки
    if asm_names:
        for p in panels:
            try:
                items = list(p.GetItems())
            except Exception:
                continue
            for it in items:
                try:
                    name = it.Name
                    cur_cls = it.ClassName or u''
                except Exception:
                    continue
                if name not in EXPECTED:
                    continue
                want = EXPECTED[name]
                if want not in asm_names:
                    continue
                try:
                    cur_asm = it.AssemblyName
                except Exception:
                    cur_asm = None
                if cur_cls == want and cur_asm == asm_path:
                    continue
                try:
                    it.AssemblyName = asm_path
                    it.ClassName = want
                    done.append(u'%s -> %s' % (name, want))
                    _log(u'repoint %s: %s -> %s' % (name, cur_cls, want))
                except Exception:
                    _log(u'repoint %s: ' % name + traceback.format_exc())

    # 2) наши панели — на вкладку и с видимыми кнопками
    try:
        added = _attach_ours(panels)
        if added:
            done.append(u'панелей возвращено на вкладку: %d' % added)
        shown, hidden = _visibility(panels)
        if shown:
            done.append(u'показано кнопок: %d' % shown)
        if hidden:
            done.append(u'спрятано чужих кнопок: %d' % hidden)
    except Exception:
        _log(u'attach/visibility: ' + traceback.format_exc())

    # 3) чужие панели (карантин прошлой сборки) — прочь
    try:
        removed = _detach_foreign(panels)
        if removed:
            done.append(u'снято чужих панелей: %d' % removed)
            # снятие иногда уносит вкладку целиком — возвращаем наши панели
            _attach_ours(panels)
    except Exception:
        _log(u'detach: ' + traceback.format_exc())

    # 4) снимок состояния ленты
    try:
        text, broken, visible, minimized = dump(u'repair', panels)
        if broken and visible == 0 and not minimized:
            _log(u'вкладка всё ещё пуста — ждём следующую проверку')
    except Exception:
        _log(u'dump: ' + traceback.format_exc())
    return done
