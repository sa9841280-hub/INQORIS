"""HTTP server for the federation transport."""

from __future__ import annotations

import json
import os
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict

from .federation_transport import FederationTransport, TransportError
from .federation_transport_protocol import canonical_json

MAX_BODY_BYTES = 1024 * 1024


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw.strip())
    except ValueError:
        return default


def max_body_bytes() -> int:
    return _env_int("CHAOSMIND_FEDERATION_MAX_BODY_BYTES", MAX_BODY_BYTES)


def max_response_bytes() -> int:
    return _env_int("CHAOSMIND_FEDERATION_MAX_RESPONSE_BYTES", MAX_BODY_BYTES)


def max_workers() -> int:
    return _env_int("CHAOSMIND_FEDERATION_MAX_WORKERS", 8)


def socket_timeout() -> float:
    return _env_float("CHAOSMIND_FEDERATION_SOCKET_TIMEOUT", 5.0)


def _drain_request(request) -> None:
    """Best-effort drain of an unread HTTP request (head plus body)."""
    try:
        request.settimeout(socket_timeout())
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = request.recv(65536)
            if not chunk:
                break
            data += chunk
        head, _, rest = data.partition(b"\r\n\r\n")
        length = None
        for line in head.split(b"\r\n"):
            if line[:15].lower() == b"content-length:":
                try:
                    length = int(line.split(b":", 1)[1].strip())
                except (ValueError, IndexError):
                    return
                break
        if length is None or length < 0 or length > max_body_bytes():
            return
        remaining = length - len(rest)
        if remaining < 0:
            return
        while remaining > 0:
            chunk = request.recv(min(65536, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
    except Exception:
        pass


class FederationTransportHTTPHandler(BaseHTTPRequestHandler):
    server_version = "INQORISFederationTransport/1"
    timeout = socket_timeout()

    def log_message(self, format, *args):  # noqa: A002
        return

    def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _record_transport_event(self, transport: FederationTransport, message: Any, outcome: str) -> None:
        service = getattr(transport, "service", None)
        if service is None:
            return
        data = message if isinstance(message, dict) else {}
        try:
            service._record_trust_event(
                None,
                "transport_request",
                None,
                data.get("from_installation") if data else None,
                outcome,
                {
                    "request_id": data.get("request_id") if data else None,
                    "method": data.get("method") if data else None,
                    "target_installation": data.get("target_installation") if data else None,
                    "outcome": outcome,
                },
            )
        except Exception:
            pass

    def do_POST(self):  # noqa: N802
        if self.path != "/federation-transport":
            self._send_json(400, {"error": {"code": "bad_path", "message": "wrong path"}})
            return
        transport: FederationTransport = getattr(self.server, "transport")  # type: ignore[attr-defined]
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"error": {"code": "bad_request", "message": "invalid Content-Length"}})
            return
        if length < 0 or length > max_body_bytes():
            self._send_json(413, {"error": {"code": "payload_too_large", "message": "request body exceeds maximum size"}})
            return
        body = self.rfile.read(length) if length else b""
        try:
            message = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._send_json(400, {"error": {"code": "bad_request", "message": "request body is not JSON"}})
            return
        try:
            response = transport.handle_request(message)
        except TransportError as exc:
            self._record_transport_event(transport, message, "error")
            self._send_json(exc.status, {"error": {"code": exc.status, "message": str(exc)}})
            return
        except Exception:
            self._record_transport_event(transport, message, "error")
            self._send_json(500, {"error": {"code": "internal_error", "message": "unexpected server error"}})
            return
        self._record_transport_event(transport, message, "ok")
        try:
            encoded = canonical_json(response)
        except (TypeError, ValueError):
            encoded = None
        if encoded is not None and len(encoded) > max_response_bytes():
            self._send_json(413, {"error": {"code": "payload_too_large", "message": "response body exceeds maximum size"}})
            return
        self._send_json(200, response)


class _ShutdownSafeMixin:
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
            return
        if not self._chaosmind_serving:
            return
        try:
            super().shutdown()
        except OSError as exc:
            if getattr(exc, "winerror", None) == 10038 or getattr(exc, "errno", None) in (9, 10038) or "not a socket" in str(exc).lower():
                self._chaosmind_closed = True
            else:
                raise
        finally:
            self._chaosmind_serving = False

    def server_close(self):
        if self._chaosmind_closed:
            return
        if self._chaosmind_serving:
            try:
                self.shutdown()
            except Exception:  # noqa: BLE001
                pass
        try:
            super().server_close()
        except OSError as exc:
            if not (getattr(exc, "winerror", None) == 10038 or getattr(exc, "errno", None) in (9, 10038) or "not a socket" in str(exc).lower()):
                self._chaosmind_closed = False
                raise
        self._chaosmind_closed = True


class _BoundedTransportServer(_ShutdownSafeMixin, ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, handler, worker_limit: int):
        super().__init__(address, handler)
        self._slots = threading.BoundedSemaphore(worker_limit)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            self._reject(request, client_address)
            return
        thread = threading.Thread(target=self._process_request, args=(request, client_address, self._slots), daemon=True)
        thread.start()

    def _process_request(self, request, client_address, slots):
        try:
            self.finish_request(request, client_address)
        except Exception:
            self.handle_error(request, client_address)
        finally:
            slots.release()
            self.shutdown_request(request)

    def _reject(self, request, client_address):
        try:
            _drain_request(request)
        except Exception:
            pass
        try:
            body = json.dumps({"error": {"code": "server_busy", "message": "too many concurrent requests"}}).encode("utf-8")
            request.sendall(
                b"HTTP/1.1 503 Service Unavailable\r\n"
                b"Content-Type: application/json\r\n"
                b"Content-Length: " + str(len(body)).encode() + b"\r\n"
                b"Connection: close\r\n\r\n" + body
            )
        except OSError:
            pass
        finally:
            try:
                request.close()
            except OSError:
                pass


def start_transport_server(transport: FederationTransport, host: str = "127.0.0.1", port: int = 0,
                           certfile: str = "", keyfile: str = "",
                           worker_limit: int = None) -> ThreadingHTTPServer:
    if worker_limit is None:
        worker_limit = max_workers()
    server = _BoundedTransportServer((host, port), FederationTransportHTTPHandler, worker_limit)
    server.transport = transport  # type: ignore[attr-defined]
    if certfile and keyfile:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certfile=certfile, keyfile=keyfile)
        server.socket = context.wrap_socket(server.socket, server_side=True)
    return server
