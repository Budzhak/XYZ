# -*- coding: utf-8 -*-
"""Отверстия в стенах. scan читает модель, place требует транзакцию вызывающего."""
from __future__ import division
import math
import json
from System import Guid
from System.Collections.Generic import List
from Autodesk.Revit.DB.ExtensibleStorage import Schema, SchemaBuilder, Entity, AccessLevel
import Autodesk.Revit.DB as DB
from Autodesk.Revit.Exceptions import RegenerationFailedException
from Autodesk.Revit.DB.Structure import StructuralType
import xyz_wall_math as G

MM = 304.8
BIC = DB.BuiltInCategory
BIP = DB.BuiltInParameter
RECT = u'Пересечение_Стена_Прямоугольное'
ROUND = u'Пересечение_Стена_Круглое'
CATS = [('OST_DuctCurves', 'duct', u'Воздуховод'), ('OST_PipeCurves', 'pipe', u'Труба'),
        ('OST_CableTray', 'tray', u'Лоток'), ('OST_Conduit', 'tray', u'Короб'),
        ('OST_DuctFitting', 'duct', u'Деталь воздуховода'),
        ('OST_PipeFitting', 'pipe', u'Деталь трубы'),
        ('OST_DuctAccessory', 'duct', u'Арматура воздуховода'),
        ('OST_PipeAccessory', 'pipe', u'Арматура трубы'),
        ('OST_CableTrayFitting', 'tray', u'Деталь лотка'),
        ('OST_ConduitFitting', 'tray', u'Деталь короба')]
W = u'ADSK_Размер_Ширина'
H = u'ADSK_Размер_Высота'
D = u'ADSK_Размер_Диаметр'
T = u'ADSK_Размер_Толщина'


def idv(eid):
    return int(eid.Value if hasattr(eid, 'Value') else eid.IntegerValue)


def title(e):
    return DB.Element.Name.GetValue(e)


def symbols(doc, circular=False):
    family = ROUND if circular else RECT
    return sorted([s for s in DB.FilteredElementCollector(doc).OfClass(DB.FamilySymbol)
                   .OfCategory(BIC.OST_GenericModel) if s.FamilyName == family], key=title)


def _pt(p):
    return (p.X*MM, p.Y*MM, p.Z*MM)


def _xyz(p):
    return DB.XYZ(p[0]/MM, p[1]/MM, p[2]/MM)


def _triangles(geometry, transform):
    if geometry is None:
        return
    for o in geometry:
        if isinstance(o, DB.GeometryInstance):
            for item in _triangles(o.GetInstanceGeometry(), transform):
                yield item
            continue
        if isinstance(o, DB.Solid) and o.Faces.Size:
            meshes = ((face.Triangulate(), face) for face in o.Faces)
        elif isinstance(o, DB.Mesh):
            meshes = ((o, None),)
        else:
            continue
        tris = []
        for mesh, face in meshes:
            planar = isinstance(face, DB.PlanarFace)
            if planar:
                n, origin = face.FaceNormal, face.Origin
            for i in range(mesh.NumTriangles):
                tri = mesh.get_Triangle(i)
                pts = []
                for j in range(3):
                    p = tri.get_Vertex(j)
                    if planar:
                        p = p.Subtract(n.Multiply(n.DotProduct(p.Subtract(origin))))
                    pts.append(_pt(transform.OfPoint(p)))
                tris.append(tuple(pts))
        if tris:
            yield tris


def _positive(element, key):
    param = element.get_Parameter(key) if not isinstance(key, basestring) else element.LookupParameter(key)
    return param.AsDouble()*MM if param is not None and param.HasValue else 0.


def _run(e, key, label):
    fitting = isinstance(e, DB.FamilyInstance)
    cm = e.MEPModel.ConnectorManager if fitting else e.ConnectorManager
    ends = [c for c in cm.Connectors if c.ConnectorType == DB.ConnectorType.End]
    if len(ends) != 2 or ends[0].Origin.DistanceTo(ends[1].Origin) < 1.e-6:
        return None
    if not fitting and not isinstance(e.Location.Curve, DB.Line):
        return None
    if ends[0].CoordinateSystem.BasisZ.DotProduct(ends[1].CoordinateSystem.BasisZ) > -.99999:
        # Иногда оба порта прямого круглого участка ориентированы одинаково.
        # Проверяем их по двум разным концам реальной линии, не по знаку нормали.
        if fitting or key!='duct' or any(c.Shape!=DB.ConnectorProfileType.Round for c in ends):
            return None
        line = e.Location.Curve
        if (abs(ends[0].Radius-ends[1].Radius)*MM>G.EPS or
                any(abs(c.CoordinateSystem.BasisZ.DotProduct(line.Direction))<.99999 for c in ends) or
                not any(all(ends[j].Origin.DistanceTo(line.GetEndPoint(j^k))*MM<=G.EPS
                            for j in (0,1)) for k in (0,1))):
            return None
    sizes = []
    for c in ends:
        circular = c.Shape == DB.ConnectorProfileType.Round
        if circular:
            w = h = 2*c.Radius*MM
            if key == 'pipe':
                w = h = max(w, _positive(e, BIP.RBS_PIPE_OUTER_DIAMETER))
            if key == 'tray':
                w = h = max(w, _positive(e, BIP.RBS_CONDUIT_OUTER_DIAM_PARAM))
        else:
            w, h = c.Width*MM, c.Height*MM
        sizes.append(dict(x=G.unit(_pt(c.CoordinateSystem.BasisX)),
                          y=G.unit(_pt(c.CoordinateSystem.BasisY)), round=circular, w=w, h=h))
    sys = e.get_Parameter(BIP.RBS_SYSTEM_NAME_PARAM)
    name = sys.AsString() if sys and sys.HasValue else None
    return dict(id=idv(e.Id), label=label, key=key, start=_pt(ends[0].Origin), end=_pt(ends[1].Origin),
                ends=sizes,
                systems=[name] if name else [])


