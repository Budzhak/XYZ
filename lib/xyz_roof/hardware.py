# -*- coding: utf-8 -*-
"""Расстановка только в экранном эскизе. Координаты в мм, Z=0 на верху рамы."""
from __future__ import unicode_literals

BOLT='09384003'
POST_CAP='09379005'
BRACE='09374001'
ANGLE='09253003'
CLAMP='09380005'
SMALL='09369102'
LARGE='09371101'

# Заранее повёрнутые сетки имеют точку отсчёта по контактной грани.
CODES={'upper.angle':ANGLE,'lower.angle':ANGLE,'saddle':CLAMP,
       'cap21.end':'09379004','cap41.end':POST_CAP,'bolt.y':BOLT,
       'bolt.down':BOLT,'saddle41':'09380002','angle41':'09249001'}

def profile(card):
    beams=[p['sku'] for p in card['parts'] if p['sku'] in (SMALL,LARGE)]
    if len(beams)!=2 or beams[0]!=beams[1]:
        raise ValueError('Проверьте сечения балок карты H.')
    return beams[0]

def corner(beam):
    """Начало в оси стойки, Y внутрь. Сохраняем зазор до оси из образца RVT."""
    depth=124. if beam==LARGE else 82.
    top=-depth
    bottom=2.*top
    yield POST_CAP,0.,0.,-24.6,0
    for side,face,angle,bolt in ((1,top,'upper.angle',BOLT),(-1,bottom,'lower.angle','bolt.down')):
        yield angle,0.,0.,face,0
        yield bolt,0.,47.5,face+side*4.,0
        yield 'bolt.y',0.,24.5,face+side*27.,0
    yield BRACE,0.,20.5,bottom,0
    yield 'bolt.down',0.,275.1,bottom-4.,0
    yield 'bolt.y',0.,24.5,bottom-254.6,0
    # Скоба 09380004 для 82 мм в библиотеке отсутствует. Без неё
    # три болта не показываем, исходное количество карты не меняем.
    if beam==LARGE:
        yield 'saddle',0.,144.9,top,0
        for sign in (-1.,1.):
            yield 'bolt.down',sign*47.25,144.9,top-4.,0
        yield 'bolt.down',0.,144.9,top-127.,0

def hardware(l,b,n,card):
    beam=profile(card)
    parts=list(corner(beam))
    for side in (-1,1):
        for j in range(n):
            x=(l-141.)*(j/float(n-1)-.5)
            y=side*(b*.5+70.5)
            for key,xx,yy,zz,rot in parts:
                yield key,x-side*xx,y-side*yy,zz,rot+(180 if side>0 else 0)
        # Заглушки только на свободных торцах продольных балок и стоек.
        for end in (-1,1):
            for dz in ((41.25,82.75) if beam==LARGE else (20.5,61.5)):
                yield 'cap41.end',end*l*.5,side*(b*.5-74.4),-dz,180 if end<0 else 0
            if beam==LARGE:
                for dz in (10.5,113.5):
                    yield 'cap21.end',end*l*.5,side*(b*.5-74.4),-dz,180 if end<0 else 0

def notes(card):
    msg=('Вид 3D с крепежом · подкосов %d, уголков %d, заглушки и болты М10×30. '
         'Гайки и шайбы показаны условно на видимых болтах.'%(card['supports'],card['supports']*2))
    if profile(card)==SMALL:
        return msg+'\nСкоба 41×82 и три комплекта крепежа на каждую скобу в 3D пропущены. Нужна модель 09380004.'
    return msg+'\nСкоба 09380005 · внутренний размер образца 123 мм при высоте профиля 124 мм. Разница 1 мм. Проверьте посадку по чертежу.'

def example41():
    """Самостоятельный пример, только для просмотра. Ось стойки в (0,0)."""
    # Балка вдоль X, траверса вдоль Y. Выпуски только для примера узла.
    yield '09386004',0,0,73.2,0
    yield '09386004.red',0,0,73.2,0
    yield '09369002',0,0,375.4,0
    yield POST_CAP,0,0,675.4,0
    yield 'lower',-230,40.7,600,0
    yield 'cap41.end',70,40.7,600,0
    yield 'upper',-155,235,641,0
    yield 'cap41.end',-155,-65,641,-90
    yield '09380002',0,43,600,0
    yield 'bolt.down',0,40.7,575,0
    for sign in (-1.,1.):
        yield 'bolt.y',0,24.5,600.+47.25*sign,0
    yield 'saddle41',-155,40.7,620.5,0
    for sign in (-1.,1.):
        yield 'bolt.down',-155,40.7+47.25*sign,616.5,0
    yield 'bolt.down',-155,40.7,575.5,0


