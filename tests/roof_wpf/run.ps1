# Clean WPF test run. Uses the same IronPython runtime and stdlib as pyRevit.
[CmdletBinding()]
param(
    [string]$EngineDir = (Join-Path $env:APPDATA 'pyRevit-Master\bin\netcore\engines\IPY2712PR'),
    [string]$TempDir = [IO.Path]::GetTempPath()
)
$ErrorActionPreference = 'Stop'
if ([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') {
    throw 'Start PowerShell 7 with -STA for WPF.'
}
$lib = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..\lib')).ProviderPath
foreach ($dll in 'Microsoft.Scripting','Microsoft.Dynamic','IronPython','IronPython.Modules') {
    [void][Reflection.Assembly]::LoadFrom((Join-Path $EngineDir ("pyRevitLabs." + $dll + ".dll")))
}
Add-Type -AssemblyName PresentationFramework,PresentationCore,WindowsBase
$loader = [Reflection.Assembly]::LoadFrom((Join-Path $EngineDir 'pyRevitLoader.dll'))
$resource = $loader.GetManifestResourceNames() | Where-Object { $_ -like '*.python_*_lib.zip' } | Select-Object -First 1
if (-not $resource) { throw 'The pyRevit loader is missing its embedded standard library.' }
$zip = Join-Path $TempDir ('xyz_roof_test_' + [guid]::NewGuid().ToString('N') + '.zip')
$previous = $env:APPDATA
$engine = $null
$stream = $loader.GetManifestResourceStream($resource)
try {
    $file = [IO.File]::Open($zip, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
    try { $stream.CopyTo($file) } finally { $file.Dispose() }
    # Exclude any additional local assets from these tests.
    $env:APPDATA = $zip + '.isolated'
    $engine = [IronPython.Hosting.Python]::CreateEngine()
    foreach ($type in [Uri],[System.Windows.Window],[System.Windows.Media.Color],[System.Windows.Size]) {
        $engine.Runtime.LoadAssembly($type.Assembly)
    }
    $paths = $engine.GetSearchPaths()
    $paths.Clear()
    $paths.Add($lib)
    $paths.Add($zip)
    $engine.SetSearchPaths($paths)
    foreach ($test in 'check_lines.py','check_roof_editor.py','check_beam.py','check_span.py') {
        $engine.ExecuteFile((Join-Path $PSScriptRoot $test)) | Out-Null
    }
} finally {
    $env:APPDATA = $previous
    $stream.Dispose()
    if ($engine) { $engine.Runtime.Shutdown() }
    if ($file) { Remove-Item -LiteralPath $zip }
}
