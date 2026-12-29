# -*- coding: utf-8 -*-
"""Static screening of a suspended assembly. No Revit or WPF dependencies."""
from __future__ import unicode_literals
import math
from . import span_forces, span_readout as view
from . import span_catalog as cat, span_lower, beam_loads as loads

# Entries are admissible loads on complete assemblies, not ultimate loads,
# bolt counts or a sum of individual anchor catalogue values.
RATINGS = (
    ('wall','Торец балки у стены','Фланец, крепёж и основание при совместном действии горизонтальной и вертикальной реакций.'),
    ('brace','Крепление наклонной тяги','Оба конца тяги, включая паз, резьбу, анкер и стену. Меньший предел для фактического угла.'),
    ('slab','Подвес к перекрытию','Крепление на одном конце балки, включая анкерную группу, плиту и заделку.'),
    ('rod','Узел одной нижней шпильки','Крепления обоих концов М10 и сцепление с профилем.'),
    ('pad','Планка оборудования','Одна планка с креплением к корпусу и подвесам при данном шаге и нагрузке.'),
    ('clamp','Хомут с креплением','Один подвес круглого канала вместе со стыком хомута и креплением.'),
    ('cross','Нижняя траверса по срезу','Предел поперечной силы для траверсы 41×41 при фактической схеме нагружения.'),
    ('shear','Верхняя балка по срезу','Предел поперечной силы для выбранного профиля с учётом перфорации и изгиба.'),
)
# Direction-specific limits are supplemental. The overall assembly rating
# must already allow the simultaneous shear and tension for this load case.
PULL = (
    ('wall_pull','Вырыв у торца балки','На один узел со всеми анкерами при действующем сдвиге.'),
    ('brace_pull','Вырыв у верха тяги','На крепление одной тяги в стене при действующем сдвиге.'),
)
LABEL = dict((k,n) for k,n,h in RATINGS+PULL)


def _fmt(f, places=3):
    return ('%.*f'%(places, f)).rstrip('0').rstrip('.').replace('.',',')


def _pct(r):
    if 1.<r<1.001:
        return '>100%'
    if .999<r<1.:
        return '<100%'
    return _fmt(100.*r,1)+'%'


def _entry(key, name, actual, bound, unit='кН'):
    if math.isnan(actual) or math.isinf(actual) or actual<0.:
        raise ValueError('Некорректное усилие в узле '+name)
    return dict(key=key,name=name,actual=actual,bound=bound,unit=unit,
                ratio=None if bound is None else actual/bound)


def _one(plan,i):
    b = plan['beams'][i]
    lower = span_lower.prepare(plan,i)
    # Separate the mass borne directly by the upper tie anchorage from
    # the material on the wall seat. Both belong to kit.ground.
    tie_kg = [0.,0.]
    plates = [False,False]
    for part in plan['kit']['parts']:
        if part['beam']!=i or part['sources']:
            continue
        j = 0 if ' · Слева' in part['node'] else 1
        if ' · Тяга' in part['node']:
            tie_kg[j] += part['kg']*(1.-sum(v for x,v in part['bearing']))
        if part.get('sku')==cat.CEILING:
            plates[j] = True
    return dict(lower=lower, tie_kg=tie_kg, plates=plates, beam=b, index=i)


