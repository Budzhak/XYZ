# -*- coding: utf-8 -*-
"""Новогоднее оформление вкладки XYZ (db, 07.11.2026; починка 15.12.2026).

Значки не трогаем — украшаем сами панели:
  * фон панелей: гирлянда по верхнему краю, снежинки, сугроб внизу (lib/ny/ny_body_A.png / _B.png,
    240x160 — выше панели, поэтому по вертикали не повторяется); ёлочки — в полосе названий (ny_title_trees.png);
  * гирлянда мигает: картинки A и B меняются раз в BLINK_S секунд (одна замена кисти на панель — Revit не тормозит);
  * раз в SANTA_EVERY_S секунд, если открыта вкладка XYZ, над лентой пролетает Дед Мороз на санях
    (прозрачное окно поверх ленты, щелчки проходят сквозь него, ~8 с).
Включается сразу у всех (db 14.12.2026): режим 'auto' больше не ждёт 15.12.
xyz_settings 'newyear': 'auto' (по умолчанию — включено) | 'on' | 'off'.
Мигание: таймер 1 с на UI-потоке Revit (Dispatcher ленты), Background — не тормозит ленту.
Дед Мороз: раз в 60 с, летит 8 с над лентой — только когда активна открытая вкладка XYZ
  (db 14.12.2026): на других вкладках Дед Мороз не появляется и не летит поверх них;
  если переключили вкладку во время полёта — полёт прерывается.

ПОЧИНКА 15.12.2026 (пользователи жаловались: «новогоднее оформление не отображается»):
  1. Старт был только из startup.py расширения — он выполняется один раз при загрузке
     pyRevit. После «Обновить расширение» без Reload в сессии Revit остаётся старый
     модуль, и оформление не включается. Теперь есть кнопка «Гирлянда»
     (вкладка XYZ → панель «Новый год») — включает оформление сразу, без перезапуска Revit.
  2. Сезонный гейт решался один раз при старте: сессия Revit, открытая 14.12, держала
     «off» до перезапуска (в логах пользователей это и видно). Теперь 'auto' включён всегда,
     а решение пересматривает watchdog каждые 2 с — смена настройки подхватывается сразу.
  3. Лог и статус-файл уезжали в %TEMP% — во временную папку сессии Revit, там их не найти.
     Теперь постоянный путь: %APPDATA%\\pyRevit\\zb_newyear.log и zb_newyear_status.txt.
  4. Таймеры могли умереть (перестроение ленты, смена темы) — оформление пропадало навсегда.
     Теперь watchdog каждые 2 с проверяет таймеры и чинит фон панелей.
Вызывается из startup.py: xyz_newyear.start(); кнопка «Гирлянда»: xyz_newyear.toggle().
"""
import os
import sys
import math
import datetime
import traceback

import clr
from System import AppDomain, TimeSpan
from System.Collections import ArrayList
from System.IO import FileStream, FileMode, FileAccess, FileShare
from System.Windows import Window, WindowStyle, Rect, Point, SizeToContent, WindowStartupLocation
from System.Windows.Controls import Image
from System.Windows.Media import ImageBrush, TileMode, BrushMappingMode, AlignmentX, AlignmentY, Brushes, Stretch
from System.Windows.Media.Imaging import BitmapImage, BitmapCacheOption
from System.Windows.Threading import Dispatcher, DispatcherTimer, DispatcherPriority
from Autodesk.Windows import ComponentManager

# Таймеры: WinForms (ровный цикл в Revit). Если System.Windows.Forms недоступен —
# откат на WPF DispatcherTimer, чтобы гирлянда не пропадала совсем.
# db 15.12.2026: без AddReference сборка System.Windows.Forms не подхватывалась
# в новой сессии IronPython — WinFormsTimer был None, и WPF-таймеру мы давали int
# вместо TimeSpan → «TypeError: expected TimeSpan, got int» → гирлянда не
# запускалась вообще (и у db, и у пользователей).
try:
    try:
        clr.AddReference('System.Windows.Forms')
    except Exception:
        pass
    from System.Windows.Forms import Timer as WinFormsTimer
