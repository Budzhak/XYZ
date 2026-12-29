# -*- coding: utf-8 -*-
"""Автокомпоновка по снимку выделения. Запись после подтверждения в комплектации."""
from __future__ import unicode_literals
from System.Windows import SystemParameters
from System.Windows.Media import BrushConverter
from System.Windows.Markup import XamlReader
from System.Windows.Controls import DockPanel, Dock, TextBox, TextBlock, ListBoxItem
from . import span_help as help_ui
from . import span_auto as auto, span_assessment as assessment, span_readout as view, span_panel
from . import beam_loads as loads
from . import beam_plot, span_plot, duct_takeoff as takeoff
from .beam_window import read, visible, fmt

_MODES = ('','nipple','direct')


def num(v):
    return ('%.2f' % v).rstrip('0').rstrip('.').replace('.',',')


def _signed(value):
    try:
        v = float(value.strip().replace(',','.') or 0)
        if abs(v)<=1000000.:
            return v
    except ValueError:
        pass
    raise ValueError('Укажите сдвиг центра тяжести в мм.')


def _collect(doc, items):
    from . import beam_network, duct_snapshot
    raw,note = beam_network.discover(doc,items,selected_only=True)
    return duct_snapshot.enrich(doc,raw), note


def create(doc, data, theme, owner=None, handle=None):
    rows,note = _collect(doc,data['items'])
    from . import span_site, span_support
    flags = [note] if note else []
    included = set(r['id'] for r in rows)
    if any(str(i['id']) not in included for i in data['items']):
        flags.append('Часть выделения пропущена. Проверьте перечень масс.')
    for w in data.get('warnings',[]):
        if 'Часть геометрии' in w or w.startswith(('Не прочитан','Пропущен')):
            if not any(w.startswith('Пропущен '+key+' ') for key in included):
                flags.append(w)
    anchors = {}
    def check_anchors(kit):
        key = (kit['axis'],kit['origin'],kit['walls'],
               tuple((p['a'],p['b']) for p in kit['parts'] if p['kind']=='anchor'))
        if key not in anchors:
            anchors[key] = span_support.check(doc,kit)
        return anchors[key]
    v = SpanWindow(rows,theme,lambda *args:span_site.survey(doc,*args),flags,owner,check_anchors)
    v.doc = doc
    if handle:
        from System.Windows.Interop import WindowInteropHelper
        WindowInteropHelper(v.window).Owner = handle
    return v


def preview(doc, data, theme, owner=None, handle=None):
    v = create(doc,data,theme,owner,handle)
    v.window.ShowDialog()
    return v.back


def install(doc, kit, mark):
    from Autodesk.Revit import DB
    from . import span_place
    if not doc or doc.IsReadOnly or doc.IsModifiable or doc.IsFamilyDocument:
        raise ValueError('Нужен доступный для записи проект Revit.')
    if kit['blocked']:
        raise ValueError(kit['blocked'][0])
    group = DB.TransactionGroup(doc, 'Рама · Подвесы · '+mark)
    if group.Start()!=DB.TransactionStatus.Started:
        raise ValueError('Не удалось начать создание рамы.')
    try:
        result = span_place.place(doc, kit, mark)
        if len(result['ids'])!=len(kit['parts']):
            raise ValueError('Состав сборки неполный.')
        if group.Assimilate()!=DB.TransactionStatus.Committed:
            raise ValueError('Revit отклонил изменения.')
        return result
    finally:
        if group.GetStatus()==DB.TransactionStatus.Started:
            group.RollBack()
        group.Dispose()


