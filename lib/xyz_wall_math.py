# -*- coding: utf-8 -*-
"""Расчёт отверстий в миллиметрах. Не требует открытого документа."""
from __future__ import division
from math import sqrt, ceil, hypot

EPS = 0.01
WALL_EDGE_TOL_MM = 0.5  # Только стык сети с верхом/низом стены.
LIMIT = 10000.
DEFAULTS = dict(duct=75., pipe=50., tray=50., step=10., web=0.,
                merge=True, allow_clipped=False, all_slabs=True, round=False, snap=0.)


def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def mul(a, k):
    return tuple(x * k for x in a)


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    return (a[1]*b[2] - a[2]*b[1], a[2]*b[0] - a[0]*b[2], a[0]*b[1] - a[1]*b[0])


def unit(a):
    return mul(a, 1. / sqrt(dot(a, a)))


def along(a):
    """Единое направление у противоположных граней."""
    return mul(a, -1) if a[0] < -1e-6 or (abs(a[0]) <= 1e-6 and a[1] < 0.) else a


def inside(p, a, b):
    return all(min(lo, hi)-EPS <= x <= max(lo, hi)+EPS for x, lo, hi in zip(p[:2], a, b))


def wall_sides(tris):
    # В IFC плоская грань иногда разбита на несколько треугольных граней.
    out = []
    for a, b, c in tris:
        u, v = sub(b, a), sub(c, a)
        n = cross(u, v)
        if dot(n, n) < EPS*EPS or abs(n[2]) > 1e-5 * hypot(n[0], n[1]):
            continue
        out.append((a, u, v, unit((n[0], n[1], 0.))))
    # Исключаем торцы длинной стены. В отличие от длины ребра,
    # размах всех вершин устойчив к разбиению граней в IFC.
    if not out:
        return []
    vertices = [p for tri in tris for p in tri]
    keep = {}
    for _, _, _, n in out:
        key = tuple(round(v, 6) for v in along(n))
        if key in keep:
            continue
        x = [dot(p, n) for p in vertices]
        y = [dot(p, (-n[1], n[0], 0)) for p in vertices]
        keep[key] = max(y)-min(y) >= max(x)-min(x)-EPS
    return [face for face in out if keep[tuple(round(v, 6) for v in along(face[3]))]]


def through(faces, start, end):
    """Вход и выход только через реальные вертикальные грани, включая торцы отрезка."""
    d = sub(end, start)
    length = sqrt(dot(d, d))
    hits = []
    for a, u, v, normal in faces:
        den = dot(d, normal)
        if abs(den) < EPS:
            continue
        t = dot(sub(a, start), normal) / den
        if t * length < -EPS or (t-1) * length > EPS:
            continue
        hit = add(start, mul(d, t))
        w = sub(hit, a)
        n = cross(u, v)
        nn = dot(n, n)
        x, y = dot(cross(w, v), n)/nn, dot(cross(u, w), n)/nn
        if min(x, y, 1.-x-y) < -1e-7:
            continue
        if not any(abs(t-k[0])*length <= EPS for k in hits):
            hits.append((t, hit, normal))
    hits.sort(key=lambda h: h[0])
    for i in range(0, len(hits)-1, 2):
        t, a, n = hits[i]
        s, b, n2 = hits[i+1]
        if abs(dot(n, n2)) < .99999:
            continue
        axis = along((n[1], -n[0], 0.))
        normal = (-axis[1], axis[0], 0.)
        depth = abs(dot(sub(a, b), normal))
        if depth > EPS:
            yield axis, normal, round(depth, 2), a, b, t, s


def envelope(run, hit):
    """Проекция наружного сечения самой сети на обе грани стены с учётом уклона и поворота."""
    axis, normal, depth, a, b, t, s = hit
    d = sub(run['end'], run['start'])
    den = dot(normal, d)
    def span(section, direction):
        # q --> q - d * (q.n)/(d.n) вдоль трассы на плоскость стены.
        v = sub(direction, mul(normal, dot(direction, d)/den))
        x = dot(section['x'], v) * section['w']/2
        y = dot(section['y'], v) * section['h']/2
        return hypot(x, y) if section['round'] else abs(x) + abs(y)

    bounds = []
    for pt, f in ((a, t), (b, s)):
        limits = []
        for vec in (axis, (0., 0., 1.)):
            first, last = (span(sec, vec) for sec in run['ends'])
            r = first + (last-first)*f
            c = dot(pt, vec)
            limits.extend((c-r, c+r))
        bounds.append(limits)
    l, r, low, high = [min(values) if i % 2 == 0 else max(values) for i, values in enumerate(zip(*bounds))]
    center = dot(normal, mul(add(a, b), .5))
    return dict(axis3=axis, normal=normal, depth=depth, plane=center,
                raw=(l, r, low, high), ids=[run['id']], kinds=[run['label']],
                systems=sorted(set(run['systems'])),
                circular=all(e['round'] for e in run['ends']) and
                abs(dot(unit(d), normal)) > .999999 and abs((r-l)-(high-low)) < EPS)