def _box(a, b, low, high, tr, margin):
    pts = [tr.OfPoint(_xyz((x,y,z))) for x in (a[0], b[0]) for y in (a[1], b[1]) for z in (low, high)]
    m = margin / MM
    lo = DB.XYZ(min(p.X for p in pts)-m, min(p.Y for p in pts)-m, min(p.Z for p in pts)-m)
    hi = DB.XYZ(max(p.X for p in pts)+m, max(p.Y for p in pts)+m, max(p.Z for p in pts)+m)
    return DB.BoundingBoxIntersectsFilter(DB.Outline(lo, hi))


def _hidden_filters(doc, view):
    return [doc.GetElement(fid) for fid in view.GetFilters()
            if not view.GetFilterVisibility(fid) and view.GetIsFilterEnabled(fid)]


class Visible(object):
    """Отбор для конкретного экземпляра связи на активном плане, без обхода всего файла."""
    def __init__(self, doc, view, link=None):
        self.doc, self.view, self.link = doc, view, link
        self.source = link.GetLinkDocument() if link is not None else doc
        self.transform = link.GetTotalTransform() if link is not None else DB.Transform.Identity
        self.check_view = view
        self.filter_doc = doc
        self.cache = {}
        self.worksets = {}
        if link is not None:
            # Видимость связи задаётся на экземпляре либо на его типе.
            self.check_view = None
            settings = view.GetLinkOverrides(link.Id) or view.GetLinkOverrides(link.GetTypeId())
            if settings:
                mode = settings.LinkVisibilityType
                if mode == DB.LinkVisibility.Custom:
                    mode = settings.ViewFilterType
                if settings.LinkVisibilityType == DB.LinkVisibility.ByLinkView:
                    self.check_view = self.source.GetElement(settings.LinkedViewId)
                if mode == DB.LinkVisibility.ByLinkView:
                    self.filter_doc = self.source
                    view = self.source.GetElement(settings.LinkedViewId)
                elif mode != DB.LinkVisibility.ByHostView:
                    view = None
        self.filters = _hidden_filters(self.filter_doc, view) if view is not None else []
        self.temporary = self.check_view is not None and self.check_view.IsTemporaryHideIsolateActive()

    def accepts(self, e):
        v = self.check_view
        if v is not None:
            if self.source.IsWorkshared:
                key = idv(e.WorksetId)
                if key not in self.worksets:
                    self.worksets[key] = v.IsWorksetVisible(e.WorksetId)
                if not self.worksets[key]:
                    return False
            if e.IsHidden(v) or (e.Category and v.GetCategoryHidden(e.Category.Id)):
                return False
            if self.temporary and not v.IsElementVisibleInTemporaryViewMode(
                    DB.TemporaryViewMode.TemporaryHideIsolate, e.Id):
                return False
        if self.filters:
            from xyz_filters import applies
            linked = self.source if self.filter_doc is not self.source else None
            for filt in self.filters:
                if applies(self.filter_doc, filt, e, linked, self.cache)[0]:
                    return False
        return True

    def elements(self, cat, near):
        if self.link is None:
            col = DB.FilteredElementCollector(self.doc, self.view.Id)
        else:
            try:
                col = DB.FilteredElementCollector(self.doc, self.view.Id, self.link.Id)
            except Exception:
                raise ValueError(u'Не удалось проверить видимость связи «%s». Участок пропущен' % self.link.Name)
        for e in col.OfCategory(cat).WhereElementIsNotElementType().WherePasses(near):
            if self.accepts(e):
                yield e


def _contexts(host):
    yield host
    for link in DB.FilteredElementCollector(host.doc, host.view.Id).OfClass(DB.RevitLinkInstance):
        if host.accepts(link) and link.GetLinkDocument() is not None:
            yield Visible(host.doc, host.view, link)


def _source_schema(create=False):
    key = Guid('017054ea-6a91-42e5-b693-cb9f1d8a512d')
    schema = Schema.Lookup(key)
    if schema is not None or not create:
        return schema
    builder = SchemaBuilder(key)
    builder.SetSchemaName('XYZWallPassage')
    builder.SetReadAccessLevel(AccessLevel.Public)
    builder.SetWriteAccessLevel(AccessLevel.Public)
    builder.AddSimpleField('Source',str)
    return builder.Finish()


def _remember(el,row):
    data = Entity(_source_schema(True))
    data.Set[str]('Source',json.dumps([row['link_id'],row['wall_id'],sorted(row['ids'])]))
    el.SetEntity(data)


def _existing(doc, near, host, frame, report):
    # Скрытые проёмы участвуют только в защите от дублей.
    out = []
    schema = _source_schema()
    locked,origins = {},{}
    report.update(locked=locked,origins=origins)
    visible = set(idv(e.Id) for e in host.elements(BIC.OST_GenericModel,near)
                  if isinstance(e,DB.FamilyInstance) and e.Symbol.FamilyName in (RECT,ROUND))
    report['visible_openings'] = visible
    for e in DB.FilteredElementCollector(doc).OfCategory(BIC.OST_GenericModel).OfClass(DB.FamilyInstance).WherePasses(near):
        family = e.Symbol.FamilyName
        if family not in (RECT, ROUND):
            continue
        p = _pt(e.Location.Point)
        size = _positive(e, D) if family == ROUND else None
        w, h = (size, size) if size else (_positive(e,W), _positive(e,H))
        bottom = p[2] - h/2. if size else p[2]
        eid = idv(e.Id)
        item = (eid,p,w,h,bottom,_positive(e,T),G.unit(_pt(e.HandOrientation)),size)
        out.append(item)
        if eid not in visible:
            locked[eid] = u'Отверстие скрыто на плане'
        elif e.Pinned or idv(e.GroupId) != -1:
            locked[eid] = u'Отверстие закреплено или входит в группу'
        elif not G.in_frame(item,frame):
            locked[eid] = u'Обведите существующее отверстие целиком'
        if schema is not None:
            data = e.GetEntity(schema)
            if data.IsValid():
                origins[eid] = json.loads(data.Get[str]('Source'))
    return out


