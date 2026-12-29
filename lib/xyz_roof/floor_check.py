# -*- coding: utf-8 -*-
"""Preliminary vertical loads. SI conversion 1 kgf = 9.80665 N."""
from __future__ import unicode_literals
from . import assembly, profile_stock, span_catalog, beam_loads

SURFACES=('Основание не указано','Мягкая кровля','Твёрдое основание')
FEET={
    '09386008':(.934,'335×180','opora-tss-335x180-v4142'),
    '09386002':(2.,'335×335','opora-plastikovaya'),
    '09386004':(5.13,'480×480','opora-povorotnaya-480')}
KGF=.00980665
ATR='https://termoclip.ru/upload/doc/pres/ATR_MS_v2_Konfigurator_25-03-2020.pdf'


def fmt(v):
    if v is None:return '—'
    return ('%.1f'%v).rstrip('0').rstrip('.').replace('.',',')


def mass(v):
    return fmt(v)+' кг' if v is not None else 'нет данных'


def reactions(points,loads,allow_lift=False):
    """Rigid plane on equal independent vertical springs, each in compression.
    Centre the support coordinates to decouple translation. Solve the 2x2
    moment system including the product of inertia for irregular layouts.
    A negative reaction invalidates the assumed full contact, never clip it.
    """
    n=len(points)
    if n<3:raise ValueError('Меньше трёх опор. Уточните расстановку.')
    cx=sum(x for x,y in points)/float(n)
    cy=sum(y for x,y in points)/float(n)
    xy=[(x-cx,y-cy) for x,y in points]
    xx=sum(x*x for x,y in xy)
    yy=sum(y*y for x,y in xy)
    cross=sum(x*y for x,y in xy)
    det=xx*yy-cross*cross
    if det<=max(1.e-9,1.e-10*xx*yy):
        raise ValueError('Опоры лежат на одной линии. Проверьте расстановку.')
    mx=sum((x-cx)*kg for x,y,kg in loads)
    my=sum((y-cy)*kg for x,y,kg in loads)
    kx=(mx*yy-my*cross)/det
    ky=(my*xx-mx*cross)/det
    mean=sum(kg for x,y,kg in loads)/float(n)
    values=[mean+kx*x+ky*y for x,y in xy]
    if allow_lift:return values
    if min(values)<-1.e-7:
        raise ValueError('Опора может оторваться. Сместите раму под центр нагрузки.')
    return [max(0.,v) for v in values]


def _payload(items,dx,dy,turn):
    load=[]
    rows=[]
    for p in items:
        b=p['bounds']
        x,y=(b[0]+b[3])*.5,(b[1]+b[4])*.5
        a,c=b[3]-b[0],b[4]-b[1]
        if turn:
            x,y=y,-x
            a,c=c,a
        x,y=x-dx,y-dy
        kg=p.get('mass_kg')
        if kg and kg>0:load.append((x,y,kg))
        rows.append((p['name'],fmt(kg),fmt(x),fmt(y),' × '.join(fmt(v) for v in (a,c,b[5]-b[2]))))
    return load,rows


def _dead(parts):
    # A sketch may lack hardware, and part drawings do not imply a known mass.
    items=[]
    for p in parts:
        if p['role']=='base' and p['key'] in FEET:
            m=FEET[p['key']][0]
        elif p['role'] in profile_stock.LABEL:
            row=span_catalog.PRODUCTS.get(profile_stock.article(p,None))
            if row is None:continue
            m=profile_stock.cut(p)*row['kg_m']/1000.
        else:continue
        items.append((p['x'],p['y'],m))
    return items


def _manual(raw,name):
    if raw is None or not ('%s'%raw).strip():return None
    return beam_loads.number(raw,name)


