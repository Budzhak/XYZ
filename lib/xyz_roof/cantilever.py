# -*- coding: utf-8 -*-
"""Two parallel wall consoles. Local coordinates in mm, equivalent gravity loads in kgf."""
from __future__ import unicode_literals
import math

SOURCE = 'https://termoclip.ru/mounting-systems/montazhnie_konsoli/konsol-41h41h26/'
# Standard finish, length in mm, SKU, shipping unit mass in kg. The published load
# diagrams are not transferable to a selected unit with arbitrary bearing points.
PRODUCTS = ((200,'09372001',.79),(300,'09372002',1.),(400,'09372003',1.16),
            (500,'09372004',1.37),(600,'09372005',1.58),(700,'09372007',1.8),
            (800,'09372008',2.02),(900,'09372009',2.21),(1000,'09372006',2.38))
LIMITS = (('arm','Груз на консоль','кгс'), ('shear','Вниз по стене','кгс'),
          ('pull','Верхний ряд на вырыв','кгс'), ('moment','Изгиб у стены','кгс·м'))
G = 9.80665


def fmt(v, n=1):
    if v is None:
        return '—'
    return ('%.*f'%(n, v)).rstrip('0').rstrip('.').replace('.', ',') if n else '%.0f'%v


def number(raw, name, optional=False, low=0., signed=False):
    if raw is None or not ('%s'%raw).strip():
        if optional:
            return None
        raise ValueError('Укажите «%s».'%name)
    try:
        v=float(('%s'%raw).strip().replace(',','.'))
    except (ValueError,TypeError):
        raise ValueError('Проверьте число в поле «%s».'%name)
    if math.isnan(v) or math.isinf(v) or abs(v)>1.e6 or (not signed and v<=low):
        raise ValueError('Проверьте значение «%s».'%name)
    return v


def suggested(data, turn=0):
    """Local X along the wall. Positive Y away from it. Guess CG from element centres."""
    items=data['items']
    if not items:
        raise ValueError('Для консолей нужно выделить оборудование или участок.')
    lo=[min(i['bounds'][k] for i in items) for k in range(3)]
    hi=[max(i['bounds'][k+3] for i in items) for k in range(3)]
    size=[h-l for h,l in zip(hi,lo)]
    width,depth=(size[1],size[0]) if turn%2 else tuple(size[:2])
    if width<=0 or depth<=0:
        raise ValueError('Не удалось определить габариты оборудования.')
    kg=[v.get('mass_kg') for v in items]
    known=all(k is not None and k>0. and k<=1.e6 for k in kg)
    total=sum(kg) if known else None
    dx=dy=0.
    if known:
        x,y=[sum((it['bounds'][k]+it['bounds'][k+3]-lo[k]-hi[k])*.5*it['mass_kg']
                 for it in items)/total for k in range(2)]
        dx,dy=((x,y),(y,-x),(-x,-y),(-y,x))[turn]
    load=data.get('manual_load_kg')
    if load is None or not ('%s'%load).strip():
        load=total
    index=next((i for i,t in enumerate(PRODUCTS) if t[0]>=depth+50.),len(PRODUCTS)-1)
    return dict(width=width,depth=depth,height=size[2],known=total,load=load,dx=dx,dy=dy,
                spacing=width*.75,gap=50.,index=index,turn=turn)


