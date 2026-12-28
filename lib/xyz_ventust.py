# -*- coding: utf-8 -*-
"""XYZ. Однопоточные установки и ПВУ. X — ширина, Y — длина, Z — высота.
Размеры корпуса без наружных узлов. Секции перечисляются от входа к выходу.
"""
import os
import math
import hashlib

MM = 1.0 / 304.8

# ------------------------------------------------------------------ перечисления
INSTALL_TYPES = [u'Приточная',u'Вытяжная']
TYPE_CODE = {u'Приточная':u'П',u'Вытяжная':u'В'}
BODY_TYPES = [u'Напольная',u'Подвесная']
FRAME_KINDS = (u'Рама из швеллеров',u'Ножки по секциям')
CONN_SIDES = [u'Слева',u'Справа',u'Сверху',u'Сбоку слева',u'Сбоку справа']
SERVICE_SIDES=(u'Правая',u'Левая')
ENDS = [u'Патрубок',u'Гибкая вставка',u'Клапан с приводом',u'Клапан + вставка',u'Вставка + клапан']
SECTIONS = [u'Фильтр',u'Вентилятор',u'Нагрев',u'Охлаждение',u'Шумоглушитель',u'Увлажнитель',u'Свободная секция']
# тип секции → тип в семействе знаков db_ЭУ_Секция ПВУ (по именам типов в модели db_2)
SIGN_TYPES = {
    u'Фильтр': u'Фильтр',
    u'Вентилятор': u'Вентилятор',
    u'Нагрев': u'Нагреватель',
    u'Охлаждение': u'Охладитель',
    u'Шумоглушитель': u'Шумоглушитель',
    u'Увлажнитель': u'Увлажнитель',
}

TEMPLATES = [
    (INSTALL_TYPES[0],[(u'Фильтр',450.),(u'Нагрев',400.),(u'Охлаждение',480.),(u'Вентилятор',700.),(u'Шумоглушитель',650.)]),
    (INSTALL_TYPES[1],[(u'Фильтр',350.),(u'Вентилятор',650.),(u'Шумоглушитель',550.)])
]

OUT_DIR_NAME=u'db_ПВУ'
DB=None
XYZ_LINKS=u'https://t.me/xyz_for_revit | https://github.com/Budzhak/XYZ'


def fmt(x):
    return (u'%.4f' % float(x)).rstrip('0').rstrip('.')


def num(txt, default=0.0):
    try:
        val=float((txt or u'0').replace(u',', u'.').strip())
        return default if math.isnan(val) or math.isinf(val) else val
    except Exception:
        return default


# ------------------------------------------------------------------ конфигурация
def template_sections(index):
    return [dict(type=name,qty=1,len=length) for name,length in TEMPLATES[index][1]]


def side_of(c,key):
    if 'side' in c[key]:return c[key]['side']
    if key=='outlet' or c['side'] not in CONN_SIDES[:2]:return c['side']
    return CONN_SIDES[1-CONN_SIDES.index(c['side'])]


def direction(cfg):
    if '_axis' in cfg:return cfg['_axis']
    c=cfg['conn']
    end=side_of(c,'outlet')
    if end not in CONN_SIDES[:2]:
        if side_of(c,'inlet') not in CONN_SIDES[:2]:return c.get('roof_direction',1)
        return -1 if side_of(c,'inlet')==CONN_SIDES[1] else 1
    return -1 if end==CONN_SIDES[0] else 1


def roof(cfg):
    return any(side_of(cfg['conn'],k)==CONN_SIDES[2] for k in ('inlet','outlet'))


AIR_KEYS=('inlet','outlet')

def service_sign(q):
    # Правая грань по ходу притока (+Y) обращена к наблюдателю (+X).
    return q.get('service_sign',direction(q))

def lateral(side):
    return side in CONN_SIDES[3:]

def end_side(axis,k):
    return CONN_SIDES[int((axis>0)==(k=='outlet'))]

def orient(q,axis,service):
    c=q['conn']
    ends=[k for k in AIR_KEYS if side_of(c,k) in CONN_SIDES[:2]]
    for k in ends:c[k]['side']=end_side(axis,k)
    c['side']=c['outlet']['side']
    c['roof_direction']=axis
    q['service_sign']=service

def air_label(p):
    return u'Ø'+fmt(p['w']) if p.get('round') else fmt(p['w'])+u' × '+fmt(p['h'])

def air_links(rows):
    # При нескольких флажках источник всегда первый по порядку в группе.
    ids=[(i,k) for i in range(len(rows)) for k in AIR_KEYS]
    links=dict((k,k) for k in ids)
    pairs=[((i,'inlet'),(i,'outlet')) for i,q in enumerate(rows) if q['conn'].get('same')]
    if len(rows)==2:
        pairs.extend(((0,k),(1,k)) for k in AIR_KEYS if rows[0]['conn'].get('match_'+k))
    for a,b in pairs:
        group=(links[a],links[b])
        first=min(group)
        for k in ids:
            if links[k] in group:links[k]=first
    return links

def sync_sizes(rows):
    if len(rows)==2 and rows[0].get('same_body'):
        for k in ('W','H'):rows[1][k]=rows[0][k]
    links=air_links(rows)
    for (i,key),(j,ref) in links.items():
        p=rows[i]['conn'][key]
        source=rows[j]['conn'][ref]
        p['round']=bool(source.get('round'))
        p['w']=source['w']
        p['h']=source['w'] if p['round'] else source['h']
    return links

def roof_margin(q,p):
    return max(q.get('case_profile',0.),q['wall'])+(22. if p['kind'] else q['wall']+2.)

def sync_roof(q):
    """Свободные камеры для верхних и боковых врезок. Ручные секции сохраняются."""
    secs=q['sections']
    main=[s for s in secs if not s.get('auto_end')]
    old=dict((s['auto_end'],s) for s in secs if s.get('auto_end'))
    before=[(s.get('auto_end'),s.get('face'),s['len']) for s in secs]
    for k in AIR_KEYS:
        face=side_of(q['conn'],k)
        if face in CONN_SIDES[:2]:continue
        p=q['conn'][k]
        m=roof_margin(q,p)
        along='du' if lateral(face) else 'dv'
        gap=max(m,p.get(along,0.)) if p.get('manual') else m
        length=p['w' if lateral(face) else 'h']+m+gap+q['overlap']
        sec=old.get(k,dict(type=SECTIONS[-1],qty=1,auto_end=k))
        sec['face']=face
        sec['len']=max(length,p.get('chamber',0.))
        main.insert(0 if k=='inlet' else len(main),sec)
    secs[:]=main
    if before!=[(s.get('auto_end'),s.get('face'),s['len']) for s in main]:
        q['D_manual']=False
        q['D']=calc_length(main,q['overlap'])
        return True
    return False

def section_dims(q,k):
    face=side_of(q['conn'],k)
    if face in CONN_SIDES[:2]:return q['W'],q['H']
    spans=section_spans(q)
    if not spans:return q['W'],0.
    _,lo,hi=spans[0 if k=='inlet' else -1]
    return (hi-lo,q['H']) if lateral(face) else (q['W'],hi-lo)

def air_gaps(q,k):
    p=q['conn'][k]
    w,h=section_dims(q,k)
    return ((w-p['w'])/2.,(h-p['h'])/2.)

def air_offsets(q,k):
    p=q['conn'][k]
    if not p.get('manual'):return 0.,0.
    a,b=air_gaps(q,k)
    if lateral(side_of(q['conn'],k)):
        return ((p.get('du',a)-a)*(-1 if p.get('back') else 1),
                (p.get('dv',b)-b)*(-1 if p.get('reverse') else 1))
    # От переднего (+X) или заднего края. Вторая ось идёт снизу вверх либо слева направо.
    return ((a-p.get('du',a))*(-1 if p.get('back') else 1),
            (p.get('dv',b)-b)*(-1 if p.get('reverse') else 1))


def default_cfg(index=0):
    secs=template_sections(index)
    cfg=dict(inst=INSTALL_TYPES[index],body=BODY_TYPES[0],maker=u'XYZ',
                model=u'DEMO',name=u'',current=0.,power=0.,mass=0.,
                W=900.,H=650.,D=calc_length(secs),D_manual=False,
                wall=1.,case_profile=30.,frame_inset=15.,frame_h=65.,frame_profile=15.,frame_auto=True,frame_D=0.,frame_W=0.,overlap=0.,
                sections=secs,conn=dict(side=CONN_SIDES[1],
                    inlet=dict(w=650.,h=400.,kind=3),outlet=dict(w=500.,h=300.,kind=1)))

    if index==1:
        cfg.update(W=700., H=500., body=BODY_TYPES[1],
                   conn=dict(side=CONN_SIDES[0],inlet=dict(w=500.,h=350.,kind=0),
                             outlet=dict(w=450.,h=300.,kind=2)))
    return cfg


def calc_length(sections, overlap=0.0):
    """Длина корпуса: сумма длин секций минус напуск (перекрытие) на стыках."""
    tot = sections_sum(sections)
    n = len(sections)
    if n > 1 and overlap:
        tot -= float(overlap) * (n - 1)
    return max(0.0, tot)


def length_formula(cfg):
    """Текст «Длина корпуса … = 600 + 600 + … − перекрытие 300 (напуск секций)»."""
    secs = cfg['sections']
    n = len(secs)
    ov = float(cfg.get('overlap') or 0.0)
    txt = u' + '.join([fmt(s['len']) for s in secs]) if secs else u'—'
    if n > 1 and ov:
        txt += u' − перекрытие %s (напуск секций)' % fmt(ov * (n - 1))
    return txt


def sections_sum(sections):
    """Сумма длин секций, мм."""
    tot = 0.0
    for s in sections:
        tot += float(s.get('len') or 0.0)
    return tot


def section_spans(cfg):
    """Стык по середине напуска. Эффективные участки рамы не накладываются."""
    y = -cfg['D']/2.0
    spans = []
    secs = cfg['sections']
    for i, sec in enumerate(secs):
        end = y + sec['len'] - cfg['overlap'] * ((i > 0) + (i+1 < len(secs))) / 2.0
        spans.append((sec,y,end))
        y = end
    if direction(cfg)<0:
        spans=[(sec,-b,-a) for sec,a,b in spans]
    return spans


def auto_name(cfg):
    return u'%s установка %s' % (cfg['inst'], cfg['model'])


def family_name(cfg):
    """Имя семейства: db_ВентУстановка_<тип>_<производитель>_<модель>_<тип>."""
    if "tracks" in cfg:return u"db_ПВУ_%s_%s"%(cfg["maker"],cfg["model"])
    code = TYPE_CODE.get(cfg['inst'], u'ПВУ')
    return u'db_ВентУстановка_%s_%s_%s_%s' % (code, cfg['maker'], cfg['model'], code)


def type_name(cfg):
    """Имя типа семейства: <Д>x<Ш>x<В>."""
    return u'%sx%sx%s' % (fmt(cfg['D']), fmt(cfg['W']), fmt(cfg['H']))



