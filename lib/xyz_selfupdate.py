# -*- coding: utf-8 -*-
"""Самообновление плагина XYZ (db, 15.12.2026; переделано 21.12.2026).

Задача db: нажать в pyRevit «Reload» — и получить актуальный плагин: свежий
код с GitHub и панель «Оформить» текущего состава. Без копирования папок,
без ZIP-архивов, без ручных кнопок.

Как это работает:
  * startup.py при каждом Reload вызывает update() — код тянется с GitHub
    сам: git-клон (fetch + reset --hard) или ZIP-архив ветки main;
  * если папка расширения НЕ под git (так стоит плагин на ПК Глаголево) —
    код берётся АРХИВОМ с GitHub (ветка main); облачная копия на
    Yandex.Disk — только запасной путь, когда GitHub недоступен, и место
    бэкапа локального кода инженера (db, 21.12.2026: «договорились, что
    выгрузка идёт через GitHub»). Облако никогда не откатывает код,
    уже взятый с GitHub;
  * обновление НЕ отменяется из-за «грязного» дерева: локальные правки
    инженера сначала копируются в %APPDATA%\\pyRevit\\zb_backup\\, потом
    дерево сбрасывается на origin/ветка, и правки возвращаются на место —
    работа не теряется, а обновление проходит;
  * ZIP-обновление синхронизирует папку целиком: файлы, которых нет в новой
    версии, удаляются. Раньше они оставались, и pyRevit продолжал собирать
    из старой папки старую панель «Оформить» (именно это видел db на ПК
    Глаголево);
  * папки панелей, которых больше нет в layout вкладки, убираются тем же
    способом (clean_obsolete_panels) — иначе остаётся вторая панель с тем же
    заголовком;
  * после успешного обновления pyRevit перезагружается сам
    (sessionmgr.reload_pyrevit) — новый код вступает в силу сразу, второе
    нажатие Reload не нужно;
  * троттлинг 10 минут убран: он глотал первое нажатие Reload. Теперь пауза
    90 секунд, и штамп ставится только после успеха — после ошибки (нет сети)
    повторить можно сразу.

Правила: обновление только при старте Revit и при Reload (startup.py), не чаще
раза в полторы минуты, не дольше 30 секунд на операцию. Любая ошибка ничего
не ломает — остаётся рабочая версия. Отключается настройкой xyz_settings
'auto_update' = False.

Адрес репозитория берётся из extension.json ('url'), чтобы не хардкодить.
"""
import datetime
import os
import shutil
import sys
import time
import traceback

HOME = os.path.expanduser('~')
PYREVIT_DIR = os.path.join(HOME, 'AppData', 'Roaming', 'pyRevit')
LOG = os.path.join(PYREVIT_DIR, 'zb_update.log')
STAMP = os.path.join(PYREVIT_DIR, 'zb_update_stamp.txt')       # последняя попытка
STAMP_OK = os.path.join(PYREVIT_DIR, 'zb_update_stamp_ok.txt')  # последний успех
BACKUP = os.path.join(PYREVIT_DIR, 'zb_backup')
# облачный отчёт — общая папка на обоих ПК: туда пишем, что сделало
# самообновление, чтобы состояние второго ПК было видно без переписки.
# Папка лежит ВНЕ облачной копии расширения, чтобы синхронизация копии её
# не затирала.
CLOUD_DIR = u'D:\\Yandex.Disk\\REVIT\\Приложения и плагины\\pyRevit\\_status'
CLOUD_LOG = os.path.join(CLOUD_DIR, 'status.log')
# Облачная эталонная копия расширения — общая папка на обоих ПК (Yandex.Disk).
# Это источник свежего кода для ПК, где папка расширения стоит НЕ под git
# (ПК Глаголево): «нажал Reload — и всё работает» — без сети, без git.exe
# и без прав доступа к приватному репозиторию.
CLOUD_EXT = u'D:\\Yandex.Disk\\REVIT\\Приложения и плагины\\pyRevit\\Расширения\\XYZ.extension'
CLOUD_MARKER = os.path.join(CLOUD_DIR, 'cloud_version.txt')   # метка версии облачной копии
LOCAL_CLOUD_STAMP = os.path.join(PYREVIT_DIR, 'zb_cloud_stamp.txt')  # какая метка уже применена
SOURCE_FILE = os.path.join(PYREVIT_DIR, 'zb_source.txt')      # принудительный источник (проверка)
VERSION_FILE = os.path.join(PYREVIT_DIR, 'zb_version.txt')   # sha последнего обновления
ZIP_STAMP_FILE = os.path.join(PYREVIT_DIR, 'zb_zip_stamp.txt')  # отпечаток архива (ETag)
MIN_INTERVAL = 90           # не чаще раза в полторы минуты после успеха
FAIL_INTERVAL = 20          # после неудачи — повтор не раньше, чем через 20 с
TIMEOUT = 30                # секунд на одну операцию
SKIP_DIRS = ('.git', '__pycache__', 'zb_tmp', 'zb_backup')
# файлы, отвечающие за самообновление и за состав панели: их локальные правки
# не возвращаются на место (иначе на ПК с правками новая логика не доедет
# никогда). Копия инженера остаётся рядом — <файл>.local.bak
SELF_FILES = ('lib/xyz_selfupdate.py', 'startup.py', 'lib/xyz_panel.py')

# Флаги пересборки сессии pyRevit живут в AppDomain, а не в модуле: модуль
# переимпортируется (cleanup делает sys.modules.pop), и флаг в модуле
# обнулялся — вторая пересборка всё равно запрашивалась, и инженер выключал
# Revit (db, 21.12.2026).
try:
    from System import AppDomain
except Exception:
    AppDomain = None
RELOAD_PENDING_KEY = 'xyz_reload_pending_v1'   # пересборка уже запланирована
LAST_RELOAD_KEY = 'xyz_last_reload_v1'         # когда была последняя пересборка


def _domain_get(key):
    """Значение из AppDomain (None, если AppDomain недоступен)."""
    if AppDomain is None:
        return None
    try:
        return AppDomain.CurrentDomain.GetData(key)
    except Exception:
        return None


