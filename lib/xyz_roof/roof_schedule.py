# -*- coding: utf-8 -*-
"""Одна рама → один самостоятельный вид спецификации без служебных элементов модели."""
from __future__ import unicode_literals
import json
import re
import os


import Autodesk.Revit.DB as DB
from Autodesk.Revit.DB.ExtensibleStorage import Schema, SchemaBuilder, Entity, AccessLevel
from System import Guid, String, Int64

_SCHEMA = Guid('f00367af-f406-4de6-bfd5-80ca870298a1')
_CATEGORY = DB.BuiltInCategory.OST_MechanicalEquipment
_FIELD = DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS
_WIDTHS = (12, 72, 32, 21, 47, 22, 23, 45)
_HEADERS = ('Поз.', 'Наименование', 'Артикул', 'Кол., шт.', 'Узел рамы', 'L, мм', 'Всего, м', 'Примечание')
_MARK = 'XYZ_RF_ONLY'
_MM = 304.8


def _id(x):
    return int(x.Value if hasattr(x, 'Value') else x.IntegerValue)


def _eid(x):
    return DB.ElementId(Int64(x)) if hasattr(DB.ElementId.InvalidElementId, 'Value') else DB.ElementId(int(x))


def _fmt(number):
    if number is None:
        return '—'
    return ('%.3f' % number).rstrip('0').rstrip('.').replace('.', ',')


def _dims(data):
    return ' × '.join(_fmt(v) for v in data['dimensions_mm']) + ' мм'


def _label(data):
    units = data['equipment']
    return '%s%s · ID %s' % (units[0]['name'].split()[-1] if units[0]['name'].strip() else 'Оборудование',
                             (' + %d' % (len(units) - 1)) if len(units) > 1 else '', units[0]['id'])


def _binding(doc, data):
    if data.get('schema') != 1 or not data.get('rows') or not data.get('equipment'):
        raise ValueError('Не удалось определить состав рамы и оборудование.')
    ids = set()
    for unit in data['equipment']:
        el = doc.GetElement(_eid(unit['id']))
        if el is None or (unit.get('uid') and unit['uid'] != el.UniqueId):
            raise ValueError('Выделение изменилось. Откройте раму повторно.')
        ids.add(el.UniqueId)
    return sorted(ids)


def _wrap(text, size):
    # Не используем 8-битную таблицу перевода Python 2 для кириллицы.
    lines, line = [], ''
    for word in text.split():
        if line and len(line)+len(word)+1 > size:
            lines.append(line)
            line = ''
        while len(word) > size:
            lines.append(word[:size])
            word = word[size:]
        line = (line + ' ' + word).strip()
    if line:
        lines.append(line)
    return lines


def _lines(data):
    result = []
    def wide(text, style='intro', width=136):
        for s in _wrap(' '.join(text.split()), width) or ['']:
            result.append((style, (s,), 7))
    code = ('на основе ' if data['modified'] else '') + data['card']
    wide('Комплектация   ·   %s   ·   %s' % (code, _dims(data)), 'intro', 115)
    if len(data['equipment']) > 1:
        wide('Оборудование   ' + '   /   '.join('%s · %s' % (u['id'], u['name']) for u in data['equipment']))
    if any(data['shift_mm']) or data['turn_deg']:
        wide('Сдвиг L, B, Z   %s мм     ·     Поворот %s°' %
             (' / '.join(map(_fmt, data['shift_mm'])), _fmt(data['turn_deg'])))
    if data.get('illustrated'):
        result.append(('caption', ('Рама в сборе   ·   Узлы рамы', 'Взрыв-схема   ·   Позиции ведомости'), 8))
        result.append(('images', ('',''),108))
        result.append(('key', ('Оп. — опора     ·     Б. — балка     ·     Т. — траверса',
                               'Номера соответствуют графе «Поз.». Масштаб условный.'), 7))
    result.append(('head', _HEADERS, 9))
    for row in data['rows']:
        if not row['qty'] or row['unit'] != 'шт.':
            raise ValueError('Не определена единица или количество в позиции ' + row['pos'])
        note = row['note']
        if row.get('source') and row['source'] != 'Эскиз':
            note = ' · '.join(x for x in (note, row['source']) if x)
        fields = (row['pos'], row['name'], row['sku'] or '—', str(row['qty']), row['refs'],
                  _fmt(row['length_mm']), _fmt(row['total_m']), note or '—')
        wrapped = ['\n'.join(_wrap(x, int((width-2)/1.62))) for x,width in zip(fields, _WIDTHS)]
        result.append(('data', tuple(wrapped), 8 + 5*max(x.count('\n') for x in wrapped)))
    wide('Предварительная ведомость   ·   %d поз.   ·   %d шт.   ·   Состав на момент формирования' %
         (len(data['rows']), sum(x['qty'] for x in data['rows'])), 'warning')
    for note in data['notes']:
        wide(note, 'note')
    return result


