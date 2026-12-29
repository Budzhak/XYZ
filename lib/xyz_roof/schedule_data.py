# -*- coding: utf-8 -*-
"""Снимок текущей комплектации. Источник единиц и количеств — детали эскиза."""
from __future__ import unicode_literals
if globals().get('__package__'):
    from . import assembly, hardware
else:
    import assembly, hardware

_ROLES = ('base','post','long','cross','fix')
_SHORT = {'base':'Оп.', 'long':'Б.', 'cross':'Т.'}
_NAMES = {'09386004':'Опора TSS A 480×480', '09386008':'Опора 335×180',
          '09386002':'Опора 335×335', '09374001':'Подкос L310 4F6',
          '09379004':'Заглушка 41×21', '09379005':'Заглушка 41×41',
          '09381003':'Шайба M10 D28', '09376002':'Гайка потайная TWN 41 8F M10',
          '09384003':'Болт M10×30', '09253003':'Угол 90° 38–41 4F4',
          '09253001':'Угол 90° 38–41 4F8', '09380002':'Скоба 41×41 4F5',
          '09380003':'Скоба 41×62 4F3', '09380005':'Скоба 41×124 4F3'}


def available_name(base, taken):
    """Имена видов в taken приведены к нижнему регистру, включая ведомости до 0.4.7."""
    i = 1
    while True:
        name = 'Рама Р-%02d · %s' % (i, base)
        key = name.lower()
        if key not in taken and 'кровельная ' + key not in taken:
            return name
        i += 1


def renumber(items):
    counts={}
    for p in items:
        role=p['role']
        counts[role]=counts.get(role,0)+1
        p['display_number']=counts[role]


def _ranges(numbers):
    text=[]
    start=end=None
    for v in sorted(set(numbers)):
        if start is None:start=v
        elif v!=end+1:
            text.append(str(start) if start==end else '%d–%d'%(start,end))
            start=v
        end=v
    if start is not None:text.append(str(start) if start==end else '%d–%d'%(start,end))
    return ','.join(text)


def _links(items):
    lookup=dict((p['id'],p) for p in items)
    def refs(p):
        r=p['role']
        if r=='base':return set([('base',p['display_number'])])
        if r=='post':return refs(lookup[p['pair']])
        if r in ('long','cross'):
            support=set()
            for b in items:
                if b['role']!='base':continue
                if ((r=='long' and b['y']*p['y']>0) or
                        (r=='cross' and b.get('station')==p['id'])):
                    support.update(refs(b))
            support.add((r,p['display_number']))
            return support
        out=set()
        for key in p.get('needs',()):
            out.update(refs(lookup[key]))
        # В узле стойки не приписываем крепёж противоположному концу балки.
        post=next((lookup[k] for k in p.get('needs',()) if lookup[k]['role']=='post'),None)
        if post:return refs(post)
        if any(role!='base' for role,i in out):out=set(x for x in out if x[0]!='base')
        return out
    return refs


def _sku(p,card):
    k=p['key']
    sku=assembly.SKU.get(k,k)
    if p['role'] in assembly.stockrules.LABEL:
        return assembly.stockrules.article(p,card)
    return sku if sku.isdigit() and len(sku)==8 else ''


def _row_part(p,card):
    sku=_sku(p,card)
    r=p['role']
    k=p['key']
    length=None
    if r in ('post','long','cross'):
        length=round(assembly.stockrules.cut(p),3)
        name={'long':'Балка продольная','cross':'Траверса','post':'Стойка'}[r]
        name+=' 41×%d'%(41 if r=='post' else assembly.SECTIONS[k])
    else:
        name=_NAMES.get(sku,assembly.FIX_NAMES.get(k,assembly.ROLES[r]))
    note=''
    if not sku:note='Артикул не установлен'
    elif sku=='09381003' or card and sku in card.get('unconfirmed_skus',()):note='Сверить артикул'
    elif sku=='09380003' or sku=='09380005':note='Сверить посадку'
    elif length is not None:note='Отрезок'
    src=('АТР, с. %d'%card['source_page'] if card and k==p['original'] else
         'Эскиз' if card or k!=p['original'] else 'Рама db')
    if length is not None and card:
        prefix={'post':'Стойка','long':'Продольная','cross':'Поперечная'}[r]
        if not any(z['name'].startswith(prefix) and z.get('length_mm')==length for z in card['parts']):
            src='Эскиз'
    return r,sku,name,length,src,note


def _audit(card, card_counts, model_counts):
    """Сверяем количество по артикулу. Раскрой сравнивается отдельно в строках."""
    names = dict((v['sku'], v['name']) for v in card['parts'])
    changes = []
    for sku in sorted(set(card_counts) | set(model_counts)):
        expected = card_counts.get(sku, 0)
        actual = model_counts.get(sku, 0)
        if expected != actual:
            name = _NAMES.get(sku, names.get(sku, 'Деталь')).split(' · ')[0]
            changes.append('%s · %s — в ведомости %d шт., по карте %d шт.' %
                           (name, sku or 'без артикула', actual, expected))
    if not changes:
        return []
    return ['Расхождение с картой %s · в ведомости %d шт., по карте %d шт.' %
            (card['code'], sum(model_counts.values()), sum(card_counts.values()))] + changes


