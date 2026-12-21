# -*- coding: utf-8 -*-
<#
    Установка / обновление плагина XYZ (pyRevit) — одним запуском.

    Источник кода (выбирается сам):
      1) GITHUB — основной путь (db, 21.12.2026: «договорились, что выгрузка
         идёт через GitHub»): git-клон, а если git не найден — ZIP-архив
         ветки main (https://github.com/Budzhak/XYZ/archive/refs/heads/main.zip);
      2) ОБЛАЧНАЯ КОПИЯ на Yandex.Disk — запасной путь, когда GitHub недоступен:
         D:\Yandex.Disk\REVIT\Приложения и плагины\pyRevit\Расширения\XYZ.extension
         (общая папка на обоих ПК; в ней же — бэкап локального кода инженера).

    Что делает:
      0) ДО любых изменений выгружает локальные отличия в облако
         (папка _status\Локальные_правки\<ПК>_<дата>): код инженера,
         которого нет в релизе (например, четырёхшаговое окно «Легенда
         обозначений» на ПК Глаголево), не теряется при обновлении;
      1) резервная копия текущей папки расширения — в %APPDATA%\pyRevit\zb_backup
         (ВНЕ папки Extensions: иначе pyRevit грузит копию как второе
         расширение и рисует вторую панель «Оформить»);
      2) ставит код (из облака / клоном / архивом) — папка заменяется целиком,
         лишние файлы не остаются;
      3) убирает старые папки панелей (Annotate.panel, Quarantine.panel) —
         из-за них pyRevit собирает вторую панель «Оформить»;
      4) снимает «штампы» троттлинга, чтобы следующий Reload точно обновился;
      5) пишет отчёт: zb_setup_report.txt (и копию — в общую облачную папку).

    Запуск: install_xyz.bat, или
      powershell -NoProfile -ExecutionPolicy Bypass -File install_xyz.ps1
    Скрипт НЕ ждёт нажатия Enter (если не задан ключ -Pause) — его можно
    запускать из агента или из планировщика.

    После установки: в Revit нажать pyRevit -> Reload (перезапуск Revit не нужен).
    Дальше свежие функции подтягиваются сами: плагин при каждом Reload
    сверяется с GitHub (см. lib\xyz_selfupdate.py), облако — запасной путь.
#>

param(
    [string]$ExtDir    = (Join-Path $env:APPDATA 'pyRevit\Extensions\XYZ.extension'),
    [string]$RepoUrl   = 'https://github.com/Budzhak/XYZ.git',
    [string]$ZipUrl    = 'https://github.com/Budzhak/XYZ/archive/refs/heads/main.zip',
    [string]$BackupDir = (Join-Path $env:APPDATA 'pyRevit\zb_backup'),
    [string]$ReportPath = (Join-Path $env:APPDATA 'pyRevit\zb_setup_report.txt'),
    [string]$CloudPath = 'D:\Yandex.Disk\REVIT\Приложения и плагины\pyRevit\_status',
    [string]$CloudExt  = 'D:\Yandex.Disk\REVIT\Приложения и плагины\pyRevit\Расширения\XYZ.extension',
    [string]$Source    = 'auto',
    [string]$DiffOut   = '',
    [string]$PyRevitDir = '',
    [switch]$NoCloud,
    [switch]$Pause
)

# папка pyRevit (где живут штампы троттлинга и отметка версии):
# по умолчанию — родитель папки расширений; в песочнице — своя,
# чтобы прогон не трогал настоящий %APPDATA%
if (-not $PyRevitDir) { $PyRevitDir = Split-Path (Split-Path $ExtDir -Parent) -Parent }

# 'Continue', а не 'Stop': git и Invoke-WebRequest пишут в stderr обычные
# сообщения (Cloning into..., progress), а при 'Stop' PowerShell считает их
# фатальной ошибкой и рвёт скрипт. Ошибки проверяем по кодам возврата.
$ErrorActionPreference = 'Continue'
$script:Report = New-Object System.Collections.Generic.List[string]

