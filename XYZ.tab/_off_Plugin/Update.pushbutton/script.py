# -*- coding: utf-8 -*-
"""Кнопка «Обновить плагин» — забрать свежий код XYZ с GitHub и перезагрузить pyRevit.

Нужна, когда обычное обновление не проходит: в папке плагина есть локальные
правки (или следы неудачного pull), плагин ставился из ZIP (это не git-клон),
или версия просто давно не обновлялась.
"""
import os
import sys

_here = os.path.dirname(os.path.abspath(__file__))
_ext = os.path.dirname(os.path.dirname(os.path.dirname(_here)))      # XYZ.tab -> расширение
_lib = os.path.join(_ext, 'lib')
if _lib not in sys.path:
    sys.path.append(_lib)

sys.modules.pop('xyz_selfupdate', None)
import xyz_selfupdate

TITLE = u'Обновление плагина XYZ'

try:
    import xyz_forms as forms
except Exception:
    forms = None

_changed, _msg = xyz_selfupdate.update(_ext, force=True, hard=True)
_ver = xyz_selfupdate.version(_ext)

if _changed:
    # код обновился — перезагружаем сессию pyRevit, чтобы подхватились и кнопки
    xyz_selfupdate.reload_pyrevit(2.0)
    _text = u'Плагин обновлён (%s).\n\nВерсия: %s\n\nСейчас перезагрузится pyRevit.' % (_msg, _ver)
else:
    _text = u'Обновление не потребовалось.\n\n%s\nВерсия: %s' % (_msg, _ver)

if forms is not None:
    try:
        forms.alert(_text, title=TITLE)
    except Exception:
        pass
else:
    try:
        from Autodesk.Revit.UI import TaskDialog
        TaskDialog.Show(TITLE, _text)
    except Exception:
        pass