def _checks(plan, ctx, r, factor, limits):
    span = plan['span']
    yield _entry('stress','Балка · напряжение',r['stress_mpa'],160.,'МПа')
    yield _entry('sag','Балка · прогиб',r['max_abs_deflection_mm'],span/200.,'мм')
    yield _entry('shear','Балка · срез',r['max_abs_q_kn'],limits.get('shear'))
    for side, label in enumerate(('слева','справа')):
        fx, fy = r['end_reactions_kn'][side]
        if fy < -1.e-8:
            # Supports in this model may not rely on hold-down.
            yield _entry('uplift','Подъём конца балки '+label,-fy,1.e-8)
        permanent = r['at_support_kg'][side]*loads.G
        top_g = ctx['tie_kg'][side]*loads.G
        if plan['walls']:
            yield _entry('wall','Узел у стены '+label, math.hypot(fx,fy+permanent-top_g),limits.get('wall'))
            sign = 1. if side else -1.
            if 'wall_pull' in limits:
                yield _entry('wall_pull','Вырыв у торца '+label,max(0.,sign*fx),limits['wall_pull'])
            if not (r['left'] if side==0 else r['right']):
                continue
            t = r['tie_kn'][side]
            hx, vy = r['upper_reactions_kn'][side]
            if 'brace_pull' in limits:
                yield _entry('brace_pull','Вырыв у тяги '+label,max(0.,sign*hx),limits['brace_pull'])
            yield _entry('tie','Тяга '+label+' · растяжение',t*1000./r['tie_mm2'],160.,'МПа')
            if plan['catalog_tie']:
                yield _entry('bracket','Скоба 45° '+label,t,cat.BRACKET_LIMIT)
            yield _entry('brace','Крепления тяги '+label,max(t,math.hypot(hx,vy+top_g)),limits.get('brace'))
        else:
            # Include all fastener mass at this end as a conservative allowance.
            vertical = max(0.,fy)+permanent
            if ctx['plates'][side]:
                yield _entry('plate','Пластина М10 '+label,vertical,cat.PLATE_LIMIT)
            yield _entry('upper','Верхняя шпилька '+label,vertical*1000./cat.M10_AREA,160.,'МПа')
            yield _entry('slab','Узел у плиты '+label,vertical,limits.get('slab'))
    for key, name, value in span_lower.evaluate(ctx['lower'],factor):
        if key=='stress':
            yield _entry(key,name,value,160.,'МПа')
        elif key=='sag':
            yield _entry(key,name,value*1000.,5.,'мм/м')
        else:
            if key=='rod':
                yield _entry('thread',name+' · растяжение',value*1000./cat.M10_AREA,160.,'МПа')
            yield _entry(key,name,value,limits.get(key))


def _line(q):
    if q['key']=='uplift':
        return q['name']+' · '+_fmt(q['actual'],6)+' кН вверх'
    digits = 3
    if q['bound'] and q['actual']!=q['bound'] and _fmt(q['actual'])==_fmt(q['bound']):
        digits = 6
    demand = _fmt(q['actual'],digits)
    if q['bound'] is None:
        return q['name']+' · '+demand+' '+q['unit']+' · нужен предел'
    return '%s · %s из %s %s · %s'%(q['name'],demand,_fmt(q['bound'],digits),q['unit'],_pct(q['ratio']))


def _peak(checks):
    return max((q for q in checks if q['bound'] is not None),key=lambda q:q['ratio'])


def _capacity(plan,ctxs,limits,passes):
    """First limit of the system, with all selected loads changing in proportion."""
    from .span_auto import _solve
    if not plan['kg']:
        return None
    def over(f):
        for ctx in ctxs:
            result = _solve(plan,ctx['beam'],f)
            if any(c['bound'] is not None and c['actual']>c['bound']
                   for c in _checks(plan,ctx,result,f,limits)):
                return True
        return False
    if over(0.):
        return None
    lo, hi = 0., 1.
    if passes:
        lo, hi = 1., 2.
        while not over(hi):
            lo,hi = hi,hi*2.
            if hi>1.e6:
                return None
    for _ in range(17):
        mid = .5*(lo+hi)
        if over(mid):
            hi = mid
        else:
            lo = mid
    return lo*plan['kg']


def _hint(k):
    if k in ('sag','stress','shear','cross'):
        return 'Увеличьте сечение или уменьшите пролёт.'
    if k in ('tie','bracket','brace','uplift'):
        return 'Измените вылет тяги или схему опор.'
    if k in ('slab','wall','plate','upper','wall_pull','brace_pull'):
        return 'Разгрузите опору или подберите другой узел крепления.'
    return 'Измените шаг подвесов или усилите нижний узел.'