def _clip(vertices, coordinate, low, sign):
    if not vertices:
        return []
    out = []
    prev = vertices[-1]
    d = sign * (prev[coordinate] - low)
    for cur in vertices:
        e = sign * (cur[coordinate] - low)
        if (d >= 0) != (e >= 0):
            out.append(add(prev, mul(sub(cur, prev), d / (d - e))))
        if e >= 0:
            out.append(cur)
        prev, d = cur, e
    return out


def _bands(faces, parts):
    # Проверяем реальные треугольники стен лучами у корпуса и его портов.
    # Не продолжаем ось короткой трубы на всю толщину стены.
    normals = {}
    vertices = [p for a,u,v,n in faces for p in (a,add(a,u),add(a,v))]
    for a,u,v,n in faces:
        axis = along((n[1],-n[0],0.))
        normals[tuple(round(x,6) for x in axis)] = (-axis[1],axis[0],0.)
    seen = set()
    for normal in normals.values():
        coords = [dot(p, normal) for p in vertices]
        lo, hi = min(coords)-1., max(coords)+1.
        for part in parts:
            center = tuple((lo+hi)*.5 for lo,hi in part['bounds'])
            for p in [center]+part['ports']:
                c = dot(normal,p)
                a, b = add(p,mul(normal,lo-c)), add(p,mul(normal,hi-c))
                for axis,n,depth,x,y,_,_ in through(faces,a,b):
                    mid = dot(n,mul(add(x,y),.5))
                    key = tuple(round(v,5) for v in axis)+(round(mid,2),depth)
                    if key not in seen:
                        seen.add(key)
                        yield axis,n,mid,depth


def _body_slice(part, axis, n, front, back):
    # Только часть корпуса внутри стены. Привод или фланец за стеной не меняет размер.
    pts, intervals = [], []
    for mesh in part['meshes']:
        coords = [dot(p,n) for tri in mesh for p in tri]
        if max(coords) <= front+EPS or min(coords) >= back-EPS:
            continue
        intervals.append((max(min(coords),front),min(max(coords),back)))
        for tri in mesh:
            local = [(dot(axis,p),dot(n,p),p[2]) for p in tri]
            pts.extend(_clip(_clip(local,1,front,1),1,back,-1))
    if not pts:
        return None
    x,y,z = zip(*pts)
    # В плоскости отверстия сохраняем только срез детали в толще стены.
    profile = [(u,v,0.) for u,v in zip(x,z)] if part.get('circular') else None
    return (min(x),max(x),min(z),max(z)),intervals,profile


def _stub_slice(run, axis, n, front, back):
    a,d = run['start'],sub(run['end'],run['start'])
    den = dot(d,n)
    if abs(den) < EPS:
        return None
    t,s = sorted((v-dot(a,n))/den for v in (front,back))
    t,s = max(0.,t),min(1.,s)
    if (s-t)*abs(den) <= EPS:
        return None
    x,y = add(a,mul(d,t)),add(a,mul(d,s))
    row = envelope(run,(axis,n,back-front,x,y,t,s))
    lo,hi = sorted([dot(n,x),dot(n,y)])
    l,r,b,t = row['raw']
    profile = [((l+r)*.5,(b+t)*.5,(r-l)*.5)] if row['circular'] else None
    return row['raw'],[(lo,hi)],profile


def fitting_passages(faces, parts, runs):
    """Корпус или связанная сборка должны пройти обе грани одной стены."""
    if not faces or not parts:
        return
    # Не разворачиваем детальную сетку для удалённых стен на том же плане.
    bounds = [(min(v),max(v)) for v in zip(*(p for a,u,v,n in faces
              for p in (a,add(a,u),add(a,v))))]
    parts = [part for part in parts if all(hi >= lo2-EPS and lo <= hi2+EPS
             for (lo,hi),(lo2,hi2) in zip(bounds,part['bounds']))]
    if not parts:
        return
    by_id = dict((item['id'],item) for item in runs+parts)
    for axis,n,mid,depth in _bands(faces,parts):
        front,back = mid-depth/2.,mid+depth/2.
        slices,edges = {},{}
        for part in parts:
            i = part['id']
            span = _body_slice(part,axis,n,front,back)
            if not span:
                continue
            slices[i] = span
            for j,point in part['connections']:
                if j not in by_id or by_id[j]['key'] != part['key']:
                    continue
                if not front-EPS <= dot(n,point) <= back+EPS:
                    continue
                if 'meshes' not in by_id[j]:
                    stub = _stub_slice(by_id[j],axis,n,front,back)
                    if not stub:
                        continue
                    slices[j] = stub
                edges.setdefault(i,set()).add(j)
                edges.setdefault(j,set()).add(i)
        remaining = set(slices)
        while remaining:
            todo = [remaining.pop()]
            ids = []
            while todo:
                i = todo.pop()
                ids.append(i)
                for j in edges.get(i,()):
                    if j in remaining:
                        remaining.remove(j)
                        todo.append(j)
            spans = [slices[i] for i in ids]
            reach = front
            for lo,hi in sorted(pair for _,intervals,_ in spans for pair in intervals):
                if lo > reach+EPS:
                    break
                reach = max(reach,hi)
            if reach < back-EPS:
                continue
            raw = tuple((max if k%2 else min)(values)
                        for k,values in enumerate(zip(*(span[0] for span in spans))))
            if raw[1]-raw[0] < EPS or raw[3]-raw[2] < EPS:
                continue
            # Подтверждение в месте сборки исключает пустоты, проёмы и продолжение за торцом.
            center = add(mul(axis,(raw[0]+raw[1])*.5),(0.,0.,(raw[2]+raw[3])*.5))
            a,b = add(center,mul(n,front-1)),add(center,mul(n,back+1))
            if not any(abs(hit[2]-depth)<EPS and abs(dot(hit[0],axis))>.99999
                       for hit in through(faces,a,b)):
                continue
            items = [by_id[i] for i in ids]
            profile = None
            if all(span[2] for span in spans):
                profile = [pt for span in spans for pt in span[2]]
            yield dict(axis3=axis,normal=n,depth=depth,plane=mid,raw=raw,ids=sorted(ids),
                       kinds=sorted(set(r['label'] for r in items)),kind=items[0]['key'],
                       systems=sorted(set(s for r in items for s in r['systems'])),circular=bool(profile),profile=profile)


