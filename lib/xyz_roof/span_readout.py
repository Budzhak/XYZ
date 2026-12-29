# -*- coding: utf-8 -*-
"""Plain-language summary of the forces on the substrate. Values stored in kN."""
from __future__ import unicode_literals
import math

KN_PER_KGF = 0.00980665
UNIT_SOURCE = 'https://www.nist.gov/pml/special-publication-811/nist-guide-si-appendix-b-conversion-factors/nist-guide-si-appendix-b9'
ANCHOR_SOURCE = 'https://meganorm.ru/mega_doc/norm/pravila/0/sp_513_1325800_2022_svod_pravil_ankernye_krepleniya_k_betonu.html'
UNITS = '1 кгс — сила, с которой груз массой 1 кг тянет вниз. 1 кН ≈ 102 кгс. Стрелки показывают направление действия на основание.'
SAFETY = ('Усилия даны на узел целиком. Между анкерами они могут распределяться неравномерно. '
          'Для подбора нужны марка анкера, материал и толщина основания, заделка, шаг, отступы от кромок и плечо нагрузки. '
          'Вырыв проверяют вместе со сдвигом.')
TITLES = {'wall':'Балка','brace':'Тяга','slab':'Подвес'}
SIDE = ('слева','справа')


def fmt(v,n=1):
    if v is None:
        return '—'
    return ('%.*f'%(n,v)).rstrip('0').rstrip('.').replace('.',',') if n else '%.0f'%v


def kgf(kn):
    if kn is None:
        return '—'
    if 1.e-10 < abs(kn) < .05*KN_PER_KGF:
        return '<0,1'
    return fmt(abs(kn)/KN_PER_KGF)


def mass(v):
    if v is None:
        return 'не задана'
    return fmt(v,2)+' кг'


def cap_fmt(cap):
    return fmt(math.floor(cap*10.)/10.)


def readable(name):
    import re
    return re.sub(r'П(\d+) · ', r'подвес \1 · ', name)


def summary(a):
    kg,cap = a['kg'],a.get('capacity')
    if cap is not None:
        return 'На раме %s   ·   Предел всей рамы ≈ %s кг'%(mass(kg),cap_fmt(cap))
    return ('Известная часть нагрузки ' if a['unknown'] else 'На раме ≈ ')+mass(kg)


def distribution(a):
    return ('Рама с крепежом ≈ %s. Её вес уже учтён. При подборе меняем массу всех грузов '
            'в одной пропорции, сохраняя их места.')%mass(a['frame_kg'])


def benchmark(a):
    if a.get('screened') is not None and a.get('capacity') is None:
        return ('Если увеличить груз до ≈ %s кг, первой из проверенных деталей достигнет предела %s. '
                'Крепления и другие непроверенные узлы могут не выдержать и меньший груз. '
                'Это ориентир для сравнения схем.')%(cap_fmt(a['screened']),readable(a['screened_by']))
    return ''


def reason(a):
    if a['capacity'] is not None:
        delta = a['capacity']-a['kg']
        if delta < 0:
            reserve = 'Сверх предела ≈ %s кг'%fmt(math.ceil(-delta*10.)/10.)
        else:
            reserve = 'Запас при тех же местах подвесов ≈ %s кг'%fmt(math.floor(delta*10.)/10.)
        return reserve+'   ·   Предел задаёт '+readable(a.get('limiting') or a['short'].split(' · ')[0])
    if a['state']=='partial':
        if a['title']=='Проверьте основание креплений':
            return a['advice']
        gaps=[]
        if a['incomplete']:
            gaps.append('«Масса» — сверить вес и стыки в %d строках'%len(a['incomplete']))
        if a['missing']:
            gaps.append('«Расчёт» — ввести пределы (%d)'%len(a['missing']))
        if gaps:
            return 'Для проверки всей рамы   ·   '+'   ·   '.join(gaps)
    return a['advice'] or a['kg_info']


def title(a):
    if a.get('capacity') is not None:
        return ('Проходит' if a['state']=='pass' else 'Не проходит')+'   ·   '+summary(a)
    if a['state']=='partial':
        if a.get('screened') is not None:
            return 'На раме ≈ '+mass(a['kg'])+'   ·   Проверена часть узлов   ·   '+worst_label(a)
        return summary(a)+'   ·   '+a['title']
    return a['title']


def force(kn):
    return kgf(kn)+' кгс' if kn is not None else '—'


def direction(t):
    if t['key']=='slab':
        return 'вниз из плиты' if t['pull']>=0 else 'к плите'
    if abs(t['pull'])<1.e-10:
        return 'без отрыва'
    return 'из стены' if t['pull']>0 else 'к стене'


def pull_limit(t,a):
    key=t['key']
    return a['limits'].get('slab' if key=='slab' else key+'_pull')


