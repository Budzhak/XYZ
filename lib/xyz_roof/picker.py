# -*- coding: utf-8 -*-
"""Отбор комплектов H для сравнения. Инженерный расчёт и монтаж не выполняются."""
from __future__ import unicode_literals

import io
import json
import os
import re
from decimal import Decimal, InvalidOperation


try:
    _TEXT = (basestring,)
    _INT = (int, long)
except NameError:
    _TEXT = (str,)
    _INT = (int,)


def _positive(value, label):
    if value is None or (isinstance(value, _TEXT) and not value.strip()):
        raise ValueError('Не указано поле «%s».' % label)
    if isinstance(value, _TEXT):
        value = value.strip().replace(',', '.')
        if not re.match(r'^[+]?[0-9]+(?:[.][0-9]+)?$', value):
            raise ValueError('В поле «%s» нужно число без единиц измерения.' % label)
    elif isinstance(value, float):
        value = repr(value)
    elif isinstance(value, bool) or not isinstance(value, _INT + (Decimal,)):
        raise ValueError('Некорректное значение в поле «%s».' % label)
    number = Decimal(value)
    if not number.is_finite() or number <= 0:
        raise ValueError('В поле «%s» нужно конечное число больше нуля.' % label)
    return number


def _read(directory, filename):
    with io.open(os.path.join(directory, filename), 'r', encoding='utf-8-sig') as source:
        return json.load(source)


def _check_sku(sku):
    if not isinstance(sku, _TEXT) or not re.match(r'^[0-9]{8}\Z', sku):
        raise ValueError('Артикул должен состоять из восьми цифр.')


def _check_int(value):
    if isinstance(value, bool) or not isinstance(value, _INT) or value <= 0:
        raise ValueError('Ожидалось положительное целое число в карте.')


def _catalog(directory):
    catalog = _read(directory, 'h.json')
    index = _read(directory, 'sku.json')
    cards = catalog['cards']
    if (catalog['series'] != 'H' or not isinstance(index, dict)
            or not isinstance(cards, list) or not cards):
        raise ValueError('Неверная серия или структура каталога.')
    seen = set()
    for card in cards:
        if (not card['code'] or card['code'] in seen
                or not isinstance(card['parts'], list) or not card['parts']):
            raise ValueError('Проверьте код и состав комплекта.')
        seen.add(card['code'])
        for field in ('length', 'width', 'height', 'load_kg', 'supports'):
            _check_int(card[field])
        for part in card['parts']:
            _check_sku(part['sku'])
            _check_int(part['qty'])
            if not part['name']:
                raise ValueError('Не заполнено название детали.')
            if part['length_mm'] is not None:
                _check_int(part['length_mm'])
    return cards, index


def _reject(reason):
    return dict(status='rejected', allow_install=False, reason=reason, candidates=[])


def select_cards(length_mm=None, width_mm=None, height_mm=None, design_load_kg=None,
                 model_skus=(), data_dir=None):
    """Вернуть все кандидаты в исходном порядке таблицы, без поворота осей.

    L и B задаются по посадке. H должна совпасть с картой. design_load_kg
    задаёт проектировщик с учётом воздействий. Масса оборудования не читается.
    model_skus содержит подтверждённые коды исходных моделей, с ведущими нулями.
    В parts сохранены количество отрезков и длина каждого для одной рамы.
    """
    try:
        length = _positive(length_mm, 'Посадочная длина L, мм')
        width = _positive(width_mm, 'Посадочная ширина B, мм')
        height = _positive(height_mm, 'Высота H, мм')
        load = _positive(design_load_kg, 'Расчётная нагрузка, кг')
    except ValueError as exc:
        return _reject(exc.args[0])
    except (InvalidOperation, OverflowError):
        return _reject('Проверьте формат размеров и расчётной нагрузки.')

    if isinstance(model_skus, _TEXT):
        return _reject('Передайте набор артикулов моделей.')
    try:
        available = set(model_skus)
        for sku in available:
            _check_sku(sku)
    except (ValueError, TypeError):
        return _reject('Укажите артикулы моделей как строки из восьми цифр.')
    try:
        folder = data_dir if data_dir is not None else os.path.dirname(os.path.abspath(__file__))
        cards, index = _catalog(folder)
    except (IOError, OSError, ValueError, TypeError, KeyError, IndexError):
        return _reject('Не удалось проверить карты H. Проверьте файлы h.json и sku.json.')

    at_height = [c for c in cards if c['height'] == height]
    if not at_height:
        values = ', '.join('%d' % h for h in sorted(set(c['height'] for c in cards)))
        return _reject('Нет карт на эту высоту. В серии H указано %s мм.' % values)
    fits = [c for c in at_height if length <= c['length'] and width <= c['width']]
    if not fits:
        return _reject('Посадочные размеры L и B выходят за пределы карт при заданной высоте.')
    candidates = []
    for card in fits:
        if load > card['load_kg']:
            continue
        # Уникальные коды нужны только для сверки. Строки раскроя сохраняем отдельно.
        required = set(p['sku'] for p in card['parts'])
        card['missing_models'] = sorted(required - available)
        card['unconfirmed_skus'] = sorted(
            sku for sku in required if not isinstance(index.get(sku), dict)
            or index[sku].get('status') != 'exact')
        candidates.append(card)
    if not candidates:
        limit = max(c['load_kg'] for c in fits)
        return _reject('Для этой посадки и высоты нагрузка превышает предел %d кг.' % limit)
    return dict(status='preliminary', allow_install=False,
                reason='Предварительный отбор по таблице H. Монтаж не разрешён.',
                candidates=candidates)
