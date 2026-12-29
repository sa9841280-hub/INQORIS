param(
  [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$dist = Join-Path $root "dist"
$build = Join-Path $root "build"
$packaging = Join-Path $root "packaging"
$installerDir = Join-Path $root "installer"

Push-Location $root
try {
  $version = & $Python -c "from chaosmind import __version__; print(__version__)" 2>&1
  if ($LASTEXITCODE -ne 0) { throw "Could not read version: $version" }
  $version = $version.Trim()
  $appName = "INQORIS"
  $zipName = "$appName-$version-x64-portable.zip"
  $zipPath = Join-Path $dist $zipName
  $installerName = "INQORIS-Setup-$version-x64.exe"
  $installerPath = Join-Path $dist $installerName

  # Locate Inno Setup compiler.
  $iscc = $null
  foreach ($candidate in @(
      "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
      "C:\Program Files\Inno Setup 6\ISCC.exe")) {
    if (Test-Path $candidate) { $iscc = $candidate; break }
  }
  if (-not $iscc) {
    throw "Inno Setup 6 compiler (ISCC.exe) is not installed. Install Inno Setup 6 from https://jrsoftware.org/isdl.php, then re-run this script. Without it, only the portable zip can be built."
  }

  if (Test-Path $build) { Remove-Item -Recurse -Force $build }
  if (Test-Path (Join-Path $dist $appName)) { Remove-Item -Recurse -Force (Join-Path $dist $appName) }
  New-Item -ItemType Directory -Force -Path $dist | Out-Null

  $env:PYTHONPATH = (Join-Path $root "src") + ";" + $env:PYTHONPATH
  & $Python -m PyInstaller (Join-Path $packaging "inqoris.spec") --noconfirm --clean --distpath $dist --workpath $build
  if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

  $appDir = Join-Path $dist $appName
  if (-not (Test-Path $appDir)) { throw "app folder not found: $appDir" }

  $readme = Join-Path $dist "README-FIRST.txt"
  @"
INQORIS $version (unsigned build)

This is the portable Windows build of INQORIS. It is not signed, so Windows
SmartScreen may show an 'Unknown publisher' warning. Click 'More info' and
then 'Run anyway' if you trust this file.

How to start:
- Open the $appName folder and run $appName.exe.
- Or run $appName.exe --no-window to start the local web server without a window.
- The app opens on http://127.0.0.1 on a free port and prints the URL.

Where data and logs live:
- Database, session secret, keys: %LOCALAPPDATA%\$appName
- Logs: %LOCALAPPDATA%\$appName\logs
- Single-instance lock: %LOCALAPPDATA%\$appName\desktop.lock

Uninstall: delete this folder and, if wanted, %LOCALAPPDATA%\$appName.
"@ | Set-Content -Path $readme -Encoding UTF8

  if (Test-Path $zipPath) { Remove-Item -Force $zipPath }
  Compress-Archive -Path (Join-Path $appDir "*"), $readme -DestinationPath $zipPath -Force

  # Build installer.
  & $iscc "/DAppVersion=$version" "/DAppDir=$appDir" (Join-Path $installerDir "inqoris.iss")
  if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
  if (-not (Test-Path $installerPath)) { throw "installer not produced: $installerPath" }

  # SHA256SUMS.txt for every artifact.
  $sums = Join-Path $dist "SHA256SUMS.txt"
  $lines = @()
  foreach ($file in @($zipPath, $installerPath)) {
    $hash = (Get-FileHash -Algorithm SHA256 $file).Hash.ToLower()
    $lines += "$hash  $(Split-Path -Leaf $file)"
  }
  $lines | Set-Content -Path $sums -Encoding ASCII
  Write-Host "Built $zipPath"
  Write-Host "Built $installerPath"
  Write-Host "Wrote $sums"
}
finally {
  Pop-Location
}