def config_hash(cfg):
    import json
    data = dict(cfg)
    data.pop('D_manual', None)
    # Отсутствие новых настроек и их исходные значения эквивалентны.
    def normalized(q):
        q=dict(q)
        if not q.get('frame_kind'):q.pop('frame_kind',None)
        if not q.get('plate_straight'):q.pop('plate_straight',None)
        return q
    data=normalized(data)
    if 'tracks' in data:data['tracks']=[normalized(q) for q in data['tracks']]
    if any(q.get('case_profile') for q in cfg.get('tracks',[cfg])):data['end_panels']=1
    if any(s.get('hx')==u'Роторный' for q in cfg.get('tracks',[]) for s in q['sections']):
        data['rotor_symbol']=2
    if any(s['type'] in (u'Фильтр',u'Шумоглушитель') for q in cfg.get('tracks',[cfg]) for s in q['sections']):
        data['full_marks']=2 if any(s['type']==u'Шумоглушитель' for q in cfg.get('tracks',[cfg]) for s in q['sections']) else 1
    data['name'] = cfg.get('name') or auto_name(cfg)
    return hashlib.sha256(('pipes1:'+XYZ_LINKS+json.dumps(data, sort_keys=True)).encode('utf-8')).hexdigest()[:20]


# Патрубки. Размеры в мм, вдоль секции от её левой границы (-Y), вверх от низа.
PIPE_TYPES={u'Нагрев':(u'Вход',u'Выход'),u'Охлаждение':(u'Вход',u'Выход',u'Дренаж'),
            u'Увлажнитель':(u'Вход',u'Дренаж')}
PIPE_MODES=(u'Симметрично',u'Вручную',u'Без патрубков')
PIPE_SIDES=(u'Спереди',u'Сзади')

def pipe_layout(cfg,index,span=None):
    sec,lo,hi=span if span else section_spans(cfg)[index]
    names=PIPE_TYPES.get(sec['type'],())
    if sec['type']==u'Охлаждение' and sec.get('no_drain'):names=names[:2]
    h=cfg['H']
    settings=sec.get('pipes',{})
    out=[]
    for role in names:
        opt=settings.get(role,{})
        drain=role==u'Дренаж'
        humid=sec['type']==u'Увлажнитель'
        diam=opt.get('diam',32. if drain else 20. if humid else 25.)
        length=opt.get('length',100.)
        side=opt.get('side',int(service_sign(cfg)<0))
        def radius(key,default):
            return settings.get(key,{}).get('diam',default)/2.
        if humid:
            margin=max(min(h*.24,max(38.,h*.08)),radius(u'Дренаж',32.)+2.,radius(u'Вход',20.)+2.)
            z=margin if drain else h-margin
        else:
            biggest=max(radius(u'Вход',25.),radius(u'Выход',25.))
            margin=max(h*.15,biggest+2.)
            if u'Дренаж' in names:
                rd=radius(u'Дренаж',32.)
                low=max(rd+2.,h*.06)
                margin=max(margin,low+rd+biggest+4.)
            if drain:
                z=low
            else:
                upper_role=u'Вход' if sec.get('supply_top',False) else u'Выход'
                z=h-margin if role==upper_role else margin
        y=(hi-lo)*.5
        if sec.get('pipe_mode',0)==1:
            y,z=opt.get('y',y),opt.get('z',z)
            if opt.get('right'):y=hi-lo-y
            if opt.get('upper'):z=h-z
        out.append(dict(role=role,diam=diam,length=length,side=side,y=y,z=z))
    return out

def pipe_errors(cfg):
    for i,span in enumerate(section_spans(cfg)):
        sec,lo,hi=span
        if sec.get('pipe_mode',0)==2:continue
        items=pipe_layout(cfg,i,span)
        for k,p in enumerate(items):
            head=u'%02d · %s · %s — '%(i+1,sec['type'],p['role'])
            r=p['diam']/2.
            if r<1. or p['length']<1. or p['side'] not in (0,1):
                yield head+u'проверьте диаметр (от 2 мм), длину (от 1 мм) и сторону.'
            elif min(p['y'],hi-lo-p['y'],p['z'],cfg['H']-p['z'])<r+1.:
                yield head+u'патрубок выходит за границу секции.'
            for q in items[:k]:
                if p['side']==q['side'] and math.hypot(p['y']-q['y'],p['z']-q['z'])<r+q['diam']/2.+1.:
                    yield head+u'пересечение с патрубком «%s».'%q['role']

def pipe_parts(cfg):
    for i,span in enumerate(section_spans(cfg)):
        sec,lo,hi=span
        if sec.get('pipe_mode',0)==2:continue
        for p in pipe_layout(cfg,i,span):
            sign=1 if p['side']==0 else -1
            base=(sign*cfg['W']/2.,lo+p['y'],p['z']-cfg['H']/2.)
            flow,idx=section_source(cfg,i,INSTALL_TYPES.index(cfg['inst']))
            name=u'%s · %02d · %s · %s'%(INSTALL_TYPES[flow],idx+1,sec['type'],p['role'])
            system='Sanitary' if p['role']==u'Дренаж' else 'DomesticColdWater' if sec['type']==u'Увлажнитель' else 'SupplyHydronic' if p['role']==u'Вход' else 'ReturnHydronic'
            if sec['type']==u'Охлаждение' and sec.get('dx'):
                prefix=u'F85' if cfg.get('breezart6000') else u'Охладитель'
                if system!='Sanitary':
                    system='Global'
                    name=prefix+u' · '+(u'Жидкость · Вход' if p['role']==u'Вход' else u'Газ · Выход')+u' Ø'+fmt(p['diam'])
                else:name=prefix+u' · Дренаж Ø'+fmt(p['diam'])+u' · уточнить'
            yield dict(role='pipe',c=base,n=(sign,0,0),d=p['length'],diam=p['diam'],section=i,
                       pipe_role=p['role'],name=name,system=system,inlet=p['role']==u'Вход')

def checks(cfg,physical=False):
    errs, warns = [], []
    w,h,l = cfg['W'],cfg['H'],cfg['D']
    t = cfg['wall']
    cn = cfg['conn']
    if side_of(cn,'inlet')==side_of(cn,'outlet') in CONN_SIDES[:2]:
        errs.append(u'Вход и выход на одном торце пересекутся.')
    if cfg['inst'] not in INSTALL_TYPES or any(q['type'] not in SECTIONS+[HX,RC] for q in cfg['sections']):
        errs.append(u'Используйте однопоточную установку. Узлы задаются в присоединениях.')
    rim=cfg.get('case_profile',0.)
    if rim<0 or (0<rim<1):
        errs.append(u'Ширина профиля каркаса — от 1 мм или 0 без каркаса.')
    elif rim and cfg['sections']:
        limit=(min([w,h]+[hi-lo for sec,lo,hi in section_spans(cfg)])-10.)/2.
        if rim>limit and limit>=0:
            errs.append(u'Уменьшите профиль каркаса до %s мм или задайте 0.'%fmt(limit))
    if not any(not s.get('auto_end') for s in cfg['sections']):
        errs.append(u'Добавьте секцию.')
    if t < 0.8 or min(w,h,l) <= 2*t+10 or h<60:
        errs.append(u'Проверьте габариты и стенку (минимум 0,8 мм).')
    if cfg['overlap'] < 0 or any(s['len']-cfg['overlap']<20 or s['qty']<1 for s in cfg['sections']):
        errs.append(u'Число элементов должно быть положительным. Длина секции за вычетом напуска — от 20 мм.')
    if abs(l-calc_length(cfg['sections'],cfg['overlap']))>0.001:
        errs.append(u'По секциям требуется %s мм. Нажмите «По секциям».' % fmt(calc_length(cfg['sections'],cfg['overlap'])))
    if cfg['body']==BODY_TYPES[0] and cfg.get('frame_kind')==1:
        spans=section_spans(cfg)
        limit=(min([w]+[hi-lo for sec,lo,hi in spans])-1.)/2.
        if cfg['frame_h']<30.:
            errs.append(u'Высота ножки должна быть не менее 30 мм.')
        if limit<30.:
            errs.append(u'Для четырёх ножек нужны ширина корпуса и длина каждой секции от 61 мм.')
        elif not 30.<=cfg.get('frame_profile',0.)<=limit:
            errs.append(u'Ширина полки ножки — от 30 до %s мм. Уточните ширину корпуса и длину самой короткой секции.'%fmt(limit))
    elif cfg['body']==BODY_TYPES[0]:
        length,width,height,rail=frame_dims(cfg)
        if cfg.get('frame_auto',True) and cfg['frame_inset']<0:
            errs.append(u'Отступ рамы не может быть отрицательным.')
        left,right,front,back=frame_offsets(cfg)
        if max(left,right)>=l or max(front,back)>=w:
            errs.append(u'Рама должна находиться под корпусом. Проверьте отступы.')
        if min(rail,height)<1 or min(length,width)<2*rail+1:
            errs.append(u'Длина и ширина рамы должны превышать две ширины профиля. Профиль и высота — от 1 мм.')
    for key,label in (('inlet',u'Вход'),('outlet',u'Выход')):
        p=cn[key]
        chamber=side_of(cn,key) not in CONN_SIDES[:2]
        if p['kind'] in (1,3,4) and p.get('flex_length',100.)<8.:
            errs.append(label+u' — для геометрии вставки с фланцами требуется длина от 8 мм.')
        if p['kind'] not in range(len(ENDS)) or min(p['w'],p['h'])<50:
            errs.append(label+u' — минимальный размер сечения 50 мм.')
            continue
        if chamber and (not cfg['sections'] or cfg['sections'][0 if key=='inlet' else -1].get('auto_end')!=port_source(cfg,key,0)[1]):
            errs.append(label+u' — нет свободной секции для врезки.')
            continue
        dx,dy=air_offsets(cfg,key)
        a,b=air_gaps(cfg,key)
        margin=roof_margin(cfg,p) if chamber else max(t+2.,22. if p['kind'] else t+3.)
        if lateral(side_of(cn,key)):
            # На боковой панели допустимо касание фланца с кромкой профиля.
            margin=max(rim+(20. if p['kind'] else t),22. if p['kind'] else t+3.)
        if min(a-abs(dx),b-abs(dy))<margin-.0001:
            errs.append(label+u' — до каждого края нужно не менее %s мм. Проверьте сечение и отступы.'%fmt(margin))
    if any(cfg[k]<0 for k in ('current','mass','power')):
        errs.append(u'Ток, мощность и масса не могут быть отрицательными.')
    if not cfg['model'] or not cfg['maker'] or any(ch in family_name(cfg) for ch in u'\\/:*?"<>|{}[];~\x60'):
        errs.append(u'Проверьте производителя и модель. Используйте допустимое имя файла.')
    if not physical and not any(sec['type']==u'Вентилятор' for sec in cfg['sections']):
        warns.append(u'Нет вентилятора.')
    errs.extend(pipe_errors(cfg))
    return errs,warns


def frame_offsets(c):
    # От исходного вида спереди: слева -Y, справа +Y, спереди +X, сзади -X.
    if c.get('frame_kind')==1:return 0.,0.,0.,0.
    if c.get('frame_auto',True):
        return 0.,0.,c['frame_inset'],c['frame_inset']
    if 'frame_edges' in c:return tuple(c['frame_edges'])
    a,b=(c['D']-c['frame_D'])/2.,(c['W']-c['frame_W'])/2.
    return a,a,b,b

def frame_dims(c):
    left,right,front,back=frame_offsets(c)
    length,width=c['D']-left-right,c['W']-front-back
    return length,width,c['frame_h'],c.get('frame_profile',15.)

def frame_report(cfg):
    if cfg['body']==BODY_TYPES[1]:return u'без рамы'
    if cfg.get('frame_kind')==1:
        return u'Ножки по секциям · %d шт. · высота %s мм'%(4*len(cfg['sections']),fmt(cfg['frame_h']))
    return u'Рама  %s × %s × %s мм'%tuple(fmt(k) for k in frame_dims(cfg)[:3])