def _domain_set(key, value):
    """Записать значение в AppDomain (ошибка — не критична)."""
    if AppDomain is None:
        return
    try:
        AppDomain.CurrentDomain.SetData(key, value)
    except Exception:
        pass


def _log(msg):
    try:
        import io
        if not os.path.isdir(PYREVIT_DIR):
            os.makedirs(PYREVIT_DIR)
        with io.open(LOG, 'a', encoding='utf-8') as f:
            f.write(u'%s %s\n' % (datetime.datetime.now().strftime('%d.%m %H:%M:%S'), msg))
    except Exception:
        pass
    try:
        # та же строка — в облако: видно, что происходит на этом ПК, с любого другого
        cloud_report(msg)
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
        try:
            text_types = (str, unicode)      # IronPython 2.7: текст — unicode
        except NameError:
            text_types = (str,)
        if isinstance(val, text_types):
            return val.strip().lower() not in ('off', 'false', 'no', '0', 'нет')
        return bool(val)
    except Exception:
        return True


def _throttled():
    """Прошло ли с последней попытки достаточно времени."""
    now = time.time()
    try:
        last = float(_read(STAMP))
    except Exception:
        last = 0.0
    try:
        ok = float(_read(STAMP_OK))
    except Exception:
        ok = 0.0
    if ok and (now - ok) < MIN_INTERVAL:
        return True
    if not ok and last and (now - last) < FAIL_INTERVAL:
        return True
    return False


def cloud_report(text):
    """Отчёт о работе самообновления — в облачную папку (если диск подключён).

    Облачная папка одна и та же на обоих ПК: по этому файлу видно состояние
    второго ПК, не прося инженера ничего пересылать. В строке — имя ПК.
    """
    try:
        import io
        if not os.path.isdir(CLOUD_DIR):
            parent = os.path.dirname(CLOUD_DIR)
            if not os.path.isdir(parent):
                return False
            os.makedirs(CLOUD_DIR)
        pc = os.environ.get('COMPUTERNAME', '?')
        with io.open(CLOUD_LOG, 'a', encoding='utf-8') as f:
            f.write(u'%s [%s] %s\n' % (datetime.datetime.now().strftime('%d.%m %H:%M:%S'), pc, text))
        return True
    except Exception:
        return False


def _stamp(success):
    _write(STAMP, u'%f' % time.time())
    if success:
        _write(STAMP_OK, u'%f' % time.time())


# ------------------------------------------------------------------ бэкап
_bdir = [None]


def _backup_dir():
    """Папка для копий: %APPDATA%\\pyRevit\\zb_backup\\<дата-время>."""
    if _bdir[0] is None:
        ts = datetime.datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
        _bdir[0] = os.path.join(BACKUP, ts)
    return _bdir[0]


def _backup(ext, rels):
    """Скопировать файлы расширения в папку бэкапа. Список скопированного."""
    done = []
    base = _backup_dir()
    for rel in rels:
        if not rel:
            continue
        src = os.path.join(ext, rel.replace('/', os.sep))
        if not os.path.isfile(src):
            continue
        dst = os.path.join(base, rel.replace('/', os.sep))
        try:
            dd = os.path.dirname(dst)
            if dd and not os.path.isdir(dd):
                os.makedirs(dd)
            shutil.copyfile(src, dst)
            done.append(rel)
        except Exception:
            pass
    return done


def _restore(ext, rels):
    """Вернуть файлы из бэкапа на место (локальные правки инженера)."""
    base = _backup_dir()
    done = []
    for rel in rels:
        src = os.path.join(base, rel.replace('/', os.sep))
        if not os.path.isfile(src):
            continue
        dst = os.path.join(ext, rel.replace('/', os.sep))
        try:
            dd = os.path.dirname(dst)
            if dd and not os.path.isdir(dd):
                os.makedirs(dd)
            shutil.copyfile(src, dst)
            done.append(rel)
        except Exception:
            pass
    return done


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
        import glob
        base = os.environ.get('LOCALAPPDATA', '')
        if base:
            cands.append(os.path.join(base, 'Programs', 'Git', 'cmd', 'git.exe'))
            # GitHub Desktop ставит git внутрь себя: версия папки меняется
            # (app-3.6.11 -> app-3.7.x), поэтому ищем по шаблону, а не по
            # точному имени — иначе на чужом ПК git не найдётся
            pat = os.path.join(base, 'GitHubDesktop', 'app-*',
                               'resources', 'app', 'git', 'cmd', 'git.exe')
            for p in sorted(glob.glob(pat), reverse=True):
                cands.append(p)
    except Exception:
        pass
    cands.append(r'C:\Program Files\Git\cmd\git.exe')
    cands.append(r'C:\Program Files (x86)\Git\cmd\git.exe')
    for c in cands:
        if os.path.isfile(c):
            return c
    return None


def _quote(arg):
    """Аргумент команды для .NET Process: с пробелами — в кавычках."""
    s = str(arg)
    if (' ' in s) or ('\t' in s):
        return '"' + s.replace('"', '\\"') + '"'
    return s


def _run_dotnet(cmd, cwd=None, timeout=TIMEOUT):
    """Запуск команды через .NET Process. (код, вывод) или (None, None).

    Через .NET, а не subprocess: в IronPython чтение из PIPE после
    завершения процесса иногда отдаёт пустую строку — команда выглядит
    «упавшей без ошибки» (так ломался git reset --hard: «reset не прошёл: »).
    """
    try:
        import clr
        try:
            clr.AddReference('System')
        except Exception:
            pass
        from System.Diagnostics import Process, ProcessStartInfo
    except Exception:
        return None, None
    try:
        psi = ProcessStartInfo()
        psi.FileName = str(cmd[0])
        psi.Arguments = ' '.join([_quote(a) for a in cmd[1:]])
        psi.UseShellExecute = False
        psi.RedirectStandardOutput = True
        psi.RedirectStandardError = True
        psi.CreateNoWindow = True
        if cwd:
            psi.WorkingDirectory = cwd
        p = Process.Start(psi)
        out = p.StandardOutput.ReadToEnd()
        err = p.StandardError.ReadToEnd()
        if not p.WaitForExit(timeout * 1000):
            try:
                p.Kill()
            except Exception:
                pass
            return -1, 'таймаут %d с' % timeout
        return int(p.ExitCode), (out or '') + (err or '')
    except Exception as e:
        return -1, str(e)


