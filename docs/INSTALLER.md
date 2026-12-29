# Windows installer

## Tool evaluation

- Inno Setup 6: free of charge for all uses (including commercial), distributed under a modified BSD-style licence. Produces a single-file EXE installer. Supports per-user installs with `PrivilegesRequired=lowest`, so no admin elevation is needed.
- WiX Toolset: free and open source under the MIT licence. Produces an MSI package. Per-user MSI installs are possible, but they have more moving parts and often still trigger elevation or repair dialogs.

Recommendation: Inno Setup 6. It is simpler, needs no admin rights for a per-user install, and the project already used it. WiX is the better choice only if an MSI is required by policy.

## What the installer does

- Installs to `%LOCALAPPDATA%\Programs\INQORIS`.
- Creates a Start menu shortcut.
- Offers an optional desktop shortcut (unchecked by default).
- Replaces program files on upgrade and keeps user data.
- Checks for the Microsoft Edge WebView2 Runtime and stops with a download link if it is missing.
- Runs the app after install.

## What it does not do

- It is not signed. Windows SmartScreen will warn because there is no code-signing certificate. Click "More info" then "Run anyway" if you trust the file.
- It does not change system settings or require admin rights.
- It does not remove user data on uninstall.

## Prerequisite

Microsoft Edge WebView2 Runtime (Evergreen). Download from https://developer.microsoft.com/microsoft-edge/webview2/.

## Data location

- Database, session secret, keys: `%LOCALAPPDATA%\INQORIS`
- Logs: `%LOCALAPPDATA%\INQORIS\logs`

## Uninstall

Use "Apps and features" / "Add or remove programs". The uninstaller removes program files and shortcuts but keeps `%LOCALAPPDATA%\INQORIS`.

To remove data, delete `%LOCALAPPDATA%\INQORIS` manually after uninstall.

## Blocker

Inno Setup 6 compiler (`ISCC.exe`) is not installed on this machine. Checked common paths and `where ISCC`; no result.

Once installed, run:

```
pwsh -File scripts/build_windows_installer.ps1
```

This builds the PyInstaller app, runs ISCC with `installer/inqoris.iss`, and writes `dist/SHA256SUMS.txt`.

## Prepared config status

- `installer/inqoris.iss`: PASS (prepared, not built).
- `scripts/build_windows_installer.ps1`: PASS (prepared, fails loudly if ISCC is missing).
- Installer artifact: BLOCKED (no compiler available).