class SpanWindow(object):
    def __init__(self, rows, theme, site=None, prior=(), owner=None, anchor_check=None):
        self.window = w = XamlReader.Parse(read('Span').replace('XYZ_THEME_URI',theme))
        if owner is not None:
            w.Owner = owner
        w.Width = min(w.Width,SystemParameters.WorkArea.Width-24)
        w.Height = min(w.Height,SystemParameters.WorkArea.Height-35)
        for key in ('scope other tabs apply support axis span spacing lift profile braces left right reach rise tie '
                    'notes measure sources who ref kg fullWeight mounts pitch offset along seats detail nipple joint choice rules breakdown '
                    'viewIso rotate scene rightScroll request showLoads showPlot loadsPanel diagram forceTitle forceRows explain limitNote pullBox pullFields status reason banner openCalc resultInfo detailsButton ratings worst select viewPlan viewSection route drawing plot action change threshold').split():
            setattr(self,key,w.FindName(key))
        self.rows,self.site,self.prior = rows,site,prior
        self.doc,self.theme,self.mark = None,theme,'ПР-01'
        self.node,self.exploded,self.saved = None,False,False
        self.kit_button = w.FindName('kitButton')
        self.kit_button.Click += self._kit
        self.shifts = {}
        self.cache,self.inputs,self.overrides,self.pickups,self.connections = {},{},{},{},{}
        self.joints,self.key,self.plan,self.back,self.busy = [],None,None,False,True
        self.index,self.mode,self.focus_worst = 0,'iso',True
        self.flip=1
        for p in loads.PROFILES:
            self.profile.Items.Add(p[0])
        self.profile.SelectedIndex = 0
        self._settings()
        self.bridge=w.FindName('bridge')
        self.bridge.Click += self._bridge
        self.anchor_check = anchor_check
        self.totals = {}
        self.fullWeight.Click += self._pending
        self.rating_basis = None
        self.is_plot = False
        self.request.Click += self._request
        self.showLoads.Click += lambda *a:self._show(False)
        self.showPlot.Click += lambda *a:self._show(True)
        self.showLoads.IsEnabled = False
        self.bounds = {}
        for key,label,description in assessment.RATINGS+assessment.PULL:
            field = DockPanel()
            field.ToolTip = description
            box = TextBox()
            box.Width = 72
            DockPanel.SetDock(box,Dock.Right)
            field.Children.Add(box)
            note = TextBlock()
            note.FontSize = 12.
            field.Children.Add(note)
            (self.pullFields if key.endswith('_pull') else self.ratings).Children.Add(field)
            box.ToolTip = description+(' Введите кгс.' if key.endswith('_pull') else ' Введите кН.')
            self.bounds[key] = (field,note,box)
            box.TextChanged += self._pending
        self.openCalc.Click += self._open_calc
        self.detailsButton.Click += self._report
        self.select.SelectionChanged += self._selected
        self.sources.SelectionChanged += self._source
        self.joint.SelectionChanged += self._joint
        self.choice.SelectionChanged += self._choice
        self.viewIso.Click += lambda *a:self._mode('iso')
        self.rotate.Click += self._rotate
        self.viewPlan.Click += lambda *a:self._mode('plan')
        self.viewSection.Click += lambda *a:self._mode('section')
        self.other.Click += self._other
        self.worst.Click += lambda *a:self._pick(0,True) if self.plan else None
        self.tieMode, self.tieHint = w.FindName('tieMode'),w.FindName('tieHint')
        help_ui.setup(self)
        self.free_tie = (self.rise.Text,self.tie.Text)
        for box in (self.profile,self.support,self.axis,self.tieMode):
            box.SelectionChanged += self.update
        for check in (self.left,self.right,self.nipple):
            check.Click += self.update
        self.apply.Click += self.update
        for box in [self.span,self.spacing,self.lift,self.reach,self.rise,self.tie,
                    self.kg,self.pitch,self.offset,self.along]+list(self.inputs.values()):
            box.TextChanged += self._pending
        self.pending = False
        self.busy = False
        self.update()

    def _bridge(self,*args):
        if self.pending:
            self.update()
        if self.plan:
            from . import span_bridge_window
            span_bridge_window.show(self.window,self.theme,self.plan,self.mark)

    def _show(self,plot):
        self.is_plot = plot
        self.showLoads.IsEnabled = plot or self.mode=='plan'
        self.showPlot.IsEnabled = not plot
        self.loadsPanel.Visibility = visible(not plot)
        self.diagram.Visibility = visible(plot)
        if not plot:
            self._mode('section' if self.mode=='plan' else self.mode)
        elif self.pending:
            self.update()
        if self.rightScroll.ViewportHeight>0 and self.rightScroll.ViewportHeight<550:
            self.rightScroll.ScrollToBottom()

    def _request(self,*args):
        if self.pending:
            self.update()
        if self.plan and not self.pending:
            from . import span_request
            span_request.save(self.window,self.plan['kit'],self.mark,self.plan)

    def _open_calc(self,*args):
        self.tabs.SelectedIndex = self.tabs.Items.Count-1
        if self.pending:
            self.update()

    def _report(self,*args):
        from .span_kit_ui import SpanCatalogWindow
        if self.pending:
            self.update()
        if self.plan:
            kit = self.plan['kit']
            SpanCatalogWindow(self.window,self.theme,kit,kit['assessment']['title'],True).window.ShowDialog()

    def _message(self,title,detail='',state='partial'):
        bg,fg = {'pass':('#E0F5E6','#135B29'),'fail':('#FFE5E1','#8B221C'),
                 'layout':('#FFE5E1','#8B221C')}.get(state,('#FFF6E1','#773A09'))
        converter = BrushConverter()
        self.banner.Background = converter.ConvertFromString(bg)
        self.status.Foreground = converter.ConvertFromString(fg)
        self.status.Text = title
        self.reason.Text = detail
        self.reason.Visibility = visible(bool(detail))
        self.status.ToolTip = self.reason.ToolTip = None
        if not detail:
            self.resultInfo.ToolTip = self.change.ToolTip = self.worst.ToolTip = None
            self.worst.IsEnabled = self.bridge.IsEnabled = False
            self.select.IsEnabled = False
            self.resultInfo.Text = title
            self.detailsButton.IsEnabled = False
            self.request.IsEnabled = False
            self.forceRows.Children.Clear()
            self.forceTitle.Text = self.explain.Text = self.limitNote.Text = ''
            self.status.ToolTip = self.threshold.ToolTip = self.action.ToolTip = None
            self.plot.Children.Clear()
            self.drawing.Children.Clear()
            self.scope.Text = ''
            for key, (field,note,box) in self.bounds.items():
                note.Text = assessment.LABEL[key]
                box.ToolTip = note.ToolTip = field.ToolTip

    def _kit(self,*args):
        from System.Windows import MessageBox
        from .span_kit_ui import SpanKitWindow
        if self.pending:
            self.update()
        if not self.plan or self.saved:
            return
        try:
            kit = self.plan['kit']
            v = SpanKitWindow(kit,self.theme,self.window,self.index,
                              self.mark,self.exploded,self.node)
            v.window.ShowDialog()
            self.node,self.exploded,self.mark = v.node,v.exploded,v.draft_mark
            if v.index!=self.index:
                self._pick(v.index)
            if not v.mark:
                return
            result = install(self.doc,kit,v.mark)
            self.saved = True
            self.kit_button.IsEnabled = False
            names = [result['schedule'].Name]
            if result.get('order_schedule'):
                names.append(result['order_schedule'].Name)
            MessageBox.Show(self.window,
                'Создан эскиз %s. Деталей — %d.\n\nВ диспетчере проекта\n%s\n\n'
                'Чтобы вернуться к схемам, откройте ведомость и нажмите «Рама».\n'
                'Проверьте основания и крепёж. Оборудование не изменено.' %
                (v.mark,len(result['ids']),'\n'.join(names)),'Рама')
            self.window.Close()
        except Exception as exc:
            MessageBox.Show(self.window,unicode(exc),'Рама · Комплектация')

    def _pending(self,*args):
        if not self.busy:
            self.pending = True
            self.kit_button.IsEnabled = True
            self._message('Настройки изменились. Нажмите Enter для пересчёта.')
            self.threshold.Text = 'Нажмите «Пересчитать эскиз».'
            self.change.Text = ''
            self.action.Text = 'Ожидает пересчёта'

    def _other(self,*args):
        self.back = True
        self.window.Close()

    def _settings(self):
        for k in takeoff.KEYS:
            if k=='round_nipple':
                continue
            row = DockPanel()
            box = TextBox()
            box.Text,box.Width = fmt(takeoff.DEFAULTS[k]),81.
            DockPanel.SetDock(box,Dock.Right)
            row.Children.Add(box)
            label = TextBlock()
            label.Text = takeoff.LABELS[k]
            row.Children.Add(label)
            self.rules.Children.Add(row)
            self.inputs[k] = box
        seen = set()
        for r in self.rows:
            for p in r.get('ports',[]):
                if not p.get('other') or not p.get('d'):
                    continue
                key = (r['id'],p.get('key') or '')
                other = (p['other'],p.get('other_key') or '')
                if other in seen:
                    continue
                seen.add(key)
                self.joints.append(key)
                self.joint.Items.Add('Ø%s · %s — %s'%(num(p['d']),key[0],other[0]))
        if self.joints:
            self.joint.SelectedIndex = 0
        else:
            self.choice.IsEnabled = self.joint.IsEnabled = False
            self.joint.Items.Add('Круглых стыков нет')
            self.joint.SelectedIndex = 0

    def _joint(self,*args):
        if self.busy or not self.joints:
            return
        self.busy = True
        self.choice.SelectedIndex = _MODES.index(self.connections.get(self.joints[self.joint.SelectedIndex],''))
        self.busy = False

    def _choice(self,*args):
        if not self.busy and self.joints:
            key = self.joints[self.joint.SelectedIndex]
            if self.choice.SelectedIndex>0:
                self.connections[key] = _MODES[self.choice.SelectedIndex]
            else:
                self.connections.pop(key,None)
            self.update()

    def _remember(self):
        if not self.key:
            return
        kg = self.kg.Text.strip()
        pitch = self.pitch.Text.strip()
        along = self.along.Text.strip()
        if along:
            self.shifts[self.key] = loads.number(along,'Вдоль трассы')
        else:
            self.shifts.pop(self.key,None)
        offset = _signed(self.offset.Text)
        if pitch:
            pitch = loads.number(pitch,'Шаг подвесов')
        value = loads.number(kg,'Масса') if kg else None
        self.totals.pop(self.key,None)
        self.overrides.pop(self.key,None)
        if value is not None:
            (self.totals if self.fullWeight.IsChecked else self.overrides)[self.key] = value
        self.pickups[self.key] = (pitch or None,offset)

    def _source(self,*args):
        if self.busy or not self.plan or self.sources.SelectedIndex<0:
            return
        row = self.plan['rows'][self.sources.SelectedIndex]
        if self.pending:
            try:
                self._remember()
            except ValueError as exc:
                self.status.Text = exc.args[0]
                self.busy = True
                self.sources.SelectedIndex = next(i for i,r in enumerate(self.plan['rows']) if r['id']==self.key)
                self.busy = False
                return
        self.busy = True
        self._detail(row)
        self.busy = False
        if not self.pending:
            target = row.get('host') or row['id']
            candidates = [(sum(pt['known'] for pt in b['points'] if pt['id']==target),-i)
                          for i,b in enumerate(self.plan['beams'])
                          if any(pt['id']==target for pt in b['points'])]
            if candidates:
                self._pick(-max(candidates)[1])

    def _detail(self,r):
        key = self.key = r['id']
        self.who.Text = r['name']+' · '+key
        self.ref.Text = r['reference']
        self.ref.Visibility = visible(bool(r['reference']))
        self.fullWeight.IsChecked = key in self.totals
        masses = self.totals if self.fullWeight.IsChecked else self.overrides
        self.kg.Text = fmt(masses[key]) if key in masses else ''
        pitch, dx = self.pickups.get(key,(None,0.))
        self.pitch.Text = fmt(pitch) if pitch else ''
        self.offset.Text = fmt(dx) if dx else ''
        self.along.Text = fmt(self.shifts[key]) if key in self.shifts else ''
        self.mounts.Visibility = visible(r['kind'] not in ('lining','insulation'))
        lines = []
        for i,b in enumerate(self.plan['beams']):
            pts = [p for p in b['points'] if p['id']==key]
            if pts:
                lines.append('Б%d · %s кг · X %s мм'%(i+1,num(sum(p['known'] for p in pts))
                             if pts[0]['kg'] is not None else '?',' / '.join(num(p['x']) for p in pts)))
        if lines:
            lines.insert(0,'С учётом слоёв на балках')
        self.seats.Text = '\n'.join(lines)
        extra = ('Введено вручную.' if r['manual'] else 'Оценка по каталогу.' if r['catalog'] else '')
        info = (r.get('info') or '').replace(' · Масса не найдена','')
        if r.get('partial_kg'):
            extra = 'Учтена только часть изделия. В сумме участка строка пропущена.'
        self.detail.Text = '\n'.join(s for s in [extra,info,r.get('system')]+r['parts']+r['warnings'] if s)

    def _survey(self,axis,stations,lo,hi,z,top):
        if not callable(self.site):
            return self.site
        k = axis,tuple(stations),lo,hi,z,top
        if k not in self.cache:
            self.cache[k] = self.site(axis,stations,lo,hi,z,top)
        return dict(self.cache[k],anchors_probed=False)

    def _limits(self):
        values={}
        for k,(field,note,box) in self.bounds.items():
            raw=box.Text.strip()
            if raw:
                n=loads.number(raw,assessment.LABEL[k])
                values[k]=n*view.KN_PER_KGF if k.endswith('_pull') else n
        return values

    def _build(self):
        from .span_catalog import M10_AREA
        catalog = self.tieMode.SelectedIndex==0
        automatic = self.reach.Text.strip().lower() in ('','авто','auto')
        if automatic and not catalog:
            self.reach.Text = '450'
            automatic = False
        if catalog:
            if not self.rise.IsReadOnly:
                self.free_tie = self.rise.Text,self.tie.Text
            self.rise.Text,self.tie.Text = 'Авто' if automatic else self.reach.Text, str(int(M10_AREA))
            self.tieHint.Text = 'Подъём от верха балки равен вылету. Шаг резьбы, крепёж и основание требуют проверки.'
        else:
            if self.rise.IsReadOnly:
                self.rise.Text,self.tie.Text = self.free_tie
            self.tieHint.Text = 'Тяга и оба крепления останутся только в эскизе.'
        self.rise.IsReadOnly = self.tie.IsReadOnly = catalog
        cfg = dict((k,v.Text) for k,v in self.inputs.items())
        cfg['round_nipple'] = int(bool(self.nipple.IsChecked))
        axis = self.axis.SelectedIndex
        # A change in the hardware invalidates the previously entered ratings.
        basis = (self.support.SelectedIndex,axis,self.profile.SelectedIndex,catalog,
                 self.span.Text,self.spacing.Text,self.lift.Text,self.reach.Text,None if catalog else self.rise.Text,
                 self.tie.Text,bool(self.left.IsChecked),bool(self.right.IsChecked),
                 sorted(self.shifts.items()),sorted((k,p) for k,p in self.pickups.items() if any(p)))
        if self.rating_basis is not None and basis!=self.rating_basis:
            for field,note,box in self.bounds.values():
                box.Text = ''
        self.rating_basis = basis
        return auto.build(self.rows,axis=axis-1 if axis else None,site=self._survey,with_kit=True,
                          catalog_tie=catalog,catalog_nodes=True,
                          spacing=self.spacing.Text,profile=self.profile.SelectedIndex,
                          left=self.left.IsChecked,right=self.right.IsChecked,settings=cfg,
                          overrides=self.overrides,connections=self.connections,
                          totals=self.totals,anchor_check=self.anchor_check,
                          pickups=self.pickups,shifts=self.shifts,support=self.support.SelectedIndex,
                          reach=None if automatic else loads.number(self.reach.Text,'Вылет'),
                          rise=0. if catalog else loads.number(self.rise.Text,'Подъём'),
                          tie=loads.number(self.tie.Text,'Сечение тяги'),lift=self.lift.Text,
                          manual_span=self.span.Text.strip() or None,prior=self.prior,
                          ratings=self._limits())

    def update(self,*args):
        if self.busy:
            return
        self.busy = True
        try:
            self._remember()
            prev = self.plan
            p = self._build()
            if p['catalog_tie'] and p['walls'] and (self.left.IsChecked or self.right.IsChecked):
                self.rise.Text = num(p['beams'][0]['rise'])
                self.tieHint.Text = ('Вылет и подъём от верха балки %s мм. Сверьте резьбу, крепёж и основание.'
                                     %self.rise.Text)
            self.plan,self.pending = p,False
            self.node = None
            self.braces.Visibility = visible(p['walls'])
            self.select.Items.Clear()
            for i,b in enumerate(p['beams']):
                value = sum(point['known'] for point in b['points'])
                label = '?' if any(v['kg'] is None for v in b['points']) else num(value)
                self.select.Items.Add('Б%d   ·   %s кг'%(i+1,label))
            if self.focus_worst or not prev or len(prev['beams'])!=len(p['beams']):
                self.index = p['worst']
            self.select.SelectedIndex = self.index
            self.sources.Items.Clear()
            no = dict((it['id'],str(i+1)) for i,it in enumerate(p['items']))
            pick = 0
            for i,r in enumerate(p['rows']):
                option = ListBoxItem()
                value = num(r['est_kg'])+' кг' if r['est_kg'] is not None else 'нет массы'
                key = r['id']
                if key==self.key or not self.key and key in p['unknown']:
                    pick = i
                prefix = no[key] if key in no else '↳ '+no.get(r.get('host'),'—')
                option.Content = '%s   %s   ·   %s'%(prefix,value,r['name'])
                option.ToolTip = r['name']+' · '+key
                if key in p['unknown'] or key in p['review']:
                    option.Content = '⚠ '+option.Content
                self.sources.Items.Add(option)
            self.sources.SelectedIndex = pick
            self._detail(p['rows'][pick])
            self._summary()
            self._render()
        except Exception as exc:
            self.plan = None
            self.kit_button.IsEnabled = False
            self._message('Не удалось пересчитать. '+unicode(exc))
            self.scope.Text = self.change.Text = self.action.Text = self.threshold.Text = self.route.Text = ''
            self.drawing.Children.Clear()
            self.plot.Children.Clear()
        finally:
            self.busy = False

    def _summary(self):
        p = self.plan
        self.kit_button.IsEnabled = True
        parts = []
        for label,kinds in [('Оборудование',('equipment','accessory')),('Воздуховоды',('duct','flex')),
                            ('Фасонина',('fit',)),('Слои',('lining','insulation')),('Прочее',('pipe','other'))]:
            values = [r['est_kg'] for r in p['rows'] if r['kind'] in kinds]
            if values:
                parts.append(label+' '+num(sum(v or 0. for v in values))+' кг'+(' + ?' if None in values else ''))
        self.breakdown.Text = '   ·   '.join(parts)
        self.scope.Text = '%s %s кг   +   рама ≈ %s кг   ·   Балок %d'%(
            'Известно' if p['unknown'] else 'Участок ≈',num(p['kg']),num(p['kit']['kg']),len(p['beams']))
        self.measure.Text = ('Между стенами' if p['walls'] else 'На подвесах от перекрытия')+(
            ' · пролёт %s мм · трасса по %s'%(num(p['span']),'XY'[p['axis']]))
        if p['slab'] is not None:
            self.measure.Text += '\nНад выделением %s мм до плиты.'%num(p['slab']-p['top'])
        messages = list(p['blocked'])
        if p['unknown']:
            messages.insert(0,'Не хватает массы для ID %s. Введите её на вкладке «Масса».'%', '.join(p['unknown']))
        if p['review']:
            messages.append('Проверьте исходные данные на вкладке «Масса». Отмечено строк — %d.'%len(p['review']))
        messages.extend(m for m in p['site'].get('notes',[]) if m not in messages)
        messages.extend(p['site'].get('anchor_notes',[]))
        messages.append('Масса рамы включает профили и условный крепёж. Вес у опор передаётся сразу на основание. Содержимое трассы проверьте отдельно.')
        self.notes.Text = '\n'.join('• '+m for m in messages)
        a = p['kit']['assessment']
        detail = view.reason(a)
        if a['state']=='fail':
            weakest=next((r for r in a['rows'] if r['index']==a['index']),None)
            if weakest:
                detail = 'Б%d · '%(a['index']+1)+view.simple_peak(weakest['peak'])+'   ·   '+detail.split('   ·   Предел задаёт')[0]
        self._message(view.title(a),detail or view.summary(a),a['state'])
        self.request.IsEnabled = self.select.IsEnabled = True
        from . import span_bridge
        self.bridge.IsEnabled = bool(span_bridge.options(p))
        help_ui.tip(self.bridge,'Сравнить подвеску на двух балках и на продольных профилях. Для сравнения выберите установку с четырьмя точками подвеса.')
        self.pullBox.Visibility = visible(p['walls'])
        self.resultInfo.Text = view.summary(a)+'\n'+view.distribution(a)
        if view.benchmark(a):
            self.resultInfo.Text += '\n'+view.benchmark(a)
        if a['state']=='fail':
            self.resultInfo.Text += '\n'+a['advice'].split('На всей раме ')[0]
        n=sum(len(set((pt['seat'],pt['x']) for pt in b['points'])) for b in p['beams'])
        self.scope.Text+='   ·   Точек подвеса %d'%n
        self.detailsButton.IsEnabled = True
        for key,(field,note,box) in self.bounds.items():
            items = [(q['actual'],row['index']) for row in a['rows'] for q in row['checks'] if q['key']==key]
            if key.endswith('_pull'):
                items = [(max(0.,q['pull']),row['index']) for row in a['rows']
                         for q in row['supports']+row['empty_supports'] if q['key']+'_pull'==key]
            field.Visibility = visible(bool(items) or bool(box.Text))
            note.Text = assessment.LABEL[key]
            if items:
                demand,j = max(items,key=lambda pair:pair[0])
                note.Text += '\nБ%d · %s кгс'%(j+1,view.kgf(demand))
                if key in a['limits']:
                    note.Text += ' из '+view.kgf(a['limits'][key])+' кгс'
                elif not key.endswith('_pull'):
                    note.Text += '  ≈  '+assessment._fmt(demand)+' кН'
            elif box.Text:
                note.Text += '\nСейчас не применяется'

        help_ui.summary(self,a)

    def _selected(self,*args):
        if not self.busy and self.plan and self.select.SelectedIndex>=0:
            self._pick(self.select.SelectedIndex)

    def _pick(self,index,worst=False):
        if not self.plan or self.pending:
            if self.pending:
                self.update()
            if not self.plan:
                return
        self.index,self.focus_worst = (self.plan['worst'] if worst else min(index,len(self.plan['beams'])-1)),worst
        self.busy = True
        self.select.SelectedIndex = self.index
        self.busy = False
        self._render()

    def _rotate(self,*args):
        self.flip *= -1
        self._mode('iso')

    def _mode(self,mode):
        self.mode = mode
        self.rightScroll.ScrollToTop()
        if self.pending:
            self.update()
        elif self.plan:
            self._render()

    def _render(self):
        p,i = self.plan,self.index
        b = p['beams'][i]
        self.showLoads.IsEnabled = self.is_plot or self.mode=='plan'
        self.viewPlan.IsEnabled = self.mode!='plan'
        self.viewSection.IsEnabled = self.mode!='section'
        self.route.Text = 'Щёлкните по балке.' if self.mode=='plan' else 'Б%d · разрез'%(i+1)
        if self.mode=='section' and any(v.get('collision') for v in b['points']):
            self.route.Text = 'Красным показано пересечение подвеса.'
        iso=self.mode=='iso'
        self.viewIso.IsEnabled=not iso
        self.rotate.Visibility=visible(iso)
        self.scene.MaxHeight=374. if iso else 260.
        if iso:
            from . import span_iso
            self.route.Text=''
            span_iso.draw(self.drawing,p,i,self._pick,self.flip)
        else:
            self.drawing.Width,self.drawing.Height=720.,305.
            span_plot.draw(self.drawing,p,i,self.mode,self._pick)
        self.plot.Children.Clear()
        span_panel.populate(self,p,i)
        r = b['result']
        if not r:
            self.action.ToolTip = self.change.ToolTip = self.threshold.ToolTip = None
            self.action.Text = 'Измените пролёт или положение подвесов.'
            self.change.Text = self.threshold.Text = ''
            return
        beam_plot.draw(self.plot,r)
        comparing_ties = b['left'] or b['right']
        if comparing_ties and p['profile']:
            # Same profile, span, layout and payload. Remove the ties and their hardware.
            from . import span_kit
            if 'no_ties' not in p:
                comparison = dict(p,beams=[dict(one,left=False,right=False) for one in p['beams']])
                p['no_ties'] = span_kit.build(comparison)
            baseline = auto._solve(dict(p,kit=p['no_ties']),dict(b,left=False,right=False))
        else:
            baseline = auto._solve(p,b,plain=True)
        sag = r['max_abs_deflection_mm']
        prev = baseline['max_abs_deflection_mm']
        trend = 'Без изменения' if abs(prev-sag)<.00001 else (
            'Прогиб меньше на %s %%'%num(100.*(1.-sag/prev)) if sag<prev
            else 'Прогиб больше на %s %%'%num(100.*(sag/prev-1.)))
        partial = any(q['kg'] is None for q in b['points'])
        label = 'Масса неполная' if partial else 'участок '+num(r['payload_kn']/loads.G)+' кг'
        self.action.Text = 'Только Б%d   ·   %s   +   узлы %s кг   +   балка %s кг'%(
            i+1,label,num(r['hardware_kn']/loads.G),num(r['self_kn']/loads.G))
        if p['unknown'] or p['blocked']:
            self.action.Text += '    /    Условная схема'
        self.change.Text = ('Прогиб в середине пролёта' if abs(r['peak_deflection_mm_at_mm']-p['span']/2.)<.1
                            else 'Наибольший прогиб')+'   %s мм'%num(sag)
        if p['profile'] or b['left'] or b['right']:
            against = 'тот же профиль без тяг' if comparing_ties else 'профиль 41×82'
            self.change.Text = 'Прогиб %s → %s мм   ·   %s   ·   До изменения — %s'%(
                          num(prev),num(sag),trend,against)
        a = p['kit']['assessment']
        row = next((v for v in a['rows'] if v['index']==i),None)
        self.threshold.Text = view.simple_peak(row['peak']).replace('П1 · ','Подвес 1 · ') if row else ''
        if not partial:
            self.change.Text += '   ·   Предел прогиба %s мм'%num(p['span']/200.)
        if partial:
            self.change.Text = 'Эпюры показывают только известную часть нагрузки.'
        elif p['profile'] or b['left'] or b['right']:
            self.threshold.Text += '    ·    Балка %s → %s МПа'%(num(baseline['stress_mpa']),num(r['stress_mpa']))
        help_ui.beam(self,r,row,i)
