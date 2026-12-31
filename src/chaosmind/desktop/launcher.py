"""Desktop launcher for the INQORIS local web UI."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import List, Optional

from .app_data import (
    acquire_lock,
    app_data_dir,
    database_path,
    lock_path,
    log_dir,
    release_lock,
    secret_path,
    write_secret_file,
)


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _port_available(port: int) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", int(port)))
            return True
    except OSError:
        return False


class Launcher:
    def __init__(self, no_window: bool = False,
                 backend_argv: Optional[List[str]] = None,
                 health_timeout: float = 30.0):
        self.no_window = bool(no_window)
        self.backend_argv = backend_argv
        self.health_timeout = health_timeout
        self.port: Optional[int] = None
        self.secret: Optional[str] = None
        self.secret_file: Optional[Path] = None
        self.desktop_token: Optional[str] = None
        self._token_watcher = None
        self.db_path: Optional[Path] = None
        self.lock_file: Optional[Path] = None
        self.log_file: Optional[Path] = None
        self.process: Optional[subprocess.Popen] = None
        self._stopping = False

    def _choose_port(self) -> int:
        port_file = app_data_dir() / "desktop.port"
        port = None
        try:
            raw = port_file.read_text(encoding="utf-8").strip()
            if raw:
                candidate = int(raw)
                if 1024 <= candidate <= 65535 and _port_available(candidate):
                    port = candidate
        except (OSError, ValueError):
            port = None
        if port is None:
            port = find_free_port()
        try:
            port_file.write_text(str(port), encoding="utf-8")
        except OSError:
            pass
        return port

    def _backend_command(self) -> List[str]:
        if self.backend_argv is not None:
            return list(self.backend_argv)
        if getattr(sys, "frozen", False):
            return [sys.executable, "serve-backend", "serve",
                    "--db", str(self.db_path), "--host", "127.0.0.1",
                    "--port", str(self.port)]
        return [sys.executable, "-m", "chaosmind.cli", "serve",
                "--db", str(self.db_path), "--host", "127.0.0.1",
                "--port", str(self.port)]

    def _env(self) -> dict:
        env = os.environ.copy()
        if self.secret_file is not None:
            env["INQORIS_SECRET_FILE"] = str(self.secret_file)
        env["INQORIS_DESKTOP_MODE"] = "1"
        env["INQORIS_DESKTOP_LAUNCHER_PID"] = str(os.getpid())
        src_root = str(Path(__file__).resolve().parents[2])
        existing = env.get("PYTHONPATH", "")
        if src_root not in existing.split(os.pathsep):
            env["PYTHONPATH"] = src_root + (os.pathsep + existing if existing else "")
        return env

    def _spawn_backend(self):
        self.log_file = log_dir() / "desktop.log"
        handle = open(self.log_file, "a", encoding="utf-8")
        try:
            self.process = subprocess.Popen(
                self._backend_command(),
                stdout=handle,
                stderr=subprocess.STDOUT,
                env=self._env(),
                cwd=str(app_data_dir()),
            )
        finally:
            handle.close()
        return self.process

    def _health_url(self) -> str:
        return "http://127.0.0.1:%d/api/health" % self.port

    def _check_health_once(self) -> bool:
        try:
            with urllib.request.urlopen(self._health_url(), timeout=2) as response:
                return 200 <= response.status < 300
        except Exception:
            return False

    def _wait_for_health(self) -> bool:
        deadline = time.time() + self.health_timeout
        while time.time() < deadline and not self._stopping:
            if self.process is None:
                return False
            if self.process.poll() is not None:
                return False
            if self._check_health_once():
                return True
            time.sleep(0.25)
        return False

    def _stop_backend(self) -> None:
        proc = self.process
        if proc is None:
            return
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                    proc.wait(timeout=5)
                except Exception:
                    pass
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        self.process = None

    def _read_log_tail(self) -> str:
        if self.log_file is None or not self.log_file.exists():
            return ""
        try:
            text = self.log_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        return text[-2000:]

    def stop(self) -> None:
        self._stopping = True
        self._stop_backend()
        if self.lock_file is not None:
            release_lock(self.lock_file)
            self.lock_file = None

    def _read_desktop_token(self) -> Optional[str]:
        path = app_data_dir() / "desktop.session"
        deadline = time.time() + 5.0
        while time.time() < deadline and not self._stopping:
            try:
                if path.is_file():
                    value = path.read_text(encoding="utf-8").strip()
                    if value:
                        return value
            except OSError:
                pass
            time.sleep(0.1)
        return None

    def _inject_desktop_token(self) -> None:
        token = self.desktop_token
        if not token:
            return
        windows = getattr(__import__("webview"), "windows", [])
        target = windows[0] if windows else None
        if target is None:
            return
        try:
            target.evaluate_js(
                "window.__inqorisDesktopSession = " + json.dumps(token) + ";")
        except Exception:  # noqa: BLE001
            pass

    def _watch_desktop_token(self, window) -> None:
        last = self.desktop_token
        while not self._stopping:
            time.sleep(2.0)
            token = None
            path = app_data_dir() / "desktop.session"
            try:
                if path.is_file():
                    token = path.read_text(encoding="utf-8").strip() or None
            except OSError:
                token = None
            if token and token != last:
                last = token
                self.desktop_token = token
                try:
                    window.evaluate_js(
                        "window.__inqorisDesktopSession = " + json.dumps(token) + ";")
                except Exception:  # noqa: BLE001
                    pass

    def run(self) -> int:
        try:
            self.lock_file = acquire_lock()
        except Exception as exc:  # noqa: BLE001
            print("INQORIS desktop: %s" % exc, file=sys.stderr, flush=True)
            return 1

        exit_code = 1
        try:
            app_data_dir()
            self.port = self._choose_port()
            self.secret = secrets.token_urlsafe(32)
            self.secret_file = write_secret_file(secret_path(), self.secret)
            self.db_path = database_path()

            self._spawn_backend()
            healthy = self._wait_for_health()
            self.desktop_token = self._read_desktop_token()
            if not healthy and not self._stopping:
                print("INQORIS desktop: backend failed to start",
                      file=sys.stderr, flush=True)
                if self.log_file is not None:
                    try:
                        with open(self.log_file, "a", encoding="utf-8") as handle:
                            handle.write("backend failed to start\n")
                    except OSError:
                        pass
                tail = self._read_log_tail()
                if tail:
                    print(tail, file=sys.stderr, flush=True)
                self._stop_backend()
                return 1

            url = "http://127.0.0.1:%d" % self.port
            if self.no_window:
                print("URL: %s" % url, flush=True)
                print("Secret file: %s" % self.secret_file, flush=True)
                print("Press Ctrl+C to stop.", flush=True)
                try:
                    while not self._stopping:
                        if self.process is None or self.process.poll() is not None:
                            break
                        time.sleep(0.25)
                except KeyboardInterrupt:
                    self._stopping = True
                exit_code = 0
            else:
                try:
                    import webview
                except ImportError as exc:
                    print("INQORIS desktop: pywebview is required: %s" % exc,
                          file=sys.stderr, flush=True)
                    self._stop_backend()
                    return 1
                print("URL: %s" % url, flush=True)
                storage = app_data_dir() / "webview"
                try:
                    storage.mkdir(parents=True, exist_ok=True)
                except OSError:
                    pass
                from .dialog_bridge import DesktopDialogBridge
                window_holder = {"window": None}
                bridge = DesktopDialogBridge(lambda: window_holder["window"], webview_module=webview)
                window = webview.create_window(
                    "INQORIS", url,
                    width=1200, height=800,
                    min_size=(800, 600),
                    js_api=bridge)
                window_holder["window"] = window
                def _inject():
                    self._inject_desktop_token()
                    self._token_watcher = __import__("threading").Thread(
                        target=self._watch_desktop_token, args=(window,),
                        daemon=True)
                    self._token_watcher.start()
                webview.start(func=_inject, private_mode=False,
                              storage_path=str(storage))
                exit_code = 0
        except KeyboardInterrupt:
            exit_code = 0
        except Exception as exc:  # noqa: BLE001
            print("INQORIS desktop: %s" % type(exc).__name__,
                  file=sys.stderr, flush=True)
            print(str(exc), file=sys.stderr, flush=True)
            exit_code = 1
        finally:
            self._stopping = True
            self._stop_backend()
            session_file = app_data_dir() / "desktop.session"
            try:
                session_file.unlink(missing_ok=True)
            except OSError:
                pass
            if self.secret_file is not None:
                try:
                    self.secret_file.unlink(missing_ok=True)
                except OSError:
                    pass
                self.secret_file = None
            if self.lock_file is not None:
                release_lock(self.lock_file)
                self.lock_file = None
        return exit_code


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="chaosmind.desktop")
    parser.add_argument("--no-window", action="store_true",
                        help="start the backend without opening a window")
    parser.add_argument("--health-timeout", type=float, default=30.0)
    args = parser.parse_args(argv)
    launcher = Launcher(no_window=args.no_window,
                        health_timeout=args.health_timeout)
    return launcher.run()


if __name__ == "__main__":
    raise SystemExit(main())
