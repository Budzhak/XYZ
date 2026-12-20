# -*- coding: utf-8 -*-
"""Состояние клавиши Shift внутри Revit (db, 20.12.2026).

Зачем: «Марка с выноской» - при Shift+клике по кнопке ленты окно длины выноски
спрашивать нельзя.

ГЛАВНЫЙ источник - родной флаг pyRevit: EXEC_PARAMS.config_mode (True при
Shift+клике по кнопке). Проверено 20.12.2026: при Shift+клике pyrevit=T, а
все источники чтения клавиатуры молчат - Revit модификатор не отдаёт.

Почему раньше не ловилось: читался ОДИН источник - GetAsyncKeyState. Когда
ctypes доступен (он доступен), он возвращает True/False, а не None, поэтому
запасной ход (Control.ModifierKeys) не выполнялся ВООБЩЕ - Shift читался
только одним способом, и окно длины спрашивалось всегда.

Запасные источники (если флаг pyRevit почему-то не сработает):
  * GetAsyncKeyState    - физическое состояние клавиши, глобальное;
  * GetKeyState         - логическое состояние;
  * Control.ModifierKeys- WinForms, работает на UI-потоке;
  * Keyboard.Modifiers  - WPF.

Плюс «защёлка»: фоновый поток (start_watcher, стартует при загрузке
расширения) следит за Shift и запоминает момент нажатия - если Shift
отпустили между кликом и стартом команды, защёлка ещё сработает
(LATCH_WINDOW с). Для второго клика защёлка НЕ используется - там нужен
живой статус клавиши, иначе Shift поймается случайно.

Состояние - общее для всего Revit (AppDomain): модуль перечитывается при
Reload и при каждом запуске скрипта, состояние должно быть одно.

Журнал отладки: %LOCALAPPDATA%\\Temp\\xyz_shift_probe.log
"""
import os
import time

LATCH_WINDOW = 1.2     # с, «защёлка»: Shift был нажат совсем недавно
POLL = 0.01            # с, шаг фонового потока

VK_SHIFT = 0x10

_STATE_KEY = 'xyz_shift_state'

_LOCAL = {
    'down': False,      # фоновый поток видел Shift
    'last_down': 0.0,   # когда (time.time())
    'watcher': False,   # фоновый поток запущен
    'stop': {'flag': False},   # флаг остановки СВОЕГО потока
    'samples': 0,       # сколько раз опросили состояние
    'hits': 0,          # сколько раз видели Shift
    'async_hits': 0,    # сколько раз GetAsyncKeyState показал Shift
}


def _state():
    """Общее состояние (AppDomain) - переживает перезагрузку модуля."""
    try:
        from System import AppDomain
        st = AppDomain.CurrentDomain.GetData(_STATE_KEY)
        if st is not None:
            return st
    except Exception:
        pass
    return _LOCAL


def _probe_path():
    base = os.environ.get('LOCALAPPDATA', '')
    if base:
        return os.path.join(base, 'Temp', 'xyz_shift_probe.log')
    return os.path.join(os.environ.get('TEMP', '.'), 'xyz_shift_probe.log')


# ------------------------------------------------------------------
# Источники
# ------------------------------------------------------------------

def _src_async():
    """GetAsyncKeyState - физическое состояние клавиши, глобальное."""
    try:
        import ctypes
        v = ctypes.windll.user32.GetAsyncKeyState(VK_SHIFT)
        try:
            v = int(v)
        except Exception:
            v = -1
        return ('async', bool(v & 0x8000), v)
    except Exception as ex:
        return ('async', None, repr(ex))


def _src_keystate():
    """GetKeyState - логическое состояние, точное для UI-потока Revit."""
    try:
        import ctypes
        v = int(ctypes.windll.user32.GetKeyState(VK_SHIFT))
        return ('keystate', bool(v & 0x8000), v)
    except Exception as ex:
        return ('keystate', None, repr(ex))


def _src_winforms():
    """WinForms Control.ModifierKeys - только на UI-потоке."""
    try:
        from System.Windows.Forms import Control, Keys
        v = int(Control.ModifierKeys)
        return ('winforms', bool(v & int(Keys.Shift)), v)
    except Exception as ex:
        return ('winforms', None, repr(ex))


def _src_wpf():
    """WPF Keyboard.Modifiers - пока Revit активен."""
    try:
        from System.Windows.Input import Keyboard, ModifierKeys
        v = int(Keyboard.Modifiers)
        return ('wpf', bool(v & int(ModifierKeys.Shift)), v)
    except Exception as ex:
        return ('wpf', None, repr(ex))


