# -*- coding: utf-8 -*-
"""Эскиз верхних поперечин. S вдоль трассы, X поперёк от левой опоры. мм, кг."""
from __future__ import unicode_literals
import math
from . import beam_loads as loads
from . import duct_takeoff as takeoff

_HEIGHT = (82., 62., 41., 124.)
_LAYERS = ('insulation', 'lining')


def _axis(rows):
    votes = [0., 0.]
    for r in rows:
        points = [p['xyz'] for p in r.get('ports', []) if p.get('xyz')]
        if len(points) < 2:
            continue
        for i in (0, 1):
            values = [p[i] for p in points]
            votes[i] += max(values)-min(values)
    if max(votes) < 1:
        boxes = [r['bounds_mm'] for r in rows if r.get('bounds_mm')]
        if boxes:
            votes = [max(b[i+3] for b in boxes)-min(b[i] for b in boxes) for i in (0, 1)]
    return int(votes[1] > votes[0])


def sources(rows, settings=None, overrides=None, connections=None):
    original, seen = [], set()
    for r in rows:
        if not r.get('id') or r['id'] in seen:
            continue
        seen.add(r['id'])
        v = dict(r, reference=loads.reference(r), manual=False, catalog=False)
        if r['id'] in (overrides or {}):
            v.update(mass_kg=loads.number(overrides[r['id']], 'Масса'), manual=True)
        elif not r.get('mass_kg') and v['reference'].startswith('DCF-0,7-5'):
            v.update(mass_kg=49., catalog=True)
        original.append(v)
    estimated = takeoff.estimate(original, settings, connections)
    # A known joint alone must never pass for a known body mass.
    for r in estimated:
        if r.get('missing_body'):
            r['partial_kg'] = r['est_kg']
            r['est_kg'] = None
    return estimated


def _members(rows, axis, blocked):
    members, index = [], {}
    t = 1-axis
    for r in rows:
        if r['kind'] in _LAYERS:
            continue
        full = r.get('bounds_mm')
        b = r.get('body_bounds_mm') or full
        if not b:
            blocked.append('Нет габарита элемента %s. Он не распределён по балкам.' % r['id'])
            continue
        ports = [p for p in r.get('ports', []) if p.get('xyz')]
        it = dict(id=r['id'], name=r['name'], model=r.get('model'), system=r.get('system') or '', kind=r['kind'],
                  linked=[p.get('other') for p in r.get('ports',[]) if p.get('other')],
                  extents=(full or b)[:], axis=axis,
                  s0=b[axis], s1=b[axis+3], x0=b[t], x1=b[t+3], z0=b[2], z1=b[5],
                  kg=r['est_kg'], known=r['est_kg'] or 0., layers=[],
                  ports2d=[[p['xyz'][axis], p['xyz'][t]] for p in ports],
                  round_axis=[(p['xyz'][axis], p['xyz'][t], p['xyz'][2], p.get('d')) for p in ports
                              if p.get('shape')=='round'], jacket=0.,
                  single=bool(ports) and r['kind'] in ('duct','flex') and
                  all(p.get('shape')=='round' for p in ports),
                  verso=r['reference'].startswith('Для S') and abs(b[axis+3]-b[axis]-1160)<2
                  and abs(b[t+3]-b[t]-1015)<2)
        index[r['id']] = it
        members.append(it)
    for r in rows:
        if r['kind'] not in _LAYERS:
            continue
        host = index.get(r.get('host'))
        if not host:
            blocked.append('Для слоя %s не найдена основа.' % r['id'])
            continue
        host['layers'].append(r['id'])
        if r['kind']=='insulation':
            host['jacket'] += float(r.get('thickness_mm') or 0.)
        host['known'] += r['est_kg'] or 0.
        host['kg'] = host['known'] if None not in (r['est_kg'],host['kg']) else None
        b = r.get('bounds_mm')
        if b:
            for a, i in [('x',t),('z',2)]:
                host[a+'0'] = min(host[a+'0'],b[i])
                host[a+'1'] = max(host[a+'1'],b[i+3])
    return members


