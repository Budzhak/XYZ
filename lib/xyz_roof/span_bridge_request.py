# -*- coding: utf-8 -*-
"""Offline manufacturer's enquiry for a what-if pair of transverse beams."""
from __future__ import unicode_literals
from . import span_readout as v, span_catalog, span_auto


def _mm(n):
    return v.fmt(n, 2) + ' мм'


def _limit(kg):
    return 'нет оценки' if kg is None else '≈ %s кг' % v.cap_fmt(kg)


def _pct(ratio):
    if 1. < ratio < 1.001:
        return '>100%'
    if .999 < ratio < 1.:
        return '<100%'
    return v.fmt(100. * ratio) + '%'


def _profile(what, r):
    return [what, v.fmt(r['span_mm'], 2), v.fmt(r['stress_mpa'], 2),
            v.fmt(r['max_abs_deflection_mm'], 3), v.fmt(r['span_mm']/200., 3),
            _pct(span_auto.ratio(r))]


def _conditions(beams, labels):
    # Report the solver inputs once. Point forces here already include all sources.
    rows = []
    for label, item in zip(labels, beams):
        r = item['after']
        ties = [side for side,key in zip(('слева', 'справа'), ('left', 'right')) if r[key]]
        positions = {}
        for x, force in r['extra_loads']:
            positions[x] = positions.get(x, 0.) + force
        points = ['%s мм → %s' % (v.fmt(x, 2), v.force(positions[x])) for x in sorted(positions)]
        rows.append([label, v.fmt(r['q_kn_m'], 5), '\n'.join(points) or '—',
                     ', '.join(ties) or 'нет', v.fmt(r['reach'], 2) if ties else '—',
                     v.fmt(r['rise'], 2) if ties else '—', v.fmt(r['tie_mm2'], 2) if ties else '—'])
    return ('Поперечные балки после изменения · для повторного расчёта',
            ['Балка', 'Распределено, кН/м', 'X → сила вниз, всего в точке',
             'Тяги', 'Вылет, мм', 'Подъём, мм', 'Сечение тяги, мм²'], rows)


