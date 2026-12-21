# -*- coding: utf-8 -*-
<#
    Публикация рабочей копии плагина XYZ в ОБЛАЧНУЮ эталонную копию
    (Yandex.Disk) — чтобы оба ПК получали одну и ту же версию.

    Зачем: облачная копия — ЗАПАСНОЙ путь и место бэкапа локального кода
    инженера (db, 21.12.2026: основной транспорт обновлений — GitHub).
    Плагин при каждом Reload тянет код с GitHub (см. lib\xyz_selfupdate.py);
    (см. lib\xyz_selfupdate.py). Инженеру на Глаголево достаточно нажать
    должен всегда совпадать с репозиторием.

    Что делает:
      1) копирует файлы рабочей папки в облако (без .git, кэша, zb_tmp);
      2) убирает из облака файлы, которых больше нет в рабочей копии
         (старый код в облаке опасен: он уедет на второй ПК);
      3) пишет метку версии в _status\cloud_version.txt — ПОСЛЕДНИМ
         шагом, чтобы плагин не увидел «новую метку» при недосинхронизированных
         файлах.

    Запуск: sync_cloud.bat, или
      powershell -NoProfile -ExecutionPolicy Bypass -File sync_cloud.ps1
#>

param(
    [string]$SrcDir = (Join-Path $env:APPDATA 'pyRevit\Extensions\XYZ.extension'),
    [string]$CloudExt = 'D:\Yandex.Disk\REVIT\Приложения и плагины\pyRevit\Расширения\XYZ.extension',
    [string]$StatusDir = 'D:\Yandex.Disk\REVIT\Приложения и плагины\pyRevit\_status',
    [string]$Version = '',
    [switch]$NoDelete
)

$ErrorActionPreference = 'Continue'

function Say($t) { Write-Host $t -ForegroundColor Green }

Say '=== XYZ: публикация в облачную копию ==='
Say ('ПК: ' + $env:COMPUTERNAME + '   ' + (Get-Date -Format 'dd.MM.yyyy HH:mm:ss'))
Say ('Источник: ' + $SrcDir)
Say ('Облако:   ' + $CloudExt)

if (-not (Test-Path $SrcDir)) { throw ('нет папки расширения: ' + $SrcDir) }
if (-not (Test-Path 'D:\Yandex.Disk')) { throw 'Yandex.Disk не подключён — публиковать некуда' }

# ---------------------------------------------------------------- версия
$sha = $Version
if (-not $sha) {
    $git = Get-Command git -ErrorAction SilentlyContinue
    if (-not $git) {
        $gc = @(Get-ChildItem -Path (Join-Path $env:LOCALAPPDATA 'GitHubDesktop\app-*\resources\app\git\cmd\git.exe') -ErrorAction SilentlyContinue |
                Sort-Object FullName -Descending | ForEach-Object { $_.FullName })
        if ($gc.Count -gt 0) { $git = $gc[0] }
    }
    if ($git -and (Test-Path (Join-Path $SrcDir '.git'))) {
        Push-Location $SrcDir
        try { $sha = ((& $git rev-parse HEAD 2>&1) -join '').Trim() } finally { Pop-Location }
    }
}
if (-not $sha) {
    $vf = Join-Path (Join-Path $env:APPDATA 'pyRevit') 'zb_version.txt'
    if (Test-Path $vf) { $sha = (Get-Content -LiteralPath $vf -Raw).Trim() }
}
if (-not $sha) { $sha = 'без git' }

# ---------------------------------------------------------------- файлы
# (.git, кэш, zb_tmp — служебное: в облачную копию не идёт)
$skipDirs = '(^|\\)(\.git|__pycache__|zb_tmp|zb_backup)(\\|$)'
$src = @{}
foreach ($f in Get-ChildItem -LiteralPath $SrcDir -Recurse -File -Force -ErrorAction SilentlyContinue) {
    $rel = $f.FullName.Substring($SrcDir.Length).TrimStart('\')
    if ($rel -match $skipDirs) { continue }
    if ($rel -like '*.bak*') { continue }
    if ($rel -like '*.pyc') { continue }
    $src[$rel] = $f.FullName
}
Say ('файлов в рабочей копии: ' + $src.Count)

if (-not (Test-Path $CloudExt)) { New-Item -ItemType Directory -Force -Path $CloudExt | Out-Null }

$copied = 0
foreach ($rel in $src.Keys) {
    $to = Join-Path $CloudExt $rel
    $dd = Split-Path $to -Parent
    if (-not (Test-Path $dd)) { New-Item -ItemType Directory -Force -Path $dd | Out-Null }
    try {
        Copy-Item -LiteralPath $src[$rel] -Destination $to -Force
        $copied++
    } catch {
        Say ('не скопирован ' + $rel + ': ' + $_.Exception.Message)
    }
}
Say ('скопировано в облако: ' + $copied)

# ---------------------------------------------------------------- чистка облака
if (-not $NoDelete) {
    $removed = 0
    foreach ($f in Get-ChildItem -LiteralPath $CloudExt -Recurse -File -Force -ErrorAction SilentlyContinue) {
        $rel = $f.FullName.Substring($CloudExt.Length).TrimStart('\')
        if ($rel -match $skipDirs) { continue }
        if ($rel -like '*.bak*') { continue }
        if ($src.ContainsKey($rel)) { continue }
        try { Remove-Item -LiteralPath $f.FullName -Force -ErrorAction Stop; $removed++ }
        catch { }
    }
    Say ('убрано из облака устаревших файлов: ' + $removed)
    # пустые папки (например, остатки .git) — тоже прочь
    foreach ($d in @(Get-ChildItem -LiteralPath $CloudExt -Recurse -Directory -Force -ErrorAction SilentlyContinue | Sort-Object { $_.FullName.Length } -Descending)) {
        $rel = $d.FullName.Substring($CloudExt.Length).TrimStart('\')
        if ($rel -match $skipDirs) { continue }
        if (@(Get-ChildItem -LiteralPath $d.FullName -Force -ErrorAction SilentlyContinue).Count -eq 0) {
            try { Remove-Item -LiteralPath $d.FullName -Force -Recurse -ErrorAction Stop } catch { }
        }
    }
    # служебные папки, которые в облаке быть не должны
    foreach ($name in @('.git', '__pycache__', 'zb_tmp', 'zb_backup')) {
        $p = Join-Path $CloudExt $name
        if (Test-Path $p) {
            try { Remove-Item -LiteralPath $p -Recurse -Force -ErrorAction Stop; Say ('убрана служебная папка из облака: ' + $name) } catch { }
        }
    }
}

# ---------------------------------------------------------------- метка (последним)
if (-not (Test-Path $StatusDir)) { New-Item -ItemType Directory -Force -Path $StatusDir | Out-Null }
$stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
$marker = $sha + ' | ' + $stamp + ' | файлов ' + $src.Count
Set-Content -LiteralPath (Join-Path $StatusDir 'cloud_version.txt') -Value $marker -Encoding UTF8
Say ('метка версии: ' + $marker)

try {
    Add-Content -LiteralPath (Join-Path $StatusDir 'status.log') -Value ("$stamp [$env:COMPUTERNAME] публикация в облако: $marker") -Encoding UTF8
} catch { }

Say ''
Say ('Готово. На втором ПК: pyRevit -> Reload (свежие функции подтянутся сами).')
