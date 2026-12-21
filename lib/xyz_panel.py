# -*- coding: utf-8 -*-
"""Панель «Оформить» на вкладке XYZ — проверка и обновление живой панели.

Почему не через API Revit: панель «Оформить» РОДНАЯ — её создаёт сам pyRevit
из бандла XYZ.tab/Annotate2.panel. Создать свою панель на вкладке pyRevit
нельзя: UIApplication.CreateRibbonPanel отвечает «Unexpected tab» (вкладку
создал pyRevit, а не наша надстройка). Снятую с ленты панель Revit не
забывает. Значит состав панели меняется только пересборкой сессии pyRevit
(Reload), а плагин следит за тем, чтобы панель была актуальной.

Что делает модуль:
  * сверяет состав живой панели с ожидаемым (GROUPS = бандл);
  * если состав старый — пишет в лог и просит pyRevit пересобрать сессию;
  * обновляет значки и подсказки кнопок на живой панели (тексты берутся из
    bundle.yaml — Reload сам их не обновляет);
  * ставит панель на прежнее место — сразу после «Разнести».

Состав (db, 19.12.2026): «По красоте» — крупная кнопка, остальные 17 — мелкие
иконками в шести стопках по 3, сгруппированных по смыслу:
    Марки (Сброс марок, Скопом, Марки без наездов)
    Раскладка (Друг под другом, Рядом, Измерить шаг)
    Колонка (Колонка, Реверс)
    Выноски (Марка с выноской, Длина выноски, Выноска по оси)
    Форма выноски (Прямая выноска, Равный шаг, Конец в середину)
    Нумерация (Нумерация кликами, Нумерация по часовой, Участки фреона)

Значки — родной загрузчик pyRevit (pyrevit.coreutils.ribbon.ButtonIcons):
маленький 32px@192dpi, средний 48px@192dpi, большой 64px@192dpi — ровно как
ставит сам pyRevit. Своими картинками палитру портить нельзя (db, 19.12).

    import xyz_panel
    xyz_panel.ensure(__revit__)     # из startup.py
"""
import io
import os
import sys
import time
import traceback

import clr
clr.AddReference('AdWindows')
clr.AddReference('PresentationCore')
from System import AppDomain
from System.IO import File, FileStream, FileMode, FileAccess, FileShare
from System.Reflection import BindingFlags
from System.Windows.Media.Imaging import BitmapImage, BitmapCacheOption
from Autodesk.Windows import ComponentManager
from Autodesk.Revit.UI import PushButtonData

try:
    # родной загрузчик значков pyRevit — чтобы палитра была ровно как у плагина
    from pyrevit.coreutils.ribbon import ButtonIcons
except Exception:
    ButtonIcons = None

TAB = u'XYZ'
TITLE = u'Оформить'
NEW_NAME = u'Оформить_матrix'
ANCHOR = u'Разнести'      # панель, после которой стоит «Оформить» (прежнее место)
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(os.path.dirname(HERE), 'XYZ.tab', 'Annotate2.panel')
ICONS = os.path.join(HERE, 'icons')
# лог — в общую папку pyRevit: путь ПК Береста на других ПК не писался
LOG = os.path.join(os.path.expanduser('~'), 'AppData', 'Roaming', 'pyRevit',
                   'xyz_panel.log')
# общая облачная папка: состояние панели видно с другого ПК
CLOUD_DIR = u'D:\\Yandex.Disk\\REVIT\\Приложения и плагины\\pyRevit\\_status'

