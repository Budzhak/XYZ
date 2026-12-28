# -*- coding: utf-8 -*-
"""Связи деталей эскиза. Все идентификаторы относятся к полной исходной схеме."""
from __future__ import unicode_literals

BOLTS = ('09384003', 'bolt.down', 'bolt.y')
SADDLES = ('saddle', 'saddle41', 'saddle62')


def attach(items, card):
    """Каждый болт идёт за своей скобой/уголком, шайбы и гайки ссылаются на болт."""
    bases = [p for p in items if p['role'] == 'base']
    posts = [p for p in items if p['role'] == 'post']
    longs = [p for p in items if p['role'] == 'long']
    crosses = [p for p in items if p['role'] == 'cross']
    # В db и в первом типе L/S стойка закреплена на продольной балке.
    on_cross = card and (card['series'] in ('H', 'N') or card['node'] != 1)
    def nearest(parts, p):
        return min(parts, key=lambda a: (a['x']-p['x'])**2+(a['y']-p['y'])**2)
    for i, b in enumerate(bases):
        if on_cross:
            bar = nearest(crosses, b)
            if abs(b['x']-bar['x']) < .01:
                b['station'] = bar['id']
        if posts:
            b['pair'] = posts[i]['id']
            posts[i]['pair'] = b['id']
    joint = None
    for p in items:
        if p['role'] != 'fix':
            continue
        key = p['key']
        if 'bolt_index' in p:
            b = items[p['bolt_index']]
            p['needs'] = (b['id'],)
            b.setdefault('metals', []).append(p['id'])
        elif key in BOLTS:
            if joint is None:
                raise ValueError('У болта нет соединения.')
            p['needs'] = (joint['id'],)
        elif key in ('cap21.end', 'cap41.end'):
            beam = nearest(crosses if p['rot'] % 180 else longs, p)
            p['needs'] = (beam['id'],)
        elif key in SADDLES:
            joint = p
            p['needs'] = (nearest(crosses, p)['id'], nearest(longs, p)['id'])
        else:
            joint = p
            post = nearest([q for q in posts if q['rot'] == p['rot']] or posts, p)
            beam = nearest(crosses if on_cross else longs, post)
            p['needs'] = ((post['id'],) if key == '09379005' else (post['id'], beam['id']))


def linked(items, ids, exclude=False):
    """Зависимости разрешаются по исходным связям, без повторной нумерации."""
    present = set(p['id'] for p in items)
    gone = set(ids).intersection(present)
    while True:
        before = len(gone)
        stations = {}
        for p in items:
            if p.get('station'):
                stations.setdefault(p['station'], []).append(p['id'])
            if exclude and (p.get('pair') in gone or p.get('station') in gone):
                gone.add(p['id'])
            if any(parent in gone for parent in p.get('needs', ())):
                gone.add(p['id'])
            if gone.intersection(p.get('metals', ())):
                gone.add(p['id'])
        if exclude:
            for cross, pair in stations.items():
                if len(pair) == 2 and gone.issuperset(pair):
                    gone.add(cross)
        if len(gone) == before:
            return gone


def middle(items):
    bases = [p for p in items if p['role'] == 'base']
    if not bases:
        return set()
    ends = {min(p['x'] for p in bases),max(p['x'] for p in bases)}
    return set(p['id'] for p in bases if p['x'] not in ends)


def retain(items, excluded):
    omitted = linked(items, excluded, True)
    kept = [p for p in items if p['id'] not in omitted]
    if not any(p['role'] != 'fix' for p in kept):
        raise ValueError('Нельзя исключить всю раму. Верните часть деталей.')
    return kept, [p for p in items if p['id'] in omitted]