def _run(cmd, cwd=None, timeout=TIMEOUT):
    """Запустить команду с ограничением по времени. (код, вывод)."""
    code, out = _run_dotnet(cmd, cwd, timeout)
    if code is not None:
        return code, out
    import subprocess
    try:
        p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT)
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


def _dirty_files(ext, git):
    """Список изменённых отслеживаемых файлов (неотслеживаемые не мешают)."""
    code, out = _run([git, 'status', '--porcelain'], cwd=ext, timeout=20)
    files = []
    if code != 0:
        return files
    for ln in (out or '').splitlines():
        if not ln.strip() or ln.startswith('??'):
            continue
        rel = ln[3:].strip()
        if ' -> ' in rel:
            rel = rel.split(' -> ')[-1].strip()
        rel = rel.strip('"')
        if rel:
            files.append(rel.replace('\\', '/'))
    return files


def _git_update(ext, git, hard=False):
    """Обновить клон. True — код изменился.

    Сброс на origin/ветка делается ВСЕГДА: иначе после неудачного pull
    остаются и старые файлы, и мусор в дереве, и обновление не проходит.
    Локальные правки инженера перед сбросом копируются в zb_backup и
    возвращаются на место (если hard=True — не возвращаются: это кнопка
    «Обновить плагин», там нужен полный сброс).
    """
    code, out = _run([git, 'rev-parse', '--abbrev-ref', 'HEAD'], cwd=ext, timeout=10)
    branch = (out or '').strip().splitlines()[-1].strip() if out else ''
    if code != 0 or not branch or branch == 'HEAD':
        return False, 'не git-клон (код %s): %s' % (code, (out or '').strip()[-200:] or 'вывод пуст')
    dirty = _dirty_files(ext, git)
    code, out = _run([git, 'fetch', 'origin', branch], cwd=ext)
    if code != 0:
        return False, 'fetch не прошёл: %s' % (out or '').strip()[-200:]
    code, out = _run([git, 'rev-parse', 'HEAD'], cwd=ext, timeout=10)
    before = (out or '').strip().splitlines()[-1].strip() if out else ''
    backed = []
    if dirty and not hard:
        backed = _backup(ext, dirty)
    code, out = _run([git, 'reset', '--hard', 'origin/%s' % branch], cwd=ext)
    if code != 0:
        # возможна гонка с другим git (index.lock) — пробуем ещё раз
        time.sleep(1.5)
        code, out = _run([git, 'reset', '--hard', 'origin/%s' % branch], cwd=ext)
    if code != 0:
        return False, 'reset не прошёл (код %s): %s' % (code, (out or '').strip()[-300:] or 'вывод пуст')
    # неотслеживаемый мусор в папках плагина (старые панели, кэш) — убрать;
    # копии инженера (*.bak, *.local.bak) не трогаем
    _run([git, 'clean', '-fd', '-e', '__pycache__', '-e', 'zb_tmp',
          '-e', 'zb_backup', '-e', '*.bak', '-e', '*.bak_*', '-e', '*.local.bak',
          'XYZ.tab', 'lib'], cwd=ext)
    restored = []
    if backed:
        restored = _restore(ext, [r for r in backed if r not in SELF_FILES])
        # правка инженера в служебном файле на место не возвращается (иначе
        # новая логика не вступит в силу) — сохраняем рядом
        for rel in backed:
            if rel not in SELF_FILES:
                continue
            try:
                src = os.path.join(_backup_dir(), rel.replace('/', os.sep))
                dst = os.path.join(ext, rel.replace('/', os.sep)) + '.local.bak'
                shutil.copyfile(src, dst)
                _log(u'правка инженера в %s сохранена как %s' % (rel, os.path.basename(dst)))
            except Exception:
                pass
    code, out = _run([git, 'rev-parse', 'HEAD'], cwd=ext, timeout=10)
    after = (out or '').strip().splitlines()[-1].strip() if out else ''
    if after:
        _write(VERSION_FILE, after)
    msg = 'обновлено %s -> %s (ветка %s)' % (before[:7] or '?', after[:7] or '?', branch)
    if restored:
        msg += '; локальные правки сохранены: %d (копия в %s)' % (len(restored), _backup_dir())
    if before and after and before == after:
        return False, 'уже актуально (%s)%s' % (after[:7] or '?',
                                               '; локальные правки сохранены' if restored else '')
    return True, msg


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


def _zip_available(ext):
    """Известен ли адрес архива GitHub (основной транспорт обновлений)."""
    try:
        return bool(_zip_url(ext)) and 'github.com' in _repo_url(ext).lower()
    except Exception:
        return False


def _is_current(msg):
    """Сообщение значит «код уже актуальен», а не «источник недоступен».

    Облако — только ЗАПАСНОЙ путь. Если GitHub ответил «уже актуально»,
    облачная (более старая) копия не должна откатывать код назад
    (db, 21.12.2026: «договорились, что выгрузка идёт через GitHub»).
    """
    if not msg:
        return False
    m = msg.lower()
    return u'уже актуально' in m or u'совпадают' in m


def _cloud_fallback(ext):
    """Запасной путь — облачная копия. Вызывается, когда GitHub недоступен.

    Не откатываем код назад: если облако уже применено (метка совпадает) —
    нового там ничего нет.
    """
    if not os.path.isdir(CLOUD_EXT):
        return False, u'облачной копии нет'
    try:
        mark = _cloud_marker()
        if mark and mark == _read(LOCAL_CLOUD_STAMP):
            return False, u'облако: метка %s уже применена' % mark[:7]
    except Exception:
        pass
    return _cloud_update(ext)