# имя кнопки, класс в сборке pyRevit, папка кнопки (значок + подписи)
GROUPS = (
    ((u'Align', u'xyz_xyz_annotate2_align', u'Align.pushbutton'),),
    ((u'Reset', u'xyz_xyz_annotate2_marks_reset', u'Marks.stack/Reset.pushbutton'),
     (u'Merge', u'xyz_xyz_annotate2_marks_merge', u'Marks.stack/Merge.pushbutton'),
     (u'Declutter', u'xyz_xyz_annotate2_marks_declutter', u'Marks.stack/Declutter.pushbutton')),
    ((u'AlignV', u'xyz_xyz_annotate2_layout_alignv', u'Layout.stack/AlignV.pushbutton'),
     (u'AlignH', u'xyz_xyz_annotate2_layout_alignh', u'Layout.stack/AlignH.pushbutton'),
     (u'Measure', u'xyz_xyz_annotate2_layout_measure', u'Layout.stack/Measure.pushbutton')),
    ((u'Stack', u'xyz_xyz_annotate2_columns_stack', u'Columns.stack/Stack.pushbutton'),
     (u'Reverse', u'xyz_xyz_annotate2_columns_reverse', u'Columns.stack/Reverse.pushbutton')),
    ((u'Axis', u'xyz_xyz_annotate2_leaders_axis', u'Leaders.stack/Axis.pushbutton'),
     (u'LeadLen', u'xyz_xyz_annotate2_leaders_leadlen', u'Leaders.stack/LeadLen.pushbutton'),
     (u'LeadAxis', u'xyz_xyz_annotate2_leaders_leadaxis', u'Leaders.stack/LeadAxis.pushbutton')),
    ((u'Straight', u'xyz_xyz_annotate2_leaderform_straight', u'LeaderForm.stack/Straight.pushbutton'),
     (u'Spread', u'xyz_xyz_annotate2_leaderform_spread', u'LeaderForm.stack/Spread.pushbutton'),
     (u'Snap', u'xyz_xyz_annotate2_leaderform_snap', u'LeaderForm.stack/Snap.pushbutton')),
    ((u'NumClick', u'xyz_xyz_annotate2_numbers_numclick', u'Numbers.stack/NumClick.pushbutton'),
     (u'NumClock', u'xyz_xyz_annotate2_numbers_numclock', u'Numbers.stack/NumClock.pushbutton'),
     (u'Uchastki', u'xyz_xyz_annotate2_numbers_uchastki', u'Numbers.stack/Uchastki.pushbutton')),
)

_keep = []      # держим ссылки на панель
_checked = []   # флаг: self-check импорта движка «Сброс марок» уже делали
_icons_state = {'done': False}   # значки проставлены (иначе перерисовываем каждый тик)
_report_state = {'done': False}  # срез живой панели в облако — раз за сессию


def _selfcheck():
    """Проверка: движок «Сброс марок» импортируется (db, 20.12.2026).

    После переноса папки Annotate.panel -> Annotate2.panel команда «Марка с
    выноской» падала с ImportError: No module named reset_tags. Проверяем при
    каждой загрузке расширения, результат - в xyz_panel_log.txt.
    """
    if _checked:
        return
    _checked.append(1)
    try:
        import xyz_axis
        rt = xyz_axis.reset_tags_mod()
        _log(u'selfcheck: reset_tags=%s | snap_to_element=%s | head_for=%s'
             % (getattr(rt, '__file__', '?'),
                hasattr(rt, 'snap_to_element'), hasattr(rt, 'head_for')))
    except Exception as ex:
        _log(u'selfcheck: ОШИБКА импорта - %s' % ex)


def _log(msg):
    try:
        with io.open(LOG, 'a', encoding='utf-8') as f:
            f.write(u'%s\n' % msg)
    except Exception:
        pass
    _cloud_log(msg)


def _cloud_log(msg):
    """Журнал панели — ещё и в общую облачную папку.

    ПК Глаголево: состояние его ленты видно отсюда без переписки — по этому
    файлу видно, какая панель «Оформить» собрана и почему.
    """
    try:
        if not os.path.isdir(CLOUD_DIR):
            return
        pc = os.environ.get('COMPUTERNAME', '?')
        path = os.path.join(CLOUD_DIR, 'xyz_panel.log')
        with io.open(path, 'a', encoding='utf-8') as f:
            f.write(u'%s [%s] %s\n' % (time.strftime(u'%d.%m.%Y %H:%M:%S'), pc, msg))
    except Exception:
        pass