def assess(plan, ratings=None):
    """Return only serializable results. An unknown check never authorizes a pass."""
    from .span_auto import _solve
    limits = {}
    for key, raw in (ratings or {}).items():
        if key not in LABEL:
            raise ValueError('Неизвестный вид крепления.')
        if raw is not None and ('%s'%raw).strip():
            limits[key] = loads.number(raw,LABEL[key])
    kit = plan['kit']
    layout = list(plan.get('layout',plan['blocked']))
    incomplete = list(kit['incomplete'])
    unknown = list(plan['unknown'])
    ctxs, rows, issues, missing = [], [], [], {}
    for i,b in enumerate(plan['beams']):
        r = b['result']
        if not r:
            issues.append('Б%d · нет расчётной схемы.'%(i+1))
            continue
        ctx = _one(plan,i)
        ctxs.append(ctx)
        issues.extend('Б%d · %s'%(i+1,t) for t in ctx['lower']['issues'])
        checks = list(_checks(plan,ctx,r,1.,limits))
        # Service load can stabilise an otherwise lifting beam. Keep the
        # empty frame as a separate case, including all fixed hardware.
        empty = _solve(plan,b,0.)
        live = dict(((t['key'],t['name']),t['actual']) for t in checks)
        for t in _checks(plan,ctx,empty,0.,limits):
            if t['actual']>live.get((t['key'],t['name']),0.)+1.e-9:
                t['name'] += ' · без оборудования'
                checks.append(t)
        for q in checks:
            if q['bound'] is None:
                key = q['key']
                if key not in missing or q['actual']>missing[key]['actual']:
                    missing[key] = dict(actual=q['actual'],index=i,name=q['name'])
        worst = _peak(checks)
        rows.append(dict(index=i,checks=checks,peak=worst,
                         supports=span_forces.forces(plan,i,ctx,r),
                         empty_supports=span_forces.forces(plan,i,ctx,empty),
                         s=b['s'],z=b['z'],sag=r['max_abs_deflection_mm'],
                         reach=b['reach'] if r['left'] or r['right'] else None,
                         rise=b['rise'] if r['left'] or r['right'] else None,
                         points=[(pt['name'],pt['x'],pt['z'],pt['kg']) for pt in b['points']],
                         kg=r['payload_kn']/loads.G,ends=r['end_reactions_kn'],ties=r['tie_kn']))
    if unknown:
        issues.insert(0,'Не хватает массы для ID '+', '.join(unknown)+'.')
    if incomplete:
        issues.append('Уточните массу и стыки, ID '+', '.join(incomplete)+'.')
    if plan['review']:
        issues.append('Проверьте исходные данные на вкладке «Масса». Строк — %d.'%len(plan['review']))
    issues.extend(plan['site'].get('notes',[]))
    issues.extend(plan['site'].get('anchor_notes',[]))
    if plan['site'].get('anchors_probed') is False and not layout:
        issues.append('Уточните попадание анкеров в основание.')
    worst = max(rows,key=lambda a:a['peak']['ratio']) if rows else None
    peak = worst['peak'] if worst else None
    failed = bool(peak and peak['ratio']>1.)
    same = [v['index']+1 for v in rows if v['peak']['name']==peak['name']
            and abs(v['peak']['ratio']-peak['ratio'])<1.e-7]
    leading = ', '.join('Б%d'%j for j in same[:3])
    if len(same)>3:
        leading += ' и ещё %d'%(len(same)-3)
    short = leading+' · '+_line(peak) if worst else ''
    if failed:
        state, title = 'fail','Не проходит по расчёту'
        advice = _hint(peak['key'])
    elif layout:
        state, title, advice = 'layout','Проверьте компоновку',layout[0]
    elif unknown or not rows or any(c['lower']['issues'] for c in ctxs):
        state, title = 'unknown','Недостаточно данных'
        advice = issues[0] if issues else 'Не удалось рассчитать все балки.'
    elif plan['site'].get('anchor_notes'):
        state, title = 'partial','Проверьте основание креплений'
        advice = plan['site']['anchor_notes'][0]
    elif incomplete:
        state, title = 'partial','Уточните массу и соединения'
        advice = 'Проверьте строки на вкладке «Масса» (%d).'%len(incomplete)
    elif missing or issues:
        state, title = 'partial','Требуется проверка узлов и исходных данных'
        advice = issues[0] if issues else ''
    else:
        state, title, advice = 'pass','Рама проходит по заданным условиям',''
    if missing and state=='partial' and not plan['site'].get('anchor_notes'):
        advice = (advice+' ' if advice else '')+'Задайте пределы в «Расчёте».'
    # The indicated ceiling applies ONLY to the enumerated checks. No tonnage
    # extrapolation for incomplete quantities, missing axes or a geometric clash.
    capacity = screened = None
    # A comparison point for the known checks, never a rated payload for
    # the assembly. It only has meaning for a complete load path and a
    # nonzero mass for every item. Missing ratings still block a pass.
    ready = not (layout or unknown or any(c['lower']['issues'] for c in ctxs)
                 or plan['site'].get('anchor_notes') or plan['site'].get('anchors_probed') is False)
    if ready and len(ctxs)==len(plan['beams']) and rows:
        ctxs.sort(key=lambda c:0 if c['beam'] is plan['beams'][worst['index']] else 1)
        if 'без оборудования' not in peak['name'] and peak['key']!='uplift':
            screened = _capacity(plan,ctxs,limits,not failed)
            if not (incomplete or issues or missing):
                capacity = screened
    limiting = screened_by = None
    if screened is not None:
        # The part nearest its limit now need not govern at the limit.
        f = screened/plan['kg']
        last = [(c['index'],_peak(_checks(plan,c,_solve(plan,c['beam'],f),f,limits))) for c in ctxs]
        idx,q = max(last,key=lambda u:u[1]['ratio'])
        screened_by = 'Б%d · %s'%(idx+1,q['name'])
    if capacity is not None:
        limiting = screened_by
        kg_info = 'На всей раме %s кг · расчётный предел всей рамы ≈ %s кг'%(_fmt(plan['kg'],2),view.cap_fmt(capacity))
        advice = (advice+' ' if advice else '')+kg_info
    elif failed:
        kg_info = 'Сначала устраните превышение и проверьте исходные данные.'
    elif missing:
        kg_info = 'Для предела в кг нужны все массы и допустимые нагрузки на узлы.'
    else:
        kg_info = 'Для предела в кг проверьте схему и исходные нагрузки.'
    return dict(state=state,screened=screened,screened_by=screened_by,limiting=limiting,title=title,short=short,advice=advice,capacity=capacity,kg_info=kg_info,
                index=worst['index'] if worst else 0,missing=missing,issues=layout+issues,rows=rows,
                limits=limits,kg=plan['kg'],frame_kg=kit['kg'],span=plan['span'],unknown=unknown,
                anchor_count=sum(1 for p in kit['parts'] if p['kind']=='anchor') if plan['site'].get('anchors_probed') and not plan['site'].get('anchor_notes') else 0,
                totals=[(row['id'],row['est_kg']) for row in plan['rows'] if row.get('total_override')],
                profile=loads.PROFILES[plan['profile']][0],walls=plan['walls'],incomplete=incomplete)


