# -*- coding: utf-8 -*-
"""Preliminary mass of selected HVAC elements, in kg. Pure Python 2.7 / 3.

No assumptions about support points or load transfer. Model masses supersede
individual body estimates. A layer is its own item. Each joint appears once.
Unit weights are editable examples, not design rules. No procurement allowance.
"""
from __future__ import unicode_literals
import math
import re

# XYZ Наименования, xyz_naim.DEFAULT_TABLES (upper limits, mm). Keep independent
# of Autodesk imports so offline previews and regression tests work.
_ROUND = ((200, .5), (450, .6), (800, .7), (1250, 1.), (1600, 1.2), (2000, 1.4))
_RECT = ((250, .5), (1000, .7), (2000, .9))
# Example products, not a normative selection. Rail / corners / clamps
# https://www.dttermo.ru/en/download/price_list/price_2018.pdf#page=172
# DT310220, DT320020, DT342030. Frame cutbacks A-30, B-30, Galvent
# https://www.c-o-k.ru/library/catalogs/galvent/36111/131695.pdf#page=155
# https://stroyone.com/metizy/bolty/bolt-m8.html (M8x25 set, rounded)
# https://ivent37.ru/catalog/vozduhovody/pryamougolnye/ (clamp spacing)
# https://www.kf-rus.ru/catalog/technical_insulation/k-flex-st/ (45 +/-25)
# Example round sleeve length, Eurosfera D200. Replace for actual supplier.
_FIELDS = (
    ('steel_density', 7850., 'Сталь, кг/м³'),
    ('sheet_mm', 0., 'Лист, мм (0 по XYZ)'),
    ('insulation_density', 45., 'Изоляция, кг/м³'),
    ('rail_kg_m', .5, 'Шина, кг/м'),
    ('corner_kg', .05, 'Уголок, кг/шт.'),
    ('clamp_kg', .054, 'Струбцина, кг/шт.'),
    ('pitch_mm', 300., 'Шаг струбцин, мм'),
    ('bolt_kg', .024, 'Болт в сборе, кг/компл.'),
    ('stub_mm', 0., 'Припуск патрубка, мм'),
    ('nipple_mm', 90., 'Длина ниппеля, мм'),
    ('round_nipple', 0., 'Круглые прямые, 0 без / 1 с ниппелем'),
)
KEYS = tuple(k for k, v, label in _FIELDS)
DEFAULTS = dict((k, v) for k, v, label in _FIELDS)
LABELS = dict((k, label) for k, v, label in _FIELDS)
_SHEET = ('duct', 'fit')
_LAYER = ('insulation', 'lining')


def _number(value):
    if value is None:
        return 0.
    try:
        n = float(value.replace(',', '.') if hasattr(value, 'replace') else value)
        if not math.isinf(n) and not math.isnan(n) and n > 0:
            return n
    except (ValueError, TypeError, OverflowError):
        pass
    return 0.


def _settings(values):
    cfg = DEFAULTS.copy()
    for key, value in (values or {}).items():
        if key not in cfg:
            continue
        if value is not None and key in ('sheet_mm', 'stub_mm', 'round_nipple'):
            try:
                if float(value.replace(',', '.') if hasattr(value, 'replace') else value) == 0:
                    cfg[key] = 0.
                    continue
            except (TypeError, ValueError, OverflowError):
                pass
        n = _number(value)
        if not n or (key == 'round_nipple' and n != 1.) or n > 1e6:
            raise ValueError('Проверьте поле «%s».' % LABELS[key])
        cfg[key] = n
    return cfg


def _fmt(v):
    return ('%.4f' % v).rstrip('0').rstrip('.').replace('.', ',')


def _warn(r, note, missing=False):
    if note not in r['warnings']:
        r['warnings'].append(note)
    if missing:
        r['incomplete'] = True


def _add(r, title, kg):
    if kg > 0:
        r['parts'].append('%s · %s кг' % (title, _fmt(kg)))
        r['est_kg'] = (r['est_kg'] or 0.) + kg