def slab_range(tris, axis, normal, l, r, front, back):
    """Фактические отметки плиты под всей площадью отверстия, включая наклонные плиты."""
    z = []
    for tri in tris:
        pts = [(dot(axis, p), dot(normal, p), p[2]) for p in tri]
        for c, value, sign in ((0,l,1), (0,r,-1), (1,front,1), (1,back,-1)):
            pts = _clip(pts, c, value, sign)
            if not pts:
                break
        if len(pts) >= 3 and abs(sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(pts,pts[1:]+pts[:1]))) > EPS:
            z.extend(p[2] for p in pts)
    return (min(z), max(z)) if z else None


def _expand(a, b, pad, step, snap, centered):
    left, right = a-pad, b+pad
    size = right-left
    if snap:
        if centered:
            center = round((left+right)*.5 / snap)*snap
            size = 2*max(center-left, right-center)
        else:
            left = -ceil(-left/snap)*snap
            size = right-left
    else:
        center = (left+right)*.5
    if step:
        size = ceil((size-EPS)/step)*step
    if centered:
        left = center - size*.5
    return left, left+size


def _fits_profile(row,left,right,bottom,top):
    # До края окружности должны помещаться и вершины детали, и целые
    # круглые сечения примыкающих отрезков с запасом на каждой стороне.
    profile = row.get('profile')
    if not profile:
        return True
    x,z = (left+right)*.5,(bottom+top)*.5
    radius = (right-left)*.5-row['pads'][0]
    return all(hypot(u-x,v-z)+r<=radius+EPS for u,v,r in profile)


def finish(row, slabs, opt):
    l, r, low, high = row['wanted']
    base, top = low, high
    zmin, zmax = row.get('zlim', (low, high))
    base, top = max(base, zmin), min(top, zmax)
    front = row['plane'] - row['depth']/2
    back = row['plane'] + row['depth']/2
    center = sum(row['raw'][2:])/2.
    row['ignored_slabs'] = []
    blocker = None
    row['slab_above'] = row['slab_below'] = None
    for slab in slabs:
        tris = slab['tris'] if isinstance(slab, dict) else slab
        z = slab_range(tris, row['axis3'], row['normal'], l, r, front, back)
        if not z:
            continue
        # Учитываем плиты всех моделей. Исключить после подтверждения
        # разрешено лишь чужую плиту, уже пересекающую одну из сетей.
        if (isinstance(slab, dict) and slab['source'] != row['link_id']
                and not opt.get('all_slabs')):
            for section, _ in row['sections']:
                x1, x2, z1, z2 = section
                span = slab_range(tris, row['axis3'], row['normal'], x1, x2, front, back)
                if span and span[1] > z1+EPS and span[0] < z2-EPS:
                    row['ignored_slabs'].append((slab['source'], slab['id'], z))
                    break
            else:
                span = None
            if span:
                continue
        if z[0] >= center:
            if row['slab_above'] is None or z[0] < row['slab_above']:
                row['slab_above'] = z[0]
            if z[0] < top:
                top, blocker = z[0], slab
        elif z[1] <= center:
            if row['slab_below'] is None or z[1] > row['slab_below']:
                row['slab_below'] = z[1]
            if z[1] > base:
                base, blocker = z[1], slab
        else:
            row['slab_above'] = z[0]
            base, top, blocker = center, center, slab
            break
    notes = []
    if low < base-EPS:
        notes.append(u'снизу −%g мм' % round(base-low, 1))
    if high > top+EPS:
        notes.append(u'сверху −%g мм' % round(high-top, 1))
    raw_bottom,raw_top = row['raw'][2:]
    cuts = max(base-raw_bottom, raw_top-top, 0)
    # У плиты нет допуска стены, в том числе при совпадении их граней.
    above,below = row['slab_above'],row['slab_below']
    slab_hit = ((above is not None and raw_top>above+EPS) or
                (below is not None and raw_bottom<below-EPS))
    edge_delta = 0.
    wall_only = ('zlim' in row and not slab_hit and not row['ignored_slabs']
                 and min(raw_top,top)>max(raw_bottom,base)+EPS
                 and (raw_top<=top+EPS or top==zmax)
                 and (raw_bottom>=base-EPS or base==zmin))
    row['wall_only'] = bool(wall_only and cuts>WALL_EDGE_TOL_MM and top-base>=1)
    if EPS<cuts<=WALL_EDGE_TOL_MM and wall_only:
        # Координаты и размеры остаются ограничены стеной. Сохраняем
        # фактическую разницу отдельно от недопустимой подрезки сети.
        edge_delta, cuts = cuts, 0.
        notes.append(u'До края стены, расхождение %g мм' % round(edge_delta,3))
    row['wall_edge_delta'] = edge_delta
    status = 'new'
    limit = (u'плита %s' % blocker['id'] if isinstance(blocker, dict)
             else u'перекрытие' if blocker is not None else u'край стены')
    if top-base < 1:
        status = 'conflict'
        notes = [u'%s перекрывает проход' % limit]
    elif cuts > EPS:
        if slab_hit and blocker is None:
            limit = u'перекрытие'
        if row['wall_only'] or limit==u'край стены':
            notes.insert(0, u'Сеть выходит за край стены на %g мм' % round(cuts,3))
        else:
            notes.insert(0, u'%s пересекает сеть на %g мм' % (limit, round(cuts,3)))
        if not opt['allow_clipped']:
            status = 'review'
    round_hole = bool(opt['round'] and row['circular'] and not notes and abs((r-l)-(top-base)) < EPS
                      and _fits_profile(row,l,r,base,top))
    xyz = add(mul(row['axis3'], (l+r)/2), mul(row['normal'], row['plane']))
    row.update(status=status, width=r-l, height=top-base, bottom=base, top=top,
               left=l, right=r, center=(xyz[0], xyz[1], base), round=round_hole,
               note=u' · '.join(notes), cut=cuts, limited=bool(notes))
    return row