def _src_pyrevit():
    """Родной флаг pyRevit: Shift+клик по кнопке (config mode).

    pyRevit ловит модификатор в момент клика по кнопке ленты сам и кладёт
    его в EXEC_PARAMS.config_mode. Это главный и самый надёжный источник:
    он приходит из самого pyRevit, а не из чтения клавиатуры.
    """
    try:
        from pyrevit import EXEC_PARAMS
        v = bool(EXEC_PARAMS.config_mode)
        return ('pyrevit', v, int(v))
    except Exception as ex:
        return ('pyrevit', None, repr(ex))


def _fmt(vals):
    out = []
    for name, val, raw in vals:
        out.append(u'%s=%s(%s)' % (name, {True: 'T', False: 'F', None: '?'}[val], raw))
    return u','.join(out)


def _probe(tag, vals):
    """Записать в журнал, что увидели на источниках."""
    try:
        import io
        st = _state()
        t = time.time()
        age = (t - st['last_down']) if st['last_down'] else -1.0
        line = (u'%s t=%.3f src=[%s] last_down_age=%.3f watcher=%s samples=%s hits=%s async_hits=%s'
                % (tag, t, _fmt(vals), age, st['watcher'], st['samples'],
                   st['hits'], st['async_hits']))
        with io.open(_probe_path(), 'a', encoding='utf-8') as f:
            f.write(line + u'\n')
    except Exception:
        pass


# ------------------------------------------------------------------
# Публичное
# ------------------------------------------------------------------

def keyboard_sources():
    """Источники чтения клавиатуры: [(имя, True/False/None, значение)]."""
    return [_src_async(), _src_keystate(), _src_winforms(), _src_wpf()]


def sources():
    """Все источники, включая родной флаг pyRevit (Shift+клик по кнопке)."""
    return [_src_pyrevit()] + keyboard_sources()


def live():
    """Shift нажат прямо сейчас - только клавиатура (дешёвые источники,
    безопасные из фонового потока)."""
    st = _state()
    for name, val, raw in (_src_async(), _src_keystate()):
        if val:
            st['hits'] += 1
            if name == 'async':
                st['async_hits'] += 1
            st['last_down'] = time.time()
            return True
    return False


def now():
    """Shift нажат прямо сейчас - только клавиатура (без флага pyRevit:
    config_mode относится к клику по кнопке, а не к клику в виде)."""
    st = _state()
    for name, val, raw in keyboard_sources():
        if val:
            st['hits'] += 1
            st['last_down'] = time.time()
            return True
    return False


def down(latch=True, probe=False):
    """Shift нажат (или был нажат только что).

    latch - учитывать «защёлку»: Shift был нажат фоновым потоком
    не позже LATCH_WINDOW с назад (db отпустил Shift между кликом и стартом
    команды).
    """
    st = _state()
    vals = sources()
    hit = False
    for name, val, raw in vals:
        if val:
            hit = True
            st['hits'] += 1
            st['last_down'] = time.time()
            break
    if not hit and latch and st['down']:
        hit = (time.time() - st['last_down']) <= LATCH_WINDOW
    if probe:
        _probe(u'down', vals)
    return hit


def _watch_loop(st, stop):
    while not stop['flag']:
        try:
            if live():
                st['down'] = True
            elif st['down'] and (time.time() - st['last_down']) > LATCH_WINDOW:
                st['down'] = False
            st['samples'] += 1
        except Exception:
            pass
        time.sleep(POLL)


def start_watcher():
    """Фоновый поток: следит за Shift, чтобы поймать момент нажатия.

    Состояние кладём в AppDomain - модуль может перечитаться при Reload,
    а состояние должно остаться общим.
    """
    st = _state()
    if st['watcher'] and not st['stop']['flag']:
        return u'already'
    # прежний поток остановлен - свой флаг остановки у каждого потока свой
    stop = {'flag': False}
    st['stop'] = stop
    st['down'] = False
    st['last_down'] = 0.0
    try:
        from System import AppDomain
        AppDomain.CurrentDomain.SetData(_STATE_KEY, st)
    except Exception:
        pass
    try:
        import threading
        t = threading.Thread(target=_watch_loop, args=(st, stop))
        t.daemon = True
        t.start()
        st['watcher'] = True
        return u'started'
    except Exception as ex:
        return u'failed: %r' % (ex,)


def stop_watcher():
    """Остановить фоновый поток (при Reload - чтобы не плодить потоки)."""
    st = _state()
    try:
        st['stop']['flag'] = True
    except Exception:
        pass
    return u'stopped'
