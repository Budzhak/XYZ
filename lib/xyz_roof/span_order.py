# -*- coding: utf-8 -*-
"""One real part represents each stock bar or individual catalogue product."""
from __future__ import unicode_literals

try:
    from Autodesk.Revit import DB
except ImportError:
    DB = None

_COLUMNS = (('sku', 'Артикул', 30), ('stock', 'Изделие Termoclip / заготовка', 114),
            ('count', 'Кол., шт.', 23))
_FILTERS = ('uid', 'purchase')


def schedule_name(mark):
    return 'db_Рама_%s · Каталог Termoclip · Часть комплекта' % mark


def _representatives(kit, keys):
    """Match one representative per physical purchase unit to the approved rows."""
    expected, counted = {}, {}
    batches, units = {}, {}
    for row in kit.get('order') or ():
        sku, name, qty = row['sku'], row['name'], row['qty']
        if (not sku or sku in ('—', '-') or not name or sku in expected or
                isinstance(qty, bool) or not isinstance(qty, int) or qty < 1):
            raise ValueError('Некорректная или повторная позиция каталога «%s».' % sku)
        expected[sku] = (name, qty)
    for p in kit.get('parts', ()):
        if p.get('purchase') != '1':
            continue
        sku, name, batch = p['sku'], p['stock'], p['batch']
        if sku not in expected or expected[sku][0] != name:
            raise ValueError('Позиция %s не совпала с каталогом.' % p['key'])
        if not batch or batch in batches:
            raise ValueError('Нет номера заготовки или повторяется номер «%s».' % batch)
        batches[batch] = sku
        eid = int(keys[p['key']].Value)
        if eid in units:
            raise ValueError('Одна деталь учитывается в заказе дважды.')
        units[eid] = (sku, name, batch)
        counted[sku] = counted.get(sku, 0) + 1
    if counted != dict((sku, item[1]) for sku, item in expected.items()):
        raise ValueError('Количество изделий или заготовок не совпало с каталогом рамы.')
    return units


def _define(view, doc, fields, frame_id):
    view.ViewTemplateId = DB.ElementId.InvalidElementId
    definition = view.Definition
    definition.ShowTitle = definition.ShowHeaders = definition.ShowGridLines = True
    if definition.IncludeLinkedFiles:
        definition.IncludeLinkedFiles = False
    available = dict((int(f.ParameterId.Value), f) for f in definition.GetSchedulableFields()
                     if f.FieldType == DB.ScheduleFieldType.Instance)
    added = {}
    conditions = {'uid': frame_id, 'purchase': '1'}
    for key, title, width in _COLUMNS + tuple((k, k, 0) for k in _FILTERS):
        if key == 'count':
            f = definition.AddField(DB.ScheduleFieldType.Count)
            f.DisplayType = DB.ScheduleFieldDisplayType.Totals
        else:
            param = DB.SharedParameterElement.Lookup(doc, fields[key])
            if param is None or int(param.Id.Value) not in available:
                raise ValueError('Ведомости каталога недоступно поле «%s».' % title)
            f = definition.AddField(available[int(param.Id.Value)])
        added[key] = f
        if key in conditions:
            f.IsHidden = True
            definition.AddFilter(DB.ScheduleFilter(f.FieldId, DB.ScheduleFilterType.Equal, conditions[key]))
        else:
            f.ColumnHeading = title
            f.SheetColumnWidth = width / 304.8
            if key != 'stock':
                f.HorizontalAlignment = DB.ScheduleHorizontalAlignment.Center
    definition.AddSortGroupField(DB.ScheduleSortGroupField(added['sku'].FieldId))
    definition.IsItemized = False
    definition.ShowGrandTotal = definition.ShowGrandTotalTitle = True
    definition.GrandTotalTitle = 'Итого'


def create(doc, kit, mark, frame_id, keys, fields):
    """Create only the filtered ViewSchedule, in the caller's transaction."""
    units = _representatives(kit, keys)
    if not units:
        return None
    if not frame_id or kit.get('blocked'):
        raise ValueError('Проверьте раму перед созданием каталога.')
    category = DB.Category.GetCategory(doc, DB.BuiltInCategory.OST_GenericModel)
    view = DB.ViewSchedule.CreateSchedule(doc, category.Id)
    view.Name = schedule_name(mark)
    _define(view, doc, fields, frame_id)
    doc.Regenerate()
    # Check what actually entered the schedule, including its stock labels.
    actual = {}
    for el in DB.FilteredElementCollector(doc, view.Id).WhereElementIsNotElementType():
        actual[int(el.Id.Value)] = tuple(el.get_Parameter(fields[k]).AsString()
                                         for k in ('sku', 'stock', 'batch'))
    if actual != units:
        raise ValueError('Состав ведомости Termoclip не совпал с каталогом этой рамы.')
    return view
