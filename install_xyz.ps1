# -*- coding: utf-8 -*-
<#
    Установка / обновление плагина XYZ (pyRevit) — одним двойным щелчком.
    Работает без установленного git: скачивает свежий код с GitHub и кладёт
    в %APPDATA%\pyRevit\Extensions\XYZ.extension.

    Что делает:
      1) если папка XYZ.extension есть и это git-клон — обновляет его
         (fetch + reset на origin/main: забирает новые коммиты и убирает
         возможные локальные правки, из-за которых pull не проходил);
      2) если git-клон не найден или недоступен — скачивает ZIP ветки main
         с GitHub и заменяет папку расширения;
      3) если расширение не установлено — устанавливает его (то же самое, что
         «Обновить расширение», но без pyRevit);
      4) просит нажать Reload в pyRevit — перезапуск Revit не нужен.

    Запуск: install_xyz.bat (или PowerShell: powershell -ExecutionPolicy Bypass -File install_xyz.ps1)
#>

$ErrorActionPreference = 'Stop'

$RepoUrl   = 'https://github.com/Budzhak/XYZ.git'
$ZipUrl    = 'https://github.com/Budzhak/XYZ/archive/refs/heads/main.zip'
$ExtDir    = Join-Path $env:APPDATA 'pyRevit\Extensions\XYZ.extension'
$TmpRoot   = Join-Path $env:TEMP 'xyz_install'
$ZipPath   = Join-Path $TmpRoot 'xyz_main.zip'
$UnpackDir = Join-Path $TmpRoot 'unpacked'

function Say($t) { Write-Host $t -ForegroundColor Cyan }

# ---------------------------------------------------------------- git
function Find-Git {
    $cmd = Get-Command git -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $cands = @(
        "$env:LOCALAPPDATA\Programs\Git\cmd\git.exe",
        "$env:ProgramFiles\Git\cmd\git.exe",
        "${env:ProgramFiles(x86)}\Git\cmd\git.exe",
        "$env:LOCALAPPDATA\GitHubDesktop\app-3.6.11\resources\app\git\cmd\git.exe"
    )
    foreach ($c in $cands) { if ($c -and (Test-Path $c)) { return $c } }
    return $null
}

function Test-RevitRunning {
    return [bool](Get-Process -Name Revit -ErrorAction SilentlyContinue)
}

Say '=== XYZ: установка / обновление ==='

# ---------------------------------------------------------------- 1. git-клон
$git = Find-Git
$updated = $false

if (Test-Path (Join-Path $ExtDir '.git')) {
    if ($git) {
        Say 'Обновляю существующий клон через git...'
        Push-Location $ExtDir
        try {
            & $git fetch origin main 2>&1 | Out-Null
            & $git reset --hard origin/main 2>&1 | Out-Null
            $head = (& $git rev-parse --short HEAD 2>&1) -join ''
            Say "Готово, версия $head"
            $updated = $true
        } finally { Pop-Location }
    }
}

# ---------------------------------------------------------------- 2. запасной путь: ZIP
if (-not $updated) {
    Say 'Скачиваю свежий код с GitHub (zip)...'
    if (Test-Path $TmpRoot) { Remove-Item $TmpRoot -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $TmpRoot | Out-Null
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $ZipUrl -OutFile $ZipPath -UseBasicParsing
    Say 'Распаковываю...'
    Expand-Archive -Path $ZipPath -DestinationPath $UnpackDir -Force
    $src = Get-ChildItem -Path $UnpackDir -Directory | Select-Object -First 1
    if (-not $src) { throw 'не удалось распаковать архив' }

    if (Test-Path $ExtDir) {
        $bak = "$ExtDir.bak_$(Get-Date -Format yyyyMMdd-HHmm)"
        Say "Старая папка -> $bak"
        Rename-Item -Path $ExtDir -NewName (Split-Path $bak -Leaf)
    }
    Say 'Ставлю плагин...'
    $parent = Split-Path $ExtDir -Parent
    if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
    Move-Item -Path $src.FullName -Destination $ExtDir
    Say 'Готово'
}

# ---------------------------------------------------------------- 3. что дальше
Say ''
Say 'Плагин XYZ установлен/обновлён.'
if (Test-RevitRunning) {
    Say 'Revit запущен — в Revit нажмите: pyRevit -> Reload (перезапуск Revit не нужен).'
} else {
    Say 'Запустите Revit — вкладка XYZ появится на ленте.'
}
Say 'Нет вкладки XYZ? Закройте Revit, удалите папку %APPDATA%\pyRevit\Extensions\XYZ.extension'
Say 'и запустите этот файл ещё раз. Логи и диагностика гирлянды:'
Say (Join-Path $env:APPDATA 'pyRevit\zb_newyear_status.txt')

Read-Host 'Нажмите Enter, чтобы закрыть окно'
