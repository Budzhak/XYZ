# -*- coding: utf-8 -*-
"""Марка с выноской (db, 17.12.2026; правка 18.12.2026).

Марка — точка на элементе — сторона. Марка встаёт строго по оси от точки:
сверху/снизу или слева/справа. Длина выноски одна на всю команду (окно в начале),
действует до сброса двойным Esc. Shift+ЛКМ: длина выноски = расстояние между
точкой на элементе (первый клик) и позицией марки (второй клик).

Ставит марку движком «Сброс марок» (reset_tags): он снимает излом выноски и ставит
марку так, что выноска идёт в середину ближнего края марки (линия не залезает в текст)
и марка стоит по центру на оси элемента.

    import xyz_axis
    xyz_axis.place(doc, uidoc, tag, leader_xyz, u'up', 8.0)   # 8 мм на листе
"""
import os
import sys
import time

from Autodesk.Revit.DB import XYZ

FT_MM = 304.8
_ALIGN = None


def _idv(eid):
    try:
        return eid.Value
    except AttributeError:
        return eid.IntegerValue


def _ext_root():
    """Корень расширения (папка с XYZ.tab)."""
    try:
        import xyz_leader
        p = os.path.dirname(os.path.abspath(xyz_leader.__file__))
        r = os.path.dirname(p)
        if os.path.isdir(os.path.join(r, 'XYZ.tab')):
            return r
    except Exception:
        pass
    return os.path.join(os.environ.get('APPDATA', u'.'), 'pyRevit', 'Extensions', 'XYZ.extension')


def _align_path():
    """Папка кнопки «По красоте» — там reset_tags.py и stack_tags.py.

    Панель могла называться Annotate.panel, а после переноса в стопки - Annotate2.panel.
    Ищем ту папку, где реально лежит reset_tags.py.
    """
    global _ALIGN
    if _ALIGN is None:
        root = _ext_root()
        for name in (u'Annotate2.panel', u'Annotate.panel'):
            p = os.path.join(root, 'XYZ.tab', name, 'Align.pushbutton')
            if os.path.isfile(os.path.join(p, 'reset_tags.py')):
                _ALIGN = p
                break
        else:
            _ALIGN = os.path.join(root, 'XYZ.tab', 'Annotate2.panel', 'Align.pushbutton')
        if _ALIGN not in sys.path:
            sys.path.append(_ALIGN)
    return _ALIGN


def reset_tags_mod():
    _align_path()
    sys.modules.pop('reset_tags', None)
    import reset_tags
    return reset_tags


def stack_tags_mod():
    """РњРѕРґСѓР»СЊ Р·Р°РјРµСЂР° РіРѕР»РѕРІ РјР°СЂРѕРє - С‚РѕР¶Рµ Р»РµР¶РёС‚ РІ РїР°РїРєРµ В«РџРѕ РєСЂР°СЃРѕС‚РµВ».

    РљРЅРѕРїРєРё РІРЅРµ СЌС‚РѕР№ РїР°РїРєРё (В«Р’С‹РЅРѕСЃРєР° РїРѕ РѕСЃРёВ») РёРЅР°С‡Рµ РЅРµ РІРёРґСЏС‚ stack_tags.
    """
    _align_path()
    sys.modules.pop('stack_tags', None)
    import stack_tags
    return stack_tags


def snap_to_element(doc, view, tag, pick):
    """Щёлкнутая точка -> точка на элементе марки: тот же пиксель на экране,
    глубина — оси элемента (как в «Сбросе марок»)."""
    return reset_tags_mod().snap_to_element(doc, view, tag, pick)


def side_for(view, leader, click):
    """Сторона марки относительно точки выноски: 'right'/'left'/'up'/'down'."""
    R, U = view.RightDirection, view.UpDirection
    d = click - leader
    du, dv = d.DotProduct(R), d.DotProduct(U)
    if abs(dv) >= abs(du):
        return 'up' if dv >= 0 else 'down'
    return 'right' if du >= 0 else 'left'


def axis_dist_mm(view, leader, click, side):
    """Расстояние от точки выноски до щелчка по оси стороны, мм на листе."""
    if side in ('up', 'down'):
        d = (click - leader).DotProduct(view.UpDirection)
    else:
        d = (click - leader).DotProduct(view.RightDirection)
    return abs(d) / (view.Scale / FT_MM)