def _zip_stamp(url, timeout=TIMEOUT):
    """Отпечаток архива на GitHub — чтобы понять, что он изменился, ничего не качая.

    HEAD-запрос (ETag архива) — в отличие от API GitHub, лимитов на него нет:
    у фирмы все инженеры за одним IP, запрос к API быстро упёрся бы в 60/час.
    """
    # 1) .NET — так работает внутри Revit (IronPython)
    try:
        import clr
        try:
            clr.AddReference('System')
        except Exception:
            pass
        from System.Net import WebRequest
        req = WebRequest.Create(url)
        req.Method = 'HEAD'
        req.Timeout = timeout * 1000
        resp = req.GetResponse()
        try:
            etag = resp.Headers['ETag']
            length = resp.ContentLength
        finally:
            resp.Close()
        if etag:
            return u'etag:%s' % etag
        if length:
            return u'len:%s' % length
    except Exception:
        pass
    # 2) обычный HEAD через urllib
    try:
        try:
            import urllib2
            r = urllib2.Request(url)
            r.get_method = 'HEAD'
            resp = urllib2.urlopen(r, timeout=timeout)
        except ImportError:
            import urllib.request
            r = urllib.request.Request(url, method='HEAD')
            resp = urllib.request.urlopen(r, timeout=timeout)
        try:
            try:
                etag = resp.headers.get('ETag') or resp.getheader('ETag', '')
            except AttributeError:
                etag = resp.getheader('ETag', '')
        finally:
            resp.close()
        if etag:
            return u'etag:%s' % etag
    except Exception:
        pass
    # 3) крайний случай — запросить первый байт и узнать общий размер
    try:
        try:
            import urllib2
            r = urllib2.Request(url)
            r.add_header('Range', 'bytes=0-0')
            resp = urllib2.urlopen(r, timeout=timeout)
            cr = resp.getheader('Content-Range', '')
            resp.close()
        except ImportError:
            import urllib.request
            r = urllib.request.Request(url, headers={'Range': 'bytes=0-0'})
            resp = urllib.request.urlopen(r, timeout=timeout)
            cr = resp.headers.get('Content-Range', '')
            resp.close()
        if cr:
            return u'range:%s' % cr
    except Exception:
        pass
    return ''


def _remote_sha(ext, timeout=10):
    """SHA последнего коммита main в GitHub.

    Нужен для режима без git: чтобы не качать весь архив при каждом Reload,
    достаточно узнать, изменился ли код.
    """
    try:
        url = _repo_url(ext)
        if url.endswith('.git'):
            url = url[:-4]
        parts = [p for p in url.replace('https://', '').replace('http://', '').split('/') if p]
        if len(parts) < 2:
            return ''
        api = 'https://api.github.com/repos/%s/%s/commits/main' % (parts[-2], parts[-1])
        data = _fetch(api, timeout)
        if not isinstance(data, str):
            data = data.decode('utf-8', 'replace')
        import json
        j = json.loads(data)
        return str(j.get('sha') or '')
    except Exception:
        return ''


def _fetch(url, timeout):
    """Скачать файл (IronPython — urllib2, обычный Python — urllib.request)."""
    try:
        import urllib2
        return urllib2.urlopen(url, timeout=timeout).read()
    except ImportError:
        import urllib.request
        return urllib.request.urlopen(url, timeout=timeout).read()


def _local_files(ext):
    """Все файлы расширения (без служебных папок) — относительные пути."""
    out = []
    for root, dirs, files in os.walk(ext):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fn in files:
            p = os.path.join(root, fn)
            rel = os.path.relpath(p, ext).replace('\\', '/')
            out.append(rel)
    return out


def _zip_update(ext):
    """Нет git — забираем ZIP с GitHub и синхронизируем папку целиком.

    Важно: файлы, которых больше нет в новой версии, УДАЛЯЮТСЯ. Иначе
    старые папки панелей остаются, pyRevit собирает из них вторую панель с
    тем же заголовком — инженер видит «устаревшую панель» (ПК Глаголево).
    Перед заменой всё старое копируется в zb_backup.
    """
    import zipfile
    import tempfile
    import socket
    socket.setdefaulttimeout(TIMEOUT)
    url = _zip_url(ext)
    # 1) самый дешёвый способ узнать, что код изменился: HEAD по ETag архива
    #    (лимитов API GitHub не используем — у фирмы все за одним IP)
    stamp = _zip_stamp(url)
    if stamp and stamp == _read(ZIP_STAMP_FILE):
        return False, 'уже актуально (архив не изменился)'
    # 2) запасная проверка — последний коммит в GitHub
    sha = _remote_sha(ext)
    if sha and sha == _read(VERSION_FILE):
        return False, 'уже актуально (%s)' % sha[:7]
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
        new_files = {}
        for root, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            rel = os.path.relpath(root, src)
            rel = '' if rel == '.' else rel.replace('\\', '/')
            for fn in files:
                r = ('%s/%s' % (rel, fn)) if rel else fn
                new_files[r] = os.path.join(root, fn)
        old_files = [r for r in _local_files(ext) if r not in new_files]
        # в бэкап — всё, что сейчас заменим или снесём
        replace = [r for r in new_files if os.path.isfile(os.path.join(ext, r.replace('/', os.sep)))]
        _backup(ext, old_files + replace)
        changed = 0
        for rel, s in new_files.items():
            d = os.path.join(ext, rel.replace('/', os.sep))
            try:
                if os.path.isfile(d) and _same_file(d, s):
                    continue
                dd = os.path.dirname(d)
                if dd and not os.path.isdir(dd):
                    os.makedirs(dd)
                shutil.copyfile(s, d)
                changed += 1
            except Exception:
                pass
        removed = 0
        for rel in old_files:
            p = os.path.join(ext, rel.replace('/', os.sep))
            try:
                os.remove(p)
                removed += 1
            except Exception:
                pass
        # пустые папки (например, осиротевшие папки панелей)
        for root, dirs, files in os.walk(ext, topdown=False):
            if root == ext:
                continue
            rel = os.path.relpath(root, ext).replace('\\', '/')
            head = rel.split('/')[0]
            if head in SKIP_DIRS:
                continue
            try:
                if not os.listdir(root):
                    os.rmdir(root)
            except Exception:
                pass
        try:
            shutil.rmtree(tmp, ignore_errors=True)
        except Exception:
            pass
        if changed or removed:
            if sha:
                _write(VERSION_FILE, sha)
            if stamp:
                _write(ZIP_STAMP_FILE, stamp)
            return True, 'обновлено из ZIP: файлов %d, удалено лишних %d' % (changed, removed)
        if sha:
            _write(VERSION_FILE, sha)
        if stamp:
            _write(ZIP_STAMP_FILE, stamp)
        return False, 'уже актуально'
    except Exception:
        _log('zip update: ' + traceback.format_exc())
        return False, 'ошибка ZIP'


