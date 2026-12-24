# -*- coding: utf-8 -*-
"""Отверстия в стенах в выбранной области плана."""
from __future__ import division
import os
import sys
import traceback
from pyrevit import revit
import xyz_forms as forms
import xyz_settings
from Autodesk.Revit.UI.Selection import PickBoxStyle, ObjectType, ObjectSnapTypes
from Autodesk.Revit.Exceptions import OperationCanceledException
import Autodesk.Revit.DB as DB
from System.Windows import SystemParameters, Visibility, WindowState

for module in ('xyz_wall_math', 'xyz_wall_openings', 'xyz_wall_preview'):
    sys.modules.pop(module, None)
import xyz_wall_openings as H
import xyz_wall_math as G
from xyz_wall_preview import clearance_guide, explanations

TITLE = u'Отверстия в стенах'
NUMS = ('duct','pipe','tray','step','snap','web')
SWITCHES = [('ckDuct','duct'), ('ckPipe','pipe'), ('ckTray','tray')]
CHECKS = [('merge','merge'), ('useRound','round'), ('tag','tag_enabled')]


def mm(x):
    return (u'%.1f' % x).rstrip('0').rstrip('.').replace('.', ',')


SETTINGS_KEY = 'wall_openings'


def _mapping(data):
    return dict(data) if isinstance(data,dict) else {}


def _number(text):
    value = float(text.strip().replace(',', '.'))
    if not 0 <= value <= G.LIMIT:
        raise ValueError()
    return value


def _preferences():
    try:
        return _mapping(xyz_settings.get(SETTINGS_KEY))
    except Exception:
        return {}


def _choice(items, uid, fallback):
    if uid:
        for i,item in enumerate(items):
            if getattr(item,'UniqueId',None)==uid:
                return i
    return fallback


def guarded(fn):
    """Исключение из WPF-события не должно разматывать стек ShowDialog в Revit."""
    def handler(self, sender, event):
        if self.closing:
            return
        try:
            fn(self, sender, event)
        except Exception:
            self.action = None
            self.failed = True
            self.go.IsEnabled = False
            self.status.Text = u'Ошибка настроек. Закройте окно и запустите команду снова.'
            try:
                from pyrevit import script
                script.get_logger().debug(traceback.format_exc())
            except Exception:
                pass
    return handler


