# -*- coding: utf-8 -*-
"""Самообновление плагина XYZ (db, 15.12.2026).

Задача: чтобы пользователь нажал pyRevit -> Reload и получил актуальную версию
плагина — с новогодним оформлением и всеми кнопками. Сам Reload код с GitHub
не тянет (это отдельная кнопка «Обновить расширение»), а у части пользователей
она не работает: плагин поставлен из ZIP (это не git-клон) или клон остался
«грязным» после неудачного pull.

Поэтому startup.py ДО загрузки модулей обновляет расширение сам:

  * если папка расширения — git-клон: git fetch origin + git reset --hard origin/<ветка>.
    Сброс нужен, потому что после неудачного pull дерево остаётся грязным, и все
    следующие попытки обновления тоже падают с ошибкой «local changes would be
    overwritten»;
  * если git нет (плагин ставили из ZIP): скачиваем ZIP ветки main с GitHub
    и раскладываем поверх папки расширения.

Правила: обновление только при старте Revit и при Reload (startup.py), не чаще
раза в 10 минут, не дольше 30 секунд. Любая ошибка ничего не ломает — остаётся
старая рабочая версия. Отключается настройкой xyz_settings 'auto_update' = False.

Адрес репозитория берётся из extension.json ('url'), чтобы не хардкодить.
"""
import os
import sys
import time
import datetime
import traceback

HOME = os.path.expanduser('~')
PYREVIT_DIR = os.path.join(HOME, 'AppData', 'Roaming', 'pyRevit')
LOG = os.path.join(PYREVIT_DIR, 'zb_update.log')
STAMP = os.path.join(PYREVIT_DIR, 'zb_update_stamp.txt')
MIN_INTERVAL = 600          # не чаще раза в 10 минут
TIMEOUT = 30                # секунд на одну операцию
SKIP_DIRS = ('.git', '__pycache__', 'zb_tmp')


def _log(msg):
    try:
        import io
        if not os.path.isdir(PYREVIT_DIR):
            os.makedirs(PYREVIT_DIR)
        with io.open(LOG, 'a', encoding='utf-8') as f:
            f.write(u'%s %s\n' % (datetime.datetime.now().strftime('%d.%m %H:%M:%S'), msg))
    except Exception:
        pass


def _write(path, text):
    try:
        import io
        with io.open(path, 'w', encoding='utf-8') as f:
            f.write(u'%s' % text)
        return True
    except Exception:
        return False


def _read(path):
    try:
        import io
        with io.open(path, 'r', encoding='utf-8') as f:
            return f.read().strip()
    except Exception:
        return ''


# ------------------------------------------------------------------ настройка
def _enabled():
    """Обновление включено? По умолчанию — да."""
    try:
        import xyz_settings
        val = xyz_settings.get('auto_update')
        if val is None:
            return True
        if isinstance(val, str):
            return val.strip().lower() not in ('off', 'false', 'no', '0', 'нет')
        return bool(val)
    except Exception:
        return True


def _throttled():
    """Прошло ли с последней попытки достаточно времени."""
    try:
        last = float(_read(STAMP))
        return (time.time() - last) < MIN_INTERVAL
    except Exception:
        return False


def _stamp():
    _write(STAMP, u'%f' % time.time())