# ------------------------------------------------------------------ облако (Yandex.Disk)
def _cloud_marker():
    """Метка версии облачной копии расширения (её пишет sync_cloud.ps1)."""
    return _read(CLOUD_MARKER)


def _forced_source():
    """Источник обновления, заданный файлом zb_source.txt (cloud/zip/git).

    Нужен для проверки пути «из облака» на любом ПК, не трогая код.
    """
    v = _read(SOURCE_FILE).strip().lower()
    return v if v in ('cloud', 'zip', 'git') else ''


def _cloud_files(root):
    """Файлы облачной копии: (относительный путь, полный путь).

    Служебные папки и копии инженера (*.bak*) не трогаем — они не часть кода.
    """
    out = []
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and d != '.git']
        for fn in files:
            if fn.endswith('.pyc'):
                continue
            if '.bak' in fn:
                continue
            p = os.path.join(base, fn)
            rel = os.path.relpath(p, root).replace('\\', '/')
            out.append((rel, p))
    return out


def _same_file(a, b):
    """Одинаковое ли содержимое двух файлов.

    Сравнения только по размеру НЕ хватает: правка того же размера
    (например, одна строка в коде) не попадёт в обновление.
    """
    try:
        if os.path.getsize(a) != os.path.getsize(b):
            return False
        with open(a, 'rb') as fa:
            with open(b, 'rb') as fb:
                while True:
                    ca = fa.read(65536)
                    cb = fb.read(65536)
                    if ca != cb:
                        return False
                    if not ca:
                        return True
    except Exception:
        return False


def _cloud_update(ext, marker=''):
    """Скопировать свежий код из облачной копии в локальную папку.

    Файлы, которых в облаке нет, НЕ удаляются: локальный код инженера
    (например, четырёхшаговое окно «Легенда обозначений» на ПК Глаголево)
    не должен пропасть при обновлении. Устаревшие папки панелей убирает
    clean_obsolete_panels — иначе pyRevit соберёт вторую панель «Оформить».
    """
    if not os.path.isdir(CLOUD_EXT):
        return False, 'облачной копии нет: %s' % CLOUD_EXT
    files = _cloud_files(CLOUD_EXT)
    if not files:
        return False, 'облачная копия пуста: %s' % CLOUD_EXT
    # что реально отличается — сначала в бэкап, потом копируем
    replace = []
    for rel, src in files:
        dst = os.path.join(ext, rel.replace('/', os.sep))
        if not os.path.isfile(dst) or not _same_file(dst, src):
            replace.append(rel)
    if replace:
        _backup(ext, replace)
    changed = 0
    for rel, src in files:
        dst = os.path.join(ext, rel.replace('/', os.sep))
        try:
            if os.path.isfile(dst) and _same_file(dst, src):
                continue
            dd = os.path.dirname(dst)
            if dd and not os.path.isdir(dd):
                os.makedirs(dd)
            shutil.copyfile(src, dst)
            changed += 1
        except Exception as ex:
            _log('cloud: не скопирован %s: %s' % (rel, ex))
    mark = marker or _cloud_marker()
    if mark:
        _write(LOCAL_CLOUD_STAMP, mark)
    if changed:
        return True, 'обновлено из облака: файлов %d (метка %s)' % (changed, mark or '?')
    return False, 'облако: файлы совпадают (метка %s)' % (mark or '?')


# ------------------------------------------------------------------ папки панелей
def _tab_layout(ext):
    """Список папок панелей вкладки — из layout в bundle.yaml."""
    path = os.path.join(ext, 'XYZ.tab', 'bundle.yaml')
    try:
        import io
        with io.open(path, encoding='utf-8') as f:
            lines = f.read().splitlines()
    except Exception:
        return []
    out = []
    in_layout = False
    for ln in lines:
        st = ln.strip()
        if not in_layout:
            if st.startswith('layout:'):
                in_layout = True
            continue
        if not st or st.startswith('#'):
            continue
        if st.startswith('- '):
            name = st[2:].strip().strip('\'"')
            if name:
                out.append(name)
            continue
        break
    return out


def _tracked(ext, git, folder):
    """Отслеживается ли папка git'ом (тогда руками не трогаем)."""
    if not git:
        return False
    code, out = _run([git, 'ls-files', '--', folder], cwd=ext, timeout=10)
    return code == 0 and bool((out or '').strip())


def _base(name):
    """Имя папки панели без расширения '.panel' (в layout оно не пишется)."""
    if name and name.endswith('.panel'):
        return name[:-6]
    return name