def param_plan(cfg):
    """Список (имя, значение, вид) для заполнения.
    вид: 'text' — строка, 'num' — число, 'len' — длина (мм).
    Возвращает (pairs, warns)."""
    pairs, warns = [], []
    secs = list(cfg['sections'])
    inst = cfg['inst']
    model = cfg['model']

    def add(name, value, kind):
        pairs.append((name, value, kind))

    add(u'db_Сторона обслуживания',SERVICE_SIDES[int(service_sign(cfg)!=direction(cfg))],'text')
    add(u'db_Каркас_Ширина профиля',cfg.get('case_profile',0.),'len')
    if cfg['body']==BODY_TYPES[0]:
        if cfg.get('frame_kind')==1:
            add(u'db_Рама_Тип',FRAME_KINDS[1],'text')
            add(u'db_Рама_Количество ножек',float(4*len(secs)),'num')
        for label,value in zip((u'Длина',u'Ширина',u'Высота',u'Ширина профиля'),frame_dims(cfg)):
            add(u'db_Рама_'+label,value,'len')
        for label,value in zip((u'слева',u'справа',u'спереди',u'сзади'),frame_offsets(cfg)):
            add(u'db_Рама_Отступ '+label,value,'len')
    # --- фильтры: первый → db_Фильтр1_*, второй → db_Фильтр2_*
    filt = [s for s in secs if s['type'] == u'Фильтр']
    for i, s in enumerate(filt[:2]):
        n = i + 1
        add(u'db_Фильтр%d_Количество' % n, float(s['qty']), 'num')
        add(u'db_Фильтр%d_Тип' % n, s['type'], 'text')
    if len(filt) > 2:
        warns.append(u'Фильтров больше двух — db_Фильтр3_* в ФОП нет, лишние секции только геометрия.')

    # --- нагрев: первый → db_Воздухонагреватель1_*, второй → db_Воздухонагреватель2_*
    heat = [s for s in secs if s['type'] == u'Нагрев']
    for i, s in enumerate(heat[:2]):
        n = i + 1
        add(u'db_Воздухонагреватель%d_Количество' % n, float(s['qty']), 'num')
        add(u'db_Воздухонагреватель%d_Тип' % n, s['type'], 'text')

    if len(heat)>2:
        warns.append(u'В ФОП предусмотрены только два нагревателя.')
    if any(s['type']==u'Вентилятор' for s in secs) and cfg['current']:
        add(u'db_Вентилятор_Электродвигатель_Тип',fmt(cfg['current']).replace('.',',')+u' А','text')
    if cfg['power']:
        add(u'ADSK_Номинальная мощность',cfg['power'],'kw')
    row=u' → '.join(u'%s × %d (%s мм)'%(section_label(q),q['qty'],fmt(q['len'])) for q in secs)
    add(u'db_Состав секций',row,'text')
    for p in ports(cfg):
        label=u'Вход' if p['inlet'] else u'Выход'
        info=u'%s мм, %s, %s'%(air_label(p),ENDS[p['kind']],p['face'])
        if 'flex' in p['modules'] and p['flex_length']!=100.:info+=u' · L '+fmt(p['flex_length'])+u' мм'
        if p.get('inside'):info+=u' · встроенный клапан'
        add(u'db_'+label+u' установки',info,'text')
    cool = [s for s in secs if s['type'] == u'Охлаждение']
    if cool:
        add(u'db_Воздухоохладитель_Количество', float(sum([s['qty'] for s in cool])), 'num')
        kind=u'Охлаждение'
        if any(s.get('dx') for s in cool):
            kind=u'Фреоновый' if all(s.get('dx') for s in cool) else u'Водяной и фреоновый'
        add(u'db_Тип охладителя',kind,'text')
        add(u'db_Воздухоохладитель_Тип',kind,'text')

    # --- увлажнитель
    hum = [s for s in secs if s['type'] == u'Увлажнитель']
    if hum:
        add(u'db_Увлажнитель_Количество', float(sum([s['qty'] for s in hum])), 'num')
        add(u'db_Увлажнитель_Тип', u'Увлажнитель', 'text')

    # --- общие ADSK/db_
    name = cfg.get('name') or auto_name(cfg)
    add(u'ADSK_Наименование', name, 'text')
    add(u'ADSK_Марка', model, 'text')
    add(u'ADSK_Завод-изготовитель', cfg['maker'], 'text')
    add(u'ADSK_Единица измерения', u'шт', 'text')
    add(u'ADSK_Количество', 1.0, 'num')
    if cfg['mass']:add(u'ADSK_Масса',float(cfg['mass']),'num')
    add(u'ADSK_Толщина стенки', float(cfg['wall']), 'len')
    add(u'ADSK_Размер_Ширина', float(cfg['W']), 'len')
    add(u'ADSK_Размер_Высота', float(cfg['H']), 'len')
    add(u'ADSK_Размер_Длина', float(cfg['D']), 'len')
    add(u'ADSK_Примечание',
        (u'Масса %s: %s кг, ' % (model,fmt(cfg['mass'])) if cfg['mass'] else u'') + u'ДхШхВ: %sx%sx%s мм' % (
                                                  fmt(cfg['D']), fmt(cfg['W']), fmt(cfg['H'])), 'text')
    add(u'db_Наименование краткое', u'Вент. установка', 'text')
    add(u'db_Размер', u'%s×%s×%s' % (fmt(cfg['D']), fmt(cfg['W']), fmt(cfg['H'])), 'text')
    return pairs, warns


# ------------------------------------------------------------------ план геометрии
def _box(x0, y0, z0, x1, y1, z1):
    """Описание объёма: центр, оси, размеры."""
    return dict(c=((x0 + x1) / 2.0, (y0 + y1) / 2.0, (z0 + z1) / 2.0),
                u=(1.0, 0.0, 0.0), v=(0.0, 1.0, 0.0), n=(0.0, 0.0, 1.0),
                a=abs(x1 - x0), b=abs(y1 - y0), d=abs(z1 - z0))



def ports(cfg):
    c=cfg['conn']
    for key,sign in (('inlet',-1),('outlet',1)):
        p=c[key]
        end=sign*direction(cfg)
        dx,dy=air_offsets(cfg,key)
        face=side_of(c,key)
        flow,actual=port_source(cfg,key,0 if cfg['inst']==INSTALL_TYPES[0] else 1)
        u=(1,0,0)
        drive=service_sign(cfg)
        if face not in CONN_SIDES[:2]:
            _,lo,hi=section_spans(cfg)[0 if key=='inlet' else -1]
            if lateral(face):
                # В перекрёстной ПВУ направление берём по потоку, а не по ярусу.
                axis=-direction(cfg) if '_ends' in cfg and flow else direction(cfg)
                normal=axis if face==CONN_SIDES[4] else -axis
                center=(normal*cfg['W']/2.,(lo+hi)/2.+dx,dy)
                n,u,v=(normal,0,0),(0,1,0),(0,0,1)
                drive=end
            else:
                center,n,v=(dx,(lo+hi)/2.+dy,cfg['H']/2.),(0,0,1),(0,1,0)
        else:
            center,n,v=(dx,end*cfg['D']/2.,dy),(0,end,0),(0,0,1)
            face=u'Торец слева' if end<0 else u'Торец справа'
        # Порядок приставок от корпуса наружу, даже для входа.
        modules=(('stub',),('flex',),('valve',),('valve','flex'),('flex','valve'))[p['kind']]
        flex=p.get('flex_length',100.)
        depth=sum(200. if item=='valve' else flex if item=='flex' else 100. for item in modules)
        yield dict(c=center,n=n,u=u,v=v,drive=drive,face=face,w=p['w'],h=p['h'],round=p.get('round',False),kind=p['kind'],depth=depth,flex_length=flex,
                   inside=bool(p.get('internal_valve') and p['kind']==1 and n[1] and not p.get('round')),modules=modules,supply=flow==0,inlet=actual=='inlet')


def offset(pt,vec,dist):
    return tuple(pt[i]+vec[i]*dist for i in range(3))


def section_feet(cfg,spans):
    """Четыре гнутые ножки под каждой секцией. Контуры общие для RFA и 3D."""
    sheet=3.
    w=cfg['frame_profile']
    h=cfg['frame_h']-sheet
    if w<30. or h<27.:return
    sole=w*70./130.
    z=-cfg['H']/2.-cfg['frame_h']
    r=min(15.,w*.1154,h*.1154)
    def flange(c,u,n,cut):
        # Второй сгиб начинается за листом первого, без наложения объёмов.
        a=w-cut
        x,y=a/2.,h/2.
        return dict(role='frame',c=c,u=u,v=(0,0,1),n=n,a=a,b=h,d=sheet,
                    foot_polygon=[(-x,-y),(sole-cut-x,-y),(x,y),(-x,y)],
                    foot_hole=(w*.42-cut-x,h*.15,r))
    for sec,lo,hi in spans:
        for y,sy in ((lo,1),(hi,-1)):
            for sx in (1,-1):
                x=-sx*cfg['W']/2.
                zc=z+sheet+h/2.
                yield flange((x+sx*sheet/2.,y+sy*w/2.,zc),(0,sy,0),(sy,0,0),0.)
                yield flange((x+sx*(w+sheet)/2.,y+sy*sheet/2.,zc),(sx,0,0),(0,-sx,0),sheet)
                k=sole/2.
                yield dict(role='frame',c=(x+sx*k,y+sy*k,z+sheet/2.),
                           u=(1,0,0),v=(0,1,0),n=(0,0,1),a=sole,b=sole,d=sheet,
                           foot_polygon=[(-k,-k),(k,-k),(k,k),(-k,k)],
                           foot_hole=(0.,0.,min(9.,sole*.17)))


