# -*- coding: utf-8 -*-
"""Запись — запуск XYZ Записи (запись экрана со звуком) прямо из Revit.

Ищет программу: <XYZ.extension>\\bin\\XYZ Запись, %LOCALAPPDATA%\\XYZ\\Record.
При необходимости предлагает скачать портативную версию рядом с прежней. Shift+щелчок — открыть папку программы.
"""
import os
import shutil
import tempfile
import clr
clr.AddReference('System')
clr.AddReference('System.IO.Compression')
clr.AddReference('System.IO.Compression.FileSystem')
from System.Diagnostics import FileVersionInfo, Process, ProcessStartInfo
from System.Net import WebClient, ServicePointManager, SecurityProtocolType
from System.IO.Compression import ZipFile
from System.IO import File

__title__ = 'Запись'
EXE = u'XYZ Запись.exe'
REPO_URL = u'https://github.com/Budzhak/XYZ-Record'
VERSION = (19, 18)
TAG = u'v%d.%d' % VERSION
ZIP_URL = REPO_URL + u'/raw/main/XYZ-Record_portable_%s.zip' % TAG
ZIP_SHA256 = '23115013525F884A6D4148A5E3AF3D3810B1AF9B34F84EF744C21087D0E3D600'

HERE = os.path.dirname(os.path.abspath(__file__))
EXT = os.path.abspath(os.path.join(HERE, u'..', u'..', u'..'))
LOCAL = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), u'XYZ', u'Record')


def version(path):
    try:
        info = FileVersionInfo.GetVersionInfo(path)
        return info.FileMajorPart, info.FileMinorPart
    except Exception:
        return (0, 0)


def find_exe():
    candidates = []
    for root in (os.path.join(EXT, u'bin', u'XYZ Запись'), LOCAL):
        if not os.path.isdir(root):
            continue
        for d, subs, files in os.walk(root):
            subs[:] = [name for name in subs if not name.startswith(u'.install-')]
            if EXE in files:
                candidates.append(os.path.join(d, EXE))
    return max(candidates, key=version) if candidates else None


def archive_sha256(path):
    # В Revit 2025+ IronPython не всегда видит сборку .NET 8 при запуске.
    # В .NET Framework SHA256 уже доступен без отдельной сборки.
    from System import BitConverter
    try:
        from System.Security.Cryptography import SHA256
    except ImportError:
        clr.AddReference('System.Security.Cryptography')
        from System.Security.Cryptography import SHA256
    with File.OpenRead(path) as stream, SHA256.Create() as sha:
        return BitConverter.ToString(sha.ComputeHash(stream)).replace('-', '')


def download(previous):
    import xyz_forms as forms
    prompt = (u'Доступно обновление XYZ Записи. В «Обрезать» теперь можно смотреть видео без звука.'
              if previous else u'XYZ Запись не найдена на этом компьютере.')
    if not forms.alert(prompt + u'\n\nСкачать %s с GitHub (около 30 МБ) в\n%s?' % (TAG, LOCAL),
                       title=__title__, yes=True, no=True):
        return previous
    stage = None
    try:
        if not os.path.isdir(LOCAL):
            os.makedirs(LOCAL)
        stage = tempfile.mkdtemp(prefix=u'.install-', dir=LOCAL)
        zp = os.path.join(stage, u'XYZ-Record_portable.zip')
        ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12
        with WebClient() as client:
            client.DownloadFile(ZIP_URL, zp)
        digest = archive_sha256(zp)
        if digest != ZIP_SHA256:
            raise ValueError(u'Контрольная сумма архива не совпадает.')
        ZipFile.ExtractToDirectory(zp, stage)
        folder = os.path.join(stage, u'XYZ Запись')
        if version(os.path.join(folder, EXE)) != VERSION:
            raise ValueError(u'В архиве отсутствует нужная версия программы.')
        # Установка рядом со старой копией. Открытый EXE и настройки пользователя не меняются.
        dest = os.path.join(LOCAL, TAG)
        os.rename(folder, dest)
        return os.path.join(dest, EXE)
    except Exception as e:
        forms.alert(u'Не удалось установить %s: %s\n\nОткрыть страницу загрузки можно по адресу %s'
                    % (TAG, e, REPO_URL), title=__title__)
        return previous
    finally:
        if stage:
            shutil.rmtree(stage, ignore_errors=True)


def main():
    from pyrevit import EXEC_PARAMS
    exe = find_exe()
    if EXEC_PARAMS.config_mode:          # Shift+щелчок — открыть папку программы
        folder = os.path.dirname(exe) if exe else LOCAL
        if not os.path.isdir(folder):
            os.makedirs(folder)
        Process.Start(u'explorer.exe', u'"%s"' % folder)
        return
    if not exe or version(exe) < VERSION:
        exe = download(exe)
    if not exe:
        return
    psi = ProcessStartInfo(exe)
    psi.WorkingDirectory = os.path.dirname(exe)
    psi.UseShellExecute = True
    Process.Start(psi)        # программа однокопийная: повторный запуск покажет уже открытый прибор


main()
