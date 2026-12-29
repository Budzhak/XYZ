# -*- coding: utf-8 -*-
"""Сравнение двух поперечин с продольными профилями и без них, вне модели.

Оси S вдоль трассы и X поперёк, мм. Вес в кгс при G кН/кг, solver в кН.
Шарниры без передачи момента. Реакции от двух точек на каждом профиле
определяются статикой. Поперечные доли задаёт исходная схема, продольные
доли определяются положением ЦТ. Это не расчёт жёсткой пространственной рамы.
"""
from __future__ import unicode_literals
import math
from . import span_auto as auto, beam_loads as loads, span_assessment, span_forces

_TOL = 1.e-6


def _extent(plan, indices, uid, pitch):
    """The pair may move only as far as the nearest adjacent support assembly."""
    beams = plan['beams']
    if any(p['id'] != uid for i in indices for p in beams[i]['points']):
        return pitch, 'На этих балках есть другие нагрузки. Оси оставлены на месте.'
    # Same minimum pitch as span_auto.build(), including saddle flanges.
    clearance = 60. if plan.get('kit') else 41.
    if plan.get('kit') and plan.get('catalog_nodes') and plan['walls']:
        clearance = {0: 80., 3: 90.}.get(plan['profile'], clearance)
    limit, reason = 6000., ''
    for i, j in ((indices[0], indices[0]-1), (indices[1], indices[1]+1)):
        if 0 <= j < len(beams):
            available = max(0., abs(beams[i]['s']-beams[j]['s']) - clearance)
            if pitch+2.*available < limit:
                limit = pitch+2.*available
                reason = 'До соседней балки Б%d нужно оставить не менее %g мм между осями.' % (j+1, clearance)
    return limit, reason


def _pairs(plan):
    """Only sources that really have two seats and matching X coordinates."""
    rows = {}
    for i, b in enumerate(plan['beams']):
        for p in b['points']:
            rows.setdefault(p['id'], {}).setdefault(i, []).append(p)
    for it in plan['items']:
        uid = it['id']
        source = rows.get(uid, {})
        if not it['kg'] or it['kg'] <= 0. or len(source) != 2 or it.get('supports'):
            continue
        indices = tuple(sorted(source))
        first, last = (plan['beams'][i] for i in indices)
        pitch = last['s']-first['s']
        if not 0. < pitch <= 6000. or not first['result'] or not last['result']:
            continue
        a, b = [sorted(source[i], key=lambda p:p['x']) for i in indices]
        if len(a) not in (1, 2) or len(a) != len(b):
            continue
        if any(abs(p['x']-q['x'])>_TOL or p['kg'] is None or q['kg'] is None
               for p, q in zip(a, b)):
            continue
        weights = [(p['x'], p['kg']+q['kg']) for p, q in zip(a, b)]
        if abs(sum(m for x,m in weights)-it['kg'])>_TOL:
            continue
        limit, reason = _extent(plan, indices, uid, pitch)
        opt = dict(id=uid, name=it['name'], indices=indices, pitch_mm=pitch,
                   kg=it['kg'], count=len(a), max_span_mm=limit, reason=reason)
        yield opt, weights


def options(plan):
    return [opt for opt, weights in _pairs(plan)]


def _rail(x, kg, share, seats, span, profile):
    """Endpoint loads bypass bending but still go to the corresponding support."""
    forces = (kg*(1.-share), kg*share)
    actions = [dict(id=str(j), mode=3, x1=s, force=f*loads.G)
               for j,(s,f) in enumerate(zip(seats,forces)) if 0.<s<span and f>0.]
    r = loads.study(actions, span, profile)
    ends = tuple(r['end_reactions_kn'][j][1]/loads.G + (forces[j] if s in (0.,span) else 0.)
                 for j,s in enumerate(seats))
    return dict(x_mm=x, points_kg=forces, reactions_kg=ends, self_kg=r['self_kn']/loads.G,
                result=r, ratio=auto.ratio(r))


def _cross(plan, i, uid, points):
    # Keep all other sources and the original transverse hardware mass fixed.
    b = plan['beams'][i]
    kept = [p for p in b['points'] if p['id'] != uid]
    added = [dict(x=x, id=uid, name='Передано на балку', known=kg) for x,kg in points]
    return auto._solve(plan, dict(b, points=kept+added))