def _schema():
    schema = Schema.Lookup(_SCHEMA)
    if not schema:
        b = SchemaBuilder(_SCHEMA)
        b.SetSchemaName('XYZRoofSchedule')
        b.SetReadAccessLevel(AccessLevel.Public)
        b.SetWriteAccessLevel(AccessLevel.Public)
        b.AddSimpleField('Snapshot', String)
        schema = b.Finish()
    return schema


def _signature(view):
    h = view.GetTableData().GetSectionData(DB.SectionType.Header)
    cells = []
    for r in range(h.FirstRowNumber, h.LastRowNumber + 1):
        for c in range(h.FirstColumnNumber, h.LastColumnNumber + 1):
            area = h.GetMergedCell(r,c)
            if r == area.Top and c == area.Left:
                entry=[r, c, area.Bottom, area.Right, view.GetCellText(DB.SectionType.Header,r,c)]
                if h.GetCellType(r,c)==DB.CellType.Graphic:entry.append('image')
                cells.append(entry)
    return [h.NumberOfRows, h.NumberOfColumns, cells]


def _read(view):
    schema = Schema.Lookup(_SCHEMA)
    if schema:
        entity = view.GetEntity(schema)
        if entity.IsValid():
            tag = json.loads(entity.Get[String]('Snapshot'))
            if tag.get('version') == 1 and tag.get('owner') == view.UniqueId:
                return tag


def _write(view, binding, payload, images):
    entity = Entity(_schema())
    tag = dict(version=1, owner=view.UniqueId, binding=binding, snapshot=_signature(view), payload=payload, images=images)
    entity.Set[String]('Snapshot', json.dumps(tag, ensure_ascii=False))
    view.SetEntity(entity)


def _safe(view):
    d = view.Definition
    if (view.IsTemplate or view.ViewTemplateId != DB.ElementId.InvalidElementId or
            not d.ShowTitle or d.ShowHeaders or d.GetFieldCount() != 1 or
            d.GetFilterCount() != 2 or d.IncludeLinkedFiles or _id(d.CategoryId) != int(_CATEGORY)):
        return False
    field = d.GetField(0)
    if _id(field.ParameterId) != int(_FIELD) or field.IsHidden:
        return False
    filters = d.GetFilters()
    return (set(f.FilterType for f in filters) == {DB.ScheduleFilterType.Equal, DB.ScheduleFilterType.NotEqual}
            and all(f.FieldId == field.FieldId and f.IsStringValue and f.GetStringValue() == _MARK for f in filters))


def _new(doc, name):
    v = DB.ViewSchedule.CreateSchedule(doc, DB.ElementId(_CATEGORY))
    v.ViewTemplateId = DB.ElementId.InvalidElementId
    v.Name = name
    d = v.Definition
    d.ShowHeaders = False
    d.ShowTitle = True
    d.ShowGridLines = True
    if d.IncludeLinkedFiles:
        d.IncludeLinkedFiles = False
    f = d.AddField(next(x for x in d.GetSchedulableFields() if _id(x.ParameterId) == int(_FIELD)))
    f.SheetColumnWidth = sum(_WIDTHS) / _MM
    # В заголовке таблицы — снимок состава. Ни один элемент модели не попадёт в тело.
    for mode in (DB.ScheduleFilterType.Equal, DB.ScheduleFilterType.NotEqual):
        d.AddFilter(DB.ScheduleFilter(f.FieldId, mode, _MARK))
    doc.Regenerate()
    return v


def _style(kind, left):
    st = DB.TableCellStyle()
    opts = DB.TableCellStyleOverrideOptions()
    opts.Bold = opts.FontSize = opts.HorizontalAlignment = opts.VerticalAlignment = True
    st.IsFontBold = kind in ('title','head','caption','warning')
    st.TextSize = 11.0 if kind == 'title' else 8.0
    st.FontHorizontalAlignment = DB.HorizontalAlignmentStyle.Left if left else DB.HorizontalAlignmentStyle.Center
    st.FontVerticalAlignment = DB.VerticalAlignmentStyle.Middle
    if kind in ('head','caption','warning'):
        opts.BackgroundColor = True
        st.BackgroundColor = DB.Color(231,241,234) if kind != 'warning' else DB.Color(252,243,216)
    st.SetCellStyleOverrideOptions(opts)
    return st