def _part(e, key, label, geo):
    meshes = list(_triangles(e.get_Geometry(geo), DB.Transform.Identity))
    if not meshes:
        return None
    ports, connections = [], []
    circular = bool(key=='duct' and e.Category and idv(e.Category.Id)==int(BIC.OST_DuctFitting))
    model = getattr(e, 'MEPModel', None)
    cm = getattr(model, 'ConnectorManager', None)
    if cm:
        for c in cm.Connectors:
            if c.ConnectorType != DB.ConnectorType.End:
                continue
            p = _pt(c.Origin)
            ports.append(p)
            circular = circular and c.Shape==DB.ConnectorProfileType.Round
            if c.IsConnected:
                for other in c.AllRefs:
                    if (other.ConnectorType == DB.ConnectorType.End
                            and idv(other.Owner.Id) != idv(e.Id) and c.IsConnectedTo(other)):
                        connections.append((idv(other.Owner.Id),p))
    sys = e.get_Parameter(BIP.RBS_SYSTEM_NAME_PARAM)
    name = sys.AsString() if sys and sys.HasValue else None
    return dict(id=idv(e.Id), label=label, key=key, meshes=meshes, ports=ports,
                circular=circular and len(ports)>=2,
                bounds=[(min(d),max(d)) for d in zip(*(p for mesh in meshes
                        for tri in mesh for p in tri))],
                connections=connections, systems=[name] if name else [])


def collect_area(doc, view, p1, p2, options=None):
    """p1,p2 в координатах модели (футы). Все размеры результата в мм."""
    a, b = _pt(p1), _pt(p2)
    frame = (a,b)
    if min(abs(a[0]-b[0]), abs(a[1]-b[1])) < 1:
        raise ValueError(u'Укажите прямоугольную область на плане.')
    warnings, runs, rows, slabs = [], [], [], []
    stats = dict(walls=0, links=0, slabs=0, runs=0)
    report = dict(warnings=warnings, stats=stats, passages=rows, slabs=slabs,
                  project=doc.Title, existing=[])
    report['issues'] = []
    def warn(e, message, link=None, transform=None):
        center = None
        try:
            box = e.get_BoundingBox(None)
            pt = box.Transform.OfPoint(box.Min.Add(box.Max).Multiply(.5))
            center = _pt(transform.OfPoint(pt) if transform is not None else pt)
        except Exception:
            pass
        warnings.append(message)
        report['issues'].append(dict(kind=u'Предупреждение',note=message,
            center=center,ids=[] if link else [idv(e.Id)],source=link.Name if link else u''))
    spatial = _box(a, b, -1500000, 1500000, DB.Transform.Identity, 1)
    host = Visible(doc, view)
    parts = []
    geo = DB.Options()
    geo.DetailLevel = DB.ViewDetailLevel.Fine
    # Смежные отрезки за узкой рамкой могут стыковаться с клапаном внутри стены.
    # Читаем их только через тот же отбор видимости, центр прохода остаётся в рамке.
    order = sorted(CATS,key=lambda item: not item[0].endswith(('Fitting','Accessory')))
    nearby = None
    for cat, kind, label in order:
        if options and options.get(kind, G.DEFAULTS[kind]) is None:
            continue
        family = cat.endswith(('Fitting','Accessory'))
        if parts and not family and nearby is None:
            ports = [pt for part in parts for _,pt in part['connections']]
            if ports:
                lo = tuple(min(v) for v in zip(*([a,b]+ports)))
                hi = tuple(max(v) for v in zip(*([a,b]+ports)))
                nearby = _box(lo, hi, -1500000, 1500000, DB.Transform.Identity, 1)
            else:
                nearby = spatial
        for e in host.elements(getattr(BIC, cat), nearby if nearby is not None else spatial):
            try:
                if family:
                    try:
                        part = _part(e, kind, label, geo)
                    except Exception as ex:
                        warn(e,u'Корпус %s · %s' % (e.Id, ex))
                        part = None
                    if part:
                        parts.append(part)
                        continue
                run = _run(e, kind, label)
                if run:
                    runs.append(run)
                else:
                    warn(e,u'Не удалось определить сечение · %s %s' % (label,e.Id))
            except Exception as ex:
                warn(e,u'Сеть %s · %s' % (e.Id, ex))
    stats['runs'] = len(runs)+len(parts)
    if not runs and not parts:
        return report
    zs = [r[k][2] for r in runs for k in ('start','end')]
    zs.extend(z for part in parts for z in part['bounds'][2])
    low, high = min(zs),max(zs)
    reach = 2.*G.required_margin(options or G.DEFAULTS)
    margin = max([0.] + [max(s['w'], s['h']) for r in runs for s in r['ends']]) + max(500.,reach)
    contexts = list(_contexts(host))
    stats['links'] = len(contexts)-1
    walls = []
    report['walls'] = []
    for visible in contexts:
        source, transform, link = visible.source, visible.transform, visible.link
        near = _box(a, b, low, high, transform.Inverse, margin)
        for e in visible.elements(BIC.OST_Walls, near):
            try:
                t = source.GetElement(e.GetTypeId())
                model = (t.LookupParameter(u'Группа модели') or t.LookupParameter('Model Group')) if t else None
                if model and (model.AsString() or '').strip().lower() == u'отделка стен':
                    continue
                stats['walls'] += 1
                for tris in _triangles(e.get_Geometry(geo), transform):
                    faces = G.wall_sides(tris)
                    zs = [p[2] for tri in tris for p in tri]
                    wid,lid = idv(e.Id),idv(link.Id) if link else 0
                    body = len(report['walls'])
                    xs = [p[0] for tri in tris for p in tri]
                    ys = [p[1] for tri in tris for p in tri]
                    report['walls'].append(dict(id=wid,source=lid,body=body,
                                                xy=(min(xs),min(ys),max(xs),max(ys)),
                                                zmin=min(zs),zmax=max(zs),tris=tris))
                    if faces:
                        walls.append((faces,wid,lid,link.Name if link else doc.Title,
                                      (min(zs),max(zs)),body))
            except Exception as ex:
                warn(e,u'Стена %s · %s' % (e.Id, ex),link,transform)
    for faces, wall_id, link_id, link_name, zlim, body in walls:
        for r in G.fitting_passages(faces, parts, runs):
            center = G.add(G.mul(r['axis3'],sum(r['raw'][:2])*.5),G.mul(r['normal'],r['plane']))
            if G.inside(center,a,b):
                r.update(wall_id=wall_id, link_id=link_id, source=link_name, zlim=zlim, body=body)
                rows.append(r)
        for run in runs:
            for hit in G.through(faces, run['start'], run['end']):
                if not G.inside(G.mul(G.add(hit[3], hit[4]), .5), a, b):
                    continue
                r = G.envelope(run, hit)
                r.update(wall_id=wall_id, link_id=link_id, source=link_name, zlim=zlim, body=body)
                r['kind'] = run['key']
                rows.append(r)
    if not rows:
        return report
    margin = max(1000., reach)
    points = [G.add(G.mul(r['axis3'], x), G.mul(r['normal'], y))
              for r in rows for x in r['raw'][:2]
              for y in (r['plane']-r['depth']/2., r['plane']+r['depth']/2.)]
    a = tuple(min(p[i] for p in points) for i in range(3))
    b = tuple(max(p[i] for p in points) for i in range(3))
    low, high = min(r['raw'][2] for r in rows), max(r['raw'][3] for r in rows)
    report['margin'] = margin
    # В пределах всей рамки ищем также ранее привязанные сдвинутые проёмы.
    near = _box(frame[0],frame[1],-1500000,1500000,DB.Transform.Identity,1)
    local = _box(a,b,low,high,DB.Transform.Identity,margin)
    report['existing'] = _existing(doc, DB.LogicalOrFilter(near,local), host, frame, report)
    for visible in contexts:
        source, transform, link = visible.source, visible.transform, visible.link
        near = _box(a,b,low,high,transform.Inverse,margin)
        for cat in (BIC.OST_Floors, BIC.OST_Roofs, BIC.OST_StructuralFoundation):
            for e in visible.elements(cat, near):
                try:
                    for tris in _triangles(e.get_Geometry(geo), transform):
                        slabs.append(dict(source=idv(link.Id) if link else 0, id=idv(e.Id), tris=tris))
                    stats['slabs'] += 1
                except Exception as ex:
                    raise ValueError(u'Не удалось проверить плиту %s · %s' % (e.Id, ex))
    return report