def _stations(items, spacing, shifts):
    # Group contiguous short sheet components separately from the equipment.
    # Split the load at each centroid between its adjacent seats. No reaction
    # may be assigned to an equipment connector or outside the selected run.
    grid = []
    sheet = dict((v['id'],v) for v in items if v['kind'] in ('duct','fit'))
    done = set()
    for seed in sorted(sheet):
        if seed in done:
            continue
        group, queue = [], [seed]
        while queue:
            key = queue.pop()
            if key in done:
                continue
            done.add(key)
            part = sheet[key]
            group.append(part)
            for k in part['linked']:
                if k not in sheet or k in done:
                    continue
                v = sheet[k]
                if (abs(v['x0']+v['x1']-part['x0']-part['x1'])<.01 and
                    abs(v['z0']+v['z1']-part['z0']-part['z1'])<100.):
                    queue.append(k)
        if len(group)<3 or any(v['s1']-v['s0']>spacing or len(v['linked'])>2 for v in group):
            continue
        centres = sorted(((v['s1']+v['s0'])*.5,v['id']) for v in group)
        if centres[-1][0]-centres[0][0]>spacing:
            continue
        a,b = centres[0][0],centres[-1][0]
        if b-a<100.:
            continue
        if any(v['id'] in shifts for v in group):
            continue
        for v in group:
            fraction = ((v['s1']+v['s0'])*.5-a)/(b-a)
            v['weights'] = [(s,w) for s,w in ((a,1.-fraction),(b,fraction)) if w>1.e-9]
            v['supports'] = (centres[0][1],centres[-1][1])
    for it in sorted(items, key=lambda a: (not a['verso'],a['kind']!='equipment',a['s0'],a['id'])):
        a, b = it['s0'], it['s1']
        length = b-a
        pair = it['kind'] in ('equipment','accessory') and length >= 200
        weights = None
        if it.get('weights'):
            candidates,weights = zip(*it['weights'])
        elif pair:
            edge = 75. if it['verso'] else min(150., .12*length)
            candidates = [a+edge,b-edge]
        elif length > spacing:
            count = int(math.ceil(length/spacing))
            candidates = [a+length*(j+.5)/count for j in range(count)]
        else:
            candidates = [(a+b)*.5]
        if shifts.get(it['id']) is not None:
            pitch = loads.number(shifts[it['id']], 'Между балками')
            if pitch>length+.01:
                raise ValueError('Между балками больше длины элемента %s.'%it['id'])
            candidates = [(a+b-pitch)*.5,(a+b+pitch)*.5]
        for s in candidates:
            if not any(abs(s-v)<.1 for v in grid):
                grid.append(s)
        it['seats'] = [min(grid, key=lambda v:abs(v-s)) for s in candidates]
        it['shares'] = weights or [1./len(candidates)]*len(candidates)
    return sorted(grid)


def _distribute(items, beams, blocked, pickups):
    index = dict((item['id'],item) for item in items)
    for it in items:
        seats = it['seats']
        width = it['x1']-it['x0']
        x = (it['x1']+it['x0'])*.5
        dx = 524.5 if it['verso'] else width*.42 if it['kind']=='equipment' else width*.5+30.
        if it['single']:
            dx = 0.
        # Optional actual fixing pitch and transverse centre of gravity.
        pitch, offset = pickups.get(it['id'], (None,0.))
        if pitch is not None:
            dx = loads.number(pitch, 'Шаг подвесов')*.5
        if abs(offset)>dx:
            raise ValueError('Центр тяжести вне подвесов элемента %s.' % it['id'])
        right = .5+.5*offset/dx if dx else 1.
        pairs = [(x-dx,1.-right),(x+dx,right)] if dx else [(x,1.)]
        for s,weight in zip(seats,it['shares']):
            seat = it
            actual = pairs
            if it.get('supports') and not pitch and not offset:
                seat = min((index[k] for k in it['supports']),key=lambda v:abs(v['seats'][0]-s))
                mid = (seat['x0']+seat['x1'])*.5
                actual = [(mid,1.)] if seat['single'] else [(seat['x0']-30.,.5),(seat['x1']+30.,.5)]
            for coord, share in actual:
                frac = share*weight
                point = dict(x=coord, id=it['id'], name=it['name'],
                             kg=it['kg']*frac if it['kg'] is not None else None,
                             known=it['known']*frac, z=seat['z1'],seat=seat['id'])
                beams[s]['points'].append(point)
                for other in items:
                    if other is seat:
                        continue
                    if max(other['z1'],other['extents'][5]) <= seat['z1']+.1:
                        continue
                    if (other['s0']<=s<=other['s1'] and other['x0']<=coord<=other['x1']) or (
                            other['clash_s0']<=s<=other['clash_s1'] and
                            other['clash_x0']<=coord<=other['clash_x1']):
                        point['collision'] = other['id']
                        msg = 'Подвес %s пересекает верхний элемент %s. Нужен обход.' % (seat['id'],other['id'])
                        if msg not in blocked:
                            blocked.append(msg)


