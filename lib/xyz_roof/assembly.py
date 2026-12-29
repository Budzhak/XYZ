# -*- coding: utf-8 -*-
"""Геометрия эскиза и проверки в миллиметрах, кг и кН. Без Revit и WPF."""
from __future__ import unicode_literals
import math
import os
if globals().get('__package__'):
    from . import picker, hardware, series, constraints, profile_stock as stockrules
else:
    import picker, hardware, series, constraints, profile_stock as stockrules

# Размеры в плане, глубина гнезда от подошвы по сеткам, смещение начала сетки,
# рекомендуемые пределы кН для мягкой кровли и твёрдого основания, альбом с.9.
BASES={'09386008':(335.,180.,17.5,0.,1.,2.),
       '09386002':(335.,335.,17.5,0.,2.,4.),
       '09386004':(480.,480.,stockrules.DB_SEAT,73.2,4.,7.)}
SIZES=('09386008','09386002','09386004')
SECTIONS=stockrules.SECTIONS
FIX_NAMES={'09380002':'Скоба 41×41','saddle41':'Скоба 41×41','saddle':'Скоба 41×124',
           'saddle62':'Скоба 41×62','upper.angle':'Верхний уголок','lower.angle':'Нижний уголок',
           'lower.angle8':'Нижний уголок 4F8','upper.angle8':'Уголок 4F8','angle41':'Уголок 4F2','09374001':'Подкос L310',
           'cap21.end':'Заглушка 41×21','cap41.end':'Заглушка 41×41','09379005':'Заглушка стойки',
           '09384003':'Болт М10×30','bolt.down':'Болт М10×30','bolt.y':'Болт М10×30'}
FIX_NAMES.update(hardware.FASTENER_NAMES)
ROLES={'base':'Опора','post':'Стойка','long':'Балка','cross':'Траверса','fix':'Крепёж'}
SKU=dict(hardware.CODES,**{'lower.angle8':'09253001','upper.angle8':'09253001','saddle62':'09380003','upper':'09369002','lower':'09369002'})
def mm(x):
    return ('%.2f'%x).rstrip('0').rstrip('.').replace('.',',')

def extended_posts(card,h):
    # Диапазон паспорта не расширяем. Изменённая серия H — только эскиз.
    return bool(card and card['series']=='H' and h>card['height_max'])

def catalog():
    path=os.path.dirname(os.path.abspath(__file__))
    hcards,index=picker._catalog(path)
    models=picker._read(path,'models.json')['models']
    for c in hcards:
        ids=set(p['sku'] for p in c['parts'])
        c.update(series='H',source_page=13,height_min=700,height_max=700,top='long',
                 missing_models=sorted(ids.difference(models)),
                 spec_only=sorted(s for s in ids if not models.get(s,{}).get('geometry',True)),
                 unconfirmed_skus=sorted(s for s in ids if index.get(s,{}).get('status')!='exact'))
    more=picker._read(path,'other.json')['cards']
    if len(set(c['code'] for c in hcards+more))!=len(hcards)+len(more):
        raise ValueError('Повторяются коды карт Termoclip.')
    for c in more:
        if c['series'] not in ('L','S','N') or c['supports']%2 or c['height_min']>c['height_max']:
            raise ValueError('Проверьте карту '+c['code'])
        for name in ('length','width','load_kg','height_min','height_max','supports'):
            picker._check_int(c[name])
        for p in c['parts']:
            picker._check_sku(p['sku'])
            picker._check_int(p['qty'])
    return hcards+more

def mass_value(known,load):
    value=float(picker._positive(load,'Расчётная нагрузка, кг')) if load else 0.
    if math.isnan(value) or math.isinf(value): raise ValueError('Проверьте нагрузку.')
    return max(known or 0.,value),value

def footprint(p):
    x,y=BASES[p['key']][:2]
    return (y,x) if p['rot']%180 else (x,y)

def clearance(items):
    bases=[p for p in items if p['role']=='base']
    if len(bases)<2:raise ValueError('Не найдены опоры рамы.')
    gap=float('inf')
    for i,p in enumerate(bases):
        w,d=footprint(p)
        for q in bases[:i]:
            a,b=footprint(q)
            gx=abs(q['x']-p['x'])-(w+a)/2.
            gy=abs(q['y']-p['y'])-(d+b)/2.
            gap=min(gap,math.hypot(gx,gy) if min(gx,gy)>0 else max(gx,gy))
    return gap

def support_limit(bases, surface):
    if not surface:return None
    return sum(BASES[key][3+surface] for key in bases)

