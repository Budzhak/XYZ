# -*- coding: utf-8 -*-
"""Предварительные узлы. Координаты s, x, z в мм. Массы в кг."""
from __future__ import unicode_literals
import math
from .beam_loads import PROFILES
from .profile_stock import sku
from . import span_catalog as catalog

_STEEL = 7.85e-6
_DEPTH = (82., 62., 41., 124.)
PIN_OFFSET = 35.
_ORDER = ('profile', 'rod', 'tie', 'angle', 'plate', 'saddle', 'anchor', 'bolt', 'washer', 'nut')


def _at(a, direction, length):
    return tuple(v+d*length for v, d in zip(a, direction))


def _dist(a, b):
    return math.sqrt(sum((u-v)**2 for u, v in zip(a, b)))


def _body(a, b, w, h):
    return dict(a=a, b=b, size=(w, h))


def _join(u, v):
    for a, b in ((u, v), (v, u)):
        if b['key'] not in a['links']:
            a['links'].append(b['key'])


def _group(parts):
    grouped = {}
    for p in parts:
        key = (_ORDER.index(p['kind']), p['name'], p['sku'], round(p['length'], 3))
        grouped.setdefault(key, []).append(p)
    rows = []
    for i, key in enumerate(sorted(grouped)):
        items = grouped[key]
        nodes = []
        for p in items:
            p['pos'] = '%02d' % (i+1)
            if p['node'] not in nodes:
                nodes.append(p['node'])
        rows.append(dict(pos=p['pos'], name=p['name'], sku=p['sku'], length=p['length'],
                         qty=len(items), kg=sum(v['kg'] for v in items), nodes=nodes, kind=p['kind']))
    return rows