def _solve(plan, b, factor=1., plain=False):
    forces = [dict(id='%s/%s'%(p['id'],i+1),name=p['name'],mode=3,
                   x1=p['x'],force=p['known']*loads.G*factor)
              for i,p in enumerate(b['points']) if p['known']*factor>0.]
    fixed = plan.get('base_kit' if plain else 'kit')
    if fixed:
        hardware = fixed['loads'][b['index']]
        forces.extend(dict(id='kit/%d'%i, name='Масса узла', mode=3, x1=x, force=kg*loads.G)
                      for i,(x,kg) in enumerate(hardware) if kg>0.)
    result = loads.study(forces, plan['span'], 0 if plain else plan['profile'],
                       not plain and b['left'], not plain and b['right'],
                       b['reach'], b['rise'],plan['tie'],b.get('pin_offset',0.) if not plain else 0.,
                       fixed['distributed_kg'][b['index']] if fixed else None)
    if fixed:
        result['hardware_kn'] = sum(kg for x,kg in hardware)*loads.G
        # Only the payload is scaled when looking for the profile benchmark.
        result['payload_kn'] = sum(p['known'] for p in b['points'])*loads.G*factor
        result['at_support_kg'] = fixed['ground'][b['index']]
    return result


def ratio(r):
    return max(r['stress_mpa']/160.,r['max_abs_deflection_mm']*200./r['span_mm'])


def limit(plan, index, plain=False):
    """First static profile benchmark at fixed load proportions, self-weight fixed."""
    if plan['unknown'] or plan['blocked']:
        return None
    b = plan['beams'][index]
    touched = set(p['id'] for p in b['points'])
    if any(v['incomplete'] and (v['id'] in touched or v.get('host') in touched)
           for v in plan['rows']):
        return None
    r = _solve(plan,b,plain=True) if plain and b['result'] else b['result']
    if not r or not r.get('payload_kn',r['applied_kn']) or max(r['uplift_kn'])>1.e-8:
        return None
    def over(factor):
        result = _solve(plan,b,factor,plain)
        if not plain and plan.get('catalog_tie') and (b['left'] or b['right']):
            from .span_catalog import BRACKET_LIMIT
            if max(result['tie_kn'])>=BRACKET_LIMIT:
                return True
        return ratio(result)>=1 or max(result['uplift_kn'])>1.e-8
    if over(0.):
        return 0.
    lo, hi = 0., 1.
    while not over(hi):
        lo, hi = hi, hi*2
        if hi>1.e7:
            return None
    for unused in range(16):
        mid = (lo+hi)*.5
        if over(mid):
            hi = mid
        else:
            lo = mid
    return lo*r.get('payload_kn',r['applied_kn'])/loads.G


def _free_reach(beams,span,z,slab,depth,left,right):
    """Pick a common 5 mm step for both rows of brackets. Skip clashes, never move a hanger."""
    limit = min(span*.5-(30. if left and right else 5.), 1450.)
    if slab is not None:
        limit = min(limit,slab-z-depth*.5-20.)
    seats = set(p['x'] for b in beams for p in b['points'])
    target = span*.4
    for r in sorted(range(140,int(limit)+1,5),key=lambda d:(abs(d-target),d)):
        if all((not left or abs(x-r)>=60.) and (not right or abs(x-span+r)>=60.) for x in seats):
            return float(r)
    raise ValueError('Нет свободного места для скоб 45°. Проверьте пролёт, оси и высоту.')


