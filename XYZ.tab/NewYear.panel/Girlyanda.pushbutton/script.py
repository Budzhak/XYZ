# -*- coding: utf-8 -*-
"""Кнопка «Гирлянда» — включить/выключить новогоднее оформление вкладки XYZ.

Работает без перезапуска Revit: модуль подгружается заново из файла (то есть после
«Обновить расширение» подхватывается свежая версия), оформление включается сразу.
В окне — состояние: работают ли таймеры, сколько панелей, где лежит лог.
"""
import os
import sys

_here = os.path.dirname(os.path.abspath(__file__))
_ext = os.path.dirname(os.path.dirname(os.path.dirname(_here)))      # XYZ.tab -> расширение
_lib = os.path.join(_ext, 'lib')
if _lib not in sys.path:
    sys.path.append(_lib)

# перечитать модуль из файла: в сессии может лежать старая версия
sys.modules.pop('xyz_newyear', None)
import xyz_newyear

try:
    from Autodesk.Revit.UI import TaskDialog
except Exception:
    TaskDialog = None

_on = xyz_newyear.toggle()
_status = xyz_newyear.status_text()
_head = u'Гирлянда включена.' if _on else u'Гирлянда выключена.'

if TaskDialog is not None:
    try:
        TaskDialog.Show(u'Новогодняя гирлянда', u'%s\n\n%s' % (_head, _status))
    except Exception:
        pass
else:
    try:
        from Autodesk.Revit.DB import TaskDialog as TD
        TD.Show(u'Новогодняя гирлянда', u'%s\n\n%s' % (_head, _status))
    except Exception:
        pass