def calculate(data, opt):
    """Vertical dead load. Two reactions, equal reach. Rigid mounting plate couple M/z.
    Input resistances must already include interaction at the actual directions and
    lever arms. No standalone anchor load is inferred from a row resultant.
    """
    s=suggested(data,opt.get('turn',0))
    width,depth=s['width'],s['depth']
    mass=number(opt.get('load',s['load']),'нагрузка',True)
    spacing=number(opt.get('spacing',s['spacing']),'между консолями')
    dx=number(opt.get('dx',s['dx']),'сдвиг вдоль стены',signed=True)
    gap=number(opt.get('gap',s['gap']),'зазор от стены',signed=True)
    dy=number(opt.get('dy',s['dy']),'сдвиг от стены',signed=True)
    z=number(opt.get('z'),'плечо крепления',True)
    if abs(dx)>=spacing/2. or spacing>width+1.e-6:
        raise ValueError('Центр тяжести должен быть между консолями, а обе консоли под грузом.')
    if abs(dy)>depth/2. or gap<0:
        raise ValueError('Зазор должен быть от нуля, а центр тяжести в пределах глубины груза.')
    idx=opt.get('index',s['index'])
    if idx<0 or idx>len(PRODUCTS):
        raise ValueError('Выберите консоль.')
    if idx==len(PRODUCTS):
        length=number(opt.get('length'),'вылет консоли')
        dead=number(opt.get('own'),'масса одной консоли',True)
        sku=''
    else:
        length,sku,dead=PRODUCTS[idx]
    reach=gap+.5*depth+dy
    if reach<=0:
        raise ValueError('Проверьте расстояние от стены до центра тяжести.')
    arm_cg=number(opt.get('arm_cg'),'центр тяжести консоли от стены',True)
    if arm_cg is None:
        arm_cg=length/2.
    if arm_cg>length:
        raise ValueError('Центр тяжести консоли выходит за её край.')
    checks=[]
    limits=dict((k,number(opt.get(k),label,True)) for k,label,u in LIMITS)
    notes=[]
    if mass is None:
        notes.append('Укажите полную нагрузку участка с изоляцией, стыками и крепежом.')
    if dead is None:
        notes.append('Нужна масса одной консоли.')
    if z is None:
        notes.append('Для вырыва задайте плечо крепления по чертежу узла.')
    wall=(opt.get('wall') or '').strip()
    if not wall:
        notes.append('Укажите материал и толщину стены, данные анкеров.')
    missing=[label.lower() for key,label,unit in LIMITS if limits[key] is None]
    if missing:
        notes.append('Нужны пределы для одной стороны — '+', '.join(missing)+'.')
    if data.get('mass_review') and not opt.get('confirmed'):
        notes.append('Уточните массу изоляции и стыков.')
    if mass is not None and s['known'] is not None and mass+1.e-4<s['known']:
        notes.append('Указанная нагрузка меньше известной массы. Проверьте вес участка.')
    if any(v.startswith(('Пропущен','Не прочитан')) or 'Часть геометрии' in v for v in data.get('warnings',[])):
        notes.append('Есть пропуски в выделении. Проверьте состав и повторите выбор.')
    if not opt.get('confirmed'):
        notes.append('Проверьте опирание, центр тяжести, нагрузки и совместные пределы.')
    invalid=reach>length or gap+depth>length+1.e-6
    rows=[]
    for side,fraction in (('Левая',.5-dx/spacing),('Правая',.5+dx/spacing)):
        payload=fraction*mass if mass is not None else None
        q=m=t=None
        if payload is not None and dead is not None:
            q=payload+dead
            m=(payload*reach+dead*arm_cg)/1000.
            t=m*1000./z if z else None
            # R = a * payload_total + b for each check. Catalogue self mass
            # is permanent, not part of the variable equipment load.
            coeffs={'arm':(fraction,0.), 'shear':(fraction,dead),
                    'moment':(fraction*reach/1000.,dead*arm_cg/1000.)}
            if z:
                coeffs['pull']=(fraction*reach/z,dead*arm_cg/z)
            for key,label,unit in LIMITS:
                if limits[key] is not None and key in coeffs:
                    a,b=coeffs[key]
                    actual=a*mass+b
                    checks.append(dict(key=key,label=label,unit=unit,side=side,actual=actual,
                                      limit=limits[key],cap=(limits[key]-b)/a,ratio=actual/limits[key]))
        rows.append(dict(side=side,share=fraction,payload=payload,shear=q,pull=t,moment=m))
    peak=max(checks,key=lambda c:c['ratio']) if checks else None
    governs=min(checks,key=lambda c:c['cap']) if checks else None
    capacity=None
    ready=not notes
    if invalid:
        state,title='layout','Нужно проверить вылет консоли'
        notes.insert(0,'Для полной опоры по глубине нужно не менее %s мм. Уточните точки опирания.'%fmt(gap+depth))
    elif peak and peak['ratio']>1.:
        state,title='fail','Не проходит по заданным пределам'
        notes.insert(0,'%s консоль · %s · %s из %s %s.'%(
            peak['side'],peak['label'].lower(),fmt(peak['actual'],2),fmt(peak['limit'],2),peak['unit']))
        if ready and len(checks)==8 and governs['cap']>=0:
            capacity=governs['cap']
    elif notes:
        state,title='partial','Нужны данные для проверки'
    else:
        state,title='pass','Проходит по заданным пределам'
        capacity=governs['cap']
    return dict(s,load=mass,spacing=spacing,dx=dx,gap=gap,dy=dy,z=z,reach=reach,
                length=length,sku=sku,own=dead,arm_cg=arm_cg,wall=wall,limits=limits,
                rows=rows,state=state,title=title,notes=notes,capacity=capacity,governs=governs,
                peak=peak,checks=checks,index=idx,confirmed=bool(opt.get('confirmed')))


