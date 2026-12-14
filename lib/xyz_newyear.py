# -*- coding: utf-8 -*-
"""Новогоднее оформление вкладки XYZ (db, 07.11.2026).

Значки не трогаем — украшаем сами панели:
  * фон панелей: гирлянда по верхнему краю, снежинки, сугроб внизу (lib/ny/ny_body_A.png / _B.png,
    240×160 — выше панели, поэтому по вертикали не повторяется); ёлочки — в полосе названий (ny_title_trees.png);
  * гирлянда мигает: картинки A и B меняются раз в BLINK_S секунд (одна замена кисти на панель — Revit не тормозит);
  * раз в SANTA_EVERY_S секунд, если открыта вкладка XYZ, над лентой пролетает Дед Мороз на санях
    (прозрачное окно поверх ленты, щелчки проходят сквозь него, ~5 с).
Включается сразу у всех (db 14.12.2026): режим 'auto' больше не ждёт 15.12.
xyz_settings 'newyear': 'auto' (по умолчанию — включено) | 'on' | 'off'.
Мигание: таймер 1 с на UI-потоке Revit (Dispatcher ленты), Background — не тормозит ленту.
Дед Мороз: раз в 60 с, летит 8 с над лентой — только когда активна открытая вкладка XYZ
  (db 14.12.2026): на других вкладках Дед Мороз не появляется и не летит поверх них;
  если переключили вкладку во время полёта — полёт прерывается.
Вызывается из startup.py: xyz_newyear.start(); при Reload старые таймеры останавливаются.
"""
import os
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
try:
    from System.Windows.Forms import Timer as WinFormsTimer
except Exception:
    WinFormsTimer = None

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ny')
TAB_ID = u'XYZ'
KEY = 'db_newyear_timers'
BLINK_S = 1.0
SANTA_EVERY_S = 60        # db 14.12.2026: Дед Мороз — каждую минуту (было 300 с)
SANTA_FLIGHT_S = 8.0
LOG = os.path.join(os.environ.get('TEMP', ''), 'zb_newyear.log')
STATUS = os.path.join(os.environ.get('TEMP', ''), 'zb_newyear_status.txt')


def _status(msg):
    """Диагностика для пользователя: что с гирляндой (файл можно прислать инженеру)."""
    paths = [STATUS]
    try:
        appdata = os.environ.get('APPDATA', '')
        if appdata:
            paths.append(os.path.join(appdata, 'pyRevit', 'zb_newyear_status.txt'))
    except Exception:
        pass
    for p in paths:
        try:
            import io
            with io.open(p, 'w', encoding='utf-8') as f:
                f.write(u'%s\n' % msg)
        except Exception:
            try:
                with open(p, 'w') as f:
                    f.write(u'%s\n' % msg)
            except Exception:
                pass


def _log(msg):
    try:
        import io
        with io.open(LOG, 'a', encoding='utf-8') as f:
            f.write(u'%s %s\n' % (datetime.datetime.now().strftime('%d.%m %H:%M:%S'), msg))
    except Exception:
        pass


def is_on(today=None):
    mode = 'auto'
    try:
        import xyz_settings
        mode = (xyz_settings.get('newyear') or 'auto')
    except Exception:
        pass
    if mode == 'off':
        return False
    # db 14.12.2026: 'auto' больше не ждёт 15.12 — включено сразу у всех.
    # 'off' в личных настройках по-прежнему выключает гирлянду.
    if mode == 'on':
        return True
    d = today or datetime.date.today()
    return True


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


def _panels():
    rib = ComponentManager.Ribbon
    if rib is None:
        return []
    for t in rib.Tabs:
        if t.Id == TAB_ID:
            return list(t.Panels)
    return []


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
    # окно Деда Мороза не в списке таймеров — закрываем иначе оно зависает на экране
    try:
        w = _santa.get('win')
        if w is not None:
            w.Close()
            _santa['win'] = None
        tm = _santa.get('timer')
        if tm is not None:
            tm.Stop()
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
        tm = _santa['timer']
        if tm is None:
            if WinFormsTimer is not None:
                tm = WinFormsTimer()
            else:
                tm = DispatcherTimer()
            tm.Interval = 30
            tm.add_Tick(_santa_tick)
            _santa['timer'] = tm
        tm.Start()
    except Exception:
        _log('Дед Мороз: ' + traceback.format_exc())


# ---------------------------------------------------------------- старт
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


def start(force=False):
    stop()
    if not (force or is_on()):
        _log('off (season/setting)')
        _status(u'Гирлянда выключена настройкой (newyear = off).')
        return False
    try:
        brushes = [_brush(os.path.join(HERE, 'ny_body_A.png')), _brush(os.path.join(HERE, 'ny_body_B.png'))]
        title = _brush(os.path.join(HERE, 'ny_title_trees.png'))
        state = {'i': 0}

        def _ui_dispatcher():
            """Диспетчер UI-потока Revit (лента). Таймеры живут на нём."""
            try:
                rib = ComponentManager.Ribbon
                if rib is not None:
                    return rib.Dispatcher
            except Exception:
                pass
            return Dispatcher.CurrentDispatcher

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
                for p in _panels():
                    p.CustomPanelBackground = b
                    if p.CustomPanelTitleBarBackground is not title:
                        p.CustomPanelTitleBarBackground = title
                work = (datetime.datetime.now() - now).total_seconds()
                state['n'] = state.get('n', 0) + 1
                if state['n'] % 10 == 0:
                    _log('blink x%d dt=%.2f work=%.3f' % (state['n'], dt, work))
            except Exception:
                _log('blink: ' + traceback.format_exc())

        # Таймеры — WinForms (цикл Revit крутит их ровно); WPF-диспетчер Revit
        # кормит DispatcherTimer неровно — мигание ревалось и подвисало.
        # Если System.Windows.Forms недоступен — откат на DispatcherTimer ленты.
        def _new_timer(interval):
            if WinFormsTimer is not None:
                tm = WinFormsTimer()
            else:
                tm = DispatcherTimer()
            tm.Interval = interval
            return tm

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
        blink()
        _mark_tab()
        _log('started')
        _status(u'Гирлянда включена.\n'
                u'таймер: %s\n'
                u'вкладка XYZ: %s, панелей: %d\n'
                u'картинки: %s\n'
                u'Дед Мороз: раз в %d с, только на активной вкладке XYZ'
                % ('WinForms' if WinFormsTimer is not None else 'WPF Dispatcher',
                   TAB_ID, len(_panels()), HERE, SANTA_EVERY_S))
        return True
    except Exception:
        _log('start: ' + traceback.format_exc())
        _status(u'Гирлянда НЕ запустилась:\n' + traceback.format_exc())
        return False