def _level_id(el):
    param = el.get_Parameter(BIP.FAMILY_LEVEL_PARAM)
    return idv(param.AsElementId() if param else el.LevelId)


def _setting_changes(doc,view,existing,opt):
    level = opt.get('level')
    tagged = None
    if existing and opt.get('tag_symbol') is not None:
        tagged = set(idv(i) for tag in DB.FilteredElementCollector(doc,view.Id).OfClass(DB.IndependentTag)
                     for i in tag.GetTaggedLocalElementIds())
    changes = {}
    for item in existing:
        eid = item[0]
        el = doc.GetElement(DB.ElementId(eid))
        diff = set()
        if level is not None and _level_id(el)!=idv(level.Id):
            diff.add('level')
        symbol = opt.get('round_symbol' if item[7] else 'symbol')
        if symbol is not None and idv(el.GetTypeId())!=idv(symbol.Id):
            diff.add('type')
        if tagged is not None and eid not in tagged:
            diff.add('tag')
        if diff:
            changes[eid] = diff
    return changes


def scan(doc, view, p1, p2, options=None):
    area = collect_area(doc, view, p1, p2, options)
    area['changes'] = _setting_changes(doc,view,area['existing'],options or {})
    return G.calculate(area, options)


def create_to_edge(doc,view,issue,options):
    center = issue['center']
    span = max(issue['dimensions'][:3]) + 500.
    p1,p2 = [_xyz((center[0]+s,center[1]+s,center[2])) for s in (-span,span)]
    area = collect_area(doc,view,p1,p2,options)
    row = G.wall_candidate(area,options,issue)
    tx = DB.Transaction(doc,u'Отверстие до края стены')
    try:
        if tx.Start()!=DB.TransactionStatus.Started:
            raise ValueError(u'Не удалось начать создание отверстия.')
        el, = place(doc,view,[row],options['symbol'],options)
        eid = idv(el.Id)
        errors = []
        if options.get('tag_symbol') is not None:
            obstacles = [row]
            for i,pt,w,h,z,d,axis,diam in area['existing']:
                if i in area.get('visible_openings',()):
                    obstacles.append(dict(center=pt,width=w,depth=d,axis3=axis,
                                          normal=(-axis[1],axis[0],0.)))
            # На уже оформленном плане учитываем также выноски соседних марок.
            busy = dict(options.get('tag_boxes',{}))
            right,up = view.RightDirection,view.UpDirection
            for tag in DB.FilteredElementCollector(doc,view.Id).OfClass(DB.IndependentTag):
                if not tag.get_BoundingBox(view):
                    continue
                l,b,r,t = _tag_bounds(tag,view,right,up)
                head = tag.TagHeadPosition
                x,y = head.DotProduct(right),head.DotProduct(up)
                busy[idv(tag.Id)] = (x+l,y+b,x+r,y+t)
            errors = tag_openings(doc,view,[el],[row],dict(options,tag_boxes=busy),obstacles)
        if tx.Commit()!=DB.TransactionStatus.Committed:
            raise ValueError(u'Revit отменил создание отверстия.')
    finally:
        if tx.GetStatus()==DB.TransactionStatus.Started:
            tx.RollBack()
        tx.Dispose()
    issue.update(kind=u'До края стены',related=[eid])
    issue.pop('dimensions',None)
    return u'Создан проём %s. ' % eid + (u'Ошибка марки. '+errors[0] if errors else
                                       u'Проверьте выступающую часть сети.')