def prepare(data, mark):
    """Report only the study shown in the comparison. Never reuse the base kit order."""
    d = data
    rails = d['rails']
    beams = d['beams']
    if (len(rails) != d['count'] or len(rails) not in (1, 2) or len(beams) != 2 or
            [b['index'] for b in beams] != list(d['indices'])):
        raise ValueError('Пересчитайте положение балок и продольных связей.')
    labels = ['Б%d' % (i+1) for i in d['indices']]
    span = d['span_mm']
    walls = d['walls']
    summary = [('Выбранный элемент', d['name']), ('Масса элемента', v.mass(d['kg'])),
               ('Добавка от профилей', v.mass(d['added_kg'])),
               ('Опирание', 'Между стенами' if walls else 'К перекрытию'),
               ('Между осями балок', _mm(d['pitch_mm'])+' → '+_mm(span)),
               ('Продольные связи', '%d шт. · %s' % (len(rails), d['profile']))]
    status = (d['title'].rstrip(' .') + '. Загрузка профилей до и после — %s → %s. '
              'Проверьте соединения и основание до согласования заказа.' %
              (_pct(d['before_ratio']), _pct(d['after_ratio'])))
    notes = [
        'Сравниваем два варианта для одной и той же нагрузки. В исходной комплектации продольных связей нет.',
        'S идёт вдоль связей от оси %s к %s. X — снизу вверх по плану вдоль поперечных балок. '
        'Размеры в мм.' % tuple(labels),
        'Центр тяжести по S — %s. Смещение от середины пролёта — %s. '
        'Точки подвеса по S — %s и %s.' %
        (_mm(d['cg_mm']), _mm(d['shift_mm']), _mm(d['seats_mm'][0]), _mm(d['seats_mm'][1])),
        'Вертикальная статическая нагрузка. В расчёте предела меняется лишь масса выбранного элемента. '
        'Вес профилей и прочие нагрузки оставляем постоянными.']
    if len(rails) == 2:
        notes.append('Расстояние между продольными связями по X — %s.' %
                     _mm(rails[1]['x_mm'] - rails[0]['x_mm']))
    if d.get('iso'):
        geom = d['iso']
        notes.append('Габарит элемента вдоль S, по X и по высоте — %s × %s × %s мм.' %
                     tuple(v.fmt(geom[axis+'1'] - geom[axis+'0'], 2) for axis in ('s','x','z')))
    if d.get('space_mm') is not None:
        gap = d['space_mm'] - d['rail_depth_mm']
        if gap > 0.:
            notes.append('Под поперечиной до верха элемента — %s. Высота связи — %s. '
                         'До размещения крепежа остаётся %s.' %
                         (_mm(d['space_mm']), _mm(d['rail_depth_mm']), _mm(gap)))
        elif 'не помещается' not in status:
            status = 'Для связи с крепежом не хватает высоты. '+status
    if d.get('iso') and not walls:
        h = d['iso'].get('z_slab')
        if h is not None:
            notes.append('От осей поперечных балок до перекрытия — %s.' % _mm(h-d['iso']['z_beam']))
    if d.get('reason'):
        notes.append(d['reason'])
    for item in d.get('notes', []):
        if item and item not in notes:
            notes.append(item)

    notes.extend([v.UNITS, v.SAFETY])
    if not walls:
        notes.append('Подвесы к плите работают по вертикали. Указанная сила действует вдоль подвеса.')
    positions = [['Поперечные балки '+', '.join(labels), d['beam_profile'], '2', _mm(d['width_mm']), 'Исходная пара'],
                 ['Продольные связи', d['profile'], str(len(rails)), _mm(span), 'Добавить под балками'],
                 ['Связь с балкой', 'Подобрать крепление', str(2*len(rails)), '—', 'По узлу на каждом конце'],
                 ['Подвес груза', 'Проверить крепление', str(2*len(rails)), '—', 'По узлу в каждой точке']]
    tables = [('Состав для проверки и подбора', ['Элемент', 'Профиль или узел', 'Шт.', 'Между осями', 'Назначение'], positions),
              ('Как меняется нагрузка на пару балок',
               ['Вариант', 'Между осями', labels[0]+', кгс', labels[1]+', кгс', 'Ориентир по профилям'],
               [[label, _mm(pitch), v.fmt(d[state+'_kg'][0], 2), v.fmt(d[state+'_kg'][1], 2),
                 _limit(d.get(state+'_limit_kg'))]
                for label,state,pitch in [('До · груз', 'before', d['pitch_mm']),
                                          ('После · груз и связи', 'after', span)]])]
    contacts, profiles, supports = [], [], []
    for label, rail in zip(('Л', 'Пр'), rails):
        contacts.append([label, v.fmt(rail['x_mm'], 2), v.fmt(rail['self_kg'], 3),
                         v.fmt(rail['points_kg'][0], 2), v.fmt(rail['points_kg'][1], 2),
                         v.fmt(rail['reactions_kg'][0], 2), v.fmt(rail['reactions_kg'][1], 2)])
        profiles.append(_profile('Связь '+label, rail['result']))
    tables.append(('От груза к связям и далее к балкам, кгс',
                   ['Связь', 'X', 'Масса связи, кг', 'От груза S = '+v.fmt(d['seats_mm'][0], 2),
                    'От груза S = '+v.fmt(d['seats_mm'][1], 2), 'На стык с '+labels[0], 'На стык с '+labels[1]],
                   contacts))
    for label, b in zip(labels, beams):
        for state, tag in [('before', 'до'), ('after', 'после')]:
            key = label+' · '+tag
            profiles.append(_profile(key, b[state]))
            for t in b.get(state+'_supports', []):
                row = [key, v.name(t), v.direct(t)]
                if walls:
                    row.extend([v.vert(t), v.force(t['total'])])
                supports.append(row)
    if 'after_known_kg' in d and supports:
        checks = []
        for caption, state in [('Без связей', 'before'), ('Со связями', 'after')]:
            ratio = d.get(state+'_known_ratio')
            checks.append([caption, _pct(ratio) if ratio is not None else 'нет оценки',
                           d.get(state+'_peak') or 'уточнить', _limit(d.get(state+'_known_kg')),
                           d.get(state+'_by') or 'уточнить'])
        tables.append(('Ориентир по профилям и верхним узлам с известными пределами',
                       ['Схема', 'Загрузка сейчас', 'Где наибольшая', 'До какой массы груза', 'Что ограничивает'],
                       checks))
    tables.append(('Проверка сечений под общей нагрузкой',
                   ['Элемент', 'Пролёт', 'Напряжение, МПа', 'Прогиб', 'Предел прогиба', 'Загрузка'], profiles))
    tables.append(_conditions(beams, labels))
    if supports:
        axes = ['Поперёк стены', 'Вдоль стены', 'Вместе'] if walls else ['Усилие на плиту']
        tables.append(('Усилия на основание с учётом остальных нагрузок',
                       ['Балка', 'Узел'] + axes, supports))
    else:
        notes.append('Усилия на основание не переданы. Уточните узлы крепления балок до заказа.')
    questions = [
        'Подходит ли вариант со связями? Укажите допустимую массу груза и необходимое усиление. '
        'Уточните условия монтажа и ограничения при вибрации.',
        'Подберите соединение на каждом конце связи и крепления в точках подвеса. '
        'Укажите артикулы, расчётные нагрузки и требуемые отступы от торцов.',
        'Проверьте крепления к %s. Каковы допустимые вырыв и сдвиг с учётом их совместного действия, '
        'материала основания, шага анкеров и расстояний до кромок?' % ('стенам' if walls else 'перекрытию'),
        'Укажите длины реза, припуски, заготовки и полный комплект для выбранного варианта. '
        'Отметьте, какие исходные детали можно оставить и какие нужно заменить.']
    return dict(mark=mark, title='Подвес с продольными связями и без них',
                status=status, summary=summary, notes=notes, tables=tables, questions=questions,
                order=[], sources=[span_catalog.PDF, v.ANCHOR_SOURCE, v.UNIT_SOURCE])