def quantity(v,unit='кгс',digits=1):
    return 'нет данных' if v is None else fmt(v,digits)+' '+unit


def answer(r):
    if r['capacity'] is None:
        return 'Общий предел не определён'
    if r['capacity']<.1:
        return 'Предел менее 0,1 кг'
    return 'На обе консоли ≈ %s кг'%fmt(math.floor(r['capacity']*10.)/10.)


def partial(r):
    g=r['governs']
    if not g or r['capacity'] is not None or r['state']=='layout':
        return ''
    if g['cap']<=0.:
        return 'Для проверки «%s» собственный вес исчерпал предел.'%g['label']
    return 'Только по введённым пределам — до %s кг груза. Ограничивает %s консоль, «%s».'%(
        fmt(math.floor(g['cap']*10.)/10.),g['side'].lower(),g['label'])


def request(data,r,mark):
    spec='TCA 41×41×2' if r['sku'] else 'Консоль по подбору'
    spec+=' · '+quantity(r['length'],'мм')
    order=[(r['sku'],spec,2,'шт.')] if r['sku'] and r['state'] not in ('layout','fail') else []
    quantity_table=[(spec,r['sku'] or 'Подобрать',2,'шт.'),
                    ('Крепление консоли к стене','Подобрать для основания',2,'узла'),
                    ('Крепление груза к консолям','Уточнить по опорным точкам','—','компл.')]
    summary=[('Нагрузка без консолей',quantity(r['load'],'кг',2)),('Одна консоль',quantity(r['own'],'кг',2)),
             ('Предел груза на обе консоли',quantity(math.floor(r['capacity']*10.)/10. if r['capacity'] is not None else None,'кг')),('Вылет',quantity(r['length'],'мм'))]
    rows=[(d['side'],quantity(d['payload'],'кг',2),quantity(d['shear'],'кгс',2),quantity(d['pull'],'кгс',2),
           quantity(d['moment'],'кгс·м',2)) for d in r['rows']]
    tables=[('Усилия на каждую консоль', ['Сторона','Груз','Вниз','Вырыв верхнего ряда','Изгибающий момент'],rows),
            ('Состав для согласования',['Деталь','Артикул или действие','Кол.','Ед.'],quantity_table),
            ('Выделение и расчёт масс',['Наименование','ID','Масса'],[(i.get('name',''),str(i.get('id','')),quantity(i.get('mass_kg'),'кг',2)) for i in data['items']]),
            ('Допуски одной стороны при совместном действии сил',['Проверка','Введённый предел'],
             [(label,quantity(r['limits'][key],unit,3)) for key,label,unit in LIMITS])]
    notes=['Габарит по стене × глубина × высота — %s × %s × %s мм. Поворот относительно осей выделения %d°.'%(
                fmt(r['width']),fmt(r['depth']),fmt(r['height']),r['turn']*90),
           'Две консоли симметрично относительно середины габарита, между осями %s мм. Зазор до стены %s мм.'%(fmt(r['spacing']),fmt(r['gap'])),
           'Центр тяжести груза от стены %s мм, сдвиг вправо %s мм. Центр тяжести одной консоли от стены %s мм.'%(
               fmt(r['reach']),fmt(r['dx']),fmt(r['arm_cg'])),
           'От верхнего ряда до зоны прижатия %s. Основание и крепёж — %s.'%(quantity(r['z'],'мм'),r['wall'] or 'уточнить'),
           'Принята общая жёсткая опора с двумя реакциями на одном вылете. Масса груза для расчёта указана в итогах и может отличаться от модели.',
           'Вертикальная статика. Вырыв дан на верхний ряд одной консоли. Нагрузку отдельного анкера и местные эффекты проверяет конструктор.',
           '1 кгс ≈ 9,81 Н. Для каждой стороны учитываются вес консоли и момент от вылета. Пределы в кгс задают для фактической схемы.',
           'Проверка исходных данных пользователем — '+('да.' if r['confirmed'] else 'требуется.')]
    if partial(r):
        notes.insert(0,partial(r))
    details=[]
    for item in data['items']:
        for key,name,kg,parts in item.get('mass_parts',[]):
            details.append((name,str(key),quantity(kg,'кг',3),' · '.join(parts)))
    if details:
        tables.append(('Расшифровка масс с учётом слоёв',['Наименование','ID','Масса','Состав'],details))
    if r['sku']:
        notes.append('По каталогу взяты артикул, длина и масса. Схему нагружения и допустимые усилия нужно подтвердить отдельно.')
    return dict(title='Настенные консоли',mark=mark or 'КС-01',status=r['title']+' · '+answer(r),
                summary=summary,notes=r['notes']+notes+list(data.get('warnings',[])),tables=tables,order=order,
                questions=['Подтвердите модель консоли, вылет, допустимый груз, прогиб и точки опирания.',
                    'Какие анкеры, их количество, шаг, отступы и глубина нужны для такой стены и совместного действия вырыва и сдвига?',
                    'Подтвердите полный комплект с креплениями, артикулами, количеством и условиями поставки.'],
                sources=[SOURCE] if r['sku'] else [])