def _cloud_report(text):
    """Подробный срез состава панели — отдельным файлом в облаке."""
    try:
        if not os.path.isdir(CLOUD_DIR):
            return
        pc = os.environ.get('COMPUTERNAME', '?')
        path = os.path.join(CLOUD_DIR, u'panel_%s_%s.txt'
                            % (pc, time.strftime(u'%Y-%m-%d_%H-%M-%S')))
        with io.open(path, 'w', encoding='utf-8') as f:
            f.write(text)
        _log(u'срез панели в облаке: ' + os.path.basename(path))
    except Exception:
        pass


def _tab():
    for t in ComponentManager.Ribbon.Tabs:
        if t.Id == TAB:
            return t
    return None


def _walk(items):
    """Все кнопки панели, включая вложенные в стопки."""
    for it in items:
        yield it
        sub = getattr(it, 'Items', None)
        if sub is not None:
            try:
                for x in _walk(sub):
                    yield x
            except Exception:
                pass


def _live_by_title(title):
    """Живая панель ленты с указанным заголовком."""
    t = _tab()
    if t is None:
        return None
    for p in t.Panels:
        try:
            if p.Source is not None and p.Source.Title == title:
                return p
        except Exception:
            pass
    return None


def _live_by_id(part):
    """Живая панель ленты, в id которой есть кусок(part)."""
    t = _tab()
    if t is None:
        return None
    for p in t.Panels:
        try:
            sid = p.Source.Id
        except Exception:
            continue
        if sid and part in sid:
            return p
    return None


def _dll():
    """Путь к сборке pyRevit, в которой есть текущие классы кнопок."""
    for a in AppDomain.CurrentDomain.GetAssemblies():
        try:
            if a.GetName().Name is None or a.GetName().Name.find('_XYZ') < 0:
                continue
            if a.GetType(u'xyz_xyz_annotate2_align') is not None:
                return a.Location
        except Exception:
            pass
    return None


def _ru(path, section):
    """Значение ru из bundle.yaml (title / tooltip)."""
    try:
        with io.open(path, encoding='utf-8') as f:
            lines = f.read().splitlines()
    except Exception:
        return u''
    grab = False
    for ln in lines:
        if not grab:
            if ln.strip().split(':')[0] == section and ln.rstrip().endswith(':'):
                grab = True
            continue
        st = ln.strip()
        if st.startswith('ru:'):
            v = st[3:].strip()
            if len(v) > 1 and v[0] == v[-1] and v[0] in (u"'", u'"'):
                v = v[1:-1]
            return v.replace(u'\\n', u'\n')
        if ln and not ln.startswith(' ') and not ln.startswith('\t'):
            break
    return u''


def _icons(folder, big=False):
    """Значки кнопки (маленький, показываемый) — ровно как их ставит pyRevit.

    У крупной кнопки показывается большой значок (64px@192dpi), у кнопки
    в стопке — средний (48px@192dpi); физический размер одинаковый.
    """
    path = os.path.join(ROOT, folder.replace('/', os.sep), 'icon.png')
    if ButtonIcons is None:
        return None, None
    ic = ButtonIcons(path)
    if big:
        return ic.small_bitmap, ic.large_bitmap
    return ic.small_bitmap, ic.medium_bitmap


def _load_png(path):
    """Загрузить PNG как BitmapSource (родной WPF-загрузчик)."""
    if not path or not os.path.exists(path):
        return None
    try:
        fs = FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read)
        try:
            bmp = BitmapImage()
            bmp.BeginInit()
            bmp.StreamSource = fs
            bmp.CacheOption = BitmapCacheOption.OnLoad
            bmp.EndInit()
            bmp.Freeze()
            return bmp
        finally:
            fs.Close()
    except Exception as ex:
        _log(u'load png %s: %s' % (path, ex))
        return None