def rate(card,l,b,h,mass,surface,has62):
    notes=[]
    if card.get('blocked'):notes.append(card.get('warning') or 'Спорная карта')
    if not has62 and any(p['sku'] in ('09370002','09370003') for p in card['parts']):
        notes.append('Нет модели 41×62')
    if l>card['length']+.01 or b>card['width']+.01:notes.append('Мала посадка')
    if not card['height_min']<=h<=card['height_max']:notes.append('Другая высота')
    if mass>card['load_kg']:notes.append('Перегрузка на %s кг'%mm(mass-card['load_kg']))
    cap=support_limit([card['parts'][0]['sku']]*card['supports'],surface)
    if cap and mass*.00980665>cap:notes.append('Превышен ориентир опор')
    return notes

def order(cards,l,b,h,mass,surface,has62):
    def rank(c):
        notes=rate(c,l,b,h,mass,surface,has62)
        return (bool(c.get('blocked')),bool(notes),int('Мала посадка' in notes),
                int('Другая высота' in notes),len(notes),c['length']*c['width'],c['supports'],c['load_kg'])
    return sorted(cards,key=rank)

def h_min(n):
    # Не даём двум противоположным подкосам встретиться в середине пролёта.
    return 141.+480.*(n-1), 480.-141.

def make(l,b,h,n,card,has62,with_omissions=False):
    if card and card.get('blocked'):raise ValueError(card['warning'])
    if card and card['series']!='H':
        data=series.build(card,h,has62)
        if data['blocked']:raise ValueError(data['blocked'])
        return data
    items=[]
    def add(role,key,x,y,z,rot=0,scale=(1.,1.,1.)):
        items.append(dict(role=role,key=key,x=x,y=y,z=z,rot=rot,scale=scale))
    def stand(x,y,rot,top):
        add('base','09386004',x,y,-h+73.2,rot)
        low=-h+stockrules.DB_SEAT
        add('post','09369002',x,y,(low+top)*.5,rot,(1.,1.,(top-low)/stockrules.POST_MESH))
    if card is None:
        if l<=110 or b<=0 or h<=88.5 or n not in (2,3,4):
            raise ValueError('Проверьте габариты рамы и число траверс.')
        long_cut,cross_cut,_=stockrules.db_cuts(l,b,h)
        if (l-110.)/(n-1)<41:raise ValueError('Траверсы пересекаются. Увеличьте L или уменьшите их число.')
        for side in (-1,1):
            rot=180 if side>0 else 0
            add('long','lower',0.,side*b*.5,-68,0,(long_cut/2290.,1.,1.))
            for end in (-1,1):
                x=l*.5*end
                y=b*.5*side
                add('fix','09380002',x,y-side*2.3,-67.5,rot)
                stand(x,y+side*40.55,rot,0.)
                items[-1]['y']=y+side*40.7
        for i in range(n):
            x=(l-110.)*(i/float(n-1)-.5)
            add('cross','upper',x,0.,-27.,0,(1.,cross_cut/1050.,1.))
    else:
        lm,bm=h_min(n)
        if l<621. or b<bm or (l<lm and not with_omissions):
            raise ValueError('Опоры 480×480 пересеклись бы. Для %d опор нужны L ≥ %s и B ≥ %s мм. Поверните раму или выберите другую карту.'%(2*n,mm(lm),mm(bm)))
        stockrules.check('long',l)
        stockrules.check('cross',b+100.)
        stockrules.check('post',h-100.)
        beam=hardware.profile(card)
        thick=SECTIONS[beam]
        blank=6000. if thick==124 else 3000.
        for side in (-1,1):
            add('long',beam,0.,side*(b*.5-74.4),-thick*.5,0,(l/blank,1.,1.))
            for j in range(n):
                x=(l-141.)*(j/float(n-1)-.5)
                stand(x,side*(b*.5+70.5),180 if side>0 else 0,-24.6)
        for j in range(n):
            x=(l-141.)*(j/float(n-1)-.5)
            add('cross',beam,x,0.,-1.5*thick,90,((b+100.)/blank,1.,1.))
        for key,x,y,z,rot in hardware.hardware(l,b,n,card):
            add('fix',key,x,y,z,rot)
    return dict(items=items,length=l,width=b,height=h,notes='',blocked='')

def assign(items):
    counts={}
    for p in items:
        role=p['role']
        counts[role]=counts.get(role,0)+1
        p['id']=role+str(counts[role])
        p['number']=counts[role]
        p['original']=p['key']

def label(p):
    key=p['key']
    name=FIX_NAMES.get(key,'Крепёж') if p['role']=='fix' else ROLES[p['role']]
    return '%s №%d'%(name,p.get('display_number',p['number']))