def evaluate(payload,selection,surface,manual=None,weight=None,confirmed=None,card=None):
    """All masses in kg. Coordinates relative to the frame centre in mm."""
    l,b,h=payload['dimensions_mm']
    dx,dy,dz=payload['shift_mm']
    manual=_manual(manual,'Расчётная нагрузка')
    weight=_manual(weight,'Масса рамы')
    confirmed=_manual(confirmed,'Допустимая масса')
    if surface not in (0,1,2):raise ValueError('Проверьте основание.')
    loads,equip=_payload(selection['items'],dx,dy,payload['turn_deg'])
    known=sum(v for x,y,v in loads)
    warning=selection.get('warnings',[])
    complete=(bool(loads) and len(loads)==len(equip) and
              not any(t.startswith(('Пропущен','Не прочитан')) or
                      'расходятся' in t or 'Часть геометрии' in t for t in warning))
    pieces=payload['drawing']
    bases=[p for p in pieces if p['role']=='base']
    points=[(p['x'],p['y']) for p in bases]
    limits=[assembly.BASES[p['key']][3+surface]/KGF if surface else None for p in bases]
    frame=_dead(pieces)
    bare=sum(v for x,y,v in frame)
    self_kg=weight or bare
    if weight:
        if bare:frame=[(x,y,v*weight/bare) for x,y,v in frame]
        else:frame=[(0.,0.,weight)]
    q=max(known,manual or 0.) if complete else manual if manual and manual>=known else None
    rating=None
    changed=bool(payload['modified'] or profile_stock.differs(card,l,b) or
                 card and (card.get('blocked') or len(bases)!=card['supports'] or
                 not card['height_min']<=h<=card['height_max']))
    if card and not changed:rating=card['load_kg']
    cap=confirmed or rating
    # A supplied limit is valid only for this exact review snapshot.
    source=('По данным пользователя' if confirmed else
            'По исходной карте' if rating else 'Нужно подтверждение')
    notes=[]
    if not complete:notes.append('Для расчёта по опорам уточните массы и состав выделения. Общего веса для распределения по опорам недостаточно.')
    if manual and manual<known:notes.append('Введено меньше известной массы. Для сравнения взята большая нагрузка.')
    if not surface:notes.append('Выберите основание в окне рамы, чтобы сравнить нагрузку на каждую опору с ориентиром.')
    if changed:notes.append('Размеры или состав изменены. Предел исходной карты неприменим.')
    if not weight:notes.append('Масса рамы оценена по отрезкам TSC и опорам TSS. Крепёж не учтён. Для полной оценки введите массу в сборе.')
    elif weight<bare-.1:notes.append('Введённая масса ниже оценки профилей и опор. Перепроверьте её.')
    if dz or any(abs(t['bounds'][2]-dz)>.5 for t in selection['items']):
        notes.append('Отметки низа отличаются от верха рамы. Проверьте точки опирания и передачу нагрузки.')
    if len(set(p['key'] for p in bases))>1:notes.append('Опоры разные. Расчёт с одинаковой жёсткостью требует отдельной проверки.')
    if surface==1 and any(p['key']=='09386004' for p in bases):
        notes.append('Для 480×480 принят ориентир 4 кН из альбома. На сайте указано до 500 кг. Уточните применимое значение для кровли.')
    review=bool(selection.get('mass_review'))
    parts=[(t['name'],name,fmt(kg),' · '.join(details)) for t in selection['items']
           for _,name,kg,details in t.get('mass_parts',[])]
    if review:notes.append('Часть масс трассы, стыков и слоёв требует проверки. Усилия относятся только к учтённым данным.')
    study=None
    db=payload.get('series')=='db'
    if (db and not changed and complete and not review and len(loads)==1
            and not dz and (not weight or weight>=bare-.1)
            and selection['items'][0].get('equipment') and not selection.get('mass_review')):
        from .floor_members import analyze
        body=selection['items'][0]['bounds']
        size=[body[3]-body[0],body[4]-body[1]]
        if payload['turn_deg']:size.reverse()
        if abs(body[2])<.5:
            study=analyze(pieces,q,loads[0][0],loads[0][1],size[0],size[1],self_kg,
                          self_kg/bare if bare else 1.)
    if db and not study:
        notes.append('Для проверки профилей db нужен один блок на двух штатных траверсах под корпусом. Уточните точки контакта и центр тяжести.')
    values=None
    error=None
    if len(points)<3:error='Недостаточно опор. Проверьте состав рамы.'
    elif study:values=study['values']
    elif complete:
        try:values=reactions(points,frame+[(x,y,v*q/known) for x,y,v in loads])
        except ValueError as exc:error=exc.args[0]
    peak=None
    over=[]
    rows=[]
    for j,p in enumerate(bases):
        value=values[j] if values else None
        bound=limits[j]
        name='Оп. %d'%p['display_number']
        if value is not None and bound and value>bound+1.e-7:
            over.append((name,value-bound))
        rows.append(dict(name=name,key=p['key'],x=p['x'],y=p['y'],value=value,bound=bound,
                         size=FEET[p['key']][1]))
    foot_kg=None
    stop=None
    if values:
        peak=max(rows,key=lambda a:a['value'])
        # Increase external mass at fixed centres. Dead load never scales.
        if surface and not review and not (weight and weight<bare-.1):
            if study:
                dead=study['empty']
                per_kg=[(v-d)/q for v,d in zip(values,dead)]
            else:
                dead=reactions(points,frame,True)
                per_kg=reactions(points,[(x,y,v/known) for x,y,v in loads],True)
            if all(-1.e-7<=d<=cap_i for d,cap_i in zip(dead,limits)):
                for j,(d,k,f) in enumerate(zip(dead,per_kg,limits)):
                    if abs(k)<1.e-9:continue
                    target=(f-d)/k if k>0. else -max(0.,d)/k
                    if foot_kg is None or target<foot_kg:
                        foot_kg=target
                        stop=rows[j]['name']+(' · давление' if k>0. else ' · отрыв')

    if error:notes.insert(0,error)
    partial_limit=min([v for v in (foot_kg,study['limit'] if study else None,cap) if v is not None] or [None])
    if cap and partial_limit<cap:
        notes.append('Предел проверенной части ниже указанной нагрузки на раму. Уточните расхождение у производителя.')
    fail=bool(error or over or cap and max(known,q or 0.)>cap or study and study['peak']['ratio']>1.)
    if error:status=error
    elif over:
        nm,diff=max(over,key=lambda r:r[1])
        status='%s выше ориентира на %s кгс. Пересмотрите опору или положение рамы.'%(nm,fmt(diff))
    elif cap and max(known,q or 0.)>cap:
        status='Нагрузка выше предела на %s кг.'%fmt(max(known,q or 0.)-cap)
    elif study and study['peak']['ratio']>1.:
        status='Не проходит по профилям. %s · %s. Выберите более жёсткий профиль или уменьшите пролёт.'%(study['name'],study['reason'])
    elif cap and partial_limit<cap:status='Предел по отдельным деталям ниже, чем по раме. Уточните расхождение.'
    elif not complete:status='Нужно уточнить распределение веса.'
    elif review:status='Уточните массу участка, изоляцию и стыки.'
    elif study and not cap:status='По профилям проходит. Запросите проверку стоек, крепежа и основания.'
    elif not cap:status='Предел всей рамы неизвестен. Запросите проверку балок и соединений.'
    elif manual and manual<known:status='Нагрузка ниже массы выделения. Уточните ввод.'
    elif weight and weight<bare-.1:status='Проверьте массу рамы с крепежом.'
    elif not surface:status='По массе проходит. Уточните основание под опорами.'
    elif not weight:status='По массе проходит. Уточните вес крепежа для проверки опор.'
    else:status='По введённым нагрузкам и ориентирам опор превышений нет.'
    if peak:
        lead=[r['name'].split()[-1] for r in rows if abs(r['value']-peak['value'])<.001]
        place='На каждую опору' if len(lead)==len(rows) else 'Больше всего на опорах '+', '.join(lead) if len(lead)>1 else 'Больше всего на опоре '+lead[0]
        hint='%s — около %s кгс.'%(place,fmt(peak['value']))
    else:hint='Нагрузка по опорам пока неизвестна.'
    return dict(rows=rows,peak=peak,hint=hint,status=status,limit=cap,source=source,fail=fail,
                study=study,partial_limit=partial_limit,items=equip,known=known,complete=complete,manual=manual,q=q,weight=weight,frame=self_kg,
                review=review,parts=parts,foot_kg=foot_kg,stop=stop,
                surface=surface,notes=notes,changed=changed,confirmed=confirmed,over=over)