def _pair(h,r):
    for c in (0,4):
        h.MergeCells(DB.TableMergedCell(r,c,r,c+3))


def _fill(view, lines, fresh):
    h = view.GetTableData().GetSectionData(DB.SectionType.Header)
    if h.FirstRowNumber or h.FirstColumnNumber:
        raise ValueError('Неподдерживаемое начало таблицы.')
    for i in range(h.NumberOfRows-1, 0, -1):
        h.RemoveRow(i)
    if fresh:
        for i in range(1,len(_WIDTHS)):
            h.InsertColumn(i)
    if h.NumberOfColumns != len(_WIDTHS):
        raise ValueError('Изменена структура ведомости.')
    for i in range(len(lines)):
        h.InsertRow(i+1)
    for c,w in enumerate(_WIDTHS):
        h.SetColumnWidth(c,w/_MM)
    if h.GetMergedCell(0,0).Right != len(_WIDTHS)-1:
        h.MergeCells(DB.TableMergedCell(0,0,0,len(_WIDTHS)-1))
    h.SetCellStyle(0,0,_style('title',False))
    h.SetRowHeight(0,10/_MM)
    styles = {}
    for r,(kind,fields,height) in enumerate(lines,1):
        if kind in ('images','caption','key'):
            _pair(h,r)
            h.SetRowHeight(r,height/_MM)
            if kind!='images':
                for i,txt in enumerate(fields):
                    h.SetCellText(r,4*i,txt)
                    h.SetCellStyle(r,4*i,_style(kind,False))
            continue
        if len(fields) == 1 and h.GetMergedCell(r,0).Right != len(_WIDTHS)-1:
            h.MergeCells(DB.TableMergedCell(r,0,r,len(_WIDTHS)-1))
        for c,txt in enumerate(fields):
            key = (kind, kind == 'data' and c in (1,4,7))
            if key not in styles:
                styles[key] = _style(*key)
            h.SetCellText(r,c,txt)
            h.SetCellStyle(r,c,styles[key])
        h.SetRowHeight(r,height/_MM)


def _element_name(element):
    # У некоторых типов Revit (например, ImageType) сеттер перекрывает геттер.
    # В разных движках IronPython дескриптор Name может не иметь GetValue.
    try:
        return element.Name
    except AttributeError:
        import clr
        return clr.GetClrType(DB.Element).GetProperty('Name').GetValue(element, None)


def _available(doc, data, binding):
    taken = set()
    found = []
    for v in DB.FilteredElementCollector(doc).OfClass(DB.View):
        name = _element_name(v)
        if name:
            taken.add(name.lower())
        if not isinstance(v, DB.ViewSchedule) or v.IsTemplate:
            continue
        try:
            tag = _read(v)
            if tag and tag['binding'] == binding and _safe(v) and tag['snapshot'] == _signature(v):
                found.append(v)
        except Exception:
            continue
    base = re.sub(r'[\\/:{}\[\]|;<>?~\x60\r\n]', '_', _label(data))[:94]
    i = 1
    while True:
        name = 'Кровельная рама Р-%02d · %s' % (i,base)
        if name.lower() not in taken:
            break
        i += 1
    return name, found


def _figures(data,folder):
    if not data.get('illustrated'):return []
    from . import sheet_render
    items=data['drawing']
    counts={}
    for p in items:
        counts[p['pos']]=counts.get(p['pos'],0)+1
    if counts!=dict((r['pos'],r['qty']) for r in data['rows']):
        raise ValueError('Количество деталей на схемах расходится с таблицей.')
    paths=[]
    key=Guid.NewGuid().ToString('N')[:10]
    for i,role in enumerate(('Frame','Parts')):
        path=os.path.join(folder, 'XYZ_%s_%s.png'%(role,key))
        sheet_render.render(items,path,bool(i),data.get('red_beams',False))
        paths.append(path)
    return paths


