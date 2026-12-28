# -*- coding: utf-8 -*-
"""Эскизы N, L и S из спецификаций Термоклип. Размеры в мм, z=0 на верху балки."""
from __future__ import unicode_literals
if globals().get('__package__'):
    from . import profile_stock
else:
    import profile_stock

_DEPTH = {'09369002': 41., '09369003': 41., '09370002': 62., '09370003': 62.}
_BASE = {'09386002': (17.5, 0., 335.), '09386004': (75.4, 73.2, 480.)}


def _spread(n, span):
    return [span * (i / float(n - 1) - .5) for i in range(n)]


def _part(parts, label):
    matches = [p for p in parts if p['name'].startswith(label)]
    if len(matches) != 1:
        raise ValueError('Проверьте строку «%s» в спецификации.' % label)
    return matches[0]


def _mm(n):
    return ('%.1f' % n).rstrip('0').rstrip('.').replace('.', ',')


def build(card, h, has62=False):
    """Длины обеих осей по раскрою, без выступов заглушек и подошв."""
    data = dict(length=card.get('length', 0), width=card.get('width', 0),
                height=h, blocked='', notes='', items=[])
    if card.get('blocked') or card.get('warning'):
        data['blocked'] = card.get('warning') or 'Спецификация требует уточнения.'
        return data
    try:
        _build(card, float(h), has62, data)
    except (ValueError, KeyError, TypeError, IndexError, OverflowError) as exc:
        data['items'] = []
        data['blocked'] = (exc.args[0] if isinstance(exc, ValueError) and exc.args
                           else 'Не удалось прочитать размеры или состав карты.')
    return data


