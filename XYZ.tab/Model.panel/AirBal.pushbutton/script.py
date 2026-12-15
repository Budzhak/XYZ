# -*- coding: utf-8 -*-
__title__ = u"Воздушный\nбаланс"
__author__ = u"db"
__doc__ = u"""Воздушный баланс помещений: приток и вытяжка из воздухораспределителей модели против расчётных
значений в параметрах пространств, небаланс каждого помещения и переток через двери к соседям.

Шаг 1 «Где и что считать»: уровни или выделенные пространства; параметры расчётного притока и вытяжки;
типы систем, которые входят в баланс (рециркуляция кондиционеров — нет); допуск.
Шаг 2 «Проба»: помещения, небаланс, переток по дверям (двери — из модели и связей, в т.ч. IFC),
распределители. «В Excel» — все вкладки одним файлом.
Пока не нажато «Применить», модель не меняется. «Применить»: раскраска активного плана фильтрами
«db_Баланс_…» и/или стрелки перетока у дверей одного выбранного помещения. Отмена — Ctrl+Z.

Код: lib/xyz_airbal.py."""

import os
import io
import sys

import clr
clr.AddReference('System.Data')
from System.Data import DataTable
import System
from System.Collections.Generic import List

from pyrevit import revit, DB
import xyz_forms as forms
import xyz_settings as xs
sys.modules.pop('xyz_airbal', None)
import xyz_airbal as ab

from System.Windows import (Thickness, Visibility, HorizontalAlignment, VerticalAlignment, FontWeights,
                            TextWrapping, ResizeMode, SizeToContent)
from System.Windows.Controls import (StackPanel, WrapPanel, TextBlock, CheckBox, RadioButton, ComboBox,
                                     ComboBoxItem, TextBox, Button, ScrollViewer, ScrollBarVisibility,
                                     Orientation, TabControl, TabItem, DataGrid)

doc = revit.doc
uidoc = revit.uidoc
B = forms._brush
TITLE = u'Воздушный баланс'
KEY = 'airbal'

st = dict(xs.get(KEY) or {})
VIEW = doc.ActiveView
SEL = [i for i in uidoc.Selection.GetElementIds()
       if doc.GetElement(i) is not None and doc.GetElement(i).Category is not None
       and ab._iv(doc.GetElement(i).Category.Id) == int(DB.BuiltInCategory.OST_MEPSpaces)]
LEVELS = ab.spaces_by_level(doc)
ALL_SP = [s for k, e, ss in LEVELS for s in ss]
FLOW_PARAMS = ab.flow_params(ALL_SP)
S = {'terms': None, 'stat': None, 'rows': [], 'flows': [], 'info': {}, 'ops': [], 'room': None, 'tabs': []}


def view_level():
    try:
        lv = VIEW.GenLevel
        return lv.Name if lv is not None else None
    except Exception:
        return None


def load_terms():
    S['terms'], S['stat'] = ab.terminals(doc, st.get('skip', ab.DEF_SKIP), st.get('qsrc', 'conn'))


# ------------------------------------------------------------------ мелочи интерфейса
def txt(t, bold=False, muted=False, size=None, wrap=True, margin=None):
    tb = TextBlock()
    tb.Text = t
    if bold:
        tb.FontWeight = FontWeights.SemiBold
        tb.Foreground = B(forms.GREEN)
    if muted:
        tb.Foreground = B(forms.MUTE)
    if size:
        tb.FontSize = size
    if wrap:
        tb.TextWrapping = TextWrapping.Wrap
    tb.Margin = margin or Thickness(0, 0, 0, 4)
    return tb


def btn(t, handler, primary=False, margin=None):
    b = Button()
    b.Content = t
    b.MinWidth = 80
    b.Margin = margin or Thickness(8, 0, 0, 0)
    b.Padding = Thickness(10, 3, 10, 3)
    if primary:
        b.IsDefault = True
    b.Click += handler
    return b


