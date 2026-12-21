# -*- coding: utf-8 -*-
"""Значок у названия вкладки «XYZ».

pyRevit выполняет этот файл при запуске Revit и при каждом Reload.
В заголовок вкладки (mStackPanel кнопки вкладки) перед текстом
вставляется картинка tab_icon.png из папки расширения.
Таймер (раз в 3 с) работает, только пока значок, панель на «Изменить | …»
и (если включено) порядок вкладок не встали на место, — потом останавливается.
"""
import os
import sys
import traceback

LOG = os.path.join(os.environ.get('TEMP', ''), 'zb_tab_icon.log')
# второй лог — в общую папку pyRevit: на других ПК (Глаголево) temp может
# быть свой, а разбираться надо по одному файлу
LOG2 = os.path.join(os.path.expanduser('~'), 'AppData', 'Roaming', 'pyRevit',
                     'zb_startup.log')
# третий лог — в облако: состояние другого ПК (Глаголево) видно отсюда,
# не нужно просить инженера присылать файлы (21.12.2026)
CLOUD = u'D:\\Yandex.Disk\\REVIT\\Приложения и плагины\\pyRevit\\_status'


def _log(msg):
    try:
        import io
        if not isinstance(msg, type(u'')):
            try:
                msg = msg.decode('utf-8')
            except Exception:
                msg = repr(msg)
        for _p in (LOG, LOG2):
            try:
                dd = os.path.dirname(_p)
                if dd and not os.path.isdir(dd):
                    os.makedirs(dd)
                with io.open(_p, 'a', encoding='utf-8') as f:
                    f.write(msg + u'\n')
            except Exception:
                pass
        # и в облако — по этому файлу видно, что происходит с лентой на ПК Глаголево
        try:
            import time
            if os.path.isdir(CLOUD):
                pc = os.environ.get('COMPUTERNAME', '?')
                path = os.path.join(CLOUD, u'startup_%s.log' % pc)
                with io.open(path, 'a', encoding='utf-8') as f:
                    f.write(u'%s %s\n'
                            % (time.strftime(u'%d.%m.%Y %H:%M:%S'), msg))
        except Exception:
            pass
    except Exception as ex:
        try:
            with open(LOG, 'a') as f:
                f.write('LOGFAIL ' + repr(ex) + ' | ' + repr(msg)[:2000] + '\n')
        except Exception:
            pass


_log('--- startup: ' + sys.version.split()[0])
try:
    _here = os.path.dirname(os.path.abspath(__file__))
except NameError:
    _here = os.path.join(os.environ.get('APPDATA', ''), 'pyRevit', 'Extensions', u'XYZ.extension'.encode('utf-8') if sys.version_info[0] < 3 else u'XYZ.extension')
_log('dir: ' + repr(_here))

# ------------------------------------------------------------------
# Самообновление плагина (db, 15.12.2026; переделано 21.12.2026).
# Reload в pyRevit сам код расширения с GitHub не тянет, поэтому пользователи
# после «Обновить расширение» всё равно оставались на старой версии без
# новогоднего оформления и со старой панелью «Оформить». Здесь обновляемся
# сами: код с GitHub, старые папки панелей — в бэкап и прочь, затем сессия
# pyRevit пересобирается сама (без второго нажатия Reload).
# Настройка xyz_settings 'auto_update' = False — отключить.
# ------------------------------------------------------------------
_UPDATED = False
try:
    _lib = os.path.join(_here, 'lib')
    if _lib not in sys.path:
        sys.path.append(_lib)
    sys.modules.pop('xyz_selfupdate', None)
    import xyz_selfupdate
    _changed, _msg = xyz_selfupdate.update(_here)
    _log('selfupdate: %s' % _msg)
    _log('selfupdate: %s' % xyz_selfupdate.state())
    if _changed:
        # код на диске обновился — сбрасываем модули, чтобы в этой же сессии
        # подхватилась новая версия
        for _m in ('xyz_settings', 'xyz_newyear', 'xyz_forms', 'xyz_ctxpanel',
                   'xyz_elev_marks', 'xyz_airbal', 'xyz_legend'):
            sys.modules.pop(_m, None)
        # Старые копии расширения убираем СЕЙЧАС, до пересборки: вкладка
        # старой копии исчезнет при этой же пересборке — вторая не нужна
        # (db, 21.12.2026: инженер выключал Revit из-за прыгающей ленты).
        try:
            _moved = xyz_selfupdate.cleanup_stale_extensions(_here)
            if _moved:
                _log('cleanup: убраны старые копии расширения: %s'
                     % ', '.join(_moved))
        except Exception:
            _log('cleanup: ' + traceback.format_exc())
        # и перезагружаем сессию pyRevit — тогда новый код и новая панель
        # вступят в силу сразу, без второго нажатия Reload (задержка — чтобы
        # лента успела собраться; 15 с)
        xyz_selfupdate.reload_pyrevit(15.0)
        _UPDATED = True
