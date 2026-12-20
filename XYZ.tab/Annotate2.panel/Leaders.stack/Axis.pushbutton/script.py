# -*- coding: utf-8 -*-
"""Марка с выноской: марка -> точка на элементе -> сторона/позиция марки.

Марка встаёт строго по оси от точки на элементе (сверху/снизу или слева/справа),
выноска прямая, без излома. Длина выноски одна на всю команду, задаётся окном
при запуске; действует до сброса двойным Esc.

Shift + левая кнопка мыши - длина выноски не задаётся:
  * Shift на кнопке - окно длины не спрашивается совсем;
  * Shift на втором клике - только эта марка ставится по клику, остальные по
    заданной длине.
Длина по клику = расстояние между точкой на элементе (первый клик) и позицией
марки (второй клик).

Один Esc - отменить шаг и перейти к следующей марке, два Esc - выход.
"""
import sys
sys.modules.pop('xyz_axis', None)
sys.modules.pop('xyz_leader', None)
sys.modules.pop('xyz_plane', None)
sys.modules.pop('xyz_settings', None)
import time

import xyz_axis
import xyz_leader
import xyz_plane
import xyz_settings
import xyz_forms as forms
from Autodesk.Revit.DB import IndependentTag, Transaction, View3D
from Autodesk.Revit.UI.Selection import ISelectionFilter, ObjectType
from Autodesk.Revit.Exceptions import OperationCanceledException

TITLE = u'Марка с выноской'
ESC_WINDOW = 1.0          # два Esc подряд за секунду - сброс (выход из режима)
ESC_HINT = u' (Esc - отмена шага, два Esc - выход)'


class _Tags(ISelectionFilter):
    """Только марки."""

    def AllowElement(self, e):
        return isinstance(e, IndependentTag)

    def AllowReference(self, r, p):
        return False


def _ask_length():
    """Длина выноски, мм на листе. None - отмена. Запоминается."""
    try:
        last = xyz_settings.get('axis_length_mm')
    except Exception:
        last = None
    if not last:
        last = u'8'
    txt = forms.ask_for_string(
        default=last,
        prompt=(u'Длина выноски, мм на листе (0 - по клику).\n'
                u'Действует на все марки до сброса двойным Esc.\n'
                u'Shift + левая кнопка мыши - длина по клику, окно не спросит.'),
        title=TITLE)
    if txt is None:
        return None
    try:
        val = float(txt.replace(u',', u'.').strip())
    except Exception:
        val = 8.0
    if val < 0:
        val = 0.0
    try:
        xyz_settings.set('axis_length_mm', u'%g' % val)
    except Exception:
        pass
    return val


def _shift_click():
    """Shift+клик по кнопке ленты - родные флаги pyRevit.

    pyRevit ловит модификатор в момент клика по кнопке сам и кладёт его в
    EXEC_PARAMS.config_mode (в старых версиях - встроенная переменная
    __shiftclick__). Это надёжнее чтения клавиатуры: Revit модификатор
    клавиши не отдаёт, а чтение GetAsyncKeyState в Revit может врать.
    """
    try:
        from pyrevit import EXEC_PARAMS
        if EXEC_PARAMS.config_mode:
            return True
    except Exception:
        pass
    try:
        if __shiftclick__:
            return True
    except NameError:
        pass
    return False


def main():
    uidoc = __revit__.ActiveUIDocument
    doc = uidoc.Document
    view = doc.ActiveView

    # Shift на кнопке - работаем без окна длины, длина по клику.
    shift_mode = _shift_click() or xyz_axis.shift_down()
    L_mm = None
    if not shift_mode:
        L_mm = _ask_length()
        if L_mm is None:
            return

    xyz_plane.Transaction = Transaction
    tok = None
    if isinstance(view, View3D):
        tok = xyz_plane.push(doc, view, view.ViewDirection, view.Origin,
                             u'Марка с выноской: рабочая плоскость')
    try:
        esc = [0.0]
        pre = [doc.GetElement(i) for i in uidoc.Selection.GetElementIds()]
        pre = [e for e in pre if isinstance(e, IndependentTag)]
        while True:
            try:
                if pre:
                    tag = pre.pop(0)
                else:
                    r = uidoc.Selection.PickObject(
                        ObjectType.Element, _Tags(),
                        u'Марка с выноской: щёлкните марку' + ESC_HINT)
                    tag = doc.GetElement(r.ElementId)
                pt_lead = uidoc.Selection.PickPoint(
                    u'Марка с выноской: щёлкните точку на элементе (начало выноски)'
                    + ESC_HINT)
                lead = xyz_axis.snap_to_element(doc, view, tag, pt_lead)
                if shift_mode:
                    p2 = u'Марка с выноской (Shift): щёлкните, где встать марка'
                else:
                    p2 = u'Марка с выноской: щёлкните сторону марки (Shift - длина по клику)'
                watch = xyz_axis.ShiftWatch().start()
                try:
                    pt_dir = uidoc.Selection.PickPoint(p2 + ESC_HINT)
                finally:
                    shift_click = watch.stop()
            except OperationCanceledException:
                now = time.time()
                if esc[0] and (now - esc[0]) < ESC_WINDOW:
                    break                      # двойной Esc - сброс, выход из режима
                esc[0] = now
                continue
            esc[0] = 0.0
            side = xyz_axis.side_for(view, lead, pt_dir)
            if shift_mode or shift_click:
                # длина = расстояние между точкой на элементе и позицией марки
                ln = xyz_axis.click_dist_mm(view, lead, pt_dir)
            elif L_mm > 0:
                ln = L_mm
            else:
                ln = xyz_axis.axis_dist_mm(view, lead, pt_dir, side)
            try:
                xyz_axis.place(doc, uidoc, tag, lead, side, ln)
            except Exception as ex:
                forms.alert(u'Не получилось: %s' % ex, title=TITLE)
    finally:
        if tok is not None:
            xyz_plane.pop(doc, view, tok)


try:
    main()
except OperationCanceledException:
    pass
except Exception:
    try:
        import traceback
        forms.alert(u'Ошибка «Марка с выноской»:\n\n{}'.format(traceback.format_exc()),
                    title=u'Ошибка')
    except Exception:
        pass
