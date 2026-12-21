# -*- coding: utf-8 -*-
"""Починка окна pyRevIt при запуске Revit (db, 21.12.2026, ПК Глаголево).

При старте Revit с pyRevIt на ПК DESKTOP-H5FCSK1 открывалось окно консоли
pyRevIt с двумя дефектами:

1. «Ambiguous host product "23.1.10.4"» — в базе `pyrevit-hosts.json` две
   записи с одной и той же парой version+build («2023.1.1 Update» и
   «2023.1.1.1 Update»). pyRevIt 7.0.0 при совпадении пишет Warn и
   открывает окно. Фикс применялся вручную на ПК Береста 09.12.2026
   (скрипт `fix_pyrevit_hosts.ps1`, заметка в Бортовом журнале ПК) — на
   ПК Глаголево он не применён. Здесь то же самое автоматически: полные
   дубли (version И build совпадают) удаляются, рядом остаётся резервная
   копия. Версии, общие для РАЗНЫХ сборок, — не дубли, их не трогаем.

2. Трейсбек телеметрии: `EventTelemetry` создаёт `ExternalEvent`, а Revit
   запрещает это вне стандартного API-исполнения (сессия pyRevIt грузится
   не из команды Revit). Ошибка не ловится и обрывает предзагрузку —
   `session_preload.py returned non-zero result: 2`. Правка: создание
   обработчика оборачивается в try/except, телеметрия при этом просто не
   включается, а pyRevIt грузится без ошибки.

Обе правки вступают в силу при СЛЕДУЮЩЕМ запуске Revit: база хостов и
модуль pyRevIt читаются при старте. Повторный запуск безопасен — если
дублей нет, а модуль уже поправлен, ничего не меняется.

Модуль ничего не ломает: любая ошибка — в журнал (локальный и облачный),
наружу не выходит.
"""

import io
import json
import os
import re
import shutil
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))

# общая облачная папка: состояние видно с другого ПК
CLOUD_DIR = u'D:\\Yandex.Disk\\REVIT\\Приложения и плагины\\pyRevit\\_status'
LOG = os.path.join(os.path.expanduser('~'), 'AppData', 'Roaming', 'pyRevit',
                   'xyz_pyrevitfix.log')

# маркер нашей правки в модуле pyRevIt — по нему понимаем, что уже правили
GUARD_MARK = u'# xyz: ExternalEvent guard'

# создание обработчика телеметрии: имя = EventTelemetry(...)
_RE_HANDLER = re.compile(r'^(\s*)([A-Za-z_][A-Za-z_0-9]*)\s*=\s*EventTelemetry\(.*\)\s*$')

_state = {'done': False}


# ------------------------------------------------------------------ журнал
def _log(msg):
    try:
        line = u'%s %s\n' % (_now(), msg)
    except Exception:
        line = u'%s\n' % msg
    try:
        d = os.path.dirname(LOG)
        if d and not os.path.isdir(d):
            os.makedirs(d)
        with io.open(LOG, 'a', encoding='utf-8') as f:
            f.write(line)
    except Exception:
        pass
    _cloud(line)


def _cloud(line):
    """Строка в облачный журнал запуска — видно с другого ПК."""
    try:
        if not os.path.isdir(CLOUD_DIR):
            return
        pc = os.environ.get('COMPUTERNAME', 'PC')
        path = os.path.join(CLOUD_DIR, u'startup_%s.log' % pc)
        with io.open(path, 'a', encoding='utf-8') as f:
            f.write(line)
    except Exception:
        pass


def _now():
    try:
        import datetime
        return datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    except Exception:
        return u'?'


# ------------------------------------------------------- база хостов Revit
def _pyrevit_roots():
    """Папки pyRevIt* в профиле пользователя (APPDATA и LOCALAPPDATA)."""
    roots = []
    for base in (os.environ.get('APPDATA', ''),
                 os.environ.get('LOCALAPPDATA', '')):
        if not base or not os.path.isdir(base):
            continue
        try:
            names = os.listdir(base)
        except Exception:
            continue
        for name in names:
            if name.lower().startswith('pyrevit'):
                p = os.path.join(base, name)
                if os.path.isdir(p) and p not in roots:
                    roots.append(p)
    return roots


def _hosts_files():
    """Все копии pyrevit-hosts.json в профиле."""
    found = []
    for root in _pyrevit_roots():
        for base, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in ('__pycache__', 'zb_tmp')]
            for name in files:
                if name == 'pyrevit-hosts.json':
                    p = os.path.join(base, name)
                    if p not in found:
                        found.append(p)
    return found


def _records(text):
    """Записи базы хостов как список (PowerShell ConvertFrom-Json отдаёт
    массив как один объект — здесь так же)."""
    try:
        data = json.loads(text)
    except Exception:
        return None
    if isinstance(data, list):
        return data
    return [data]


def _dup_indexes(records):
    """Номера записей-полных дублей (version И build совпадают) — все, кроме
    первой в каждой группе."""
    seen = {}
    drop = []
    for i, rec in enumerate(records):
        if not isinstance(rec, dict):
            continue
        key = u'%s|%s' % (rec.get('version'), rec.get('build'))
        if key in seen:
            drop.append(i)
        else:
            seen[key] = True
    return drop


