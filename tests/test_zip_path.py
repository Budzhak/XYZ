# -*- coding: utf-8 -*-
"""Проверка ZIP-пути самообновления (как на ПК Глаголево: папка НЕ под git).

Сценарий:
  1) папка расширения без .git + файл, которого нет в GitHub (код инженера);
  2) update(force=True) → код берётся с GitHub (ZIP-архив main), лишний файл
     удаляется, но остаётся в бэкапе;
  3) GitHub недоступен (сеть рвётся) → запасной путь: облачная копия.
Все файлы журналов/штампов/бэкапа — в песочнице, живой ПК не трогаем.
"""
import io
import json
import os
import shutil
import sys
import tempfile

WS = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('XYZ_EXT') or os.path.join(WS, '..')
# песочница — ВНЕ исходной папки, иначе копирование уходит в рекурсию
SB = os.path.join(tempfile.gettempdir(), 'xyz_zip_test')
EXT = os.path.join(SB, 'ext')
STATUS = os.path.join(SB, 'status')
BACKUP = os.path.join(SB, 'backup')
PYREV = os.path.join(SB, 'pyrevit')
CLOUD_EXT = os.path.join(SB, 'cloud_ext')
LOCAL_ONLY = 'lib/xyz_legend_local_only.py'

fails = []


def check(cond, msg):
    print(('OK   ' if cond else 'НЕ ОК ') + msg)
    if not cond:
        fails.append(msg)


def _rmtree(path):
    """Удалить папку: git-файлы read-only — .NET/Python их не берут сразу."""
    if not os.path.isdir(path):
        return
    for root, dirs, files in os.walk(path, topdown=False):
        for name in files:
            p = os.path.join(root, name)
            try:
                os.chmod(p, 0o666)
            except Exception:
                pass
    shutil.rmtree(path, ignore_errors=True)


def fresh():
    _rmtree(SB)
    for d in (EXT, STATUS, BACKUP, PYREV, CLOUD_EXT):
        os.makedirs(d)
    # копия расширения БЕЗ .git — как на ПК Глаголево
    for name in os.listdir(SRC):
        if name in ('.git', '__pycache__', 'zb_backup', 'zb_tmp'):
            continue
        s = os.path.join(SRC, name)
        d = os.path.join(EXT, name)
        if os.path.isdir(s):
            shutil.copytree(s, d)
        else:
            shutil.copy2(s, d)
    # файл инженера, которого нет в GitHub
    p = os.path.join(EXT, LOCAL_ONLY.replace('/', os.sep))
    with io.open(p, 'w', encoding='utf-8') as f:
        f.write(u'# код инженера: четырёхшаговая легенда\n')
    # «облачная копия» — запасной путь
    with io.open(os.path.join(CLOUD_EXT, 'extension.json'), 'w', encoding='utf-8') as f:
        f.write(u'{"url": "https://github.com/Budzhak/XYZ.git"}')
    with io.open(os.path.join(CLOUD_EXT, 'cloud_marker.txt'), 'w', encoding='utf-8') as f:
        f.write(u'cloud-test-marker\n')
    with io.open(os.path.join(STATUS, 'cloud_version.txt'), 'w', encoding='utf-8') as f:
        f.write(u'cloud-test-marker | 2026-12-21 | файлов 2\n')


def load():
    lib = os.path.join(EXT, 'lib')
    if lib not in sys.path:
        sys.path.insert(0, lib)
    for m in ('xyz_selfupdate',):
        sys.modules.pop(m, None)
    import xyz_selfupdate as su
    # всё состояние — в песочницу (живой ПК не трогаем)
    su.PYREVIT_DIR = PYREV
    su.LOG = os.path.join(PYREV, 'zb_update.log')
    su.STAMP = os.path.join(PYREV, 'zb_update_stamp.txt')
    su.STAMP_OK = os.path.join(PYREV, 'zb_update_stamp_ok.txt')
    su.BACKUP = BACKUP
    su.VERSION_FILE = os.path.join(PYREV, 'zb_version.txt')
    su.ZIP_STAMP_FILE = os.path.join(PYREV, 'zb_zip_stamp.txt')
    su.LOCAL_CLOUD_STAMP = os.path.join(PYREV, 'zb_cloud_stamp.txt')
    su.SOURCE_FILE = os.path.join(PYREV, 'zb_source.txt')
    su.CLOUD_DIR = STATUS
    su.CLOUD_LOG = os.path.join(STATUS, 'status.log')
    su.CLOUD_MARKER = os.path.join(STATUS, 'cloud_version.txt')
    su.CLOUD_EXT = CLOUD_EXT
    return su


print('=== 1) ZIP-путь: GitHub доступен ===')
fresh()
su = load()
changed, msg = su.update(EXT, force=True)
print('   сообщение: ' + msg)
check('ZIP' in msg or 'обновлено' in msg, u'обновление прошло через ZIP-архив GitHub')
check(changed, u'update() сообщил об изменении')
check(not os.path.isfile(os.path.join(EXT, LOCAL_ONLY.replace('/', os.sep))),
      u'файл инженера удалён из папки (как на ПК Глаголево)')
# бэкап лежит во вложенной папке с меткой времени: <BACKUP>\<дата-время>\<rel>
saved = []
for root, dirs, files in os.walk(BACKUP):
    for fn in files:
        if fn == 'xyz_legend_local_only.py':
            saved.append(os.path.join(root, fn))
check(bool(saved), u'файл инженера сохранён в бэкапе (не потерян): ' + (saved[0] if saved else 'нет'))
check(os.path.isfile(os.path.join(EXT, 'startup.py')), u'startup.py на месте')
check(os.path.isfile(os.path.join(EXT, 'lib', 'xyz_selfupdate.py')), u'lib/xyz_selfupdate.py на месте')
print('   файлов в папке: %d' % len(su._local_files(EXT)))

print()
print('=== 2) запасной путь: GitHub недоступен ===')
fresh()
su = load()


def broken_fetch(url, timeout=None):
    raise IOError('сеть недоступна (тест)')


su._fetch = broken_fetch
changed, msg = su.update(EXT, force=True)
print('   сообщение: ' + msg)
check('облак' in msg, u'при недоступном GitHub плагин взял код из облака')
check(os.path.isfile(os.path.join(EXT, 'startup.py')), u'код на месте после облачного пути')

print()
print('=== 3) облако не откатывает код, взятый с GitHub ===')
fresh()
su = load()
changed, msg = su.update(EXT, force=True)
check('ZIP' in msg, u'первый проход — ZIP (GitHub)')
# второй проход: GitHub отвечает «уже актуально», облако содержит старую версию
with io.open(os.path.join(CLOUD_EXT, 'startup.py'), 'w', encoding='utf-8') as f:
    f.write(u'# СТАРАЯ версия из облака — откатывать нельзя\n')
changed, msg = su.update(EXT, force=True)
print('   сообщение: ' + msg)
with io.open(os.path.join(EXT, 'startup.py'), encoding='utf-8') as f:
    body = f.read()
check('СТАРАЯ версия' not in body, u'облако не откатило код, взятый с GitHub')

print()
if fails:
    print('ТЕСТ НЕ ПРОЙДЕН: ' + str(len(fails)) + ' пунктов')
    for f_ in fails:
        print('   - ' + f_)
    sys.exit(1)
print('ТЕСТ ПРОЙДЕН')
