"""HTTP server and static web application for the collaborative platform."""

from __future__ import annotations

import json
import logging
import os
import socket
import time
import datetime
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional, Tuple

from .api import PlatformAPI, SECURITY_HEADERS
from .federation_transport import FederationTransport
from .federation_transport_server import start_transport_server
from .service import PlatformService

ACCESS_LOGGER = logging.getLogger("chaosmind.access")

STATIC_DIR = Path(__file__).resolve().parent / "static"
_STATIC_CACHE: dict[str, tuple[int, int, str, bytes]] = {}
_STATIC_CACHE_LOCK = threading.Lock()


def _read_static_cached(file_path: Path) -> tuple[bytes, str]:
    """Read a static asset with mtime/size-validated in-memory caching."""
    key = str(file_path)
    st = file_path.stat()
    mtime_ns = st.st_mtime_ns
    size = st.st_size
    with _STATIC_CACHE_LOCK:
        cached = _STATIC_CACHE.get(key)
        if cached is not None and cached[0] == mtime_ns and cached[1] == size:
            return cached[3], cached[2]
    body = file_path.read_bytes()
    etag = f'W/"{mtime_ns:x}-{size:x}"'
    with _STATIC_CACHE_LOCK:
        _STATIC_CACHE[key] = (mtime_ns, size, etag, body)
    return body, etag
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/pricing": ("pricing.html", "text/html; charset=utf-8"),
    "/pricing.html": ("pricing.html", "text/html; charset=utf-8"),
    "/static/pricing.js": ("pricing.js", "application/javascript; charset=utf-8"),
    "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/static/opsView.js": ("opsView.js", "application/javascript; charset=utf-8"),
    "/static/palette.js": ("palette.js", "application/javascript; charset=utf-8"),
    "/static/stateViews.js": ("stateViews.js", "application/javascript; charset=utf-8"),
    "/static/tabs.js": ("tabs.js", "application/javascript; charset=utf-8"),
    "/static/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/static/tokens.css": ("tokens.css", "text/css; charset=utf-8"),
    "/static/shell.js": ("shell.js", "application/javascript; charset=utf-8"),
    "/static/settingsView.js": ("settingsView.js", "application/javascript; charset=utf-8"),
    "/static/theme.js": ("theme.js", "application/javascript; charset=utf-8"),
    "/status": ("status.html", "text/html; charset=utf-8"),
    "/static/status.js": ("status.js", "application/javascript; charset=utf-8"),
    "/dashboard": ("dashboard.html", "text/html; charset=utf-8"),
    "/dashboard.html": ("dashboard.html", "text/html; charset=utf-8"),
    "/static/dashboard.css": ("dashboard.css", "text/css; charset=utf-8"),
    "/static/dashboard.js": ("dashboard.js", "application/javascript; charset=utf-8"),
    "/settings": ("index.html", "text/html; charset=utf-8"),
    "/settings.html": ("index.html", "text/html; charset=utf-8"),
    "/security": ("index.html", "text/html; charset=utf-8"),
    "/static/settings.css": ("settings.css", "text/css; charset=utf-8"),
    "/static/settings.js": ("settings.js", "application/javascript; charset=utf-8"),
}


def _is_already_closed_socket(exc: BaseException) -> bool:
    """Return True only for the already-closed socket condition."""
    winerror = getattr(exc, "winerror", None)
    if winerror == 10038:
        return True
    errno = getattr(exc, "errno", None)
    if errno in (9, 10038):  # EBADF on POSIX, WSAENOTSOCK on Windows
        return True
    message = str(exc).lower()
    return ("not a socket" in message
            or "bad file descriptor" in message)


