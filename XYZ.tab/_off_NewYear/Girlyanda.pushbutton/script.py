# -*- coding: utf-8 -*-
"""Включает и выключает всё оформление XYZ одним нажатием."""
__persistentengine__ = True
import os,sys
_root=os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
_lib=os.path.join(_root,'lib')
if _lib not in sys.path:sys.path.insert(0,_lib)
sys.modules.pop('xyz_newyear',None)
import xyz_newyear
try:
    xyz_newyear.toggle()
except Exception as exc:
    from Autodesk.Revit.UI import TaskDialog
    TaskDialog.Show(u'Гирлянда',u'Не удалось переключить оформление.\n%s'%exc)
