# -*- coding: utf-8 -*-
# Проверка установщика install_xyz.ps1 в песочнице (workspace).
# Сценарий 1: источник «облако» (запасной путь) — старая папка расширения с
#   локальным кодом инженера (четырёхшаговая легенда) + облачная копия.
# Сценарий 2: источник «auto» (по умолчанию) — код должен прийти с GitHub.
# Скрипт берётся из ЖИВОГО расширения (текущий код, после рефакторинга).
$ErrorActionPreference = 'Continue'
$w = Split-Path $PSCommandPath -Parent
$installer = Join-Path (Split-Path $w -Parent) 'install_xyz.ps1'
$sb = Join-Path ([System.IO.Path]::GetTempPath()) 'xyz_install_test'
if (Test-Path $sb) {
    # git-файлы read-only — сначала снимаем атрибуты, иначе удаление не идёт
    Get-ChildItem -LiteralPath $sb -Recurse -Force -ErrorAction SilentlyContinue |
        ForEach-Object { try { $_.Attributes = 'Normal' } catch { } }
    Remove-Item -LiteralPath $sb -Recurse -Force -ErrorAction SilentlyContinue
}
$cloud = Join-Path $sb 'cloud_ext'
$ext = Join-Path $sb 'inst_ext'
$status = Join-Path $sb 'status'
$diffout = Join-Path $sb 'diffout'
$backup = Join-Path $sb 'backup'
$report = Join-Path $sb 'report.txt'
foreach ($d in @($cloud, $ext, $status, $diffout)) { New-Item -ItemType Directory -Force -Path $d | Out-Null }

function W([string]$path, [string]$text) {
    $dd = Split-Path $path -Parent
    if (-not (Test-Path $dd)) { New-Item -ItemType Directory -Force -Path $dd | Out-Null }
    Set-Content -LiteralPath $path -Value $text -Encoding UTF8
}

# --- облачная копия (свежая версия)
W (Join-Path $cloud 'extension.json') '{"url": "https://github.com/Budzhak/XYZ.git"}'
W (Join-Path $cloud 'startup.py') '# свежий startup'
W (Join-Path $cloud 'lib\xyz_selfupdate.py') '# свежий selfupdate'
W (Join-Path $cloud 'XYZ.tab\bundle.yaml') "layout:`n  - Publish.panel`n"
# --- локальная папка (старая версия + код инженера, которого нет в облаке)
W (Join-Path $ext 'extension.json') '{"url": "https://github.com/Budzhak/XYZ.git"}'
W (Join-Path $ext 'startup.py') '# старый startup'
W (Join-Path $ext 'lib\xyz_selfupdate.py') '# старый selfupdate'
W (Join-Path $ext 'lib\xyz_legend.py') '# четырёхшаговая легенда инженера (только на этом ПК)'
W (Join-Path $ext 'XYZ.tab\Publish.panel\Legenda.pushbutton\script.py') '# окно легенды (локальная версия)'
W (Join-Path $ext 'lib\xyz_panel.py.bak_20261220') '# копия инженера'
W (Join-Path $status 'cloud_version.txt') 'abc1234 | 2026-12-21 02:00:00 | файлов 4'

$ok = $true
function Check([bool]$cond, [string]$msg) {
    if ($cond) { Write-Host ("OK   " + $msg) }
    else { Write-Host ("FAIL " + $msg); $script:ok = $false }
}

Write-Host '=== Сценарий 1: источник «облако» (запасной путь) ===' -ForegroundColor Yellow
& powershell -NoProfile -ExecutionPolicy Bypass -File $installer `
    -ExtDir $ext -Source cloud -CloudExt $cloud -CloudPath $status -DiffOut $diffout `
    -BackupDir $backup -ReportPath $report -PyRevitDir (Join-Path $sb 'pyrevit') -NoCloud
Write-Host ('код возврата: ' + $LASTEXITCODE)