class _ShutdownSafeMixin:
    """Make server shutdown and close idempotent and tolerant of a closed socket."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._chaosmind_closed = False
        self._chaosmind_serving = False

    def serve_forever(self, poll_interval=0.5):
        self._chaosmind_serving = True
        try:
            return super().serve_forever(poll_interval)
        finally:
            self._chaosmind_serving = False

    def shutdown(self):
        if self._chaosmind_closed:
            logging.getLogger("chaosmind.server").debug(
                "shutdown ignored: server socket is already closed")
            return
        if not self._chaosmind_serving:
            return
        try:
            super().shutdown()
        except OSError as exc:
            if _is_already_closed_socket(exc):
                logging.getLogger("chaosmind.server").debug(
                    "shutdown ignored: socket already closed (%s)", exc)
                self._chaosmind_closed = True
            else:
                raise
        finally:
            self._chaosmind_serving = False

    def server_close(self):
        if self._chaosmind_closed:
            logging.getLogger("chaosmind.server").debug(
                "server_close ignored: server socket is already closed")
            return
        if self._chaosmind_serving:
            try:
                self.shutdown()
            except Exception:  # noqa: BLE001
                pass
        try:
            super().server_close()
        except OSError as exc:
            if _is_already_closed_socket(exc):
                logging.getLogger("chaosmind.server").debug(
                    "server_close ignored: socket already closed (%s)", exc)
            else:
                self._chaosmind_closed = False
                raise
        self._chaosmind_closed = True


class _ShutdownSafeThreadingHTTPServer(_ShutdownSafeMixin, ThreadingHTTPServer):
    pass


class PlatformRequestHandler(BaseHTTPRequestHandler):
    server_version = "INQORISPlatform/0.1.0rc9"

    def log_message(self, format, *args):  # noqa: A002
        # Keep stdout/stderr quiet during automated tests and server runs.
        return None

    def _drain_rejected_body(self, remaining: int,
                             max_bytes: int = 64 * 1024,
                             timeout: float = 0.5) -> None:
        if remaining <= 0:
            return
        to_drain = min(remaining, max_bytes)
        prev_timeout = None
        try:
            prev_timeout = self.connection.gettimeout()
            self.connection.settimeout(timeout)
        except OSError:
            pass
        try:
            while to_drain > 0:
                chunk = self.rfile.read1(min(to_drain, 8192)) if hasattr(self.rfile, "read1") else self.rfile.read(min(to_drain, 8192))
                if not chunk:
                    break
                to_drain -= len(chunk)
        except OSError:
            pass
        finally:
            try:
                self.connection.settimeout(prev_timeout)
            except OSError:
                pass

    def _send(self, status: int, headers: dict, body: bytes) -> None:
        try:
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            if body:
                self.wfile.write(body)
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return

    def _log_access(self, method: str, raw_path: str, status: int,
                    response_bytes: int, started: float) -> None:
        if not getattr(self.server, "access_log", False):
            return
        try:
            path = urllib.parse.urlsplit(raw_path or "").path
            client_ip = getattr(self, "client_address", (None,))[0]
            duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
            record = {
                "timestamp": time.strftime(
                    "%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "client_ip": client_ip,
                "method": method,
                "path": path,
                "status": int(status),
                "bytes": int(response_bytes),
                "duration_ms": duration_ms,
            }
            ACCESS_LOGGER.info(
                json.dumps(record, separators=(",", ":"), sort_keys=True))
        except Exception:  # noqa: BLE001
            # A logging failure must never break request handling.
            return

    def _handle(self, method: str) -> None:
        started = time.perf_counter()
        api: PlatformAPI = self.server.api  # type: ignore[attr-defined]
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        if method == "GET" and path == "/favicon.ico":
            headers = dict(SECURITY_HEADERS)
            self._send(204, headers, b"")
            self._log_access(method, self.path, 204, 0, started)
            return
        if method == "GET" and path in STATIC_FILES:
            filename, content_type = STATIC_FILES[path]
            file_path = STATIC_DIR / filename
            try:
                body, etag = _read_static_cached(file_path)
            except OSError:
                body = b"Not found"
                headers = dict(SECURITY_HEADERS)
                headers["Content-Type"] = "text/plain; charset=utf-8"
                headers["Content-Length"] = str(len(body))
                self._send(404, headers, body)
                self._log_access(method, self.path, 404, len(body), started)
                return
            headers = dict(SECURITY_HEADERS)
            headers["Content-Type"] = content_type
            headers["ETag"] = etag
            headers["Cache-Control"] = "no-cache"
            if self.headers.get("If-None-Match") == etag:
                self._send(304, headers, b"")
                self._log_access(method, self.path, 304, 0, started)
                return
            headers["Content-Length"] = str(len(body))
            self._send(200, headers, body)
            self._log_access(method, self.path, 200, len(body), started)
            return
        length_header = self.headers.get("Content-Length")
        try:
            length = int(length_header) if length_header else 0
        except ValueError:
            length = 0
        max_request_bytes = 2 * 1024 * 1024
        try:
            max_request_bytes = int(os.environ.get(
                "CHAOSMIND_MAX_REQUEST_BYTES", max_request_bytes))
        except (TypeError, ValueError):
            max_request_bytes = 2 * 1024 * 1024
        if max_request_bytes < 1:
            max_request_bytes = 2 * 1024 * 1024
        if length < 0 or length > max_request_bytes:
            body = b'{"error":{"code":"payload_too_large","message":"request body exceeds maximum size"}}'
            headers = dict(SECURITY_HEADERS)
            headers["Content-Type"] = "application/json; charset=utf-8"
            headers["Content-Length"] = str(len(body))
            headers["Connection"] = "close"
            self.close_connection = True
            self._send(413, headers, body)
            self._drain_rejected_body(length)
            try:
                self.connection.shutdown(socket.SHUT_WR)
            except OSError:
                pass
            self._log_access(method, self.path, 413, len(body), started)
            return
        body = self.rfile.read(length) if length else b""
        request_headers = {key: value for key, value in self.headers.items()}
        status, response_headers, response_body = api.dispatch(
            method, self.path, headers=request_headers, body=body,
            client_ip=getattr(self, "client_address", (None,))[0])
        self._send(status, response_headers, response_body)
        self._log_access(method, self.path, status, len(response_body), started)

    def do_GET(self):  # noqa: N802
        self._handle("GET")

    def do_POST(self):  # noqa: N802
        self._handle("POST")

    def do_PATCH(self):  # noqa: N802
        self._handle("PATCH")

    def do_PUT(self):  # noqa: N802
        self._handle("PUT")

    def do_DELETE(self):  # noqa: N802
        self._handle("DELETE")

    def do_OPTIONS(self):  # noqa: N802
        started = time.perf_counter()
        origin = self.headers.get("Origin")
        try:
            allowed = _allowed_origins()
        except ValueError as exc:
            body = json.dumps({"error": {"code": "invalid_origin",
                                        "message": str(exc)}}).encode()
            headers = dict(SECURITY_HEADERS)
            headers["Content-Type"] = "application/json; charset=utf-8"
            headers["Content-Length"] = str(len(body))
            self._send(500, headers, body)
            self._log_access("OPTIONS", self.path, 500, len(body), started)
            return
        headers = dict(SECURITY_HEADERS)
        if origin and origin in allowed:
            headers["Access-Control-Allow-Origin"] = origin
            headers["Access-Control-Allow-Credentials"] = "true"
        headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
        headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
        headers["Content-Length"] = "0"
        self._send(204, headers, b"")
        self._log_access("OPTIONS", self.path, 204, 0, started)


def _env_flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def _transport_server_settings() -> tuple:
    enabled = _env_flag("CHAOSMIND_FEDERATION_TRANSPORT_ENABLED", False)
    host = os.environ.get("CHAOSMIND_FEDERATION_TRANSPORT_HOST", "127.0.0.1")
    port = _env_int("CHAOSMIND_FEDERATION_TRANSPORT_PORT", 0)
    certfile = os.environ.get("CHAOSMIND_FEDERATION_TLS_CERT", "")
    keyfile = os.environ.get("CHAOSMIND_FEDERATION_TLS_KEY", "")
    allow_loopback = _env_flag("CHAOSMIND_FEDERATION_ALLOW_LOOPBACK", False)
    return enabled, host, port, certfile, keyfile, allow_loopback


def start_app_transport_server(svc: Any) -> Any:
    enabled, host, port, certfile, keyfile, allow_loopback = _transport_server_settings()
    if not enabled:
        return None
    transport = FederationTransport(svc, allow_loopback=allow_loopback)
    return start_transport_server(transport, host=host, port=port,
                                   certfile=certfile, keyfile=keyfile)


def _allowed_origins() -> list:
    raw = os.environ.get("CHAOSMIND_ALLOWED_ORIGINS", "")
    allowed = [item.strip() for item in raw.split(",") if item.strip()]
    for origin in allowed:
        if "*" in origin:
            raise ValueError(
                "CHAOSMIND_ALLOWED_ORIGINS must not contain a wildcard origin: %s"
                % origin)
    return allowed


def create_server(db_path: str = "chaosmind_platform.db",
                  storage_dir: Optional[str] = None,
                  host: str = "127.0.0.1", port: int = 8000,
                  service: Optional[PlatformService] = None,
                  db_backend: Optional[str] = None,
                  database_url: Optional[str] = None,
                  storage_backend: Optional[str] = None,
                  access_log: Optional[bool] = None) -> Tuple[ThreadingHTTPServer, PlatformService]:
    """Create a configured HTTP server bound to host/port (port 0 = ephemeral).

    Access logging on the ``chaosmind.access`` logger is controlled by
    ``access_log`` or ``CHAOSMIND_ACCESS_LOG`` (default ``False`` here so
    tests stay quiet; ``serve()`` defaults it to ``True``).
    """
    _allowed_origins()
    svc = service or PlatformService(db_path=db_path, storage_dir=storage_dir,
                                   db_backend=db_backend,
                                   database_url=database_url,
                                   storage_backend=storage_backend)
    from .rate_limit import SQLiteRateLimiter
    api = PlatformAPI(svc, rate_limiter=SQLiteRateLimiter(svc.db))
    try:
        svc.jobs.start_workers(1)
    except Exception:
        pass
    httpd = _ShutdownSafeThreadingHTTPServer((host, int(port)), PlatformRequestHandler)
    httpd.api = api  # type: ignore[attr-defined]
    httpd.service = svc  # type: ignore[attr-defined]

    # Each server instance owns a fresh desktop session identity space.
    try:
        from .desktop_session import reset_desktop_sessions
        reset_desktop_sessions()
    except Exception:  # noqa: BLE001
        pass

    # Scheduled housekeeping
    interval_raw = os.environ.get("CHAOSMIND_HOUSEKEEPING_INTERVAL_SECONDS", "0").strip()
    try:
        interval = int(interval_raw)
    except (TypeError, ValueError):
        interval = 0
    if interval < 0:
        interval = 0
    stop_event = threading.Event()
    httpd.housekeeping_stop = stop_event  # type: ignore[attr-defined]
    httpd.housekeeping_thread = None  # type: ignore[attr-defined]
    api.housekeeping_state["enabled"] = bool(interval > 0)
    if interval > 0:
        import logging
        from chaosmind.collab import housekeeping as _hk
        logger = logging.getLogger("chaosmind.housekeeping")

        def _loop():
            while not stop_event.wait(interval):
                started = time.time()
                try:
                    result = _hk.run_housekeeping(svc.db.path)
                    api.housekeeping_state["last_run_at"] = (
                        datetime.datetime.now(datetime.timezone.utc).isoformat())
                    api.housekeeping_state["last_deleted_total"] = result["total"]
                    api.housekeeping_state["last_error"] = None
                    print("housekeeping: deleted %d rows" % result["total"], flush=True)
                except Exception as exc:  # noqa: BLE001
                    api.housekeeping_state["last_run_at"] = (
                        datetime.datetime.now(datetime.timezone.utc).isoformat())
                    api.housekeeping_state["last_error"] = str(exc)[:300]
                    print("housekeeping: %s" % type(exc).__name__, flush=True)

        t = threading.Thread(target=_loop, name="chaosmind-housekeeping", daemon=True)
        httpd.housekeeping_thread = t  # type: ignore[attr-defined]
        t.start()
    httpd.access_log = (  # type: ignore[attr-defined]
        _env_flag("CHAOSMIND_ACCESS_LOG", False)
        if access_log is None else bool(access_log)
    )
    transport_server = start_app_transport_server(svc)
    if transport_server is not None:
        httpd.transport_server = transport_server  # type: ignore[attr-defined]
    return httpd, svc


def serve(db_path: str = "chaosmind_platform.db",
          storage_dir: Optional[str] = None,
          host: str = "127.0.0.1", port: int = 8000,
          db_backend: Optional[str] = None,
          database_url: Optional[str] = None,
          storage_backend: Optional[str] = None,
          access_log: Optional[bool] = None) -> None:
    enabled = (
        _env_flag("CHAOSMIND_ACCESS_LOG", True)
        if access_log is None else bool(access_log)
    )
    httpd, svc = create_server(db_path=db_path, storage_dir=storage_dir,
                               host=host, port=port,
                               db_backend=db_backend,
                               database_url=database_url,
                               storage_backend=storage_backend,
                               access_log=enabled)
    desktop_session_file = None
    if os.environ.get("INQORIS_DESKTOP_MODE", "").strip().lower() in ("1", "true", "yes", "on"):
        try:
            from .desktop_session import issue_desktop_session
            import os as _os
            pid_raw = os.environ.get("INQORIS_DESKTOP_LAUNCHER_PID", "").strip()
            try:
                launcher_pid = int(pid_raw) if pid_raw else _os.getppid()
            except ValueError:
                launcher_pid = _os.getppid()
            session = issue_desktop_session(launcher_pid=launcher_pid,
                                          ttl_seconds=300)
            data_dir = None
            try:
                from chaosmind.desktop.app_data import app_data_dir
                data_dir = app_data_dir()
            except Exception:
                data_dir = None
            if data_dir is None:
                data_dir = Path(db_path).resolve().parent
            data_dir.mkdir(parents=True, exist_ok=True)
            desktop_session_file = data_dir / "desktop.session"
            desktop_session_file.write_text(session.token, encoding="utf-8")
            try:
                os.chmod(desktop_session_file, 0o600)
            except OSError:
                pass
            httpd.desktop_session_file = desktop_session_file  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            desktop_session_file = None
    url = "http://%s:%d" % (host, httpd.server_address[1])
    print("INQORIS collaborative platform listening on " + url)
    print("Database:", os.path.abspath(db_path) if db_path != ":memory:" else db_path)
    print("Storage:", getattr(getattr(svc, "storage", None), "root", "custom"))
    print("Press Ctrl+C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        stop_event = getattr(httpd, "housekeeping_stop", None)
        if stop_event is not None:
            stop_event.set()
        thread = getattr(httpd, "housekeeping_thread", None)
        if thread is not None:
            thread.join(timeout=5)
        desktop_session_file = getattr(httpd, "desktop_session_file", None)
        if desktop_session_file is not None:
            try:
                Path(desktop_session_file).unlink(missing_ok=True)
            except OSError:
                pass
        httpd.server_close()
        transport_server = getattr(httpd, "transport_server", None)
        if transport_server is not None:
            transport_server.shutdown()
            transport_server.server_close()
        svc.close()

_SERVER_START_TIME = time.time()