def visuals(data, canvas):
    # Keep the actual plan and add a diagram for the governing profile of each kind.
    from System.Windows.Controls import Canvas
    from System.Windows.Media import Brushes
    from . import beam_plot
    shots = [('План подвеса с продольными связями', canvas)]

    if data.get('iso'):
        from . import span_bridge_iso
        view = Canvas()
        view.Width, view.Height = 710., 335.
        view.Background = Brushes.White
        span_bridge_iso.draw(view, data)
        shots.append(('Изометрия подвеса · расположение профилей и груза', view))

    def diagram(title, result):
        chart = Canvas()
        chart.Width, chart.Height = 720., 435.
        chart.Background = Brushes.White
        beam_plot.draw(chart, result)
        shots.append((title, chart))

    beam = max(data['beams'], key=lambda b: span_auto.ratio(b['after']))
    support = 'крепления к стенам' if data['walls'] else 'подвесы к плите'
    diagram('Эпюры · балка Б%d со связями · ось X · %s' %
            (beam['index']+1, support), beam['after'])
    # When all equipment loads coincide with the supports the solver excludes
    # them from bending. A diagram of just the bare rail would be misleading.
    if data['span_mm'] > data['pitch_mm']:
        j, rail = max(enumerate(data['rails']), key=lambda pair: pair[1]['ratio'])
        diagram('Эпюры · связь %s · ось S от Б%d · концы подвешены к балкам' %
                (('Л', 'Пр')[j], data['indices'][0]+1), rail['result'])
    return shots


def save(window, data, canvas, mark):
    from System.Windows import MessageBox
    from . import frame_request
    try:
        path = frame_request.save(window, prepare(data, mark), visuals(data, canvas))
        if path:
            MessageBox.Show(window, 'Запрос сохранён на компьютере.\n'+path, 'Рама · Без отправки')
        return path
    except Exception as exc:
        MessageBox.Show(window, 'Не удалось подготовить запрос. '+unicode(exc), 'Рама')
