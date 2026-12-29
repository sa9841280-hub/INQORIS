param(
    [string]$AppDir = "C:\Users\austi\OneDrive\Desktop\CHAOESMIND ALL\INQORIS-Portable-0.1.0rc9"
)
$ErrorActionPreference = "Stop"
$demoRoot = Join-Path $env:LOCALAPPDATA "INQORIS-Demo"
New-Item -ItemType Directory -Force -Path $demoRoot | Out-Null
$env:LOCALAPPDATA = $demoRoot
$exe = Join-Path $AppDir "INQORIS.exe"
if (-not (Test-Path $exe)) { throw "INQORIS.exe not found: $exe" }
Start-Process -FilePath $exe -WorkingDirectory $AppDir
Write-Host "Launched INQORIS with demo data under $demoRoot\INQORIS"
