# -*- coding: utf-8 -*-
"""Одно выделение — одна рама. Геометрия снимается до открытия окна."""
import math
import os
import sys
# При повторном открытии используем модули именно этой установки XYZ.
folder = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', 'lib'))
if folder in sys.path:
    sys.path.remove(folder)
sys.path.insert(0,folder)
from pyrevit import revit, DB
import clr
try:
    clr.AddReference('System.Private.Uri')
except Exception:
    clr.AddReference('System')
import xyz_forms as forms
# Подхватить обновление локальной команды при следующем открытии.
for module_name in list(sys.modules):
    if module_name=='xyz_roof' or module_name.startswith('xyz_roof.'):
        sys.modules.pop(module_name,None)
from xyz_roof import frame_selection as selection
from xyz_roof import frame_place as placement
from xyz_roof.controller import Editor


def main():
    doc, ui = revit.doc, revit.uidoc
    if doc is None or doc.IsFamilyDocument:
        forms.alert(u'Откройте проект и выделите оборудование или участок трассы.')
        return
    ids = list(ui.Selection.GetElementIds())
    if isinstance(doc.ActiveView,(DB.ViewSchedule, DB.ViewSheet)):
        from xyz_roof import roof_schedule
        if roof_schedule.open_saved(doc, ids, __revit__.MainWindowHandle):
            return
    if not ids:
        forms.alert(u'Сначала выделите оборудование или участок воздуховода вместе с вентилятором и шумоглушителями.')
        return
    data = selection.read_selection(doc, ids)
    if not data['items']:
        forms.alert(u'В выделении нет оборудования или сетей с доступной геометрией.',
                    expanded=u'\n'.join(data['warnings']))
        return
    if any(u'воздуховод' in item['kind'].lower() for item in data['items']):
        from xyz_roof.span_window import preview
        if not preview(doc, data, forms.theme_uri(), handle=__revit__.MainWindowHandle):
            return
    data['gap'] = selection.roof_gap_mm(doc, data['origin'])
    data['read_only'] = bool(doc.IsReadOnly)
    data['ready'], data['bundled'], data['family_hint'] = placement.availability(doc)
    editor = Editor(data, forms.theme_uri(), __revit__.MainWindowHandle)
    editor.window.ShowDialog()
    if not editor.result:
        return
    if isinstance(editor.result, dict):
        if editor.result.get('mode') != 'schedule':
            raise ValueError(u'Неизвестный режим команды.')
        if doc.IsReadOnly:
            raise ValueError(u'Проект открыт только для чтения.')
        from xyz_roof import roof_schedule
        roof_schedule.create_or_update(doc, ui, editor.result['payload'])
        return
    l, b, h, n, dx, dy, dz, turn, card = editor.result
    if card is not None or not data['ready']:
        return
    angle = data['angle'] + math.radians(turn)
    placement.place(doc, DB.XYZ(*data['origin']), angle, l, b, h, n, dx, dy, dz)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        import traceback
        forms.alert(u'Не удалось выполнить команду.\n%s' % exc,
                    expanded=traceback.format_exc(), title=u'Рама')