def solids_plan(cfg):
    half, hh, hl = cfg['W']/2.,cfg['H']/2.,cfg['D']/2.
    t=cfg['wall']
    spans=section_spans(cfg)
    out=[]
    def box(role,*args):
        part=_box(*args)
        part['role']=role
        out.append(part)
    pp=list(ports(cfg))
    for i,(sec,y0,y1) in enumerate(spans):
        for sign in (-1,1):
            if sec.get('auto_end') and pp[0 if i==0 else 1]['n'][0]==sign:
                p=pp[0 if i==0 else 1]
                out.append(dict(c=(sign*(half-t/2.),(y0+y1)/2.,0.),u=p['u'],v=p['v'],n=p['n'],
                                a=y1-y0,b=2*hh,d=t,role='body',internal=True,round_hole=p['round'],
                                holes=[(p['c'][1]-(y0+y1)/2.,p['c'][2],p['w'],p['h'])]))
            else:box('body',sign*half,y0,-hh,sign*(half-t),y1,hh)
        box('body',-half+t,y0,-hh,half-t,y1,-hh+t)
        box('body',-half+t,y0,hh-t,half-t,y1,hh)
        if sec.get('auto_end') and pp[0 if i==0 else 1]['n'][2]:
            p=pp[0 if i==0 else 1]
            out[-1].update(holes=[(p['c'][0],p['c'][1]-(y0+y1)/2.,p['w'],p['h'])],
                           round_hole=p['round'],internal=True)
    if cfg['body']==BODY_TYPES[0] and cfg.get('frame_kind')==1:
        out.extend(section_feet(cfg,spans))
    elif cfg['body']==BODY_TYPES[0]:
        length,width,height,rail=frame_dims(cfg)
        left,right,front,back=frame_offsets(cfg)
        x0,x1,y0,y1,z=-half+back,half-front,-hl+left,hl-right,-hh-height
        for x in (x0,x1-rail):
            box('frame',x,y0,z,x+rail,y1,-hh)
        # Перемычки на торцах и стыках секций, без пересечения профилей.
        cross=[y0,y1-rail]
        for sec,lo,hi in sorted(spans,key=lambda t:t[1])[:-1]:
            edge=hi-rail/2.
            if y0+rail<=edge<=y1-2*rail and all(abs(edge-b)>=rail for b in cross):
                cross.append(edge)
        for edge in cross:
            box('frame',x0+rail,edge,z,x1-rail,edge+rail,-hh)
    for sign in (-1,1):
        end_ports=[p for p in pp if p['n'][1]==sign]
        holes=[(p['c'][0],p['c'][2],p['w'],p['h']) for p in end_ports]
        out.append(dict(c=(0,sign*(hl-t/2.),0),u=(1,0,0),v=(0,0,1),n=(0,sign,0),
                        a=2*(half-t),b=2*(hh-t),holes=holes,d=t,role='end',
                        round_hole=any(p['round'] for p in end_ports)))
    for end_key,p in zip(('inlet','outlet'),pp):
        first=len(out)
        def ring(start,end,thick,role):
            part=dict(c=offset(p['c'],p['n'],(start+end)/2.),u=p['u'],v=p['v'],n=p['n'],
                      a=p['w']+2*thick,b=p['h']+2*thick,d=end-start,role=role,
                      round=p['round'],round_hole=p['round'],holes=[(0,0,p['w'],p['h'])])
            if end==p['depth']:part['port']=p
            out.append(part)
        start=0.
        for item in p['modules']:
            if item=='valve':
                ring(start,start+3,20.,'stub')
                ring(start+3,start+197,3.,'valve')
                ring(start+197,start+200,20.,'stub')
                mid=offset(p['c'],p['n'],start+100.)
                # Привод на боковой поверхности отдельного клапана вне рамы.
                out.append(dict(c=offset(mid,p['u'],p['drive']*(p['w']/2.+43.)),u=p['u'],v=p['v'],
                                n=p['n'],a=80.,b=min(80.,p['h']-4),d=110.,role='damper',drive=p['drive']))
                # Несколько лопаток вдоль потока, строго внутри проходного сечения.
                count=int(math.ceil(p['h']/130.))
                for j in range(count):
                    center=offset(mid,p['v'],p['h']*((j+.5)/count-.5))
                    chord=p['w']
                    if p['round']:
                        edge=abs(p['h']*((j+.5)/count-.5))+1.5
                        chord=2*math.sqrt(max(0.,(p['w']/2.)**2-edge**2))
                    out.append(dict(c=center,u=p['u'],v=p['v'],n=p['n'],
                                    a=chord-2.,b=3.,d=p['h']/count-2.,role='blade'))
                start+=200.
            elif item=='flex':
                ring(start,start+3,20.,'stub')
                end=start+p['flex_length']
                ring(start+3,end-3,4.,'fabric')
                ring(end-3,end,20.,'stub')
                start=end
            else:
                ring(start,start+100,t,'stub')
                start+=100.
        if p['inside']:
            x,y,z=p['c']
            sign=p['n'][1]
            depth=min(120.,abs(spans[0 if end_key=='inlet' else -1][2]-spans[0 if end_key=='inlet' else -1][1])*.8)
            for i in range(4):
                zz=z+p['h']*((i+.5)/4.-.5)
                box('blade',x-p['w']/2.+2.,y-sign*4.,zz-2.,x+p['w']/2.-2.,y-sign*(4.+depth),zz+2.)
        for item in out[first:]:item['end_key']=end_key
    out.extend(pipe_parts(cfg))
    return out,spans


def add_connector(fd,ext,p):
    from Autodesk.Revit.DB.Mechanical import DuctSystemType
    d=_db()
    opt=d.Options()
    opt.ComputeReferences=True
    normal=_vec(p['n'])
    target=_xyz(offset(p['c'],p['n'],p['depth']))
    for solid in ext.get_Geometry(opt):
        if not isinstance(solid,d.Solid):continue
        for face in solid.Faces:
            if not isinstance(face,d.PlanarFace) or not normal.IsAlmostEqualTo(face.FaceNormal):continue
            if abs((face.Origin-target).DotProduct(normal))>1.e-6:continue
            sys=DuctSystemType.Global
            profile=d.ConnectorProfileType.Round if p['round'] else d.ConnectorProfileType.Rectangular
            ce=d.ConnectorElement.CreateDuctConnector(fd,sys,profile,face.Reference)
            w,h=p['w'],p['h']
            if p['round']:
                rad=ce.get_Parameter(d.BuiltInParameter.CONNECTOR_RADIUS)
                if rad is not None and not rad.IsReadOnly:rad.Set(w*MM/2.)
                else:ce.get_Parameter(d.BuiltInParameter.CONNECTOR_DIAMETER).Set(w*MM)
            else:
                if abs(ce.CoordinateSystem.BasisX.DotProduct(_vec(p['u'])))<0.5:w,h=h,w
                ce.get_Parameter(d.BuiltInParameter.CONNECTOR_WIDTH).Set(w*MM)
                ce.get_Parameter(d.BuiltInParameter.CONNECTOR_HEIGHT).Set(h*MM)
            flow=ce.get_Parameter(d.BuiltInParameter.RBS_DUCT_FLOW_DIRECTION_PARAM)
            flow.Set(int(d.FlowDirectionType.In if p['inlet'] else d.FlowDirectionType.Out))
            return ce
    raise ValueError(u'Нет опорной грани патрубка.')


# Кривые девяти типов из копии db_ЭУ_Секция ПВУ. Исходная рамка удалена.
SYMBOLS = {
    u'Фильтр': [('L', -338.90774, 795.77438, 350.0, 533.33333), ('L', 350.0, 533.33333, -350.0, 266.66667), ('L', -350.0, 266.66667, 350.0, -0.0), ('L', 350.0, -0.0, -350.0, -266.66667), ('L', -350.0, -266.66667, 350.0, -533.33333), ('L', 350.0, -533.33333, -338.90774, -795.77438)],
    u'Пластинчатый рекуператор': [('L', -800.0, -0.0, 0.0, 800.0), ('L', 800.0, 0.0, 0.0, 800.0), ('L', 800.0, 0.0, -0.0, -800.0), ('L', -800.0, -0.0, -0.0, -800.0)],
    u'Охладитель': [('C', -0.0, 0.0, 275.0), ('L', -206.25, 0.0, 206.25, 0.0)],
    u'Нагреватель': [('C', 0.0, 0.0, 275.0), ('L', -0.0, 206.25, -0.0, -206.25), ('L', 206.25, 0.0, -206.25, 0.0)],
    u'Увлажнитель': [('C', 0.0, 0.0, 275.0), ('L', -0.0, 249.77545, -136.54489, 27.0589), ('L', 136.54489, 27.0589, -0.0, 249.77545), ('A', 136.54489, 27.0589, -136.54489, 27.0589, 0.0, -241.20388, 0.0, -72.32203, 168.88185)],
    # db_ЭУ_Секция ПВУ, видимость «Ротор». Дуга 2063747 и стрелка 2063748–50.
    # E = центр, большая и малая полуоси, начальный и конечный углы.
    u'Ротор': [('E',0.,0.,1900.,216.91658673186535,-.977738484719219,4.608735736044353),('L', 269.59237, -196.5887, 216.91659, 0.0), ('L', 164.2408, -196.5887, 269.59237, -196.5887), ('L', 216.91659, 0.0, 164.2408, -196.5887)],
    u'Вентилятор': [('C', 0.64524, 0.0, 292.5), ('L', 146.89524, 253.31243, -291.85476, -0.0), ('L', -291.85476, -0.0, 146.89524, -253.31243), ('L', 146.89524, -253.31243, 146.89524, 253.31243)],
    u'Шумоглушитель': [('L', -175.0, -0.0, -175.0, -800.0), ('L', -0.0, 800.0, -0.0, -0.0), ('L', 175.0, -0.0, 175.0, -800.0)],
    u'Заслонка': [('L', -188.76479, 308.64042, 188.76479, -308.64042), ('C', -0.0, -0.0, 75.0), ('L', -350.0, 0.0, -75.0, 0.0), ('L', 75.0, 0.0, 350.0, 0.0)],
}


def _section_prims(st,span,height):
    # На боковинах height — высота, на крышке — доступная ширина корпуса.
    a,b=span/2.,height/2.
    if st==u'Фильтр':
        # Три равных зубца от кромки до кромки.
        points=[(a if j%2 else -a,b*(3-j)/3.) for j in range(7)]
        return [('L',x,y,x1,y1) for (x,y),(x1,y1) in zip(points,points[1:])]
    if st==u'Шумоглушитель':
        # Три штриха делят грань на четыре равных интервала.
        x=span/4.
        return [('L',-x,0.,-x,-b),('L',0.,b,0.,0.),('L',x,0.,x,-b)]
    return _fit_prims(SYMBOLS[st],span,height,min(span,height)*.15)


def panel_bounds(cfg,i,lo,hi,top=False,stack=False):
    """Границы лицевой панели в локальных координатах ряда (Y, Z или X)."""
    r=cfg.get('case_profile',0.)
    half=cfg['W' if top else 'H']/2.
    a,b=-half+r,half-r
    if stack and not top and cfg['sections'][i]['type'] in (HX,RC):
        # Один проём на всю высоту общей камеры, без поперечины через знак.
        if cfg['inst']==INSTALL_TYPES[0]:b=half
        else:a=-half
    return lo+r,hi-r,a,b


def end_panel(cfg):
    rim=cfg.get('case_profile',0.)
    return cfg['W']-2*rim,cfg['H']-2*rim

def panel_lines(cfg,dy=0.,dz=0.,stack=False,cover=None):
    """Контуры панелей на обшивке, без изменения наружных габаритов."""
    if not cfg.get('case_profile'):return []
    result=[]
    hw,hh=cfg['W']/2.,cfg['H']/2.
    a,b=end_panel(cfg)
    l,r,bottom,top=-a/2.,a/2.,-b/2.,b/2.
    edges=[('L',l,bottom,r,bottom),('L',r,bottom,r,top),('L',r,top,l,top),('L',l,top,l,bottom)]
    for sign in (-1,1):
        result.append(((0.,dy+sign*(cfg['D']/2.+.3),dz),(0,sign,0),(1,0,0),(0,0,1),edges,-1))
    for i,(sec,lo,hi) in enumerate(section_spans(cfg)):
        l,r,b,t=panel_bounds(cfg,i,lo,hi,False,stack)
        edges=[('L',l,b,l,t),('L',r,b,r,t)]
        if b>-hh:edges.append(('L',l,b,r,b))
        if t<hh:edges.append(('L',l,t,r,t))
        for sign in (-1,1):
            result.append(((sign*(hw+.3),dy,dz),(sign,0,0),(0,1,0),(0,0,1),edges,i))
        l,r,b,t=panel_bounds(cfg,i,lo,hi,True)
        if cover and max(lo+dy,cover[0])<min(hi+dy,cover[1]):continue
        edges=[('L',l,b,l,t),('L',r,b,r,t),('L',l,b,r,b),('L',l,t,r,t)]
        if edges:result.append(((0.,dy,hh+dz+.3),(0,0,1),(0,1,0),(1,0,0),edges,i))
    return result