def combo(items, current, width):
    cb = ComboBox()
    cb.Width = width
    cb.Margin = Thickness(0, 0, 12, 0)
    sel = None
    for it in items:
        key, label = it if isinstance(it, tuple) else (it, it)
        ci = ComboBoxItem()
        ci.Content = label
        ci.Tag = key
        cb.Items.Add(ci)
        if key == current:
            sel = ci
    if sel is not None:
        cb.SelectedItem = sel
    elif cb.Items.Count:
        cb.SelectedIndex = 0
    return cb


def cval(cb):
    it = cb.SelectedItem
    return it.Tag if it is not None else None


def field(value, width=50):
    tb = TextBox()
    tb.Text = u'%g' % value
    tb.Width = width
    tb.Margin = Thickness(4, 0, 12, 0)
    return tb


def fnum(tb, default):
    try:
        return float((tb.Text or u'').replace(u',', u'.'))
    except Exception:
        return default


def line(*els):
    sp = StackPanel()
    sp.Orientation = Orientation.Horizontal
    sp.Margin = Thickness(4, 2, 0, 4)
    for e in els:
        if not isinstance(e, System.Windows.UIElement):
            e = txt(e, wrap=False, margin=Thickness(0, 3, 6, 0))
        sp.Children.Add(e)
    return sp


def scroll(el, h):
    sv = ScrollViewer()
    sv.VerticalScrollBarVisibility = ScrollBarVisibility.Auto
    sv.HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled
    sv.Height = h
    sv.Content = el
    return sv


# ------------------------------------------------------------------ окно
dlg = forms._Dialog(TITLE, width=1180)
dlg.ResizeMode = ResizeMode.CanResize
dlg.SizeToContent = SizeToContent.Manual
dlg.Height = 780
dlg.response = None


def set_footer(buttons):
    dlg.footer.Children.Clear()
    for b in buttons:
        dlg.footer.Children.Add(b)


def set_body(el, step):
    dlg.body.Children.Clear()
    dlg.body.Children.Add(el)
    dlg._s.Text = [u'Шаг 1 из 2 — где и что считать', u'Шаг 2 из 2 — проба (модель ещё не менялась)'][step]
    dlg._s.Visibility = Visibility.Visible


# ================================================================== ШАГ 1
W1 = {}