def _side_limits(row, walls):
    """Свободный интервал вдоль стены в пределах глубины и высоты прохода."""
    axis,normal = row['axis3'],row['normal']
    front = row['plane']-row['depth']*.5
    back = row['plane']+row['depth']*.5
    left,right = row['raw'][:2]
    # За пределами этого диапазона даже сдвиг на весь зазор не достанет до стены.
    start,end = right-row['width'],left+row['width']
    span = row['width'] + row['depth']*.5
    x,y = row['center'][:2]
    for wall in walls:
        if 'xy' in wall:
            xmin,ymin,xmax,ymax = wall['xy']
            if xmin>x+span or ymin>y+span or xmax<x-span or ymax<y-span:
                continue
        if wall['zmin']>=row['top']-EPS or wall['zmax']<=row['bottom']+EPS:
            continue
        same = (wall['id']==row['wall_id'] and wall['source']==row['link_id'])
        xs = []
        for tri in wall['tris']:
            points = [(dot(axis,p),dot(normal,p),p[2]) for p in tri]
            # Касание плоскости проёма без пересечения объёма не ограничивает его.
            if (max(p[1] for p in points)<=front+EPS or min(p[1] for p in points)>=back-EPS or
                    max(p[2] for p in points)<=row['bottom']+EPS or min(p[2] for p in points)>=row['top']-EPS):
                continue
            for c,bound,sign in ((1,front,1),(1,back,-1),
                                 (2,row['bottom'],1),(2,row['top'],-1)):
                points = _clip(points,c,bound,sign)
                if not points:
                    break
            xs.extend(p[0] for p in points)
        if not xs:
            continue
        lo,hi = min(xs),max(xs)
        if same:
            # Стена может состоять из нескольких тел. Торцы ограничивают своё тело.
            if wall.get('body')==row.get('body') and hi-lo>EPS and lo<=right and hi>=left:
                start,end = max(start,lo),min(end,hi)
            continue
        if hi<=left+EPS:
            start = max(start,hi)
        elif lo>=right-EPS:
            end = min(end,lo)
        else:
            return None
    if start>left+EPS or end<right-EPS:
        return None
    return start,end


