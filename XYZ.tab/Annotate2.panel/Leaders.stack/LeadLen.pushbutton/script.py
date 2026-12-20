# -*- coding: utf-8 -*-
"""Длина выноски: всем выделенным маркам — новая длина выноски.

Точки привязки (концы выноски) не меняются: марка с текстом просто встаёт ближе
к своей точке или дальше от неё, сторона и направление сохраняются.
Длина — в мм на листе, как в «Сбросе марок» и «Выноске по оси».
"""
import sys
sys.modules.pop('xyz_axis', None)
sys.modules.pop('xyz_leader', None)
sys.modules.pop('xyz_report', None)
sys.modules.pop('xyz_settings', None)

import xyz_axis
import xyz_report
import xyz_settings
import xyz_forms as forms
from Autodesk.Revit.DB import IndependentTag

TITLE = u'Длина выноски'


def _ask_length():
    """Длина выноски, мм на листе. None — отмена. Запоминается."""
    try:
        last = xyz_settings.get('axis_length_mm')
    except Exception:
        last = None
    if not last:
        last = u'8'
    txt = forms.ask_for_string(
        default=last,
        prompt=(u'Длина выноски, мм на листе.\n'
                u'Марки встанут ближе к точке привязки или дальше от неё — '
                u'точки привязки не меняются.'),
        title=u'Длина выноски')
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


def main():
    uidoc = __revit__.ActiveUIDocument
    doc = uidoc.Document
    tags = [doc.GetElement(i) for i in uidoc.Selection.GetElementIds()]
    tags = [t for t in tags if isinstance(t, IndependentTag)]
    if not tags:
        forms.alert(u'Сначала выделите марки — длина выноски меняется у выделенных.',
                    title=TITLE)
        return
    val = _ask_length()
    if val is None:
        return
    try:
        msg = xyz_axis.set_length(doc, uidoc, tags, val)
    except Exception:
        import traceback
        forms.alert(u'Ошибка «Длина выноски»:\n\n{}'.format(traceback.format_exc()),
                    title=u'Ошибка')
        return
    # Отчёт - без окна (db, 20.12.2026): модальное окно после команды тормозит
    # работу (Revit стоит, пока не нажмёшь ОК, и каждое окно тянет тему XAML).
    # Полный текст уходит в журнал Revit, короткая строка - в служебный лог.
    text = u'{}\nДлина выноски: {} мм на листе'.format(msg, u'%g' % val)
    xyz_report.report(uidoc, text,
                      short=(msg.split(u'\n')[0] if msg else u''), title=TITLE)


try:
    main()
except Exception:
    pass
