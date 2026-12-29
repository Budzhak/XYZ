# -*- coding: utf-8 -*-
"""Check the sketched anchor axes against actual, continuous solid intersections in mm."""
from __future__ import unicode_literals

from . import span_site as site
from .span_place import _world

_DEPTH = 80.
_OUT = 20.


def _probe(kit, part):
    axis = kit['axis']
    if axis not in (0, 1):
        raise ValueError('axis')
    d = 1-axis if kit['walls'] else 2
    a, b = [_world(axis, kit['origin'], part[k]) for k in ('a', 'b')]
    if (abs(abs(b[d]-a[d])-_DEPTH-_OUT) > .001 or
            any(abs(b[k]-a[k]) > .001 for k in range(3) if k != d)
            or (d == 2 and a[d] < b[d])):
        raise ValueError('axis')
    # span_site's floor mesh test expects a bottom-to-top ray.
    ray = (a, b) if a[d] < b[d] else (b, a)
    return ray, a[d], b[d]


def _problem(segments, a, b, tol=site._TOL):
    """a is the embedded endpoint, b is outside. Do not join disconnected layers."""
    direction = 1. if b > a else -1.
    spans = [sorted(((lo-a)*direction, (hi-a)*direction)) for lo, hi in segments]
    if not spans:
        return 'miss'
    if any(hi > _DEPTH+tol for lo, hi in spans):
        return 'face'
    if not any(lo <= tol and hi >= _DEPTH-tol for lo, hi in spans):
        return 'depth'
    return ''


def _backend():
    from . import frame_selection as fs
    return fs.DB, fs._options


def check(doc, kit):
    """Return review notes only. A successful check confirms geometry along the axes."""
    if doc is None:
        return ['Нет модели для проверки оснований анкеров.']
    opts = section = None
    try:
        anchors = [p for p in kit['parts'] if p['kind'] == 'anchor']
        if not anchors:
            return ['В эскизе нет анкеров для проверки основания.']
        probes = [_probe(kit, p) for p in anchors]
        rays = [v[0] for v in probes]
        d = 1-kit['axis'] if kit['walls'] else 2
        target = 'стены' if kit['walls'] else 'перекрытия'
        db, options = _backend()
        cat = db.BuiltInCategory.OST_Walls if kit['walls'] else db.BuiltInCategory.OST_Floors
        skipped = []
        docs = list(site._objects(doc, db, skipped))
        opts = options()
        section = db.SolidCurveIntersectionOptions()
        hits = site._trace(db, docs, cat, rays, d, opts, section)
        if len(hits) != len(anchors):
            raise ValueError('incomplete')
        groups = {}
        for p, (_, start, end), segments in zip(anchors, probes, hits):
            reason = _problem(segments, start, end)
            if reason:
                groups.setdefault(reason, []).append(p.get('node','')+' ('+p.get('key','?')+')')
        labels = (
            ('miss', ('Нет данных о пересечении с телом ' if skipped else
                      'Анкер не пересекает тело ') + target),
            ('depth', 'Не подтверждены сплошные 80 мм в теле '+target),
            ('face', 'Тело '+target+' выступает за плоскость крепления'))
        return ['%s. Анкеров — %d. %s%s' % (msg,len(groups[k]),', '.join(groups[k][:3]),
                 '…' if len(groups[k]) > 3 else '') for k,msg in labels if k in groups]
    except Exception as exc:
        reason = exc.args[0] if isinstance(exc, ValueError) and exc.args else ''
        if reason in ('mesh', 'mesh limit'):
            return ['Сетка IFC мешает проверить основание всех анкеров.']
        if reason == 'limit':
            return ['Превышен лимит проверки оснований анкеров. Сузьте выборку.']
        if reason == 'axis':
            return ['Проверьте оси анкеров и их заглубление в основание.']
        return ['Не удалось проверить все анкеры в модели. Уточните основания.']
    finally:
        if section is not None:
            section.Dispose()
        if opts is not None:
            opts.Dispose()