def _threshold(case, kg, current):
    """First profile limit for the selected item alone. All dead loads stay fixed."""
    if current[1] or case(0.)[1]:
        return None
    def over(factor):
        ratio, uplift = case(factor)
        return ratio>=1. or uplift
    if over(0.):
        return 0.
    lo, hi = 0., 1.
    if current[0]<1.:
        lo, hi = 1., 2.
        while not over(hi):
            lo, hi = hi, hi*2.
            if hi>1.e7:
                return None
    for unused in range(18):
        mid = (lo+hi)*.5
        if over(mid):
            hi = mid
        else:
            lo = mid
    if case(hi)[1]:
        return None
    return lo*kg


def study(plan, item_id, span_mm=None, shift_mm=0., profile=2):
    """Compare direct suspension and a wider pair with the same load and CG."""
    pair = next((v for v in _pairs(plan) if v[0]['id']==item_id), None)
    if not pair:
        raise ValueError('Выберите элемент с известной массой и двумя рядами подвесов на одинаковых осях X.')
    d, weights = pair
    ids, pitch = d['indices'], d['pitch_mm']
    if profile not in range(len(loads.PROFILES)):
        raise ValueError('Выберите сечение продольного профиля.')
    span = pitch if span_mm is None else loads.number(span_mm, 'Расстояние между балками', 6000.)
    if span < pitch-_TOL:
        raise ValueError('Расстояние между осями меньше шага точек крепления оборудования.')
    if span > d['max_span_mm']+_TOL:
        raise ValueError(d['reason'] or 'Заготовка продольного профиля не более 6000 мм.')
    if abs(span-pitch)<_TOL:
        span = pitch
    try:
        shift = float(str(shift_mm).strip().replace(',', '.'))
    except (TypeError, ValueError, UnicodeError):
        shift = float('nan')
    if not abs(shift)<=pitch*.5:
        raise ValueError('Центр тяжести должен находиться между рядами крепления. Сдвиг до ±%g мм.'%(pitch*.5))
    right = .5+shift/pitch
    gap = (span-pitch)*.5
    seats = (gap,span-gap)
    rails = [_rail(x, kg, right, seats, span, profile) for x,kg in weights]
    sides = (0,1)
    def points(j, linked, factor):
        for rail in rails:
            own = rail['self_kg']*.5 if linked else 0.
            total = rail['reactions_kg' if linked else 'points_kg'][j]
            yield rail['x_mm'], own + max(0.,total-own)*factor
    beams, contexts = [], []
    for j,i in enumerate(ids):
        row = dict(index=i)
        ctx = span_assessment._one(plan,i) if plan.get('kit') else None
        if ctx:
            # The original lower supports no longer describe the load path.
            contexts.append(dict(ctx, lower=dict(checks=[])))
        for key in ('before','after'):
            r = _cross(plan, i, item_id, points(j, key=='after', 1.))
            row[key] = r
            row[key+'_supports'] = span_forces.forces(plan,i,ctx,r) if ctx else []
        beams.append(row)
    item = next(it for it in plan['items'] if it['id']==item_id)
    origin = plan['beams'][ids[0]]['s']-gap
    depth = auto._HEIGHT[profile]
    space = plan['z']-plan['depth']*.5-item['z1']
    iso = dict(s0=item['s0']-origin, s1=item['s1']-origin, x0=item['x0'], x1=item['x1'],
               z0=item['z0'], z1=item['z1'], z_beam=plan['z'], z_slab=plan.get('slab'))
    d.update(depth_mm=plan['depth'], rail_depth_mm=depth, space_mm=space, iso=iso)
    notes = []
    if space<=depth:
        notes.append('Над грузом %g мм, профиль высотой %g мм. Дополнительно нужно место для крепежа.'%(space,depth))
    touched = set(p['id'] for i in ids for p in plan['beams'][i]['points'])
    missing = [r['id'] for r in plan['rows'] if (r['id'] in touched or r.get('host') in touched)
               and (r['est_kg'] is None or r['incomplete'])]
    if missing:
        notes.append('Неполная масса на выбранных осях. Уточните строки '+', '.join(missing)+'.')
    if plan.get('layout'):
        notes.append('В исходной схеме есть замечания. '+plan['layout'][0])
    limits = plan.get('kit',{}).get('assessment',{}).get('limits',{})
    def screen(results, links):
        uplift = any(max(r['uplift_kn'])>1.e-8 for r in results)
        ratio = max([auto.ratio(r) for r in results]+[rail['ratio'] for rail in links])
        known = []
        for i, ctx, r in zip(ids,contexts,results):
            for entry in span_assessment._checks(plan,ctx,r,1.,limits):
                if entry['ratio'] is not None and entry['key']!='uplift':
                    known.append((entry['ratio'],'Б%d · %s'%(i+1,entry['name'])))
        for label,rail in zip(('Л','Пр'),links):
            mode = 'напряжение' if rail['result']['stress_mpa']/160.>=rail['ratio'] else 'прогиб'
            known.append((rail['ratio'],'Связь '+label+' · '+mode))
        peak, name = max(known) if contexts else (ratio,'')
        return ratio, uplift, peak, name
    for key in ('before','after'):
        linked = key=='after'
        now = screen([b[key] for b in beams], rails if linked else [])
        cache = {1.:now}
        def case(factor):
            if factor not in cache:
                results = [_cross(plan,i,item_id,points(j,linked,factor)) for j,i in enumerate(ids)]
                links = [_rail(x,m*factor,right,seats,span,profile) for x,m in weights] if linked else []
                cache[factor] = screen(results,links)
            return cache[factor]
        def upper(factor):
            r = case(factor)
            return r[2],r[1]
        d[key+'_kg'] = tuple(sum(kg for x,kg in points(j,linked,1.)) for j in sides)
        d[key+'_ratio'], d[key+'_uplift'] = now[:2]
        ready = not (missing or plan.get('layout') or (linked and space<=depth))
        d[key+'_limit_kg'] = _threshold(lambda f:case(f)[:2],d['kg'],now) if ready else None
        checked = _threshold(upper,d['kg'],upper(1.)) if ready and contexts else None
        d[key+'_known_kg'] = checked
        d[key+'_by'] = case(checked/d['kg'])[3] if checked is not None else ''
        d[key+'_known_ratio'] = now[2] if contexts else None
        d[key+'_peak'] = now[3]
    if d['before_uplift'] or d['after_uplift']:
        title = 'Есть отрыв от опоры. Проверьте удержание балки.'
    elif space<=depth:
        title = 'Продольный профиль не помещается над грузом.'
    elif missing:
        title = 'Не все массы известны. Сравнение по части нагрузок.'
    elif d['after_ratio']>1.:
        title = 'С продольными профилями превышен ориентир по изгибу или прогибу.'
    elif contexts and d['after_known_ratio']>1.:
        title = 'Со связями превышен предел. '+d['after_peak']+'.'
    elif gap==0.:
        title = 'Нагрузка на осях. Профили добавляют только свой вес.'
    elif shift==0.:
        title = 'Центр тяжести посередине. Вес груза делится поровну.'
    else:
        title = 'Часть веса груза переходит на Б%d.' % (ids[int(shift<0.)]+1)
    if contexts:
        notes.append('Оценка верхних узлов учитывает только известные пределы. На новых осях они приняты прежними. Нижние подвесы и стыки связей требуют проверки.')
    notes.extend([
        'Для профилей приняты ориентиры по напряжению 160 МПа и прогибу L/200.',
        'На каждом продольном профиле две точки нагрузки. Поперечные доли одинаковы для обоих рядов. Опоры шарнирные.',
        'Масса исходных узлов сохранена. Дополнительный крепёж не учтён. Сверьте его массу, срез, опоры и основание на новых осях.',
        'Пролёт между осями не задаёт длину заготовки. Нужны свесы, зазоры, проверка местного смятия, кручения и устойчивости.'])
    d.update(span_mm=span, shift_mm=shift, cg_mm=span*.5+shift, seats_mm=seats, rails=rails,
             beams=beams, width_mm=plan['span'], profile=loads.PROFILES[profile][0],
             added_kg=sum(r['self_kg'] for r in rails), notes=notes, title=title,
             walls=plan['walls'], beam_profile=loads.PROFILES[plan['profile']][0])
    return d