def clean_obsolete_panels(ext, git=None):
    """Убрать папки панелей, которых больше нет в layout вкладки.

    Панель «Оформить» старой версии жила в папке Annotate.panel; новая — в
    Annotate2.panel. Если старая папка осталась на диске, pyRevit собирает
    из неё вторую панель с тем же заголовком — инженер видит «устаревшую
    панель». Папка убирается в zb_backup (не в пустоту).
    """
    tab = os.path.join(ext, 'XYZ.tab')
    if not os.path.isdir(tab):
        return []
    layout = [_base(n) for n in _tab_layout(ext)]
    if not layout:
        return []
    if git is None:
        git = _find_git()
    removed = []
    for name in sorted(os.listdir(tab)):
        p = os.path.join(tab, name)
        if not os.path.isdir(p):
            continue
        if not name.endswith('.panel'):
            continue
        if name.startswith('_'):
            continue          # отключённые папки (с подчёркиванием) — не трогаем
        if _base(name) in layout:
            continue
        if _tracked(ext, git, 'XYZ.tab/' + name):
            _log('clean: папка %s отслеживается git — не трогаю' % name)
            continue
        try:
            dst = os.path.join(_backup_dir(), 'XYZ.tab', name)
            dd = os.path.dirname(dst)
            if dd and not os.path.isdir(dd):
                os.makedirs(dd)
            shutil.move(p, dst)
            removed.append(name)
        except Exception as ex:
            _log('clean: %s не убрана: %s' % (name, ex))
    if removed:
        _log('clean: убраны устаревшие папки панелей: %s' % ', '.join(removed))
    return removed


# ------------------------------------------------------------------ уборка старых копий расширения
STALE_PREFIXES = (u'xyz.extension_old', u'xyz.extension_backup',
                   u'xyz.extension_bak', u'_backup_xyz')
STALE_NAMES = (u'ХУЙ.extension',)          # старая версия плагина (db, 21.12.2026)
OLD_PLUGIN_MARK = u'hui_ctxpanel.py'   # модуль старой (до переименования) версии


def _is_old_plugin_copy(path, name):
    """Похоже на старую копию нашего же плагина: вкладка <имя>.tab + наши модули.

    Чужое расширение так не выглядит: у него нет ни xyz_*.py, ни hui_*.py.
    """
    if not name.lower().endswith('.extension'):
        return False
    base = name[:-len('.extension')]
    if base.lower() == 'xyz':
        return False
    if not os.path.isdir(os.path.join(path, base + '.tab')):
        return False
    try:
        mods = os.listdir(os.path.join(path, 'lib'))
    except Exception:
        return False
    for f in mods:
        fl = f.lower()
        if fl.endswith('.py') and (fl.startswith('xyz_') or fl.startswith('hui_')):
            return True
    return False


def cleanup_stale_extensions(ext_dir):
    """Убрать из папки Extensions старые копии плагина — в бэкап ВНЕ Extensions.

    На ПК Глаголево рядом с XYZ.extension лежит старая папка «ХУЙ.extension»
    (панели «Залупу», «ХОЧУ», «XXL», вкладка Id «ХУЙ») — из-за неё в ленте
    оставалась старая раскладка панели «Оформить». db 21.12.2026: убрать в бэкап.

    Старая версия опознаётся по ASCII-признакам (без кириллицы в коде):
    имя папки начинается с XYZ.extension_old / XYZ.extension_backup / _backup_XYZ,
    либо внутри есть модули hui_*.py и вкладка не XYZ.tab.
    Возвращает список убранных папок.
    """
    moved = []
    try:
        ext_dir = os.path.abspath(ext_dir)
        parent = os.path.dirname(ext_dir)
        cur = os.path.basename(ext_dir).lower()
        if not os.path.isdir(parent):
            return moved
        try:
            _log(u'cleanup: расширения в папке Extensions: %s'
                 % ', '.join(sorted(os.listdir(parent))))
        except Exception:
            pass
        for name in os.listdir(parent):
            path = os.path.join(parent, name)
            if not os.path.isdir(path):
                continue
            low = name.lower()
            if low == cur:
                continue
            stale = False
            for p in STALE_PREFIXES:
                if low.startswith(p):
                    stale = True
                    break
            if not stale and low in [n.lower() for n in STALE_NAMES]:
                stale = True
            if not stale:
                # старая версия плагина (до переименования в XYZ): её модули
                # называются hui_*.py, а вкладка — не XYZ.tab
                lib = os.path.join(path, 'lib')
                has_old = False
                try:
                    for f in os.listdir(lib):
                        fl = f.lower()
                        if fl.endswith('.py') and fl.startswith('hui_'):
                            has_old = True
                            break
                except Exception:
                    has_old = False
                if not has_old and os.path.isfile(os.path.join(lib, OLD_PLUGIN_MARK)):
                    has_old = True
                if has_old:
                    try:
                        tabs = [t for t in os.listdir(path)
                                if t.lower().endswith('.tab')]
                    except Exception:
                        tabs = []
                    if any(t.lower() != 'xyz.tab' for t in tabs):
                        stale = True
            if not stale and _is_old_plugin_copy(path, name):
                stale = True
            if not stale:
                continue
            try:
                if not os.path.isdir(BACKUP):
                    os.makedirs(BACKUP)
                stamp = time.strftime(u'%Y-%m-%d_%H-%M-%S')
                dest = os.path.join(BACKUP, u'%s_%s' % (name, stamp))
                shutil.move(path, dest)
                moved.append(name)
                _log(u'cleanup: убрана старая копия расширения: %s -> %s'
                     % (name, dest))
            except Exception as ex:
                _log(u'cleanup: не убрать %s: %s' % (name, ex))
    except Exception as ex:
        _log(u'cleanup: ' + repr(ex))
    return moved


# ------------------------------------------------------------------ pyRevit API
def _pyrevit_repo(ext_dir):
    """Репозиторий расширения глазами pyRevit (LibGit2Sharp — git.exe не нужен)."""
    try:
        from pyrevit.coreutils import git as pyrevit_git
        return pyrevit_git.get_repo(ext_dir)
    except Exception:
        return None


def _pyrevit_failed(msg):
    """Сообщение означает, что штатный путь pyRevit не сработал."""
    return (msg.startswith('pyRevit не обновил') or
            msg.startswith('pyRevit не видит репозиторий') or
            msg.startswith('pyRevit API недоступен'))


