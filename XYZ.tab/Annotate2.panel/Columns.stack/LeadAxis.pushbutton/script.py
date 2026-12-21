# -*- coding: utf-8 -*-
"""Выноски по оси: у марок с выноской выноска становится строго вертикальной
или строго горизонтальной - по тому, стоит ли марка выше/ниже точки привязки
или левее/правее неё. Точка привязки и расстояние до марки сохраняются,
излом выноски снимается.

Работает ТОЛЬКО по выделенным маркам: если ничего не выделено - команда
ничего не делает (db, 20.12.2026: запасного режима "все марки вида" быть
не должно - команда молча переделывала весь вид)."""
import os
import sys
for _m in ('xyz_axis', 'xyz_leader', 'xyz_leadaxis', 'xyz_report', 'stack_tags'):
    sys.modules.pop(_m, None)
# stack_tags.py Р»РµР¶РёС‚ РІ РїР°РїРєРµ РєРЅРѕРїРєРё В«РџРѕ РєСЂР°СЃРѕС‚РµВ» - Р±РµР· СЌС‚РѕРіРѕ РїСѓС‚Рё РёРјРїРѕСЂС‚ РїР°РґР°РµС‚
_align = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), u'Align.pushbutton')
if _align not in sys.path:
    sys.path.append(_align)

import xyz_axis
import xyz_leadaxis
import xyz_report
import xyz_forms as forms

TITLE = u'Выноски по оси'


def main():
    uidoc = __revit__.ActiveUIDocument
    doc = uidoc.Document
    view = doc.ActiveView

    tags = xyz_leadaxis.selected_tags(doc, uidoc)
    scope = u'выделенным маркам'
    if not tags:
        # db, 20.12.2026: запасного режима "все марки вида" быть не должно -
        # команда молча переделывала весь вид (и Ctrl+Z откатывал не то).
        forms.alert(u'Выделите марки с выноской.\n'
                    u'Команда работает только по выделенным маркам.',
                    title=TITLE)
        return

    try:
        short, msg = xyz_leadaxis.align(doc, uidoc, tags)
    except Exception:
        import traceback
        forms.alert(u'Ошибка «Выноски по оси»:\n\n{}'.format(traceback.format_exc()),
                    title=u'Ошибка')
        return
    # Отчёт - без окна (db, 20.12.2026): модальное окно после команды тормозит
    # работу (Revit стоит, пока не нажмёшь ОК, и каждое окно тянет тему XAML).
    # Короткая строка - в строку состояния Revit, полный отчёт - в журнал Revit.
    xyz_report.report(uidoc, u'{}\n({})'.format(msg, scope), short=short, title=TITLE)


try:
    main()
except Exception:
    pass