def _shape(p):
    d, w, h = [_number(p.get(k)) for k in ('d', 'w', 'h')]
    if p.get('shape') == 'oval':
        return None
    if d:
        return (d, 0.)
    if w and h:
        return (w, h)


def _perim(shape):
    a, b = shape
    return 2 * (a + b) if b else math.pi * a


def _thickness(r, shapes, cfg):
    direct = _number(r.get('thickness_mm'))
    notes = set(_number(x) for x in re.findall(
        r'(?:^|[\s,;_(])(?:б|δ|толщин[аы](?:\s+стенки)?|[ts])\s*[:=]?\s*'
        r'(\d+(?:[.,]\d+)?)\s*мм\b', (r.get('description') or '').lower(), re.UNICODE))
    notes.discard(0)
    if direct:
        notes.add(direct)
    if len(notes) > 1:
        _warn(r, 'Разная толщина %s мм. Взято %s мм, требуется сверка.' %
              (' / '.join(_fmt(x) for x in sorted(notes)), _fmt(direct or max(notes))), True)
    if notes:
        return direct or max(notes), 'по модели'
    if cfg['sheet_mm']:
        return cfg['sheet_mm'], 'по настройке'
    vals = []
    for s in shapes:
        if not s:
            return None, ''
        for edge, thickness in (_RECT if s[1] else _ROUND):
            if max(s) <= edge + .001:
                vals.append(thickness)
                break
        else:
            return None, ''
    if vals:
        return max(vals), 'по таблице XYZ'
    return None, ''


def _distance(ports):
    a, b = (p.get('xyz') for p in ports)
    if a and b and len(a) == len(b) == 3:
        return math.sqrt(sum((x-y)**2 for x, y in zip(a, b)))
    return 0.