def _pyrevit_update(ext_dir):
    """Обновить расширение ШТАТНЫМ механизмом pyRevit.

    pyRevit тянет расширения своей библиотекой (LibGit2Sharp) — git.exe на
    машине инженера не нужен. Это ровно тот путь, что использует кнопка
    «Обновить расширения» в менеджере расширений.

    Локальные правки инженера: копия в zb_backup, после обновления —
    возвращаются (служебные файлы не возвращаются, см. SELF_FILES).

    Возвращает (обновилось, сообщение).
    """
    try:
        from pyrevit.versionmgr import updater
    except Exception:
        return False, 'pyRevit API недоступен'
    repo_info = _pyrevit_repo(ext_dir)
    if repo_info is None:
        return False, 'pyRevit не видит репозиторий'
    before = repo_info.last_commit_hash
    # libgit2 не трогает изменённые файлы: сначала убираем локальные правки
    # (в бэкап), потом тянем обновление
    git = _find_git()
    dirty = _dirty_files(ext_dir, git) if git else []
    backed = []
    if dirty:
        backed = _backup(ext_dir, dirty)
        if git:
            _run([git, 'reset', '--hard', 'HEAD'], cwd=ext_dir)
        _log('pyrevit: локальные правки (%d) убраны перед обновлением, копия в %s'
             % (len(dirty), _backup_dir()))
    try:
        updated = updater.update_repo(repo_info)
    except Exception as ex:
        if backed:
            _restore(ext_dir, [r for r in backed if r not in SELF_FILES])
        return False, 'pyRevit не обновил: %s' % ex
    after = getattr(updated, 'last_commit_hash', before) if updated else before
    if backed:
        _restore(ext_dir, [r for r in backed if r not in SELF_FILES])
        for rel in backed:
            if rel not in SELF_FILES:
                continue
            try:
                src = os.path.join(_backup_dir(), rel.replace('/', os.sep))
                dst = os.path.join(ext_dir, rel.replace('/', os.sep)) + '.local.bak'
                shutil.copyfile(src, dst)
            except Exception:
                pass
    changed = bool(before and after and before != after)
    if changed:
        return True, 'pyRevit обновил %s -> %s' % (before[:7], after[:7])
    return False, 'pyRevit: уже актуально (%s)' % (after[:7] or '?')


# ------------------------------------------------------------------ главное
def update(ext_dir=None, force=False, hard=False, source=None):
    """Обновить расширение. Возвращает (обновилось, сообщение).

    Источник кода — GITHUB (db, 21.12.2026: «договорились, что выгрузка
    идёт через GitHub»). Облако на Yandex.Disk — запасной путь, когда GitHub
    недоступен, и место бэкапа локального кода инженера.

      * папка расширения — git-клон (ПК Береста): штатный механизм pyRevit
        (LibGit2Sharp, git.exe не нужен); запасные пути — свой git.exe,
        затем архив GitHub, затем облачная копия;
      * папка НЕ под git (ПК Глаголево): архив GitHub (ветка main);
        облачная копия — только если GitHub не отвечает.

    Облако никогда не откатывает код, уже взятый с GitHub: откат возможен
    только когда GitHub недоступен и в облаке есть что-то новое.

    Источник можно задать принудительно: аргументом source='cloud'|'zip'|'git'
    или файлом %APPDATA%\\pyRevit\\zb_source.txt — для проверки пути.
    """
    try:
        if not hard and not _enabled():
            return False, 'отключено настройкой auto_update'
        if ext_dir is None:
            ext_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if not os.path.isdir(ext_dir):
            return False, 'нет папки расширения'
        if not force and not hard and _throttled():
            return False, 'недавно обновляли'
        git = _find_git()
        src = (source or _forced_source() or 'auto').strip().lower()
        changed, msg = False, ''
        # откуда РЕАЛЬНО взят код — пишем в журнал честно (21.12.2026: строка
        # «источник кода» всегда печатала URL GitHub, даже когда код пришёл
        # из облака, — по логу нельзя было доказать, что обновление идёт
        # через GitHub).
        used = u''
        if src == 'cloud':
            changed, msg = _cloud_update(ext_dir)
            used = u'облако Yandex.Disk (принудительно)'
        elif src == 'zip':
            changed, msg = _zip_update(ext_dir)
            used = u'GitHub (ZIP-архив main)'
        elif src == 'git' and git and os.path.isdir(os.path.join(ext_dir, '.git')):
            changed, msg = _git_update(ext_dir, git, hard=hard)
            used = u'GitHub (git)'
        elif os.path.isdir(os.path.join(ext_dir, '.git')):
            if hard:
                # кнопка «Обновить плагин» — полный сброс на свою ветку
                if git:
                    changed, msg = _git_update(ext_dir, git, hard=True)
                    used = u'GitHub (git, полный сброс)'
                else:
                    changed, msg = _cloud_update(ext_dir)
                    used = u'облако Yandex.Disk (git.exe не найден)'
            else:
                # главный путь — штатный механизм pyRevit (LibGit2Sharp)
                changed, msg = _pyrevit_update(ext_dir)
                used = u'GitHub (git, штатный механизм pyRevit)'
                if (not changed) and _pyrevit_failed(msg):
                    # штатный путь не сработал — добираем своим git.exe,
                    # архивом GitHub, облачной копией
                    if git:
                        c2, m2 = _git_update(ext_dir, git, hard=False)
                        used = u'GitHub (git, запасной путь)'
                    else:
                        c2, m2 = (False, '')
                    if not c2:
                        c2, m2 = _zip_update(ext_dir)
                        used = u'GitHub (ZIP-архив main, запасной путь)'
                    if not c2 and not _is_current(m2):
                        # облако — запасной путь, только если GitHub не ответил
                        c2, m2 = _cloud_fallback(ext_dir)
                        used = u'облако Yandex.Disk (запасной путь, GitHub не ответил)'
                    if c2:
                        changed, msg = True, m2
                    else:
                        msg = '%s; запасной путь: %s' % (msg, m2)
        else:
            # папку ставили не через git (скопировали/распаковали) — забираем код
            # с GITHUB (ZIP-архив ветки main). Облако — только запасной путь, когда
            # сети нет (db, 21.12.2026: «договорились, что выгрузка идёт через GitHub»).
            if _zip_available(ext_dir):
                changed, msg = _zip_update(ext_dir)
                used = u'GitHub (ZIP-архив main)'
                if not changed and not _is_current(msg):
                    c2, m2 = _cloud_fallback(ext_dir)
                    if c2:
                        changed, msg = True, m2
                        used = u'облако Yandex.Disk (запасной путь, GitHub не ответил)'
                    else:
                        msg = '%s; %s' % (msg, m2)
            elif os.path.isdir(CLOUD_EXT):
                changed, msg = _cloud_update(ext_dir)
                used = u'облако Yandex.Disk (GitHub недоступен)'
            else:
                changed, msg = _zip_update(ext_dir)
                used = u'GitHub (ZIP-архив main)'
        # осиротевшие папки панелей — убрать в любом случае
        removed = clean_obsolete_panels(ext_dir, git)
        if removed and not changed:
            msg = '%s; убраны старые панели: %s' % (msg, ', '.join(removed))
        _stamp(bool(changed))
        _log('%s%s' % ('обновлено: ' if changed else 'без изменений: ', msg))
        _log('версия на диске: %s' % version(ext_dir))
        _log('источник кода: %s' % (used or u'неизвестно'))
        _log('репозиторий: %s' % _repo_url(ext_dir))
        _log('облако: метка %s, применена %s' % (_cloud_marker() or '?',
                                                 _read(LOCAL_CLOUD_STAMP) or '?'))
        return changed, msg
    except Exception:
        _log('update: ' + traceback.format_exc())
        _stamp(False)
        return False, 'ошибка обновления'