def _insert(doc,view,row,paths,previous):
    from System.Collections.Generic import HashSet
    if bool(row)!=bool(paths):raise ValueError('Не найдена строка для схем.')
    h=view.GetTableData().GetSectionData(DB.SectionType.Header)
    doc.Regenerate()
    # После удаления старых строк разрешаем повторно использовать только свободные
    # импортированные изображения этой ведомости. Чужой экземпляр не изменяем.
    free={}
    cats=HashSet[DB.ElementId]()
    if hasattr(doc,'GetUnusedElements'):
        for i,ref in enumerate(previous):
            img=doc.GetElement(ref['uid'])
            if (isinstance(img,DB.ImageType) and img.Source==DB.ImageTypeSource.Import
                    and _element_name(img)==ref['name'] and img.Category is not None):
                cats.Add(img.Category.Id)
                free[i]=img
        if cats.Count:
            unused=doc.GetUnusedElements(cats)
            free=dict((i,v) for i,v in free.items() if unused.Contains(v.Id))
    current=[]
    for i,path in enumerate(paths):
        opt=DB.ImageTypeOptions(path,False,DB.ImageTypeSource.Import)
        try:
            img=free.pop(i,None)
            if img is None:img=DB.ImageType.Create(doc,opt)
            else:img.ReloadFrom(opt)
        finally:opt.Dispose()
        doc.Regenerate()
        if img.Source!=DB.ImageTypeSource.Import or not h.IsValidImageSymbolId(img.Id):
            raise ValueError('Изображение не удалось встроить в проект.')
        h.InsertImage(row,4*i,img.Id)
        current.append(dict(uid=img.UniqueId,name=_element_name(img)))
    for img in free.values():
        doc.Delete(img.Id)
    if paths:
        h.SetRowHeight(row,108./_MM)
        doc.Regenerate()
        if any(h.GetCellType(row,c)!=DB.CellType.Graphic for c in (0,4)):
            raise ValueError('Не удалось разместить обе иллюстрации.')
    return current


def _save(doc,payload,binding,name,target=None,figures_only=False):
    if not payload.get('illustrated'):
        return _commit(doc,payload,binding,name,target,[])
    from System.IO import Path
    root = os.environ.get('XYZ_ROOF_TEMP') or Path.GetTempPath()
    if not os.path.isdir(root):
        root = Path.GetTempPath()
    folder=os.path.join(root,'XYZ-Roof-'+Guid.NewGuid().ToString('N'))
    os.mkdir(folder)
    try:
        paths=_figures(payload,folder)
        if figures_only:return _refresh(doc,target,binding,payload,paths)
        return _commit(doc,payload,binding,name,target,paths)
    finally:
        try:
            for f in os.listdir(folder):
                if f.startswith('XYZ_') and f.endswith('.png'):os.remove(os.path.join(folder,f))
            os.rmdir(folder)
        except (OSError, IOError):pass


def _refresh(doc,view,binding,payload,paths):
    # Не перестраиваем заголовок, тексты, стили, размеры или группы строк.
    tag=_read(view)
    if (doc.IsReadOnly or doc.IsModifiable or doc.IsFamilyDocument or not tag or
            not _safe(view) or tag['snapshot']!=_signature(view) or
            tag['binding']!=binding or tag['payload']!=payload or
            not payload.get('illustrated') or len(paths)!=2):
        raise ValueError('Изменились данные ведомости. Обновление схем отменено.')
    h=view.GetTableData().GetSectionData(DB.SectionType.Header)
    cells=[(r,c) for r in range(h.NumberOfRows) for c in (0,4)
           if h.GetMergedCell(r,c).Left==c and h.GetCellType(r,c)==DB.CellType.Graphic]
    if len(cells)!=2 or cells[0][0]!=cells[1][0]:
        raise ValueError('Не найдена строка с двумя схемами.')
    row=cells[0][0]
    height=h.GetRowHeight(row)
    tr=DB.Transaction(doc,'XYZ · Обновить схемы рамы на листе')
    try:
        if tr.Start()!=DB.TransactionStatus.Started:raise ValueError('Не удалось начать обновление схем.')
        for r,c in cells:h.ClearCell(r,c)
        images=_insert(doc,view,row,paths,tag.get('images',[]))
        h.SetRowHeight(row,height)
        doc.Regenerate()
        if tag['snapshot']!=_signature(view):
            raise ValueError('Состав таблицы изменился. Обновление отменено.')
        _write(view,binding,payload,images)
        if tr.Commit()!=DB.TransactionStatus.Committed:raise ValueError('Revit отменил обновление.')
        return view
    except Exception:
        if tr.GetStatus()==DB.TransactionStatus.Started:tr.RollBack()
        raise
    finally:
        tr.Dispose()