# Изготовитель · образец BIMLIB 9124.glb, единицы мм. Оболочки 90, 184 и 646
# составляют ОДНУ гайку с фиксатором. Шайба в GLB 356 имеет толщину 1,875.
# Координаты болта до дополнения — контактная грань уголка, скобы или подкоса.
NUT='09376002'
WASHER='09381003'
FASTENER_NAMES={}
for _direction in ('y','up','down'):
    FASTENER_NAMES['nut.'+_direction]='Гайка потайная TWN 41 8F M10'
    FASTENER_NAMES['washer.'+_direction]='Шайба M10 D28 по карте'
    CODES['nut.'+_direction]=NUT
    CODES['washer.'+_direction]=WASHER
THICKNESS=1.875
LIP=7.5
BOLTS=('bolt.y',BOLT,'bolt.down')
_DEPTH={'lower':41.,'upper':41.,SMALL:82.,LARGE:124.,'09370002':62.}


def _target(p, posts, bars):
    """Ищем открытый паз за крепёжной пластиной, а не только ближайшую ось."""
    k=p['key']
    x,y,z=p['x'],p['y'],p['z']
    if k=='bolt.y':
        sign=-1. if p['rot']%360==180 else 1.
        for post in posts:
            # Центральный болт у седловой скобы смотрит в боковую стенку балки.
            if (abs(post['x']-x)<.05 and abs((y-post['y'])*sign-24.5)<.05 and
                    post['rot']%360==p['rot']%360 and
                    abs(z-post['z'])<=abs(post['scale'][2])*924.6*.5-8.82):
                return 4.,p['rot']
        return None
    sign=1. if k==BOLT else -1.
    for bar in bars:
        depth=_DEPTH[bar['key']]
        offset=(z-bar['z'])*sign-depth*.5
        if not (2.99<=offset<=4.01):
            continue
        longitudinal=bar['role']=='long'
        if abs((y-bar['y']) if longitudinal else (x-bar['x']))>.05:
            continue
        # 41×41 имеет один паз, направление зависит от поворота профиля.
        # 41×62 в исходнике имеет перфорацию сверху, открытый паз внизу.
        if depth==41. and sign*bar['scale'][2]>0:
            continue
        if depth==62. and sign>0:
            continue
        return offset,(90 if longitudinal else 0)
    return None


def add_fasteners(items, card):
    """Показываем комплекты только там, где есть болт, подходящая карта и паз."""
    if not card or any(p.get('bolt_index') is not None for p in items):
        return
    qty=dict((p['sku'],p['qty']) for p in card['parts'])
    bolts=[(i,p) for i,p in enumerate(items) if p['key'] in BOLTS]
    if not bolts or len(bolts)>min(qty.get(WASHER,0),qty.get(BOLT,0)):
        return
    posts=[p for p in items if p['role']=='post']
    bars=[p for p in items if p['role'] in ('long','cross')]
    # Без стоек одновременно применены 09376002 и 09377002. Нет разметки по узлам.
    nut_ok=card.get('series')!='N' and qty.get(NUT,0)>=len(bolts) and '09377002' not in qty
    extra=[]
    for i,p in bolts:
        k=p['key']
        axis='y' if k=='bolt.y' else 'z'
        direction='y' if k=='bolt.y' else 'down' if k=='bolt.down' else 'up'
        sign=1. if k==BOLT or (k=='bolt.y' and p['rot']%360==0) else -1.
        # Сдвиг всего болта к головке на толщину фактической сетки шайбы.
        washer=dict(p,key='washer.'+direction,bolt_index=i)
        extra.append(washer)
        where=_target(p,posts,bars) if nut_ok else None
        if where:
            offset,rot=where
            nut=dict(p,key='nut.'+direction,rot=rot,bolt_index=i)
            nut[axis]-=sign*(offset+LIP)
            extra.append(nut)
        p[axis]+=sign*THICKNESS
    items.extend(extra)
