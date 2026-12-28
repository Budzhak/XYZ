# -*- coding: utf-8 -*-
"""XYZ. Гирлянда и сани переключаются вместе. Модуль работает в UI-потоке Revit."""
import os, datetime, traceback, clr
for assembly in ('WindowsBase','PresentationCore','PresentationFramework','AdWindows'):
    clr.AddReference(assembly)
from System import AppDomain, TimeSpan
from System.Collections import ArrayList
from System.Diagnostics import Stopwatch
from System.IO import FileStream, FileMode, FileAccess, FileShare
from System.Windows import Rect, Point, PresentationSource, Duration, Visibility
from System.Windows.Documents import Adorner, AdornerLayer
from System.Windows.Media import (DrawingBrush, DrawingGroup, SolidColorBrush, Color,
                                  Pen, RectangleGeometry, VisualTreeHelper)
try:
    clr.AddReference('RevitAPIUI')
    from Autodesk.Revit.UI import UIThemeManager, UITheme
except (ImportError, IOError):
    UIThemeManager = None
from System.Windows.Media import (ImageBrush, TileMode, BrushMappingMode, AlignmentX,
                                  AlignmentY, Stretch, TranslateTransform)
from System.Windows.Media.Imaging import BitmapImage, BitmapCacheOption
from System.Windows.Media.Animation import DoubleAnimation, FillBehavior
from System.Windows.Threading import DispatcherTimer, DispatcherPriority
from Autodesk.Windows import ComponentManager
import xyz_settings

HERE=os.path.join(os.path.dirname(os.path.abspath(__file__)),'ny')
TAB_ID=u'XYZ'
KEY='db_newyear_timers'
WATCH_KEY='db_newyear_watch'
WIN_KEY='db_newyear_santa_win'
ICONS_KEY='db_newyear_icon_sources'
VERSION=u'2.4 / 21.12.2026'
SANTA_EVERY_S=60
SANTA_FLIGHT_S=8.
BLINK_S=1.
LOG_MAX=400000
PYREVIT_DIR=os.path.join(os.environ['APPDATA'],'pyRevit')
LOG=os.path.join(PYREVIT_DIR,'zb_newyear.log')
STATUS=os.path.join(PYREVIT_DIR,'zb_newyear_status.txt')
ad=AppDomain.CurrentDomain
_state={}
def _now():
    return float(Stopwatch.GetTimestamp())/Stopwatch.Frequency
def _mode():
    return xyz_settings.get('newyear') or 'auto'
def is_on(today=None):
    return _mode()!='off'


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


def _dark_theme():
    if UIThemeManager is not None:
        try:
            return UIThemeManager.CurrentTheme == UITheme.Dark
        except Exception:
            return _state.get('dark', False)
    return False


def _color(rgb):
    return SolidColorBrush(Color.FromRgb(*rgb))


