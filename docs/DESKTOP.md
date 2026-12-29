# INQORIS Windows desktop launcher (Stage 3)

The desktop launcher wraps the existing local web UI. It does not change the web UI.

## Run in development

```bash
PYTHONPATH=src python -m chaosmind.desktop --no-window
```

The launcher prints a URL and a secret file path, then waits. Open the URL in a browser.

Without `--no-window` it opens a `pywebview` window. `pywebview` and `pyinstaller` are
optional dependencies:

```bash
pip install "inqoris[desktop]"
```

## Data and logs

Data lives in `%LOCALAPPDATA%\INQORIS`:

- database: `desktop.db`
- session secret: `session.secret`
- master key: `keys\secret_master.key` (reuses the existing key location logic)
- logs: `logs\desktop.log`
- single-instance lock: `desktop.lock`

## Single-instance lock

The launcher writes its process id to `desktop.lock`. A second launch reads the
lock; if the process is still alive, it refuses to start and exits with a
non-zero code. A stale lock from a dead process is removed.

## Shutdown

`stop()` sets the stopping flag, terminates the backend child process, waits up to
five seconds for it to exit, and sends `kill()` if it does not. The health wait
and main loop also check the stopping flag, so no launcher thread outlives
`stop()`. The backend process is the only child started by the launcher.

## What is not done yet

- installer
- code signing
- auto-update
- production packaging with PyInstaller