Check (Test-Path (Join-Path $ext 'lib\xyz_selfupdate.py')) 'плагин установлен'
Check ((Get-Content -LiteralPath (Join-Path $ext 'startup.py') -Raw) -match 'свежий') 'установлена свежая версия'
Check (-not (Test-Path (Join-Path $ext 'lib\xyz_legend.py'))) 'локальный код, которого нет в облаке, не попал в установку'
Check ((Test-Path (Join-Path $ext 'lib\xyz_panel.py.bak_20261220')) -eq $false) 'копии инженера не тащит облако (чисто)'
$exported = @(Get-ChildItem -Path $diffout -Recurse -File -ErrorAction SilentlyContinue)
Check ($exported.Count -ge 3) ('локальные отличия выгружены: файлов ' + $exported.Count)
$legendSaved = @($exported | Where-Object { $_.Name -eq 'script.py' -or $_.Name -eq 'xyz_legend.py' })
Check ($legendSaved.Count -ge 2) ('код легенды сохранён (' + $legendSaved.Count + ' файла)')
Check (@(Get-ChildItem $backup -Directory -ErrorAction SilentlyContinue).Count -ge 2) 'старая папка и копия — в бэкапе'
Check (Test-Path $report) 'отчёт записан'

Write-Host ''
Write-Host '=== Сценарий 2: источник «auto» — код с GitHub ===' -ForegroundColor Yellow
$ext2 = Join-Path $sb 'inst_ext2'
$diffout2 = Join-Path $sb 'diffout2'
$backup2 = Join-Path $sb 'backup2'
$report2 = Join-Path $sb 'report2.txt'
New-Item -ItemType Directory -Force -Path $ext2, $diffout2 | Out-Null
W (Join-Path $ext2 'extension.json') '{"url": "https://github.com/Budzhak/XYZ.git"}'
W (Join-Path $ext2 'startup.py') '# старый startup на ПК инженера'
W (Join-Path $ext2 'lib\xyz_selfupdate.py') '# старый selfupdate'
W (Join-Path $ext2 'lib\xyz_legend.py') '# четырёхшаговая легенда инженера'

& powershell -NoProfile -ExecutionPolicy Bypass -File $installer `
    -ExtDir $ext2 -Source auto -CloudExt $cloud -CloudPath $status -DiffOut $diffout2 `
    -BackupDir $backup2 -ReportPath $report2 -PyRevitDir (Join-Path $sb 'pyrevit2') -NoCloud
Write-Host ('код возврата: ' + $LASTEXITCODE)

$rep = if (Test-Path $report2) { Get-Content -LiteralPath $report2 -Raw } else { '' }
Write-Host ('режим установки: ' + ($rep -split "`n" | Where-Object { $_ -match 'режим|источник' } | Select-Object -First 2))
Check ($rep -match 'GitHub') 'установщик сообщил, что источник — GitHub'
Check (Test-Path (Join-Path $ext2 'startup.py')) 'папка расширения на месте'
$newStartup = Get-Content -LiteralPath (Join-Path $ext2 'startup.py') -Raw
Check ($newStartup -match 'xyz_selfupdate|selfupdate') 'установлен настоящий код плагина с GitHub (не заглушка)'
$legend2 = Join-Path $ext2 'lib\xyz_legend.py'
if (Test-Path $legend2) {
    $legendBody = Get-Content -LiteralPath $legend2 -Raw
    Check ($legendBody -notmatch 'четырёхшаговая легенда инженера') 'в установку попал репозиторный legend, а не локальный код инженера'
} else {
    Check $true 'legend в установке отсутствует (локальный код вытеснен)'
}
$exported2 = @(Get-ChildItem -Path $diffout2 -Recurse -File -ErrorAction SilentlyContinue)
Check ($exported2.Count -ge 1) ('локальные отличия выгружены до замены: файлов ' + $exported2.Count)
$legendOut = @($exported2 | Where-Object { (Get-Content -LiteralPath $_.FullName -Raw -ErrorAction SilentlyContinue) -match 'четырёхшаговая легенда инженера' })
Check ($legendOut.Count -ge 1) ('локальный код легенды сохранён в выгрузке (файлов ' + $legendOut.Count + ')')

Write-Host ''
if ($ok) { Write-Host 'ИТОГ: ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ' -ForegroundColor Green }
else { Write-Host 'ИТОГ: ЕСТЬ ОШИБКИ' -ForegroundColor Red }