except Exception:
    _log('selfupdate: ' + traceback.format_exc())

# ------------------------------------------------------------------
# Починка окна pyRevIt при старте Revit (db, 21.12.2026, ПК Глаголево):
# дубли в базе хостов Revit («Ambiguous host product») и ошибка телеметрии
# (ExternalEvent вне стандартного API). Правки вступают в силу при
# СЛЕДУЮЩЕМ запуске Revit; повторный запуск безопасен.
# ------------------------------------------------------------------
try:
    import xyz_pyrevit_fix
    _pf = xyz_pyrevit_fix.run()
    if _pf:
        _log('pyrevit fix: ' + _pf)
except Exception:
    _log('pyrevit fix: ' + traceback.format_exc())

# ------------------------------------------------------------------
# Версия кода, которая реально загружена в этой сессии — для сверки с
# GitHub. В логе видно: в открытом Revit работает ровно тот коммит, что
# лежит в репозитории (иначе — расхождение, и код надо обновить).
# ------------------------------------------------------------------
try:
    import xyz_selfupdate as _su
    _log('версия загружена: %s' % _su.version(_here))
except Exception:
    _log('версия загружена: ' + traceback.format_exc())

# ------------------------------------------------------------------
# Ловец Shift (lib/xyz_shift.py): фоновый поток следит за клавишей Shift,
# чтобы «Марка с выноской» (Shift+клик по кнопке ленты) не спрашивала длину
# выноски. Модуль при Reload не выгружается - поток остаётся один.
# ------------------------------------------------------------------
try:
    _lib = os.path.join(_here, 'lib')
    if _lib not in sys.path:
        sys.path.append(_lib)
    # старый ловец - остановить, модуль перечитать (код мог измениться)
    try:
        import xyz_shift as _old_shift
        _old_shift.stop_watcher()
    except Exception:
        pass
    sys.modules.pop('xyz_shift', None)
    import xyz_shift
    _log('shift watcher: %s' % xyz_shift.start_watcher())
except Exception:
    _log('shift watcher: ' + traceback.format_exc())

_OK = True
try:
    import clr
    from System import AppDomain as _AD
    _loaded = dict((a.GetName().Name, a) for a in _AD.CurrentDomain.GetAssemblies())
    for _n in ('AdWindows', 'PresentationCore', 'PresentationFramework', 'WindowsBase'):
        try:
            if _n in _loaded:
                clr.AddReference(_loaded[_n])
            else:
                clr.AddReference(_n)
        except Exception:
            _log('AddReference fail: ' + _n + ' ' + traceback.format_exc())
    _log('refs ok')

    from System import TimeSpan, AppDomain
    from System.IO import FileStream, FileMode, FileAccess, FileShare
    from System.Windows import FrameworkElement, Thickness, VerticalAlignment
    from System.Windows.Controls import Image, StackPanel, Orientation
    from System.Windows.Media import VisualTreeHelper, RenderOptions, BitmapScalingMode
    from System.Windows.Media.Imaging import BitmapImage, BitmapCacheOption
    from System.Windows.Threading import DispatcherTimer
    from Autodesk.Windows import ComponentManager
    _log('imports ok')

except Exception:
    _OK = False
    _log(traceback.format_exc())

TAB_ID = u'XYZ'
ICON = os.path.join(_here, 'tab_icon.png')
MARK = 'db_tab_icon'
KEY = 'db_tab_icon_timer'
SIZE = 16

_state = {'panel': None}