def step1():
    if S['terms'] is None:
        load_terms()
    p = StackPanel()
    p.Children.Add(txt(u'Какие помещения (пространства MEP)', bold=True))
    r_sel = RadioButton()
    r_sel.GroupName = 'ab_scope'
    r_sel.Content = u'Выделенные пространства (%d)' % len(SEL)
    r_sel.IsEnabled = len(SEL) > 0
    r_lv = RadioButton()
    r_lv.GroupName = 'ab_scope'
    r_lv.Content = u'По уровням:'
    (r_sel if (st.get('scope') == 'selection' and SEL) else r_lv).IsChecked = True
    for r in (r_sel, r_lv):
        r.Margin = Thickness(4, 2, 0, 2)
        p.Children.Add(r)
    wp = WrapPanel()
    wp.Margin = Thickness(22, 0, 0, 0)
    vl = view_level()
    saved = st.get('levels')
    names = [k for k, e, ss in LEVELS]
    if vl in names:
        on = [vl]                      # по умолчанию — уровень активного плана, не вся модель
    elif saved:
        on = [n for n in saved if n in names]
    else:
        on = names[:1]
    W1['levels'] = []
    for k, e, ss in LEVELS:
        cb = CheckBox()
        cb.Content = u'%s (%d)' % (k or u'без уровня', len(ss))
        cb.IsChecked = k in on
        cb.Margin = Thickness(0, 2, 14, 2)
        wp.Children.Add(cb)
        W1['levels'].append((k, cb))
    p.Children.Add(wp)
    W1['scope'] = (r_sel, r_lv)

    p.Children.Add(txt(u'Расчётные значения — параметры пространства', bold=True, margin=Thickness(0, 12, 0, 4)))
    c_sup = combo(FLOW_PARAMS, st.get('p_sup') or ab.DEF_SUP, 300)
    c_exh = combo(FLOW_PARAMS, st.get('p_exh') or ab.DEF_EXH, 300)
    p.Children.Add(line(u'приток:', c_sup, u'вытяжка:', c_exh))
    W1['p_sup'], W1['p_exh'] = c_sup, c_exh

    p.Children.Add(txt(u'Воздухораспределители модели', bold=True, margin=Thickness(0, 12, 0, 4)))
    c_q = combo(ab.QSRC, st.get('qsrc', 'conn'), 230)
    t_skip = TextBox()
    t_skip.Text = st.get('skip', ab.DEF_SKIP)
    t_skip.Width = 300
    p.Children.Add(line(u'расход распределителя:', c_q, u'вне пространств не замечать семейства со словами:', t_skip))
    p.Children.Add(txt(u'У многосекционных щелевых диффузоров параметр «Расход» — это расход одного соединителя; '
                       u'«сумма по соединителям» даёт расход всего диффузора.', muted=True, size=12,
                       margin=Thickness(4, 0, 0, 4)))
    W1['qsrc'], W1['skip'] = c_q, t_skip

    p.Children.Add(txt(u'Типы систем, которые входят в баланс', bold=True, margin=Thickness(0, 12, 0, 4)))
    sts = ab.system_types(S['terms'])
    off = st.get('off_types')
    tp = StackPanel()
    W1['types'] = []
    for k, n, a, b in sts:
        cb = CheckBox()
        cb.Content = u'%s — %d шт.; приток %d, вытяжка %d м³/ч' % (k, n, round(a), round(b))
        cb.IsChecked = (k not in off) if off is not None else (not ab.recirc_guess(k))
        cb.Margin = Thickness(4, 2, 0, 2)
        tp.Children.Add(cb)
        W1['types'].append((k, cb))
    p.Children.Add(tp)
    p.Children.Add(txt(u'Рециркуляция кондиционеров (подача и забор внутреннего блока) воздух в помещение не добавляет — '
                       u'снимите её типы систем, иначе она сложится с вентиляцией. Выбор запоминается.',
                       muted=True, size=12, margin=Thickness(4, 0, 0, 4)))

    p.Children.Add(txt(u'Допуск и переток', bold=True, margin=Thickness(0, 12, 0, 4)))
    t_abs = field(float(st.get('tol_abs', 5.0)))
    t_pct = field(float(st.get('tol_pct', 5.0)))
    p.Children.Add(line(u'сходится, если разница не больше', t_abs, u'м³/ч или', t_pct, u'% расчёта'))
    W1['tol_abs'], W1['tol_pct'] = t_abs, t_pct
    u1 = RadioButton()
    u1.GroupName = 'ab_use'
    u1.Content = u'Переток считать по модели (приток − вытяжка распределителей)'
    u2 = RadioButton()
    u2.GroupName = 'ab_use'
    u2.Content = u'Переток считать по расчёту (параметры пространства)'
    (u2 if st.get('use') == 'calc' else u1).IsChecked = True
    for r in (u1, u2):
        r.Margin = Thickness(4, 2, 0, 2)
        p.Children.Add(r)
    W1['use'] = (u1, u2)
    lk = CheckBox()
    lk.Content = u'Двери брать и из связей (RVT, IFC)'
    lk.IsChecked = bool(st.get('links', True))
    lk.Margin = Thickness(4, 4, 0, 2)
    p.Children.Add(lk)
    W1['links'] = lk
    p.Children.Add(txt(u'Переток — оценка: каждая дверь считается одинаковым сопротивлением, небаланс помещения расходится '
                       u'по дверям к соседям и наружу. Подрезы дверей и щели не учитываются.', muted=True, size=12,
                       margin=Thickness(4, 0, 0, 4)))
    set_body(scroll(p, 600), 0)
    set_footer([btn(u'Отмена', lambda s, e: dlg.Close()), btn(u'Посчитать →', go2, primary=True)])