except Exception:
    WinFormsTimer = None

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ny')
TAB_ID = u'XYZ'
KEY = 'db_newyear_timers'
WATCH_KEY = 'db_newyear_watch'
WIN_KEY = 'db_newyear_santa_win'
BLINK_S = 1.0
SANTA_EVERY_S = 60        # db 14.12.2026: Дед Мороз — каждую минуту (было 300 с)
SANTA_FLIGHT_S = 8.0
WATCH_S = 2.0             # как часто watchdog проверяет таймеры и настройку
LOG_MAX = 400000          # лог не должен расти бесконечно
VERSION = u'2.1 / 15.12.2026'

# Файлы диагностики — постоянный путь. Раньше писали в %TEMP%, а Revit даёт каждой
# сессии свою временную папку: пользователь файл не находил и прислать не мог.
try:
    HOME = os.path.expanduser('~')
except Exception:
    HOME = ''
if not HOME:
    HOME = os.environ.get('USERPROFILE', '')
PYREVIT_DIR = os.path.join(HOME, 'AppData', 'Roaming', 'pyRevit')
LOG = os.path.join(PYREVIT_DIR, 'zb_newyear.log')
STATUS = os.path.join(PYREVIT_DIR, 'zb_newyear_status.txt')

_state = {'brush': None, 'title': None, 'n': 0, 'watch': 0, 'started': None}


# ------------------------------------------------------------------ файлы
def _ensure_dir(d):
    try:
        if d and not os.path.isdir(d):
            os.makedirs(d)
        return True
    except Exception:
        return False


def _write(path, text, append=False):
    """Записать текст в файл (UTF-8). True — записали."""
    try:
        import io
        with io.open(path, 'a' if append else 'w', encoding='utf-8') as f:
            f.write(text)
        return True
    except Exception:
        try:
            with open(path, 'a' if append else 'w') as f:
                f.write(text)
            return True
        except Exception:
            return False


def _log(msg):
    """Лог в постоянный файл; если он недоступен — в %TEMP%."""
    try:
        line = u'%s %s\n' % (datetime.datetime.now().strftime('%d.%m %H:%M:%S'), msg)
    except Exception:
        line = u'%s\n' % repr(msg)
    _ensure_dir(PYREVIT_DIR)
    try:
        if os.path.exists(LOG) and os.path.getsize(LOG) > LOG_MAX:
            os.remove(LOG)
    except Exception:
        pass
    if not _write(LOG, line, append=True):
        _write(os.path.join(os.environ.get('TEMP', ''), 'zb_newyear.log'), line, append=True)


def _status(msg):
    """Диагностика для пользователя: постоянный файл, который можно прислать инженеру."""
    _ensure_dir(PYREVIT_DIR)
    if not _write(STATUS, u'%s\n' % msg):
        _write(os.path.join(os.environ.get('TEMP', ''), 'zb_newyear_status.txt'), u'%s\n' % msg)


# ------------------------------------------------------------------ настройка
def _mode():
    """Текущий режим из настроек: 'auto' | 'on' | 'off'."""
    try:
        import xyz_settings
        return (xyz_settings.get('newyear') or 'auto')
    except Exception:
        return 'auto'


def is_on(today=None):
    """Включено ли оформление. db 14.12.2026: 'auto' больше не ждёт 15.12 — включено сразу у всех."""
    if _mode() == 'off':
        return False
    return True


# ------------------------------------------------------------------ картинки
def _bitmap(path):
    fs = FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read)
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


def _brush(path):
    bmp = _bitmap(path)
    b = ImageBrush(bmp)
    b.TileMode = TileMode.Tile
    b.Stretch = getattr(Stretch, 'None')
    b.ViewportUnits = BrushMappingMode.Absolute
    b.Viewport = Rect(0, 0, bmp.PixelWidth, bmp.PixelHeight)
    b.AlignmentX = AlignmentX.Left
    b.AlignmentY = AlignmentY.Top
    b.Freeze()
    return b


