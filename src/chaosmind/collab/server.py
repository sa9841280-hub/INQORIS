"""HTTP server and static web application for the collaborative platform."""

from __future__ import annotations

import json
import os
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional, Tuple

from .api import PlatformAPI, SECURITY_HEADERS
from .federation_transport import FederationTransport
from .federation_transport_server import start_transport_server
from .service import PlatformService

STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/static/styles.css": ("styles.css", "text/css; charset=utf-8"),
}


class PlatformRequestHandler(BaseHTTPRequestHandler):
    server_version = "CHAOSMINDPlatform/0.1"

    def log_message(self, format, *args):  # noqa: A002
        # Keep stdout/stderr quiet during automated tests and server runs.
        return None

    def _send(self, status: int, headers: dict, body: bytes) -> None:
        try:
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            if body:
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return

    def _handle(self, method: str) -> None:
        api: PlatformAPI = self.server.api  # type: ignore[attr-defined]
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        if method == "GET" and path in STATIC_FILES:
            filename, content_type = STATIC_FILES[path]
            file_path = STATIC_DIR / filename
            try:
                body = file_path.read_bytes()
            except OSError:
                body = b"Not found"
                headers = dict(SECURITY_HEADERS)
                headers["Content-Type"] = "text/plain; charset=utf-8"
                headers["Content-Length"] = str(len(body))
                self._send(404, headers, body)
                return
            headers = dict(SECURITY_HEADERS)
            headers["Content-Type"] = content_type
            headers["Content-Length"] = str(len(body))
            headers["Cache-Control"] = "no-cache"
            self._send(200, headers, body)
            return
        length_header = self.headers.get("Content-Length")
        try:
            length = int(length_header) if length_header else 0
        except ValueError:
            length = 0
        if length < 0 or length > api.max_body_bytes + 1:
            body = b'{"error":{"code":"payload_too_large","message":"request body exceeds maximum size"}}'
            headers = dict(SECURITY_HEADERS)
            headers["Content-Type"] = "application/json; charset=utf-8"
            headers["Content-Length"] = str(len(body))
            self._send(413, headers, body)
            return
        body = self.rfile.read(length) if length else b""
        request_headers = {key: value for key, value in self.headers.items()}
        status, response_headers, response_body = api.dispatch(
            method, self.path, headers=request_headers, body=body,
            client_ip=getattr(self, "client_address", (None,))[0])
        self._send(status, response_headers, response_body)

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
        origin = self.headers.get("Origin")
        allowed = os.environ.get("CHAOSMIND_ALLOWED_ORIGINS", "").split(",")
        allowed = [a.strip() for a in allowed if a.strip()]
        headers = dict(SECURITY_HEADERS)
        if origin and origin in allowed:
            headers["Access-Control-Allow-Origin"] = origin
            headers["Access-Control-Allow-Credentials"] = "true"
        headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
        headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
        headers["Content-Length"] = "0"
        self._send(204, headers, b"")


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


def create_server(db_path: str = "chaosmind_platform.db",
                  storage_dir: Optional[str] = None,
                  host: str = "127.0.0.1", port: int = 8000,
                  service: Optional[PlatformService] = None,
                  db_backend: Optional[str] = None,
                  database_url: Optional[str] = None,
                  storage_backend: Optional[str] = None) -> Tuple[ThreadingHTTPServer, PlatformService]:
    """Create a configured HTTP server bound to host/port (port 0 = ephemeral)."""
    svc = service or PlatformService(db_path=db_path, storage_dir=storage_dir,
                                   db_backend=db_backend,
                                   database_url=database_url,
                                   storage_backend=storage_backend)
    api = PlatformAPI(svc, rate_limiter=__import__("chaosmind.collab.rate_limit", fromlist=["RateLimiter"]).RateLimiter())
    try:
        svc.jobs.start_workers(1)
    except Exception:
        pass
    httpd = ThreadingHTTPServer((host, int(port)), PlatformRequestHandler)
    httpd.api = api  # type: ignore[attr-defined]
    httpd.service = svc  # type: ignore[attr-defined]
    transport_server = start_app_transport_server(svc)
    if transport_server is not None:
        httpd.transport_server = transport_server  # type: ignore[attr-defined]
    return httpd, svc


def serve(db_path: str = "chaosmind_platform.db",
          storage_dir: Optional[str] = None,
          host: str = "127.0.0.1", port: int = 8000,
          db_backend: Optional[str] = None,
          database_url: Optional[str] = None,
          storage_backend: Optional[str] = None) -> None:
    httpd, svc = create_server(db_path=db_path, storage_dir=storage_dir,
                               host=host, port=port,
                               db_backend=db_backend,
                               database_url=database_url,
                               storage_backend=storage_backend)
    url = "http://%s:%d" % (host, httpd.server_address[1])
    print("CHAOSMIND collaborative platform listening on " + url)
    print("Database:", os.path.abspath(db_path) if db_path != ":memory:" else db_path)
    print("Storage:", getattr(getattr(svc, "storage", None), "root", "custom"))
    print("Press Ctrl+C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        httpd.server_close()
        transport_server = getattr(httpd, "transport_server", None)
        if transport_server is not None:
            transport_server.shutdown()
            transport_server.server_close()
        svc.close()