def _save_png(src, path):
    """Сохранить BitmapSource в PNG (родной WPF-энкодер)."""
    if src is None:
        return False
    try:
        from System.Windows.Media.Imaging import BitmapFrame, PngBitmapEncoder
        try:
            if not os.path.exists(os.path.dirname(path)):
                os.makedirs(os.path.dirname(path))
        except Exception:
            pass
        enc = PngBitmapEncoder()
        enc.Frames.Add(BitmapFrame.Create(src))
        fs = File.Create(path)
        try:
            enc.Save(fs)
        finally:
            fs.Close()
        return True
    except Exception as ex:
        _log(u'save png %s: %s' % (path, ex))
        return False


def _uiapp(app):
    """UIApplication из того, что передал startup.py (__revit__)."""
    try:
        u = getattr(app, 'UIApplication', None)
        if u is not None and hasattr(u, 'GetRibbonPanels'):
            return u
    except Exception:
        pass
    try:
        if hasattr(app, 'GetRibbonPanels'):
            return app
    except Exception:
        pass
    return None


def _adw_panel(rp):
    """AdWindows-панель панели Revit (приватное поле m_RibbonPanel)."""
    try:
        fld = rp.GetType().GetField('m_RibbonPanel',
                                    BindingFlags.Instance | BindingFlags.NonPublic)
        if fld is not None:
            return fld.GetValue(rp)
    except Exception as ex:
        _log(u'm_RibbonPanel: %s' % ex)
    return None


def _item_by_suffix(adw, suffix):
    """Кнопка панели AdWindows по хвосту её id."""
    try:
        items = adw.Source.Items
    except Exception:
        return None
    for it in _walk(items):
        iid = getattr(it, 'Id', None) or u''
        if iid.endswith(suffix):
            return it
    return None


def _native_align_icons(uiapp):
    """Значки «По красоте» с панели, собранной самим pyRevit (16x16/32x32 @96).

    Панель pyRevit снята с ленты, но живёт в реестре Revit — значок можно
    снять с неё и вернуть кнопке один в один.
    """
    if uiapp is None:
        return None, None
    panels = None
    try:
        panels = uiapp.GetRibbonPanels(TAB)
    except Exception:
        try:
            panels = uiapp.GetRibbonPanels()
        except Exception:
            panels = None
    if panels is None:
        return None, None
    for rp in panels:
        try:
            nm = rp.Name
        except Exception:
            continue
        if nm != TITLE:
            continue
        adw = _adw_panel(rp)
        if adw is None:
            continue
        it = _item_by_suffix(adw, u'%Align')
        if it is None:
            continue
        try:
            return it.Image, it.LargeImage
        except Exception as ex:
            _log(u'native align: %s' % ex)
            return None, None
    return None, None


def _align_icons(uiapp, folders):
    """Значки «По красоте»: с панели pyRevit, иначе из сохранённых файлов."""
    small, large = _native_align_icons(uiapp)
    if small is not None:
        _save_png(small, os.path.join(ICONS, 'align_small.png'))
        _save_png(large, os.path.join(ICONS, 'align_large.png'))
        return small, large
    small = _load_png(os.path.join(ICONS, 'align_small.png'))
    large = _load_png(os.path.join(ICONS, 'align_large.png'))
    if small is not None:
        return small, large
    return None, None


def _folder_by_name():
    d = {}
    for grp in GROUPS:
        for name, cls, folder in grp:
            d[name] = folder
    return d


