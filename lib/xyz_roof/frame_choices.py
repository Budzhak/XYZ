# -*- coding: utf-8 -*-
"""Сравнение карт H. auto отвечает только за выделение первой строки в окне."""
from __future__ import unicode_literals

import os
from decimal import InvalidOperation

if globals().get('__package__'):
    from . import picker
else:
    import picker


def _stop(reason):
    return dict(cards=[], reason=reason, auto=False)


def recommend(l, b, h, load, mass=None, data_dir=None):
    """L, B — монтажная посадка в мм, H — высота в мм. Оси не меняются.

    load — расчётная нагрузка в кг либо None. mass — известная масса
    оборудования в кг. Без расчёта она лишь исключает заведомо слабые рамы.
    Наличие моделей определяется по реестру. Проверку файлов выполняет загрузчик.
    """
    try:
        l = picker._positive(l, 'Посадочная длина L, мм')
        b = picker._positive(b, 'Посадочная ширина B, мм')
        h = picker._positive(h, 'Высота H, мм')
        if mass is not None:
            mass = picker._positive(mass, 'Масса оборудования, кг')
        if load is not None:
            load = picker._positive(load, 'Расчётная нагрузка, кг')
            if mass is not None and mass > load:
                return _stop('Расчётная нагрузка меньше массы оборудования. Проверьте ввод.')
    except ValueError as exc:
        return _stop(exc.args[0])
    except (InvalidOperation, OverflowError):
        return _stop('Проверьте значения размеров и нагрузки.')

    directory = data_dir if data_dir is not None else os.path.dirname(os.path.abspath(__file__))
    try:
        catalog, index = picker._catalog(directory)
        models = picker._read(directory, 'models.json')['models']
        if not isinstance(models, dict) or not all(isinstance(m, dict) for m in models.values()):
            raise ValueError()
    except (IOError, OSError, TypeError, ValueError, KeyError, IndexError):
        return _stop('Не удалось прочитать карты H или реестр моделей.')

    at_height = [c for c in catalog if c['height'] == h]
    if not at_height:
        heights = ', '.join('%d' % n for n in sorted(set(c['height'] for c in catalog)))
        return _stop('Нет карт H для такой высоты. В таблице указано %s мм.' % heights)
    fits = [c for c in at_height if l <= c['length'] and b <= c['width']]
    if not fits:
        return _stop('Посадочные размеры L и B выходят за пределы карт H.')

    minimum = load if load is not None else mass
    cards = []
    for candidate in fits:
        if minimum is not None and candidate['load_kg'] < minimum:
            continue
        card = candidate.copy()
        required = set(p['sku'] for p in card['parts'])
        card['missing_models'] = sorted(required.difference(models))
        card['spec_only'] = sorted(s for s in required.intersection(models)
                                   if models[s].get('geometry') is not True)
        card['unconfirmed_skus'] = sorted(
            s for s in required if not isinstance(index.get(s), dict)
            or index[s].get('status') != 'exact')
        cards.append(card)
    if not cards:
        field = 'Масса оборудования' if load is None else 'Расчётная нагрузка'
        return _stop('%s превышает предел для этой посадки, %d кг.' %
                     (field, max(c['load_kg'] for c in fits)))

    # Площадь оборудования постоянна для всех вариантов одной выборки.
    cards.sort(key=lambda c: (c['length'] * c['width'], c['supports'], c['load_kg']))
    if load is not None:
        reason = 'Отбор по посадке и расчётной нагрузке. Требуется проверка условий монтажа.'
    elif mass is not None:
        reason = 'По посадке и массе оборудования. Для выбора нужна расчётная нагрузка.'
    else:
        reason = 'Только по посадке и высоте. Для выбора нужна расчётная нагрузка.'
    return dict(cards=cards, reason=reason, auto=load is not None)


def bom(card):
    """Строки спецификации одной рамы. Продольные и поперечные отрезки раздельно."""
    lines = []
    for part in card['parts']:
        sku = part['sku']
        count = '%d шт.' % part['qty']
        if part['length_mm'] is not None:
            count = '%d отр. по %d мм' % (part['qty'], part['length_mm'])
        notes = []
        if sku in card.get('missing_models', ()):
            notes.append('нет модели')
        if sku in card.get('spec_only', ()):
            notes.append('только для спецификации')
        if sku in card.get('unconfirmed_skus', ()):
            notes.append('сверить артикул')
        suffix = ' · ' + ', '.join(notes) if notes else ''
        lines.append('%s · %s — %s%s' % (sku, part['name'], count, suffix))
    return lines