def build(config,layout,selection,modified,red_beams=False):
    l,b,h,n,dx,dy,dz,turn,card=layout
    extended=assembly.extended_posts(card,h)
    modified=bool(modified or extended or config.get('omitted') or config.get('changed_section'))
    items=config['items']
    if not items:raise ValueError('Нет деталей для ведомости.')
    renumber(items)
    refs=_links(items)
    grouped={}
    order=[]
    for p in items:
        row=_row_part(p,card)
        if row not in grouped:
            grouped[row]=[0,set()]
            order.append(row)
        grouped[row][0]+=1
        grouped[row][1].update(refs(p))
    rows=[]
    card_counts={}
    model_counts={}
    for v in card['parts'] if card else ():
        card_counts[v['sku']]=card_counts.get(v['sku'],0)+v['qty']
    for group,values in grouped.items():
        sku=group[1]
        model_counts[sku]=model_counts.get(sku,0)+values[0]
    positions={}
    for row in sorted(order,key=lambda r:_ROLES.index(r[0])):
        role,sku,name,length,src,note=row
        count,links=grouped[row]
        if card and (modified or model_counts[sku]!=card_counts.get(sku)):src='Эскиз'
        parts=[]
        for r in ('long','cross','base'):
            indexes=_ranges(i for a,i in links if a==r)
            if indexes:parts.append(_SHORT[r]+' '+indexes)
        positions[row]='%02d'%(len(rows)+1)
        rows.append(dict(pos='%02d'%(len(rows)+1),name=name,sku=sku,refs=' · '.join(parts) or 'Рама',
                         qty=count,unit='шт.',length_mm=length,total_m=round(count*length/1000.,6) if length is not None else None,
                         source=src,note=note))
    drawing=[dict(p,pos=positions[_row_part(p,card)]) for p in items]
    eq=[dict(id=int(p['id']),name=p['name'] or p.get('kind',''),uid=p.get('uid','') or '') for p in selection['items']]
    eq.sort(key=lambda p:p['id'])
    key=','.join(str(p['id']) for p in eq)
    code=card['code'] if card else 'db'
    # Сравнение поштучно допустимо только при исходном составе.
    audit=_audit(card,card_counts,model_counts) if card and not modified else []
    notes=list(audit)
    if assembly.stockrules.differs(card,l,b):notes.append(assembly.stockrules.SPAN_NOTE)
    if extended:notes.append('Высота %s мм вместо %s мм. Паспортная нагрузка карты неприменима. Проверить стойки и связи.'%(assembly.mm(h),assembly.mm(card['height'])))
    elif modified:notes.append('Изменённый состав. Паспортная нагрузка карты неприменима.' if card else 'Рама db изменена. Нужен новый расчёт.')
    if config.get('omitted'):notes.append('Исключено со связанными деталями · %d.'%len(config['omitted']))
    if config.get('changed_section'):notes.append('Сечения изменены. Штатный крепёж не учтён, нужен подбор.')
    if card:
        if modified:notes.append('Основа · АТР 2020, с. %d. Количество по эскизу. Сверка с исходной картой не применяется.'%card['source_page'])
        if '09380004' in card.get('missing_models',()):
            notes.append('Скоба 41×82 09380004 и её метизы не учтены. Уточнить комплект.')
        if card['code']=='РК 1815-500':
            notes.append('Скоба 41×62 09380003 не подтверждена для балки 41×41. Скоба и болты не учтены.')
        if card['series']=='N':notes.append('Не учтены гайки двух типов и крепление к подошвам. Сверить высоту.')
        if any(r['sku']=='09381003' for r in rows):notes.append('Артикул шайбы 09381003 требует сверки.')
        if any(r['sku'] in ('09380003','09380005') for r in rows):notes.append('Проверить зазор скобы. Просвет модели меньше сечения на 1 мм.')
        if card['series']!='H':notes.append('Метизы по узлам эскиза. Сверить с АТР.')
    else:notes.append('Крепление верхних траверс и метизы отдельно не заданы.')
    if any(v.startswith(('Пропущен','Не прочитан')) for v in selection.get('warnings',())):
        notes.append('Часть выделенных элементов пропущена.')
    if any(not r['sku'] for r in rows):notes.append('Не все артикулы определены. Проверить длины заготовок.')
    notes.append('Раскрой по эскизу. Длина заготовки до 6000 мм не определяет допустимый пролёт. Сверить с производителем.')
    return dict(schema=1,red_beams=bool(red_beams),key=key,title='Рама · '+code, card=code,series=card['series'] if card else 'db',
                dimensions_mm=[l,b,h],shift_mm=[dx,dy,dz],turn_deg=turn,equipment=eq,modified=bool(modified),
                preliminary=True,notes=notes,rows=rows,drawing=drawing,quantity_warning=audit[0] if audit else '')