class Window(forms.WPFWindow):
    def __init__(self, view, rects, rounds, tags, levels=None, project=None):
        forms.WPFWindow.__init__(self, os.path.join(os.path.dirname(__file__), 'Window.xaml'))
        forms.theme(self, TITLE, u'План «%s»  ·  Только видимые элементы проекта и связей' % view.Name)
        self.expanded = False
        self.resize_panel(False)
        self.rects, self.rounds = rects, rounds
        # Без окна подтверждения спорные пересечения по умолчанию пропускаем.
        self.options = options = dict(G.DEFAULTS, tag_enabled=bool(tags))
        self.action = None
        self.closing = self.failed = False
        self.kind, self.focus_key = 'duct', None
        self.project = project
        self.floor = getattr(view.GenLevel,'UniqueId',None)
        prefs = _preferences()
        local = _mapping(_mapping(prefs.get('projects')).get(project))
        saved_fields = _mapping(prefs.get('fields'))
        for field in NUMS:
            text = saved_fields.get(field)
            try:
                _number(text)
            except (TypeError,AttributeError,ValueError,OverflowError):
                text = mm(G.DEFAULTS[field])
            getattr(self, field).Text = text
        flags = _mapping(prefs.get('flags'))
        for ctrl,key in SWITCHES+CHECKS:
            checked = flags.get(ctrl)
            default = options[key] is not None if (ctrl,key) in SWITCHES else options.get(key,False)
            getattr(self,ctrl).IsChecked = checked if isinstance(checked,bool) else default
        if not any(getattr(self,c).IsChecked for c,_ in SWITCHES):
            for ctrl,_ in SWITCHES:
                getattr(self,ctrl).IsChecked = True
        direction = prefs.get('direction')
        if type(direction)==int and 0<=direction<3:
            self.direction.SelectedIndex = direction
        for cb, types, key in ((self.rectType,rects,'rect'),(self.roundType,rounds,'round')):
            for typ in types:
                cb.Items.Add(H.title(typ))
            if types:
                cb.SelectedIndex = _choice(types,local.get(key),0)
        self.tags = tags
        self.tag.IsEnabled = bool(tags)
        for typ in tags:
            self.tagType.Items.Add(H.title(typ))
        if not tags:
            self.tag.IsChecked = False
            self.tag.Content = u'Нет марки db_M_Отверстия'
            self.tag.ToolTip = u'Загрузите семейство марки в проект. Отверстия можно создать без марки.'
            self.tagType.Items.Add(u'Нет марки db_M_Отверстия')
        self.tagType.SelectedIndex = _choice(tags,local.get("tag"),0)
        self.useRound.IsEnabled = bool(rounds)
        if not rounds:
            self.useRound.IsChecked = False
            self.useRound.ToolTip = u'В проекте нет семейства «%s».' % H.ROUND
        self.levels = levels or []
        for lvl in self.levels:
            self.levelChoice.Items.Add(lvl.Name)
        active = next((i for i,lvl in enumerate(self.levels)
                       if H.idv(lvl.Id)==H.idv(view.GenLevel.Id)),-1)
        saved_level = _mapping(local.get('levels')).get(self.floor)
        self.levelChoice.SelectedIndex = _choice(self.levels,saved_level,active)
        self.go.Click += self.submit
        self.lastReport.Click += self.open_report
        self.advanced.Click += self.toggle_panel
        self.Closing += self.stop
        for field in NUMS:
            box = getattr(self, field)
            box.TextChanged += self.changed
            box.GotKeyboardFocus += self.changed
        for ctrl, _ in CHECKS + SWITCHES:
            getattr(self, ctrl).Click += self.changed
        self.refresh()

    @guarded
    def open_report(self, sender, event):
        self.read()
        self.action = 'report'
        self.Close()

    def save_preferences(self):
        # В настройках только введённые значения и устойчивые ссылки на элементы проекта.
        previous = _preferences()
        prefs = dict(previous)
        fields = _mapping(previous.get('fields'))
        for field in NUMS:
            text = getattr(self,field).Text.strip()
            try:
                _number(text)
            except (ValueError,OverflowError):
                continue
            fields[field] = text
        prefs['fields'] = fields
        flags = _mapping(previous.get('flags'))
        if any(getattr(self,c).IsChecked for c,_ in SWITCHES):
            for ctrl,_ in SWITCHES:
                flags[ctrl] = bool(getattr(self,ctrl).IsChecked)
        for ctrl,_ in CHECKS:
            box = getattr(self,ctrl)
            if box.IsEnabled:
                flags[ctrl] = bool(box.IsChecked)
        prefs['flags'] = flags
        prefs['direction'] = int(self.direction.SelectedIndex)
        if self.project:
            projects = _mapping(previous.get('projects'))
            local = _mapping(projects.get(self.project))
            for key,items,cb in (('rect',self.rects,self.rectType),('round',self.rounds,self.roundType),
                                 ('tag',self.tags,self.tagType)):
                if 0<=cb.SelectedIndex<len(items):
                    local[key] = items[cb.SelectedIndex].UniqueId
            if self.floor and self.levelChoice.SelectedIndex>=0:
                levels = _mapping(local.get('levels'))
                levels[self.floor] = self.levels[self.levelChoice.SelectedIndex].UniqueId
                local['levels'] = levels
            projects[self.project] = local
            prefs['projects'] = projects
        if prefs!=previous:
            xyz_settings.set(SETTINGS_KEY,prefs)

    def stop(self, sender, event):
        self.closing = True

    def resize_panel(self, expanded):
        work = SystemParameters.WorkArea
        self.Height = min(965 if expanded else 642, work.Height*.94)
        self.Width = min(1080 if expanded else 810, work.Width*.94)
        if self.IsVisible:
            self.Left = max(work.Left, min(self.Left, work.Right-self.Width))
            self.Top = max(work.Top, min(self.Top, work.Bottom-self.Height))

    @guarded
    def toggle_panel(self, sender, event):
        self.expanded = not self.expanded
        self.extra.Visibility = Visibility.Visible if self.expanded else Visibility.Collapsed
        self.advanced.Content = u'Свернуть  ▴' if self.expanded else u'Дополнительно  ▾'
        if self.WindowState == WindowState.Maximized:
            self.WindowState = WindowState.Normal
        self.resize_panel(self.expanded)
        self.settingsScroll.ScrollToTop()
        self.refresh()

    @guarded
    def changed(self, sender, event):
        self.refresh(sender.Name)

    def refresh(self, focus=None):
        self.go.IsEnabled = False
        if self.failed:
            return
        for ctrl, field in SWITCHES:
            box = getattr(self, field)
            box.IsEnabled = bool(getattr(self, ctrl).IsChecked)
            if box.IsEnabled and focus in (ctrl, field):
                self.kind = field
        if focus in ('web','step','snap'):
            self.focus_key = focus
        self.roundType.IsEnabled = bool(self.useRound.IsChecked)
        self.tagType.IsEnabled = self.direction.IsEnabled = bool(self.tag.IsChecked)
        self.web.IsEnabled = bool(self.merge.IsChecked)
        try:
            self.read()
        except ValueError as ex:
            self.drawing.Source = None
            self.status.Text = unicode(ex)
            return
        opt = self.options
        if opt[self.kind] is None:
            self.kind = next(k for _, k in SWITCHES if opt[k] is not None)
        if self.expanded:
            self.drawing.Source = explanations(opt, self.focus_key)
        else:
            self.drawing.Source = clearance_guide(self.kind, opt[self.kind], opt['round'])
        self.status.Text = u'Esc — перенос марки. Два Esc — итог проверки.'
        self.go.IsEnabled = True

    def read(self):
        opt = dict(self.options)
        for field in NUMS:
            tb = getattr(self, field)
            if not tb.IsEnabled:
                opt[field] = None if field != 'web' else 0.
                continue
            try:
                opt[field] = _number(tb.Text)
            except Exception:
                raise ValueError(u'Введите число от 0 до 10 000 мм.')
        if all(opt[k] is None for _, k in SWITCHES):
            raise ValueError(u'Включите хотя бы одну категорию сетей.')
        for ctrl, key in CHECKS:
            opt[key] = bool(getattr(self, ctrl).IsChecked)
        opt['tag_symbol'] = self.tags[self.tagType.SelectedIndex] if opt['tag_enabled'] else None
        opt['direction'] = ('auto', 'horizontal', 'vertical')[self.direction.SelectedIndex]
        if self.levelChoice.SelectedIndex>=0:
            opt['level'] = self.levels[self.levelChoice.SelectedIndex]
        opt['symbol'] = self.rects[self.rectType.SelectedIndex]
        if self.rounds:
            opt['round_symbol'] = self.rounds[self.roundType.SelectedIndex]
        self.options = opt

    @guarded
    def submit(self, sender, event):
        if self.go.IsEnabled and not self.failed:
            self.read()
            self.action = 'create'
            self.Close()