def _rim(s, i):
    # Corresponding quarter-arcs and sides for a centred square-to-round loft.
    a, b = s
    if not b:
        t = math.pi * (.25 + i/32.)
        return .5*a*math.cos(t), .5*a*math.sin(t)
    f = i % 16 / 8. - 1
    return [(-f*a/2, b/2), (-a/2, -f*b/2), (f*a/2, -b/2), (a/2, f*b/2)][(i//16) % 4]


def _strip(a, b, point, length):
    x, y = b[0]-a[0], b[1]-a[1]
    z = x*(point[1]-a[1]) - y*(point[0]-a[0])
    return .5*math.sqrt((x*x+y*y)*length**2 + z*z)


def _transition(a, b, length):
    if a[1] and b[1]:
        w, h = a
        u, v = b
        return (w+u)*math.hypot(length, (h-v)/2) + (h+v)*math.hypot(length, (w-u)/2)
    if not a[1] and not b[1]:
        return math.pi*(a[0]+b[0])/2*math.hypot(length, (a[0]-b[0])/2)
    area = 0.
    for i in range(64):
        x, y, z, t = _rim(a, i), _rim(a, i+1), _rim(b, i), _rim(b, i+1)
        area += _strip(x, y, z, length) + _strip(z, t, y, length)
    return area


def _surface(r):
    area = _number(r.get('area_m2'))
    if area and not (r.get('area_source') or '').startswith('ADSK_'):
        # Revit can return a projected area for a transition. Compare the
        # developed shell; expose any discrepancy instead of adding both.
        if r.get('kind') == 'fit' and 'переход' in (r.get('description') or '').lower():
            check = dict(r, area_m2=None, adsk_area_m2=None, warnings=[])
            alt, via = _surface(check)
            if alt and abs(area-alt) > .15*alt:
                _warn(r, 'Площадь в модели %s м², соосный переход %s м². Взята большая, проверьте развёртку.' %
                      (_fmt(area), _fmt(alt)), True)
                if alt > area:
                    return alt, via
        return area, 'по модели'
    ports = r.get('ports') or []
    shapes = [_shape(p) for p in ports]
    length = _number(r.get('run_mm'))
    if len(ports) == 2 and all(shapes):
        a, b = shapes
        length = length or _distance(ports)
        desc = (r.get('description') or '').lower()
        if length and r['kind'] == 'duct' and a == b:
            return _perim(a)*length*1e-6, 'по длине'
        if length and r['kind'] == 'fit' and ('переход' in desc or (a != b and 'отвод' not in desc and 'врезка' not in desc)):
            _warn(r, 'Переход принят соосным. Проверить смещение и прямые участки.')
            return _transition(a, b, length)*1e-6, 'по сечениям перехода'
        angle = re.search(r'(\d+(?:[.,]\d+)?)\s*°', desc)
        if 'отвод' in desc and angle and a == b and _distance(ports):
            t = math.radians(_number(angle.group(1)))
            if 0 < t <= math.pi:
                arc = _distance(ports)*t/(2*math.sin(t/2))
                _warn(r, 'Отвод принят дуговым, без прямых участков.')
                return _perim(a)*arc*1e-6, 'по хорде и углу'
        if length and ('патрубок' in desc or 'ниппел' in desc or 'врезка' in desc):
            if 'врезка' in desc:
                _warn(r, 'Врезка оценена как прямой патрубок между разъёмами.', True)
            return _perim(a)*length*1e-6, 'по длине патрубка'
    if len(shapes) == 1 and shapes[0] and length and r['kind'] == 'duct':
        return _perim(shapes[0])*length*1e-6, 'по длине'
    area = _number(r.get('adsk_area_m2')) or area
    if area:
        _warn(r, 'Уточните, включён ли запас в ADSK_Размер_Площадь.', True)
    return area, 'по ADSK'


def _body(r, by_id, cfg):
    kind = r.get('kind')
    kg = _number(r.get('mass_kg'))
    if kg:
        _add(r, 'Масса изделия из исходных данных', kg)
        return
    if kind in _LAYER:
        base = by_id.get(r.get('host'))
        if r.get('host_kind') == 'pipe' or (base and base.get('kind') == 'pipe'):
            _warn(r, 'Изоляция труб требует отдельного расчёта.', True)
            return
        t = _number(r.get('thickness_mm'))
        area = _number(r.get('area_m2'))
        source = 'площадь слоя'
        if not area and base and base.get('kind') in _SHEET:
            area, note = _surface(base)
            source = 'по основе'
            if area:
                _warn(r, 'Площадь слоя принята по поверхности основы.')
        if not area or not t:
            _warn(r, 'Уточните площадь и толщину слоя.', True)
            return
        density = _number(r.get('density'))
        if not density:
            density = cfg['insulation_density']
            known = re.search(r'k[- ]?flex\s*st\b', r.get('description') or '', re.I | re.UNICODE)
            _warn(r, 'Плотность по настройке. Проверьте материал и покрытие.', not known)
        name = 'Изоляция' if kind == 'insulation' else 'Облицовка'
        _add(r, '%s (%s) %s м² × %s мм × %s кг/м³' %
             (name, source, _fmt(area), _fmt(t), _fmt(density)), area*t*.001*density)
        return
    if kind not in _SHEET:
        _warn(r, 'Укажите массу изделия с учётом исполнения.', True)
        return
    shapes = [_shape(p) for p in (r.get('ports') or [])]
    t, origin = _thickness(r, shapes, cfg)
    area, source = _surface(r)
    if not area:
        _warn(r, 'Нет площади развёртки.', True)
    if not t:
        _warn(r, 'Уточните толщину листа.', True)
    if area and t:
        density = _number(r.get('density')) or cfg['steel_density']
        _add(r, 'Лист %s м² (%s) × %s мм (%s) × %s кг/м³' %
             (_fmt(area), source, _fmt(t), origin, _fmt(density)), area*t*.001*density)


def _joint(r, p, peer, q, cfg, connections):
    # The hardware belongs to one modeled joint, not to both connected ends.
    sides = [(r, p)] + ([(peer, q)] if peer and q else [])
    active = [(row, port) for row, port in sides
              if row.get('kind') in _SHEET and not _number(row.get('mass_kg'))]
    if not active:
        return
    dest = min(active, key=lambda x: x[0]['id'])[0]
    shape = _shape(p)
    joints = set(port['joint'] for row, port in sides if port.get('joint'))
    # A user choice on either endpoint supersedes *both* model defaults,
    # independent of the order in which the graph was traversed.
    choices = set(connections[(row['id'], port.get('key'))] for row, port in sides
                  if (row['id'], port.get('key')) in connections)
    if choices:
        if not shape or shape[1] or (q and (not _shape(q) or _shape(q)[1])):
            _warn(dest, 'Ручной выбор ниппеля применим только к круглому стыку.', True)
            return
        if len(choices) != 1 or not choices.issubset(('direct', 'nipple')):
            _warn(dest, 'Противоречивый выбор соединения. Уточните ниппель.', True)
            return
        joints = choices
    joint = next(iter(joints)) if joints else ''
    if len(joints) > 1 or joint not in ('', 'direct', 'flange', 'nipple'):
        _warn(dest, 'Уточните тип соединения.', True)
        return
    if joint == 'direct':
        dest['parts'].append('Соединение напрямую, без отдельной детали.')
        return
    if not shape or (q and not _shape(q)):
        _warn(dest, 'Неизвестное сечение стыка.', True)
        return
    if q and any(abs(a-b) > 1. for a, b in zip(sorted(shape), sorted(_shape(q)))):
        _warn(dest, 'Сечения стыка различаются. Проверьте тип соединения.', True)
        return
    if not q:
        _warn(dest, 'Стык на границе выделения. Ответная сторона и общий крепёж не учтены.', True)
        if not joint and r.get('kind') == 'fit' and 'врезка' in (r.get('description') or '').lower():
            _warn(r, 'Фланец врезки со стороны магистрали не добавлен. Уточните узел.', True)
            return
    if any(row.get('kind') in _SHEET and _number(row.get('mass_kg')) for row, port in sides):
        _warn(dest, 'Для изделия с указанной массой собственный фланец принят в её составе.')
    a, b = shape
    if b:
        if joint == 'nipple':
            _warn(dest, 'Для прямоугольного стыка указан ниппель. Сверьте исполнение.', True)
            return
        if not joint:
            _warn(dest, 'Прямоугольное соединение принято на шине. Уточните комплект.')
        if _perim(shape) > 2000.001:
            _warn(dest, 'Периметр больше 2 м. Проверьте массу и типоразмер шины и уголков.')
        # One rail frame on each sheet end. Clamp count per side, excluding
        # two corner bolts. No extra rail on the factory side of a unit.
        metres = 2*(a+b-60.)*.001
        if min(a, b) <= 30.:
            _warn(dest, 'Сечение слишком мало для принятого фланца.', True)
            return
        for row, port in active:
            _add(row, 'Фланец, шина %s м × %s кг/м' %
                 (_fmt(metres), _fmt(cfg['rail_kg_m'])), metres*cfg['rail_kg_m'])
            _add(row, 'Уголки 4 шт.', 4*cfg['corner_kg'])
            if row['kind']=='fit' and cfg['stub_mm']:
                t, origin = _thickness(row, [_shape(x) for x in row['ports']], cfg)
                if t:
                    _add(row, 'Припуск прямоугольного патрубка %s мм' % _fmt(cfg['stub_mm']),
                         2*(a+b)*cfg['stub_mm']*t*cfg['steel_density']*1.e-9)
                else:
                    _warn(row, 'Не учтён припуск патрубка. Уточните толщину листа.', True)
        if q:
            count = 2*sum(max(0, int(math.ceil(s/cfg['pitch_mm']-1e-8))-1) for s in shape)
            _add(dest, 'Болты с гайками и шайбами 4 компл.', 4*cfg['bolt_kg'])
            _add(dest, 'Струбцины %d шт.' % count, count*cfg['clamp_kg'])
        return
    if joint == 'flange':
        _warn(dest, 'Круглый фланец требует отдельной массы.', True)
        return
    if not q:
        return
    sleeve = any('ниппел' in (x.get('description') or '').lower() and x.get('kind') == 'fit'
                 for x, port in sides)
    if sleeve:
        dest['parts'].append('Ниппель уже есть в модели.')
        return
    straight = all(x.get('kind') == 'duct' for x, port in sides)
    need = joint == 'nipple' or (not joint and straight and cfg['round_nipple'])
    if need:
        t, origin = _thickness(dest, [shape], cfg)
        if not t:
            _warn(dest, 'Уточните толщину стенки ниппеля.', True)
            return
        _add(dest, 'Ниппель Ø%s × %s мм, лист %s мм' %
             (_fmt(a), _fmt(cfg['nipple_mm']), _fmt(t)),
             math.pi*a*cfg['nipple_mm']*t*cfg['steel_density']*1.e-9)
        _warn(dest, 'Сверьте длину и толщину ниппеля.')
    else:
        _warn(dest, 'Круглый стык принят без отдельного ниппеля. Проверьте соединение.')
        for row, port in active:
            if row.get('kind') != 'fit':
                continue
            if not cfg['stub_mm']:
                _warn(row, 'Патрубок отдельно не добавлен. Проверьте припуск в площади фасонины.')
                continue
            t, origin = _thickness(row, [_shape(x) for x in row['ports']], cfg)
            if t:
                _add(row, 'Припуск патрубка Ø%s × %s мм' % (_fmt(a), _fmt(cfg['stub_mm'])),
                     math.pi*a*cfg['stub_mm']*t*cfg['steel_density']*1.e-9)


def estimate(rows, settings=None, connections=None):
    """Return one new row per input, est_kg in kg or None if unknown.

    incomplete=True marks partial results / conflicting inputs even when a
    numeric subtotal exists. Duplicate ids are not included a second time.
    connections={(row['id'], port['key']): 'nipple' or 'direct'} uses
    string ids on either endpoint of a selected round joint.
    """
    cfg = _settings(settings)
    by_id, result = {}, []
    for orig in rows:
        warnings = list(orig.get('warnings') or [])
        r = dict(orig, warnings=warnings, incomplete=bool(warnings), parts=[], est_kg=None)
        result.append(r)
        if not r.get('id') or r['id'] in by_id:
            _warn(r, 'Повтор или пропуск идентификатора. Строка пропущена.', True)
            continue
        by_id[r['id']] = r
    for r in result:
        if by_id.get(r.get('id')) is r:
            _body(r, by_id, cfg)
            r['missing_body'] = r['est_kg'] is None
    seen = set()
    for r in result:
        if by_id.get(r.get('id')) is not r or r.get('kind') in _LAYER:
            continue
        for p in (r.get('ports') or []):
            other = p.get('other')
            if not other or other == r['id']:
                continue
            peer = by_id.get(other)
            matches = [z for z in ((peer or {}).get('ports') or []) if z.get('other') == r['id']]
            if p.get('other_key'):
                matches = [z for z in matches if z.get('key') == p['other_key']]
            elif len(matches) > 1 and p.get('xyz'):
                matches = [z for z in matches if z.get('xyz') == p['xyz']]
            if len(matches) > 1:
                _warn(r, 'Неоднозначный стык. Уточните разъёмы.', True)
                continue
            q = matches[0] if matches else None
            key = tuple(sorted(((r['id'], p.get('key') or ''), (other, (q or {}).get('key') or ''))))
            if key not in seen:
                seen.add(key)
                _joint(r, p, peer, q, cfg, connections or {})
    return result