# ------------------------------------------------------------------ git
def _find_git():
    """Путь к git.exe: сначала PATH, потом типовые места."""
    try:
        import subprocess
        p = subprocess.Popen(['git', '--version'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        p.wait()
        if p.returncode == 0:
            return 'git'
    except Exception:
        pass
    cands = []
    try:
        base = os.environ.get('LOCALAPPDATA', '')
        if base:
            cands.append(os.path.join(base, 'Programs', 'Git', 'cmd', 'git.exe'))
            cands.append(os.path.join(base, 'GitHubDesktop', 'app-3.6.11',
                                      'resources', 'app', 'git', 'cmd', 'git.exe'))
    except Exception:
        pass
    cands.append(r'C:\Program Files\Git\cmd\git.exe')
    cands.append(r'C:\Program Files (x86)\Git\cmd\git.exe')
    for c in cands:
        if os.path.isfile(c):
            return c
    return None


def _run(cmd, cwd=None, timeout=TIMEOUT):
    """Запустить команду с ограничением по времени. (код, вывод)."""
    import subprocess
    try:
        p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except Exception as e:
        return -1, str(e)
    t0 = time.time()
    while p.poll() is None:
        if time.time() - t0 > timeout:
            try:
                p.kill()
            except Exception:
                pass
            return -1, 'таймаут %d с' % timeout
        time.sleep(0.2)
    try:
        out = p.stdout.read()
        try:
            out = out.decode('utf-8', 'replace')
        except Exception:
            out = str(out)
    except Exception:
        out = ''
    return p.returncode, out


def _git_update(ext, git, hard=False):
    """Обновить клон. True — код изменился.

    ВАЖНО: если в клоне есть незакоммиченные правки (у db их всегда полно, пока он
    пишет плагин) — обновление пропускаем, ничего не трогаем. Чужую работу не
    уничтожаем. Только чистое дерево обновляем быстрым переходом (--ff-only).
    hard=True — обновляем принудительно (кнопка «Обновить плагин»): тогда можно
    сбросить и локальные правки, и следы неудачного pull.
    """
    code, out = _run([git, 'rev-parse', '--abbrev-ref', 'HEAD'], cwd=ext, timeout=10)
    branch = (out or '').strip().splitlines()[-1].strip() if out else ''
    if code != 0 or not branch or branch == 'HEAD':
        return False, 'не git-клон'
    dirty = []
    code, out = _run([git, 'status', '--porcelain'], cwd=ext, timeout=15)
    if code == 0:
        dirty = [l for l in (out or '').splitlines() if l.strip() and not l.startswith('??')]
    if dirty and not hard:
        return False, 'есть локальные правки (%d) — обновление пропущено, вашу работу не трогаю' % len(dirty)
    code, out = _run([git, 'fetch', 'origin', branch], cwd=ext)
    if code != 0:
        return False, 'fetch не прошёл: %s' % (out or '').strip()[-200:]
    code, out = _run([git, 'rev-parse', 'HEAD'], cwd=ext, timeout=10)
    before = (out or '').strip().splitlines()[-1].strip() if out else ''
    if dirty and hard:
        # следы неудачного pull или осознанный сброс — чистим дерево
        code, out = _run([git, 'reset', '--hard', 'origin/%s' % branch], cwd=ext)
        if code != 0:
            return False, 'reset не прошёл: %s' % (out or '').strip()[-200:]
    else:
        code, out = _run([git, 'merge', '--ff-only', 'origin/%s' % branch], cwd=ext)
        if code != 0:
            return False, 'обновиться не вышло: %s' % (out or '').strip()[-200:]
    code, out = _run([git, 'rev-parse', 'HEAD'], cwd=ext, timeout=10)
    after = (out or '').strip().splitlines()[-1].strip() if out else ''
    if before and after and before != after:
        return True, 'обновлено %s -> %s (ветка %s)' % (before[:7], after[:7], branch)
    return False, 'уже актуально (%s)' % (after[:7] or '?')


# ------------------------------------------------------------------ zip
def _repo_url(ext):
    """Адрес репозитория из extension.json."""
    try:
        import json
        p = os.path.join(ext, 'extension.json')
        if os.path.isfile(p):
            with open(p, 'rb') as f:
                data = json.loads(f.read().decode('utf-8'))
            url = data.get('url') or ''
            if url:
                return url
    except Exception:
        pass
    return 'https://github.com/Budzhak/XYZ.git'


def _zip_url(ext):
    url = _repo_url(ext)
    if url.endswith('.git'):
        url = url[:-4]
    return url + '/archive/refs/heads/main.zip'


def _fetch(url, timeout):
    """Скачать файл (IronPython — urllib2, обычный Python — urllib.request)."""
    try:
        import urllib2
        return urllib2.urlopen(url, timeout=timeout).read()
    except ImportError:
        import urllib.request
        return urllib.request.urlopen(url, timeout=timeout).read()


def _zip_update(ext):
    """Нет git — забираем ZIP с GitHub и раскладываем поверх расширения."""
    import zipfile
    import shutil
    import tempfile
    import socket
    socket.setdefaulttimeout(TIMEOUT)
    url = _zip_url(ext)
    tmp = tempfile.mkdtemp(prefix='xyz_up_')
    try:
        data = _fetch(url, TIMEOUT)
        zp = os.path.join(tmp, 'main.zip')
        with open(zp, 'wb') as f:
            f.write(data)
        with zipfile.ZipFile(zp) as z:
            z.extractall(tmp)
        src = None
        for name in os.listdir(tmp):
            if os.path.isdir(os.path.join(tmp, name)) and name != '__pycache__':
                src = os.path.join(tmp, name)
                break
        if not src:
            return False, 'в архиве нет папки'
        changed = False
        for root, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            rel = os.path.relpath(root, src)
            if rel == '.':
                rel = ''
            for fn in files:
                s = os.path.join(root, fn)
                d = os.path.join(ext, rel, fn) if rel else os.path.join(ext, fn)
                try:
                    if os.path.isfile(d) and os.path.getsize(d) == os.path.getsize(s) \
                       and os.path.getmtime(d) >= os.path.getmtime(s):
                        continue
                    dd = os.path.dirname(d)
                    if dd and not os.path.isdir(dd):
                        os.makedirs(dd)
                    shutil.copyfile(s, d)
                    changed = True
                except Exception:
                    pass
        try:
            shutil.rmtree(tmp, ignore_errors=True)
        except Exception:
            pass
        if changed:
            return True, 'обновлено из ZIP (%s)' % url
        return False, 'уже актуально'
    except Exception:
        _log('zip update: ' + traceback.format_exc())
        return False, 'ошибка ZIP'


# ------------------------------------------------------------------ главное
def update(ext_dir=None, force=False, hard=False):
    """Обновить расширение. Возвращает (обновилось, сообщение)."""
    try:
        if not hard and not _enabled():
            return False, 'отключено настройкой auto_update'
        if ext_dir is None:
            ext_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if not os.path.isdir(ext_dir):
            return False, 'нет папки расширения'
        if not force and not hard and _throttled():
            return False, 'недавно обновляли'
        _stamp()
        git = _find_git()
        if git and os.path.isdir(os.path.join(ext_dir, '.git')):
            changed, msg = _git_update(ext_dir, git, hard=hard)
        else:
            changed, msg = _zip_update(ext_dir)
        _log('%s%s' % ('обновлено: ' if changed else 'без изменений: ', msg))
        return changed, msg
    except Exception:
        _log('update: ' + traceback.format_exc())
        return False, 'ошибка обновления'


def version(ext_dir=None):
    """Текущая версия плагина (короткий коммит или «без git»)."""
    try:
        if ext_dir is None:
            ext_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        git = _find_git()
        if git and os.path.isdir(os.path.join(ext_dir, '.git')):
            code, out = _run([git, 'rev-parse', '--short', 'HEAD'], cwd=ext_dir, timeout=10)
            if code == 0 and out:
                return out.strip().splitlines()[-1].strip()
        return 'без git'
    except Exception:
        return '?'


def reload_pyrevit(delay_s=2.0):
    """Перезагрузить сессию pyRevit (как кнопка Reload) — с небольшой задержкой,
    чтобы текущая загрузка успела завершиться."""
    try:
        from pyrevit.loader import sessionmgr
    except Exception:
        _log('reload: нет pyrevit.loader.sessionmgr')
        return False
    try:
        from System import TimeSpan
        try:
            from System.Windows.Forms import Timer as WinFormsTimer
        except Exception:
            WinFormsTimer = None
        if WinFormsTimer is not None:
            timer = WinFormsTimer()
            timer.Interval = int(delay_s * 1000)
        else:
            from System.Windows.Threading import DispatcherTimer
            timer = DispatcherTimer()
            timer.Interval = TimeSpan.FromSeconds(delay_s)
        state = {'done': False}

        def _do(*args):
            if state['done']:
                return
            state['done'] = True
            try:
                timer.Stop()
                _log('reload: перезагружаю сессию pyRevit')
                sessionmgr.reload_pyrevit()
            except Exception:
                _log('reload: ' + traceback.format_exc())

        timer.add_Tick(_do)
        timer.Start()
        _log('reload: запланирован через %.1f с' % delay_s)
        return True
    except Exception:
        _log('reload: ' + traceback.format_exc())
        return False