def create_area(doc, view, box, options):
    try:
        report = H.scan(doc, view, box.Min, box.Max, options)
    except ValueError as ex:
        return unicode(ex).rstrip("."), False
    rows = report['rows']
    fresh = [r for r in rows if r['status'] == 'new']
    updates = [r for r in rows if r['status']=='update']
    changed = False
    if fresh or updates:
        tx = DB.Transaction(doc, TITLE)
        try:
            if tx.Start() != DB.TransactionStatus.Started:
                raise RuntimeError(u'Не удалось начать создание отверстий.')
            needs_tags = H.update_openings(doc,view,updates,options) if updates else []
            # Если Revit откатил исходное отверстие, внутри него ничего не вставляем.
            failed = set(r['existing_id'] for r in updates if r['status']!='update')
            for r in fresh:
                if r.get('split_from') in failed:
                    r.update(status='conflict',note=u'Исходный проём остался без изменений')
            fresh = [r for r in fresh if r['status']=='new']
            placed = H.place(doc, view, fresh, options['symbol'], options) if fresh else []
            if len(placed) != len(fresh):
                raise ValueError(u'Часть отверстий не прошла проверку.')
            needs_tags.extend(zip(placed,fresh))
            tag_errors = []
            changed = bool(fresh or any(r['status']=='update' for r in updates))
            if needs_tags and options.get('tag_symbol') is not None:
                elements,targets = zip(*needs_tags)
                tag_errors = H.tag_openings(doc, view, elements, targets, options, rows)
            if not changed:
                tx.RollBack()
            elif tx.Commit() != DB.TransactionStatus.Committed:
                raise RuntimeError(u'Revit отменил изменение отверстий на этом участке.')
        except Exception:
            if tx.GetStatus() == DB.TransactionStatus.Started:
                tx.RollBack()
            raise
        finally:
            tx.Dispose()
    notes = []
    if fresh:
        notes.append(u'Создано %s' % len(fresh))
    updated = [r for r in updates if r['status']=='update']
    if updated:
        notes.append(u'Исправлено %s' % len(updated))
        for r in updated:
            if r.get('split_count'):
                notes.append(u'Разделено 1 → %s' % r['split_count'])
            if r['absorb']:
                notes.append(u'Объединено %s → 1' % (1+len(r['absorb'])))
    adjusted = [r['side_note'] for r in fresh+updated if r.get('side_note')]
    if adjusted:
        notes.append(adjusted[0] if len(adjusted)==1 else u'У стен скорректировано %s' % len(adjusted))
    edge = [r['wall_edge_delta'] for r in fresh+updated if r.get('wall_edge_delta')]
    if edge:
        notes.append(u'До края стены · расхождение %s мм' % unicode(round(max(edge),3)).replace('.',','))
    if changed and needs_tags and options.get('tag_symbol') is not None:
        notes.append(u'Новых марок %s' % (len(needs_tags)-len(tag_errors)))
        if tag_errors:
            notes.append(u'Ошибка марки — ' + tag_errors[0][:95])
    if not rows and not report['warnings']:
        notes.append(u'Нет видимых проходов. Обведите пересечение сети со стеной')
    existing = sum(r['status']=='exists' for r in rows)
    if existing:
        notes.append(u'Без изменений %s' % existing)
    skipped = [r for r in rows if r['status'] not in ('new','exists','update')]
    if skipped:
        notes.append(u'Пропущено %s' % len(skipped))
    if len(rows)==1 and rows[0].get('merge_note') and not skipped:
        notes.append(rows[0]['merge_note'])
    if report['foreign']:
        notes.append(u'Пропущены конфликтующие плиты других моделей')
    elif report['warnings']:
        notes.append(u'Предупреждений %s' % len(report['warnings']))
    if 'history' in options:
        G.record_area(options['history'],report,H._pt(box.Min),H._pt(box.Max))
        options['scanned'] = True
    return u'  ·  '.join(notes), changed