def _build(card, h, has62, data):
    parts = card['parts']
    kind, node = card['series'], card['node']
    if (kind, node) not in (('N', 1), ('L', 1), ('L', 2),
                             ('S', 1), ('S', 2), ('S', 3)):
        raise ValueError('Неизвестный тип узла.')
    bases = [p for p in parts if p['sku'] in _BASE]
    if len(bases) != 1:
        raise ValueError('Проверьте тип основания в карте.')
    base = bases[0]
    long = _part(parts, 'Продольная балка')
    cross = _part(parts, 'Поперечная балка')
    count = card['supports']
    pairs, bars = count // 2, cross['qty']
    if (pairs < 2 or pairs*2 != count or base['qty'] != count or
            long['qty'] != 2 or bars < pairs or (kind == 'N' and bars != pairs)):
        raise ValueError('Проверьте количество опор и балок в карте.')
    length = float(long['length_mm'])
    width = float(cross['length_mm'])
    profile_stock.check('long',length)
    profile_stock.check('cross',width)
    data.update(length=length, width=width)
    dl, dc = _DEPTH[long['sku']], _DEPTH[cross['sku']]
    if 62. in (dl, dc) and not has62:
        raise ValueError('Для этой карты нужна модель профиля 41×62. Подмена сечения отключена.')
    top_cross = kind != 'N' and node == 1
    z_long = -dl*.5 - (dc if top_cross else 0.)
    z_cross = -dc*.5 - (0. if top_cross else dl)
    key = base['sku']
    seat, offset, side_length = _BASE[key]
    notes = []
    if kind == 'N':
        if key != '09386002':
            raise ValueError('Для горизонтальной установки нужна опора 335 без вкладыша.')
        # По иллюстрации Termoclip, с. 10, концы поперечин лежат на опорах.
        # Полка под горизонтальный профиль в IFC находится на 80 мм от подошвы.
        h = 80. + dl + dc
        data['height'] = h
        notes.append('Без стоек и вкладышей. Болты крепления к подошвам только в перечне. '
                     'Снизу поперечины, как на иллюстрации производителя. '
                     'Порядок ярусов отличается от текста АТР. Высота по модели %s мм, '
                     'по карте %s мм.' % (_mm(h), _mm(card['height'])))
        # У 335 отверстия под крепление в 75–80 мм от центра опоры.
        station_span = length - 150.
        step_y = width*.5 - 110.
        beam_y = step_y - 145.
    else:
        if not card['height_min'] <= h <= card['height_max']:
            raise ValueError('Высота по карте от %s до %s мм.' %
                             (_mm(card['height_min']), _mm(card['height_max'])))
        upright = _part(parts, 'Стойка')
        if upright['qty'] != count or _DEPTH[upright['sku']] != 41.:
            raise ValueError('Проверьте сечение и число стоек.')
        # Высота отсчитана до опорной поверхности. При уменьшении H
        # укорачивается стойка, смещение верха относительно балок постоянно.
        cut = float(upright['length_mm']) - (card['height_max'] - h)
        profile_stock.check('post',cut)
        low = -h + seat
        high = low + cut
        if cut <= 0 or low >= -dl-dc or high <= -dl-dc:
            raise ValueError('Недостаточная высота для установки стойки и балок.')
        if h != card['height_max']:
            notes.append('Стойка по высоте эскиза %s мм. Проверьте раскрой.' % _mm(cut))
        if high > 0.:
            notes.append('Стойки выступают над балками на %s мм. Проверьте зазор до оборудования.' %
                         _mm(high))
        if top_cross:
            station_span = length - 50.
            beam_y = width*.5 - 85.
            step_y = beam_y + 41.
        else:
            station_span = length - 150.
            step_y = width*.5 + 20.5
            beam_y = step_y - 146.5
    if not (side_length*(pairs-1) <= station_span < 100000. and
            side_length <= step_y*2 < 100000. and beam_y > 20.5):
        raise ValueError('Для выбранной компоновки недостаточно места между опорами.')
    stations = _spread(pairs, station_span)
    crosses = _spread(bars, length - 170.) if top_cross else _spread(bars, station_span)
    if top_cross and min(abs(x-t) for x in stations for t in crosses) < 41.:
        raise ValueError('Траверса пересекает стойку. Проверьте расположение по чертежу.')

    if kind != 'N':
        # Нижняя кромка скобы стойки либо полки уголка может задеть седло
        # на границе разрешённого АТР диапазона. Не опускаем её в основание.
        lowest = (-z_long+67.5 if node == 1 else dl+dc+(102. if node == 2 else 289.6))
        need = lowest + (83. if key == '09386002' else 146.4)
        if h < need-.001:
            raise ValueError('Крепёж может задеть опору. Для эскиза нужна высота от %s мм.' % _mm(need))

    def add(role, model, x, y, z, rot=0, scale=(1., 1., 1.)):
        data['items'].append(dict(role=role, key=model, x=x, y=y, z=z, rot=rot, scale=scale))

    def fix(model, x, y, z, rot=0):
        add('fix', model, x, y, z, rot)

    def cap(x, y, z, rot, depth):
        # У профиля 41×62 по исходному RVT сверху 41, снизу 21.
        if depth == 62.:
            if qty.get('09379004'):
                fix('cap21.end', x, y, z-20.5, rot)
            z += 10.5
        fix('cap41.end', x, y, z, rot)

    qty = dict((p['sku'], p['qty']) for p in parts if p['length_mm'] is None)
    for sign in (-1, 1):
        y = sign*beam_y
        rot = 180 if sign > 0 else 0
        if dl == 41.:
            f = -1. if top_cross else 1.
            add('long', 'lower', 0., y, z_long, 0, (length/2290., f, f))
        else:
            add('long', '09370002', 0., y, z_long, 0, (length/3000., 1., 1.))
        for end in (-1, 1):
            cap(end*length*.5, y, z_long, 0 if end > 0 else 180, dl)
        for x in stations:
            yp = sign*step_y
            add('base', key, x, yp, -h+offset, 90 if kind == 'N' else rot)
            if kind == 'N':
                continue
            add('post', upright['sku'], x, yp, (low+high)*.5, rot, (1., 1., cut/profile_stock.POST_MESH))
            fix('09379005', x, yp, high, rot)
            if top_cross:
                # Полки скобы касаются стойки на 20,5, вершина скобы на 65,5.
                fix('09380002', x, yp-sign*43., z_long, rot)
                for d in (-47.25, 47.25):
                    fix('bolt.y', x, yp-sign*24.5, z_long+d, rot)
                fix('bolt.y', x, yp-sign*65.5, z_long, rot)
            elif node == 2:
                fix('lower.angle8', x, yp, -dl-dc, rot)
                for d in (50., 100.):
                    fix('bolt.down', x, yp-sign*d, -dl-dc-4., rot)
                    fix('bolt.y', x, yp-sign*24.5, -dl-dc-d+20.5, rot)
            elif node == 3:
                fix('upper.angle', x, yp, -dl, rot)
                fix('09384003', x, yp-sign*47.5, -dl+4., rot)
                fix('bolt.y', x, yp-sign*24.5, -dl+27., rot)
                fix('09374001', x, yp-sign*20.5, -dl-dc, rot)
                fix('bolt.down', x, yp-sign*275.1, -dl-dc-4., rot)
                fix('bolt.y', x, yp-sign*24.5, -dl-dc-254.6, rot)
    for x in crosses:
        if dc == 41.:
            f = 1. if top_cross else -1.
            add('cross', 'upper', x, 0., z_cross, 0, (f, width/1050., f))
        else:
            add('cross', '09370002', x, 0., z_cross, 90, (width/3000., 1., 1.))
        middle = not any(abs(x-t) < .001 for t in stations)
        for sign in (-1, 1):
            y = sign*beam_y
            if kind == 'N' or top_cross or middle:
                cap(x, sign*width*.5, z_cross, 90*sign, dc)
            # Скоба охватывает нижний профиль и крепится к верхнему.
            lower = dl if top_cross else dc
            if lower == 41. and qty.get('09380002'):
                angle = 0 if top_cross else 90
                plane = -dc if top_cross else -dl
                fix('saddle41', x, y, plane, angle)
                for d in (-47.25, 47.25):
                    fix('bolt.down', x if top_cross else x+d, y+d if top_cross else y, plane-4.)
                fix('bolt.down', x, y, plane-45.)
            elif lower == 62. and qty.get('09380003'):
                fix('saddle62', x, y, -dl)
                for d in (-47.25, 47.25):
                    fix('bolt.down', x+d, y, -dl-4.)
                fix('bolt.down', x, y, -dl-65.)
    if dc == 62.:
        notes.append('Просвет скобы 61 мм при профиле 62 мм. Есть пересечение 1 мм.')
    elif qty.get('09380003'):
        notes.append('Скоба 41×62 из карты требует сверки с нижней балкой 41×41. '
                     'Эти скобы и их болты в эскизе пропущены. Заглушек 41×21 в перечне нет.')
    notes.append('По спецификации взяты длины балок и число опор. Отступы и крепления '
                 'показаны ориентировочно. Шаг перфорации и раскрой требуют сверки. '
                 'Гайки показаны со стороны открытого паза. В рамах без стоек гайки остаются только в перечне.')
    data['notes'] = ' '.join(notes)