def click_dist_mm(view, p1, p2):
    """Расстояние между двумя точками в плоскости вида, мм на листе.

    Точка p1 - на элементе (начало выноски), p2 - позиция марки (второй клик)."""
    R, U = view.RightDirection, view.UpDirection
    d = p2 - p1
    du, dv = d.DotProduct(R), d.DotProduct(U)
    return ((du * du + dv * dv) ** 0.5) / (view.Scale / FT_MM)


def shift_down():
    """Shift нажат прямо сейчас.

    Revit модификатор клавиши не отдаёт - читаем клавиатуру сами (lib/xyz_shift.py).
    Раньше читался только GetAsyncKeyState, и запасной ход (Control.ModifierKeys)
    не выполнялся ВООБЩЕ: ctypes доступен, поэтому _async_shift() возвращала
    False, а не None, и Shift не ловился - окно длины выноски спрашивалось всегда.
    """
    import xyz_shift
    return xyz_shift.down(latch=True, probe=True)


class ShiftWatch(object):
    """Ловит нажатие Shift, пока идёт выбор.

    Revit про модификаторы молчит, а Shift пользователь обычно отпускает сразу
    после щелчка - поэтому спрашиваем клавиатуру из фонового потока и запоминаем,
    что Shift был нажат."""

    def __init__(self):
        self.hit = False
        self._stop = False

    def _loop(self):
        import xyz_shift
        while not self._stop:
            try:
                # без «защёлки»: нужен живой статус клавиши, иначе Shift
                # поймается случайно (нажал Shift для другой команды)
                if xyz_shift.live():
                    self.hit = True
            except Exception:
                pass
            time.sleep(0.005)

    def start(self):
        self.hit = False
        self._stop = False
        try:
            import threading
            t = threading.Thread(target=self._loop)
            t.daemon = True
            t.start()
        except Exception:
            pass
        return self

    def stop(self):
        self._stop = True
        return bool(self.hit) or shift_down()


def place(doc, uidoc, tag, leader, side, length_mm):
    """Конец выноски — в leader, марка — по центру на оси элемента, ближний край —
    на расстоянии length_mm (мм на листе). Излом выноски снимается."""
    rt = reset_tags_mod()
    s = {'leader': 'free', 'side': side, 'length': length_mm,
         'reset_end': False, 'horizontal': True, 'pick_end': True}
    return rt.run(doc, uidoc, [tag], s, {_idv(tag.Id): leader})


def _first_ref(tag):
    """Первый элемент, на который ссылается марка."""
    try:
        for r in tag.GetTaggedReferences():
            return r
    except Exception:
        pass
    return None


def set_length(doc, uidoc, tags, length_mm):
    """Всем маркам — новая длина выноски. Точки привязки (концы выноски) не меняются:
    марка просто отходит от них ближе или дальше, сторона та же.

    Работает движком «Сброс марок»: он у свободной выноски (Free) сам берёт
    текущий конец выноски и ставит его обратно — точка привязки остаётся.
    Присоединённую выноску (Attached) Revit переводит в свободную и берёт
    точку на элементе — как в «Сбросе марок», точку привязки не уводит.

    Возвращает сообщение для пользователя."""
    rt = reset_tags_mod()
    work = []
    skipped = 0
    for tag in tags:
        try:
            if not tag.HasLeader:
                skipped += 1
                continue
            work.append(tag)
        except Exception:
            skipped += 1
    if not work:
        return u'Нет марок с выноской — длину менять нечему.'

    s = {'leader': 'free', 'side': 'keep', 'length': length_mm,
         'reset_end': False, 'horizontal': False, 'pick_end': False}
    engine_msg = rt.run(doc, uidoc, work, s, None)
    out = u'Длина выноски изменена: {} марок(и).'.format(len(work))
    if skipped:
        out += u'\nБез выноски (пропущено): {}'.format(skipped)
    try:
        for line in engine_msg.split(u'\n'):
            if line.startswith(u'Пропущено'):
                out += u'\n' + line
    except Exception:
        pass
    return out