# ------------------------------------------------------------------ лента
def _panels():
    rib = ComponentManager.Ribbon
    if rib is None:
        return []
    for t in rib.Tabs:
        if t.Id == TAB_ID:
            return list(t.Panels)
    return []


def _xyz_tab():
    try:
        rib = ComponentManager.Ribbon
        if rib is None:
            return None
        for t in rib.Tabs:
            if t.Id == TAB_ID:
                return t
    except Exception:
        pass
    return None


def _xyz_tab_active():
    """Активна ли открытая вкладка XYZ (db 14.12.2026: Дед Мороз только на ней)."""
    try:
        rib = ComponentManager.Ribbon
        if rib is None:
            return False
        tab = rib.ActiveTab
        return bool(tab is not None and tab.Id == TAB_ID)
    except Exception:
        return False


def _apply(brush, title):
    """Фон панелей вкладки XYZ + ёлочки в заголовках панелей."""
    if brush is None:
        return
    for p in _panels():
        try:
            p.CustomPanelBackground = brush
            if title is not None and p.CustomPanelTitleBarBackground is not title:
                p.CustomPanelTitleBarBackground = title
        except Exception:
            pass


def _timer_on(tm):
    """Включён ли таймер. У WinForms-таймера свойство Enabled, у WPF — IsEnabled."""
    try:
        return bool(tm.IsEnabled)
    except Exception:
        pass
    try:
        return bool(tm.Enabled)
    except Exception:
        return False


def _alive():
    """Живы ли таймеры мигания и Деда Мороза."""
    lst = AppDomain.CurrentDomain.GetData(KEY)
    if lst is None:
        return False
    try:
        for tm in lst:
            if not _timer_on(tm):
                return False
        return True
    except Exception:
        return False


def _mark_tab():
    """Ёлочка в названии вкладки — видно, что гирлянда включена и версия новая."""
    try:
        t = _xyz_tab()
        if t is None:
            return
        title = u'%s' % (t.Title or u'')
        if u'\U0001F384' in title:
            return
        t.Title = title + u' \U0001F384'
    except Exception:
        _log('mark tab: ' + traceback.format_exc())


# ------------------------------------------------------------------ остановка
def _stop_watch():
    """Остановить watchdog (он живёт отдельно от таймеров мигания)."""
    try:
        tm = AppDomain.CurrentDomain.GetData(WATCH_KEY)
        if tm is not None:
            tm.Stop()
        AppDomain.CurrentDomain.SetData(WATCH_KEY, None)
    except Exception:
        pass


def stop():
    """Остановить таймеры и вернуть обычный вид панелей."""
    old = AppDomain.CurrentDomain.GetData(KEY)
    if old is not None:
        for tm in old:
            try:
                tm.Stop()
            except Exception:
                pass
        AppDomain.CurrentDomain.SetData(KEY, None)
    # окно Деда Мороза не в списке таймеров — закрываем (лежит в AppDomain, иначе после
    # Reload остаётся висеть на экране)
    try:
        w = AppDomain.CurrentDomain.GetData(WIN_KEY)
        if w is not None:
            w.Close()
        AppDomain.CurrentDomain.SetData(WIN_KEY, None)
    except Exception:
        pass
    try:
        tm = _santa.get('timer')
        if tm is not None:
            tm.Stop()
        _santa['win'] = None
    except Exception:
        pass
    for p in _panels():
        try:
            p.CustomPanelBackground = None
            p.CustomPanelTitleBarBackground = None
        except Exception:
            pass


# ---------------------------------------------------------------- Дед Мороз
# Идентификаторы в коде остались на английском (santa), но во всех текстах, логах и постах —
# только «Дед Мороз». db 14.12.2026: смешивать «Санта» и «Дед Мороз» нельзя.
_santa = {'win': None, 't0': None, 'x0': 0, 'x1': 0, 'y': 0, 'timer': None}


