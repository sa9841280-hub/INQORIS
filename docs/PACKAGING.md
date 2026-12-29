# INQORIS Windows packaging

## What the build makes

- `dist/INQORIS/` - a one-folder PyInstaller build of the INQORIS desktop app.
- `dist/INQORIS-<version>-x64-portable.zip` - the portable app plus `README-FIRST.txt`.
- `dist/SHA256SUMS.txt` - SHA-256 hashes for the zip and the app folder.
- `dist/INQORIS-Setup-<version>-x64.exe` - optional Inno Setup installer, built only when `ISCC.exe` is installed.

The app is a console-mode executable named `INQORIS.exe`. It starts the local
collaboration server and, by default, opens the desktop window. Use
`INQORIS.exe --no-window` to run only the local web server.

## How to build

Install the build tools for this build only:

```powershell
pip install pywebview pyinstaller
```

Then run:

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
```

The script reads the version from `chaosmind.__version__`, builds the spec,
writes `README-FIRST.txt`, creates the zip and checksums, and builds an
installer only if `ISCC.exe` is present.

## Artifacts

- `dist/INQORIS/`
- `dist/INQORIS-<version>-x64-portable.zip`
- `dist/SHA256SUMS.txt`
- `dist/INQORIS-Setup-<version>-x64.exe` (optional)

## Clean-machine steps

1. Download the portable zip.
2. Extract it to a fresh folder.
3. Run `INQORIS.exe` (or `INQORIS.exe --no-window`).
4. Wait for the printed URL, then open it in a browser.
5. Stop the app with Ctrl+C or close the window.

Data is created under `%LOCALAPPDATA%\INQORIS`. A second launch while the first
instance is running is refused.

## Known limits

- The build is unsigned. There is no code signing certificate.
- There is no auto-update.
- WebView2 is required for the desktop window. Windows 10 and Windows 11
  already include it.
- Only the portable zip is produced unless Inno Setup (`ISCC.exe`) is
  installed; the installer is not shipped by default.
- Single-instance only: a second launch is refused while one instance runs.

## Unsigned warning

Windows SmartScreen may show an 'Unknown publisher' warning. Click 'More info'
and then 'Run anyway' if you trust this file.