function Say($t) {
    Write-Host $t -ForegroundColor Cyan
    $script:Report.Add([string]$t)
}

# ---------------------------------------------------------------- git
function Find-Git {
    $cmd = Get-Command git -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $cands = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Git\cmd\git.exe'),
        (Join-Path $env:ProgramFiles 'Git\cmd\git.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'Git\cmd\git.exe')
    )
    # GitHub Desktop кладёт git внутрь себя: версия папки меняется
    # (app-3.6.11 -> app-3.7.x), поэтому ищем по шаблону
    $cands += @(Get-ChildItem -Path (Join-Path $env:LOCALAPPDATA 'GitHubDesktop\app-*\resources\app\git\cmd\git.exe') -ErrorAction SilentlyContinue |
                Sort-Object FullName -Descending | ForEach-Object { $_.FullName })
    foreach ($c in $cands) { if ($c -and (Test-Path $c)) { return $c } }
    return $null
}

# ---------------------------------------------------------------- список файлов
function Get-RelFiles($dir) {
    # относительные пути файлов папки; без .git, кэша и копий инженера
    if (-not (Test-Path $dir)) { return @() }
    $out = @()
    $skip = '(^|\\)(\.git|__pycache__|zb_tmp|zb_backup)(\\|$)'
    foreach ($f in Get-ChildItem -LiteralPath $dir -Recurse -File -Force -ErrorAction SilentlyContinue) {
        $rel = $f.FullName.Substring($dir.Length).TrimStart('\')
        if ($rel -match $skip) { continue }
        if ($rel -like '*.bak*') { continue }
        $out += $rel
    }
    return $out
}

function Get-Md5($path) {
    try { return (Get-FileHash -LiteralPath $path -Algorithm MD5 -ErrorAction Stop).Hash }
    catch { return '' }
}

# ---------------------------------------------------------------- локальные отличия
function Export-Diff($dir, $refDir, $outRoot) {
    # Файлы, которых нет в эталоне или которые отличаются от него, — в облако.
    # Это страховка от потери кода инженера (легенда, доработки кнопок).
    if (-not (Test-Path $dir)) { return @() }
    $stamp = (Get-Date -Format 'yyyy-MM-dd_HH-mm-ss')
    $pc = $env:COMPUTERNAME
    $out = Join-Path $outRoot ($pc + '_' + $stamp)
    $files = Get-RelFiles $dir
    $diff = @()
    if (Test-Path $refDir) {
        foreach ($rel in $files) {
            $src = Join-Path $refDir $rel
            $dst = Join-Path $dir $rel
            if (-not (Test-Path $src)) { $diff += $rel; continue }
            if ((Get-Item -LiteralPath $dst).Length -ne (Get-Item -LiteralPath $src).Length) { $diff += $rel; continue }
            if ((Get-Md5 $dst) -ne (Get-Md5 $src)) { $diff += $rel }
        }
    } else {
        # эталона нет — сохраняем всё, что есть (разово)
        $diff = $files
    }
    if (-not $diff -or $diff.Count -eq 0) { return @() }
    try {
        New-Item -ItemType Directory -Force -Path $out | Out-Null
        foreach ($rel in $diff) {
            $src = Join-Path $dir $rel
            $dst = Join-Path $out $rel
            $dd = Split-Path $dst -Parent
            if (-not (Test-Path $dd)) { New-Item -ItemType Directory -Force -Path $dd | Out-Null }
            Copy-Item -LiteralPath $src -Destination $dst -Force
        }
        $note = @(
            ('Локальные правки плагина XYZ, снятые с ПК ' + $pc + ' ' + (Get-Date -Format 'dd.MM.yyyy HH:mm')),
            ('Это файлы, которых нет в эталонной версии или которые отличаются от неё.'),
            ('Снято автоматически при установке/обновлении плагина — чтобы код инженера не потерялся.'),
            ('Файлов: ' + $diff.Count),
            '',
            ($diff -join "`r`n")
        ) -join "`r`n"
        Set-Content -LiteralPath (Join-Path $out 'README.txt') -Value $note -Encoding UTF8
        Say ('локальные отличия сохранены в облако: ' + $diff.Count + ' файл(ов) -> ' + $out)
    } catch {
        Say ('локальные отличия сохранить не удалось: ' + $_.Exception.Message)
    }
    return $diff
}

# ---------------------------------------------------------------- layout вкладки
function Get-Layout($dir) {
    $b = Join-Path $dir 'XYZ.tab\bundle.yaml'
    if (-not (Test-Path $b)) { return @() }
    $out = @()
    $inLayout = $false
    foreach ($ln in (Get-Content -LiteralPath $b -Encoding UTF8)) {
        $st = $ln.Trim()
        if (-not $inLayout) {
            if ($st -like 'layout:*') { $inLayout = $true }
            continue
        }
        if (-not $st -or $st.StartsWith('#')) { continue }
        if ($st.StartsWith('- ')) {
            $name = $st.Substring(2).Trim().Trim('"', "'")
            if ($name) { $out += $name }
            continue
        }
        break
    }
    return $out
}

# ---------------------------------------------------------------- старые папки панелей
function Remove-StalePanels($dir, $backup) {
    $tab = Join-Path $dir 'XYZ.tab'
    if (-not (Test-Path $tab)) { return @() }
    $layout = Get-Layout $dir
    if (-not $layout) { return @() }
    $bases = @()
    foreach ($n in $layout) { $bases += ($n -replace '\.panel$', '') }
    $removed = @()
    foreach ($p in (Get-ChildItem -LiteralPath $tab -Directory -Force)) {
        $name = $p.Name
        if (-not $name.EndsWith('.panel')) { continue }
        if ($name.StartsWith('_')) { continue }        # отключённые — не трогаем
        if ($bases -contains ($name -replace '\.panel$', '')) { continue }
        $dst = Join-Path $backup ('XYZ.tab\' + $name)
        try {
            $dd = Split-Path $dst -Parent
            if (-not (Test-Path $dd)) { New-Item -ItemType Directory -Force -Path $dd | Out-Null }
            Move-Item -LiteralPath $p.FullName -Destination $dst -Force
            $removed += $name
        } catch {
            Say ("не смог убрать старую папку панели " + $name + ": " + $_.Exception.Message)
        }
    }
    return $removed
}

# ---------------------------------------------------------------- резервная копия
function Backup-Ext($dir) {
    if (-not (Test-Path $dir)) { return $null }
    $stamp = Get-Date -Format 'yyyy-MM-dd_HH-mm-ss'
    $dst = Join-Path $BackupDir ('XYZ.extension_' + $stamp)
    try {
        if (-not (Test-Path $BackupDir)) { New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null }
        Copy-Item -LiteralPath $dir -Destination $dst -Recurse -Force -ErrorAction SilentlyContinue
        Say ("резервная копия: " + $dst)
        return $dst
    } catch {
        Say ("резервную копию сделать не удалось: " + $_.Exception.Message)
        return $null
    }
}

# ---------------------------------------------------------------- отчёт
function Save-Report {
    $text = ''
    try {
        $text = ($script:Report -join "`r`n") + "`r`n"
        $dd = Split-Path $ReportPath -Parent
        if (-not (Test-Path $dd)) { New-Item -ItemType Directory -Force -Path $dd | Out-Null }
        Set-Content -LiteralPath $ReportPath -Value $text -Encoding UTF8
    } catch { }
    # копия — в общую облачную папку (если диск подключён): состояние ПК видно с другого
    try {
        if (-not $NoCloud -and $CloudPath -and (Test-Path 'D:\Yandex.Disk\REVIT')) {
            $cloud = $CloudPath
            if (-not (Test-Path $cloud)) { New-Item -ItemType Directory -Force -Path $cloud | Out-Null }
            $pc = $env:COMPUTERNAME
            $stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
            Add-Content -LiteralPath (Join-Path $cloud 'setup_report.txt') -Value ("=== " + $stamp + " [" + $pc + "] ===`r`n" + $text) -Encoding UTF8
        }
    } catch { }
}

# ---------------------------------------------------------------- облако (запасной путь)
function Install-Cloud {
    # установка из облачной копии: папка заменяется целиком
    if (Test-Path $ExtDir) {
        $old = Join-Path $BackupDir ('XYZ.extension_old_' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
        if (-not (Test-Path $BackupDir)) { New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null }
        Move-Item -LiteralPath $ExtDir -Destination $old -Force
        Say ('старая папка -> ' + $old)
    }
    $parent = Split-Path $ExtDir -Parent
    if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
    Copy-Item -LiteralPath $CloudExt -Destination $ExtDir -Recurse -Force
    # проверка: папка должна быть живой, иначе — вернуть бэкап
    $alive = $false
    foreach ($need in @('startup.py', 'lib\xyz_selfupdate.py', 'XYZ.tab\bundle.yaml')) {
        if (Test-Path (Join-Path $ExtDir $need)) { $alive = $true }
    }
    if (-not $alive) {
        Say 'копирование из облака не удалось — возвращаю бэкап'
        try {
            $old = Join-Path $BackupDir ('XYZ.extension_broken_' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
            Move-Item -LiteralPath $ExtDir -Destination $old -Force
            if (Test-Path $BackupDir) {
                $back = @(Get-ChildItem -LiteralPath $BackupDir -Directory -Filter 'XYZ.extension_*' | Sort-Object Name -Descending | Select-Object -First 1)
                if ($back.Count -gt 0) { Move-Item -LiteralPath $back[0].FullName -Destination $ExtDir -Force; Say 'старая версия возвращена' }
            }
        } catch { }
        throw 'установка из облачной копии не удалась'
    }
    Say 'плагин установлен из облачной копии'
    $script:mode = 'установка из облачной копии (Yandex.Disk)'
    # метка версии: чтобы первый Reload не перезаписывал всё заново
    $marker = Join-Path $CloudPath 'cloud_version.txt'
    if (Test-Path $marker) {
        $stampFile = Join-Path $PyRevitDir 'zb_cloud_stamp.txt'
        try {
            if (-not (Test-Path $PyRevitDir)) { New-Item -ItemType Directory -Force -Path $PyRevitDir | Out-Null }
            Copy-Item -LiteralPath $marker -Destination $stampFile -Force
            Say ('метка версии облака применена: ' + (Get-Content -LiteralPath $marker -Raw).Trim())
        } catch { }
    }
}

# ---------------------------------------------------------------- основное
Say ('=== XYZ: установка / обновление ===')
Say ('ПК: ' + $env:COMPUTERNAME + '   ' + (Get-Date -Format 'dd.MM.yyyy HH:mm:ss'))
Say ('Папка расширения: ' + $ExtDir)

$git = Find-Git
if ($git) { Say ('git найден: ' + $git) } else { Say 'git не найден' }

# источник кода: основной — GitHub; облако — запасной путь (нет связи)
$useCloud = $false
if ($Source -eq 'cloud') { $useCloud = $true }
elseif ($Source -eq 'github') { $useCloud = $false }
else { $useCloud = $false }   # auto → GitHub
if ($useCloud -and -not (Test-Path $CloudExt)) {
    if ($Source -eq 'cloud') {
        throw ('облачная копия не найдена: ' + $CloudExt + ' — обновление из облака невозможно. Проверь, что Yandex.Disk подключён и папка расширения на месте.')
    }
    $useCloud = $false
    Say 'облачной копии нет — источник GitHub'
}
if ($useCloud) {
    Say ('источник кода: облачная копия ' + $CloudExt)
} else {
    Say ('источник кода: GitHub ' + $RepoUrl)
    if ($Source -eq 'auto' -and (Test-Path $CloudExt)) {
        Say 'облако — запасной путь (если GitHub недоступен)'
    }
}

# в папке расширений не должно быть ВТОРОЙ копии нашего плагина:
# pyRevit покажет две вкладки XYZ и две панели «Оформить»
$extRoot = Split-Path $ExtDir -Parent
if (Test-Path $extRoot) {
    $dupes = @()
    foreach ($d in (Get-ChildItem -LiteralPath $extRoot -Directory -Force -ErrorAction SilentlyContinue)) {
        if ($d.FullName -eq $ExtDir) { continue }
        if (-not $d.Name.EndsWith('.extension')) { continue }
        if (Test-Path (Join-Path $d.FullName 'lib\xyz_selfupdate.py')) { $dupes += $d.Name }
    }
    if ($dupes.Count -gt 0) {
        Say ('ВНИМАНИЕ: в папке расширений есть ещё одна копия XYZ (' + ($dupes -join ', ') + ') — будут две вкладки. Уберите лишнюю папку.')
    }
}

# 0) локальные отличия — в облако (ДО любых изменений)
if (Test-Path $ExtDir) {
    $diffRoot = $DiffOut
    if (-not $diffRoot) { $diffRoot = Join-Path $CloudPath 'Локальные_правки' }
    $refDir = $CloudExt
    if (-not (Test-Path $refDir)) { $refDir = '' }
    Export-Diff $ExtDir $refDir $diffRoot | Out-Null
}

# 1) резервная копия текущего состояния (до любых изменений)
Backup-Ext $ExtDir | Out-Null

$tmp = Join-Path $env:TEMP ('xyz_install_' + (Get-Date -Format 'HHmmss'))
$mode = ''

if ($useCloud) {
    # 2) ставим из облачной копии (запасной путь): папка заменяется целиком
    Install-Cloud
}
elseif ($git -and (Test-Path (Join-Path $ExtDir '.git'))) {
    # 3) обновляем существующий клон
    Say 'Обновляю клон через git...'
    Push-Location $ExtDir
    try {
        & $git fetch origin main 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) { Say 'fetch не прошёл — пробую заново клонировать' }
        else {
            & $git reset --hard origin/main 2>&1 | Out-Null
            if ($LASTEXITCODE -ne 0) { Say 'reset не прошёл' }
            # неотслеживаемый мусор (старые папки панелей, кэш) — убрать
            & $git clean -fd -e '__pycache__' -e 'zb_tmp' -e 'zb_backup' -e '*.bak' -e '*.bak_*' -e '*.local.bak' -- 'XYZ.tab' 'lib' 2>&1 | Out-Null
            $head = (& $git rev-parse --short HEAD 2>&1) -join ''
            Say ('клон обновлён, версия ' + $head.Trim())
            $mode = 'git-обновление'
        }
    } finally { Pop-Location }
}
elseif ($git) {
    # 4) клона нет (папка поставлена архивом или вручную) — делаем клон заново
    Say 'Папка расширения не под git — делаю свежий клон с GitHub...'
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    & $git clone --branch main --quiet $RepoUrl (Join-Path $tmp 'clone') 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path (Join-Path $tmp 'clone\extension.json'))) {
        Say ('клонирование не удалось (код ' + $LASTEXITCODE + ') — пробую архив')
    } else {
        if (Test-Path $ExtDir) {
            $old = Join-Path $BackupDir ('XYZ.extension_old_' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
            if (-not (Test-Path $BackupDir)) { New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null }
            Move-Item -LiteralPath $ExtDir -Destination $old -Force
            Say ('старая папка -> ' + $old)
        }
        $parent = Split-Path $ExtDir -Parent
        if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
        Move-Item -LiteralPath (Join-Path $tmp 'clone') -Destination $ExtDir
        Say 'клон установлен'
        $mode = 'git-клон с нуля'
    }
}

if (-not $mode) {
    # 5) без git (или клон не удался) — архив с GitHub
    Say 'Скачиваю свежий код с GitHub (zip)...'
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $zip = Join-Path $tmp 'xyz_main.zip'
    $zipOk = $false
    try {
        Invoke-WebRequest -Uri $ZipUrl -OutFile $zip -UseBasicParsing -ErrorAction Stop
        $zipOk = $true
    } catch {
        Say ('не скачался архив: ' + $_.Exception.Message)
    }
    if (-not $zipOk) {
        # GitHub недоступен — запасной путь: облачная копия
        if ($Source -ne 'cloud' -and (Test-Path $CloudExt)) {
            Say 'GitHub недоступен — ставлю из облачной копии (запасной путь)'
            Install-Cloud
        } else {
            throw 'нет связи с GitHub — обновить плагин не удалось'
        }
    } else {
        Say 'Распаковываю...'
        $unpack = Join-Path $tmp 'unpacked'
        Expand-Archive -Path $zip -DestinationPath $unpack -Force
        $src = Get-ChildItem -Path $unpack -Directory | Select-Object -First 1
        if (-not $src) { throw 'не удалось распаковать архив' }
        if (Test-Path $ExtDir) {
            $old = Join-Path $BackupDir ('XYZ.extension_old_' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
            if (-not (Test-Path $BackupDir)) { New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null }
            Move-Item -LiteralPath $ExtDir -Destination $old -Force
            Say ('старая папка -> ' + $old)
        }
        $parent = Split-Path $ExtDir -Parent
        if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
        Move-Item -LiteralPath $src.FullName -Destination $ExtDir
        Say 'плагин установлен из архива'
        $mode = 'установка из архива (git не найден)'
    }
}

# 6) старые папки панелей — убрать (иначе вторая панель «Оформить»)
$removed = Remove-StalePanels $ExtDir $BackupDir
if ($removed.Count -gt 0) { Say ('убраны старые папки панелей: ' + ($removed -join ', ')) }

# 7) снять штампы троттлинга — иначе следующий Reload будет пропущен
foreach ($f in @('zb_update_stamp.txt', 'zb_update_stamp_ok.txt')) {
    $p = Join-Path $PyRevitDir $f
    if (Test-Path $p) { Remove-Item -LiteralPath $p -Force -ErrorAction SilentlyContinue; Say ('снят троттлинг: ' + $f) }
}

# 8) проверка
Say '--- проверка ---'
$layout = Get-Layout $ExtDir
Say ('панели вкладки: ' + ($layout -join ', '))
$panelDirs = @()
if (Test-Path (Join-Path $ExtDir 'XYZ.tab')) {
    $panelDirs = @(Get-ChildItem -LiteralPath (Join-Path $ExtDir 'XYZ.tab') -Directory -Force | Where-Object { $_.Name.EndsWith('.panel') } | ForEach-Object { $_.Name })
}
Say ('папки панелей на диске: ' + ($panelDirs -join ', '))
foreach ($need in @('startup.py', 'lib\xyz_selfupdate.py', 'lib\xyz_panel.py', 'XYZ.tab\bundle.yaml')) {
    $p = Join-Path $ExtDir $need
    if (Test-Path $p) { Say ('есть: ' + $need) } else { Say ('НЕТ: ' + $need) }
}
if ($git -and (Test-Path (Join-Path $ExtDir '.git'))) {
    Push-Location $ExtDir
    try {
        $head = (& $git rev-parse --short HEAD 2>&1) -join ''
        Say ('версия кода: ' + $head.Trim())
    } finally { Pop-Location }
}
$markerFile = Join-Path $CloudPath 'cloud_version.txt'
if (Test-Path $markerFile) {
    Say ('метка облачной копии: ' + (Get-Content -LiteralPath $markerFile -Raw).Trim())
}

if (Test-Path $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }

Say ''
Say ('Готово (' + $mode + '). В Revit: pyRevit -> Reload (перезапуск Revit не нужен).')
Say ('Дальше свежие функции приходят сами при каждом Reload.')
Say ('Отчёт: ' + $ReportPath)

Save-Report

if ($Pause) { Read-Host 'Нажмите Enter, чтобы закрыть окно' }