def _bitmap():
    # Uri в Revit 2025 (.NET 8) из IronPython не импортируется — читаем файл потоком
    fs = FileStream(ICON, FileMode.Open, FileAccess.Read, FileShare.Read)
    try:
        bmp = BitmapImage()
        bmp.BeginInit()
        bmp.StreamSource = fs
        bmp.CacheOption = BitmapCacheOption.OnLoad
        bmp.EndInit()
        bmp.Freeze()
    finally:
        fs.Close()
    return bmp


def _find_tab():
    ribbon = ComponentManager.Ribbon
    if ribbon is None:
        return None, None
    for tab in ribbon.Tabs:
        if tab.Id == TAB_ID:
            return ribbon, tab
    return ribbon, None


def _find_panel(root, tab):
    stack = [root]
    while stack:
        o = stack.pop()
        if isinstance(o, FrameworkElement) and o.Name == 'mStackPanel' and o.DataContext is tab:
            return o
        try:
            n = VisualTreeHelper.GetChildrenCount(o)
        except Exception:
            n = 0
        for i in range(n):
            stack.append(VisualTreeHelper.GetChild(o, i))
    return None


def _has_icon(panel):
    for ch in panel.Children:
        if getattr(ch, 'Tag', None) == MARK:
            return True
    return False


_done = {'icon': False, 'ctx': False, 'tab': False, 'n': 0}


def _restart_timer(*args):
    try:
        _done['icon'] = False
        _done['n'] = 0
        tm = AppDomain.CurrentDomain.GetData(KEY)
        if tm is not None and not tm.IsEnabled:
            tm.Start()
    except Exception:
        _log('restart timer: ' + traceback.format_exc())


def ensure_icon(*args):
    try:
        panel = _state['panel']
        if panel is not None and panel.IsLoaded and _has_icon(panel):
            _done['icon'] = True
            return
        ribbon, tab = _find_tab()
        if tab is None:
            return
        panel = _find_panel(ribbon, tab)
        if panel is None:
            return
        _state['panel'] = panel
        if _has_icon(panel):
            _done['icon'] = True
            return
        img = Image()
        img.Source = _bitmap()
        img.Width = SIZE
        img.Height = SIZE
        img.Margin = Thickness(0, 0, 4, 0)
        img.VerticalAlignment = VerticalAlignment.Center
        img.Tag = MARK
        RenderOptions.SetBitmapScalingMode(img, BitmapScalingMode.HighQuality)
        if isinstance(panel, StackPanel):
            panel.Orientation = Orientation.Horizontal
        panel.Children.Insert(0, img)
        _done['icon'] = True
        try:
            panel.Unloaded += _restart_timer   # Revit пересоздал заголовок (сворачивание ленты, тема) — проверить снова
        except Exception:
            pass
    except Exception:
        _log(traceback.format_exc())


_log('icon exists: ' + str(os.path.exists(ICON)))
if _OK and os.path.exists(ICON):
    try:
        old = AppDomain.CurrentDomain.GetData(KEY)
        if old is not None:
            try:
                old.Stop()
            except Exception:
                pass
        _log('make timer')
        timer = DispatcherTimer()
        timer.Interval = TimeSpan.FromSeconds(3)
        timer.Tick += ensure_icon
        timer.Start()
        AppDomain.CurrentDomain.SetData(KEY, timer)
        ensure_icon()
        _log('timer started')
    except Exception:
        _log(traceback.format_exc())


# ------------------------------------------------------------------
# Марки-отметки на взрыв-схемах (lib/xyz_elev_marks.py): обработчик изменений
# модели пересчитывает значения и положение марок db_М_Отметка_Схемы при
# изменении геометрии элементов и смещений на взрыв-схемах.
# Регистрируется, только если включён (xyz_settings 'elev_marks_auto', кнопка «Автопилот»).
# ------------------------------------------------------------------
try:
    _lib = os.path.join(_here, 'lib')
    if _lib not in sys.path:
        sys.path.append(_lib)
    sys.modules.pop('xyz_settings', None)
    import xyz_settings
    if xyz_settings.get('elev_marks_auto'):
        sys.modules.pop('xyz_elev_marks', None)
        import xyz_elev_marks
        _addin = None
        try:
            _addin = __revit__.ActiveAddInId
        except Exception:
            _addin = None
        if _addin is None:
            # при старте сессии ActiveAddInId бывает пустым — UpdaterId его не
            # принимает и роняет весь блок (21.12.2026, ПК Глаголево)
            _log('xyz_elev_marks updater: ActiveAddInId пуст — пропускаю')
        else:
            xyz_elev_marks.register(_addin)
            _log('xyz_elev_marks updater registered')
    else:
        _log('xyz_elev_marks updater off (elev_marks_auto = False)')