def _commit(doc, payload, binding, name, target, paths):
    if doc.IsReadOnly or doc.IsModifiable or doc.IsFamilyDocument or _binding(doc,payload) != binding:
        raise ValueError('Проверьте проект и выделение перед созданием ведомости.')
    fresh = target is None
    if not fresh:
        tag = _read(target)
        if not tag or tag['binding'] != binding or not _safe(target) or tag['snapshot'] != _signature(target):
            raise ValueError('Ведомость изменена вручную, обновление отменено.')
    lines = _lines(payload)
    tr = DB.Transaction(doc,'XYZ · Ведомость кровельной рамы')
    try:
        if tr.Start() != DB.TransactionStatus.Started:
            raise ValueError('Revit не начал создание ведомости.')
        v = _new(doc,name) if fresh else target
        _fill(v, lines, fresh)
        row=next((i for i,line in enumerate(lines,1) if line[0]=='images'),None)
        images=_insert(doc,v,row,paths,[] if fresh else tag.get('images',[]))
        doc.Regenerate()
        if not _safe(v):
            raise ValueError('Не удалось изолировать ведомость от модели.')
        if DB.FilteredElementCollector(doc,v.Id).OfCategory(_CATEGORY).WhereElementIsNotElementType().GetElementCount():
            raise ValueError('На ведомости обнаружены посторонние элементы.')
        for r,(kind,fields,_) in enumerate(lines,1):
            if kind=='images':continue
            for c,expected in enumerate(fields):
                if kind in ('caption','key'):c*=4
                actual = v.GetCellText(DB.SectionType.Header,r,c)
                if ' '.join(actual.split()) != ' '.join(expected.split()):
                    raise ValueError('Проверьте строку %s, столбец %s.' % (r,c+1))
        _write(v,binding,payload,images)
        if tr.Commit() != DB.TransactionStatus.Committed:
            raise ValueError('Revit не подтвердил запись ведомости.')
        return v
    except Exception:
        if tr.GetStatus()==DB.TransactionStatus.Started:
            tr.RollBack()
        raise
    finally:
        tr.Dispose()


def create_or_update(doc, ui, payload):
    import xyz_forms as forms
    binding = _binding(doc,payload)
    name, candidates = _available(doc,payload,binding)
    target = None
    if candidates:
        options = ['Создать отдельно · '+name]
        for v in candidates:
            data = _read(v)['payload']
            options.append('Обновить · %s · %s · %s' % (_element_name(v), data['card'], _dims(data)))
        options.append('Отмена')
        answer = forms.alert('У этого оборудования уже есть ведомость. Обновление отразится и на листах.',
                             title='Кровельные рамы', options=options)
        if not answer or answer==options[-1]:
            return
        if answer!=options[0]:
            target = candidates[options.index(answer)-1]
    result = _save(doc,payload,binding,name,target)
    try:
        ui.RequestViewChange(result)
    except Exception:
        forms.alert('Ведомость готова. Откройте в диспетчере проекта «%s».' % _element_name(result), title='Кровельные рамы')


def _saved_view(doc,active,ids):
    if isinstance(active,DB.ViewSchedule):
        return active if _read(active) else None
    if not isinstance(active,DB.ViewSheet):return None
    matches={}
    for key in ids:
        item=doc.GetElement(key)
        if isinstance(item,DB.ScheduleSheetInstance) and item.OwnerViewId==active.Id:
            v=doc.GetElement(item.ScheduleId)
            if v is not None and _read(v):matches[v.UniqueId]=v
    if len(matches)>1:raise ValueError('Выберите на листе одну ведомость рамы.')
    return next(iter(matches.values()),None)


def open_saved(doc, ids, owner):
    v=_saved_view(doc,doc.ActiveView,ids)
    if v is None:return False
    tag=_read(v)
    payload=tag['payload']
    if not payload.get('drawing'):
        raise ValueError('Для подсветки обновите старую ведомость через подбор рамы.')
    if not _safe(v) or tag['snapshot']!=_signature(v):
        raise ValueError('Ведомость изменена вручную. Подсветка могла бы не совпасть с позициями.')
    from .sheet_ui import inspect
    can_refresh=bool(payload.get('illustrated') and not doc.IsReadOnly and not doc.IsModifiable)
    if inspect(_element_name(v),payload,owner,refresh=can_refresh) and can_refresh:
        _save(doc,payload,tag['binding'],_element_name(v),v,figures_only=True)
    return True
