# -*- coding: utf-8 -*-
"""Verified stock only. A complete sketch and a partial material list are different things."""
from __future__ import unicode_literals
from .profile_stock import STOCK, ceil5
from .beam_loads import PROFILES

ROOT = 'https://termoclip.ru/mounting-systems/'
PDF = 'https://termoclip.ru/static/pdf/Termoclip_Catalog.pdf'
ROD = ROOT+'shpilki-rezbovye/shpilka-rezbovaya-korotkaya/shpilka-ttr-din-976-1-5-8-6g-09385113-ttr-m10x2000-din-976-1-5-8-6g/'
KERF = 3  # preliminary, mm
M10_AREA = 58.  # ISO 898-1, coarse pitch, tensile stress area, NOT a load limit
PLATE_LIMIT = 2.50  # kN recommended axial load TBP M 4F2 M10, article 09124002
BRACKET_LIMIT = 1.77  # kN per TB TR 45 4F2, not per assembly
BRACKET = '09135001'
CEILING = '09124002'
FLANGES = {82: '09255005', 124: '09255006'}
PRODUCTS = {}


def _item(sku, kind, name, kg, path, size):
    PRODUCTS[sku] = dict(kind=kind, name=name, kg=kg, url=ROOT+path, size=size, mm=0)


_item(BRACKET, 'angle', 'Скоба TB TR 45° 4F2', .09,
      'skoby-montazhnye/podvesnaya-skoba-reguliruemaya-45gradusov-4f/', (40.,4.))
_item(CEILING, 'plate', 'Пластина с гайкой TBP M 4F2 М10', .14,
      'opornye-plastiny/opornaya-plastina-dlya-srednih-nagruzok-4f2/', (40.,4.))
for depth, weight, width in ((82,1.41,80.), (124,1.74,90.)):
    _item(FLANGES[depth], 'angle', 'Фланец седельный TSF 41-%dD 8F4'%depth, weight,
          'sedelnye-flantcy/flanetc-sedelnyi-41h%d-8f4/'%depth, (width,8.))

for i, depth, path in ((0,82,'profil-montazhnyi-41h41d-sdvoennyi'),(1,62,'montazhnyj-profil-41h62h25'),
                       (2,41,'montazhnyj-profil-41h41h26'),(3,124,'profil-montazhnyi-sdvoennyi-41h41d')):
    label, kg_m = PROFILES[i][:2]
    for code in STOCK[depth]:
        mm = 6000 if code == STOCK[depth][-1] else 3000
        title = label.replace('×%d×'%depth, '×%dD×'%depth) if depth>62 else label
        PRODUCTS[code] = dict(kind='profile', name='Профиль %s Zn275 · %d мм'%(title,mm),
                              url=ROOT+'montazhnyj-profil/'+path+'/', size=(41.,depth),
                              mm=mm, label=label, kg_m=kg_m)


def _exclude(p):
    item = PRODUCTS.get(p['sku'])
    if item is None:
        if p['sku']:
            return 'Артикул не подтверждён'
        if p.get('review'):
            return p['review']
        if p['kind']=='anchor':
            return 'Подобрать анкер по основанию и усилиям'
        if ' · Тяга' in p['node']:
            return 'Эскиз узла тяги, комплект не подтверждён'
        return 'Эскиз, требуется подбор изделия'
    if p['kind']!=item['kind'] or tuple(p['size'])!=item['size']:
        return 'Вид или размер не соответствует артикулу'
    if item['mm']:
        if p['name'] not in ('Балка '+item['label'],'Траверса '+item['label']):
            return 'Проверить сечение профиля'
        if not 0.<p['length']<=item['mm']+1e-7:
            return 'Длина вне сортамента'
        if (abs(abs(p['b'][1]-p['a'][1])-p['length'])>.001 or
                abs(p['kg']-item['kg_m']*p['length']/1000.)>.0001):
            return 'Проверить длину и массу отрезка'
    elif (p['name']!=item['name'] or not p.get('pieces') or p['length'] or
          abs(p['kg']-item['kg'])>1e-7 or p.get('product')!=p['sku']):
        return 'Проверить исполнение узла'
    return ''


