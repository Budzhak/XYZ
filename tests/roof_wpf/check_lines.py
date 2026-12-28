# -*- coding: utf-8 -*-
"""Exercise both actual WPF bitmaps and audit every primary Panel.add call."""
from __future__ import print_function, unicode_literals
from collections import Counter
import math
import traceback
from System.Diagnostics import Stopwatch
from xyz_roof import assembly, schedule_data, sheet_render as sh


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def finite(values, key):
    for x in values:
        if math.isnan(x) or math.isinf(x):
            raise AssertionError('non-finite coordinate %s %r' % (key, values))


def build(card, edits, length):
    n = card['supports']//2 if card else 3
    h = card['height'] if card else 1000
    b = 771 if not card or card['series'] == 'H' else card['width']
    l = length or (card['length'] if card else 1600)
    data = assembly.make(l,b,h,n,card,True,bool(edits.get('_excluded')))
    config = assembly.edit(data,card,edits,sh._assets())
    layout = (config['length'],config['width'],config['height'],n,0,0,0,0,card)
    selected = {'items':[dict(id=101, uid='demo-101', name='AHU-1')]}
    return schedule_data.build(config, layout, selected, bool(edits))


def audit(items, exploded, selected=None):
    expected = Counter(p['id'] for p in items)
    seen = {}
    actual = sh.Panel.add
    line = sh._line
    leaders = sh._leaders
    shafts = []
    def add(panel, p, at, *args, **kwargs):
        ident = p['id']
        finite(at, ident)
        finite(tuple(p['scale'])+(p['rot'],p['x'],p['y'],p['z']),ident)
        if panel.width > sh.W / 2. and not exploded:
            require(tuple(at) == (p['x'],p['y'],p['z']), 'assembly moved '+ident)
        n = panel.model.Children.Count
        result = actual(panel, p, at, *args, **kwargs)
        require(panel.model.Children.Count > n, 'no WPF mesh for '+ident)
        finite(panel.centres[ident], ident)
        seen.setdefault(panel, []).append(ident)
        return result
    def checked_line(canvas, a, b, *args, **kwargs):
        finite(a, 'line start')
        finite(b, 'line end')
        return line(canvas, a, b, *args, **kwargs)
    def checked_leaders(canvas, marks, *args, **kwargs):
        # The renderer draws each shaft from its part anchor to its landing.
        # Collect only the first line at each anchor in a separate pass.
        anchors = Counter((m[0],m[1]) for m in marks)
        def record(canvas, a, b, *opts, **props):
            if anchors[a]:
                shafts.append((a,b))
                anchors[a] -= 1
            return checked_line(canvas, a, b, *opts, **props)
        sh._line = record
        try:
            leaders(canvas, marks, *args, **kwargs)
        finally:
            sh._line = checked_line
        require(marks and len(shafts) == len(marks), 'leader missing')
    sh._leaders = checked_leaders
    sh.Panel.add = add
    sh._line = checked_line
    try:
        bitmap = sh.preview(items, exploded, selected)
    finally:
        sh._leaders = leaders
        sh.Panel.add = actual
        sh._line = line
    require(bitmap.IsFrozen and (bitmap.PixelWidth,bitmap.PixelHeight) == (sh.W,sh.H), 'invalid bitmap')
    # The main viewport spans most of the canvas. Miniature panels are independent.
    main = [p for p in seen if p.width > sh.W / 2.]
    require(len(main) == 1, 'main panels %d' % len(main))
    panel = main[0]
    for q in seen:
        finite((q.scale,q.x0,q.y0), 'projection')
        for pair in q.bounds:
            finite(pair, 'mesh bounds')
        for k, point in q.centres.items():
            finite(q.xy(point), k)
    require(expected == Counter(p['id'] for p in items), 'payload ids changed')
    got = Counter(seen[panel])
    missing = expected-got
    extra = got-expected
    require(got == expected, 'expected=%d got=%d missing=%d %s extra=%d %s' %
            (len(items),len(seen[panel]),sum(missing.values()),','.join(sorted(missing)[:3]),
             sum(extra.values()),','.join(sorted(extra)[:3])))
    check_leaders(shafts)
    return len(seen[panel])


def side(a, b, point):
    return ((b[0]-a[0])*(point[1]-a[1])
            - (b[1]-a[1])*(point[0]-a[0]))


def check_leaders(segments):
    # Check actual leader shafts, excluding white underlays and landing lines.
    global pairs, crossings
    found = 0
    for i, (a, b) in enumerate(segments):
        for c, d in segments[:i]:
            pairs += 1
            if (side(a,b,c)*side(a,b,d) < 0 and
                    side(c,d,a)*side(c,d,b) < 0):
                found += 1
    crossings += found
    require(not found, '%d leader crossings' % found)


pairs = crossings = 0


def test():
    cards = [c for c in assembly.catalog() if not c.get('blocked')]
    require(len(cards)==23,'unexpected number of available cards %d' % len(cards))
    h = next(c for c in cards if c['series'] == 'H' and c['supports'] == 6)
    cases = [('card%02d-%s' % (i+1, c['series']),c,{},None) for i,c in enumerate(cards)]
    cases.extend([
        ('db',None,{},None),
        ('939',h,{'_excluded':{'base2','base5'},'_compact':True},939),
        ('no-post1',h,{'_excluded':{'post1'}},None),
        ('no-cross2',h,{'_excluded':{'cross2'}},1121),
        ('mixed',h,{'_excluded':{'cross2'},'long1':'09370002','long2':'09370002','base1':'09386008'},939)
    ])
    passed = failed = total = 0
    timer = Stopwatch.StartNew()
    for name, card, edits, length in cases:
        payload = build(card, edits, length)
        items = payload['drawing']
        ids = set(p['id'] for p in items)
        require(items and len(items) == len(ids), name+' duplicate or empty payload')
        require(not ids.intersection(edits.get('_excluded',())),name+' excluded id still present')
        require(Counter(p['pos'] for p in items)==dict((r['pos'],r['qty']) for r in payload['rows']),name+' row mismatch')
        if name == '939':
            require(payload['dimensions_mm']==[939,771,700] and len(items)==108 and len(payload['rows'])==10, '939 unexpected payload')
            require(sum(p['role']=='base' for p in items)==4 and not ids.intersection(('post2','post5')), '939 supports')
            require(sum(p['pos']=='08' and p['key']=='09374001' for p in items)==4,'939 four braces')
        for selected in ([None,'07','08','10'] if name=='939' else [None]):
            for exploded in (False,True):
                label = '%s %s %s' % (name,'exploded' if exploded else 'assembled',selected or '-')
                try:
                    count = audit(items, exploded, selected)
                    print('PASS %s count=%d' % (label,count))
                    passed += 1
                    total += count
                except AssertionError as error:
                    print('FAIL %s %s' % (label,error))
                    failed += 1
                except Exception:
                    print('ERROR '+label)
                    traceback.print_exc()
                    failed += 1
    print('%d cases / %d passed / %d failed / %d verified parts / %d ms' %
          (len(cases),passed,failed,total,timer.ElapsedMilliseconds))
    print('%d leader pairs / %d crossings' % (pairs, crossings))
    require(not failed,'%d failures' % failed)


try:
    test()
except:
    traceback.print_exc()
    raise
