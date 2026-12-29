param(
    [string]$AppDir = "C:\Users\austi\OneDrive\Desktop\CHAOESMIND ALL\INQORIS-Portable-0.1.0rc9"
)
$ErrorActionPreference = "Stop"
$demoRoot = Join-Path $env:LOCALAPPDATA "INQORIS-Demo"
New-Item -ItemType Directory -Force -Path $demoRoot | Out-Null
$sampleProject = Join-Path $demoRoot "sample_project"
New-Item -ItemType Directory -Force -Path $sampleProject | Out-Null
if (-not (Test-Path (Join-Path $sampleProject "main.py"))) {
    Set-Content -Path (Join-Path $sampleProject "main.py") -Value "def add(a, b):`n    return a - b`n`ndef unused():`n    pass`n"
}
$env:LOCALAPPDATA = $demoRoot
$env:CHAOSMIND_ANALYSIS_ROOT = $sampleProject
$exe = Join-Path $AppDir "INQORIS.exe"
if (-not (Test-Path $exe)) { throw "INQORIS.exe not found: $exe" }
Start-Process -FilePath $exe -WorkingDirectory $AppDir
Write-Host "Launched INQORIS with demo data under $demoRoot\INQORIS"
Write-Host "Analysis root: $sampleProject"