def marks(cfg):
    hw,hh=cfg['W']/2.,cfg['H']/2.
    for i,(sec,y0,y1) in enumerate(section_spans(cfg)):
        rim=cfg.get('case_profile',0.)
        ln,ym=y1-y0-2*rim,(y0+y1)/2.
        st=SIGN_TYPES.get(sec['type'])
        if not st:continue
        sense=direction(cfg)
        if '_sources' in cfg and cfg['_sources'][i][0]==1:sense=-sense
        along=-sense if sec['type']==u'Вентилятор' else 1
        u=(0,along,0)
        for sign in (-1,1):
            # Оставляем свободную полосу под штуцеры выше и ниже знака.
            sy=2*(hh-rim)
            if sec['type'] in PIPE_TYPES and sec.get('pipe_mode',0)!=2:
                for p in pipe_layout(cfg,i):
                    if (p['side']==0)==(sign==1):
                        space=2*abs(p['z']-hh)-p['diam']-6.
                        if space>min(ln,2*hh)*.2:sy=min(sy,space)
            yield ((sign*(hw+.3),ym,0),(sign,0,0),u,(0,0,1),
                   _section_prims(st,ln,sy),i)
        x,width=0.,2*(hw-rim)
        if width<10.:continue
        yield ((x,ym,hh+.3),(0,0,1),u,(-1,0,0),
               _section_prims(st,ln,width),i)
    for p in ports(cfg):
        if 'valve' not in p['modules']:continue
        at=100. if p['modules'][0]=='valve' else p['flex_length']+100.
        mid=offset(p['c'],p['n'],at)
        for axis,sign,width in ((p['u'],-p['drive'],p['w']), (p['v'],1,p['h'])):
            normal=tuple(sign*q for q in axis)
            tangent=p['v'] if axis==p['u'] else p['u']
            yield (offset(mid,normal,width/2.+3.3),normal,p['n'],tangent,
                   _fit_prims(SYMBOLS[u'Заслонка'],165.,min(110. if p['round'] else 170.,p['h'] if axis==p['u'] else p['w']),10.),-1)


def seams(fd,cfg,dy=0.,dz=0.,stack=False):
    """Видимые стыки облицовки на 3D-видах и проекциях."""
    d=_db()
    w,h,l=cfg['W']/2.+.3,cfg['H']/2.+.3,cfg['D']/2.
    for sign in (-1,1):
        o=_xyz((sign*w,dy,dz))
        sp=d.SketchPlane.Create(fd,d.Plane.CreateByNormalAndOrigin(_vec((sign,0,0)),o))
        for sec,y,end in sorted(section_spans(cfg),key=lambda q:q[1])[1:]:
            fd.FamilyCreate.NewModelCurve(d.Line.CreateBound(_xyz((sign*w,y+dy,dz-h+.3)),_xyz((sign*w,y+dy,dz+h-.3))),sp)
    if not stack or dz>0.:
        sp=d.SketchPlane.Create(fd,d.Plane.CreateByNormalAndOrigin(d.XYZ.BasisZ,_xyz((0,0,h+dz))))
        for sec,y,end in sorted(section_spans(cfg),key=lambda q:q[1])[1:]:
            fd.FamilyCreate.NewModelCurve(d.Line.CreateBound(_xyz((-w+.3,y+dy,h+dz)),_xyz((w-.3,y+dy,h+dz))),sp)


def project(p, yaw, pitch, roll=0.0):
    """Проекция (как в окнах XYZ): (экран x, экран y вниз, глубина — больше дальше)."""
    a, b, r = math.radians(yaw), math.radians(pitch), math.radians(roll)
    x, y, z = p[0], p[1], p[2]
    x1 = x * math.cos(a) - y * math.sin(a)
    y1 = x * math.sin(a) + y * math.cos(a)
    y2 = y1 * math.cos(b) - z * math.sin(b)
    z2 = y1 * math.sin(b) + z * math.cos(b)
    xr = x1 * math.cos(r) - z2 * math.sin(r)
    zr = x1 * math.sin(r) + z2 * math.cos(r)
    return xr, -zr, y2


# ------------------------------------------------------------------ Revit-часть
def _db():
    """Модуль Autodesk.Revit.DB (в pyRevit и в IronPython внутри Revit)."""
    global DB
    if DB is None:
        try:
            from Autodesk.Revit import DB as _d
        except Exception:
            from pyrevit import DB as _d
        DB = _d
    return DB


def _xyz(t):
    """Точка в мм → XYZ в футах (внутренние единицы Revit).

    Раньше здесь не было перевода мм→футы: центр семейства улетал бы на сотни метров
    (600 мм читались как 600 футов) при правильных размерах объёмов."""
    d = _db()
    return d.XYZ(t[0] * MM, t[1] * MM, t[2] * MM)


def _vec(t):
    """Единичный вектор — без перевода в футы."""
    d = _db()
    return d.XYZ(t[0], t[1], t[2])


def find_template(app):
    """Шаблон «Метрическая система, оборудование.rft» — по регексу (не «оборудование.rft»)."""
    import re
    rx = re.compile(u',\\s*оборудование\\.rft$', re.IGNORECASE)
    root = app.FamilyTemplatePath
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        depth = dirpath[len(root):].count(os.sep)
        if depth > 2:
            dirnames[:] = []
            continue
        for n in filenames:
            if rx.search(n) or n.lower()=='metric mechanical equipment.rft':
                found.append(os.path.join(dirpath, n))
    if not found:
        return None, []
    found.sort()
    return found[0], found


def load_defs(names, app, plugin_fop):
    """Определения общих параметров: сначала ФОП проекта, затем ФОП плагина.
    Возвращает (defs, missing) — missing: нет ни там, ни там (создаём параметр семейства)."""
    defs = {}
    orig = app.SharedParametersFilename
    for fop in (orig, plugin_fop):
        if not fop or not os.path.isfile(fop):
            continue
        try:
            app.SharedParametersFilename = fop
            f = app.OpenSharedParameterFile()
            if f is None:
                continue
            for g in f.Groups:
                for d in g.Definitions:
                    if d.Name in names and d.Name not in defs:
                        defs[d.Name] = d
        except Exception:
            pass
        finally:
            app.SharedParametersFilename = orig
    missing = [n for n in names if n not in defs]
    return defs, missing


def pipe_solid(fd,p):
    d=_db()
    origin,normal=_xyz(p['c']),_vec(p['n'])
    pl=d.Plane.CreateByNormalAndOrigin(normal,origin)
    sp=d.SketchPlane.Create(fd,pl)
    ca=d.CurveArray()
    for a in (0.,math.pi):
        ca.Append(d.Arc.Create(origin,p['diam']*MM/2.,a,a+math.pi,pl.XVec,pl.YVec))
    profile=d.CurveArrArray()
    profile.Append(ca)
    return fd.FamilyCreate.NewExtrusion(True,profile,sp,p['d']*MM)

def pipe_connector(fd,ext,p):
    from Autodesk.Revit.DB.Plumbing import PipeSystemType
    d=_db()
    opt=d.Options()
    opt.ComputeReferences=True
    normal=_vec(p['n'])
    target=_xyz(offset(p['c'],p['n'],p['d']))
    for solid in ext.get_Geometry(opt):
        if not isinstance(solid,d.Solid):continue
        for face in solid.Faces:
            if not isinstance(face,d.PlanarFace) or not normal.IsAlmostEqualTo(face.FaceNormal):continue
            if abs((face.Origin-target).DotProduct(normal))>1.e-6:continue
            ce=d.ConnectorElement.CreatePipeConnector(fd,getattr(PipeSystemType,p['system']),face.Reference)
            bip=d.BuiltInParameter
            rad=ce.get_Parameter(bip.CONNECTOR_RADIUS)
            if rad is not None and not rad.IsReadOnly:rad.Set(p['diam']*MM/2.)
            else:ce.get_Parameter(bip.CONNECTOR_DIAMETER).Set(p['diam']*MM)
            flow=ce.get_Parameter(bip.RBS_PIPE_FLOW_DIRECTION_PARAM)
            flow.Set(int(d.FlowDirectionType.In if p['inlet'] else d.FlowDirectionType.Out))
            desc=ce.LookupParameter(u'Описание соединителя')
            if desc and not desc.IsReadOnly:desc.Set(p['name'])
            return ce
    raise ValueError(u'Не найден торец патрубка '+p['name'])

def _solid(fd, s):
    """Объём по описанию (мм): прямоугольник a×b в плоскости (u,v), вытянутый на d вдоль n."""
    d = _db()
    c = _xyz(s['c'])
    u, v, n = _vec(s['u']), _vec(s['v']), _vec(s['n'])
    o = c - n * (s['d'] * MM / 2.0)
    pl = d.Plane.CreateByNormalAndOrigin(n, o)
    sp = d.SketchPlane.Create(fd, pl)
    a2, b2 = s['a'] * MM / 2.0, s['b'] * MM / 2.0
    caa = d.CurveArrArray()
    def contour(center,a,b,circular):
        ca=d.CurveArray()
        if circular:
            for angle in (0.,math.pi):
                ca.Append(d.Arc.Create(center,a,angle,angle+math.pi,pl.XVec,pl.YVec))
        else:
            pts=[center+u*(sx*a)+v*(sy*b) for sx,sy in ((-1,-1),(1,-1),(1,1),(-1,1))]
            for i in range(4):ca.Append(d.Line.CreateBound(pts[i],pts[(i+1)%4]))
        caa.Append(ca)
    if 'foot_polygon' in s:
        ca=d.CurveArray()
        pts=[o+u*(x*MM)+v*(y*MM) for x,y in s['foot_polygon']]
        for i in range(len(pts)):ca.Append(d.Line.CreateBound(pts[i-1],pts[i]))
        caa.Append(ca)
        x,y,r=s['foot_hole']
        contour(o+u*(x*MM)+v*(y*MM),r*MM,r*MM,True)
    else:
        contour(o,a2,b2,s.get('round'))
    for x,y,w,h in s.get('holes',[]):
        contour(o+u*(x*MM)+v*(y*MM),w*MM/2.,h*MM/2.,s.get('round_hole'))
    return fd.FamilyCreate.NewExtrusion(True, caa, sp, s['d'] * MM)


def link_flow(fd, connectors):
    """Связи Revit внутри трактов. Обе стороны Global + System."""
    d=_db()
    from Autodesk.Revit.DB.Mechanical import DuctFlowConfigurationType as F
    bip=d.BuiltInParameter
    groups={}
    for ce,p in connectors:
        tag=(u'Приток' if p['supply'] else u'Вытяжка')+(u' вход' if p['inlet'] else u' выход')
        groups.setdefault(p['supply'],{})[p['inlet']]=ce
        if ce.SystemClassification!=d.MEPSystemClassification.Global:
            ce.SystemClassification=d.MEPSystemClassification.Global
        ce.get_Parameter(bip.RBS_DUCT_FLOW_CONFIGURATION_PARAM).Set(int(F.System))
        desc=ce.LookupParameter(u'Описание соединителя')
        if desc and not desc.IsReadOnly:desc.Set(tag)
    fd.Regenerate()
    if len(groups)*2!=len(connectors):raise ValueError(u'Требуются пары соединителей.')
    for pair in groups.values():
        a,b=pair[True],pair[False]
        for c in (a,b):
            k=c.get_Parameter(bip.RBS_FLOW_FACTOR_PARAM)
            if k and not k.IsReadOnly:k.Set(1.)
        a.SetLinkedConnectorElement(b)
    fd.Regenerate()
    for c,p in connectors:
        other=c.GetLinkedConnectorElement()
        if (other is None or other.Id!=groups[p['supply']][not p['inlet']].Id
            or c.SystemClassification!=d.MEPSystemClassification.Global
            or c.get_Parameter(bip.RBS_DUCT_FLOW_CONFIGURATION_PARAM).AsInteger()!=int(F.System)):
            raise ValueError(u'Проверка соединителей не пройдена.')