except Exception:
    _log('xyz_elev_marks: ' + traceback.format_exc())


# ------------------------------------------------------------------
# Панель «XYZ» на контекстной вкладке «Изменить | …», lib/xyz_ctxpanel.py.
# Вкладка XYZ строится не сразу — ставим по таймеру (тот же, что для значка), если панели нет.
# После Reload pyRevit кнопки XYZ пересоздаются — переставляем панель заново.
# ------------------------------------------------------------------
try:
    sys.modules.pop('xyz_ctxpanel', None)
    import xyz_ctxpanel
    _ctx_uiapp = __revit__
    xyz_ctxpanel.remove()

    def _ensure_ctx(*args):
        try:
            ok = bool(xyz_ctxpanel.ensure(_ctx_uiapp))
            _done['ctx'] = ok
            # вкладка «Изменить» появляется только при выделении элемента —
            # пока панели нет, проверяем часто (3 с), когда есть — реже (15 с)
            tm = AppDomain.CurrentDomain.GetData(KEY)
            if tm is not None:
                tm.Interval = TimeSpan.FromSeconds(10 if ok else 3)
        except Exception:
            _log('ctxpanel: ' + traceback.format_exc())

    _ctx_timer = AppDomain.CurrentDomain.GetData(KEY)
    if _ctx_timer is not None:
        _ctx_timer.Tick += _ensure_ctx
    _ensure_ctx()
    _log('ctxpanel hooked')
except Exception:
    _log('ctxpanel: ' + traceback.format_exc())


# ------------------------------------------------------------------
# Вкладка «XYZ» — сразу после «Вставить» (db, 18.10.2026), только если включено
# в настройках: xyz_settings 'tab_after_insert' (по умолчанию выключено).
# Revit ставит вкладки надстроек в конец; переносим и следим тем же таймером
# (после Reload pyRevit или загрузки других надстроек вкладка снова уезжает в конец).
# ------------------------------------------------------------------
AFTER_TAB = u'Insert'


def _ensure_tab_order(*args):
    try:
        import xyz_settings
        if not xyz_settings.get('tab_after_insert'):
            _done['tab'] = True               # по умолчанию порядок вкладок не трогаем
            return
        ribbon = ComponentManager.Ribbon
        if ribbon is None:
            return
        tabs = ribbon.Tabs
        xyz_tab = ins = -1
        for i in range(tabs.Count):
            tid = tabs[i].Id
            if tid == TAB_ID:
                xyz_tab = i
            elif tid == AFTER_TAB:
                ins = i
        if xyz_tab >= 0 and xyz_tab == ins + 1:
            _done['tab'] = True
            return
        if xyz_tab < 0 or ins < 0:
            return
        # Move() Revit не перерисовывает (вкладка остаётся в конце) — только Remove + Insert
        tab = tabs[xyz_tab]
        active = ribbon.ActiveTab
        tabs.Remove(tab)
        for i in range(tabs.Count):
            if tabs[i].Id == AFTER_TAB:
                tabs.Insert(i + 1, tab)
                break
        try:
            ribbon.ActiveTab = active
        except Exception:
            pass
    except Exception:
        _log('tab order: ' + traceback.format_exc())


try:
    _ord_timer = AppDomain.CurrentDomain.GetData(KEY)
    if _ord_timer is not None:
        _ord_timer.Tick += _ensure_tab_order
    _ensure_tab_order()
    _log('tab order hooked')
except Exception:
    _log('tab order: ' + traceback.format_exc())


# ------------------------------------------------------------------
# Таймер ленты. Совсем не останавливаем: Revit пересоздаёт вкладку «Изменить»
# при смене категории выделения — нашу панель «XYZ» туда надо вернуть, а
# проверка идёт по таймеру. Когда всё на месте — проверяем реже (15 с).
# ------------------------------------------------------------------
def _stop_when_done(*args):
    try:
        _done['n'] += 1
        if _done['icon'] and _done['ctx'] and _done['tab']:
            tm = AppDomain.CurrentDomain.GetData(KEY)
            if tm is not None and tm.Interval.TotalSeconds < 10:
                tm.Interval = TimeSpan.FromSeconds(10)
                _log('лента в порядке — проверяем раз в 10 с: %s' % dict(_done))
    except Exception:
        _log('timer stop: ' + traceback.format_exc())


