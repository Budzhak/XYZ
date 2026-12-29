# -*- coding: utf-8 -*-
"""Manufacturing enquiry for one suspended assembly. No model writes or network."""
from __future__ import unicode_literals
from . import span_assessment as check, span_catalog, span_readout as v


def _distance(value):
    return v.fmt(value,1) if value is not None else '—'


def prepare(kit,mark,plan=None):
    a=kit['assessment']
    span_catalog.validate(kit)
    notes=[v.distribution(a),v.UNITS,v.SAFETY,
           'Принята вертикальная статическая нагрузка, шарнирные опоры, тяги только на растяжение. '
           'Ориентиры эскиза 160 МПа и L/200. Нужна проверка устойчивости, эксцентриситета, вибраций и сочетаний.',
           'Числа в графе «Предел» введены для узла в сборе или взяты для конкретной детали. '
           'Предел скобы не определяет прочность стены и анкера.']
    if v.benchmark(a):
        notes.append(v.benchmark(a))
    if not plan:
        notes.append('Снимок состава и расчёта на момент формирования. Перед согласованием сверьте изменения модели.')
    for msg in a.get('issues',[])+kit.get('blocked',[]):
        if msg not in notes:
            notes.append(msg)
    if a.get('anchor_count'):
        notes.append('Проверено осей анкеров — %d. В модели по оси есть 80 мм основания. Материал и прочность требуют проверки.'%a['anchor_count'])
    summary=[('На раме',('известно ' if a['unknown'] else '≈ ')+v.mass(a['kg'])),
             ('Предел всей рамы',('≈ '+v.cap_fmt(a['capacity'])+' кг') if a.get('capacity') is not None else 'на проверку'),
             ('Рама с крепежом','≈ '+v.mass(a['frame_kg'])),('Пролёт',_distance(a['span'])+' мм'),
             ('Балки',str(len(kit['ground']))+' шт. · '+a['profile']),
             ('Вне каталожного списка',str(len(kit['unverified']))+' поз.')]
    questions=['Какая масса оборудования и трассы допустима при этих точках подвеса и указанном распределении веса?',
               'Какие тип и артикул крепежа, основание, глубина заделки и расстояния до кромок требуются для каждого узла?',
               'Какой предел вырыва каждого крепления при одновременном сдвиге с учётом момента от выноса? Укажите наиболее нагруженный анкер в группе.',
               'Подтвердите состав, замените эскизные позиции каталожными изделиями и дайте полный перечень для заказа.']
    if a['state'] in ('layout','fail','unknown'):
        questions.insert(0,'Предложите исправленную схему и опишите необходимые изменения до заказа.')
    tables=[]
    spans,connections,points=[],[],[]
    for row in a['rows']:
        b='Б%d'%(row['index']+1)
        spans.append([b,_distance(row.get('s')),_distance(row.get('z')),v.fmt(row['kg'],2),
                      _distance(row.get('reach')),_distance(row.get('rise')),v.fmt(row.get('sag'),3),
                      v.simple_peak(row['peak'])])
        for item,x,z,kg in row.get('points',[]):
            points.append([b,item,_distance(x),_distance(z),v.fmt(kg,2) if kg is not None else 'уточнить'])
        for t in row.get('supports',[]):
            connections.append([b+' · '+v.marker(t),v.name(t),str(t['count']) or '—',
                                v.direct(t),v.vert(t) if a['walls'] else '—',
                                v.force(t['total']),v.pull_text(t,a)])
    if not connections:
        notes.append('В снимке нет усилий на крепления. Требуется повторный расчёт по выделению.')
    notes.append('Размеры в мм. S вдоль трассы, X от левой опоры к правой, Z по высоте. Показаны силы на узлы со стороны рамы.')
    if spans:
        tables.append(('Раскладка балок и текущая нагрузка',['Балка','S','Z оси','Участок, кг','Вылет тяги','Подъём тяги','Прогиб','Определяющая проверка'],spans))
    if connections:
        cols=['Узел','Крепление','Анкеров','Поперёк стены' if a['walls'] else 'Из плиты','Вдоль стены','Вместе','Предел вырыва']
        tables.append(('Усилия на основание с оборудованием, кгс на узел',cols,connections))
        empty=[]
        for row in a['rows']:
            for t in row.get('empty_supports',[]):
                empty.append(['Б%d · %s'%(row['index']+1,v.marker(t)),v.name(t),str(t['count']),v.direct(t),
                              v.vert(t) if a['walls'] else '—',v.force(t['total']),v.pull_text(t,a)])
        if empty:
            tables.append(('До навески оборудования, кгс на узел',cols,empty))
    if points:
        tables.append(('Где подвешена нагрузка',['Балка','Элемент','X','Z','На точку, кг'],points))
    req=[]
    for key,label,description in check.RATINGS+check.PULL:
        peaks=[(q['actual'],r['index'],q['name']) for r in a['rows'] for q in r['checks'] if q['key']==key]
        if peaks:
            maximum,index,how=max(peaks)
            limit=a['limits'].get(key)
            req.append([label,'Б%d · %s'%(index+1,how),v.kgf(maximum),v.fmt(maximum,4),
                        v.fmt(limit,4) if limit else 'уточнить',description])
    if req:
        tables.append(('Проверка соединений и среза',['Проверка','Узел','Сила, кгс','Сила, кН','Предел, кН','Что подтвердить'],req))
    bom=[]
    for rec in kit['rows']:
        bom.append([rec['pos'],rec['name'],str(rec['qty']),_distance(rec.get('length') or None),
                    v.fmt(rec['kg'],3),rec.get('reason') or rec.get('sku') or 'подобрать'])
    if bom:
        tables.append(('Все детали эскиза, включая требующие подбора',['Поз.','Наименование','Шт.','Длина в эскизе','Всего, кг','Артикул или вопрос'],bom))
    cuts=[[c['batch'],' · '.join('%s × %d мм'%(p['node'],p['mm']) for p in c['cuts']),str(c['remain'])] for c in kit['cut_plan']]
    if cuts:
        tables.append(('Предварительный раскрой с округлением заготовок вверх до 5 мм',['Артикул и заготовка','Узел и заготовка детали','Остаток, мм'],cuts))
    return dict(mark=mark,title='Подвес между стенами' if a['walls'] else 'Подвес к перекрытию',
                status=v.title(a)+'  ·  '+v.reason(a),summary=summary,notes=notes,
                questions=questions,tables=tables,
                order=[(r['sku'],r['name'],r['qty'],'шт.') for r in kit['order']],
                sources=[r['url'] for r in kit['order']]+[span_catalog.PDF,v.ANCHOR_SOURCE,v.UNIT_SOURCE])