def build_family(cfg, fam_name, type_name_, path, app, doc, plugin_fop,
                 load_into_project=False):
    """Собрать установку. load_into_project=True — загрузить в проект (инженер вызывает сам).
    Возвращает (ok, message, family_or_None)."""
    paired='tracks' in cfg
    if not paired and shared_span(cfg,RC):raise ValueError(u'Рециркуляция доступна только в ПВУ.')
    errors, _ = pair_checks(cfg) if paired else checks(cfg)
    if errors: raise ValueError(errors[0])
    d = _db()
    tpl, alltpl = find_template(app)
    if not tpl:
        raise Exception(u'Не найден шаблон семейства «Метрическая система, оборудование.rft».\n'
                        u'В папке шаблонов: %s' % u', '.join(alltpl[:10]))
    fd = app.NewFamilyDocument(tpl)
    warns = []
    try:
        pairs, pw = pair_params(cfg) if paired else param_plan(cfg)
        pw = list(pw)
        names = set([p[0] for p in pairs]) | set([u'ADSK_Размер_Площадь'])
        defs, missing = load_defs(names, app, plugin_fop)

        t = d.Transaction(fd, u'Вент. установка')
        t.Start()
        try:
            fd.OwnerFamily.FamilyCategory = d.Category.GetCategory(fd, d.BuiltInCategory.OST_MechanicalEquipment)
            solids, spans = pair_solids(cfg) if paired else solids_plan(cfg)
            floor_row=physical_rows(cfg)[0] if paired else cfg
            lift=cfg['H']/2.+floor_row['frame_h'] if floor_row.get('frame_kind')==1 and floor_row['body']==BODY_TYPES[0] else 0.
            if lift:
                for s in solids:
                    for part in ([s,s['port']] if 'port' in s else [s]):
                        part['c']=offset(part['c'],(0,0,1),lift)
            ports,pipes = [],[]
            for part in solids:
                if part['role']=='pipe':
                    pipes.append((pipe_solid(fd,part),part))
                    continue
                ext = _solid(fd, part)
                if 'port' in part:
                    ports.append((ext,part['port']))
            fd.Regenerate()
            made=[(add_connector(fd,ext,port),port) for ext,port in ports]
            fd.Regenerate()
            if paired:
                for q,y,z in layout(cfg):seams(fd,q,y,z+lift,True)
            else:seams(fd,cfg,0.,lift)
            rows=layout(cfg) if paired else [(cfg,0.,0.)]
            for row,(q,dy,dz) in enumerate(rows):
                cover=None
                if paired and row==0:
                    upper,shift,_=rows[1]
                    cover=(shift-upper['D']/2.,shift+upper['D']/2.)
                for origin,nrm,u,v,prims,idx in panel_lines(q,dy,dz+lift,paired,cover):
                    o=_xyz(origin)
                    sp=d.SketchPlane.Create(fd,d.Plane.CreateByNormalAndOrigin(_vec(nrm),o))
                    _draw_prims(fd,sp,o,_vec(u),_vec(v),nrm,prims)
            signs=pair_marks(cfg) if paired else marks(cfg)
            for origin,nrm,u,v,prims,idx in signs:
                o = _xyz(offset(origin,(0,0,1),lift))
                sp=d.SketchPlane.Create(fd,d.Plane.CreateByNormalAndOrigin(_vec(nrm),o))
                _draw_prims(fd,sp,o,_vec(u),_vec(v),nrm,prims)
            fd.Regenerate()
            fm = fd.FamilyManager
            if fm.CurrentType is None or not (fm.CurrentType.Name or u'').strip():
                fm.NewType(type_name_)
            else:
                fm.RenameCurrentType(type_name_)
            link_flow(fd,made)
            for ext,p in pipes:pipe_connector(fd,ext,p)
            if pipes:fd.Regenerate()
            def _fp(name):
                """Уже добавленный параметр семейства с таким именем.

                Без этой проверки повторный AddParameter падает
                «The shared parameter 'ADSK_Размер_Ширина' is already in use»
                (размеры добавляются и отдельным блоком, и в param_plan)."""
                for fp in fm.Parameters:
                    try:
                        if fp.Definition.Name == name:
                            return fp
                    except Exception:
                        pass
                return None

            def _add(nm, dd, group, spec=None, instance=False):
                ex = _fp(nm)
                if ex is not None:
                    return ex
                try:
                    if dd is not None:
                        return fm.AddParameter(dd, group, instance)
                    return fm.AddParameter(nm, group, spec, instance)
                except Exception as ex2:
                    pw.append(u'%s — параметр не добавлен: %s' % (nm, ex2))
                    return None

            for nm in (u'ADSK_Размер_Ширина', u'ADSK_Размер_Высота', u'ADSK_Размер_Длина'):
                if nm in defs:
                    _add(nm, defs[nm], d.GroupTypeId.Geometry)
            for nm, val, kind in pairs:
                dd = defs.get(nm)
                spec = None
                if dd is None:
                    spec = d.SpecTypeId.String.Text if kind == 'text' else (
                        d.SpecTypeId.Length if kind == 'len' else d.SpecTypeId.Number)
                if kind=='kw' and dd is None:
                    spec=d.SpecTypeId.ElectricalPower
                p = _add(nm, dd, d.GroupTypeId.Data, spec, nm==u'ADSK_Примечание')
                if p is None:
                    continue
                try:
                    if kind == 'text':
                        fm.Set(p, unicode(val))
                    elif kind == 'kw':
                        fm.Set(p,d.UnitUtils.ConvertToInternalUnits(float(val),d.UnitTypeId.Kilowatts))
                    elif kind == 'len':
                        fm.Set(p, float(val) * MM)
                    else:
                        fm.Set(p, float(val))
                except Exception as ex:
                    pw.append(u'%s — значение не записано: %s' % (nm, ex))
            # площадь — формулой
            if u'ADSK_Размер_Площадь' in defs:
                try:
                    ap = _add(u'ADSK_Размер_Площадь', defs[u'ADSK_Размер_Площадь'], d.GroupTypeId.Data)
                    if ap is not None:
                        fm.SetFormula(ap, u'2 * (ADSK_Размер_Ширина * ADSK_Размер_Длина + '
                                           u'ADSK_Размер_Ширина * ADSK_Размер_Высота + '
                                           u'ADSK_Размер_Длина * ADSK_Размер_Высота)')
                except Exception as ex:
                    pw.append(u'ADSK_Размер_Площадь — формула не поставлена: %s' % ex)
            for bip,val in [(d.BuiltInParameter.ALL_MODEL_MODEL,cfg['model']),
                            (d.BuiltInParameter.ALL_MODEL_MANUFACTURER,XYZ_LINKS),
                            (d.BuiltInParameter.ALL_MODEL_DESCRIPTION,cfg.get('name') or auto_name(cfg)),
                            (d.BuiltInParameter.ALL_MODEL_TYPE_COMMENTS,cfg['inst']+u' · '+cfg['body'])]:
                fp = fm.get_Parameter(bip)
                if fp is not None and not fp.IsReadOnly:
                    fm.Set(fp,unicode(val))
            if fm.CurrentType.AsString(fm.get_Parameter(d.BuiltInParameter.ALL_MODEL_MANUFACTURER))!=XYZ_LINKS:
                raise ValueError(u'Не заполнен параметр «Изготовитель».')
            cp = fm.AddParameter(u'db_Код конфигурации',d.GroupTypeId.Data,d.SpecTypeId.String.Text,False)
            fm.Set(cp,unicode(config_hash(cfg)))
            if t.Commit()!=d.TransactionStatus.Committed:
                raise Exception(u'Revit не подтвердил сборку семейства.')
        except Exception:
            if t.HasStarted() and not t.HasEnded(): t.RollBack()
            raise
        if not os.path.isdir(os.path.dirname(path)):
            os.makedirs(os.path.dirname(path))
        opts = d.SaveAsOptions()
        opts.OverwriteExistingFile = False
        fd.SaveAs(path, opts)
        fam = None
        if load_into_project:
            fam = fd.LoadFamily(doc)
        return True, u'\n'.join(pw), fam
    finally:
        try:
            fd.Close(False)
        except Exception:
            pass


def _prims_bbox(prims):
    """Габарит примитивов знака, мм."""
    xs, ys = [], []
    for pr in prims:
        if pr[0] == 'L':
            xs += [pr[1], pr[3]]
            ys += [pr[2], pr[4]]
        elif pr[0]=='E':
            xs.extend([pr[1]-pr[4],pr[1]+pr[4]])
            ys.extend([pr[2]-pr[3],pr[2]+pr[3]])
        elif pr[0] == 'A':
            xs += [pr[1], pr[3], pr[5], pr[7] - pr[9], pr[7] + pr[9]]
            ys += [pr[2], pr[4], pr[6], pr[8] - pr[9], pr[8] + pr[9]]
        else:
            xs += [pr[1] - pr[3], pr[1] + pr[3]]
            ys += [pr[2] - pr[3], pr[2] + pr[3]]
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def _fit_prims(prims, rect_u, rect_v, margin):
    """Вписать примитивы знака в прямоугольник грани (u × v, мм) с сохранением пропорций.
    Возвращает примитивы в координатах (u, v) относительно центра прямоугольника."""
    bb = _prims_bbox(prims)
    if not bb:
        return []
    x0, y0, x1, y1 = bb
    w = max(1e-6, x1 - x0)
    h = max(1e-6, y1 - y0)
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    s = min(max(1.0, rect_u - 2 * margin) / w, max(1.0, rect_v - 2 * margin) / h)
    out = []
    for pr in prims:
        if pr[0] == 'L':
            out.append(('L', (pr[1] - cx) * s, (pr[2] - cy) * s, (pr[3] - cx) * s, (pr[4] - cy) * s))
        elif pr[0]=='E':
            out.append(('E',(pr[1]-cx)*s,(pr[2]-cy)*s,pr[3]*s,pr[4]*s,pr[5],pr[6]))
        elif pr[0] == 'A':
            out.append(('A', (pr[1] - cx) * s, (pr[2] - cy) * s, (pr[3] - cx) * s, (pr[4] - cy) * s,
                        (pr[5] - cx) * s, (pr[6] - cy) * s, (pr[7] - cx) * s, (pr[8] - cy) * s, pr[9] * s))
        else:
            out.append(('C', (pr[1] - cx) * s, (pr[2] - cy) * s, pr[3] * s))
    return out


def _draw_prims(fd, sp, o, uu, vv, nrm, prims):
    """Модельные линии по примитивам знака в плоскости грани. Возвращает число линий."""
    d = _db()
    made = 0

    def P(a, b):
        return o + uu * (a * MM) + vv * (b * MM)

    for pr in prims:
        try:
            if pr[0] == 'L':
                p0, p1 = P(pr[1], pr[2]), P(pr[3], pr[4])
                if p0.DistanceTo(p1) < 1e-6:
                    continue
                fd.FamilyCreate.NewModelCurve(d.Line.CreateBound(p0, p1), sp)
                made += 1
            elif pr[0]=='E':
                arc=d.Ellipse.CreateCurve(P(pr[1],pr[2]),pr[3]*MM,pr[4]*MM,vv,uu.Negate(),pr[5],pr[6])
                fd.FamilyCreate.NewModelCurve(arc,sp)
                made+=1
            elif pr[0] == 'A':
                p0, p1, pm = P(pr[1], pr[2]), P(pr[3], pr[4]), P(pr[5], pr[6])
                fd.FamilyCreate.NewModelCurve(d.Arc.Create(p0, p1, pm), sp)
                made += 1
            else:
                c = P(pr[1], pr[2])
                r = pr[3] * MM
                try:
                    pl2 = d.Plane.CreateByNormalAndOrigin(_vec(nrm), c)
                    fd.FamilyCreate.NewModelCurve(d.Arc.Create(pl2, r, 0.0, 2 * math.pi), sp)
                    made += 1
                except Exception:
                    pa, pb, pm1, pm2 = c + uu * r, c - uu * r, c + vv * r, c - vv * r
                    fd.FamilyCreate.NewModelCurve(d.Arc.Create(pa, pb, pm1), sp)
                    fd.FamilyCreate.NewModelCurve(d.Arc.Create(pb, pa, pm2), sp)
                    made += 2
        except Exception:
            raise
    return made