def version(ext_dir=None):
    """Текущая версия плагина (короткий коммит или «без git»).

    На ПК без git (папка расширения скопирована, а не клонирована) версия
    берётся из zb_version.txt — туда пишется коммит, скачанный с GitHub.
    """
    try:
        if ext_dir is None:
            ext_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        # сначала штатный API pyRevit (работает без git.exe)
        repo_info = _pyrevit_repo(ext_dir)
        if repo_info is not None and repo_info.last_commit_hash:
            return repo_info.last_commit_hash[:7]
        git = _find_git()
        if git and os.path.isdir(os.path.join(ext_dir, '.git')):
            code, out = _run([git, 'rev-parse', '--short', 'HEAD'], cwd=ext_dir, timeout=10)
            if code == 0 and out:
                return out.strip().splitlines()[-1].strip()
        # папка не под git — версия из файла метки (пишется при обновлении)
        sha = (_read(VERSION_FILE) or u'').strip()
        if sha:
            return sha[:7]
        return 'без git'
    except Exception:
        return '?'


def state():
    """Состояние автообновления — для лога (на обоих ПК одинаково)."""
    try:
        import xyz_settings
        val = xyz_settings.get('auto_update')
    except Exception:
        val = '?'
    return u'auto_update=%s, пауза=%d с, версия=%s' % (val, MIN_INTERVAL, version())


_reload_state = {'pending': False}   # пересборка сессии уже запланирована


def reload_pending():
    """Запланирована ли уже пересборка сессии pyRevit.

    Чтобы не пересобирать сессию дважды подряд (инженер работает — лента
    прыгает, 21.12.2026): если пересборка уже в очереди, новую не просим.
    Флаг лежит в AppDomain — модуль переимпортируется, и флаг в модуле
    обнулялся бы (вторая пересборка всё равно уходила).
    """
    v = _domain_get(RELOAD_PENDING_KEY)
    if v is not None:
        return bool(v)
    return bool(_reload_state.get('pending'))


def reload_recent(seconds=120):
    """Была ли пересборка сессии недавно (в пределах seconds назад).

    После пересборки лента уже собрана заново — вторую в очередь не ставим:
    инженер не должен видеть, как лента прыгает дважды подряд.
    """
    ts = _domain_get(LAST_RELOAD_KEY)
    try:
        if ts is None:
            return False
        return (time.time() - float(ts)) < float(seconds)
    except Exception:
        return False


def reload_pyrevit(delay_s=6.0):
    """Перезагрузить сессию pyRevit (как кнопка Reload) — с небольшой задержкой,
    чтобы текущая загрузка успела завершиться.

    Способы (по очереди, пока не сработает): sessionmgr.reload_pyrevit() —
    штатная перезагрузка; sessionmgr.execute_command('...reload') — та же
    команда кнопкой; sessionmgr.load_session() — нижний уровень.
    """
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
        _reload_state['pending'] = True
        _domain_set(RELOAD_PENDING_KEY, True)

        def _do(*args):
            if state['done']:
                return
            state['done'] = True
            _reload_state['pending'] = False
            _domain_set(RELOAD_PENDING_KEY, False)
            _domain_set(LAST_RELOAD_KEY, time.time())
            try:
                timer.Stop()
            except Exception:
                pass
            ok = False
            try:
                _log('reload: перезагружаю сессию pyRevit')
                sessionmgr.reload_pyrevit()
                ok = True
                _log('reload: reload_pyrevit() выполнен')
            except Exception:
                _log('reload: reload_pyrevit не сработал: ' + traceback.format_exc())
            if not ok:
                try:
                    sessionmgr.execute_command('pyrevitcore_pyrevit_pyrevit_tools_reload')
                    ok = True
                    _log('reload: execute_command(reload) выполнен')
                except Exception:
                    _log('reload: execute_command не сработал: ' + traceback.format_exc())
            if not ok:
                try:
                    sessionmgr.load_session()
                    ok = True
                    _log('reload: load_session() выполнен')
                except Exception:
                    _log('reload: load_session не сработал: ' + traceback.format_exc())

        timer.add_Tick(_do)
        timer.Start()
        _log('reload: запланирован через %.1f с' % delay_s)
        return True
    except Exception:
        # таймер не запустился — снимаем флаг, иначе пересборку сессии
        # никто не закажет (cleanup будет ждать её вечно)
        _reload_state['pending'] = False
        _domain_set(RELOAD_PENDING_KEY, False)
        _log('reload: ' + traceback.format_exc())
        return False