def build(rows, axis=None, site=None, spacing=1500., profile=0, left=False, right=False,
          overrides=None, settings=None, connections=None, support=0, reach=450., rise=400.,
          tie=80., lift=160., manual_span=None, pickups=None, prior=(), shifts=None, with_kit=False,
          catalog_tie=False, catalog_nodes=False, ratings=None, anchor_check=None, totals=None):
    """site is measured after layout or supplied by the UI. No model writes."""
    catalog_nodes = catalog_nodes or catalog_tie
    automatic = catalog_tie and reach is None
    if catalog_tie:
        from .span_catalog import M10_AREA
        if automatic:
            reach = 450.
        rise, tie = reach, M10_AREA
    spacing = loads.number(spacing, 'Шаг', 6000.)
    lift = loads.number(lift, 'До оси балки')
    if spacing < 200:
        raise ValueError('Шаг эскиза от 200 мм.')
    rows = sources(rows, settings, overrides, connections)
    # A verified complete weight replaces this line only. Adjacent shares
    # of a joint and insulation remain on their own rows.
    for row in rows:
        key = row['id']
        if key in (totals or {}):
            total = loads.number(totals[key],'Полная масса строки')
            row.update(est_kg=total,manual=True,catalog=False,missing_body=False,incomplete=False,
                       partial_kg=None,parts=['Полная масса строки с долей стыков · %g кг'%total],
                       warnings=[],total_override=True)
    blocked = []
    if axis is None:
        axis = _axis(rows)
    items = _members(rows,axis,blocked)
    if not items:
        raise ValueError('Нет элементов с габаритами для раскладки подвесов.')
    manual = dict(shifts or {})
    for it in items:
        if any((pickups or {}).get(it['id'],())):
            manual.setdefault(it['id'],None)
    stations = _stations(items,spacing,manual)
    top = max(max(it['z1'],it['extents'][5]) for it in items)
    low = min(it['x0'] for it in items)
    high = max(it['x1'] for it in items)
    z = math.ceil((top+lift)/5.)*5.
    if callable(site):
        site = site(axis,stations,low,high,z,top)
    site = site or {}
    slab = site.get('slab')
    measured = None not in (site.get('low'),site.get('high'))
    walls = support==1 or (not support and measured and site['high']-site['low']<=6000.)
    if walls and measured:
        origin, span = site['low'], site['high']-site['low']
        if manual_span and abs(loads.number(manual_span,'Пролёт')-span)>1.:
            blocked.append('Введённый пролёт отличается от замера между стенами.')
    else:
        edge0 = min([low]+[it['extents'][1-axis] for it in items]) if not walls else low
        edge1 = max([high]+[it['extents'][4-axis] for it in items]) if not walls else high
        span = loads.number(manual_span,'Пролёт') if manual_span else math.ceil((edge1-edge0+300)/5.)*5.
        origin = (edge1+edge0-span)*.5
        if walls and not measured and not manual_span:
            blocked.append('Нет пары стен. Укажите измеренный пролёт или выберите перекрытие.')
        if not walls and slab is None:
            blocked.append('Не определена отметка низа перекрытия.')
    if span<=0:
        raise ValueError('Проверьте грани опор.')
    if z-top <= _HEIGHT[profile]*.5:
        blocked.append('Балка задевает оборудование. Поднимите её ось.')
    if slab is not None:
        if slab<=z+_HEIGHT[profile]*.5:
            blocked.append('Сверху свободно %.0f мм. Балка с таким подъёмом не помещается.' % (slab-top))
        elif not automatic and walls and (left or right) and slab<=z+rise:
            blocked.append('Для верхней тяги не хватает высоты до перекрытия.')
    if len(stations)>24 and any('выборочно' in msg for msg in site.get('notes',[])):
        blocked.append('Выборочный обмер. Уточните опоры на остальных осях.')
    for msg in site.get('notes',[]):
        if 'внутрь перекрытия' in msg or 'Стена пересекает' in msg:
            blocked.append(msg)
    if any(v['extents'][1-axis]<origin-.01 or v['extents'][4-axis]>origin+span+.01 for v in items):
        blocked.append('Выступающие части выходят за границы пролёта.')
    elif high>origin+span+.01 or low<origin-.01:
        blocked.append('Выделение выходит за границы пролёта.')
    min_pitch = 60. if with_kit else _HEIGHT[2]
    if with_kit and catalog_nodes and walls:
        min_pitch = 90. if profile==3 else 80. if profile==0 else min_pitch
    if (any(b-a<min_pitch-.01 for a,b in zip(stations,stations[1:])) or
            any(shift is not None and loads.number(shift,'Между балками')<min_pitch-.01
                for shift in manual.values())):
        blocked.append('Соседние балки или их крепления пересекаются. Уточните оси подвесов.')
    for it in items:
        e = it['extents']
        it.update(clash_s0=e[axis],clash_s1=e[axis+3],clash_x0=e[1-axis]-origin,clash_x1=e[4-axis]-origin)
        it['x0'] -= origin
        it['x1'] -= origin
        for p in it['ports2d']:
            p[1] -= origin
    by_s = dict((s, dict(s=s, z=z, points=[],left=bool(walls and left),
                         right=bool(walls and right),reach=reach,rise=rise,result=None))
                for s in stations)
    _distribute(items,by_s,blocked,pickups or {})
    blocked.extend(prior)
    beams = [by_s[s] for s in stations]
    if automatic and walls and (left or right):
        reach = _free_reach(beams,span,z,slab,_HEIGHT[profile],left,right)
        for b in beams:
            b['reach'] = b['rise'] = reach
    plan = dict(beams=beams,items=items,span=span,origin=origin,walls=walls,axis=axis,
                depth=_HEIGHT[profile],catalog_tie=catalog_tie,catalog_nodes=catalog_nodes,
                profile=profile,tie=tie,top=top,z=z,slab=slab,rows=rows,site=site,
                kg=sum(r['est_kg'] or 0. for r in rows),blocked=blocked,
                unknown=[r['id'] for r in rows if r['est_kg'] is None],
                review=[r['id'] for r in rows if r['warnings'] or r['incomplete'] or r['catalog'] or
                        (r['reference'] and not r['manual'])])
    if with_kit:
        from . import span_kit
        for i,b in enumerate(beams):
            b['index'] = i
            if b['left'] or b['right']:
                if catalog_tie:
                    continue
                b['pin_offset'] = span_kit.PIN_OFFSET
                if b['reach']<=span_kit.PIN_OFFSET+24.:
                    raise ValueError('Увеличьте вылет тяги. Не хватает места для проушин.')
        plan['kit'] = span_kit.build(plan)
        if anchor_check and not plan['kit']['blocked']:
            points = anchor_check(plan['kit'])
            plan['site'] = dict(site,anchors_probed=True,anchor_notes=points)
        plan['base_kit'] = span_kit.build(plan,True) if profile or left or right else plan['kit']
        blocked.extend(m for m in plan['kit']['blocked'] if m not in blocked)
    plan['layout'] = list(blocked)
    if span>6000:
        blocked.append('Пролёт больше 6 м. Разбейте участок или задайте другую схему.')
    elif any(not 0<p['x']<span for b in beams for p in b['points']):
        blocked.append('Есть подвесы вне опор. Уточните пролёт и шаг подвесов.')
    else:
        for i,b in enumerate(beams):
            b['result'] = r = _solve(plan,b)
            if catalog_tie and (b['left'] or b['right']):
                from .span_catalog import BRACKET_LIMIT
                if max(r['tie_kn'])>BRACKET_LIMIT:
                    blocked.append('Балка %d. Усилие в тяге выше 1,77 кН для скобы TB TR 45°.'%(i+1))
            if max(r['uplift_kn'])>1.e-8:
                blocked.append('Балка %d приподнимается над опорой. Нужна проверка удержания.' % (i+1))
    if not beams[0]['result']:
        plan['layout'] = list(blocked)
    plan['worst'] = max(range(len(beams)), key=lambda i:ratio(beams[i]['result'])
                        if beams[i]['result'] else 0.)
    if with_kit:
        issues = plan['kit']['blocked']
        if walls and not measured and manual_span:
            issues.append('Не определены грани стен. Ручной пролёт доступен для расчёта.')
            plan['layout'].append(issues[-1])
        if plan['unknown']:
            issues.append('Не задана масса части выделения.')
        issues.extend(m for m in blocked if m not in issues)
        from . import span_assessment
        assessment = span_assessment.assess(plan,ratings)
        plan['kit']['assessment'] = assessment
        plan['worst'] = assessment['index']
        if assessment['state']=='fail':
            issues.append(assessment['title']+' · '+assessment['short'])
        elif assessment['state']=='unknown' and not issues:
            issues.append(assessment['advice'])
    return plan
