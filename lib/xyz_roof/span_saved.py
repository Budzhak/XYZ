# -*- coding: utf-8 -*-
"""The placed schedule owns an immutable diagram. The Revit members remain countable."""
from __future__ import unicode_literals
import json
from System import Guid, String
from Autodesk.Revit import DB
from Autodesk.Revit.DB.ExtensibleStorage import Schema, SchemaBuilder, Entity, AccessLevel

_SCHEMA = Guid('1350f347-2755-4483-83ae-c9df9d8b4205')


def save(schedule, assembly, kit, mark, frame_id, order=None):
    schema = Schema.Lookup(_SCHEMA)
    if schema is None:
        builder = SchemaBuilder(_SCHEMA)
        builder.SetSchemaName('XYZSpanTakeoff')
        builder.SetReadAccessLevel(AccessLevel.Public)
        builder.SetWriteAccessLevel(AccessLevel.Public)
        builder.AddSimpleField('Snapshot', String)
        schema = builder.Finish()
    copy = dict(version=1, owner=schedule.UniqueId, assembly=assembly.UniqueId,
                mark=mark, uid=frame_id, kit=kit)
    entity = Entity(schema)
    entity.Set[String]('Snapshot', json.dumps(copy, ensure_ascii=False, separators=(',',':')))
    schedule.SetEntity(entity)
    if order:
        pointer = dict(version=1,owner=order.UniqueId,uid=frame_id,source=schedule.UniqueId)
        link = Entity(schema)
        link.Set[String]('Snapshot',json.dumps(pointer,ensure_ascii=False))
        order.SetEntity(link)


def _read(view):
    schema = Schema.Lookup(_SCHEMA)
    if schema is not None and view is not None:
        entity = view.GetEntity(schema)
        if entity.IsValid():
            record = json.loads(entity.Get[String]('Snapshot'))
            if record.get('version')==1 and record.get('owner')==view.UniqueId:
                return record


def load(doc, view):
    from .span_place import _KEYS
    from .span_kit import check_links
    tag = _read(view)
    if not tag:
        return None
    order_ids = None
    if tag.get('source'):
        source = doc.GetElement(tag['source'])
        record = _read(source)
        if not record or record.get('uid')!=tag['uid'] or 'kit' not in record:
            raise ValueError('Не найдена исходная ведомость эскиза.')
        order_ids = set(int(el.Id.Value) for el in DB.FilteredElementCollector(doc,view.Id)
                        .WhereElementIsNotElementType())
        view,tag = source,record
    ids, by_key = set(), {}
    assembly = doc.GetElement(tag['assembly'])
    changed = 'Состав ведомости или сборки изменился. Нельзя подтвердить соответствие схемы деталям.'
    if not assembly:
        raise ValueError(changed)
    for el in DB.FilteredElementCollector(doc,view.Id).WhereElementIsNotElementType():
        if not isinstance(el, DB.DirectShape):
            raise ValueError(changed)
        key = el.ApplicationDataId
        prefix = tag['uid']+'/'
        if not key or not key.startswith(prefix) or key[len(prefix):] in by_key:
            raise ValueError(changed)
        ids.add(int(el.Id.Value))
        by_key[key[len(prefix):]] = el.Id
    parts = tag['kit']['parts']
    if (ids != set(int(eid.Value) for eid in assembly.GetMemberIds()) or
            len(parts)!=len(ids) or set(part['key'] for part in parts)!=set(by_key) or
            check_links(parts)):
        raise ValueError(changed)
    keys = ('pos','node')
    if 'order' in tag['kit']:
        keys += ('sku','name','stock','batch','purchase')
        if order_ids is not None and order_ids!=set(int(by_key[p['key']].Value) for p in parts if p['purchase']=='1'):
            raise ValueError(changed)
    fields = dict((k, Guid(g)) for k, label, g in _KEYS if k in keys)
    for part in parts:
        el = doc.GetElement(by_key[part['key']])
        for k, field in fields.items():
            value = el.get_Parameter(field)
            if not value or value.AsString()!=(part[k] or '—'):
                raise ValueError(changed)
    return tag, by_key


def open_saved(doc, ids, owner):
    active = doc.ActiveView
    if isinstance(active,DB.ViewSchedule):
        match = load(doc,active)
    elif isinstance(active,DB.ViewSheet):
        matches = {}
        for eid in ids:
            item = doc.GetElement(eid)
            if isinstance(item,DB.ScheduleSheetInstance) and item.OwnerViewId==active.Id:
                view = doc.GetElement(item.ScheduleId)
                found = load(doc,view)
                if found:
                    matches[found[0]['owner']] = found
        if len(matches)>1:
            raise ValueError('Выберите одну ведомость подвесов.')
        match = next(iter(matches.values()),None)
    else:
        return False
    if not match:
        return False
    import xyz_forms as forms
    from .span_kit_ui import SpanKitWindow
    from System.Windows.Interop import WindowInteropHelper
    tag = match[0]
    v = SpanKitWindow(tag['kit'],forms.theme_uri(),mark=tag['mark'],saved=True)
    if owner:
        WindowInteropHelper(v.window).Owner = owner
    v.window.ShowDialog()
    return True