def _enrich_rows(data, raw, note=''):
    """Join the hanger take-off by Revit ID, attributing each layer to its host exactly once."""
    from . import span_auto
    items=[dict(item) for item in data['items']]
    keys=dict((str(i['id']),i) for i in items)
    warnings=list(data.get('warnings',[]))
    review=bool(note)
    if note:
        warnings.append(note)
    rows=span_auto.sources(raw)
    by_id=dict((r['id'],r) for r in rows)
    extras={}
    for row in rows:
        key=row['id']
        if key in keys:
            continue
        host=row.get('host')
        if row.get('kind') in ('insulation','lining') and host in keys:
            extras.setdefault(host,[]).append(row)
        else:
            review=True
            warnings.append('Не учтён элемент %s. Проверьте принадлежность к выделению.'%key)
    for key,item in keys.items():
        host=by_id.get(key)
        if not host:
            warnings.append('Уточните массу и связи элемента %s.'%key)
            review=True
            continue
        parts=[host]+extras.get(key,[])
        for row in parts:
            if row.get('incomplete') or row.get('warnings') or row.get('est_kg') is None or row.get('catalog'):
                review=True
                msg=list(row.get('warnings') or ['Проверьте массу и стыки.'])
                warnings.append('%s · %s'%(row['id'],' '.join(msg)))
        vals=[row['est_kg'] for row in parts]
        item['mass_kg']=sum(vals) if all(v is not None for v in vals) else None
        item['mass_parts']=[(row['id'],row['name'],row.get('est_kg'),list(row.get('parts',[]))) for row in parts]
    return dict(data,items=items,mass_review=review,mass_enriched=True,warnings=warnings)


def enrich(data,doc):
    """Read the selected run & its coatings. Never modify a source element."""
    if data.get('mass_enriched') or not any('воздуховод' in i.get('kind','').lower() or
            'труб' in i.get('kind','').lower() for i in data['items']):
        return data
    try:
        from .span_window import _collect
        rows,note=_collect(doc,data['items'])
        return _enrich_rows(data,rows,note)
    except Exception:
        return dict(data,mass_review=True,warnings=list(data.get('warnings',[]))+
                    ['Не удалось проверить массу участка. Уточните изоляцию и стыки вручную.'])