def _fit_sides(row, slabs, opt):
    walls = opt.get('_walls')
    if not walls or row['status']!='new':
        return row
    bounds = _side_limits(row,walls)
    if bounds is None:
        row.update(status='conflict',note=u'Сеть пересекает соседнюю стену или выходит за торец')
        return row
    lo,hi = bounds
    l,r = row['left'],row['right']
    if l>=lo-EPS and r<=hi+EPS:
        return row
    raw_l,raw_r,raw_b,raw_t = row['raw']
    candidate = None
    shift = 0.
    if row['circular'] and len(row['sections'])==1:
        # Приоритет диаметра. Проверяем расстояние между осями и по X, и по Z.
        width = row['width']
        shift = max(lo-l,min(0.,hi-r))
        dx = (l+r-raw_l-raw_r)*.5+shift
        dz = (row['bottom']+row['top']-raw_b-raw_t)*.5
        if (row['round'] and width<=hi-lo+EPS and
                2*hypot(dx,dz)+max(raw_r-raw_l,raw_t-raw_b)<=width+EPS):
            moved = (l+shift,r+shift,row['bottom'],row['top'])
            trial = finish(dict(row,wanted=moved),slabs,opt)
            if trial['status']=='new' and trial['round']:
                candidate = trial
        if candidate is None:
            # Квадрат вписываем в свободную часть исходного контура.
            x1,x2 = max(l,lo),min(r,hi)
            side = min(x2-x1,row['height'])
            if side+EPS>=max(raw_r-raw_l,raw_t-raw_b):
                x = max(x1,min((raw_l+raw_r-side)*.5,x2-side))
                z = max(row['bottom'],min((raw_b+raw_t-side)*.5,row['top']-side))
                candidate = finish(dict(row,wanted=(x,x+side,z,z+side)),slabs,dict(opt,round=False))
    if candidate is None:
        fit = (max(l,lo),min(r,hi),row['bottom'],row['top'])
        candidate = finish(dict(row,wanted=fit),slabs,dict(opt,round=False))
    if (candidate['status']!='new' or candidate['left']>raw_l+EPS or
            candidate['right']<raw_r-EPS or candidate['cut']>EPS):
        row.update(status='conflict',note=u'Нет места для отверстия между стенами')
        return row
    # Сохраняем исходную потребность для повторной проверки объединённого прохода.
    candidate['wanted'] = row['wanted']
    candidate['side_gap'] = max(0.,min(raw_l-candidate['left'],candidate['right']-raw_r))
    candidate['limited'] = True
    if candidate['round']:
        msg = u'Сдвиг от стены %g мм' % round(abs(shift),1)
    else:
        msg = u'У стены %g × %g мм' % (round(candidate['width'],1),round(candidate['height'],1))
    msg += u', боковой зазор %g мм' % round(candidate['side_gap'],1)
    candidate['side_note'] = msg
    candidate['note'] = u' · '.join(v for v in (row['note'],msg) if v)
    return candidate


def _same_wall(a, b):
    return (a['wall_id'] == b['wall_id'] and a['link_id'] == b['link_id']
            and abs(a['plane'] - b['plane']) < EPS
            and dot(a['axis3'], b['axis3']) > .999999
            and abs(a['depth'] - b['depth']) < EPS)


def _merge_gap(a, b):
    # Перекрытия готовых проёмов проверяем даже при нулевом пороге.
    dx = max(a['left']-b['right'], b['left']-a['right'])
    dz = max(a['bottom']-b['top'], b['bottom']-a['top'])
    # Порог считаем между отдельными сечениями с зазорами ДО округления.
    # Пустые углы общей рамки не должны притягивать следующий проход.
    gap = float('inf')
    for (p,_),pa in zip(a['sections'],a['pads']):
        for (q,_),pb in zip(b['sections'],b['pads']):
            x = max(0.,dx,max(p[0]-q[1],q[0]-p[1])-pa-pb)
            z = max(0.,dz,max(p[2]-q[3],q[2]-p[3])-pa-pb)
            gap = min(gap,hypot(x,z))
    return max(dx,dz),gap


def union(a, b, slabs, opt):
    merged = dict(a, circular=False, profile=None)
    merged['sections'] = a.get('sections', []) + b.get('sections', [])
    merged['pads'] = a.get('pads', []) + b.get('pads', [])
    for k in ('raw', 'padded'):
        merged[k] = tuple((min if i%2 == 0 else max)(x,y) for i,(x,y) in enumerate(zip(a[k],b[k])))
    for k in ('ids', 'systems', 'kinds'):
        merged[k] = sorted(set(a[k]+b[k]))
    merged = _rounded(merged, slabs, opt)
    if merged['status'] != 'new' or merged['cut'] > max(a['cut'], b['cut']) + EPS:
        return None
    return merged


def combine(rows, slabs, opt):
    # Для каждого прохода сначала пересечения, затем ближайшие соседи. Проверяем
    # новый контур со всеми оставшимися проёмами в той же стене.
    groups = {}
    for row in rows:
        groups.setdefault((row['link_id'],row['wall_id']),[]).append(row)
    result = []
    for key in sorted(groups):
        block = groups[key]
        for j,b in enumerate(block):
            if b['status']!='new':
                continue
            # Пересчитываем только пары, затронутые очередным объединением.
            while True:
                pairs = []
                for i in range(j):
                    a = block[i]
                    if not a or a['status']!='new' or not _same_wall(a,b):
                        continue
                    edge,gap = _merge_gap(a,b)
                    if opt['merge'] and (edge<=EPS or gap<=opt['web']+EPS):
                        pairs.append((edge if edge<=EPS else gap,i,edge,gap))
                    elif edge < -EPS:
                        pairs.append((edge,i,edge,gap))
                for _,i,edge,gap in sorted(pairs):
                    merged = union(block[i],b,slabs,opt) if opt['merge'] else None
                    if merged:
                        if gap<=EPS:
                            note = u'Контуры с зазорами касаются или пересекаются'
                        elif gap<=opt['web']+EPS:
                            note = u'До округления %g мм при пороге %g мм' % (round(gap,2),opt['web'])
                        else:
                            note = u'После округления контуры касаются или пересекаются'
                        merged['merge_note'] = note.replace('.',',')
                        block[i] = None
                        block[j] = b = merged
                        break
                    if edge < -EPS:
                        b.update(status='conflict',note=u'Перекрытие отверстий. Проверьте объединение')
                        break
                else:
                    break
                if b['status']!='new':
                    break
        result.extend(r for r in block if r)
    return result