def _stock(bill):
    # Count stock lengths, not individual cuts. Use the same kerf as span orders.
    qty={}
    cuts={}
    urls=[]
    for row in bill:
        code=row['sku']
        if code in FEET:
            qty[code]=qty.get(code,0)+row['qty']
        elif code in span_catalog.PRODUCTS and span_catalog.PRODUCTS[code]['mm'] and row['length_mm']:
            cuts.setdefault(code,[]).extend([profile_stock.ceil5(row['length_mm'])]*row['qty'])
    order=[]
    for code in sorted(qty):
        _,size,path=FEET[code]
        urls.append(span_catalog.ROOT+'opory/'+path+'/')
        order.append((code,'Опора TSS '+size,qty[code],'шт.'))
    for code in sorted(cuts):
        bar=span_catalog.PRODUCTS[code]
        rest=[]
        for cut in sorted(cuts[code],reverse=True):
            if cut>bar['mm']:raise ValueError('Отрезок длиннее заготовки '+code)
            k=next((i for i,n in enumerate(rest) if n>=cut),None)
            if k is None:
                k=len(rest)
                rest.append(bar['mm'])
            rest[k]-=cut+span_catalog.KERF
        order.append((code,bar['name'],len(rest),'шт.'))
        urls.append(bar['url'])
    return order,urls