def stock(key,part=None,card=None):
    if part and key in SECTIONS and part['role'] in ('long','cross'):
        sku=stockrules.article(part,card,key)
        return '41×%d мм · %s'%(SECTIONS[key],sku)
    if key in BASES:
        return '%d×%d мм · %s'%(BASES[key][0],BASES[key][1],key)
    if key in SECTIONS:
        return '41×%d мм · %s'%(SECTIONS[key],SKU.get(key,key))
    name={'09369002':'41×41 · заготовка 3000','09369003':'41×41 · заготовка 6000'}.get(key,FIX_NAMES.get(key,'Крепёж'))
    return '%s · %s'%(name,SKU.get(key,key))

def alternatives(p,family,assets):
    k=p['original']
    if p['role']=='base':
        return list(SIZES[:2] if family=='N' else SIZES)
    if p['role'] in ('long','cross'):
        return [v for v in ('lower' if p['role']=='long' else 'upper','09370002',hardware.SMALL,hardware.LARGE) if v in assets]
    if p['role']=='post':
        return [v for v in stockrules.STOCK[41] if stockrules.article(p,None,v)==v]
    if k in ('upper.angle','upper.angle8') and 'upper.angle8' in assets:
        return ['upper.angle','upper.angle8']
    return [k]

def edit(data,card,overrides,assets):
    items=data['items']
    family=card['series'] if card else 'db'
    hardware.add_fasteners(items,card)
    assign(items)
    constraints.attach(items,card)
    excluded=overrides.get('_excluded',())
    data['all_items']=items[:]
    kept,dropped=constraints.retain(items,excluded)
    data['omitted']=dropped
    omit_ids=set(p['id'] for p in dropped)
    def depth(p):
        return SECTIONS[p['key']]
    def length(p):
        k=p['key']
        axis=1 if k=='upper' else 0
        return abs(p['scale'][axis])*assets[k][0][axis]
    posts=[p for p in items if p['role']=='post']
    bars=[p for p in items if p['role'] in ('long','cross')]
    for p in bars:p['span']=length(p)
    modified=False
    for p in items:
        k=p['original']
        new=overrides.get(p['id'],k) if p['id'] not in omit_ids else k
        if new==k:continue
        if new not in alternatives(p,family,assets):
            raise ValueError('Вариант не подходит для детали «%s».'%label(p))
        if p['role']=='base':
            p['z']+=BASES[new][3]-BASES[k][3]
            if posts:
                post=posts[p['number']-1]
                extra=BASES[k][2]-BASES[new][2]
                post['z']-=extra*.5
                sz=post['scale'][2]+extra/stockrules.POST_MESH
                if sz<=0:raise ValueError('Недостаточно места для стойки.')
                post['scale']=(1.,1.,sz)
        elif p['role'] in ('long','cross'):
            span=length(p)
            idx=1 if new=='upper' else 0
            scale=[1.,1.,1.]
            scale[idx]=span/assets[new][0][idx]
            p['scale']=tuple(scale)
            p['rot']=90 if p['role']=='cross' and idx==0 else 0
            modified=True
        p['key']=new
    items[:]=kept
    bars=[p for p in bars if p['id'] not in omit_ids]
    if modified:
        # Располагаем балки по контактным граням. Не рисуем штатный крепёж на новом сечении.
        top=card['top'] if card and family!='N' else 'long' if family=='N' else 'cross'
        upper=[p for p in bars if p['role']==top]
        lower=[p for p in bars if p['role']!=top]
        high=max([depth(p) for p in upper] or [0])
        if len(set(depth(p) for p in upper))>1:
            data['stepped']=True
        for p in upper:p['z']=-high+depth(p)*.5
        for p in lower:p['z']=-high-depth(p)*.5
        if family=='N' and lower:
            if len(set(depth(p) for p in lower))>1:
                raise ValueError('Для одинаковой высоты опор замените весь нижний ярус.')
            new_h=80.+high+depth(lower[0])
            for p in items:
                if p['role']=='base':p['z']=-new_h
            data['height']=new_h
        if any(-p['z']+.5*depth(p)>=data['height']-max([BASES[q['key']][2] for q in items if q['role']=='base'] or [0]) for p in bars):
            raise ValueError('Для такого сечения недостаточно высоты. Выберите более высокий вариант.')
        items[:]=[p for p in items if p['role']!='fix']
    # Замена основания меняет длину стойки. Проверяем итоговый раскрой до вывода.
    for p in items:
        if p['role'] in stockrules.LABEL:
            sku=stockrules.article(p,card)
            if p['role']=='post':p['key']=sku
    data['changed_section']=modified
    gap=clearance(items) if sum(p['role']=='base' for p in items)>1 else None
    if gap is not None and gap<-.001:raise ValueError('Подошвы пересекаются на %s мм. Измените размеры или выберите другую опору.'%mm(-gap))
    data['gap']=gap
    return data