def _set(e, name, size):
    p = e.LookupParameter(name)
    if p and p.HasValue and p.StorageType==DB.StorageType.Double and abs(p.AsDouble()*MM-size)<=G.EPS:
        return
    if p is None or p.IsReadOnly or p.StorageType != DB.StorageType.Double or not p.Set(size/MM):
        raise ValueError(u'Не удалось задать %s в семействе %s.' % (name, e.Symbol.FamilyName))


def place(doc, view, rows, symbol, options=None):
    """Только подтверждённые отверстия. Вызывающая команда управляет транзакцией."""
    opt = options or {}
    level = opt.get('level') or view.GenLevel
    out = []
    workset = next((w for w in DB.FilteredWorksetCollector(doc).OfKind(DB.WorksetKind.UserWorkset)
                    if w.Name.lower() == u'db_отверстия'), None) if doc.IsWorkshared else None
    for r in rows:
        confirmed = r.get('confirmed_edge') and r.get('wall_only') and r['status']=='new'
        if r['status'] not in ('new','update') or (r['cut'] > G.EPS and not confirmed and not opt.get('allow_clipped')):
            continue
        chosen = opt.get('round_symbol') if r['round'] else symbol
        if chosen is None:
            raise ValueError(u'Выберите тип отверстия для каждого сечения.')
        if not chosen.IsActive:
            chosen.Activate()
            doc.Regenerate()
        pt = _xyz(r['center'])
        if r['round']:
            pt = pt.Add(DB.XYZ(0,0,r['height']/2./MM))
        update = r['status']=='update'
        if update:
            el = doc.GetElement(DB.ElementId(r['existing_id']))
            if not el or el.Pinned or idv(el.GroupId)!=-1:
                raise ValueError(u'Проём недоступен для изменения')
            if idv(el.GetTypeId()) != idv(chosen.Id):
                el.Symbol = chosen
                doc.Regenerate()
        else:
            el = doc.Create.NewFamilyInstance(pt, chosen, level, StructuralType.NonStructural)
        if r['round']:
            _set(el, D, r['width'])
        else:
            _set(el, W, r['width'])
            _set(el, H, r['height'])
        _set(el, T, r['depth'])
        if workset and not update:
            ws = el.get_Parameter(BIP.ELEM_PARTITION_PARAM)
            if ws and not ws.IsReadOnly:
                ws.Set(int(workset.Id.IntegerValue))
        systems = u', '.join(r['systems'])
        p = el.LookupParameter(u'ИмяСистемы')
        if p and not p.IsReadOnly and p.StorageType == DB.StorageType.String and systems:
            p.Set(systems)
        angle = math.atan2(r['axis3'][1],r['axis3'][0]) - el.Location.Rotation
        if update:
            angle = (angle+math.pi/2.) % math.pi - math.pi/2.
        if abs(angle) > 1e-8:
            axis = DB.Line.CreateUnbound(el.Location.Point,DB.XYZ.BasisZ)
            DB.ElementTransformUtils.RotateElement(doc,el.Id,axis,angle)
        _remember(el,r)
        out.append((el, pt))
    if out:
        doc.Regenerate()
        for e, p in out:
            diff = p.Subtract(e.Location.Point)
            if diff.GetLength()*MM > G.EPS:
                DB.ElementTransformUtils.MoveElement(doc, e.Id, diff)
        doc.Regenerate()
        if any(e.Location.Point.DistanceTo(p)*MM > .1 for e,p in out):
            raise ValueError(u'Не удалось разместить отверстия. Проверьте семейство и привязку к уровню.')
        for (e,pt),r in zip(out,rows):
            if r['status']=='new':
                _verify_level(e,level,pt)
            sizes = [(D,r['width'])] if r['round'] else [(W,r['width']),(H,r['height'])]
            if (any(abs(_positive(e,k)-v)>.1 for k,v in sizes+[(T,r['depth'])])
                    or abs(G.dot(G.unit(_pt(e.HandOrientation)),r['axis3']))<.999999):
                raise ValueError(u'Семейство не приняло расчётные размеры или поворот')
    return [e for e, p in out]


def _tags_for(doc, updates):
    ids = set(i for r in updates for i in [r['existing_id']]+r['absorb'])
    result = dict((i,[]) for i in ids)
    for tag in DB.FilteredElementCollector(doc).OfClass(DB.IndependentTag):
        for eid in tag.GetTaggedLocalElementIds():
            i = idv(eid)
            if i in ids:
                result[i].append(tag)
    return result


def _tag_state(tag):
    refs = list(tag.GetTaggedReferences())
    if len(refs)!=1 or tag.Pinned or idv(tag.GroupId)!=-1 or tag.IsOrphaned:
        raise ValueError(u'Есть закреплённая, групповая или общая марка')
    ref = refs[0]
    free = tag.HasLeader and tag.LeaderEndCondition==DB.LeaderEndCondition.Free
    return (tag,tag.TagHeadPosition,tag.GetLeaderEnd(ref) if free else None,
            tag.GetLeaderElbow(ref) if tag.HasLeader and tag.HasLeaderElbow(ref) else None)


def _redirect_tag(tag, el):
    # Сначала добавляем новую ссылку. Исходная марка, тип и вид сохраняются.
    before = List[DB.Reference]()
    before.Add(next(iter(tag.GetTaggedReferences())))
    after = List[DB.Reference]()
    after.Add(DB.Reference(el))
    try:
        tag.AddReferences(after)
        tag.RemoveReferences(before)
    except RegenerationFailedException:
        raise
    except Exception:
        raise ValueError(u'Revit не разрешил перенести привязку марки')


