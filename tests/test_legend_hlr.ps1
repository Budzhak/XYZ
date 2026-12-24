# Standalone geometry checks. No Revit session required.
$ErrorActionPreference = 'Stop'
if (-not ('LegendProjection' -as [type])) {
    Add-Type -Path (Join-Path $PSScriptRoot '../lib/xyz_legend_hlr.cs')
}
function Assert-LegendSegments($actual, $expected) {
    if ($actual.Length -ne $expected.Length) { throw "Unexpected segments: $actual" }
    for ($i=0; $i -lt $expected.Length; $i++) {
        if ([Math]::Abs($actual[$i]-$expected[$i]) -gt 0.000001) {
            throw "Unexpected projection: $actual"
        }
    }
}
$scene = [LegendProjection]::new()
$scene.Edge(-1,0,0, 3,0,0)
$scene.Edge(0,0,1, 2,0,1)
$scene.Face(0,-1,1, 2,1,1, 0,1,1)
$scene.Face(0,-1,1, 2,-1,1, 2,1,1)
Assert-LegendSegments ($scene.Visible(-8)) @(-1,0,0,0, 2,0,3,0, 0,0,2,0)
$scene = [LegendProjection]::new()
$scene.Edge(0,0,-1, 1,0,1)
$scene.Face(-2,-2,0, 3,-2,0, 0,3,0)
Assert-LegendSegments ($scene.Visible(-8)) @(0.5,0,1,0)
$scene = [LegendProjection]::new()
$scene.Edge(0,0,0, 1,1,1)
$scene.Face(-5,-1,-5, 5,-1,-5, 0,-1,5)
Assert-LegendSegments ($scene.Visible(-7)) @()
Assert-LegendSegments ($scene.Visible(-6)) @(0,0,-1,1)
$scene = [LegendProjection]::new()
$scene.Edge(0,0,0, 1,1,1)
$scene.Face(-1,-5,-5, -1,5,-5, -1,0,5)
Assert-LegendSegments ($scene.Visible(-10)) @()
Assert-LegendSegments ($scene.Visible(-9)) @(0,0,1,1)
$scene = [LegendProjection]::new()
$scene.Edge(0,0,0, 1,0,0)
$scene.Face(-5,-5,1, 5,-5,1, 0,5,1)
Assert-LegendSegments ($scene.Visible(-3)) @()
# The shared edge of two facets on a curved face appears only at the silhouette.
$scene = [LegendProjection]::new()
$scene.CurvedFace(0,0,1, 1,0,1, 0,1,0)
$scene.CurvedFace(1,0,1, 0,0,1, 0,1,2)
Assert-LegendSegments ($scene.Visible(-8)) @(0,0,1,0)
Assert-LegendSegments ($scene.Visible(-7)) @()
Assert-LegendSegments ($scene.Visible(-8)) @(0,0,1,0)
Write-Output 'Legend hidden lines OK'