def _ribbon_rect():
    rib = ComponentManager.Ribbon
    if rib is None or not rib.IsVisible:
        return None
    try:
        from System.Windows import PresentationSource
        src = PresentationSource.FromVisual(rib)
        m = src.CompositionTarget.TransformToDevice
        p = rib.PointToScreen(Point(0, 0))
        return (p.X / m.M11, p.Y / m.M22, rib.ActualWidth, rib.ActualHeight)
    except Exception:
        return None


def _click_through(win):
    try:
        import ctypes
        from System.Windows.Interop import WindowInteropHelper
        h = WindowInteropHelper(win).Handle.ToInt64()
        GWL_EXSTYLE = -20
        u = ctypes.windll.user32
        st = u.GetWindowLongW(ctypes.c_void_p(h), GWL_EXSTYLE)
        # WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        u.SetWindowLongW(ctypes.c_void_p(h), GWL_EXSTYLE, st | 0x20 | 0x80 | 0x08000000)
    except Exception:
        _log('click_through: ' + traceback.format_exc())


def _revit_hwnd():
    """Handle главного окна Revit (0 — не нашли)."""
    try:
        from System.Diagnostics import Process
        return int(Process.GetCurrentProcess().MainWindowHandle.ToInt64())
    except Exception:
        return 0


def _is_minimized(hwnd):
    try:
        import ctypes
        return bool(ctypes.windll.user32.IsIconic(ctypes.c_void_p(hwnd)))
    except Exception:
        return False


def _set_owner(win, owner_hwnd):
    """Сделать окно принадлежащим Revit: выше Revit, но не поверх чужих окон."""
    try:
        import ctypes
        from System.Windows.Interop import WindowInteropHelper
        h = WindowInteropHelper(win).Handle.ToInt64()
        u = ctypes.windll.user32
        GWLP_HWNDPARENT = -8
        try:
            setlong = u.SetWindowLongPtrW
        except AttributeError:
            setlong = u.SetWindowLongW
        setlong(ctypes.c_void_p(h), GWLP_HWNDPARENT, ctypes.c_void_p(owner_hwnd))
    except Exception:
        _log('set_owner: ' + traceback.format_exc())


def _santa_tick(*args):
    w = _santa['win']
    if w is None:
        return
    if not _xyz_tab_active():
        # переключили вкладку — Дед Мороз не должен лететь поверх другой
        try:
            _santa['timer'].Stop()
            w.Close()
        except Exception:
            pass
        _santa['win'] = None
        try:
            AppDomain.CurrentDomain.SetData(WIN_KEY, None)
        except Exception:
            pass
        _log('Дед Мороз: прерван (вкладка XYZ не активна)')
        return
    k = (datetime.datetime.now() - _santa['t0']).total_seconds() / SANTA_FLIGHT_S
    rh = _santa.get('revit_hwnd') or 0
    if k >= 1.0 or (rh and _is_minimized(rh)):
        try:
            _santa['timer'].Stop()
            w.Close()
        except Exception:
            pass
        _santa['win'] = None
        try:
            AppDomain.CurrentDomain.SetData(WIN_KEY, None)
        except Exception:
            pass
        return
    w.Left = _santa['x0'] + (_santa['x1'] - _santa['x0']) * k
    w.Top = _santa['y'] + 3 * math.sin(k * math.pi * 4)
    if not _santa.get('logged'):
        _santa['logged'] = True
        _log('Дед Мороз летит: %s,%s aw=%s' % (w.Left, w.Top, w.ActualWidth))