def run_series(doc, ui, view, options, bar=None):
    # Настройки закрыты, транзакции только внутри отдельного участка.
    message = u''
    def show(prompt):
        if bar is not None:
            bar.message_tb.Text = prompt
        return prompt
    while True:
        end = u'показать список' if options.get('history') else u'выход'
        prompt = show(message + u'Обведите участок. Esc — перенести марку. Два Esc — ' + end + u'.')
        try:
            box = ui.Selection.PickBox(PickBoxStyle.Crossing, prompt)
        except OperationCanceledException:
            try:
                ref = ui.Selection.PickObject(ObjectType.Element,
                    show(u'Выберите марку отверстия. Ещё раз Esc — ' + end + u'.'))
            except OperationCanceledException:
                return
            try:
                tag = H.opening_tag(doc, view, ref)
                target = ui.Selection.PickPoint(getattr(ObjectSnapTypes, 'None'),
                    show(u'Укажите новое место марки по горизонтали или вертикали. Esc — отменить перенос.'))
                H.move_tag(doc, view, tag, target, options)
                ui.RefreshActiveView()
                message = u'Марка перемещена.  '
            except OperationCanceledException:
                message = u'Перенос отменён.  '
            except Exception as ex:
                message = u'Марка не перемещена. ' + unicode(ex).split('\n')[0][:96] + u'.  '
            continue
        result, created = create_area(doc, view, box, options)
        message = result + u'.  '
        if created:
            ui.RefreshActiveView()