def _restore_tag(doc, el, state, row):
    tag,head,end,elbow = state
    refs = list(tag.GetTaggedReferences())
    if len(refs)!=1 or idv(refs[0].ElementId)!=idv(el.Id):
        raise ValueError(u'Не удалось сохранить привязку марки')
    ref = refs[0]
    tag.TagHeadPosition = head
    anchor = None
    if end is not None:
        anchor = _xyz(G.leader_target(row,_pt(end)))
        tag.SetLeaderEnd(ref,anchor)
        if elbow is not None:
            v = doc.GetElement(tag.OwnerViewId)
            delta = elbow.Subtract(end)
            right,up = v.RightDirection,v.UpDirection
            # Если стрелка сместилась поперёк старой выноски, сохраняем
            # положение подписи и делаем прямоугольное колено.
            along = right if abs(delta.DotProduct(right))>=abs(delta.DotProduct(up)) else up
            across = up if along is right else right
            shift = anchor.Subtract(end)
            if abs(shift.DotProduct(across))*MM>.1:
                elbow = elbow.Add(along.Multiply(anchor.Subtract(elbow).DotProduct(along)))
            elif abs(shift.DotProduct(along))*MM>.1:
                elbow = elbow.Add(along.Multiply(shift.DotProduct(along)*.5))
    if elbow is not None:
        tag.SetLeaderElbow(ref,elbow)
    return tag,head,anchor,elbow


def _tag_moved(doc, el, target, projected=False):
    tag,head,end,elbow = target
    refs = list(tag.GetTaggedReferences())
    if tag.IsOrphaned or len(refs)!=1 or idv(refs[0].ElementId)!=idv(el.Id):
        raise ValueError(u'Не удалось сохранить привязку марки')
    ref = refs[0]
    def moved(actual, desired):
        if actual.DistanceTo(desired)*MM<=.1:
            return False
        if not projected:
            return True
        # Глубина от плоскости собственного вида марки на чертеже не видна.
        view = doc.GetElement(tag.OwnerViewId)
        delta = actual.Subtract(desired)
        return math.hypot(delta.DotProduct(view.RightDirection),
                          delta.DotProduct(view.UpDirection))*MM>.1
    return (moved(tag.TagHeadPosition,head) or
            (end is not None and moved(tag.GetLeaderEnd(ref),end)) or
            (elbow is not None and (not tag.HasLeaderElbow(ref) or
                                   moved(tag.GetLeaderElbow(ref),elbow))))


def _update_one(doc, view, row, options, tags):
    keep = row['existing_id']
    ids = [keep]+row['absorb']
    original = doc.GetElement(DB.ElementId(keep))
    level = options.get('level')
    # Если изменена только привязка, не перезаписываем геометрию, системы и выноски.
    if row.get('keep_geometry'):
        if level is not None and _level_id(original)!=idv(level.Id):
            _change_level(doc,original,level,tags[keep])
        return original,any(idv(t.OwnerViewId)==idv(view.Id) for t in tags[keep])
    snapshots = [(i,_tag_state(t)) for i in ids for t in tags[i]]
    old_level = idv(original.LevelId)
    el, = place(doc,view,[row],options['symbol'],options)
    if level is not None:
        point = el.Location.Point
        if _level_id(el)!=idv(level.Id):
            _change_level(doc,el,level,[])
    elif idv(el.LevelId)!=old_level:
        raise ValueError(u'При пересчёте изменился уровень')
    for i,state in snapshots:
        if i!=keep:
            _redirect_tag(state[0],el)
    doc.Regenerate()
    for i in row['absorb']:
        other = doc.GetElement(DB.ElementId(i))
        if not other or other.Pinned or idv(other.GroupId)!=-1:
            raise ValueError(u'Нельзя объединить закреплённый или групповой проём')
        removed = set(idv(eid) for eid in doc.Delete(other.Id))
        if removed!={i}:
            raise ValueError(u'Объединение затрагивает зависимые элементы')
    doc.Regenerate()
    targets = [_restore_tag(doc,el,state,row) for _,state in snapshots]
    doc.Regenerate()
    # После переноса ссылки Revit может сдвинуть марку при первой регенерации.
    # Повторяем по исходному снимку, чтобы не накопить смещение колена.
    retry = [state for (_,state),target in zip(snapshots,targets) if _tag_moved(doc,el,target)]
    if retry:
        for state in retry:
            _restore_tag(doc,el,state,row)
        doc.Regenerate()
    if level is not None:
        _verify_level(el,level,point)
    tagged = False
    for target in targets:
        tag = target[0]
        if _tag_moved(doc,el,target,True):
            raise ValueError(u'Сместилась марка %s на виде' % idv(tag.Id))
        if idv(tag.OwnerViewId)==idv(view.Id):
            tagged = True
    return el,tagged


def update_openings(doc,view,updates,options):
    tags = _tags_for(doc,updates)
    needs_tags = []
    for row in updates:
        sub = DB.SubTransaction(doc)
        try:
            if sub.Start()!=DB.TransactionStatus.Started:
                raise RuntimeError(u'Не удалось начать обновление')
            el,tagged = _update_one(doc,view,row,options,tags)
            reserved = {}
            if row.get('split_count') and tagged and options.get('tag_symbol') is not None:
                # После разделения не располагать вторую марку поверх старой.
                # Габарит с выноской резервирует и место для её стрелки.
                for tag in tags[row['existing_id']]:
                    if idv(tag.OwnerViewId)!=idv(view.Id):
                        continue
                    right,up = view.RightDirection,view.UpDirection
                    l,b,r,t = _tag_bounds(tag,view,right,up)
                    head = tag.TagHeadPosition
                    x,y = head.DotProduct(right),head.DotProduct(up)
                    reserved[idv(tag.Id)] = (x+l,y+b,x+r,y+t)
            if sub.Commit()!=DB.TransactionStatus.Committed:
                raise ValueError(u'Revit отменил обновление')
            if reserved:
                options.setdefault('tag_boxes',{}).update(reserved)
            if not tagged:
                needs_tags.append((el,row))
        except RegenerationFailedException:
            sub.RollBack()
            raise
        except Exception as ex:
            if sub.GetStatus()==DB.TransactionStatus.Started:
                sub.RollBack()
            row.update(status='conflict',note=u'Проём %s сохранён. %s' %
                       (row['existing_id'],unicode(ex).split('\n')[0][:85]))
        finally:
            sub.Dispose()
    return needs_tags


