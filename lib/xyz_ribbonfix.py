# -*- coding: utf-8 -*-
"""Починка живой ленты XYZ после Reload pyRevit.

Reload pyRevit не пересоздаёт элементы ленты, а переиспользует созданные
ранее: после переезда папок кнопок (Annotate.panel -> Annotate2.panel)
часть кнопок «Оформить» осталась привязана к чужим скриптам, а панели,
которых больше нет в бандле, остались на ленте — их кнопки ссылаются на
удалённые папки («Can not find target file»).

Здесь после каждой загрузки сессии:
  * кнопки «Оформить» приводятся к бандлу (имя кнопки -> класс в сборке);
  * панели, целиком привязанные к прошлой сборке, убираются с ленты;
  * состояние ленты пишется в журнал, а при поломке — ещё и в общую облачную
    папку, чтобы состояние ПК Глаголево было видно без переписки.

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
    u'Snap': u'xyz_xyz_annotate2_leaders_snap',
    u'Untagged': u'xyz_xyz_annotate2_leaderform_untagged',
    u'Axis': u'xyz_xyz_annotate2_leaders_axis',
    u'LeadLen': u'xyz_xyz_annotate2_leaders_leadlen',
    u'LeadAxis': u'xyz_xyz_annotate2_columns_leadaxis',
    u'Reset': u'xyz_xyz_annotate2_marks_reset',
    u'Merge': u'xyz_xyz_annotate2_marks_merge',
    u'Declutter': u'xyz_xyz_annotate2_marks_declutter',
    u'NumClick': u'xyz_xyz_annotate2_numbers_numclick',
    u'NumClock': u'xyz_xyz_annotate2_numbers_numclock',
    u'Uchastki': u'xyz_xyz_annotate2_numbers_uchastki',
}

# панели, которые должны быть на вкладке «XYZ» (по бандлу)
EXPECTED_PANELS = (u'Inspect', u'Model', u'Explode', u'Annotate2',
                   u'Publish', u'Exchange')

_state = {'last': None, 'tried_reload': False}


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
    и есть сборка текущей сессии. Иначе кнопки перепривязывались бы к старой
    сборке (а в худшем случае панель «Оформить» считалась бы устаревшей,
    пряталась — и вкладка становилась пустой).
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


def _live_tab():
    """Живая вкладка ленты (AdWindows) и её панели."""
    try:
        import clr
        clr.AddReference('AdWindows')
        from Autodesk.Windows import ComponentManager
        ribbon = ComponentManager.Ribbon
        if ribbon is None:
            return None, []
        for tab in ribbon.Tabs:
            try:
                if tab.Id == TAB_ID:
                    return tab, list(tab.Panels)
            except Exception:
                continue
    except Exception:
        pass
    return None, []


def _drop_panel(rp):
    """Убрать панель с ленты (AdWindows): сначала снять, потом спрятать кнопки.

    У AdWindows Id панелей бывают пустыми, поэтому панель ищется по самому
    объекту (приватное поле m_RibbonPanel), а не по Id: сравнение по
    Id+Title сносило бы первую же панель с пустым Id.
    """
    try:
        import clr
        clr.AddReference('AdWindows')
        from Autodesk.Windows import ComponentManager
        adw = _adw_panel(rp)
        if adw is None:
            return False
        removed = False
        try:
            ribbon = ComponentManager.Ribbon
            for tab in ribbon.Tabs:
                if tab.Id != TAB_ID:
                    continue
                for pnl in list(tab.Panels):
                    # только тот самый объект
                    if pnl is adw or pnl == adw:
                        tab.Panels.Remove(pnl)
                        removed = True
                        _log(u'panel removed: ' + str(adw.Id))
                        break
                if removed:
                    break
        except Exception:
            _log(u'remove panel: ' + traceback.format_exc())
        if removed:
            return True
        # снять не удалось — прячем кнопки, чтобы панель не занимала место
        hidden = 0
        try:
            for it in adw.Source.Items:
                try:
                    if it.IsVisible:
                        it.IsVisible = False
                        hidden += 1
                except Exception:
                    pass
        except Exception:
            _log(u'hide items: ' + traceback.format_exc())
        if hidden:
            _log(u'panel hidden: %s, кнопок %d' % (str(adw.Id), hidden))
        return hidden > 0
    except Exception:
        _log(u'drop panel: ' + traceback.format_exc())
        return False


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


def _unhide_live(rev_panels, asm_names):
    """Показать кнопки, привязанные к текущей сборке, но скрытые на ленте.

    Панель может остаться в модели ленты со скрытыми кнопками — тогда вкладка
    выглядит пустой, хотя API её видит. Показываем только те кнопки, чей класс
    есть в текущей сборке: устаревшие (старая «Отстойник» и т. п.) останутся
    скрытыми.

    Кнопки сопоставляются по объекту панели (adw.Source — это тот же
    Revit-экземпляр панели), а не по имени: у кнопок на разных панелях имена
    могут совпадать, и иначе старая панель получила бы чужие кнопки.
    """
    shown = 0
    try:
        import clr
        clr.AddReference('AdWindows')
        from Autodesk.Windows import ComponentManager
        ribbon = ComponentManager.Ribbon
        if ribbon is None:
            return 0
        # живая панель -> имена её живых кнопок
        live_by_panel = {}
        for p in rev_panels:
            names = set()
            try:
                for it in p.GetItems():
                    cn = getattr(it, 'ClassName', None) or u''
                    if cn and cn in asm_names:
                        names.add(it.Name)
            except Exception:
                continue
            if names:
                live_by_panel[id(p)] = names
        if not live_by_panel:
            return 0
        for tab in ribbon.Tabs:
            if tab.Id != TAB_ID:
                continue
            for adw in tab.Panels:
                try:
                    src = adw.Source
                    names = live_by_panel.get(id(src))
                    if not names:
                        continue
                    for it in adw.Source.Items:
                        nm = getattr(it, 'Name', None)
                        if nm not in names:
                            continue
                        if not it.IsVisible:
                            it.IsVisible = True
                            shown += 1
                            _log(u'unhide ' + nm)
                except Exception:
                    continue
    except Exception:
        _log(u'unhide: ' + traceback.format_exc())
    return shown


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


def _install_palette(uiapp):
    """Подписка на тему после загрузки pyRevit. Один обработчик на сессию."""
    if _state.get('palette'):
        return
    # Одно повторение на следующем тике, если при запуске сборки ещё не готовы.
    if _state.get('palette_attempts', 0) >= 2:
        return
    _state['palette_attempts'] = _state.get('palette_attempts', 0) + 1
    try:
        import clr
        from System import Array, String, AppDomain, Object
        from System.IO import File
        from System.Reflection import Assembly
        from Autodesk.Revit.UI import UIApplication
        # До Revit 2024 доступна только исходная светлая лента.
        if clr.GetClrType(UIApplication).GetEvent('ThemeChanged') is None:
            _state['palette'] = True
            return
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            'XYZRibbonTheme.cs')
        name = 'XYZRibbonTheme_' + str(File.GetLastWriteTimeUtc(path).Ticks)
        asm = next((a for a in AppDomain.CurrentDomain.GetAssemblies()
                    if a.GetName().Name == name), None)
        if not asm:
            clr.AddReference('pyRevitLabs.Common')
            from pyRevitLabs.Common import CodeCompiler
            deps = ['RevitAPIUI', 'RevitAPI', 'AdWindows', 'PresentationCore',
                    'PresentationFramework', 'WindowsBase', 'System.Xaml']
            refs = [clr.GetClrType(Object).Assembly.Location]
            if 'CoreLib' in refs[0]:
                deps += ['System.Runtime', 'System.Collections', 'System.ComponentModel',
                         'System.ObjectModel', 'System.ComponentModel.TypeConverter',
                         'System.Runtime.Extensions']
            else:
                deps += ['System', 'System.Core']
            refs.extend(Assembly.Load(n).Location for n in deps)
            arr = Array[String]
            asm, errors = CodeCompiler.CompileCSharpToAssembly(
                arr([path]), name, arr(refs), arr([]), False)
            if not asm:
                raise ValueError('\n'.join(errors))
        vent = os.path.join(os.path.dirname(path), 'XYZ.tab', 'Model.panel', 'VentUst.pushbutton')
        clr.GetPythonType(asm.GetType('XYZRibbonTheme', True)).Install(uiapp, vent)
        _state['palette'] = True
    except Exception:
        _log(u'Контраст значков XYZ · ' + traceback.format_exc())


def repair(uiapp):
    """Привести ленту в порядок. Возвращает список сделанного."""
    _install_palette(uiapp)
    done = []
    try:
        panels = uiapp.GetRibbonPanels(TAB_ID)
    except Exception:
        _log(u'repair: нет вкладки ' + TAB_ID)
        return done
    asm_path, asm_names = _current_build(panels)
    if not asm_names:
        _log(u'repair: не найдена сборка XYZ со свежими классами')
        return done

    # 1) привязка кнопок «Оформить» — по имени кнопки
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
            # После Reload старая кнопка в «Найти» ещё может быть в коллекции.
            if name == u'Untagged' and cur_cls == u'xyz_xyz_inspect_untagged':
                if EXPECTED[name] in asm_names:
                    try:
                        if it.Visible:
                            it.Visible = False
                    except Exception:
                        _log(u'hide old Untagged: ' + traceback.format_exc())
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

    # 2) показать живые кнопки, если они скрыты (вкладка выглядит пустой)
    try:
        shown = _unhide_live(panels, asm_names)
        if shown:
            done.append(u'показаны живые кнопки: %d' % shown)
    except Exception:
        _log(u'unhide: ' + traceback.format_exc())

    # 3) панели, целиком привязанные к прошлой сборке, — убрать с ленты
    for p in panels:
        try:
            items = list(p.GetItems())
        except Exception:
            continue
        if not items:
            continue
        stale = 0
        for it in items:
            try:
                cur_cls = it.ClassName or u''
            except Exception:
                continue
            if cur_cls.startswith(u'xyz_xyz_') and cur_cls not in asm_names:
                stale += 1
        if not stale or stale != len(items):
            continue
        # страховка: панель с живыми кнопками «Оформить» не трогаем никогда
        live_here = False
        for it in items:
            try:
                if (it.ClassName or u'') in EXPECTED.values():
                    live_here = True
                    break
            except Exception:
                continue
        if live_here:
            _log(u'панель пропущена: в ней живые кнопки «Оформить»')
            continue
        if _drop_panel(p):
            done.append(u'убрана панель из прошлой сборки')

    # Снимок для диагностики, в том числе при временно пустой ленте.
    try:
        dump(u'repair', panels)
    except Exception:
        _log(u'dump: ' + traceback.format_exc())
    return done