def report_cache(view, items=None):
    # Снимок последней серии только в памяти текущего Revit, отдельно для каждого плана.
    import json
    from System import AppDomain
    key = 'XYZ.WallOpenings.issues.' + str(view.Document.GetHashCode()) + '.' + view.UniqueId
    domain = AppDomain.CurrentDomain
    if items is not None:
        domain.SetData(key,json.dumps(items,ensure_ascii=False))
    else:
        return json.loads(domain.GetData(key) or '[]')


class Issues(forms.WPFWindow):
    def __init__(self, view, items, index, position, hint):
        from System.Windows.Controls import StackPanel, TextBlock, ListBoxItem
        from System.Windows.Data import Binding
        from System.Windows import Thickness, TextWrapping, FontWeights
        forms.WPFWindow.__init__(self,os.path.join(os.path.dirname(__file__),'Issues.xaml'))
        forms.theme(self,u'Проверка отверстий',u'%s  ·  Замечаний %s' % (view.Name,len(items)))
        from System.Windows import WindowStartupLocation
        self.WindowStartupLocation = WindowStartupLocation.Manual
        self.Left,self.Top,self.Width,self.Height = position
        self.action = None
        self.hint.Text = hint or u'Двойной щелчок по строке приблизит участок и выделит элементы. Закрыть — остаться на этом месте.'
        for i,item in enumerate(items):
            container = ListBoxItem()
            panel = StackPanel()
            container.Content = panel
            panel.Margin = Thickness(4,5,4,6)
            def line(text, size=13, bold=False):
                t = TextBlock()
                binding = Binding('Foreground')
                binding.Source = container
                t.SetBinding(TextBlock.ForegroundProperty,binding)
                t.TextWrapping = TextWrapping.Wrap
                t.FontSize = size
                if bold:
                    t.FontWeight = FontWeights.SemiBold
                t.Text = text
                panel.Children.Add(t)
            title = u'%s. %s' % (i+1,item['kind'])
            if item.get('systems'):
                title += u'  ·  ' + u', '.join(item['systems'])
            line(title,14,True)
            note = item['note']
            if note.startswith(u'Сеть выходит за край стены на '):
                note = note.split(u' · ')[0].replace('.',',')
            line(note)
            detail = []
            if item.get('related'):
                detail.append(u'Проём ' + u', '.join(map(str,item['related'])))
            if item.get('wall'):
                detail.append(u'Стена %s' % item['wall'])
            if item.get('ids') and item['kind']!=u'Предупреждение':
                detail.append(u'Сеть ' + u', '.join(map(str,item['ids'])))
            if detail:
                line(u'  ·  '.join(detail),12)
            if item.get('source'):
                panel.ToolTip = item['source']
            self.places.Items.Add(container)
        self.entries = items
        self.places.SelectionChanged += self.on_selection
        self.edgeCreate.Click += self.create_edge
        self.places.SelectedIndex = index
        self.places.ScrollIntoView(self.places.SelectedItem)
        self.locate.Click += self.pick
        self.places.MouseDoubleClick += self.pick
        self.restore.Click += self.back

    def on_selection(self, sender, event):
        self.edgePanel.Visibility = Visibility.Collapsed
        index = self.places.SelectedIndex
        if index>=0 and self.entries[index].get('dimensions'):
            width,height,depth,cut = self.entries[index]['dimensions']
            self.edgeInfo.Text = u'Проём %s × %s мм  ·  Толщина стены %s мм' % (mm(width),mm(height),mm(depth))
            self.edgePanel.Visibility = Visibility.Visible

    def create_edge(self, sender, event):
        index = self.places.SelectedIndex
        if index>=0 and self.entries[index].get('dimensions'):
            self.action = 'edge'
            self.Close()

    def pick(self, sender, event):
        if self.places.SelectedIndex>=0:
            self.action = 'locate'
            self.Close()

    def back(self, sender, event):
        self.action = 'restore'
        self.Close()