def fly_santa(*args):
    try:
        if _santa['win'] is not None:
            return
        rh = _revit_hwnd()
        if rh == 0:
            return
        if _is_minimized(rh):
            return          # Revit свёрнут — Деда Мороза не показываем
        rib = ComponentManager.Ribbon
        if rib is None or not rib.IsVisible:
            return
        if not _xyz_tab_active():
            return          # активна не вкладка XYZ — Деда Мороза не показываем
        r = _ribbon_rect()
        if r is None:
            return
        x, y, wdt, hgt = r
        img = Image()
        img.Source = _bitmap(os.path.join(HERE, 'ny_santa@2x.png'))
        img.Width = 120
        img.Height = 32
        img.IsHitTestVisible = False
        win = Window()
        win.WindowStyle = getattr(WindowStyle, 'None')
        win.AllowsTransparency = True
        win.Background = Brushes.Transparent
        win.Topmost = False     # не поверх чужих окон — принадлежит Revit
        win.ShowInTaskbar = False
        win.ShowActivated = False
        win.Focusable = False
        win.IsHitTestVisible = False
        win.SizeToContent = SizeToContent.WidthAndHeight
        win.Content = img
        _santa['x0'] = x - 130
        _santa['x1'] = x + wdt + 10
        _santa['y'] = y - 8   # над строкой вкладок, кнопки не закрывает
        _santa['revit_hwnd'] = rh
        win.Left = _santa['x0']
        win.Top = _santa['y']
        win.SourceInitialized += lambda s, e: (_click_through(s), _set_owner(s, rh))
        win.Show()
        _santa['win'] = win
        _santa['logged'] = False
        _santa['t0'] = datetime.datetime.now()
        try:
            AppDomain.CurrentDomain.SetData(WIN_KEY, win)
        except Exception:
            pass
        tm = _santa['timer']
        if tm is None:
            tm = _new_timer(30)          # db 15.12.2026: WPF ждёт TimeSpan, WinForms — int
            tm.add_Tick(_santa_tick)
            _santa['timer'] = tm
        tm.Start()
    except Exception:
        _log('Дед Мороз: ' + traceback.format_exc())


# ------------------------------------------------------------------ статус
def status_text():
    """Текст статуса для кнопки «Гирлянда» и для файла диагностики."""
    try:
        alive = _alive()
        return (u'Гирлянда: %s\n'
                u'версия: %s\n'
                u'режим в настройках: %s\n'
                u'таймеры живые: %s\n'
                u'миганий: %d\n'
                u'вкладка XYZ: панелей %d, активна %s\n'
                u'картинки: %s\n'
                u'Дед Мороз: раз в %d с, только на активной вкладке XYZ\n'
                u'лог: %s\n'
                u'проверено: %s'
                % (u'включена' if alive else u'выключена',
                   VERSION,
                   _mode(),
                   u'да' if alive else u'нет',
                   _state.get('n', 0),
                   len(_panels()),
                   u'да' if _xyz_tab_active() else u'нет',
                   HERE,
                   SANTA_EVERY_S,
                   LOG,
                   datetime.datetime.now().strftime('%d.%m.%Y %H:%M:%S')))
    except Exception:
        return u'Гирлянда: состояние неизвестно'


# ------------------------------------------------------------------ watchdog
def _watch(*args):
    """Сторож каждые WATCH_S секунд: чинит таймеры, фон панелей и реакцию на настройку.

    Без него оформление пропадало навсегда: таймер мигания умирал (перестроение ленты,
    смена темы), а настройка newyear=off/on пересматривалась только при старте Revit.
    """
    try:
        _state['watch'] = _state.get('watch', 0) + 1
        if not is_on():
            if _alive():
                _log('watch: настройка newyear = off — останавливаю')
                stop()
                _status(u'Гирлянда выключена настройкой (newyear = off).')
            return
        if not _alive():
            _log('watch: таймеры не работают — перезапускаю')
            start()
            return
        if _xyz_tab_active():
            _apply(_state.get('brush'), _state.get('title'))
        if _state['watch'] % 5 == 0:
            _status(status_text())
    except Exception:
        _log('watch: ' + traceback.format_exc())


def _start_watch():
    _stop_watch()
    try:
        tm = _new_timer(int(WATCH_S * 1000))
        tm.add_Tick(_watch)
        tm.Start()
        AppDomain.CurrentDomain.SetData(WATCH_KEY, tm)
    except Exception:
        _log('watch start: ' + traceback.format_exc())