def _verify_level(el,level,point):
    if _level_id(el)!=idv(level.Id):
        raise ValueError(u'Семейство не приняло выбранный уровень')
    if el.Location.Point.DistanceTo(point)*MM>.1:
        raise ValueError(u'Изменились координаты отверстия')
    elevation = el.get_Parameter(BIP.INSTANCE_ELEVATION_PARAM)
    if not elevation or not elevation.HasValue:
        elevation = el.get_Parameter(BIP.INSTANCE_FREE_HOST_OFFSET_PARAM)
    if not elevation or not elevation.HasValue:
        raise ValueError(u'Не удалось проверить отметку от уровня')
    if abs(elevation.AsDouble()-(point.Z-level.ProjectElevation))*MM>.1:
        raise ValueError(u'Не совпала отметка от уровня')


def _change_level(doc,el,level,tags):
    if el.Pinned or idv(el.GroupId)!=-1:
        raise ValueError(u'Отверстие закреплено или входит в группу')
    param = el.get_Parameter(BIP.FAMILY_LEVEL_PARAM)
    if not param or param.IsReadOnly:
        raise ValueError(u'Уровень недоступен для изменения')
    pt,rotation = el.Location.Point,el.Location.Rotation
    keys = (D,T) if el.Symbol.FamilyName==ROUND else (W,H,T)
    sizes = [_positive(el,k) for k in keys]
    saved = [_tag_state(tag) for tag in tags]
    if not param.Set(level.Id):
        raise ValueError(u'Не удалось назначить уровень')
    doc.Regenerate()
    # Абсолютная точка вставки: низ прямоугольника либо центр круга.
    offset = pt.Z-level.ProjectElevation
    if abs(el.Location.Point.Z-pt.Z)*MM>G.EPS:
        for key in (BIP.INSTANCE_ELEVATION_PARAM,BIP.INSTANCE_FREE_HOST_OFFSET_PARAM):
            p = el.get_Parameter(key)
            if p and not p.IsReadOnly and p.StorageType==DB.StorageType.Double:
                if p.Set(offset):
                    doc.Regenerate()
                    break
    delta = pt.Subtract(el.Location.Point)
    if delta.GetLength()*MM>G.EPS:
        DB.ElementTransformUtils.MoveElement(doc,el.Id,delta)
        doc.Regenerate()
    for tag,head,end,elbow in saved:
        ref = next(iter(tag.GetTaggedReferences()))
        if tag.TagHeadPosition.DistanceTo(head)*MM>.01:
            tag.TagHeadPosition = head
        if end is not None and tag.GetLeaderEnd(ref).DistanceTo(end)*MM>.01:
            tag.SetLeaderEnd(ref,end)
        if elbow is not None and (not tag.HasLeaderElbow(ref) or tag.GetLeaderElbow(ref).DistanceTo(elbow)*MM>.01):
            tag.SetLeaderElbow(ref,elbow)
    doc.Regenerate()
    _verify_level(el,level,pt)
    if (abs(el.Location.Rotation-rotation)>1.e-6 or
            any(abs(_positive(el,k)-v)>.1 for k,v in zip(keys,sizes))):
        raise ValueError(u'Изменилась геометрия проёма')
    for tag,head,end,elbow in saved:
        ref = next(iter(tag.GetTaggedReferences()))
        if (tag.IsOrphaned or idv(ref.ElementId)!=idv(el.Id) or
                tag.TagHeadPosition.DistanceTo(head)*MM>.1 or
                (end is not None and tag.GetLeaderEnd(ref).DistanceTo(end)*MM>.1) or
                (elbow is not None and tag.GetLeaderElbow(ref).DistanceTo(elbow)*MM>.1)):
            raise ValueError(u'Не удалось сохранить выноску')
    return offset*MM


def tag_symbols(doc, view):
    # В части проектов M набрана кириллицей. Сначала используемый на плане тип.
    result = []
    for symbol in DB.FilteredElementCollector(doc).OfClass(DB.FamilySymbol):
        if (symbol.FamilyName or u'').strip().lower().replace(u'м', u'm') == u'db_m_отверстия':
            result.append(symbol)
    if len(result) > 1:
        used = set(idv(tag.GetTypeId()) for tag in
                   DB.FilteredElementCollector(doc, view.Id).OfClass(DB.IndependentTag))
        result.sort(key=lambda s: (idv(s.Id) not in used, title(s)))
    return result


def _tag_bounds(tag, view, right, up):
    # Без выноски точка привязки всё ещё может попадать в габарит Revit.
    # На плане ставим марку по центру элемента до замера.
    box = tag.get_BoundingBox(view)
    if box is None:
        raise ValueError(u'Марка скрыта на виде')
    h = tag.TagHeadPosition
    pts = [box.Transform.OfPoint(DB.XYZ(x,y,box.Min.Z)).Subtract(h)
           for x in (box.Min.X,box.Max.X) for y in (box.Min.Y,box.Max.Y)]
    u = [p.DotProduct(right) for p in pts]
    v = [p.DotProduct(up) for p in pts]
    return min(u),min(v),max(u),max(v)


