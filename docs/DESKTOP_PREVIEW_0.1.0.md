# INQORIS Portable Desktop Preview (0.1.0rc9 Design Preview, Round 181)

Local, unsigned, and unpublished portable Windows preview built from branch `feature/professional-workspace` so the desktop window reflects the redesigned Cycles 2 to 9 interface.

> **Important**: This build is **local only, unsigned, and unpublished**. Windows SmartScreen may display an "Unknown publisher" prompt. It does **not** replace or overwrite the `v0.1.0rc9` manifest artifact (`dist/INQORIS-0.1.0rc9-x64-portable.zip`, commit `17dcf8aa`). **No installer was rebuilt** because Inno Setup 6 (`ISCC.exe`) is not installed on this machine; `dist/INQORIS-Setup-0.1.0rc9-x64.exe` remains unchanged.

## Artifact Facts

| Field | Value |
| --- | --- |
| Filename | `dist/INQORIS-0.1.0rc9-design-preview-x64-portable.zip` (gitignored) |
| Size | `18055845` bytes |
| SHA-256 | `c35beba8811d95bff93d64b729747b7c3b9570cb305794c5497d4e792a02fb8e` |
| Source branch | `feature/professional-workspace` (Round 181 / Cycle 9) |
| Build tool | PyInstaller `6.22.3` on Python `3.12.10` (Windows 11 x64) |
| Spec file | `packaging/inqoris.spec` (launcher unmodified) |
| Signed | No (`codesign_identity=None`) |
| Published | No (local only) |
| Installer | Not rebuilt (`ISCC.exe` not installed) |

## How It Was Built

```powershell
$env:PYTHONPATH = "src"
python -m PyInstaller packaging/inqoris.spec --noconfirm --clean --distpath build\cycle9_dist --workpath build\cycle9_work
```

`build\cycle9_dist\INQORIS\*` and a plain `README-FIRST.txt` stating that the build is local, unsigned, and unpublished were compressed to `dist\INQORIS-0.1.0rc9-design-preview-x64-portable.zip`.

## Steps to Run Locally

1. Extract `INQORIS-0.1.0rc9-design-preview-x64-portable.zip` to a clean folder (for example `%TEMP%\inqoris-cycle9-preview\app`).
2. Run `INQORIS.exe` inside the extracted folder (or `INQORIS.exe --no-window` to start only the local server).
3. Data and logs are written to `%LOCALAPPDATA%\INQORIS` unless `LOCALAPPDATA` is overridden.
4. Delete the extracted folder (and `%LOCALAPPDATA%\INQORIS` if you want to remove local data) to uninstall.

## Real Pywebview Window Verification

`scripts/round181_desktop_preview.py` extracted the zip to `C:\Users\austi\AppData\Local\Temp\inqoris-cycle9-preview\app`, seeded one local user (`previewuser`), one project (`Checkout Service Audit`), and one queued run via the packaged backend (`INQORIS.exe serve-backend serve ...`), launched the real `INQORIS.exe` pywebview window with isolated `LOCALAPPDATA`, navigated using real `SendInput` keyboard/mouse events (`Ctrl+K` command palette), and captured full DPI-aware `1500x1000` physical window screenshots with `PrintWindow`:

- `docs/evidence/design01/cycle9/desktop/desktop-signin.png` (`1500x1000`, SHA-256 prefix `96236088dad8`): redesigned Sign in card with segmented tabs, factual brand column, `Overview and plans` link, and dark system theme.
- `docs/evidence/design01/cycle9/desktop/desktop-home.png` (`1500x1000`, SHA-256 prefix `386a617a3168`): returning Home dashboard showing `Checkout Service Audit`, queued `Workflow run`, sidebar navigation, and top bar.
- `docs/evidence/design01/cycle9/desktop/desktop-project.png` (`1500x1000`, SHA-256 prefix `465a39929419`): `Checkout Service Audit` workspace with single document tab, project tab strip, `Queued` badge, and readable activity entry with `Technical details`.
- `docs/evidence/design01/cycle9/desktop/desktop-operation.png` (`1500x1000`, SHA-256 prefix `cd7ca7a003ac`): `Code review workflow` operation workspace opened via `Ctrl+K`, with `Checkout Service Audit` preselected, plain cancel note, and real catalogue fields.

Minor visual observation noted honestly: on `desktop-signin.png`, when `theme` is `"system"` and the OS prefers dark mode, the `#theme-toggle` button label reads `"Dark theme"` instead of `"Light theme"` because `theme.js` checks `theme === "dark"` rather than the resolved media query.