class _Beam(object):
    def __init__(self, plan, kit, i, plain):
        self.plan, self.kit, self.i = plan, kit, i
        self.b = plan['beams'][i]
        self.s, self.z, self.span = self.b['s'], self.b['z'], plan['span']
        self.profile = 0 if plain else plan['profile']
        self.lo, self.hi = self.z-_DEPTH[self.profile]/2., self.z+_DEPTH[self.profile]/2.
        self.node = self.label = 'Б%d' % (i+1)
        self.n = 0
        self.bearing = ()
        self.points = {}
        self.ground = [0., 0.]
        self.end = 0
        self.sources = []
        self.root = None

    def warn(self, message):
        message = self.node+' · '+message
        if message not in self.kit['blocked']:
            self.kit['blocked'].append(message)

    def put(self, kind, name, a, b, size, parent=None, kg=None, length=0., sku='', pieces=None, bore=0.):
        if isinstance(size, (int, float)):
            size = (size, size)
        if kg is None:
            w, h = size
            area = math.pi*w*w*.25
            if kind in ('angle', 'plate', 'saddle'):
                area = w*h
            elif kind == 'nut':
                area = 3.*math.sqrt(3.)*w*w/8.
            volume = (area-math.pi*bore*bore*.25)*_dist(a, b)
            if kind == 'bolt':
                volume += 3.*math.sqrt(3.)*(1.8*w)**2/8.*.65*w
            if pieces:
                volume = sum(_dist(t['a'], t['b'])*t['size'][0]*t['size'][1] for t in pieces)
            kg = volume*_STEEL
        self.n += 1
        p = dict(key='B%03d-%03d' % (self.i+1, self.n), beam=self.i, node=self.node,
                 name=name, kind=kind, a=a, b=b, size=size, kg=kg, length=length, sku=sku,
                 links=[], sources=list(self.sources), bearing=list(self.bearing))
        if bore:
            p['bore'] = bore
        if pieces:
            p['pieces'] = pieces
        if parent:
            _join(p, parent)
        self.kit['parts'].append(p)
        if self.root is not None:
            for x, share in self.bearing:
                self.points[x] = self.points.get(x, 0.)+kg*share
            self.ground[self.end] += kg*(1.-sum(v for x, v in self.bearing))
        return p

    def channel(self, x0, x1, z, profile, upper=False):
        length = x1-x0
        article = ''
        try:
            article = sku(int(_DEPTH[profile]), length)
        except ValueError:
            self.warn('Проверьте длину профиля %.1f мм и разбивку на пролёты.' % length)
        name, kg_m = PROFILES[profile][:2]
        return self.put('profile', ('Балка ' if upper else 'Траверса ')+name,
                        (self.s, x0, z), (self.s, x1, z), (41., _DEPTH[profile]),
                        None, kg_m*length/1000., length, article)

    def lock(self, shaft, point, direction, surface):
        # Эскизные габариты, без назначения класса прочности и артикула.
        mid = _at(point, direction, 2.)
        washer = self.put('washer', 'Шайба М10', point, mid, 24., shaft, bore=11.)
        _join(washer, surface)
        nut = self.put('nut', 'Гайка М10', mid, _at(mid, direction, 8.), 20., washer, bore=10.)
        _join(nut, shaft)

    def plate(self, x, z, width, thickness, parent, length=60., name='Пластина'):
        return self.put('plate', name+' %g×%g×%g' % (length, width, thickness),
                        (self.s, x-length*.5, z), (self.s, x+length*.5, z), (width, thickness), parent)

    def product(self, code, bodies, parent=None):
        item = catalog.PRODUCTS[code]
        p = self.put(item['kind'], item['name'], bodies[0]['a'], bodies[0]['b'],
                     item['size'], parent, kg=item['kg'], sku=code, pieces=bodies)
        p['product'] = code
        return p

    def stud(self, kind, a, b, parent=None):
        length = _dist(a,b)
        short = length <= 2000.+1e-7
        title = ('Шпилька TTR М10' if short else 'Шпилька М10')+' · эскиз'
        if kind=='tie':
            title = 'Тяга 45° · '+title
        # Nominal solid cylinder as before. Online mass has no confirmed per-metre unit.
        p = self.put(kind,title,a,b,10.,parent,length=length)
        p['ttr'] = short
        p['review'] = ('Сверить TTR 09385113 / 09385103 и шаг резьбы' if short else
                       'Длиннее 2 м, нет подтверждённой заготовки или стыка')
        if not short:
            self.warn(p['review'])
        return p

    def anchor(self, base, direction, parent, thickness=6.):
        a = _at(base, direction, -80.)
        bolt = self.put('anchor', 'Анкер М10×100 · уточнить основание', a, _at(base, direction, 20.), 10., parent)
        self.lock(bolt, _at(base, direction, thickness), direction, parent)

    def flange(self, x, sign, depth):
        s, z = self.s, self.z
        w, h = (80.,180.) if depth==82 else (90.,220.)
        a, b = x+sign*8., x+sign*98.
        # Approximate envelope. The saddle opens at the side of the channel.
        parts = [_body((s,x+sign*4.,z-h*.5),(s,x+sign*4.,z+h*.5),w,8.),
                 _body((s-23.5,a,self.lo-1.),(s-23.5,b,self.lo-1.),4.,depth+2.)]
        for side in (-1.,1.):
            face = z+side*(depth/2.+3.)
            parts.append(_body((s-2.,a,face),(s-2.,b,face),47.,4.))
        plate = self.product(catalog.FLANGES[depth], parts, self.root)
        for side in (-1.,1.):
            self.anchor((s,x,z+side*(h*.5-20.)),(0.,sign,0.),plate,8.)
        # Locations, fastener and drilled holes require a project detail.
        for off in (33.,73.):
            c = x+sign*off
            length = 5.*math.ceil((depth+24.)/5.)
            start = (s,c,self.lo-7.)
            bolt = self.put('bolt','Болт М10×%g · эскиз'%length,start,
                            (s,c,start[2]+length),10.,plate)
            _join(bolt,self.root)
            self.put('washer','Шайба М10',start,(s,c,self.lo-5.),24.,bolt,bore=11.)
            self.lock(bolt,(s,c,self.hi+5.),(0.,0.,1.),plate)

    def wall(self, x, sign):
        depth = _DEPTH[self.profile]
        if self.plan.get('catalog_nodes') and depth in catalog.FLANGES:
            return self.flange(x,sign,depth)
        s, l = self.s, self.lo
        d = (0., sign, 0.)
        vertical = _body((s, x+3*sign, l-96.), (s, x+3*sign, l), 60., 6.)
        foot = _body((s, x+6*sign, l-3.), (s, x+90*sign, l-3.), 60., 6.)
        angle = self.put('angle', 'Уголок опорный 96×90×60×6', vertical['a'], vertical['b'],
                         (60., 6.), self.root, pieces=[vertical, foot])
        self.anchor((s, x, l-56.), d, angle)
        c = x+54.*sign
        up = (0., 0., 1.)
        cap = self.plate(c, self.hi+2., 45., 4., self.root, 40.)
        length = 5.*math.ceil((self.hi-l+24.)/5.)
        bolt = self.put('bolt', 'Болт М10×%g · эскиз' % length, (s, c, l-8.), (s, c, l-8.+length), 10., angle)
        _join(bolt, self.root)
        self.put('washer', 'Шайба М10', bolt['a'], (s, c, l-6.), 24., bolt, bore=11.)
        self.lock(bolt, (s, c, self.hi+4.), up, cap)

    def ceiling(self, x):
        slab, s = self.plan['slab'], self.s
        if slab is None or slab-self.hi < 38.:
            self.warn('Нет места для верхнего крепления к перекрытию.')
            return
        if self.plan.get('catalog_nodes'):
            plate = self.product(catalog.CEILING,[
                _body((s,x-60.,slab-2.),(s,x+60.,slab-2.),40.,4.),
                _body((s,x,slab-12.),(s,x,slab-4.),17.,17.)])
            for shift in (-40.,40.):
                self.anchor((s,x+shift,slab),(0.,0.,-1.),plate,4.)
            lower = self.plate(x, self.lo-2., 45., 4., self.root, 40.)
            self.rod(x, self.lo-4., slab-12., lower, plate, True)
            return
        plate = self.plate(x, slab-3., 60., 6., None, 120., 'Пластина подвеса')
        for shift in (-40., 40.):
            self.anchor((s, x+shift, slab), (0., 0., -1.), plate)
        lower = self.plate(x, self.lo-2., 45., 4., self.root, 40.)
        insert = self.put('nut', 'Гайка приварная М10', (s, x, slab-14.), (s, x, slab-6.),
                          20., plate, bore=10.)
        self.rod(x, self.lo-4., slab-14., lower, insert, True)

    def rod(self, x, low, high, bottom, top, ceiling=False, clamp=False):
        if high-low<=0:
            self.warn('Шпилька не помещается между опорными поверхностями.')
            return
        z1 = high+12. if not ceiling else high+8.
        z0 = low-12.
        rod = self.stud('rod',(self.s, x, z0),(self.s, x, z1),top)
        _join(rod, bottom)
        _join(rod, self.root)
        self.lock(rod, (self.s, x, low), (0., 0., 1. if clamp else -1.), bottom)
        self.lock(rod, (self.s, x, high), (0., 0., -1. if ceiling else 1.), top)
        return rod

    def catalog_brace(self, x, sign):
        """Two TB TR 45 brackets. The wall anchor and slot connection are provisional."""
        self.node += ' · Тяга'
        r, s = self.b['reach'], self.s
        c, z = x+sign*r, self.hi
        if r < 140. or r > self.span*.5:
            self.warn('Для скоб 45° проверьте вылет и зазор до фланца.')
            return
        if self.plan['slab'] is not None and z+r+20.>self.plan['slab']:
            self.warn('Скоба тяги выходит за перекрытие.')
        if any(abs(q['x']-c)<60. for q in self.b['points']):
            self.warn('Крепление тяги пересекается с подвесом. Измените вылет.')
        if self.b['left'] and self.b['right'] and self.span-2.*r<60.:
            self.warn('Скобы левой и правой тяг пересекаются.')
        a, b = (s,x,z+r), (s,c,z)
        d = (0.,sign/math.sqrt(2.),-1./math.sqrt(2.))
        # Ideal load line through wall face / top edge. Nut seats are offset inwards.
        centres = (_at(a,d,41.),_at(b,d,-41.))
        self.bearing = [(c,.5)]
        tie = self.stud('tie',_at(centres[0],d,-14.),_at(centres[1],d,14.))
        for i, centre in enumerate(centres):
            self.bearing = [(c,1.)] if i else ()
            # 33.5 x 40 mounting foot, split arms and return with the rod in the slot.
            if not i:
                start = (s,x+2.*sign,a[2]-16.75)
                end = (s,x+2.*sign,a[2]+16.75)
                normal = (0.,sign,0.)
            else:
                start = (s,c-sign*16.75,z+2.)
                end = (s,c+sign*16.75,z+2.)
                normal = (0.,0.,1.)
            base = _body(start,end,40.,4.)
            across = (0.,sign/math.sqrt(2.),1./math.sqrt(2.))
            fold = _at(centre,across,-15.75)
            bodies = [base]
            for side in (-1.,1.):
                offset = (side,0.,0.)
                u,v = _at(start,offset,12.75),_at(fold,offset,12.75)
                bodies.extend([_body(u,v,14.5,4.),_body(v,_at(v,across,31.5),14.5,4.)])
            bracket = self.product(catalog.BRACKET,bodies,tie)
            for side in (-1.,1.):
                nut = self.put('nut','Гайка М10 · сверить шаг',_at(centre,d,2.*side),
                               _at(centre,d,10.*side),19.6,tie,kg=.01,bore=10.)
                nut['review'] = 'Гайка HN 09114102, сверить шаг резьбы с TTR'
                _join(nut,bracket)
            if not i:
                self.anchor(a,normal,bracket,4.)
            else:
                bolt = self.put('bolt','Болт М10×30 · паз профиля',(s,c,z+4.),(s,c,z-26.),10.,bracket)
                shoe = self.put('plate','Гайка в паз М10 · подбор',(s,c-25.,z-12.),(s,c+25.,z-12.),
                                (20.,8.),self.root,kg=.03)
                _join(bolt,shoe)
                _join(bracket,self.root)

    def brace(self, x, sign):
        if self.plan.get('catalog_tie'):
            return self.catalog_brace(x,sign)
        s, z = self.s, self.z
        h, r = self.b['rise'], self.b['reach']
        if not PIN_OFFSET < r < self.span or h<=0 or self.plan['tie']<=0:
            self.warn('Проверьте вылет, подъём и площадь тяги.')
            return
        w = math.sqrt(4.*self.plan['tie']/math.pi)
        self.node += ' · Тяга'
        if self.plan['slab'] is not None and z+h+40.>self.plan['slab']:
            self.warn('Верхний узел тяги выходит за перекрытие.')
        # The bar is offset to the outside of the web. Idealized pinned ends.
        c = x+sign*r
        side = s+20.5+w*.5
        a, b = (side, x+PIN_OFFSET*sign, z+h), (side, c, z)
        if h < self.hi-z+42.:
            self.warn('Верхний кронштейн тяги задевает балку.')
        if any(abs(q['x']-c)<11. for q in self.b['points']):
            self.warn('Болт тяги пересекается со шпилькой.')
        if self.b['left'] and self.b['right'] and abs(self.span-2.*r)<24.:
            self.warn('Точки крепления двух тяг пересекаются.')
        self.bearing = [(c, .5)]
        length = _dist(a,b)
        direction = tuple((v-u)/length for u,v in zip(a,b))
        tie = self.put('tie', 'Тяга · эскиз A=%g мм²' % self.plan['tie'],
                       _at(a,direction,11.), _at(b,direction,-11.), w, length=length-22.)
        self.bearing = [(c, 1.)]
        along = (1., 0., 0.)
        for idx, (u, v) in enumerate(((c, z), (a[1], a[2]))):
            if idx:
                self.bearing = ()
                back = _body((s, x+3.*sign, v-40.), (s, x+3.*sign, v+40.), 60., 6.)
                ear = _body((s+17.5, x+6.*sign, v), (s+17.5, x+60.*sign, v), 6., 36.)
                support = self.put('angle', 'Кронштейн тяги 80×60×6', back['a'], back['b'],
                                   (60., 6.), pieces=[back, ear])
                self.anchor((s, x, v-22.), (0., sign, 0.), support)
                start = s+14.5
            else:
                support, start = self.root, s-20.5
            start_point, end = (start-2., u, v), (s+20.5+w, u, v)
            eye = self.put('washer', 'Проушина тяги Ø24×%g · приварная' % w,
                           (s+20.5, u, v), end, 24., tie, bore=11.)
            length = math.ceil((end[0]+12.-start_point[0])/5.)*5.
            pin = self.put('bolt', 'Болт М10×%g · эскиз' % length,
                           start_point, _at(start_point, along, length), 10., support)
            _join(pin, eye)
            self.put('washer', 'Шайба М10', start_point, (start, u, v), 24., pin, bore=11.)
            self.lock(pin, end, along, eye)

    def band(self, item, centre):
        # A sloping duct is circular in its own normal plane. Place the top
        # tangent under the threaded rod, not at the top of the whole duct.
        ends = sorted(item['round_axis'])
        width = item['x1']-item['x0']
        slope = 0.
        z = (item['z1']+item['z0'])*.5
        if len(ends)==2 and ends[1][0]-ends[0][0]>1. and abs(ends[1][1]-ends[0][1])<1.:
            p, q = ends
            slope = (q[2]-p[2])/(q[0]-p[0])
            z = p[2]+slope*(self.s-p[0])
            if p[3]:
                width = max(width, float(p[3])+2.*item['jacket'])
        else:
            self.warn('Проверьте ось круглого участка и положение хомута.')
        radius = (width*.5+1.5)/math.cos(math.pi/32.)
        cosine = 1./math.hypot(slope,1.)
        sine = slope*cosine
        mid = self.s+radius*sine
        if len(ends)==2 and (mid<ends[0][0]+12.5 or mid>ends[1][0]-12.5):
            self.warn('Хомут выходит за прямой участок.')
        mid_z = z+(mid-self.s)*slope
        ring = [(mid-radius*sine*math.cos(i*math.pi/16.),
                 centre+radius*math.sin(i*math.pi/16.),
                 mid_z+radius*cosine*math.cos(i*math.pi/16.)) for i in range(33)]
        pieces = [dict(_body(a, b, 25., 3.), normal=(cosine, 0., sine))
                  for a, b in zip(ring, ring[1:])]
        low = ring[0][2]+1.
        pieces.append(_body((self.s,centre-12.,low+6.), (self.s,centre+12.,low+6.), 20., 12.))
        band = self.put('saddle', 'Хомут с муфтой · Ø%.1f' % width,
                        ring[0], ring[16], (25., 3.), pieces=pieces)
        return band, low+12.

    def hanger(self, item, xs):
        s, high = self.s, self.hi+4.
        centre = sum(xs)/len(xs)
        share = [(x, 1./len(xs)) for x in xs]
        self.bearing = share
        if len(xs)==1 and item['single']:
            lower, low = self.band(item, centre)
        elif item['kind']=='equipment':
            top = item['z1']+6.
            low = top+8.
            width = item['x1']-item['x0']
            length = max(max(xs)-min(xs)+60.,width)
            lower = self.plate(centre, top-3., 60., 6., None, length, 'Планка оборудования')
            if centre-length/2.<0 or centre+length/2.>self.span:
                self.warn('Планка выходит за границы пролёта.')
            # Keep bolt heads clear of the two welded coupling nuts.
            delta = min(width*.5-25., (max(xs)-min(xs))*.5-35.)
            if delta<15.:
                self.warn('Недостаточно места для крепления планки к оборудованию.')
                delta = 15.
            for x in (centre-delta, centre+delta):
                bolt = self.put('bolt', 'Болт М10×30 · к корпусу', (s, x, top+2.), (s, x, top-28.),
                                10., lower)
                self.put('washer', 'Шайба М10', (s, x, top), bolt['a'], 24., bolt, bore=11.)
        else:
            low = item['z0']-45.
            lower = self.channel(min(xs)-30., max(xs)+30., item['z0']-20.5, 2)
            if min(xs)<30. or max(xs)>self.span-30.:
                self.warn('Траверса выступает за границы пролёта.')
            if min(xs)>item['x0']-5. or max(xs)<item['x1']+5.:
                self.warn('Шпилька задевает корпус или изоляцию.')
        if len(xs)>2:
            self.warn('Проверьте шаг подвесов общей траверсы.')
        for x in xs:
            self.bearing = [(x, 1.)]
            edge = 118. if self.plan.get('catalog_nodes') and _DEPTH[self.profile] in catalog.FLANGES else 94.
            if min(x,self.span-x)<(edge if self.plan['walls'] else 40.):
                self.warn('Шпилька задевает опорный узел балки.')
            upper = self.plate(x, high-2., 45., 4., self.root, 40.)
            bottom = lower
            if lower['kind']=='profile':
                bottom = self.plate(x, low+2., 45., 4., lower, 40.)
            elif lower['kind']=='plate':
                bottom = self.put('nut', 'Гайка приварная М10', (s,x,low-8.), (s,x,low),
                                  20., lower, bore=10.)
            if lower['kind'] in ('saddle','plate'):
                if low+10.>self.lo:
                    self.warn('Для нижнего узла шпильки не хватает высоты.')
                rod = self.rod(x, low, high, bottom, upper, False, True)
            else:
                rod = self.rod(x, low, high, bottom, upper)
            if rod:
                _join(rod, lower)
            if self.plan['slab'] is not None and high+12.>self.plan['slab']:
                self.warn('Верхний конец шпильки выходит за перекрытие.')

    def run(self, items, plain):
        extra = 0. if self.plan['walls'] else 35.
        inset = flange_inset(self.plan, self.profile)
        self.root = self.channel(inset-extra, self.span+extra-inset, self.z, self.profile, True)
        self.root['distributed_kg'] = (self.span-2.*inset)*PROFILES[self.profile][1]/1000.
        for i, (x, sign, name, side) in enumerate(((0., 1., 'Слева', 'left'),
                                                   (self.span, -1., 'Справа', 'right'))):
            self.node = self.label+' · '+name
            self.bearing, self.end = (), i
            self.ground[i] += extra*PROFILES[self.profile][1]/1000.
            if self.plan['walls']:
                self.wall(x, sign)
                if self.b[side] and not plain:
                    self.brace(x, sign)
            else:
                self.ceiling(x)
        seats = {}
        for point in self.b['points']:
            seat = point['seat']
            group = seats.setdefault(seat, (set(), set()))
            group[0].add(point['x'])
            group[1].add(point['id'])
        occupied = []
        for j, seat in enumerate(sorted(seats, key=lambda k:(min(seats[k][0]), k))):
            self.node = self.label+' · П%d' % (j+1)
            xs, ids = seats[seat]
            self.sources = sorted(ids.union(layer for uid in ids for layer in items[uid]['layers']))
            for x in sorted(xs):
                if any(abs(x-t)<40.-.01 for t in occupied):
                    self.warn('Накладки шпилек пересекаются. Разведите точки подвеса.')
                occupied.append(x)
            self.hanger(items[seat], sorted(xs))
        self.kit['loads'].append(sorted(self.points.items()))
        self.kit['ground'].append(self.ground)