try:
    _stop_timer = AppDomain.CurrentDomain.GetData(KEY)
    if _stop_timer is not None:
        _stop_timer.Tick += _stop_when_done
except Exception:
    _log('timer stop hook: ' + traceback.format_exc())


# ------------------------------------------------------------------
# Кнопка, перенесённая в стопку на живой ленте (без перезапуска Revit), после Reload
# продолжает ссылаться на старую сборку pyRevit и старый путь скрипта («Can not find
# target file»). Переназначаем её на свежую сборку — ту же, что у соседней кнопки стопки.
# (db 18.10.2026: «Прямая выноска» → S4.stack)
# ------------------------------------------------------------------
_REPOINT = [((u'Оформить', u'Annotate2'), u'Straight', u'Spread', u'xyz_xyz_annotate2_leaderform_straight')]


def _cls_in(assembly_name, suffix):
    """Класс команды в свежей сборке pyRevit — по имени кнопки.

    После переноса папок имя класса меняется (папка стопки входит в имя),
    и кнопка ссылается на класс, которого больше нет, — «Can not find target file».
    """
    try:
        for a in AppDomain.CurrentDomain.GetAssemblies():
            if a.GetName().Name != assembly_name:
                continue
            for t in a.GetTypes():
                if t.Name.lower().endswith(u'_' + suffix.lower()):
                    return t.Name
    except Exception:
        pass
    return None


def _has_cls(assembly_name, class_name):
    try:
        for a in AppDomain.CurrentDomain.GetAssemblies():
            if a.GetName().Name != assembly_name:
                continue
            for t in a.GetTypes():
                if t.Name == class_name:
                    return True
    except Exception:
        pass
    return False


def _repoint_buttons():
    try:
        for p in __revit__.GetRibbonPanels(TAB_ID):
            items = dict((it.Name, it) for it in p.GetItems())
            for pan, name, neigh, cls in _REPOINT:
                if p.Name not in pan or name not in items or neigh not in items:
                    continue
                b, n = items[name], items[neigh]
                if b.AssemblyName != n.AssemblyName or b.ClassName != cls:
                    b.AssemblyName = n.AssemblyName
                    b.ClassName = cls
                    _log('repoint %s -> %s' % (name, cls))
            # любая кнопка панели, чей класс исчез из сборки, — ищем заново
            for it in p.GetItems():
                cn = getattr(it, 'ClassName', None)
                an = getattr(it, 'AssemblyName', None)
                if not cn or not an or _has_cls(an, cn):
                    continue
                real = _cls_in(an, it.Name)
                if real:
                    it.ClassName = real
                    _log('repoint %s -> %s' % (it.Name, real))
    except Exception:
        _log('repoint: ' + traceback.format_exc())


_repoint_buttons()


# ------------------------------------------------------------------
# Починка живой ленты (db, 21.12.2026): Reload pyRevit переиспользует созданные
# ранее элементы ленты — после переезда папок кнопок часть «Оформить» осталась
# привязана к чужим скриптам, а устаревшие панели остались на ленте. Здесь после
# каждой загрузки сессии привязка приводится к бандлу, а остатки прошлой сборки
# убираются (lib/xyz_ribbonfix.py).
# ------------------------------------------------------------------
try:
    sys.modules.pop('xyz_ribbonfix', None)
    import xyz_ribbonfix
    _fix_uiapp = __revit__
    _fix_done = xyz_ribbonfix.repair(_fix_uiapp)

    def _ensure_ribbonfix(*args):
        try:
            xyz_ribbonfix.repair(_fix_uiapp)
        except Exception:
            _log('ribbonfix: ' + traceback.format_exc())

    _ft = AppDomain.CurrentDomain.GetData(KEY)
    if _ft is not None:
        _ft.Tick += _ensure_ribbonfix
    _log('ribbonfix hooked: %s' % _fix_done)
except Exception:
    _log('ribbonfix: ' + traceback.format_exc())


# 19.12.2026: панель «Оформить» собрана заново — «По красоте» крупная, остальные 17
# мелкими иконками в шести стопках по 3 (по смыслу). После переноса папок класс кнопки
# в сборке меняется (папка стопки входит в имя) — перепривязываем кнопки к новым классам.