def refresh_icons(uiapp=None):
    """Переставить значки на живой панели — тем же загрузчиком, что и у pyRevit."""
    t = _tab()
    if t is None:
        return 0
    folders = _folder_by_name()
    align_small, align_large = _align_icons(uiapp, folders)
    n = 0
    for p in t.Panels:
        try:
            if p.Source is None or p.Source.Title != TITLE:
                continue
        except Exception:
            continue
        for it in _walk(p.Source.Items):
            iid = getattr(it, 'Id', None) or u''
            name = iid.split(u'%')[-1]
            folder = folders.get(name)
            if not folder:
                continue
            try:
                if name == u'Align':
                    if align_small is None:
                        continue
                    small, large = align_small, align_large
                else:
                    small, large = _icons(folder)
                it.Image = small
                it.LargeImage = large
                n += 1
            except Exception as ex:
                _log(u'%s: icon %s' % (name, ex))
            try:
                # подсказка и заголовок - из bundle.yaml (текст кнопки свежий)
                bdir = os.path.join(ROOT, folder.replace('/', os.sep))
                byml = os.path.join(bdir, 'bundle.yaml')
                tip = _ru(byml, 'tooltip')
                ttl = _ru(byml, 'title')
                atip = getattr(it, 'ToolTip', None)
                if atip is not None:
                    if ttl:
                        atip.Title = ttl.replace(u'\n', u' ')
                    if tip:
                        atip.Content = tip
                    resolve = getattr(it, 'ResolveToolTip', None)
                    if resolve is not None:
                        resolve()
            except Exception as ex:
                _log(u'%s: tooltip %s' % (name, ex))
    _log(u'значков обновлено: %d' % n)
    if n:
        _icons_state['done'] = True
    return n


def _data(name, cls, dll, folder, big):
    """PushButtonData кнопки: текст, подсказка и значок из папки кнопки."""
    d = PushButtonData(name, name, dll, cls)
    bdir = os.path.join(ROOT, folder.replace('/', os.sep))
    text = _ru(os.path.join(bdir, 'bundle.yaml'), 'title')
    tip = _ru(os.path.join(bdir, 'bundle.yaml'), 'tooltip')
    if text:
        d.Text = text
    if tip:
        d.ToolTip = tip
    try:
        if name == u'Align':
            small = _load_png(os.path.join(ICONS, 'align_small.png'))
            large = _load_png(os.path.join(ICONS, 'align_large.png'))
            if small is None:
                return d
        else:
            small, large = _icons(folder, big)
        d.Image = small
        d.LargeImage = large
    except Exception as ex:
        _log(u'%s: icon %s' % (name, ex))
    return d


def _move_after(panel):
    """Переставить панель на прежнее место — сразу после «Разнести».

    Иначе Revit прижимает её к краю ленты и сворачивает в выпадающий список.
    """
    if panel is None:
        return
    t = _tab()
    if t is None:
        return
    try:
        panels = t.Panels
        idx = -1
        i = 0
        for p in panels:
            title = u''
            try:
                title = p.Source.Title
            except Exception:
                pass
            if title == ANCHOR:
                idx = i
                break
            i += 1
        if idx < 0:
            return
        if panels.IndexOf(panel) == idx + 1:
            return
        panels.Remove(panel)
        panels.Insert(idx + 1, panel)
        _log(u'панель переставлена на место %d' % (idx + 1))
    except Exception as ex:
        _log(u'перестановка: %s' % ex)


def _rename_native():
    """Панель, которую pyRevit собрал сам (Annotate2) — заголовок в «Оформать»."""
    p = _live_by_id(u'Annotate2')
    if p is None:
        return None
    try:
        if p.Source.Title != TITLE:
            p.Source.Title = TITLE
            _log(u'заголовок собранной pyRevit панели: %r' % p.Source.Title)
    except Exception as ex:
        _log(u'переименование собранной панели: %s' % ex)
    return p


def _expected_names():
    """Имена кнопок панели «Оформить» — как в бандле (GROUPS)."""
    names = []
    for grp in GROUPS:
        for b in grp:
            names.append(b[0])
    return names


def _names_of(rp):
    """Имена кнопок панели."""
    names = []
    try:
        for it in rp.GetItems():
            try:
                names.append(it.Name)
            except Exception:
                pass
    except Exception:
        pass
    return names