def dimension(row, pad, slabs, opt):
    l, r, low, high = row['raw']
    row['sections'] = [(row['raw'], row['circular'])]
    row['pads'] = [pad]
    row['padded'] = l-pad, r+pad, low-pad, high+pad
    return _rounded(row, slabs, opt)


def _rounded(row, slabs, opt):
    l, r, low, high = row['padded']
    l, r = _expand(l, r, 0, opt['step'], opt['snap'], True)
    low, high = _expand(low, high, 0, opt['step'], opt['snap'], False)
    row['wanted'] = l, r, low, high
    row.pop('side_note',None)
    return _fit_sides(finish(row, slabs, opt), slabs, opt)


def in_frame(old,frame):
    _,p,w,h,z,d,axis,_ = old
    normal = (-axis[1],axis[0],0.)
    return all(inside(add(add(p,mul(axis,x)),mul(normal,y)),frame[0],frame[1])
               for x in (-w/2.,w/2.) for y in (-d/2.,d/2.))


def leader_target(row, previous):
    # Оставляем конец выноски на прежнем месте, если он ещё внутри нового контура.
    # Иначе выбираем ближайшую точку внутри проёма по каждой из осей.
    center,axis,normal = row['center'],row['axis3'],row['normal']
    delta = sub(previous,center)
    target = center
    for direction,size in ((axis,row['width']),(normal,row['depth'])):
        half = size*.5
        offset = dot(delta,direction)
        if abs(offset)>half:
            offset = (1 if offset>0 else -1)*max(0.,half-1.)
        target = add(target,mul(direction,offset))
    return (target[0],target[1],previous[2])


def _relation(row, old):
    """Пересечение итоговых габаритов и число совпавших сечений самой сети."""
    eid,p,w,h,z,d,axis,diam = old
    if abs(dot(row['axis3'],axis)) < .999:
        return None
    off = abs(dot(p,row['normal'])-row['plane'])
    if off >= (d+row['depth'])/2.-EPS:
        return None
    x = dot(p,row['axis3'])
    l,r = x-w/2.,x+w/2.
    def touches(bounds):
        a,b,c,e = bounds
        return min(r,b)-max(l,a)>EPS and min(z+h,e)-max(z,c)>EPS
    if not touches((row['left'],row['right'],row['bottom'],row['top'])):
        return None
    exact = (bool(diam)==row['round'] and abs(dot(row['axis3'],axis))>.999999 and
             max(off,abs(l-row['left']),abs(r-row['right']),abs(z-row['bottom']),
                 abs(z+h-row['top']),abs(d-row['depth'])) <= .1)
    sections = set(i for i,(bounds,_) in enumerate(row['sections']) if touches(bounds))
    return exact,sections


def _split_existing(rows, matches, hits, item, source):
    # Делим только ранее созданную XYZ группу, если найдены все исходные
    # сети на её стене, каждая ровно один раз, без спорных совпадений.
    eid = item[0]
    seen = set()
    for i in hits:
        r = rows[i]
        if (r['status']!='new' or len(matches[i])!=1 or not matches[i][eid][2]
                or seen.intersection(r['ids'])):
            return
        seen.update(r['ids'])
    if seen!=set(source[2]):
        return
    keep = min(hits,key=lambda i:(rows[i]['round']!=bool(item[7]),
                                  -rows[i]['width']*rows[i]['height'],i))
    for i in hits:
        if i==keep:
            rows[i].update(status='update',existing_id=eid,absorb=[],split_count=len(hits))
        else:
            rows[i]['split_from'] = eid