# ------------------------------------------------------------------ старт
def _new_timer(interval):
    """Таймер: WinForms (цикл Revit крутит их ровно); WPF-диспетчер Revit кормит
    DispatcherTimer неровно — мигание ревалось и подвисало. Нет WinForms — откат на WPF.
    db 15.12.2026: WinForms-таймеру Interval — int (мс), WPF DispatcherTimer — TimeSpan.
    Раньше обоим давали int → «expected TimeSpan, got int» → гирлянда не стартовала."""
    if WinFormsTimer is not None:
        tm = WinFormsTimer()
        tm.Interval = int(interval)
        return tm
    tm = DispatcherTimer()
    tm.Interval = TimeSpan.FromMilliseconds(int(interval))
    return tm


def start(force=False):
    """Включить оформление. force=True — включить, даже если выключено настройкой."""
    _stop_watch()        # старый сторож — иначе он успеет перезапустить таймеры, которые мы сейчас гасим
    stop()
    if not (force or is_on()):
        _log('off (season/setting)')
        _status(u'Гирлянда выключена настройкой (newyear = off).')
        return False
    try:
        brushes = [_brush(os.path.join(HERE, 'ny_body_A.png')),
                   _brush(os.path.join(HERE, 'ny_body_B.png'))]
        title = _brush(os.path.join(HERE, 'ny_title_trees.png'))
        _state['brush'] = brushes[0]
        _state['title'] = title
        _state['n'] = 0
        _state['watch'] = 0
        _state['started'] = datetime.datetime.now()

        def blink(*args):
            try:
                rib = ComponentManager.Ribbon
                if rib is None:
                    return
                if rib.ActiveTab is None or rib.ActiveTab.Id != TAB_ID:
                    return          # вкладка не активна — ленту не дёргаем
                now = datetime.datetime.now()
                dt = (now - state['last']).total_seconds() if state.get('last') else 0.0
                state['last'] = now
                state['i'] ^= 1
                b = brushes[state['i']]
                _state['brush'] = b
                for p in _panels():
                    p.CustomPanelBackground = b
                    if p.CustomPanelTitleBarBackground is not title:
                        p.CustomPanelTitleBarBackground = title
                work = (datetime.datetime.now() - now).total_seconds()
                state['n'] = state.get('n', 0) + 1
                _state['n'] = state['n']
                if state['n'] % 10 == 0:
                    _log('blink x%d dt=%.2f work=%.3f' % (state['n'], dt, work))
            except Exception:
                _log('blink: ' + traceback.format_exc())

        state = {'i': 0, 'n': 0, 'last': None}

        t1 = _new_timer(int(BLINK_S * 1000))
        t1.add_Tick(blink)
        t1.Start()
        t2 = _new_timer(int(SANTA_EVERY_S * 1000))
        t2.add_Tick(fly_santa)
        t2.Start()
        lst = ArrayList()
        lst.Add(t1)
        lst.Add(t2)
        AppDomain.CurrentDomain.SetData(KEY, lst)
        # фон ставим сразу, даже если вкладка XYZ сейчас не активна — чтобы к моменту
        # открытия вкладки оформление уже было видно
        _apply(brushes[0], title)
        blink()
        _mark_tab()
        _start_watch()
        _log('started (v%s, режим %s)' % (VERSION, _mode()))
        _status(status_text())
        return True
    except Exception:
        _log('start: ' + traceback.format_exc())
        _status(u'Гирлянда НЕ запустилась:\n' + traceback.format_exc())
        return False


def toggle():
    """Кнопка «Гирлянда»: включить/выключить оформление. True — включено."""
    try:
        import xyz_settings
        mode = _mode()
        if mode == 'off':
            xyz_settings.set('newyear', 'on')
            ok = start()
            _log('toggle: включено кнопкой')
            return bool(ok)
        xyz_settings.set('newyear', 'off')
        _stop_watch()
        stop()
        _log('toggle: выключено кнопкой')
        _status(u'Гирлянда выключена по кнопке (newyear = off).')
        return False
    except Exception:
        _log('toggle: ' + traceback.format_exc())
        _status(u'Гирлянда: сбой переключения:\n' + traceback.format_exc())
        return False
