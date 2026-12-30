# Round 155 install test (corrected)

## Download
- URL: https://github.com/jrsoftware/issrc/releases/download/is-6_7_3/innosetup-6.7.3.exe
- Size: 10592232 bytes
- SHA-256: 9c73c3bae7ed48d44112a0f48e66742c00090bdb5bef71d9d3c056c66e97b732
- Note: direct download from jrsoftware.org timed out; the official GitHub release URL above was used.

## Fresh install
- Command: `INQORIS-Setup-0.1.0rc9-x64.exe /SILENT /SUPPRESSMSGBOXES /NORESTART`
- Result: "Installation process succeeded." Log: `%TEMP%\inqoris_install3.log`.
- Folder that appeared: `%LOCALAPPDATA%\Programs\INQORIS` with `INQORIS.exe` and `_internal`.
- Shortcuts that appeared: Start Menu `INQORIS.lnk`; desktop shortcut only if the desktopicon task is selected.

## First launch
- Launched `INQORIS.exe` (GUI). A window titled `INQORIS` appeared (800x600).

## One real operation
- Started `INQORIS.exe --no-window` on `http://127.0.0.1:64642`.
- Registered user `instuser4`, created project, created execution, ran it.
- Execution id: `e4ae3d94-d8fa-4e52-9b0b-b043815d41b1`
- Status: `succeeded`

## Upgrade over existing install
- Re-ran the same installer silently over the existing folder.
- Result: "Installation process succeeded." Log: `%TEMP%\inqoris_upgrade.log`.
- What stayed: `%LOCALAPPDATA%\INQORIS` with `desktop.db`, `session.secret`, `uploads`, `keys`, `logs`.

## Uninstall
- Ran `unins000.exe /SILENT`.
- Result: "Uninstallation process succeeded." Log: `%TEMP%\inqoris_uninstall.log`.
- Removed: all files under `%LOCALAPPDATA%\Programs\INQORIS`; uninstall entry removed.
- What stayed: `%LOCALAPPDATA%\INQORIS` with `desktop.db`, `session.secret`, `uploads`, `keys`, `logs`.

## Problems hit
- The first screenshot saved was of Freebuff Desktop, not INQORIS. It has been replaced with a capture of the INQORIS window.
- After uninstall an empty `%LOCALAPPDATA%\Programs\INQORIS` directory remained (log: "Failed to delete directory (32)"). It was removed manually with `rmdir`.
- `dist/` is gitignored, so the `.exe` is not in the repo.

## NOT DONE
- Nothing else was verified on this machine beyond the steps above.

## CI full-suite evidence
- Commit: 2c1efd74536295b3e2848f1c0028661b874e64e3
- CI run: 52698208483 (tests job)
- Log line: "Ran 2308 tests in 483.637s" (Python 3.12); "Ran 2308 tests in 474.832s" (Python 3.10)
- Result: passed (0 failures, 0 errors)

## Screenshot capture (Round 158)
- Window title: INQORIS
- Capture method: CopyFromScreen over the INQORIS process window rectangle (800x600)
- File: docs/evidence/round155/installed-app.png

## GUI render check (Round 157)
- The installed window renders real app content (title bar + page).
- Screenshot captured with CopyFromScreen because PrintWindow missed the WebView2 layer.
- Desktop GUI status: PASS.
