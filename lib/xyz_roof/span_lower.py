# -*- coding: utf-8 -*-
"""Нижние подвесы. Предварительные вертикальные усилия и изгиб траверсы.

Усилия в шпильках включают все детали подвеса, даже верхние накладки
(оценка сверху). Для изгиба между осями шпилек полезная сила сосредоточена
в центре, вес всего профиля распределён по пролёту. Локальные эффекты,
свесы и соединения отдельно не проверяются.
"""
from __future__ import unicode_literals
import math
from .beam import E
from .beam_loads import G, PROFILES


def _valid(value):
    return value is not None and value >= 0. and not math.isinf(value)


def _node(label, points, parts):
    """For each check cache (key, name, dead load effect, payload effect)."""
    live = {}
    for point in points:
        if not _valid(point.get('kg')):
            raise ValueError('Уточните массу элемента %s.' % point['id'])
        x = point['x']
        live[x] = live.get(x, 0.) + point['kg'] * G
    xs = sorted(live)
    if not parts or len(xs) not in (1, 2):
        raise ValueError('Нужен узел на одной или двух шпильках.')
    sources = set(p['id'] for p in points)
    dead = dict.fromkeys(xs, 0.)
    rods, seats = set(), []
    for part in parts:
        if not sources.issubset(part['sources']) or not _valid(part.get('kg')):
            raise ValueError('Уточните состав и массу подвеса.')
        # Only the node's shares. kit.loads already includes these parts
        # along with unrelated beam supports and optional upper braces.
        bearing = part['bearing']
        if not bearing or abs(sum(f for x, f in bearing) - 1.) > 1.e-7:
            raise ValueError('Не распределена масса детали подвеса.')
        for x, share in bearing:
            if x not in dead or not _valid(share):
                raise ValueError('Проверьте оси подвеса.')
            dead[x] += part['kg'] * share * G
        kind = part['kind']
        if kind == 'rod':
            a, b = part['a'], part['b']
            if (tuple(part['size']) != (10., 10.) or a[:2] != b[:2] or a[2] >= b[2]
                    or len(bearing) != 1 or a[1] != bearing[0][0] or a[1] in rods):
                raise ValueError('Проверьте вертикальные шпильки М10.')
            rods.add(a[1])
        elif kind in ('saddle', 'profile') or (kind == 'plate' and len(bearing) == 2):
            seats.append(part)
    if rods != set(xs) or len(seats) != 1:
        raise ValueError('Проверьте нижнюю опору и число шпилек.')
    seat = seats[0]
    if (seat['kind'] == 'saddle') != (len(xs) == 1):
        raise ValueError('Число шпилек не соответствует нижней опоре.')

    prefix = label + ' · '
    sides = ('шпилька слева', 'шпилька справа') if len(xs) == 2 else ('шпилька',)
    checks = [('rod', prefix + side, dead[x], live[x]) for x, side in zip(xs, sides)]
    payload = sum(live.values())
    if seat['kind'] == 'profile':
        if tuple(seat['size']) != (41., 41.):
            raise ValueError('Расчёт доступен для траверсы 41×41.')
        span = xs[1] - xs[0]
        inertia, modulus = PROFILES[2][3:5]
        weight = seat['kg'] * G
        # Simple span. M = PL/4 + WL/8, f/L = (8P+5W)L²/(384EI).
        # P and W in kN, span in mm, E in kN/mm². Stress in N/mm².
        stress = 1000. * span / (8. * modulus)
        sag = span**2 / (384. * E * inertia)
        for x,side in zip(xs,('слева','справа')):
            checks.append(('cross',prefix+'траверса · срез '+side,weight*.5,live[x]))
        checks.append(('stress', prefix + 'траверса · напряжение', weight * stress, 2. * payload * stress))
        checks.append(('sag', prefix + 'траверса · прогиб', 5. * weight * sag, 8. * payload * sag))
    elif seat['kind'] == 'saddle':
        checks.append(('clamp', prefix + 'хомут', sum(dead.values()), payload))
    else:
        checks.append(('pad', prefix + 'планка оборудования', sum(dead.values()), payload))
    return checks


def prepare(plan, index):
    """Prepare a single beam. Any issue prevents a complete assessment."""
    checks, issues = [], []
    seats, nodes = {}, {}
    for point in plan['beams'][index]['points']:
        seats.setdefault(point['seat'], []).append(point)
    for part in plan.get('kit', {}).get('parts', ()):
        if part['beam'] == index and part['sources']:
            nodes.setdefault(part['node'], []).append(part)
    if not seats:
        issues.append('Нет точек нагрузки нижних подвесов.')
    # Same numbering as span_kit._Beam.run. A shared seat can carry
    # several duct sections and insulation already included in point.kg.
    ordered = sorted(seats, key=lambda uid: (min(p['x'] for p in seats[uid]), uid))
    for j, uid in enumerate(ordered):
        label = 'П%d' % (j + 1)
        parts = nodes.pop('Б%d · %s' % (index + 1, label), ())
        try:
            checks.extend(_node(label, seats[uid], parts))
        except ValueError as exc:
            issues.append(label + ' · ' + exc.args[0])
    if nodes:
        issues.append('Есть подвесы без соответствующих точек нагрузки.')
    return dict(issues=issues, checks=checks)


def evaluate(prepared, factor):
    """Only the external load varies. Rod, pad and clamp in kN, stress in MPa, sag = f/L."""
    if not _valid(factor):
        raise ValueError('Коэффициент нагрузки должен быть конечным и неотрицательным.')
    return [(key, name, dead + factor * live) for key, name, dead, live in prepared['checks']]