def check_links(parts):
    """Every physical beam has its own connected network of edited parts."""
    by_id = dict((p['key'],p) for p in parts)
    if len(by_id)!=len(parts):
        raise ValueError('Повтор ключа детали.')
    roots = [p for p in parts if p['kind']=='profile' and p['name'].startswith('Балка ')]
    seen = set()
    todo = list(roots)
    while todo:
        p = todo.pop()
        if p['key'] in seen:
            continue
        seen.add(p['key'])
        for key in p['links']:
            other = by_id.get(key)
            if not other or other['beam']!=p['beam'] or p['key'] not in other['links']:
                raise ValueError('Нарушена связь в узле '+p['node'])
            todo.append(other)
    return [p for p in parts if p['key'] not in seen]


def flange_inset(plan,profile):
    return 8. if (plan.get('catalog_nodes') and plan['walls'] and _DEPTH[profile] in catalog.FLANGES) else 0.


def build(plan, plain=False):
    """Build the takeoff, the assembly and the fixed (non-payload) load case together."""
    kit = dict(axis=plan['axis'], origin=plan['origin'], parts=[], loads=[], ground=[],
               incomplete=[r['id'] for r in plan['rows'] if r['incomplete']],
               blocked=list(plan['blocked']), walls=plan['walls'], span=plan['span'])
    items = dict((item['id'], item) for item in plan['items'])
    for i in range(len(plan['beams'])):
        _Beam(plan, kit, i, plain).run(items, plain)
    kit['rows'] = _group(kit['parts'])
    kit['distributed_kg'] = [p['distributed_kg'] for p in kit['parts'] if 'distributed_kg' in p]
    catalog.prepare(kit)
    reasons = dict((item['pos'],item['reason']) for item in kit['unverified'])
    for row in kit['rows']:
        row['reason'] = reasons.get(row['pos'],'')
    orphan = check_links(kit['parts'])
    if orphan:
        kit['blocked'].append('Не соединены с балкой детали узла '+orphan[0]['node'])
    kit['kg'] = sum(p['kg'] for p in kit['parts'])
    total = sum(v for row in kit['ground'] for v in row)
    total += sum(v for row in kit['loads'] for x,v in row)
    total += sum(p.get('distributed_kg',0.) for p in kit['parts'])
    if abs(total-kit['kg'])>1.e-6:
        raise ValueError('Масса комплекта не совпала с нагрузками узлов.')
    return kit
