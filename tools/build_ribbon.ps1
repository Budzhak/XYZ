# Run in PowerShell 7 or later on Windows (STA). No Revit session is required.
# pwsh -NoProfile -STA -File tools/build_ribbon.ps1
param(
    [string]$Root = (Split-Path -Parent $PSScriptRoot),
    [string]$Output = (Join-Path $Root 'docs/img')
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
Add-Type -AssemblyName WindowsBase, PresentationCore, PresentationFramework

# XYZ uses simple, one-level layout lists and one-line localized titles.
function Get-Layout([string]$Path) {
    $inLayout = $false
    foreach ($line in [IO.File]::ReadAllLines((Join-Path $Path 'bundle.yaml'))) {
        if ($line -match '^layout:\s*$') { $inLayout = $true; continue }
        if ($inLayout -and $line -match '^\s*-\s+(\w+)\s*$') { $Matches[1]; continue }
        if ($inLayout -and $line.Trim()) { throw "Unsupported layout in $Path" }
    }
}
function Get-LocalizedTitle([string]$Path, [string]$Locale) {
    $text = [IO.File]::ReadAllText((Join-Path $Path 'bundle.yaml'))
    $match = [regex]::Match($text, "(?m)^title:\s*\r?\n((?: +\w+:[^\r\n]*\r?\n?)+)")
    $title = [regex]::Match($match.Groups[1].Value, "(?m)^ +$($Locale): *(.+)$").Groups[1].Value.Trim()
    if (!$title) { throw "Missing $Locale title in $Path" }
    if ($title.StartsWith('"')) { return ($title | ConvertFrom-Json) }
    return $title
}
function New-TextRun([string]$Label, [double]$Size, [string]$Color) {
    $brush = [Windows.Media.BrushConverter]::new().ConvertFromString($Color)
    $typeface = [Windows.Media.Typeface]::new('Segoe UI')
    return [Windows.Media.FormattedText]::new($Label, [Globalization.CultureInfo]::InvariantCulture,
        [Windows.FlowDirection]::LeftToRight, $typeface, $Size, $brush, 1.0)
}
function Draw-PanelRect($G, [string]$Color, [int]$X, [int]$Y, [int]$W, [int]$H) {
    $brush = [Windows.Media.BrushConverter]::new().ConvertFromString($Color)
    $G.DrawRectangle($brush, $null, [Windows.Rect]::new($X, $Y, $W, $H))
}
function Draw-Label($G, $Run, [double]$X, [double]$Y, [double]$Width, [double]$Height) {
    if (($Run.Width -gt $Width) -or ($Run.Height -gt $Height)) { throw "Clipped label $($Run.Text)" }
    $pos = [Windows.Point]::new([Math]::Round($X - $Run.Width/2), [Math]::Round($Y - $Run.Height/2))
    $G.DrawText($Run, $pos)
}
function Draw-CommandIcon($G, [string]$Path, [int]$Center, [int]$Top, [int]$Size) {
    $file = Join-Path $Path 'icon.png'
    $icon = [Windows.Media.Imaging.BitmapImage]::new([uri]$file)
    $scale = $Size / [Math]::Max($icon.PixelWidth, $icon.PixelHeight)
    $w = [Math]::Round($icon.PixelWidth * $scale)
    $h = [Math]::Round($icon.PixelHeight * $scale)
    $G.DrawImage($icon, [Windows.Rect]::new([Math]::Round($Center-$w/2), [Math]::Round($Top+($Size-$h)/2), $w, $h))
}
function Get-Group([string]$Path, [string[]]$Items, [string]$Part = '') {
    [pscustomobject]@{ Path=$Path; Items=$Items; Part=$Part }
}
function Get-Buttons($Group, [string]$Locale, [int]$Size) {
    foreach ($key in $Group.Items) {
        $stack = Join-Path $Group.Path "$key.stack"
        if (Test-Path -LiteralPath $stack) {
            $paths = @(Get-Layout $stack | ForEach-Object {Join-Path $stack "$_.pushbutton"})
            if ($paths.Count -ne 3) { throw "Expected a three-button stack in $stack" }
            [pscustomobject]@{ Paths=$paths; Width=50; Labels=@() }
        } else {
            $path = Join-Path $Group.Path "$key.pushbutton"
            $title = Get-LocalizedTitle $path $Locale
            $labels = @($title.Split([char]10) | ForEach-Object { New-TextRun $_ $Size '#17232B' })
            if ($labels.Count -gt 2) { throw "Too many lines in $title" }
            $width = [Math]::Max(88, [int][Math]::Ceiling(($labels | Measure-Object Width -Maximum).Maximum + 18))
            [pscustomobject]@{ Paths=@($path); Width=$width; Labels=$labels }
        }
    }
}

$tab = Join-Path (Resolve-Path -LiteralPath $Root).Path 'XYZ.tab'
$order = @(Get-Layout $tab)
if (($order -join ',') -cne 'Inspect,Model,Explode,Annotate2,Publish,Exchange,NewYear') {
    throw 'Panel order changed. Review the three-row layout.'
}
$groups = @{}
foreach ($panel in $order) {
    $path = Join-Path $tab "$panel.panel"
    $groups[$panel] = Get-Group $path @(Get-Layout $path)
}
$model = $groups.Model
$rows = @(
    @($groups.Inspect, (Get-Group $model.Path $model.Items[0..7] '  1/2')),
    @((Get-Group $model.Path $model.Items[8..($model.Items.Count-1)] '  2/2'), $groups.Explode, $groups.Annotate2),
    @($groups.Publish, $groups.Exchange, $groups.NewYear)
)
$active = @(foreach ($panel in $order) {
    Get-ChildItem -LiteralPath $groups[$panel].Path -Recurse -Directory -Filter '*.pushbutton' | ForEach-Object FullName
})
[void][IO.Directory]::CreateDirectory($Output)
foreach ($locale in 'ru','en_us') {
    $visual = [Windows.Media.DrawingVisual]::new()
    [Windows.Media.RenderOptions]::SetBitmapScalingMode($visual, [Windows.Media.BitmapScalingMode]::HighQuality)
    [Windows.Media.TextOptions]::SetTextRenderingMode($visual, [Windows.Media.TextRenderingMode]::Grayscale)
    $g = $visual.RenderOpen()
    $seen = [Collections.Generic.List[string]]::new()
    Draw-PanelRect $g '#FFFFFF' 0 0 1800 742
    Draw-PanelRect $g '#1E3028' 0 0 1800 56
    Draw-PanelRect $g '#6ABB87' 0 50 128 6
    Draw-Label $g (New-TextRun 'XYZ' 30 '#FFFFFF') 64 24 126 49
    $top = 56
    foreach ($row in $rows) {
        $size = 24
        do {
            $cols = @()
            $used = 0
            $stretch = 0
            foreach ($group in $row) {
                $buttons = @(Get-Buttons $group $locale $size)
                $cols += [pscustomobject]@{ Panel=$group; Buttons=$buttons }
                $used += ($buttons | Measure-Object Width -Sum).Sum
                $stretch += @($buttons | Where-Object { $_.Labels.Count }).Count
            }
            if ($used -le 1790) { break }
            $size--
            if ($size -lt 21) { throw 'Too many columns in ribbon row.' }
        } while ($true)
        Draw-PanelRect $g '#F6F8F9' 0 $top 1800 178
        Draw-PanelRect $g '#E9EDEF' 0 ($top+178) 1800 44
        $gap = (1800.0-$used)/$stretch
        $x = 0.0
        foreach ($col in $cols) {
            $start = $x
            if ($start -gt 0) { Draw-PanelRect $g '#C5CDD1' ([Math]::Round($start)-1) ($top+8) 2 210 }
            foreach ($item in $col.Buttons) {
                $w = $item.Width
                if ($item.Labels.Count) { $w += $gap }
                $cx = [Math]::Round($x+$w/2)
                if ($item.Labels.Count) {
                    Draw-CommandIcon $g $item.Paths[0] $cx ($top+16) 68
                    $y = $top+111
                    foreach ($line in $item.Labels) {
                        Draw-Label $g $line $cx $y ($w-14) 34
                        $y += 32
                    }
                } else {
                    $y = $top+19
                    foreach ($path in $item.Paths) {
                        Draw-CommandIcon $g $path $cx $y 32
                        $y += 51
                    }
                }
                foreach ($path in $item.Paths) { $seen.Add($path) }
                $x += $w
            }
            $caption = (Get-LocalizedTitle $col.Panel.Path $locale) + $col.Panel.Part
            Draw-Label $g (New-TextRun $caption 22 '#354954') (($start+$x)/2) ($top+200) ($x-$start-12) 40
        }
        if ([Math]::Abs($x-1800) -gt 0.01) { throw 'Row width mismatch.' }
        $top += 232
    }
    $g.Close()
    if ($seen.Count -ne $active.Count -or (Compare-Object $active $seen.ToArray())) { throw 'Banner and installed commands differ.' }
    $bitmap = [Windows.Media.Imaging.RenderTargetBitmap]::new(1800,742,96,96,[Windows.Media.PixelFormats]::Pbgra32)
    $bitmap.Render($visual)
    $png = [Windows.Media.Imaging.PngBitmapEncoder]::new()
    $png.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($bitmap))
    $filename = Join-Path $Output "ribbon-$($seen.Count)-$locale.png"
    $file = [IO.File]::Create($filename)
    try { $png.Save($file) } finally { $file.Dispose() }
    "Verified $($seen.Count) commands in $filename"
}