def read1():
    old = (st.get('skip', ab.DEF_SKIP), st.get('qsrc', 'conn'))
    st['scope'] = 'selection' if W1['scope'][0].IsChecked else 'levels'
    st['levels'] = [k for k, cb in W1['levels'] if cb.IsChecked]
    st['p_sup'] = cval(W1['p_sup'])
    st['p_exh'] = cval(W1['p_exh'])
    st['qsrc'] = cval(W1['qsrc']) or 'conn'
    st['skip'] = W1['skip'].Text or u''
    st['off_types'] = [k for k, cb in W1['types'] if not cb.IsChecked]
    st['tol_abs'] = fnum(W1['tol_abs'], 5.0)
    st['tol_pct'] = fnum(W1['tol_pct'], 5.0)
    st['use'] = 'calc' if W1['use'][1].IsChecked else 'model'
    st['links'] = bool(W1['links'].IsChecked)
    if old != (st['skip'], st['qsrc']):
        load_terms()


def scope_spaces():
    if st['scope'] == 'selection':
        return [doc.GetElement(i) for i in SEL if doc.GetElement(i).Area > 0]
    on = set(st['levels'])
    return [s for k, e, ss in LEVELS if k in on for s in ss]


def go2(s, e):
    read1()
    sps = scope_spaces()
    if not sps:
        forms.alert(u'Не выбрано ни одного пространства: отметьте уровень или выделите пространства до запуска.',
                    title=TITLE)
        return
    S['rows'] = ab.compute(doc, sps, S['terms'], st['p_sup'], st['p_exh'], st['tol_abs'], st['tol_pct'],
                           st['off_types'])
    S['ops'] = ab.openings(doc, S['terms'], st['links'])
    S['flows'], S['info'] = ab.transfer(S['rows'], S['ops'], st['use'])
    try:
        xs.set(KEY, st)
    except Exception:
        pass
    step2()


# ================================================================== ШАГ 2
W2 = {}


def table(cols, rows):
    t = DataTable()
    for name, typ in cols:
        t.Columns.Add(name, {'i': System.Int64, 'f': System.Double}.get(typ, System.String))
    for r in rows:
        dr = t.NewRow()
        for k, (name, typ) in enumerate(cols):
            v = r[k]
            if v is None:
                dr[name] = System.DBNull.Value
            elif typ == 'i':
                dr[name] = System.Int64(v)
            elif typ == 'f':
                dr[name] = System.Double(v)
            else:
                dr[name] = v
        t.Rows.Add(dr)
    return t


def show_ids(ids):
    try:
        lst = List[DB.ElementId]([DB.ElementId(System.Int64(i)) for i in ids])
        uidoc.Selection.SetElementIds(lst)
        uidoc.ShowElements(lst)
    except Exception:
        pass


def grid_view(t, on_select=None):
    dg = DataGrid()
    dg.IsReadOnly = True
    dg.AutoGenerateColumns = True
    dg.CanUserAddRows = False
    dg.Height = 400
    dg.ItemsSource = t.DefaultView

    def row_id():
        it = dg.SelectedItem
        if it is not None and t.Columns.Contains(u'Id'):
            v = it[u'Id']
            if v is not None and not isinstance(v, System.DBNull):
                return int(v)
        return None

    def dbl(s, e):
        i = row_id()
        if i is not None and doc.GetElement(DB.ElementId(System.Int64(i))) is not None:
            show_ids([i])

    def sel(s, e):
        i = row_id()
        if i is not None and on_select is not None:
            on_select(i)
    dg.MouseDoubleClick += dbl
    if on_select is not None:
        dg.SelectionChanged += sel
    return dg


ROOM_COLS = [(u'Id', 'i'), (u'Уровень', 's'), (u'Номер', 's'), (u'Имя', 's'),
             (u'Приток расчёт', 'f'), (u'Приток модель', 'f'), (u'Δ приток', 'f'),
             (u'Вытяжка расчёт', 'f'), (u'Вытяжка модель', 'f'), (u'Δ вытяжка', 'f'),
             (u'Баланс модель', 'f'), (u'Баланс расчёт', 'f'), (u'Состояние', 's'), (u'Пояснение', 's'),
             (u'Проёмов', 'i'), (u'Замечание', 's')]


