# -*- coding: utf-8 -*-
"""Путь нагрузки от источника до одной балки. Силы в кН, длины в мм."""
from __future__ import unicode_literals
import math
from . import beam

# Termoclip, Termoclip_Catalog.pdf, стр. 28. Ось y. кг/м, мм², мм⁴, мм³.
PROFILES = (
    ('TSC 41×82×2', 4.17, 483., 306900., 7490.),
    ('TSC 41×62×2,5', 3.27, 405., 177000., 5620.),
    ('TSC 41×41×2', 2.06, 257., 53300., 2580.),
    ('TSC 41×124×2,5', 6.78, 796., 1117500., 18040.),
)
G = .00981
MODES = ('Уточнить', 'Вне балки', 'Масса, кг', 'Сила, кН', 'По длине')


def reference(row):
    """Отдельная подсказка. Никогда не заменяет массу в проекте."""
    if row.get('maker', '').strip().upper() != 'KOMFOVENT':
        return ''
    model = row.get('model', '').upper().replace(' ', '').replace('.', ',')
    if model == 'DCF-0,7-5':
        return 'DCF-0,7-5 · 49 кг · 705×610×390 мм по KS, стр. 8. Сверьте исполнение.'
    if model in ('VERSO-S-3000', 'VERSOS3000F', 'VERSOS3000FHW'):
        return 'Для S 3000 F HW в паспорте 130 кг. Уточните исполнение и массу.'
    return ''


def number(raw, label, maximum=1.e6):
    try:
        v = float(str(raw).strip().replace(',', '.'))
    except (TypeError, ValueError, UnicodeError):
        raise ValueError('Укажите число в поле «%s».' % label)
    if math.isnan(v) or math.isinf(v) or not 0 < v <= maximum:
        raise ValueError('Поле «%s» должно быть больше нуля и не больше %g.' % (label, maximum))
    return v


def point_loads(row, span):
    """Only explicit assignments create loads, independent of MEP connectivity."""
    mode = row['mode']
    if mode in (0, 1):
        return []
    x1 = number(row['x1'], 'X₁')
    if x1 >= span:
        raise ValueError('Укажите X₁ внутри пролёта.')
    if mode == 3:
        return [(x1, number(row['force'], 'Сила, кН'))]
    if mode == 4:
        mass = number(row['per_m'], 'кг/м') * number(row['run_mm'], 'Длина, мм') / 1000.
    elif mode == 2:
        mass = number(row['mass'], 'Масса, кг')
    else:
        raise ValueError('Не задан способ передачи веса.')
    load = mass * G * number(row['share'], 'Доля, %', 100.) / 100.
    if row.get('x2') in (None, ''):
        if row.get('cg') not in (None, ''):
            raise ValueError('Для двух подвесов нужен X₂. Для одного очистите Xц.')
        return [(x1, load)]
    x2 = number(row['x2'], 'X₂')
    if not x1 < x2 < span:
        raise ValueError('Требуется X₁ < X₂ < пролёта.')
    # The resultant here is for the assigned part, not the whole assembly.
    cg = number(row['cg'], 'Xц')
    if not x1 <= cg <= x2:
        raise ValueError('Равнодействующая вне подвесов. Проверьте опирание и возможность отрыва.')
    right = load * (cg - x1) / (x2 - x1)
    return [(x1, max(0., load-right)), (x2, right)]


def study(rows, span, profile=0, left=False, right=False, reach=450, rise=400, tie=80, pin_offset=0.,
          distributed_kg=None):
    # В эскизе один профиль без стыков. Предел длины заготовки не подтверждает пролёт.
    span = number(span, 'Пролёт, мм', 6000.)
    if left or right:
        reach = number(reach, 'Вылет', span/2.)
        rise = number(rise, 'Подъём')
        tie = number(tie, 'Сечение тяги')
    else:
        reach, rise, tie = span/4., 400., 80.
    pending, separate, forces, by_id = [], [], [], {}
    for row in rows:
        key = row['id']
        if key in by_id:
            raise ValueError('Повтор элемента %s.' % key)
        if row['mode'] == 0:
            pending.append(key)
        elif row['mode'] == 1:
            separate.append(key)
        try:
            by_id[key] = point_loads(row, span)
            forces.extend(pair for pair in by_id[key] if pair[1] > 0)
        except ValueError as exc:
            raise ValueError('Элемент %s · %s' % (key, exc.args[0]))
    name, kg_m, area, inertia, modulus = PROFILES[profile]
    if distributed_kg is not None:
        # Account for end plates while retaining the ideal support axes.
        kg_m = distributed_kg*1000./span
    r = beam.solve(0., left, right, reach, rise, span_mm=span, load_x=(span/3., span*2./3.),
                   extra_loads=forces, area_mm2=area, inertia_mm4=inertia,
                   tie_mm2=tie, q_kn_m=kg_m*G, pin_offset=pin_offset)
    # N is constant between jumps. M extrema and both sides of jumps are in sections.
    stress = max(abs(p['n_kn'])*1000./area + abs(p['m_knm'])*1.e6/modulus
                 for p in r['sections'])
    labels = {}
    for row in rows:
        for x, f in by_id[row['id']]:
            if f > 0.:
                labels.setdefault(x, []).append('%s · %s · %s кН' % (
                    row['id'], row.get('name', 'Нагрузка'), ('%.5g' % f).replace('.', ',')))
    r.update(profile=name, stress_mpa=stress, pending=pending, separate=separate, labels=labels,
             by_id=by_id, applied_kn=sum(f for x, f in forces), self_kn=kg_m*G*span/1000.)
    return r
