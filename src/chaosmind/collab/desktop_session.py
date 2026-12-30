"""Server-verified desktop session identity for the local quota exemption.

The desktop launcher is trusted only through a short-lived session record that
lives in the server process.  A loopback address by itself is never enough.
"""

from __future__ import annotations

import os
import secrets
import threading
import time
import uuid
from typing import Any, Dict, Optional

DESKTOP_SESSION_TTL_SECONDS = 300
DESKTOP_SESSION_ABSOLUTE_CAP_SECONDS = 8 * 60 * 60


def _is_pid_alive(pid: Optional[int]) -> bool:
    if pid is None:
        return True
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import subprocess

            result = subprocess.run(
                ["tasklist", "/FI", "PID eq %d" % pid, "/NH"],
                capture_output=True, text=True, timeout=5,
            )
            return str(pid) in (result.stdout or "")
        except Exception:  # noqa: BLE001
            pass
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    except SystemExit:
        return False
    return True


class DesktopSession:
    def __init__(self, *, session_id: str, token: str, issued_at: float,
                 expires_at: float, server_instance_id: str,
                 launcher_pid: Optional[int] = None) -> None:
        self.session_id = session_id
        self.token = token
        self.issued_at = issued_at
        self.expires_at = expires_at
        self.absolute_expires_at = issued_at + DESKTOP_SESSION_ABSOLUTE_CAP_SECONDS
        self.server_instance_id = server_instance_id
        self.launcher_pid = launcher_pid

    def is_valid(self, presented: Any = None, *, now: Optional[float] = None,
                 server_instance_id: Optional[str] = None) -> bool:
        if presented is not None and presented not in (self.token, self.session_id):
            return False
        if now is None:
            now = time.time()
        if now >= self.absolute_expires_at:
            return False
        if now >= self.expires_at:
            return False
        if server_instance_id is not None and server_instance_id != self.server_instance_id:
            return False
        if self.launcher_pid is not None and not _is_pid_alive(self.launcher_pid):
            return False
        return True


_SERVER_INSTANCE_ID = str(uuid.uuid4())
_SESSIONS: Dict[str, DesktopSession] = {}
_SESSIONS_BY_ID: Dict[str, DesktopSession] = {}
_LOCK = threading.RLock()


def server_instance_id() -> str:
    return _SERVER_INSTANCE_ID


def reset_desktop_sessions() -> str:
    """Clear all sessions and create a new server instance id."""
    global _SERVER_INSTANCE_ID
    with _LOCK:
        _SERVER_INSTANCE_ID = str(uuid.uuid4())
        _SESSIONS.clear()
        _SESSIONS_BY_ID.clear()
    return _SERVER_INSTANCE_ID


def issue_desktop_session(*, launcher_pid: Optional[int] = None,
                          ttl_seconds: int = DESKTOP_SESSION_TTL_SECONDS,
                          server_instance: Optional[str] = None) -> DesktopSession:
    instance = server_instance if server_instance is not None else _SERVER_INSTANCE_ID
    now = time.time()
    session_id = secrets.token_urlsafe(16)
    token = secrets.token_urlsafe(32)
    session = DesktopSession(
        session_id=session_id,
        token=token,
        issued_at=now,
        expires_at=now + int(ttl_seconds),
        server_instance_id=instance,
        launcher_pid=launcher_pid,
    )
    with _LOCK:
        _SESSIONS[token] = session
        _SESSIONS_BY_ID[session_id] = session
    return session


def _lookup(candidate: Any) -> Optional[DesktopSession]:
    if not isinstance(candidate, str) or not candidate:
        return None
    with _LOCK:
        session = _SESSIONS.get(candidate)
        if session is None:
            session = _SESSIONS_BY_ID.get(candidate)
    return session


def validate_desktop_session(candidate: Any, *, now: Optional[float] = None,
                            server_instance: Optional[str] = None) -> bool:
    if candidate is None:
        return False
    # A presented bundle may be a session object.
    if isinstance(candidate, DesktopSession):
        candidate = candidate.token
    if isinstance(candidate, (list, tuple)):
        candidates = list(candidate)
    elif isinstance(candidate, dict):
        candidates = [candidate.get("token"), candidate.get("session_token"),
                      candidate.get("desktop_session"), candidate.get("id"),
                      candidate.get("session_id")]
    else:
        candidates = [candidate]
    instance = server_instance if server_instance is not None else _SERVER_INSTANCE_ID
    for item in candidates:
        session = _lookup(item)
        if session is None:
            continue
        if session.server_instance_id != instance:
            continue
        if session.is_valid(item, now=now, server_instance_id=instance):
            refresh_now = now if now is not None else time.time()
            if refresh_now < session.absolute_expires_at:
                session.expires_at = min(
                    refresh_now + DESKTOP_SESSION_TTL_SECONDS,
                    session.absolute_expires_at)
            return True
    return False


def desktop_session_token(candidate: Any) -> Optional[str]:
    if isinstance(candidate, DesktopSession):
        return candidate.token
    if isinstance(candidate, str):
        return candidate
    if isinstance(candidate, dict):
        for key in ("token", "session_token", "desktop_session", "desktop_session_token"):
            value = candidate.get(key)
            if isinstance(value, str) and value:
                return value
    return None


def clear_expired(*, now: Optional[float] = None) -> int:
    if now is None:
        now = time.time()
    removed = 0
    with _LOCK:
        for key in list(_SESSIONS):
            if _SESSIONS[key].expires_at <= now:
                session = _SESSIONS.pop(key)
                _SESSIONS_BY_ID.pop(session.session_id, None)
                removed += 1
    return removed