def report(payload,result,mark):
    a=result
    q=a['q']
    study=a.get('study')
    profile=[]
    if study:
        profile=[('Проверка TSC 41×41×2 по прогибу и напряжению',
                  ['Деталь','Пролёт, мм','Прогиб, мм','Предел, мм','Напряжение, МПа','Предел, МПа'],
                  [(p['label'],fmt(p['span']),assembly.mm(p['sag']),assembly.mm(p['limit']),assembly.mm(p['stress']),'160') for p in study['checks']])]
    bases=[(p['name'],p['key'],fmt(p['x']),fmt(p['y']),fmt(p['value']),fmt(p['bound'])) for p in a['rows']]
    equip=a['items']
    bill=[(p['pos'],p['name'],p['sku'] or 'уточнить',p['qty'],fmt(p['length_mm']),p['refs'],p['note']) for p in payload['rows']]
    order,urls=_stock(payload['rows'])
    notes=a['notes']+[
        'Начало координат в центре рамы. X вдоль длины, Y вдоль ширины. Размеры и координаты в мм.',
        'Положение рамы относительно выделения по X, Y, Z в мм — %s. Поворот %s°.'%(' / '.join(fmt(t) for t in payload['shift_mm']),fmt(payload['turn_deg'])),
        ('Для db приняты две шарнирно опёртые траверсы и две продольные балки. Вес блока распределён по траверсам по моментам, приложен по центру тяжести. Собственный вес профилей распределён по длине. Свесы учтены в весе. Для ориентира приняты 160 МПа, L/200 и E = 200 ГПа.' if study else
         'Эскизная вертикальная статика. Рама принята жёсткой, опоры одинаково податливы. Учитываются смещения и моменты.'),
        'Центры тяжести по габаритам требуют проверки. Величины в кгс относятся к усилиям на каждую опору.',
        'Масса комплекта распределена по профилям и опорам. Нагрузка участка изменяется пропорционально его массам. Расчётная нагрузка вводится без веса рамы.',
        'Ориентиры для подошв взяты из альбома Termoclip, с. 9. Несущую способность основания, узлов, балок, устойчивость и внешние воздействия проверяют отдельно.',
        'В таблице поставки только опоры и заготовки профилей. Для раскроя длины округлены вверх до 5 мм с пропилом %d мм. Крепления и метизы уточнить по ведомости.'%span_catalog.KERF
    ]+payload['notes']
    if study:
        notes.append('Предел только по балкам и траверсам — около %s кг. Ограничивает %s (%s). Стойки и соединения нужно проверить отдельно.'%(fmt(study['limit']),study['name'],study['reason']))
    if a['foot_kg'] is not None:
        notes.append('Ориентир только по опорам при этой раскладке — около %s кг полезной нагрузки (%s). Узлы или балки могут ограничить раму раньше.'%(fmt(a['foot_kg']),a['stop']))
    return dict(title='Напольная рама · '+payload['card'],mark=mark,status=a['status'],
        summary=[('Размеры, мм',' × '.join(fmt(t) for t in payload['dimensions_mm'])),
                 ('Основание',SURFACES[a['surface']]),('Опор',len(bases)),
                 ('Оборудование и трасса',mass(a['known']) if a['complete'] else 'Известно '+mass(a['known'])),
                 ('Для сравнения',mass(q)),('Предел по нагрузке',mass(a['limit'])+' · '+a['source']),
                 ('Рама',mass(a['frame'])+(' · введено' if a['weight'] else ' · без крепежа')),
                 ('Всего на основание',fmt(q+a['frame'])+' кгс' if q is not None else 'уточнить'),
                 ('Наибольшее усилие',a['hint'])],
        notes=notes,questions=['Какую полезную нагрузку выдержит рама при таком расположении оборудования и какая деталь ограничивает вес?',
            'Подтвердите усилия по каждой опоре и требования к основанию с учётом массы рамы в сборе.',
            'Проверьте узлы и раскрой. Добавьте недостающие артикулы крепежа и укажите окончательные количества, цену и срок поставки.'],
        tables=[('Что стоит на раме',['Наименование','Масса, кг','X','Y','Габарит, мм'],equip)]+([('Участок и слои',['Элемент','Состав','кг','Расчёт'],a['parts'])] if a['parts'] else [])+profile+[
                ('Нагрузка на основание · оценка',['Опора','Артикул','X','Y','Вниз, кгс','Ориентир, кгс'],bases),
                ('Состав эскиза · требуется проверка',['Поз.','Деталь','Артикул','Шт.','Длина, мм','Узел','Примечание'],bill)],
        order=order,sources=[ATR+'#page=9',span_catalog.PDF+'#page=28']+urls)
