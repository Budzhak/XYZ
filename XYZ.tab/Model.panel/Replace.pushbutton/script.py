# -*- coding: utf-8 -*-
"""Как у тебя · замена по образцу и проверка стыков."""

from __future__ import unicode_literals
from Autodesk.Revit.UI.Selection import ObjectType
from Autodesk.Revit.Exceptions import OperationCanceledException
from pyrevit import revit
import xyz_forms as forms
from xyz_replace import replace
from xyz_replace_dimensions import Cancelled


def confirm_removal(message, count):
    keep = 'Отменить замену и сохранить всё'
    apply = 'Заменить и удалить указанные размеры (%d)' % count
    return (
        forms.alert(
            message,
            title='Как у тебя · размеры на видах',
            sub_msg='Ctrl+Z после замены вернёт исходный тип и все размеры.',
            options=[keep, apply],
        )
        == apply
    )


def main():
    doc, ui = revit.doc, revit.uidoc
    if doc is None or doc.IsFamilyDocument or doc.IsReadOnly:
        forms.alert('Откройте проект, доступный для записи.', title='Как у тебя')
        return
    try:
        sample = doc.GetElement(ui.Selection.PickObject(ObjectType.Element, 'Выберите эталонный элемент'))
        target = doc.GetElement(ui.Selection.PickObject(ObjectType.Element, 'Выберите элемент для замены'))
        _, count = replace(doc, sample, target, confirm=confirm_removal)
    except (OperationCanceledException, Cancelled):
        return
    except Exception as exc:
        forms.alert(unicode(exc), title='Как у тебя · замена отменена')
        return

    text = (
        'Тип заменён. Ось сохранена. Проверено соединений — %d.' % count
        if count
        else 'Тип заменён. Положение проверено.'
    )
    forms.alert(text, title='Готово', warn_icon=False)


main()