def report(d):
    lines = [d['title'],d['short'],d['advice'],'',
             '%s · %s · пролёт %s мм'%('Между стенами' if d['walls'] else 'К перекрытию',d['profile'],_fmt(d['span'])),
             'Участок %s%s кг   +   рама с крепежом ≈ %s кг'%('известно ' if d['unknown'] else '≈ ',_fmt(d['kg'],2),_fmt(d['frame_kg'],2))]
    if d['kg_info'] not in d['advice']:
        lines.append(d['kg_info'])
    if any('supports' in r for r in d['rows']):
        lines.extend(['','КАК ЧИТАТЬ РАСЧЁТ',view.summary(d),view.reason(d),
                      view.distribution(d),view.benchmark(d),view.UNITS,view.SAFETY,
                      'Б — балка. Л и Пр — слева и справа. 1 — конец балки, 2 — верх тяги. П — подвес под балкой.',
                      'Сначала показана рама с оборудованием, далее учитываем и монтаж без него.'])
        for row in d['rows']:
            lines.extend(view.support_report(row,d))
    else:
        lines.append('Архивный снимок без разбивки по узлам. Для неё пересчитайте эскиз.')
    if d.get('anchor_count'):
        lines.append('Проверено осей анкеров — %d. Для каждой найден непрерывный участок 80 мм в теле основания. Это проверка геометрии.'%d['anchor_count'])
    if d['issues']:
        lines.extend(['','ИСХОДНЫЕ ДАННЫЕ']+d['issues'])
    if d.get('totals'):
        lines.extend(['','МАССЫ С ДОЛЕЙ СТЫКОВ, ВВЕДЁННЫЕ ВРУЧНУЮ']+[
                     'ID %s · %s кг'%(key,_fmt(mass)) for key,mass in d['totals']])
    if d['limits']:
        lines.extend(['','ВВЕДЁННЫЕ ПРЕДЕЛЫ ДЛЯ ДАННОЙ СХЕМЫ'])
        for key,label,hint in RATINGS+PULL:
            if key in d['limits']:
                lines.append('%s · %s кН'%(label,_fmt(d['limits'][key],6)))
    if d['missing']:
        lines.extend(['','ДЛЯ КАКИХ УЗЛОВ НУЖНЫ ДОПУСТИМЫЕ НАГРУЗКИ','Ниже действующие усилия. Пределы задайте на вкладке «Расчёт».'])
        for key,label,hint in RATINGS+PULL:
            m = d['missing'].get(key)
            if m:
                lines.append('Б%d · %s · %s кН'%(m['index']+1,m['name'],_fmt(m['actual'])))
    lines.extend(['','ИСХОДНЫЕ УСЛОВИЯ',
        'Сравнение вариантов по вертикальной статической нагрузке. Балки шарнирные, тяги только на растяжение.',
        'Проверка сечений по принятым для эскиза 160 МПа, прогиб L/200. E = 200 ГПа. Для М10 принято 58 мм².',
        'Масса участка меняется пропорционально, масса рамы остаётся постоянной. Значение в кг относится ко всей раскладке.',
        'Для изгиба нижней траверсы нагрузка принята в середине, вес профиля распределён. Для среза приняты реакции по фактическим долям подвесов.',
        'Вес крепежа включён. Для расчёта отрыва вес торцевого узла на основании не удерживает балку.',
        'При монтаже отдельно проверяем раму с крепежом без оборудования. Строки этого случая приведены, если усилие или прогиб больше рабочего.',
        'Для скобы TB TR 45° принято 1,77 кН вдоль тяги. Для потолочной пластины TBP M М10 — 2,5 кН по вертикали.',
        'Введённые пределы относятся к узлам в сборе с основанием при заданных направлениях усилий, по слабейшему исполнению.',
        'За рамками модели остаются устойчивость, местные эффекты и эксцентриситеты, вибрация и расчётные сочетания. Для монтажа нужна проверка конструктора.'])
    for row in sorted(d['rows'],key=lambda x:-x['peak']['ratio']):
        lines.extend(['','Б%d   ·   %s кг от участка'%(row['index']+1,_fmt(row['kg'],2))])
        for q in row['checks']:
            lines.append(('× ' if q['ratio'] is not None and q['ratio']>1. else '  ')+_line(q))
        for s,(fx,fy) in zip(('Слева','Справа'),row['ends']):
            lines.append('  %s · реакция на балку X %s кН, Z %s кН'%(s,_fmt(fx),_fmt(fy)))
    lines.extend(['','ИСТОЧНИКИ',view.UNIT_SOURCE,view.ANCHOR_SOURCE,cat.PDF+'#page=28',cat.PRODUCTS[cat.BRACKET]['url'],cat.PRODUCTS[cat.CEILING]['url']])
    return '\n'.join(lines)