def prepare(kit):
    """First fit decreasing, each piece can only belong to one bar of the same SKU."""
    groups, excluded = {}, {}
    for p in kit['parts']:
        reason = _exclude(p)
        p.update(purchase='0', batch='', stock='', reason=reason)
        if reason:
            excluded.setdefault(p['pos'],dict(pos=p['pos'],name=p['name'],reason=reason,qty=0))['qty'] += 1
        else:
            groups.setdefault(p['sku'],[]).append(p)
    order, cuts = [], []
    for sku in sorted(groups):
        item = PRODUCTS[sku]
        bars = []
        for p in sorted(groups[sku],key=lambda t:(-t['length'],t['key'])):
            # Ignore model coordinate noise below one micron at the stock step.
            length = int(ceil5(round(p['length'],3))) if item['mm'] else 0
            bar = next((b for b in bars if b['remain']>=length),None) if length else None
            if bar is None:
                bar = dict(batch=sku+'-%03d'%(len(bars)+1),sku=sku,remain=item['mm'],cuts=[])
                bars.append(bar)
                p['purchase'] = '1'
                if length:
                    cuts.append(bar)
            p.update(stock=item['name'],batch=bar['batch'])
            if length:
                bar['cuts'].append(dict(key=p['key'],pos=p['pos'],mm=length,node=p['node']))
                bar['remain'] = max(0,bar['remain']-length-KERF)
        order.append(dict(sku=sku,name=item['name'],qty=len(bars),url=item['url']))
    kit.update(order=order,cut_plan=cuts,unverified=[excluded[k] for k in sorted(excluded)])


def validate(kit):
    if 'order' not in kit:
        raise ValueError('Эскиз без каталога. Сформируйте новую комплектацию.')
    fresh = dict(parts=[dict(p) for p in kit['parts']])
    prepare(fresh)
    if (any(kit.get(k)!=fresh[k] for k in ('order','cut_plan','unverified')) or
            any(a.get(k)!=b[k] for a,b in zip(kit['parts'],fresh['parts'])
                for k in ('stock','batch','purchase','reason'))):
        raise ValueError('Каталог или раскрой изменился. Пересоберите эскиз.')


def report(kit):
    if 'order' not in kit:
        return 'Архивный эскиз без проверки каталога.'
    validate(kit)
    lines = ['TERMOCLIP   /   ЧАСТЬ КОМПЛЕКТА',
             'Подтверждены отдельные изделия. Проверьте узлы и нагрузки перед закупкой.']
    if kit.get('blocked'):
        lines.append('Есть замечания к эскизу. Требуется исправление.')
    for row in kit['order']:
        lines.append('%s    %d шт.    %s'%(row['sku'],row['qty'],row['name']))
    if not kit['order']:
        lines.append('Нет подтверждённых изделий.')
    lines.extend(['','ВНЕ ЗАКАЗА   /   ПОЗИЦИИ ЭСКИЗА'])
    for row in kit['unverified']:
        lines.append('%s    %s   × %d    —    %s'%(row['pos'],row['name'],row['qty'],row['reason']))
    if kit['cut_plan']:
        lines.extend(['','ЗАГОТОВКИ   /   ПРЕДВАРИТЕЛЬНЫЙ РАСКРОЙ',
                      'Резерв длины до ближайших 5 мм вверх, пропил 3 мм. Размер в модели сохраняется.',
                      'До резки уточните зазоры, отверстия и привязки.'])
        for bar in kit['cut_plan']:
            lines.append('%s    '%bar['batch']+'   +   '.join('%d мм (%s, поз. %s)'%(c['mm'],c['node'],c['pos'])
                                                             for c in bar['cuts']))
    lines.extend(['','ИСТОЧНИКИ'])
    for row in kit['order']:
        lines.append(row['sku']+'    '+row['url'])
    if any(p.get('ttr') for p in kit['parts']):
        lines.extend(['TTR М10×2000    '+ROD, 'Код в каталоге 09385103    '+PDF+'#page=191',
                      'Сверить исполнение и шаг резьбы с поставщиком. Масса оценочная.'])
    if any(r['sku']==BRACKET for r in kit['order']):
        lines.extend(['Пример с консолью    '+PDF+'#page=88',
                      'Для модели принято сечение резьбы М10 с крупным шагом 58 мм².',
                      'Сопряжение с балкой и анкеровка требуют проверки.'])
    return '\n'.join(lines)