# ------------------------------------------------------------------
# Новый год (db, 07.11.2026): фон панелей со снежинками, ёлочками и мигающей гирляндой,
# раз в минуту над лентой пролетает Дед Мороз. Сам включается 15.12–15.01 (lib/xyz_newyear.py).
# Значки кнопок не меняются.
# ------------------------------------------------------------------
try:
    sys.modules.pop('xyz_newyear', None)
    import xyz_newyear
    _log('newyear: %s' % xyz_newyear.start())
except Exception:
    _log('newyear: ' + traceback.format_exc())

# ------------------------------------------------------------------
# Панель «Оформить» (db, 19.12.2026).
# Панель родная: её создаёт pyRevit из бандла XYZ.tab/Annotate2.panel.
# Reload обновляет тексты/иконки уже созданных кнопок, но состав панели
# меняется только пересборкой сессии pyRevit. Плагин сверяет состав с
# бандлом и, если панель старая, просит pyRevit пересобраться
# (lib/xyz_panel.py). Здесь же — значки, подсказки и место панели на ленте.
# Если код только что обновился — не трогаем: через 8 с сессия
# пересоберётся и панель встанет свежей.
# ------------------------------------------------------------------
if _UPDATED:
    _log('panel: код обновлён — проверяем панель, пересборку не просим')
else:
    _log('panel: проверяем панель')
try:
    sys.modules.pop('xyz_panel', None)
    import xyz_panel
    _np = xyz_panel.ensure(__revit__, allow_reload=not _UPDATED)
    _log('panel: %s' % _np)
except Exception:
    _log('panel: ' + traceback.format_exc())


def _ensure_panel(*args):
    try:
        if not _done.get('cleanup'):
            _done['cleanup'] = True
            # Старые копии расширения — в бэкап, ВНЕ папки Extensions (db, 21.12.2026):
            # на ПК Глаголево там лежит «ХУЙ.extension» (панели «Залупу», «ХОЧУ», «XXL»),
            # из-за него в ленте оставалась старая раскладка панели «Оформить».
            # Делаем по таймеру (через несколько секунд после старта сессии), чтобы
            # папку не читали в этот момент другие расширения.
            try:
                sys.modules.pop('xyz_selfupdate', None)
                import xyz_selfupdate
                _moved = xyz_selfupdate.cleanup_stale_extensions(_here)
                if _moved:
                    _log('cleanup: убраны старые копии расширения: %s'
                         % ', '.join(_moved))
                    # убрана ЗАГРУЖЕННАЯ папка (имя оканчивается на .extension) —
                    # её вкладка останется в ленте до пересборки сессии.
                    # Если пересборка уже запланирована (обновление кода) — своей
                    # не просим: сессия пересобирается один раз, а не два.
                    for _n in _moved:
                        if _n.lower().endswith('.extension'):
                            if xyz_selfupdate.reload_pending():
                                _log('cleanup: пересборка сессии уже запланирована — '
                                     'жду её')
                            elif xyz_selfupdate.reload_recent(120):
                                _log('cleanup: пересборка была недавно — '
                                     'вторую не прошу')
                            else:
                                xyz_selfupdate.reload_pyrevit(8.0)
                                _log('cleanup: прошу пересобрать сессию pyRevit')
                            break
            except Exception:
                _log('cleanup: ' + traceback.format_exc())
        import xyz_panel
        # по таймеру пересборку сессии не просим — инженер работает
        if xyz_panel.ensure(__revit__, allow_reload=False) != 0:
            _done['panel'] = True
    except Exception:
        _log('panel tick: ' + traceback.format_exc())


try:
    _pt = AppDomain.CurrentDomain.GetData(KEY)
    if _pt is not None:
        _pt.Tick += _ensure_panel
except Exception:
    pass

# панель «Изменить | XYZ» — переставить целиком, чтобы копии кнопок
# получили свежие значки (ensure() переставляет только при нехватке кнопок)
try:
    sys.modules.pop('xyz_ctxpanel', None)
    import xyz_ctxpanel
    _nc = xyz_ctxpanel.install(__revit__)
    _log('ctxpanel: кнопок %s' % _nc)
except Exception:
    _log('ctxpanel: ' + traceback.format_exc())
