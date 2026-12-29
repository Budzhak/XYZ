# -*- coding: utf-8 -*-
"""Support loads. One row per fastening, one help target per quantity."""
from __future__ import unicode_literals
from System.Windows import Thickness, GridLength, GridUnitType, FontWeights, TextAlignment
from System.Windows.Controls import Grid, ColumnDefinition, TextBlock
from .beam_plot import _brush
from . import span_readout as v, span_help as help_ui


def _line(items,colors,tips,header=False):
    row=Grid()
    if header:
        row.Background=_brush('F1F4F2')
    for i, (val,w) in enumerate(zip(items,(1.32,1.63,1.3,1.,1.16))):
        col=ColumnDefinition()
        col.Width=GridLength(w,GridUnitType.Star)
        row.ColumnDefinitions.Add(col)
        t=TextBlock()
        t.Text=val
        t.Foreground=_brush(colors[i])
        t.FontSize=12. if header else 14.
        if i in (0,1) or header:
            t.FontWeight=FontWeights.SemiBold
        t.TextAlignment=TextAlignment.Left if i<2 else TextAlignment.Right
        t.Margin=Thickness(5,5,5,5)
        help_ui.tip(t,tips[i])
        Grid.SetColumn(t,i)
        row.Children.Add(t)
    return row


def populate(win,p,i):
    a=p['kit']['assessment']
    row=next((r for r in a['rows'] if r['index']==i),None)
    panel=win.forceRows
    panel.Children.Clear()
    win.forceTitle.Text=win.explain.Text=win.limitNote.Text=''
    if not row or not row.get('supports'):
        return
    wall=p['walls']
    win.forceTitle.Text=('Как балка Б%d нагружает '%(i+1))+('стены' if wall else 'перекрытие')+'   ·   Силы на одно крепление'
    if a['unknown'] or a['incomplete']:
        win.forceTitle.Text+='   ·   нагрузка уточняется'
    legend='Л — слева, Пр — справа. Цифра 1 у конца балки, 2 у верхнего конца тяги. Смотрите метки на изометрии и разрезе.'
    help_ui.tip(win.forceTitle,legend+' '+v.SAFETY)
    cols=('Крепление','Вырыв или прижим','Сдвиг','Общая сила','Предел вырыва') if wall else (
         'Крепление','Тяга вниз','Анкеров','Предел','Загрузка')
    limit='Сколько выдерживает крепление целиком при таком направлении нагрузки. Для стены важен и сдвиг.'
    tips=(legend,'Перпендикулярно стене. Из стены — вырыв, к стене — прижим.',
          'Вдоль стены. Показывает, с какой силой крепление стремится сдвинуться.',
          'Одно усилие по диагонали. Две его составляющие действуют одновременно.',limit) if wall else (
          legend,'Сила, с которой подвес тянет крепление из перекрытия.',v.SAFETY,limit,
          'Какую долю допустимого усилия использует подвес. Выше 100% — перегрузка.')
    panel.Children.Add(_line(cols,['45614F']*5,tips,True))
    supports=sorted(row['supports'],key=lambda t:(t['side'],t['key']))
    for t in supports:
        q=t['pull']
        bound=v.pull_limit(t,a)
        critical=bound is not None and q>bound
        color='9B2319' if critical else '8A470C' if q>1.e-10 else '205580'
        dim='172D22'
        title=v.marker(t)+'   '+v.name(t)
        if wall:
            vals=(title,v.direct(t),v.vert(t),v.force(t['total']),v.force(bound) if bound else 'уточнить' if q>1.e-10 else 'прижим' if q<0 else '—')
        else:
            vals=(title,v.direct(t),str(t['count']),v.force(bound),v.utilization(q,bound) if q>=0 else 'проверить')
        entry=_line(vals,[dim,color,dim,dim,'952D20' if critical else dim if bound else '805522'],v.cell_tips(t,a))
        panel.Children.Add(entry)
    strongest=max(supports,key=lambda t:t['pull'])
    failing=[t for t in supports if v.pull_limit(t,a) is not None and t['pull']>v.pull_limit(t,a)]
    if failing:
        t=max(failing,key=lambda t:t['pull']/v.pull_limit(t,a))
        win.explain.Text=v.marker(t)+'   ·   '+v.compare_pull(t,a)
    elif strongest['pull']>1.e-10:
        t=strongest
        win.explain.Text=v.marker(t)+'   ·   '+v.cell_tips(t,a)[1].split('\n')[0]
        if wall:
            win.explain.Text+='   '+v.cell_tips(t,a)[2].split('\n')[0]
    else:
        t=strongest
        win.explain.Text='По схеме крепления прижаты. Из-за рычага отдельный анкер всё равно может растягиваться.'
    help_ui.tip(win.explain,'\n'.join(v.cell_tips(t,a)[1:3]) if wall else v.cell_tips(t,a)[1])
    win.limitNote.Text='кг — масса груза. кгс — сила. 1 кгс ощущается как вес литра воды. '
    if wall:
        win.limitNote.Text+='С вырывом сравнивайте только силу из стены. Наведите мышь на число для пояснения.'
    else:
        win.limitNote.Text+='Сравниваем усилие вниз с пределом на весь узел.'
    if any(t['count']>1 for t in supports):
        win.limitNote.Text+=' Нагрузка на анкеры может различаться.'
    help_ui.tip(win.limitNote,v.SAFETY)