def focus_issue(ui,view,viewport,item):
    from System.Collections.Generic import List
    selected = List[DB.ElementId]()
    for eid in item.get('related',[])+item['ids']:
        element = ui.Document.GetElement(DB.ElementId(eid))
        if element is not None and not selected.Contains(element.Id):
            selected.Add(element.Id)
    if item.get('center'):
        center = H._xyz(item['center'])
        half = 2000./H.MM
        shift = view.RightDirection.Multiply(half).Add(view.UpDirection.Multiply(half))
        viewport.ZoomAndCenterRectangle(center.Subtract(shift),center.Add(shift))
    elif selected.Count:
        ui.ShowElements(selected)
    else:
        return u'Не удалось найти элемент. Обведите участок ещё раз.'
    ui.Selection.SetElementIds(selected)
    ui.RefreshActiveView()
    return u'Выберите другую строку или закройте список, чтобы остаться здесь.'


def show_issues(ui,view,items,options):
    viewport = next((w for w in ui.GetOpenUIViews() if w.ViewId==view.Id),None)
    if not viewport or not items:
        return
    original = viewport.GetZoomCorners()
    selection = ui.Selection.GetElementIds()
    work = SystemParameters.WorkArea
    position = (work.Left+12,work.Top+75,min(456,work.Width*.45),min(525,work.Height*.78))
    index,hint = 0,u''
    while ui.ActiveView.Id==view.Id:
        win = Issues(view,items,index,position,hint)
        win.ShowDialog()
        if not win.action:
            return
        position = (win.Left,win.Top,win.Width,win.Height)
        index = win.places.SelectedIndex
        try:
            # Вызовы Revit только после закрытия модального окна.
            if win.action=='restore':
                viewport.ZoomAndCenterRectangle(original[0],original[1])
                ui.Selection.SetElementIds(selection)
                ui.RefreshActiveView()
                return
            if win.action=='edge':
                hint = H.create_to_edge(ui.Document,view,items[index],options)
                report_cache(view,items)
                ui.RefreshActiveView()
            else:
                hint = focus_issue(ui,view,viewport,items[index])
        except Exception as ex:
            hint = unicode(ex).split(chr(10))[0][:160]


def main():
    doc, ui = revit.doc, revit.uidoc
    view = doc.ActiveView
    if doc.IsFamilyDocument or view.ViewType != DB.ViewType.FloorPlan or not view.GenLevel:
        forms.alert(u'Откройте план этажа, на котором видны инженерные сети и стены.', title=TITLE)
        return
    levels = sorted(DB.FilteredElementCollector(doc).OfClass(DB.Level),key=lambda l:l.ProjectElevation)
    rects, rounds = H.symbols(doc), H.symbols(doc, True)
    if not rects:
        forms.alert(u'В проекте нет семейства «%s». Отверстия не созданы.' % H.RECT, title=TITLE)
        return
    project = doc.ProjectInformation.UniqueId if doc.ProjectInformation else None
    win = Window(view, rects, rounds, H.tag_symbols(doc, view),levels,project)
    previous = report_cache(view)
    if previous:
        win.lastReport.Content = u'Замечания (%s)' % len(previous)
        win.lastReport.Visibility = Visibility.Visible
        win.status.Text = u'Замечания с последнего обвода этого плана.'
    try:
        win.ShowDialog()
    finally:
        if win.IsVisible:
            win.Close()
    if win.action=='report':
        show_issues(ui,view,previous,win.options)
        return
    if not win.failed:
        try:
            win.save_preferences()
        except Exception:
            from pyrevit import script
            script.get_logger().warning(u'Не удалось сохранить настройки отверстий. ' + traceback.format_exc())
    if win.action == 'create' and not win.failed:
        from System.Windows.Media import Brushes
        bar = None
        try:
            try:
                bar = forms.WarningBar(title=TITLE, height=40, background=Brushes.DarkSlateGray,
                                       foreground=Brushes.White)
                bar.Show()
            except Exception:
                if bar is not None:
                    bar.Close()
                bar = None
            history = win.options['history'] = []
            run_series(doc, ui, view, win.options, bar)
        finally:
            if bar is not None:
                bar.Close()
        if history or win.options.get('scanned'):
            report_cache(view,history)
            if history:
                show_issues(ui,view,history,win.options)


if __name__ == '__main__':
    try:
        main()
    except Exception as ex:
        forms.alert(u'Не удалось выполнить команду.\n%s' % ex, title=TITLE, expanded=traceback.format_exc())
