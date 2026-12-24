# -*- coding: utf-8 -*-
"""Настройки плагина XYZ (lib/xyz_settings.py), db 20.10.2026.

Файл %APPDATA%\\pyRevit\\xyz_settings.json (до 30.10.2026 — hui_settings.json). Меняются кнопкой «Сделать → Обработчики».
Ключи:
  elev_marks_auto  — обработчик марок-отметок на взрыв-схемах пересчитывает их при
                     изменении модели (True/False, по умолчанию False: обработчик
                     регистрируется только когда включён).
  tab_position — место вкладки, выбранное через контекстное меню логотипа db.
  tab_after_insert — пока место не выбрано, True ставит XYZ после «Вставить»,
                     False сохраняет порядок Revit.
"""
import io, os, json

PATH = os.path.join(os.environ.get('APPDATA', ''), 'pyRevit', 'xyz_settings.json')
_OLD = os.path.join(os.environ.get('APPDATA', ''), 'pyRevit', 'hui_settings.json')   # до переименования 30.10.2026
if not os.path.exists(PATH) and os.path.exists(_OLD):
    try:
        import shutil as _sh
        _sh.copyfile(_OLD, PATH)
    except Exception:
        PATH = _OLD
DEFAULTS = {'elev_marks_auto': False, 'tab_after_insert': True,
            'newyear': 'on',   # db 14.12.2026: гирлянда включена сразу у всех пользователей
            'auto_update': True}   # db 15.12.2026: плагин сам обновляется с GitHub при Reload
_cache = {'mtime': None, 'data': None}

try:
    _TEXT = unicode          # noqa: F821  (IronPython 2.7)
except NameError:            # Python 3 — файл проверяем и обычным интерпретатором
    _TEXT = str

try:
    _INT_TYPES = (int, long)     # noqa: F821
except NameError:
    _INT_TYPES = (int,)


def _as_text(v):
    """Значение — строка (unicode). bytes распаковываем как utf-8."""
    if isinstance(v, _TEXT):
        return v
    if isinstance(v, bytes):
        try:
            return v.decode('utf-8')
        except Exception:
            return v
    return _TEXT(v)


def _esc(s):
    """Строка в JSON: кавычки, обратные слэши, управляющие и не-ASCII — как \\uXXXX."""
    out = []
    for ch in _as_text(s):
        o = ord(ch)
        if ch == u'"':
            out.append(u'\\"')
        elif ch == u'\\':
            out.append(u'\\\\')
        elif o < 0x20:
            out.append(u'\\u%04x' % o)
        elif o < 0x7f:
            out.append(ch)
        elif o > 0xffff:               # за пределами BMP — суррогатная пара
            o -= 0x10000
            out.append(u'\\u%04x\\u%04x' % (0xd800 + (o >> 10), 0xdc00 + (o & 0x3ff)))
        else:
            out.append(u'\\u%04x' % o)
    return u''.join(out)


def _dump(obj, indent=1, level=0):
    """JSON-текст из одних ASCII-символов.

    IronPython 2.7 в json.dumps с unicode-значениями падает с
    'ascii' codec can't encode character — из-за этого настройки легенды
    не сохранялись. Поэтому JSON пишем сами, а читаем как обычно.
    """
    pad = u' ' * (indent * level)
    pad2 = u' ' * (indent * (level + 1))
    if obj is None:
        return u'null'
    if obj is True:
        return u'true'
    if obj is False:
        return u'false'
    if isinstance(obj, _INT_TYPES):
        return u'%d' % obj
    if isinstance(obj, float):
        return _TEXT(repr(obj))
    if isinstance(obj, dict):
        if not obj:
            return u'{}'
        items = []
        for k in obj:
            items.append(u'%s"%s": %s' % (pad2, _esc(k), _dump(obj[k], indent, level + 1)))
        return u'{\n' + u',\n'.join(items) + u'\n' + pad + u'}'
    if isinstance(obj, (list, tuple)):
        if not obj:
            return u'[]'
        items = []
        for v in obj:
            items.append(u'%s%s' % (pad2, _dump(v, indent, level + 1)))
        return u'[\n' + u',\n'.join(items) + u'\n' + pad + u']'
    return u'"%s"' % _esc(obj)


def load():
    try:
        mt = os.path.getmtime(PATH)
    except Exception:
        return dict(DEFAULTS)
    if _cache['mtime'] != mt:
        try:
            with io.open(PATH, encoding='utf-8') as fh:
                d = json.loads(fh.read())
        except Exception:
            d = {}
        data = dict(DEFAULTS)
        data.update(d)
        _cache['mtime'], _cache['data'] = mt, data
    return dict(_cache['data'])


def get(key):
    return load().get(key, DEFAULTS.get(key))


def set(key, value):
    """Записать значение в хранилище настроек.

    JSON пишем своим писателем (_dump): IronPython 2.7 в json.dumps
    с unicode-значениями падает ('ascii' codec can't encode character),
    и настройки легенды молча не сохранялись.
    """
    d = load()
    d[key] = value
    data = _dump(d).encode('utf-8')
    with io.open(PATH, 'wb') as fh:
        fh.write(data)
    _cache['mtime'] = None
    return True
