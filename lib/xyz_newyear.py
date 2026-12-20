# -*- coding: utf-8 -*-
"""XYZ. Гирлянда и сани переключаются вместе. Модуль работает в UI-потоке Revit."""
import os, datetime, traceback, clr
for assembly in ('WindowsBase','PresentationCore','PresentationFramework','AdWindows'):
    clr.AddReference(assembly)
from System import AppDomain, TimeSpan
from System.Collections import ArrayList
from System.Diagnostics import Stopwatch
from System.IO import FileStream, FileMode, FileAccess, FileShare
from System.Windows import Rect, Point, PresentationSource, Duration
from System.Windows.Controls import Image, Canvas
from System.Windows.Controls.Primitives import Popup, PlacementMode
from System.Windows.Media import (ImageBrush, TileMode, BrushMappingMode, AlignmentX,
                                  AlignmentY, Stretch, TranslateTransform)
from System.Windows.Media.Imaging import BitmapImage, BitmapCacheOption
from System.Windows.Media.Animation import DoubleAnimation
from System.Windows.Threading import DispatcherTimer, DispatcherPriority
from Autodesk.Windows import ComponentManager
import xyz_settings

HERE=os.path.join(os.path.dirname(os.path.abspath(__file__)),'ny')
TAB_ID=u'XYZ'
KEY='db_newyear_timers'
WATCH_KEY='db_newyear_watch'
WIN_KEY='db_newyear_santa_win'
VERSION=u'2.2 / 18.12.2026'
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
    items=ad.GetData(KEY)
    return bool(items is not None and items.Count and all(_timer_on(t) for t in items))

def _close():
    pop=ad.GetData(WIN_KEY)
    if pop is None:return
    ad.SetData(WIN_KEY,None)
    try:
        if isinstance(pop,Popup):
            pop.IsOpen=False
            pop.Child=None
            pop.PlacementTarget=None
        else:pop.Close()
    except Exception:_log(u'Остановка пролёта: '+traceback.format_exc())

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
    width=rib.ActualWidth
    img=Image()
    img.Source=_state['santa']
    img.Width=152.
    img.Height=39.
    img.IsHitTestVisible=False
    surface=Canvas()
    surface.Width=width
    surface.Height=img.Height
    surface.ClipToBounds=True
    surface.IsHitTestVisible=False
    surface.Children.Add(img)
    motion=TranslateTransform(-img.Width,0.)
    img.RenderTransform=motion
    pop=Popup()
    pop.PlacementTarget=rib
    pop.Placement=PlacementMode.Relative
    pop.VerticalOffset=0.
    pop.HorizontalOffset=0.
    pop.AllowsTransparency=True
    pop.IsHitTestVisible=False
    pop.Focusable=False
    pop.StaysOpen=True
    pop.Child=surface
    ad.SetData(WIN_KEY,pop)
    try:
        pop.IsOpen=True
        motion.BeginAnimation(TranslateTransform.XProperty,
             DoubleAnimation(-img.Width,width,Duration(TimeSpan.FromSeconds(SANTA_FLIGHT_S))))
        if not pop.IsOpen:raise ValueError('Popup failed to open')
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

        pop=ad.GetData(WIN_KEY)
        if pop is not None:
            elapsed=now-_state['flight']
            if not visible or elapsed>=SANTA_FLIGHT_S or not pop.IsOpen or src!=_state['source'] or abs(rib.ActualWidth-pop.Child.Width)>2.:
                _close()
                if elapsed<2.:_state['next_flight']=now+1.
            elif not _state['proof'] and elapsed>=1.:
                child=pop.Child.Children[0]
                x=child.RenderTransform.X
                if child.IsVisible and 0<x<pop.Child.ActualWidth:
                    _state['proof']=True
                    _log(u'Дед Мороз · в кадре x=%.1f, размер %.0f × %.0f'%(x,child.ActualWidth,child.ActualHeight))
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
    if not (force or is_on()):return False
    try:
        _state.update(brushes=[_brush(os.path.join(HERE,'ny_body_'+s+'.png')) for s in ('A','B')],
                      title=_brush(os.path.join(HERE,'ny_title_trees.png')),
                      santa=_bitmap(os.path.join(HERE,'ny_santa@2x.png')),
                      n=0,count=0,blink=0.,next_flight=0.,check=_now()+2.,status=0.)
        tm=DispatcherTimer(DispatcherPriority.Background)
        tm.Interval=TimeSpan.FromMilliseconds(250)
        tm.add_Tick(_tick)
        items=ArrayList()
        items.Add(tm)
        ad.SetData(KEY,items)
        tm.Start()
        _apply(_state['brushes'][0],_state['title'])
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