def _hide_panel(rp):
    """Спрятать панель (AdWindows).

    Старая копия «Оформить» остаётся в ленте после обновления плагина и
    закрывает новую (ПК Глаголево, 21.12.2026: инженер видел старую
    раскладку вместо новой).
    """
    adw = _adw_panel(rp)
    if adw is None:
        return False
    try:
        adw.IsVisible = False
        _log(u'старая панель скрыта: %s' % (rp.Name or u''))
        return True
    except Exception as ex:
        _log(u'скрыть панель: %s' % ex)
        return False


def _live_panel(app):
    """Живая панель «Оформить» (Revit API) и имена её кнопок.

    Панель родная: её создаёт сам pyRevit из бандла (XYZ.tab/Annotate2.panel).
    Снятую с ленты панель Revit не забывает, а создать новую на вкладке
    pyRevit нельзя («Unexpected tab») — поэтому состав панели меняется
    только пересборкой сессии pyRevit (Reload).

    После обновления в ленте остаются ДВЕ панели с названием «Оформить»:
    старая (из прошлого бандла) и новая (из текущего). Берём ту, чей состав
    ближе к ожидаемому (GROUPS) — раньше для этого искали «Annotate2» в Id
    панели, но у RibbonPanel в Revit 2025 свойства Id нет вовсе (21.12.2026),
    поэтому выбор шёл по «самой полной» панели — случайно верно.
    """
    u = _uiapp(app)
    if u is None:
        return None, []
    try:
        panels = u.GetRibbonPanels(TAB)
    except Exception:
        panels = []
    same = []
    for rp in panels:
        try:
            if rp.Name == TITLE:
                same.append(rp)
        except Exception:
            pass
    if not same:
        return None, []
    expected = set(_expected_names())
    current = None
    best_score = -1
    for rp in same:
        names = set(_names_of(rp))
        score = len(expected & names)
        if score > best_score:
            best_score = score
            current = rp
    for rp in same:
        if rp is current:
            continue
        _hide_panel(rp)
    return current, _names_of(current)


RELOAD_STAMP = os.path.join(os.path.expanduser('~'), 'AppData', 'Roaming',
                            'pyRevit', 'zb_panel_reload.txt')


def _ask_reload():
    """Попросить pyRevit пересобрать сессию (состав панели «Оформить»).

    Плагин не может создать панель на вкладке pyRevit, поэтому состав
    обновляет только сам pyRevit. Просим один раз на каждую новую версию
    кода (смотрим на метку последнего обновления) — иначе сессия
    пересобиралась бы сама бесконечно.
    """
    upd = 0.0
    try:
        import xyz_selfupdate
        upd = float(open(xyz_selfupdate.STAMP_OK).read().strip() or 0)
    except Exception:
        upd = 0.0
    try:
        last = float(open(RELOAD_STAMP).read().strip() or 0)
    except Exception:
        last = 0.0
    if last and last >= upd:
        return False
    try:
        import io as _io
        with _io.open(RELOAD_STAMP, 'w', encoding='utf-8') as f:
            f.write(u'%f' % time.time())
    except Exception:
        pass
    try:
        import xyz_selfupdate
        xyz_selfupdate.reload_pyrevit(6.0)
        _log(u'панель устарела — прошу пересобрать сессию pyRevit')
        return True
    except Exception as ex:
        _log(u'пересборку сессии не попросил: %s' % ex)
        return False


def _adw_id(rp):
    """Адрес панели из AdWindows (у Revit RibbonPanel в 2025 нет Id).

    Revit API отдаёт только Name/Title, а идентификатор панели (в нём
    виден и адрес бандла) лежит в AdWindows-панели.
    """
    adw = _adw_panel(rp)
    if adw is None:
        return u''
    try:
        return adw.Source.Id or u''
    except Exception:
        return u''