def fix_hosts_db():
    """Убрать полные дубли из копий pyrevit-hosts.json. Возвращает текст."""
    out = []
    files = _hosts_files()
    if not files:
        out.append(u'база хостов не найдена — нечего чинить')
        return u'; '.join(out)
    for path in files:
        try:
            with io.open(path, 'r', encoding='utf-8-sig') as f:
                text = f.read()
            records = _records(text)
            if not records or len(records) < 2:
                out.append(u'%s: не база хостов — пропущено'
                           % os.path.basename(path))
                continue
            drop = _dup_indexes(records)
            if not drop:
                out.append(u'%s: полных дублей нет'
                           % os.path.basename(path))
                continue
            keep = [r for i, r in enumerate(records) if i not in drop]
            new = json.dumps(keep, indent=4, ensure_ascii=False)
            check = _records(new)
            if not check or len(check) != len(keep):
                out.append(u'%s: проверка не прошла — файл не тронут'
                           % os.path.basename(path))
                continue
            if _dup_indexes(check):
                out.append(u'%s: дубли остались — файл не тронут'
                           % os.path.basename(path))
                continue
            # резервная копия рядом, запись — UTF-8 без BOM
            bak = u'%s.bak_xyz_%s' % (path, _stamp())
            shutil.copyfile(path, bak)
            with io.open(path, 'w', encoding='utf-8', newline='\n') as f:
                f.write(new)
            out.append(u'%s: записей %d -> %d (удалено %d), копия %s'
                       % (os.path.basename(path), len(records), len(keep),
                          len(drop), os.path.basename(bak)))
        except Exception:
            out.append(u'%s: ошибка — %s'
                       % (os.path.basename(path),
                          traceback.format_exc().splitlines()[-1]))
    return u'; '.join(out)


def _stamp():
    try:
        import datetime
        return datetime.datetime.now().strftime('%Y-%m-%d_%H%M%S')
    except Exception:
        return u'bak'


# --------------------------------------------------- ошибка телеметрии pyRevIt
def _pyrevitlib_roots():
    """Папки pyrevitlib внутри профилей pyRevIt*."""
    roots = []
    for root in _pyrevit_roots():
        for base, dirs, files in os.walk(root):
            for name in list(dirs):
                if name == 'pyrevitlib':
                    p = os.path.join(base, name)
                    if p not in roots:
                        roots.append(p)
                    dirs.remove(name)
    return roots


def patch_telemetry():
    """Обернуть создание EventTelemetry в try/except — pyRevIt грузится
    без ошибки «ExternalEvent вне стандартного API». Возвращает текст."""
    out = []
    for lib in _pyrevitlib_roots():
        for base, dirs, files in os.walk(lib):
            dirs[:] = [d for d in dirs if d != '__pycache__']
            for name in files:
                # обработчик телеметрии создаётся в модуле пакета (__init__.py)
                # — сканируем только их, обход остаётся быстрым
                if name != '__init__.py':
                    continue
                path = os.path.join(base, name)
                try:
                    if os.path.getsize(path) > 400000:
                        continue
                    with io.open(path, 'r', encoding='utf-8-sig') as f:
                        src = f.read()
                    if GUARD_MARK in src:
                        continue
                    lines = src.splitlines(True)
                    hit = None
                    for i, line in enumerate(lines):
                        m = _RE_HANDLER.match(line.rstrip('\r\n'))
                        if m:
                            hit = (i, m)
                            break
                    if hit is None:
                        continue
                    i, m = hit
                    ind = m.group(1)
                    stmt = lines[i].rstrip('\r\n')
                    target = m.group(2)
                    patched = [
                        u'%stry:\n' % ind,
                        u'%s    %s\n' % (ind, stmt),
                        u'%sexcept Exception:\n' % ind,
                        u'%s    %s = None  %s\n' % (ind, target, GUARD_MARK),
                    ]
                    # без обработчика регистрация событий тоже упала бы —
                    # снимаем флаг «телеметрия активна», если он в модуле есть
                    if u'apptelemetry_state' in src:
                        patched.append(u'%s    apptelemetry_state = False\n'
                                       % ind)
                    lines[i:i + 1] = patched
                    new = u''.join(lines)
                    try:
                        compile(new, path, 'exec')
                    except Exception:
                        out.append(u'%s: после правки не компилируется — '
                                   u'файл не тронут' % name)
                        continue
                    bak = u'%s.bak_xyz_%s' % (path, _stamp())
                    shutil.copyfile(path, bak)
                    with io.open(path, 'w', encoding='utf-8', newline='\n') as f:
                        f.write(new)
                    out.append(u'%s: создание обработчика телеметрии под '
                               u'try/except (копия %s)'
                               % (name, os.path.basename(bak)))
                except Exception:
                    out.append(u'%s: ошибка — %s'
                               % (name,
                                  traceback.format_exc().splitlines()[-1]))
    if not out:
        out.append(u'создание EventTelemetry не найдено — правка не нужна')
    return u'; '.join(out)


# ------------------------------------------------------------------ запуск
def run():
    """Починить оба дефекта. Повторяется в каждой сессии: правка идемпотентна
    (дублей нет — файл не трогаем, маркер в модуле — пропускаем), зато если
    в прошлый раз файл был занят, починим со следующей сессии.

    Ничего не ломает: любая ошибка — в журнал (локальный и облачный),
    наружу не выходит.
    """
    try:
        hosts = fix_hosts_db()
        telem = patch_telemetry()
        msg = u'хосты: %s | телеметрия: %s' % (hosts, telem)
        _log(u'pyrevit fix: ' + msg)
        return msg
    except Exception:
        msg = u'ошибка: ' + traceback.format_exc()
        _log(u'pyrevit fix: ' + msg)
        return msg