def room_row(r):
    i = S['info'].get(r['id'], {})
    note = u''
    if not i.get('doors') and abs(r['bal_m' if st['use'] == 'model' else 'bal_c']) > 0.5:
        note = u'двери не найдены — переток не посчитан'
    elif i and not i.get('out') and abs(i.get('resid', 0)) > 0.5:
        note = u'группа из %d помещ. без выхода наружу: небаланс %+d м³/ч не уходит' % (i['group'], round(i['resid']))
    f = lambda x: round(x, 0)
    return (r['id'], r['level'], r['num'], r['name'], f(r['cs']), f(r['ms']), f(r['ds']),
            f(r['ce']), f(r['me']), f(r['de']), f(r['bal_m']), f(r['bal_c']), ab.LABEL[r['state']], r['note'],
            i.get('doors', 0), note)


def room_flows(sid):
    return [f for f in S['flows'] if f['from'] == sid or f['to'] == sid]


def step2():
    rows = S['rows']
    ids = set(r['id'] for r in rows)
    num = dict((r['id'], u'%s %s' % (r['num'], r['name'])) for r in rows)
    bad = ab.top(rows, len(rows))
    summ = ab.summary(rows)
    terms = [t for t in S['terms'] if t['dir'] in ('sup', 'exh') and t['space'] in ids]
    off = set(st['off_types'])
    lost = [t for t in S['terms'] if t['dir'] in ('sup', 'exh') and t['space'] is None]
    T_COLS = [(u'Id', 'i'), (u'Помещение', 's'), (u'Направление', 's'), (u'Расход', 'f'), (u'Система', 's'),
              (u'Тип системы', 's'), (u'В балансе', 's'), (u'Семейство', 's'), (u'Замечание', 's')]

    def trow(t):
        return (t['id'], num.get(t['space'], u''), ab.DIRN[t['dir']], round(t['q'], 0), t['sys'], t['stype'],
                u'нет' if t['stype'] in off else u'да', t['fam'], t['note'])
    tabs = [
        (u'Помещения (%d)' % len(rows), ROOM_COLS, [room_row(r) for r in rows]),
        (u'Небаланс (%d)' % len(bad), ROOM_COLS, [room_row(r) for r in bad]),
        (u'Переток (%d)' % len(S['flows']),
         [(u'Откуда', 's'), (u'Куда', 's'), (u'Проём', 's'), (u'Вид', 's'), (u'Связь', 's'), (u'Расход', 'f'),
          (u'Id проёма', 'i')], ab.flow_rows(rows, S['flows'])),
        (u'Распределители (%d)' % len(terms), T_COLS, [trow(t) for t in terms]),
        (u'Без пространства (%d)' % len(lost), T_COLS, [trow(t) for t in lost]),
    ]
    S['tabs'] = tabs
    p = StackPanel()
    tc = TabControl()
    arrows_cb = CheckBox()

    def on_room(sid):
        S['room'] = sid
        refresh_arrows()

    def refresh_arrows():
        sid = S['room']
        n = len(room_flows(sid)) if sid is not None else 0
        ok = SYM is not None and n > 0
        arrows_cb.IsEnabled = ok
        if not ok:
            arrows_cb.IsChecked = False
        if SYM is None:
            arrows_cb.Content = u'Стрелки перетока — в модели нет семейства «%s»' % ab.ARROW_FAMILY
        elif sid is None:
            arrows_cb.Content = (u'Стрелки перетока у дверей одного помещения (семейство «%s») — выберите строку '
                                 u'на вкладке «Помещения» или «Небаланс»' % ab.ARROW_FAMILY)
        else:
            arrows_cb.Content = u'Стрелки перетока у дверей помещения «%s» — %d шт. (семейство «%s»)' % (
                num.get(sid, u'?'), n, ab.ARROW_FAMILY)
    for k, (title, cols, data) in enumerate(tabs):
        ti = TabItem()
        ti.Header = title
        ti.Content = grid_view(table(cols, data), on_room if k < 2 else None)
        tc.Items.Add(ti)
    p.Children.Add(tc)
    stat = S['stat']
    p.Children.Add(txt(u'Помещений: %d. %s. Распределителей с расходом в них: %d; без расхода в модели %d, вне '
                       u'пространств (наружные) %d. Двойной щелчок по строке — показать элемент в модели.' % (
                           len(rows),
                           u', '.join(u'%s — %d' % (ab.LABEL[k], summ[k]) for k, t_, c_ in ab.STATES if k in summ),
                           len(terms), stat['noflow'], stat['skipped']),
                       muted=True, size=12, margin=Thickness(0, 6, 0, 6)))
    # --- что применить
    block = None
    if VIEW.ViewType not in (DB.ViewType.FloorPlan, DB.ViewType.CeilingPlan, DB.ViewType.EngineeringPlan):
        block = u'Активный вид «%s» — не план: раскраска доступна на плане этажа.' % VIEW.Name
    else:
        block = ab.view_block(doc, VIEW)
    paint_cb = CheckBox()
    nst = len([k for k in ('noterm', 'less', 'more', 'nocalc') if summ.get(k)])
    paint_cb.Content = (u'Раскрасить активный вид «%s» фильтрами «%s…» по состоянию — %d фильтр(а); только категория '
                        u'«Пространства», без переопределений элементов' % (VIEW.Name, ab.PREFIX, nst))
    paint_cb.IsEnabled = block is None and nst > 0
    paint_cb.IsChecked = False
    p.Children.Add(paint_cb)
    ok_cb = CheckBox()
    ok_cb.Content = u'…и сходящиеся помещения — зелёным'
    ok_cb.Margin = Thickness(22, 2, 0, 2)
    ok_cb.IsEnabled = block is None
    p.Children.Add(ok_cb)
    if block:
        p.Children.Add(txt(block, muted=True, size=12, margin=Thickness(22, 0, 0, 4)))
    p.Children.Add(arrows_cb)
    refresh_arrows()
    W2['paint'], W2['ok'], W2['arrows'] = paint_cb, ok_cb, arrows_cb
    set_body(p, 1)

    def to_excel(s, e):
        name = u'XYZ_Воздушный баланс_%s.xml' % (doc.Title or u'модель')
        path = os.path.join(os.environ.get('TEMP', u'.'), name)
        sheets = [(title.split(u' (')[0], [c for c, t_ in cols], data) for title, cols, data in S['tabs']]
        with io.open(path, 'w', encoding='utf-8') as f:
            f.write(ab.excel_xml(sheets))
        try:
            os.startfile(path)
        except Exception:
            forms.alert(path, title=u'Сохранено')

    def do_apply(s, e):
        if not (paint_cb.IsChecked or arrows_cb.IsChecked):
            forms.alert(u'Отметьте, что применить: раскраску вида и/или стрелки перетока.', title=TITLE)
            return
        dlg.response = 'apply'
        dlg.Close()
    set_footer([btn(u'← Назад', lambda s, e: step1()), btn(u'В Excel', to_excel),
                btn(u'Отмена', lambda s, e: dlg.Close()), btn(u'Применить', do_apply, primary=True)])


# ================================================================== запуск
if not ALL_SP:
    forms.alert(u'В модели нет размещённых пространств MEP — баланс считается по пространствам.', title=TITLE)
else:
    SYM = ab.arrow_symbol(doc)
    step1()
    forms.adaptive(dlg, KEY)
    dlg.ShowDialog()

    if dlg.response == 'apply':
        do_paint = bool(W2['paint'].IsChecked)
        do_arrows = bool(W2['arrows'].IsChecked) and S['room'] is not None
        states = ['noterm', 'less', 'more', 'nocalc'] + (['ok'] if W2['ok'].IsChecked else [])
        res = []
        with revit.Transaction(u'XYZ: воздушный баланс'):
            if do_paint:
                on_view, created = ab.paint(doc, VIEW, S['rows'], states)
                res.append(u'Вид «%s»: фильтров баланса %d (новых %d).' % (VIEW.Name, on_view, created))
            if do_arrows:
                made = ab.place_arrows(doc, room_flows(S['room']))
                res.append(u'Стрелок перетока поставлено: %d.' % len(made))
        forms.alert(u'\n'.join(res) + u'\n\nОтмена — Ctrl+Z («XYZ: воздушный баланс»).', title=TITLE)
