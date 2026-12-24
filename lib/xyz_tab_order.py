# -*- coding: utf-8 -*-
"""Personal placement of XYZ on the Revit ribbon. Only XYZ may be moved."""
from __future__ import unicode_literals

XYZ = 'XYZ'
DEFAULT = 'after:Insert'
FREE = 'free'
FIRST = 'first'
LAST = 'last'


def preference(settings):
    value = settings.get('tab_position')
    if value in (FIRST, LAST, FREE) or (hasattr(value, 'startswith') and
                                       value.startswith('after:') and value[6:]):
        return value
    return DEFAULT if settings.get('tab_after_insert', True) else FREE


def anchors(tabs):
    """Use stable IDs. Contextual and hidden tabs can disappear with the selection."""
    return [t for t in tabs if t.Id and t.Id != XYZ and t.Title and t.IsVisible
            and not getattr(t, 'IsContextualTab', False)
            and not getattr(t, 'IsMergedContextualTab', False)]


def place(ribbon, value):
    if value == FREE:
        return True
    if ribbon is None:
        return False
    tabs = ribbon.Tabs
    ids = [t.Id for t in tabs]
    if XYZ not in ids:
        return False
    old = ids.index(XYZ)
    ids.pop(old)
    visible = anchors(tabs)
    if not visible:
        return False
    if value == FIRST:
        target = ids.index(visible[0].Id)
    else:
        anchor = visible[-1].Id if value == LAST else value[6:]
        if anchor not in [t.Id for t in visible]:
            return False
        target = ids.index(anchor) + 1
    if target == old:
        return True
    # AdWindows Move() does not repaint the tab strip. Preserve the active tab
    # and put XYZ back at its original index if insertion is rejected.
    tab, active = tabs[old], ribbon.ActiveTab
    try:
        if not tabs.Remove(tab):
            return False
        tabs.Insert(target, tab)
    except Exception:
        if not any(t.Id == XYZ for t in tabs):
            tabs.Insert(min(old, tabs.Count), tab)
        raise
    finally:
        try:
            if active is not None and ribbon.ActiveTab != active:
                ribbon.ActiveTab = active
        except Exception:
            pass
    return True


def menu_for(ribbon, settings, apply, log, ru):
    from System.Windows.Controls import ContextMenu, MenuItem, Separator
    from System.Windows import MessageBox

    def choose(item, event):
        try:
            # One key, one write. Never guess whether a legacy False was intentional.
            settings.set('tab_position', item.Tag)
            apply()
        except Exception as ex:
            log('XYZ tab position: ' + repr(ex))
            MessageBox.Show(('Не удалось настроить вкладку. ' if ru else
                             'Could not set tab position. ') + repr(ex), 'XYZ')

    def add(parent, label, value, current):
        item = MenuItem()
        item.Header = label.replace('_', '__')
        item.Tag = value
        item.IsCheckable = True
        item.IsChecked = value == current
        item.Click += choose
        parent.Items.Add(item)

    def populate(menu, event=None):
        try:
            menu.Items.Clear()
            current = preference(settings.load())
            add(menu, 'В начало ленты' if ru else 'First tab', FIRST, current)
            add(menu, 'После «Вставить»' if ru else 'After Insert', DEFAULT, current)
            other = MenuItem()
            other.Header = 'После другой вкладки' if ru else 'After another tab'
            titles = []
            for tab in anchors(ribbon.Tabs):
                if tab.Id != 'Insert':
                    key = 'after:' + tab.Id
                    titles.append(key)
                    add(other, tab.Title, key, current)
                    if key == current:
                        other.Header = (('После «%s»' if ru else 'After %s') %
                                        tab.Title.replace('_', '__'))
            if current.startswith('after:') and current != DEFAULT and current not in titles:
                other.Header = ('Выбранная вкладка недоступна' if ru else 'Selected tab unavailable')
            other.IsEnabled = other.Items.Count > 0
            menu.Items.Add(other)
            add(menu, 'В конец ленты' if ru else 'Last tab', LAST, current)
            menu.Items.Add(Separator())
            add(menu, 'Не перемещать автоматически' if ru else 'Leave position to Revit', FREE, current)
        except Exception as ex:
            log('XYZ tab menu: ' + repr(ex))

    menu = ContextMenu()
    populate(menu)
    menu.Opened += populate
    return menu