def reconcile(rows, area):
    # Один старый проём не может одновременно принадлежать двум результатам.
    # Хранимая связь со стеной и сетями позволяет узнать сдвинутый проём.
    old = dict((item[0],item) for item in area['existing'])
    locked = area.get('locked',{})
    origins = area.get('origins',{})
    claims = {}
    origin_hits = {}
    matches = []
    for i,row in enumerate(rows):
        found = {}
        for eid,item in old.items():
            rel = _relation(row,item)
            source = origins.get(eid)
            linked = (source and source[:2]==[row['link_id'],row['wall_id']]
                      and set(row['ids']).intersection(source[2]))
            if linked:
                origin_hits.setdefault(eid,[]).append(i)
            if rel is None and not linked:
                continue
            exact,sections = rel or (False,set())
            found[eid] = (exact,sections,bool(linked))
            claims.setdefault(eid,[]).append(i)
        matches.append(found)
    # Одна трасса может дважды пересечь разные участки одной стены.
    # При наличии геометрического совпадения оно приоритетнее удалённой связи.
    for eid,hits in origin_hits.items():
        local = [i for i in hits if matches[i][eid][1]]
        if local:
            for i in hits:
                if i not in local and _relation(rows[i],old[eid]) is None:
                    del matches[i][eid]
                    claims[eid].remove(i)
    if not area.get('warnings'):
        for eid,hits in claims.items():
            if len(hits)>1 and eid in origins and eid not in locked:
                _split_existing(rows,matches,hits,old[eid],origins[eid])
    for i,row in enumerate(rows):
        found = matches[i]
        if found:
            row['related'] = sorted(found)
            if row.get('wall_only') and row['status']=='review' and len(found)==1:
                eid = next(iter(found))
                exact,_,linked = found[eid]
                if exact and linked and set(origins[eid][2])==set(row['ids']) and eid not in locked:
                    row.update(status='exists',existing_id=eid)
        if row['status']!='new' or 'split_from' in row or not found:
            continue
        ids = sorted(found)
        if len(ids)==1 and found[ids[0]][0]:
            # Геометрия может совпасть при другом уровне, типе или отсутствии марки.
            changes = area.get('changes',{}).get(ids[0])
            if not changes:
                row.update(status='exists',existing_id=ids[0])
                continue
            row['keep_geometry'] = 'type' not in changes
        reason = None
        seen = set()
        seen_sources = set()
        for eid in ids:
            exact,sections,linked = found[eid]
            if eid in locked:
                reason = locked[eid]
            elif len(claims[eid])>1:
                reason = u'Один проём затрагивает несколько проходов'
            elif eid in origins and not linked:
                reason = u'Проём связан с другой стеной или сетью'
            elif linked and not set(origins[eid][2]).issubset(row['ids']):
                reason = u'Обведите все сети существующего проёма'
            elif linked and seen_sources.intersection(origins[eid][2]):
                reason = u'Несколько проёмов привязаны к одной сети'
            elif not linked and (not sections or seen.intersection(sections)):
                reason = u'Неоднозначное совпадение с проёмом'
            elif not linked and abs(dot(old[eid][1],row['normal'])-row['plane']) > row['depth']/2.+EPS:
                reason = u'Центр проёма за пределами стены'
            if reason:
                break
            if linked:
                seen_sources.update(origins[eid][2])
            seen.update(sections)
        if reason or area.get('warnings'):
            row.update(status='conflict',note=reason or u'Неполные данные о сетях или стенах')
            continue
        ids.sort(key=lambda eid:(bool(old[eid][7])!=row['round'],not found[eid][0],
                                 -len(found[eid][1]),eid))
        row.update(status='update',existing_id=ids[0],absorb=ids[1:])


def required_margin(opt):
    return (max(opt.get(k, DEFAULTS[k]) or 0 for k in ('duct','pipe','tray')) +
            opt.get('snap', 0) + opt.get('step', DEFAULTS['step']) + 1.)


def calculate(area, options=None):
    """Пересчёт по снимку участка без вызовов Revit и изменения исходных данных."""
    opt = dict(DEFAULTS)
    opt.update(options or {})
    opt['_walls'] = area.get('walls',[])
    if area['passages'] and required_margin(opt) > area['margin']:
        raise ValueError(u'Нужно проверить плиты за пределами выбранного участка.')
    warnings = list(area['warnings'])
    report = dict(warnings=warnings, stats=area['stats'], foreign=[], issues=list(area.get('issues',[])))
    rows, slabs = [], area['slabs']
    for passage in area['passages']:
        pad = opt[passage['kind']]
        if pad is None:
            continue
        r = dimension(dict(passage), pad, slabs, opt)
        rows.append(r)
    rows.sort(key=lambda r:(r['link_id'], r['wall_id'], r['left'], r['bottom']))
    result = combine(rows, slabs, opt)
    # Разные стены одной плоскости могут дать один и тот же проход.
    checked = []
    for r in result:
        if r['status']=='new' and any(_relation(r,old) for old in checked):
            r.update(status='conflict',note=u'Пересечение проёмов в одной области')
        for source, eid, z in r['ignored_slabs']:
            if z[1] > r['bottom']+EPS and z[0] < r['top']-EPS:
                msg = u'Стена %s · сеть уже пересекает плиту %s (%s). Отверстие рассчитано без этой плиты.' % (
                    r['wall_id'], eid, u'связь %s' % source if source else u'проект «%s»' % area['project'])
                if msg not in warnings:
                    warnings.append(msg)
                    report['issues'].append(dict(kind=u'Плита',note=msg,center=r['center'],ids=r['ids']))
                if r['status'] == 'new':
                    r.setdefault('foreign', []).append(msg)
                    if msg not in report['foreign']:
                        report['foreign'].append(msg)
        if r['status'] == 'new':
            checked.append((u'в области',r['center'],r['width'],r['height'],r['bottom'],
                            r['depth'],r['axis3'],None))
    reconcile(result,area)
    report['rows'] = result
    return report