def pick_family(doc, base, code):
    """Имя без «_2/_3»: та же конфигурация (по db_Код конфигурации) → то же семейство."""
    d = _db()
    n = 1
    while True:
        name = base if n == 1 else u'%s_%d' % (base, n)
        found = None
        for f in d.FilteredElementCollector(doc).OfClass(d.Family):
            if f.Name == name:
                found = f
                break
        if found is None:
            return None, name
        same = False
        for sid in found.GetFamilySymbolIds():
            p = doc.GetElement(sid).LookupParameter(u'db_Код конфигурации')
            if p is not None and p.AsString() == code:
                same = True
                break
        if same:
            return found, name
        n += 1

# ПВУ. Локальные координаты каждого ряда отсчитываются от его центра.
RC=u'Рециркуляция'
HX=u'Рекуператор'
HX_KINDS=(u'Пластинчатый',u'Роторный')
HX_SYMBOLS=(u'Пластинчатый рекуператор',u'Ротор')

def section_label(s):
    if s.get('auto_end'):return u'Свободная · '+(u'вход ' if s['auto_end']=='inlet' else u'выход ')+s.get('face',CONN_SIDES[2]).lower()
    return s['type'] if s['type']!=HX else s.get('hx',HX_KINDS[0])+u' рекуп.'

def hx_kind(s):
    return HX_KINDS.index(s.get('hx',HX_KINDS[0]))

def pair_track(i):
    c=default_cfg(i)
    c.update(W=900.,name=u'Приточно-вытяжная установка DEMO')
    c['sections'].insert(1 if not i else 2,dict(type=HX,len=650.,qty=1,hx=HX_KINDS[0]))
    c['D']=calc_length(c['sections'])
    return c


def shared_span(q,kind):
    return next(((lo,hi) for s,lo,hi in section_spans(q) if s['type']==kind),None)

def anchor(q):
    span=shared_span(q,HX) or shared_span(q,RC)
    return sum(span)/2. if span else 0.

def set_shared(rows,kind,enabled,hx=0):
    # По ходу притока камера после рекуператора, по ходу вытяжки перед ним.
    for i,q in enumerate(rows):
        items=q['sections']
        present=next((sec for sec in items if sec['type']==kind),None)
        if enabled and present is None:
            pivot=next((j for j,sec in enumerate(items) if sec['type'] in (HX,RC)),None)
            if pivot is None:pos=max(0,len(items)-1) if i else min(1,len(items))
            else:pos=pivot+int((kind==RC)==(i==0))
            present=dict(type=kind,len=500. if kind==RC else 650.,qty=1)
            items.insert(pos,present)
        elif not enabled and present is not None:
            items.remove(present)
        else:
            if enabled and kind==HX:present['hx']=HX_KINDS[hx]
            continue
        if enabled and kind==HX:present['hx']=HX_KINDS[hx]
        q['D_manual']=False
        q['D']=calc_length(items,q['overlap'])

def recirc_opening(q):
    span=shared_span(q,RC)
    if span is None:return None
    lo,hi=span
    border=min(50.,.16*(hi-lo),.12*q['W'])
    return (0.,(lo+hi)/2.,q['W']-2*border,hi-lo-2*border)



def plate_pair(a,b):
    return all(len([s for s in q['sections'] if s['type']==HX])==1 and
               any(s['type']==HX and s.get('hx',HX_KINDS[0])==HX_KINDS[0] for s in q['sections'])
               for q in (a,b))

def section_source(q,index,row):
    return q['_sources'][index] if '_sources' in q else (row,index)

def port_source(q,key,row):
    return q['_ends'][key] if '_ends' in q else (row,key)

def physical_rows(c):
    # Редактор хранит цепочки по ходу потоков. Здесь собираем ярусы
    # вдоль оси притока, без перестановки элементов в исходных цепочках.
    a,b=c['tracks']
    if not c.get('crossed'):return a,b
    ia,ib=[next(i for i,s in enumerate(q['sections']) if s['type']==HX) for q in (a,b)]
    def refs(flow,indices):return [(flow,i) for i in indices]
    bottom=refs(1,range(len(b['sections'])-1,ib,-1))+refs(0,range(ia,len(a['sections'])))
    top=refs(0,range(ia))+refs(1,range(ib,-1,-1))
    out=[]
    for base,sources,left,right in ((a,bottom,(1,'outlet'),(0,'outlet')),
                                    (b,top,(0,'inlet'),(1,'inlet'))):
        ends=dict(inlet=left,outlet=right)
        conn={}
        for key,(flow,actual) in ends.items():
            raw=c['tracks'][flow]['conn']
            conn[key]=dict(raw[actual],side=side_of(raw,actual))
        conn['side']=conn['outlet']['side']
        sections=[c['tracks'][flow]['sections'][i] for flow,i in sources]
        out.append(dict(base,sections=sections,D=calc_length(sections),_sources=sources,
                        _axis=direction(a),_ends=ends,conn=conn))
    return out

def pair_config(a,b):
    from copy import deepcopy
    a,b=deepcopy(a),deepcopy(b)
    b['case_profile']=a.get('case_profile',0.)
    sync_sizes([a,b])
    for q in (a,b):sync_roof(q)
    for k in ('maker','model','name','current','mass','power'):b[k]=a[k]
    b['body']=BODY_TYPES[1]
    b['service_sign']=service_sign(a)
    if all(side_of(b['conn'],key) not in CONN_SIDES[:2] for key in ('inlet','outlet')):
        b['conn']['roof_direction']=-direction(a)
    # Перестановка плеч у общего центра не меняет крайних торцов корпуса.
    left=min(-anchor(q)-q['D']/2. for q in (a,b))
    right=max(-anchor(q)+q['D']/2. for q in (a,b))
    result=dict(inst=u'Приточно-вытяжная',body=a['body'],maker=a['maker'],model=a['model'],
                name=a['name'] or u'Приточно-вытяжная установка '+a['model'],
                W=max(a['W'],b['W']),H=a['H']+b['H'],D=right-left,
                shift=-(left+right)/2.,tracks=[a,b])
    if plate_pair(a,b) and not a.get('plate_straight'):result['crossed']=True
    return result


def layout(c):
    a,b=physical_rows(c)
    return [(a,c['shift']-anchor(a),-b['H']/2.),(b,c['shift']-anchor(b),a['H']/2.)]


def pair_checks(c):
    errors,warnings=[],[]
    a,b=c['tracks']
    crossed=c.get('crossed',False)
    for i,q in enumerate(physical_rows(c)):
        prefix=([u'Нижний ярус · ',u'Верхний ярус · '] if crossed else [u'Приток · ',u'Вытяжка · '])[i]
        e,w=checks(q,crossed)
        for msg in e:
            if crossed and msg.startswith((u'Вход —',u'Выход —')):
                flow,key=port_source(q,'inlet' if msg.startswith(u'Вход') else 'outlet',i)
                msg=(u'Приток',u'Вытяжка')[flow]+(u' · вход' if key=='inlet' else u' · выход')+msg[msg.index(u' —'):]
            errors.append(prefix+msg)
        warnings.extend(prefix+x for x in w)
        if i==0 and roof(q):errors.append(u'Нижний ярус · выберите торцевое или боковое присоединение.')
    if crossed:
        for i,q in enumerate((a,b)):
            prefix=(u'Приток · ',u'Вытяжка · ')[i]
            if abs(q['D']-calc_length(q['sections'],q['overlap']))>.001:
                errors.append(prefix+u'Проверьте длину по секциям.')
            if not any(s['type']==u'Вентилятор' for s in q['sections']):warnings.append(prefix+u'Нет вентилятора.')
    xa,xb=([s for s in q['sections'] if s['type']==HX] for q in (a,b))
    if len(xa)!=len(xb) or len(xa)>1:
        errors.append(u'Укажите по одному рекуператору в каждом ряду или удалите оба.')
    elif xa:
        if xa[0].get('hx',HX_KINDS[0]) not in HX_KINDS or xa[0].get('hx',HX_KINDS[0])!=xb[0].get('hx',HX_KINDS[0]):
            errors.append(u'Выберите общий тип рекуператора для двух рядов.')
        if xa[0]['len']!=xb[0]['len'] or xa[0]['qty']!=1 or xb[0]['qty']!=1:
            errors.append(u'Длина рекуператора должна совпадать, количество — 1 на ряд.')
        if a['W']!=b['W']:errors.append(u'Для общего рекуператора задайте одинаковую ширину корпусов.')
        if a['overlap'] or b['overlap']:errors.append(u'Для рекуператора напуск обоих рядов должен быть 0.')
    ra,rb=([s for s in q['sections'] if s['type']==RC] for q in (a,b))
    if len(ra)!=len(rb) or len(ra)>1:
        errors.append(u'Нужна одна общая секция рециркуляции на два ряда.')
    elif ra:
        if ra[0]['qty']!=1 or rb[0]['qty']!=1 or ra[0]['len']!=rb[0]['len'] or ra[0]['len']<100:
            errors.append(u'Рециркуляция — одна камера длиной от 100 мм на оба ряда.')
        if a['overlap'] or b['overlap'] or a['W']!=b['W']:
            errors.append(u'Для рециркуляции нужны одинаковая ширина рядов и нулевой напуск.')
        spans=[(shared_span(q,RC),dy) for q,dy,dz in layout(c)]
        if any(s is None for s,dy in spans) or abs((spans[0][0][0]+spans[0][1])-(spans[1][0][0]+spans[1][1]))>.01:
            errors.append(u'Совместите камеры рециркуляции в двух рядах. Переместите их вплотную к рекуператору.')
    if direction(a)==direction(b):errors.append(u'Задайте встречные направления притока и вытяжки.')
    return errors,warnings


def pair_params(c):
    a,b=c['tracks']
    base=dict(a,inst=c['inst'],D=c['D'],W=c['W'],H=c['H'],name=c['name'])
    pairs,warns=param_plan(base)
    pairs=[p for p in pairs if not p[0].startswith(u'db_Рама_')]
    hx=next((sec for sec in a['sections'] if sec['type']==HX),None)
    if hx:
        pairs.append((u'db_Рекуператор_Тип',HX_SYMBOLS[hx_kind(hx)],'text'))
        pairs.append((u'db_Рекуператор_Количество',1.,'num'))
    opening=recirc_opening(a)
    if opening:
        pairs.extend([(u'db_Рециркуляция_Количество',1.,'num'),
                      (u'db_Рециркуляция_Длина',shared_span(a,RC)[1]-shared_span(a,RC)[0],'len'),
                      (u'db_Рециркуляция_Ширина проёма',opening[2],'len'),
                      (u'db_Рециркуляция_Длина проёма',opening[3],'len')])
    lower,upper=physical_rows(c)
    if c.get('crossed'):
        for label,q in ((u'Нижний',lower),(u'Верхний',upper)):
            pairs.append((u'db_Длина · '+label+u' ярус',q['D'],'len'))
    keys=(u'db_Состав секций',u'db_Вход установки',u'db_Выход установки')
    pairs=[p for p in pairs if p[0] not in keys]
    for i,q in enumerate((a,b)):
        label=(u'Приток',u'Вытяжка')[i]
        subset,ww=param_plan(q)
        if i:warns.extend(ww)
        for k,val,kind in subset:
            if i==0 and k.startswith(u'db_Рама_'):
                if k==u'db_Рама_Длина':val=frame_dims(lower)[0]
                if k==u'db_Рама_Количество ножек':val=float(4*len(lower['sections']))
                pairs.append((k,val,kind))
            if k in keys:
                if c.get('crossed') and k!=keys[0]:
                    val+=u', верхний ярус' if k==keys[1] else u', нижний ярус'
                pairs.append((k+u' · '+label,val,kind))
        pairs.append((u'db_Длина · '+label,q['D'],'len'))
    return _catalog_params(c,pairs),warns


