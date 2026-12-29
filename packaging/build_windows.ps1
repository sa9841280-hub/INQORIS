param(
  [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$dist = Join-Path $root "dist"
$build = Join-Path $root "build"
$version = & $Python -c "from chaosmind import __version__; print(__version__)" 2>&1
$version = $version.Trim()
$appName = "INQORIS"
$zipName = "$appName-$version-x64-portable.zip"
$zipPath = Join-Path $dist $zipName

Push-Location $root
try {
  if (Test-Path $build) { Remove-Item -Recurse -Force $build }
  if (Test-Path (Join-Path $dist $appName)) { Remove-Item -Recurse -Force (Join-Path $dist $appName) }
  New-Item -ItemType Directory -Force -Path $dist | Out-Null

  $env:PYTHONPATH = (Join-Path $root "src") + ";" + $env:PYTHONPATH
  & $Python -m PyInstaller packaging/inqoris.spec --noconfirm --clean --distpath $dist --workpath $build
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

  $zipHash = (Get-FileHash -Algorithm SHA256 $zipPath).Hash.ToLower()
  # Deterministic folder hash: hash each file path and content hash.
  $folderHashInput = Get-ChildItem -Recurse -File $appDir |
    Sort-Object FullName |
    ForEach-Object {
      $rel = $_.FullName.Substring($appDir.Length + 1)
      $fileHash = (Get-FileHash -Algorithm SHA256 $_.FullName).Hash.ToLower()
      "$rel $fileHash"
    }
  $folderHash = [System.BitConverter]::ToString(
    [System.Security.Cryptography.SHA256]::Create().ComputeHash(
      [System.Text.Encoding]::UTF8.GetBytes(($folderHashInput -join "`n")))).Replace("-", "").ToLower()

  $sums = Join-Path $dist "SHA256SUMS.txt"
  "$zipHash  $zipName" | Set-Content -Path $sums -Encoding ASCII
  "$folderHash  $appName/ (folder)" | Add-Content -Path $sums -Encoding ASCII

  # Optional Inno Setup installer.
  $iscc = $null
  foreach ($candidate in @(
      "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
      "C:\Program Files\Inno Setup 6\ISCC.exe")) {
    if (Test-Path $candidate) { $iscc = $candidate; break }
  }
  if ($iscc) {
    & $iscc "/DAppVersion=$version" "/DAppDir=$appDir" (Join-Path $root "packaging\inqoris.iss")
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
  } else {
    Write-Host "Inno Setup not found; portable zip only."
  }
}
finally {
  Pop-Location
}