def wall_candidate(area, opt, issue):
    """Пересчитать один выбранный проход. Соседние сети и проёмы только проверяем."""
    strict = dict(opt,all_slabs=True,allow_clipped=False,merge=False)
    report = calculate(area,strict)
    if report['warnings']:
        raise ValueError(u'Не все элементы удалось проверить. Обведите проход отдельно.')
    rows = report['rows']
    matches = [r for r in rows if r['wall_id']==issue['wall']
               and r['link_id']==issue['link'] and sorted(r['ids'])==sorted(issue['ids'])
               and max(abs(x-y) for x,y in zip(r['center'],issue['center']))<=.1]
    if len(matches)!=1:
        raise ValueError(u'Изменились условия или положение прохода. Обведите его заново.')
    row = matches[0]
    if (row['status']!='review' or not row.get('wall_only') or row.get('related')
            or len(row['sections'])!=1):
        raise ValueError(u'Проверьте границы и существующие отверстия. Обведите участок ещё раз.')
    # Отдельная проверка торцов и примыкающих стен для строки, пропущенной в общем расчёте.
    if area.get('walls'):
        limits = _side_limits(row,area['walls'])
        if limits is None or row['left']<limits[0]-EPS or row['right']>limits[1]+EPS:
            raise ValueError(u'Проём заходит на соседнюю стену или за торец.')
    footprint = (0,row['center'],row['width'],row['height'],row['bottom'],
                 row['depth'],row['axis3'],None)
    if any(other is not row and _relation(other,footprint) for other in rows):
        raise ValueError(u'Проём пересекает другой проход. Проверьте участок.')
    if max(abs(x-y) for x,y in zip((row['width'],row['height'],row['depth'],row['cut']),
                                    issue['dimensions']))>.01:
        raise ValueError(u'Размеры изменились. Обведите участок заново.')
    return dict(row,status='new',round=False,confirmed_edge=True)


def location_issues(report):
    """Только числа и строки. Объекты Revit между запусками не храним."""
    items = []
    for r in report['rows']:
        tag_error = r.get('tag_error')
        at_edge = r.get('wall_only') and r['status']=='exists'
        if not tag_error and not at_edge and r['status'] in ('new','update','exists'):
            continue
        related = r.get('related',[])
        if r.get('existing_id') and not related:
            related = [r['existing_id']]
        items.append(dict(kind=u'Марка' if tag_error else u'До края стены' if at_edge else u'Пропуск',
                          note=tag_error or r['note'],center=r.get('center'),
                          ids=r.get('ids',[]),related=related,wall=r.get('wall_id'),
                          systems=r.get('systems',[]),source=r.get('source',u'')))
        if r.get('wall_only') and r['status']=='review' and not related:
            items[-1].update(link=r['link_id'],dimensions=[r[k] for k in ('width','height','depth','cut')])
    items.extend(report.get('issues',[]))
    return items


def record_area(history,report,a,b):
    # Повторный обвод заменяет результаты только в проверенной части плана.
    history[:] = [r for r in history if not r.get('center') or not inside(r['center'],a,b)]
    for item in location_issues(report):
        if item not in history:
            history.append(item)


def opening_box(row, right, up, mm):
    # Прямоугольник прохода на плане в тех же координатах, что и рамка марки.
    center = row['center']
    axis,n = row['axis3'],row['normal']
    def extent(v):
        return (abs(dot(axis,v))*row['width'] + abs(dot(n,v))*row['depth'])/(2.*mm)
    u,v = dot(center,right)/mm,dot(center,up)/mm
    x,y = extent(right),extent(up)
    return (u-x,v-y,u+x,v+y)


def tag_position(point, rel, direction, axis, width, depth, unit, occupied):
    """В осях вида. Отступ выноски в единицах листа, габариты в единицах модели."""
    u, v = point
    l, b, r, t = rel
    horizontal = direction == 'horizontal' or (direction == 'auto' and abs(axis[0]) >= abs(axis[1]))
    preferred = [(1,0),(-1,0)] if horizontal else [(0,1),(0,-1)]
    other = [(0,1),(0,-1)] if horizontal else [(1,0),(-1,0)]
    choices = preferred + (other if direction == 'auto' else [])
    first = None
    for extra in (0,12,24,36):
        for x,y in choices:
            extent = (abs(axis[0]*x + axis[1]*y)*width + abs(axis[1]*x - axis[0]*y)*depth)/2.
            gap = extent + (8 + extra)*unit
            near = u + x*gap, v + y*gap
            hu = near[0] - (l if x > 0 else r if x < 0 else (l+r)/2.)
            hv = near[1] - (b if y > 0 else t if y < 0 else (b+t)/2.)
            rect = (hu+l,hv+b,hu+r,hv+t)
            result = (hu,hv), near, rect
            if first is None:
                first = result
            if not any(rect[0] < R+unit and rect[2] > L-unit and
                       rect[1] < T+unit and rect[3] > B-unit for L,B,R,T in occupied):
                return result
    return first


def moved_tag_position(point, rel, target, gap):
    # Щелчок задаёт центр рамки. Выноска сохраняет одно из направлений вида.
    u, v = point
    l, b, r, t = rel
    dx, dy = sub(target, point)
    half_w, half_h = (r-l)/2., (t-b)/2.
    if abs(dx) >= abs(dy):
        sign = 1 if dx >= 0 else -1
        x, y = u + sign*max(abs(dx), half_w+gap), v
        near = x-sign*half_w, v
    else:
        sign = 1 if dy >= 0 else -1
        x, y = u, v + sign*max(abs(dy), half_h+gap)
        near = u, y-sign*half_h
    head = (x-(l+r)/2., y-(b+t)/2.)
    return head, near, (x-half_w, y-half_h, x+half_w, y+half_h)