def pair_solids(c):
    parts=[]
    for row,(q,y,z) in enumerate(layout(c)):
        solids,_=solids_plan(q)
        if c.get('crossed'):
            # У пластинчатого блока нет глухой перегородки между ярусами.
            lo,hi=shared_span(q,HX)
            zmid=(1 if row==0 else -1)*(q['H']-q['wall'])/2.
            solids=[p for p in solids if not (p['role']=='body' and abs(p['c'][2]-zmid)<.001
                    and abs(p['c'][1]-(lo+hi)/2.)<.001 and abs(p['d']-q['wall'])<.001)]
        opening=recirc_opening(q)
        if opening:
            _,mid,w,l=opening
            # Проём в обеих обшивках общей перегородки.
            level=(1 if row==0 else -1)*(q['H']-q['wall'])/2.
            plate=next(p for p in solids if p['role']=='body' and abs(p['c'][2]-level)<.001 and abs(p['c'][1]-mid)<.001 and abs(p['d']-q['wall'])<.001)
            plate['holes']=[(0.,0.,w,l)]
            plate['internal']=True
            if row==0:
                z0=q['H']/2.
                depth=min(40.,min(t['H'] for t in c['tracks'])*.2)
                if depth<=max(t['wall'] for t in c['tracks']):depth=max(t['wall'] for t in c['tracks'])+1.
                frame=_box(-w/2.,mid-l/2.,z0-depth,w/2.,mid+l/2.,z0+depth)
                frame.update(role='rcInside',holes=[(0.,0.,w-8.,l-8.)])
                solids.append(frame)
                count=max(1,int(math.ceil((l-8.)/110.)))
                for j in range(count):
                    yb=mid+(l-8.)*((j+.5)/count-.5)
                    blade=_box(-w/2.+4.,yb-1.5,z0-depth+2.,w/2.-4.,yb+1.5,z0+depth-2.)
                    blade['role']='rcInside'
                    solids.append(blade)
        for item in solids:
            if 'end_key' in item:
                flow,key=port_source(q,item['end_key'],row)
                item['end_key']=key
                item['flow']=flow
            if item['role']=='pipe':
                item['flow'],item['section']=section_source(q,item['section'],row)
            item['row']=row
            for obj in [item]+([item['port']] if 'port' in item else []):
                obj['c']=offset(obj['c'],(0,y,z),1.)
            parts.append(item)
    return parts,None


def pair_marks(c):
    rows=layout(c)
    upper,uy,uz=rows[1]
    for row,(q,y,z) in enumerate(rows):
        for o,n,u,v,prims,idx in marks(q):
            pos=offset(o,(0,y,z),1.)
            if not row and n[2]>0:
                if idx<0:continue
                _,start,end=section_spans(q)[idx]
                if max(start+y,uy-upper['D']/2.)<min(end+y,uy+upper['D']/2.):continue
            yield pos,n,u,v,prims,idx
    rim=upper.get('case_profile',0.)
    opening=recirc_opening(upper)
    if opening:
        _,mid,w,length=opening
        mid+=uy
        lower=rows[0][0]
        seam=(lower['H']-upper['H'])/2.
        # Переток из верхнего ряда в нижний через заслонку.
        size=min((length-2*rim)*.70,(upper['H']-rim)*.50,(lower['H']-rim)*.50)
        primitives=_fit_prims(SYMBOLS[u'Заслонка'],size,size,0.)
        dy=size*.53
        head=size*.15
        for sign in (-1,1):
            start=(upper['H']-rim)*.56
            end=-(lower['H']-rim)*.56
            lines=[('L',0.,start,0.,dy),('L',0.,-dy,0.,end),
                   ('L',0.,end,-head,end+head),('L',0.,end,head,end+head)]
            yield ((sign*(c['W']/2.+.3),mid,seam),(sign,0,0),(0,1,0),(0,0,1),primitives+lines,-1)
        if not any(p['n'][2] and abs(p['c'][1]+uy-mid)<(shared_span(upper,RC)[1]-shared_span(upper,RC)[0]+p['h'])/2.+21 for p in ports(upper)):
            yield ((0,mid,c['H']/2.+.3),(0,0,1),(0,1,0),(-1,0,0),primitives,-1)
    if any(s['type']==HX for s in upper['sections']):
        hx=next(s for s in upper['sections'] if s['type']==HX)
        length=hx['len']-2*rim
        # Локальные оси знака: u × v — наружная нормаль на каждой грани.
        rotor=hx_kind(hx)==1
        symbol=SYMBOLS[HX_SYMBOLS[hx_kind(hx)]]
        prims=_fit_prims(symbol,length,c['H']-2*rim,.12*min(length,c['H']-2*rim))
        for sign in (-1,1):
            yield ((sign*(c['W']/2.+.3),c['shift'],0),(sign,0,0),(0,sign if rotor else 1,0),(0,0,1),prims,-1)
        if roof(upper) and any(p['n'][2] and abs(p['c'][1]+uy-c['shift'])<(length+p['h'])/2.+21 for p in ports(upper)):return
        prims=_fit_prims(symbol,length,c['W']-2*rim,.12*min(length,c['W']-2*rim))
        yield ((0,c['shift'],c['H']/2.+.3),(0,0,1),(0,1,0),(-1 if rotor else 1,0,0),prims,-1)



def breezart_6000():
    # https://breezart.ru/selahu/sheetsbd/6000_Aqua_RP_F-BC.pdf
    # Вылеты и координаты без размерных линий взяты для координации.
    def sec(ty,l,**kw):
        return dict(type=ty,qty=1,len=float(l),**kw)
    def stub(y,z,d,l=100.):
        return dict(y=float(y),z=float(z),diam=float(d),length=float(l))
    a,b=pair_track(0),pair_track(1)
    a.update(maker=u'Breezart',model=u'6000 Aqua RP F-BC',name=u'Приточно-вытяжная установка Breezart 6000 Aqua RP F-BC',breezart6000=1,current=9.9,mass=650.,power=6.5,
        frame_h=160.,frame_inset=0.,plate_straight=True,frame_kind=1,frame_profile=130.,case_profile=40.,service_sign=1)
    a['sections']=[sec(u'Фильтр',700),sec(HX,1620,hx=HX_KINDS[0]),
        sec(u'Нагрев',470,pipe_mode=1,pipes={u'Вход':stub(135,410,32),u'Выход':stub(110,585,32)}),
        sec(u'Охлаждение',470,dx=True,pipe_mode=1,pipes={u'Вход':stub(180,715,12.7),u'Выход':stub(130,345,28.575),u'Дренаж':stub(290,75,32)}),
        sec(u'Вентилятор',700)]
    b['sections']=[sec(u'Фильтр',470),sec(HX,1620,hx=HX_KINDS[0]),sec(u'Вентилятор',700)]
    for track,h in ((a,890.),(b,700.)):
        track.update(W=1250.,H=h,D=calc_length(track['sections']),wall=1.)
        for key in AIR_KEYS:track['conn'][key]=dict(kind=1,w=800.,h=500.,flex_length=150.)
    a['conn']['inlet'].update(manual=True,dv=290.,du=225.)
    a['conn']['inlet']['internal_valve']=b['conn']['outlet']['internal_valve']=True
    return pair_config(a,b)['tracks']

def _catalog_params(c,params):
    a,b=c['tracks']
    if not a.get('breezart6000'):return params
    params=[p for p in params if p[0]!=u'db_Вентилятор_Электродвигатель_Тип']
    if not _is_standard_6000(c):
        return params+[(u'db_ПВУ_Уточнить',u'Изменённая комплектация. Сверить параметры и присоединения с подбором.','text')]
    values={u'db_Фильтр1_Тип':u'Приток G4 · 800-540-300-8',u'db_Тип охладителя':u'Фреоновый',u'db_Воздухоохладитель_Тип':u'F85 · фреоновый',
        u'db_Воздухонагреватель1_Тип':u'W85 · водяной',u'db_Рекуператор_Тип':u'Пластинчатый противоточный RP',
        u'ADSK_Примечание':SERVICE_SIDES[int(service_sign(a)!=direction(a))]+u' сторона обслуживания. Корпус 3960 × 1250 × 1590 мм. На опорах 1750 мм. Привязки патрубков предварительные.'}
    params=[(k,values.get(k,val),kind) for k,val,kind in params]
    params.extend([(u'db_Фильтр2_Тип',u'Вытяжка G4 · 800-540-300-8','text'),(u'db_Фильтр2_Количество',1.,'num'),
        (u'db_ПВУ_Высота с опорами',1750.,'len'),(u'db_ПВУ_Длина с гибкими вставками',4260.,'len'),
        (u'db_ПВУ_Вентиляторы',u'Приток и вытяжка EC · 2 × 3,2 кВт · 3200 об/мин','text'),
        (u'db_ПВУ_Электропитание',u'380 В · 6,5 кВт макс. · 9,9 А макс.','text'),
        (u'db_ПВУ_Расход по карточке',u'6000 м³/ч · рабочая точка по подбору','text'),
        (u'db_ПВУ_Присоединения',u'Вода 1¼″ НР · жидкость ½″ · газ 1⅛″ · дренаж Ø32 мм','text'),
        (u'db_ПВУ_Уточнить',u'Отметки осей, вылет вставок и труб, выход дренажа, привязки опор. Сверить до монтажа.','text'),
        (u'db_ПВУ_Паспорт',u'https://breezart.ru/selahu/sheetsbd/6000_Aqua_RP_F-BC.pdf','text')])
    return params

def _is_standard_6000(c):
    if not c.get('tracks') or not c['tracks'][0].get('breezart6000'):return False
    a,b=c['tracks']
    if c.get('crossed') or a.get('frame_kind')!=1 or a['body']!=BODY_TYPES[0]:return False
    default=breezart_6000()
    for current,ref in zip((a,b),default):
        if any(current.get(k)!=ref.get(k) for k in ('maker','model','H','W','D','power','mass','current','case_profile','wall')):return False
        if current is a and any(current.get(k)!=ref.get(k) for k in ('frame_h','frame_profile')):return False
        if current.get('overlap',0.)!=0.:return False
        if any(s.get('no_drain') for s in current['sections']):return False
        if len(current['sections'])!=len(ref['sections']):return False
        for sec,original in zip(current['sections'],ref['sections']):
            if any(sec.get(k)!=original.get(k) for k in ('type','hx','len','qty','dx','pipe_mode')):return False
            for role,opt in original.get('pipes',{}).items():
                if any(sec.get('pipes',{}).get(role,{}).get(k)!=opt[k] for k in ('diam','length')):return False
        for key in AIR_KEYS:
            p=current['conn'][key]
            if p.get('flex_length',100.)!=150. or bool(p.get('internal_valve'))!=bool(ref['conn'][key].get('internal_valve')):return False
            if p.get('round') or p['kind']!=1 or p['w']!=800. or p['h']!=500. or side_of(current['conn'],key) not in CONN_SIDES[:2]:return False
    return True