def _place_tag(doc, view, el, row, options, occupied):
    symbol = options['tag_symbol']
    if not symbol.IsActive:
        symbol.Activate()
    anchor = el.Location.Point
    right, up = view.RightDirection, view.UpDirection
    tag = DB.IndependentTag.Create(doc, symbol.Id, view.Id, DB.Reference(el), False,
                                   DB.TagOrientation.Horizontal, anchor)
    doc.Regenerate()
    if not tag or not (tag.TagText or '').strip().strip('?'):
        raise ValueError(u'Проверьте тип марки и её параметры')
    rel = _tag_bounds(tag, view, right, up)
    uv = anchor.DotProduct(right), anchor.DotProduct(up)
    wall = DB.XYZ(*row['axis3'])
    axis = wall.DotProduct(right), wall.DotProduct(up)
    head, near, rect = G.tag_position(uv, rel, options['direction'], axis, row['width']/MM,
                                     row['depth']/MM, view.Scale/MM, occupied)
    _align_leader(doc, view, tag, anchor, uv, head, near)
    return idv(tag.Id), rect


def _align_leader(doc, view, tag, anchor, uv, head, near):
    right, up = view.RightDirection, view.UpDirection
    def world(pt):
        return anchor.Add(right.Multiply(pt[0]-uv[0])).Add(up.Multiply(pt[1]-uv[1]))
    tag.HasLeader = True
    tag.LeaderEndCondition = DB.LeaderEndCondition.Free
    ref = next(iter(tag.GetTaggedReferences()))
    tag.TagHeadPosition = world(head)
    tag.SetLeaderEnd(ref, anchor)
    # От центра отверстия до середины ближней стороны рамки.
    mid = world(((near[0]+uv[0])/2.,(near[1]+uv[1])/2.))
    tag.SetLeaderElbow(ref, mid)
    doc.Regenerate()
    end = tag.GetLeaderEnd(ref)
    across = up if near[1] == uv[1] else right
    offsets = [end.Subtract(anchor), tag.TagHeadPosition.Subtract(world(head))]
    if tag.HasLeaderElbow(ref):
        offsets.append(tag.GetLeaderElbow(ref).Subtract(anchor))
    if any(abs(delta.DotProduct(across))*MM > 0.1 for delta in offsets):
        raise ValueError(u'Не удалось выровнять выноску')


def opening_tag(doc, view, ref):
    tag = doc.GetElement(ref.ElementId)
    if not isinstance(tag, DB.IndependentTag) or idv(tag.OwnerViewId) != idv(view.Id):
        raise ValueError(u'Выберите марку отверстия на этом плане')
    family = doc.GetElement(tag.GetTypeId()).FamilyName or u''
    if family.strip().lower().replace(u'м', u'm') != u'db_m_отверстия':
        raise ValueError(u'Можно переместить только db_M_Отверстия')
    if tag.Pinned or tag.IsOrphaned or len(list(tag.GetTaggedReferences())) != 1:
        raise ValueError(u'Марка закреплена или нет однозначной привязки')
    return tag


def move_tag(doc, view, tag, target, options):
    ref = next(iter(tag.GetTaggedReferences()))
    if tag.HasLeader and tag.LeaderEndCondition == DB.LeaderEndCondition.Free:
        anchor = tag.GetLeaderEnd(ref)
    else:
        el = doc.GetElement(ref.ElementId)
        if el is None or not isinstance(el.Location, DB.LocationPoint):
            raise ValueError(u'Не найдена точка отверстия')
        anchor = el.Location.Point
    right, up = view.RightDirection, view.UpDirection
    uv = anchor.DotProduct(right), anchor.DotProduct(up)
    pick = target.DotProduct(right), target.DotProduct(up)
    tx = DB.Transaction(doc, u'Перенести марку отверстия')
    try:
        if tx.Start() != DB.TransactionStatus.Started:
            raise ValueError(u'Марка недоступна для изменения')
        # Измеряем саму подпись без старой линии, в том числе у ранее созданных марок.
        tag.HasLeader = False
        tag.TagHeadPosition = anchor
        doc.Regenerate()
        rel = _tag_bounds(tag, view, right, up)
        head, near, rect = G.moved_tag_position(uv, rel, pick, 3.*view.Scale/MM)
        _align_leader(doc, view, tag, anchor, uv, head, near)
        if tx.Commit() != DB.TransactionStatus.Committed:
            raise ValueError(u'Revit отменил перенос марки')
    except Exception:
        if tx.GetStatus() == DB.TransactionStatus.Started:
            tx.RollBack()
        raise
    finally:
        tx.Dispose()
    options.setdefault('tag_boxes', {})[idv(tag.Id)] = rect


def tag_openings(doc, view, placed, rows, options, area_rows=None):
    # Ошибка конкретной марки не должна отменять корректные отверстия.
    errors = []
    occupied = options.setdefault('tag_boxes', {})
    area_rows = area_rows or rows
    obstacles = None
    for el, row in zip(placed, rows):
        sub = DB.SubTransaction(doc)
        try:
            if sub.Start() != DB.TransactionStatus.Started:
                raise RuntimeError(u'Не удалось начать маркировку')
            if obstacles is None:
                right, up = view.RightDirection, view.UpDirection
                obstacles = [G.opening_box(r, (right.X,right.Y), (up.X,up.Y), MM)
                             for r in area_rows if 'center' in r]
            tid, rect = _place_tag(doc, view, el, row, options, list(occupied.values())+obstacles)
            if sub.Commit() != DB.TransactionStatus.Committed:
                raise RuntimeError(u'Revit отменил маркировку')
            occupied[tid] = rect
        except RegenerationFailedException:
            sub.RollBack()
            raise
        except Exception as ex:
            if sub.GetStatus() == DB.TransactionStatus.Started:
                sub.RollBack()
            row['tag_error'] = unicode(ex)
            errors.append(unicode(ex))
        finally:
            sub.Dispose()
    return errors
