"""Per-user application data locations for the desktop launcher."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from chaosmind.collab.security import user_key_dir, user_master_key_path


APP_NAME = "INQORIS"


def app_data_dir() -> Path:
    path = Path(user_key_dir()).parent
    path.mkdir(parents=True, exist_ok=True)
    (path / "logs").mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    return app_data_dir() / "desktop.db"


def secret_path() -> Path:
    return app_data_dir() / "session.secret"


def key_path() -> Path:
    return Path(user_master_key_path())


def log_dir() -> Path:
    path = app_data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def lock_path() -> Path:
    return app_data_dir() / "desktop.lock"


def write_secret_file(path: Path, secret: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(secret, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import subprocess
            result = subprocess.run(
                ["tasklist", "/FI", "PID eq %d" % pid, "/NH"],
                capture_output=True, text=True, timeout=5)
            return str(pid) in (result.stdout or "")
        except Exception:
            pass
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    except SystemExit:
        return False
    return True


class DesktopLockError(RuntimeError):
    """Raised when another desktop instance already holds the lock."""


def acquire_lock() -> Path:
    path = lock_path()
    if path.exists():
        try:
            pid = int(path.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            pid = None
        if pid is not None and pid != os.getpid() and is_pid_alive(pid):
            raise DesktopLockError(
                "another INQORIS desktop instance is already running (pid %d)" % pid)
        try:
            path.unlink()
        except OSError:
            pass
    path.write_text(str(os.getpid()), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def release_lock(path: Optional[Path] = None) -> None:
    target = path if path is not None else lock_path()
    try:
        if target.exists():
            try:
                pid = int(target.read_text(encoding="utf-8").strip())
            except (OSError, ValueError):
                pid = None
            if pid is None or pid == os.getpid():
                target.unlink()
    except OSError:
        pass