def visuals(kit,plan=None):
    from System.Windows.Controls import Canvas
    from System.Windows import Size,Rect
    from System.Windows.Media import Brushes
    from . import span_plot,span_assembly_view,beam_plot
    i=kit['assessment']['index']
    shots=[]
    def capture(label,x,y,draw,*args):
        c=Canvas()
        c.Width,c.Height=x,y
        c.Background=Brushes.White
        draw(c,*args)
        c.Measure(Size(x,y))
        c.Arrange(Rect(0.,0.,x,y))
        c.UpdateLayout()
        shots.append((label,c))
    if plan:
        from . import span_iso
        capture('Изометрия всей рамы',span_iso.W,span_iso.H,span_iso.draw,plan,i)
        capture('План. Расположение балок',720,305,span_plot.draw,plan,i,'plan',None)
        capture('Разрез по балке Б%d'%(i+1),720,305,span_plot.draw,plan,i,'section',None)
    if kit['parts']:
        for exploded,what in [(False,'Сборка'),(True,'Взрыв-схема')]:
            capture(what+' · Б%d'%(i+1),760,410,span_assembly_view.draw,kit,i,exploded,None,None)
    if plan and plan['beams'][i]['result']:
        capture('Эпюры · Б%d'%(i+1),720,435,beam_plot.draw,plan['beams'][i]['result'])
    return shots


def save(owner,kit,mark,plan=None):
    from System.Windows import MessageBox
    try:
        from . import frame_request
        path=frame_request.save(owner,prepare(kit,mark,plan),visuals(kit,plan))
        if path:
            MessageBox.Show(owner,'Запрос сохранён на компьютере.\n'+path,'Рама · Без отправки')
    except Exception as exc:
        MessageBox.Show(owner,'Не удалось подготовить запрос. '+unicode(exc),'Рама')