def marker(t):
    return ('Л','Пр')[t['side']]+('2' if t['key']=='brace' else '1')


def name(t):
    return TITLES[t['key']]+' '+SIDE[t['side']]


def horizontal(t):
    if t['key']=='slab':
        return '↓' if t['down']>=0 else '↑'
    if abs(t['pull'])<1.e-10:
        return ''
    return '→' if (t['side']==0)==(t['pull']>0) else '←'


def direct(t):
    return (horizontal(t)+' '+force(t['pull'])+' '+direction(t)).strip()


def vert(t):
    return ('↓ %s вниз' if t['down']>=0 else '↑ %s вверх')%force(t['down'])


def utilization(actual,limit):
    if limit is None:
        return 'нет данных'
    if actual>limit:
        return 'выше предела'
    if actual>=.999*limit and actual<limit:
        return '<100%'
    return fmt(100.*actual/limit)+'%'


def pull_text(t,a):
    val=pull_limit(t,a)
    if val is None:
        return 'не задан'
    return kgf(val)+' кгс'


def support_report(row,a):
    out=[]
    for t in row.get('supports',[]):
        s='Б%d · %s · %s · анкеров %d   /   '%(row['index']+1,marker(t),name(t),t['count'])
        s+=direct(t)
        if t['key']!='slab':
            s+='   ·   '+vert(t)+'   ·   вместе '+force(t['total'])
        s+='   /   предел на вырыв '+pull_text(t,a)
        out.append(s)
    return out


def simple_peak(q):
    if q['key']=='uplift':
        return 'Балка приподнимается над опорой. Проверьте удержание.'
    if q['unit']=='кН':
        val,limit,unit=kgf(q['actual']),kgf(q['bound']),'кгс'
    else:
        val,limit,unit=fmt(q['actual'],3),fmt(q['bound'],3),q['unit']
    return '%s   ·   %s %s из %s %s   ·   %s'%(readable(q['name']),val,unit,limit,unit,utilization(q['actual'],q['bound']))

def worst_label(a):
    rows=a['rows']
    if not rows:
        return 'Проверьте опоры'
    q=max(rows,key=lambda r:r['peak']['ratio'])['peak']
    beams=['Б%d'%(r['index']+1) for r in rows if abs(q['ratio']-r['peak']['ratio'])<1.e-7]
    tag=', '.join(beams[:3])+(' и ещё %d'%(len(beams)-3) if len(beams)>3 else '')
    if q['key']=='uplift':
        return tag+' · отрыв балки'
    return tag+' · '+readable(q['name'])+' · '+utilization(q['actual'],q['bound'])


def compare_pull(t,a):
    force_in = t['pull']
    b=pull_limit(t,a)
    if b is None:
        return 'Уточните предел при этой нагрузке у производителя крепления.'
    if force_in<0:
        return 'Здесь крепление прижато к основанию. Проверьте сдвиг и действие рычага на анкеры.'
    if force_in>b:
        return 'На вырыв %s при пределе %s. Превышение %s.'%(force(force_in),force(b),force(force_in-b))
    return 'На вырыв %s из %s. До предела %s.'%(force(force_in),force(b),force(b-force_in))


def cell_tips(t,a):
    wall=t['key']!='slab'
    node='%s · %s. Анкеров в креплении — %d.'%(marker(t),name(t),t['count'])
    count='Усилие показано на всё крепление. При разном положении анкеров силы на них различаются.'
    pull=t['pull']
    if abs(pull)<1.e-10:
        first='В этой схеме нет силы на вырыв.'
    elif pull>0:
        first='Крепление тянет %s с силой %s.'%(direction(t),force(pull))
    else:
        first='Рама прижимает крепление %s с силой %s.'%(direction(t),force(pull))
    first+='\n'+force(pull)+' ≈ '+fmt(abs(pull),4)+' кН. '+compare_pull(t,a)
    bound=pull_limit(t,a)
    lim=compare_pull(t,a)+'\n'
    if wall:
        lim+='Предел сравниваем с силой из стены при одновременном сдвиге. Его нельзя получить из одного общего предела узла.'
        down='Вдоль стены действует сила %s %s.'%(force(t['down']),'вниз' if t['down']>=0 else 'вверх')
        down+='\nЭто сдвиг. При подборе проверьте его одновременно с вырывом.'
        resultant='Общая сила на крепление %s.\nДве силы направлены под прямым углом. Общая сила — диагональ прямоугольника со сторонами %s и %s. Для проверки вырыва нужна только первая составляющая.'%(force(t['total']),force(pull),force(t['down']))
        return (node+' '+count,first,down,resultant,lim)
    usage='Доля разрешённой нагрузки. 100% — предел.' if bound is not None else 'Чтобы вычислить процент, укажите допустимое усилие на узел крепления к плите.'
    return (node,first,count,lim+'Сравниваем с допустимой силой на крепление к плите.',usage)