def _night_brush(phase, title=False):
    """Тёмная подложка. Цветные лампы только у верхнего края кнопок."""
    w, h = 240., 20. if title else 160.
    bounds = Rect(0., 0., w, h)
    drawing = DrawingGroup()
    dc = drawing.Open()
    try:
        dc.DrawRectangle(_color((34, 43, 55) if title else (43, 54, 68)), None, bounds)
        if title:
            snow = _color((67, 87, 104))
            for x, y in ((12, 6), (29, 15), (207, 9), (227, 5)):
                dc.DrawEllipse(snow, None, Point(x, y), 1., 1.)
        else:
            wire = Pen(_color((109, 162, 139)), 1.)
            colors = [(255, 104, 96), (255, 207, 91), (94, 232, 174),
                      (135, 200, 255), (214, 147, 254)]
            last = Point(0., 1.)
            for i in range(12):
                x = i * 20. + 10.
                y = (3., 4., 3., 1.)[i % 4]
                node = Point(x, y)
                dc.DrawLine(wire, last, node)
                dc.DrawLine(wire, node, Point(x, y+2.))
                last = node
                rgb = colors[i % len(colors)]
                lit = i % 2 == phase
                if not lit:
                    rgb = tuple((v+45)//2 for v in rgb)
                dc.DrawEllipse(_color(rgb), None, Point(x, y+3.), 1.8, 2.4)
                if lit:
                    dc.DrawEllipse(_color((255, 248, 213)), None, Point(x, y+2.5), .7, .9)
            dc.DrawLine(wire, last, Point(w, 1.))
            flake = Pen(_color((63, 81, 99)), .9)
            for x, y in ((24, 16), (87, 30), (159, 14), (207, 35)):
                for dx, dy in ((3., 0.), (1.5, 2.6), (-1.5, 2.6)):
                    dc.DrawLine(flake, Point(x-dx, y-dy), Point(x+dx, y+dy))
    finally:
        dc.Close()
    brush = DrawingBrush(drawing)
    brush.TileMode = TileMode.Tile
    brush.ViewportUnits = BrushMappingMode.Absolute
    brush.Viewport = bounds
    brush.Freeze()
    return brush


def _outlined(source):
    """Тонкая светлая кромка по альфа-каналу сохраняет цвета команд XYZ."""
    from System.Windows.Media import DrawingVisual, PixelFormats
    from System.Windows.Media.Imaging import RenderTargetBitmap
    w, h = source.Width, source.Height
    visual = DrawingVisual()
    dc = visual.RenderOpen()
    try:
        border = _color((225, 238, 246))
        mask = ImageBrush(source)
        for dx, dy in ((-.8, 0.), (.8, 0.), (0., -.8), (0., .8)):
            dc.PushTransform(TranslateTransform(dx, dy))
            dc.PushOpacityMask(mask)
            dc.DrawRectangle(border, None, Rect(0., 0., w, h))
            dc.Pop()
            dc.Pop()
        dc.DrawImage(source, Rect(0., 0., w, h))
    finally:
        dc.Close()
    output = RenderTargetBitmap(source.PixelWidth, source.PixelHeight,
                                source.DpiX, source.DpiY, PixelFormats.Pbgra32)
    output.Render(visual)
    output.Freeze()
    return output


def _buttons(items):
    for item in items:
        yield item
        children = getattr(item, 'Items', None)
        if children is not None:
            for child in _buttons(children):
                yield child


def _icon_contrast(dark):
    # Ссылки на исходники остаются доступны после Reload в другом движке.
    from System.Windows.Media.Imaging import BitmapSource
    originals = ad.GetData(ICONS_KEY)
    if not dark:
        if originals is not None:
            for entry in originals:
                item, prop, original, decorated = entry
                try:
                    if getattr(item, prop) == decorated:
                        setattr(item, prop, original)
                except Exception:
                    _log(u'Восстановление значка: ' + traceback.format_exc())
            ad.SetData(ICONS_KEY, None)
        return
    if originals is None:
        originals = ArrayList()
        ad.SetData(ICONS_KEY, originals)
    known = set(entry[3] for entry in originals)
    for panel in _panels():
        source = getattr(panel, 'Source', None)
        if source is None:
            continue
        for item in _buttons(source.Items):
            for prop in ('Image', 'LargeImage'):
                image = getattr(item, prop, None)
                if not isinstance(image, BitmapSource) or image in known:
                    continue
                try:
                    decorated = _outlined(image)
                    setattr(item, prop, decorated)
                    entry = ArrayList()
                    for value in (item, prop, image, decorated):
                        entry.Add(value)
                    originals.Add(entry)
                    known.add(decorated)
                except Exception:
                    _log(u'Контраст значка: ' + traceback.format_exc())


def _refresh_ribbon_icons():
    # Гирлянда обводит исходные значки. При выключении возвращаем текущую тему.
    try:
        refresh = ad.GetData('XYZ.Ribbon.Theme.Refresh')
        if refresh is not None:
            refresh()
    except Exception:
        _log(u'Тема значков XYZ · ' + traceback.format_exc())


def _sync_theme():
    dark = _dark_theme()
    if dark == _state.get('dark'):
        return
    if dark:
        brushes = [_night_brush(0), _night_brush(1)]
        title = _night_brush(0, title=True)
    else:
        brushes = [_brush(os.path.join(HERE, 'ny_body_' + s + '.png')) for s in ('A','B')]
        title = _brush(os.path.join(HERE, 'ny_title_trees.png'))
    _state.update(dark=dark, brushes=brushes, title=title)
    _apply(brushes[0], title)
    if not dark:
        _icon_contrast(False)
    _log(u'Тема XYZ: ' + (u'тёмная' if dark else u'светлая'))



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
    items=ad.GetData(KEY)
    return bool(items is not None and items.Count and all(_timer_on(t) for t in items))

class SleighAdorner(Adorner):
    """Рисуем в координатах самой ленты, включая её масштаб Windows."""
    def __init__(self, ribbon):
        Adorner.__init__(self, ribbon)
        self.IsHitTestVisible = False
        self.Focusable = False
        self.render_failed = False
        self.bitmap = _state['santa']
        self.motion = TranslateTransform(-152., 0.)

    def OnRender(self, dc):
        # OnRender вызывается самим WPF, за пределами обработчика таймера.
        try:
            size = self.AdornedElement.RenderSize
            dc.PushClip(RectangleGeometry(Rect(0., 0., size.Width, size.Height)))
            try:
                dc.PushTransform(self.motion)
                try:
                    dc.DrawImage(self.bitmap, Rect(0., 0., 152., 39.))
                finally:
                    dc.Pop()
            finally:
                dc.Pop()
        except Exception:
            self.render_failed = True


def _close():
    flight = ad.GetData(WIN_KEY)
    if flight is None:
        return
    ad.SetData(WIN_KEY, None)
    try:
        if isinstance(flight, Adorner):
            flight.Visibility = Visibility.Collapsed
            layer = VisualTreeHelper.GetParent(flight)
            if isinstance(layer, AdornerLayer):
                layer.Remove(flight)
            motion = getattr(flight, 'motion', None)
            if motion is not None:
                motion.BeginAnimation(TranslateTransform.XProperty, None)
        elif hasattr(flight, 'IsOpen'):
            # Первый Reload с предыдущей версии мог застать открытый Popup.
            flight.IsOpen = False
            flight.Child = None
            flight.PlacementTarget = None
        else:
            flight.Close()
    except Exception:
        _log(u'Остановка пролёта: ' + traceback.format_exc())


def stop():
    # Новая команда может исполняться в другом движке IronPython.
    # Храним только CLR-объекты, в том числе таймеры прежней версии.
    old=ad.GetData(KEY)
    watch=ad.GetData(WATCH_KEY)
    ad.SetData(KEY,None)
    ad.SetData(WATCH_KEY,None)
    for tm in (list(old) if old is not None else [])+([watch] if watch is not None else []):
        try:
            tm.Stop()
            if hasattr(tm,'Dispose'):tm.Dispose()
        except Exception:_log(u'Остановка таймера: '+traceback.format_exc())
    _close()
    _icon_contrast(False)
    _refresh_ribbon_icons()
    _state.clear()
    for p in _panels():
        p.CustomPanelBackground=None
        p.CustomPanelTitleBarBackground=None
    t=_xyz_tab()
    if t is not None:
        t.Title=(t.Title or TAB_ID).replace(u' \U0001F384',u'')
    _status(u'Гирлянда и Дед Мороз выключены.')
    _log(u'OFF · оформление снято')

def fly_santa(*args):
    rib=ComponentManager.Ribbon
    if not _alive() or not _xyz_tab_active() or not rib.IsVisible:return False
    if ad.GetData(WIN_KEY) is not None:return False
    if PresentationSource.FromVisual(rib) is None or rib.ActualWidth<150 or rib.ActualHeight<25:return False
    width = rib.ActualWidth
    layer = AdornerLayer.GetAdornerLayer(rib)
    if layer is None:
        return False
    flight = SleighAdorner(rib)
    ad.SetData(WIN_KEY, flight)
    try:
        layer.Add(flight)
        run = DoubleAnimation(-152., width, Duration(TimeSpan.FromSeconds(SANTA_FLIGHT_S)))
        # По истечении времени WPF сам возвращает сани за левую границу
        # даже при задержке тика из-за занятого UI-потока.
        run.FillBehavior = FillBehavior.Stop
        flight.motion.BeginAnimation(TranslateTransform.XProperty, run)
        _state['width'] = width
    except Exception:
        _close()
        raise

    _state.update(flight=_now(),next_flight=_now()+SANTA_EVERY_S,proof=False,
                  count=_state['count']+1,source=PresentationSource.FromVisual(rib))
    _log(u'Дед Мороз · старт %d · ширина %.0f'%(_state['count'],width))
    return True

def status_text():
    return (u'Гирлянда %s · v%s\nПанелей %d · вкладка XYZ %s\nМиганий %d · пролётов %d · интервал %d с\n%s'%
            (u'включена' if _alive() else u'выключена',VERSION,len(_panels()),
             u'активна' if _xyz_tab_active() else u'неактивна',_state.get('n',0),
             _state.get('count',0),SANTA_EVERY_S,datetime.datetime.now().strftime('%d.%m.%Y %H:%M:%S')))

def _tick(sender,event):
    items=ad.GetData(KEY)
    if items is None or not items.Contains(sender):return
    try:
        now=_now()
        if now>=_state['check']:
            _state['check']=now+2.
            if not is_on():
                stop()
                return
        _sync_theme()
        tab=_xyz_tab()
        if tab is not None and u'\U0001F384' not in (tab.Title or u''):
            tab.Title=(tab.Title or TAB_ID)+u' \U0001F384'
        rib=ComponentManager.Ribbon
        visible=bool(tab is not None and _xyz_tab_active() and rib.IsVisible and rib.ActualWidth>=150 and rib.ActualHeight>=25)
        if visible:
            src=PresentationSource.FromVisual(rib)
            visible=bool(src is not None and src.CompositionTarget is not None)
            if visible:
                from System.Windows import Window,WindowState
                owner=Window.GetWindow(rib)
                if owner is not None and (owner.WindowState==WindowState.Minimized or not owner.IsActive):visible=False

        flight = ad.GetData(WIN_KEY)
        if flight is not None:
            if flight.render_failed:
                _close()
                _state['next_flight'] = float('inf')
                _log(u'Ошибка отрисовки. Пролёты отключены до следующего включения.')
                return
            elapsed = now - _state['flight']
            if (not visible or elapsed >= SANTA_FLIGHT_S or src != _state['source']
                    or abs(rib.ActualWidth - _state['width']) > 2.
                    or VisualTreeHelper.GetParent(flight) is None):
                _close()
                _log(u'Дед Мороз · слой снят через %.1f с' % elapsed)
            elif not _state['proof'] and elapsed >= 1.:
                x = flight.motion.X
                if flight.IsVisible and 0 < x < rib.ActualWidth:
                    _state['proof'] = True
                    _log(u'Дед Мороз · внутри ленты x=%.1f' % x)

        if visible and _state['dark'] and not _state.get('icons_visible'):
            _icon_contrast(True)
        _state['icons_visible'] = visible and _state['dark']
        if visible and now>=_state['blink']:
            _state['n']+=1
            _apply(_state['brushes'][_state['n']%2],_state['title'])
            _state['blink']=now+BLINK_S-.03
        if visible and now>=_state['next_flight'] and ad.GetData(WIN_KEY) is None:
            _state['next_flight']=now+5.
            fly_santa()
        if now>=_state['status']:
            _status(status_text())
            _state['status']=now+10.
    except Exception:
        if _now()>=_state.get('retry_log',0.):
            _state['retry_log']=_now()+30.
            _log(u'Ошибка оформления: '+traceback.format_exc())

def start(force=False):
    stop()
    # При переходе со старого XYZ его startup.py мог поставить Reload в очередь.
    if ad.GetData('xyz_reload_pending_v1'):
        _log(u'Оформление отложено до завершения старой перезагрузки.')
        return False
    if not (force or is_on()):return False
    try:
        _state.update(santa=_bitmap(os.path.join(HERE,'ny_santa@2x.png')),
                      n=0,count=0,blink=0.,next_flight=0.,check=_now()+2.,status=0.)
        _sync_theme()

        tm=DispatcherTimer(DispatcherPriority.Background)
        tm.Interval=TimeSpan.FromMilliseconds(250)
        tm.add_Tick(_tick)
        items=ArrayList()
        items.Add(tm)
        ad.SetData(KEY,items)
        _refresh_ribbon_icons()
        tm.Start()
        _log(u'ON · '+VERSION)
        _tick(tm,None)
        return True
    except Exception:
        reason=traceback.format_exc()
        stop()
        _log(u'Запуск: '+reason)
        raise

def toggle():
    enabled=not _alive()
    old=_mode()
    xyz_settings.set('newyear','on' if enabled else 'off')
    try:
        if enabled:return start()
        stop()
        return False
    except Exception:
        xyz_settings.set('newyear',old)
        raise