def _composition(app):
    """Подробный срез панелей вкладки: состав, заголовки, адрес.

    У Revit RibbonPanel нет свойства Id (21.12.2026: срез в облако был
    пустой — 36 байт «вкладка XYZ: панелей 6», исключение глоталось), а у
    RibbonItem нет ClassName/AssemblyName. Поэтому: адрес панели — из
    AdWindows, кнопки — Name/ItemText из Revit API.
    """
    lines = []
    u = _uiapp(app)
    if u is None:
        return u'UIApplication недоступен'
    try:
        panels = u.GetRibbonPanels(TAB)
    except Exception:
        panels = []
    lines.append(u'вкладка %s: панелей %d' % (TAB, len(panels)))
    for rp in panels:
        try:
            nm = rp.Name
        except Exception:
            continue
        lines.append(u'ПАНЕЛЬ %r id=%r' % (nm, _adw_id(rp)))
        try:
            items = rp.GetItems()
        except Exception:
            items = []
        for it in items:
            try:
                lines.append(u'   - %s | %s | %s'
                             % (it.Name, it.ItemText, it.GetType().Name))
            except Exception:
                pass
    return u'\n'.join(lines)


def ensure(uiapp, allow_reload=True):
    """Обёртка: любая ошибка — в журнал (панель и облако), а не наружу.

    Раньше исключение из проверки поднималось в startup.py, где его ловили и
    писали только в локальный файл — с другого ПК не видно, почему панель
    не проверяется (21.12.2026, ПК Глаголево).
    """
    try:
        return _ensure(uiapp, allow_reload)
    except Exception:
        _log(u'ошибка проверки панели: %s' % traceback.format_exc())
        return 0


def _ensure(uiapp, allow_reload=True):
    """Проверить панель «Оформить»: состав, значки, подсказки, место на ленте.

    Панель родная (создаёт её pyRevit из бандла), поэтому состав задаёт
    XYZ.tab/Annotate2.panel/bundle.yaml. Если состав не совпадает с
    ожидаемым — панель собрана из старой версии: сообщаем в лог и просим
    пересобрать сессию pyRevit (Reload), вручную состав не меняется.

    allow_reload=False — не просить пересборку (вызов по таймеру, во время
    работы инженера перезагружать сессию нельзя).
    """
    _selfcheck()
    u = _uiapp(uiapp)
    live, names = _live_panel(uiapp)
    expected = _expected_names()
    # срез живой панели — в облако раз за сессию: с другого ПК видно, какая
    # панель реально собрана (21.12.2026, ПК Глаголево)
    if not _report_state['done']:
        # Срез в облако — когда панель уже собрана. В первые секунды сессии
        # лента ещё пуста, и срез в 36 байт («вкладка XYZ: панелей 6»)
        # выглядит как поломка и сбивает разбор (21.12.2026, ПК Глаголево:
        # пустой срез в 08:14:54, полный — в 08:17:25).
        # Если панель не собралась за 30 с — пишем как есть, чтобы был виден факт.
        try:
            _comp = _composition(uiapp)
        except Exception:
            _comp = u''
        _report_state['tries'] = _report_state.get('tries', 0) + 1
        if u'PushButton' in _comp or _report_state['tries'] > 10:
            _report_state['done'] = True
            try:
                _cloud_report(_comp)
            except Exception:
                pass
    if live is not None:
        missing = [n for n in expected if n not in names]
        extra = [n for n in names if n not in expected]
        _move_after(_adw_panel(live))
        # значки и подсказки — раз за сессию: Reload их не обновляет, а
        # перерисовывать их каждый тик незачем (мигание и мусор в журнале)
        if missing or extra:
            _icons_state['done'] = False
        if not _icons_state['done']:
            refresh_icons(u)
        if missing or extra:
            _log(u'панель «%s» устарела: нет кнопок %s, лишние %s'
                 % (TITLE, missing, extra))
            _cloud_report(_composition(uiapp))
            if allow_reload:
                _ask_reload()
            return -1
        return len(expected)
    # панели пока нет — pyRevit соберёт её сам (следующий тик всё поправит)
    _log(u'панель «%s» пока нет на ленте' % TITLE)
    return 0
