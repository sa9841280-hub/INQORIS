"""Standard-library mail transport for INQORIS.

The default ``outbox`` transport writes one JSON line per message to
``<data-dir>/mail_outbox.jsonl`` so a fresh install works offline. The
``smtp`` transport is opt-in only: the operator must set
``CHAOSMIND_MAIL_TRANSPORT=smtp`` and both ``CHAOSMIND_MAIL_SMTP_HOST`` and
``CHAOSMIND_MAIL_SMTP_PORT``. No network call happens until a message is sent.
"""

from __future__ import annotations

import json
import os
import smtplib
import threading
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Optional

MAIL_TRANSPORT_ENV = "CHAOSMIND_MAIL_TRANSPORT"
MAIL_SMTP_HOST_ENV = "CHAOSMIND_MAIL_SMTP_HOST"
MAIL_SMTP_PORT_ENV = "CHAOSMIND_MAIL_SMTP_PORT"
MAIL_SMTP_FROM_ENV = "CHAOSMIND_MAIL_SMTP_FROM"
MAIL_SMTP_USERNAME_ENV = "CHAOSMIND_MAIL_SMTP_USERNAME"
MAIL_SMTP_PASSWORD_ENV = "CHAOSMIND_MAIL_SMTP_PASSWORD"
MAIL_SMTP_STARTTLS_ENV = "CHAOSMIND_MAIL_SMTP_STARTTLS"
MAIL_SMTP_TIMEOUT_ENV = "CHAOSMIND_MAIL_SMTP_TIMEOUT_SECONDS"
OUTBOX_FILENAME = "mail_outbox.jsonl"
DEFAULT_SMTP_FROM = "noreply@inqoris.local"
DEFAULT_SMTP_TIMEOUT_SECONDS = 10

_OUTBOX_LOCK = threading.Lock()


class MailTransportError(RuntimeError):
    """A mail transport could not deliver a message."""


class MailTransport:
    """Small transport interface: one message in, no return value."""

    name = "base"

    def send(self, to: str, subject: str, body: str) -> None:
        raise NotImplementedError


class OutboxTransport(MailTransport):
    """Write each message as one JSON line to a local outbox file."""

    name = "outbox"

    def __init__(self, path: str):
        self.path = str(path)

    def send(self, to: str, subject: str, body: str) -> None:
        record = {
            "to": to,
            "subject": subject,
            "body": body,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        line = json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
        parent = os.path.dirname(os.path.abspath(self.path))
        try:
            with _OUTBOX_LOCK:
                if parent:
                    os.makedirs(parent, exist_ok=True)
                with open(self.path, "a", encoding="utf-8", newline="\n") as stream:
                    stream.write(line)
                    stream.flush()
        except OSError as exc:
            raise MailTransportError(
                "outbox write failed: %s" % type(exc).__name__) from exc


class SmtpTransport(MailTransport):
    """Send through an operator-configured SMTP server (opt-in only)."""

    name = "smtp"

    def __init__(self, host: str, port: int, *,
                 sender: str = DEFAULT_SMTP_FROM,
                 username: str = "", password: str = "",
                 starttls: bool = False,
                 timeout: int = DEFAULT_SMTP_TIMEOUT_SECONDS):
        self.host = str(host)
        self.port = int(port)
        self.sender = sender or DEFAULT_SMTP_FROM
        self.username = username or ""
        self.password = password or ""
        self.starttls = bool(starttls)
        self.timeout = int(timeout)

    def send(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = to
        message["Subject"] = subject
        from email.utils import formatdate, make_msgid
        if "Date" not in message:
            message["Date"] = formatdate(localtime=True)
        if "Message-ID" not in message:
            message["Message-ID"] = make_msgid(domain=self.host or "inqoris.local")
        message.set_content(body)
        try:
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as client:
                if self.starttls:
                    client.starttls()
                if self.username and self.password:
                    client.login(self.username, self.password)
                client.send_message(message)
        except (OSError, smtplib.SMTPException) as exc:
            raise MailTransportError(
                "smtp delivery failed: %s" % type(exc).__name__) from exc


class UnavailableTransport(MailTransport):
    """A selected transport that is not configured correctly."""

    def __init__(self, name: str, reason: str):
        self.name = name
        self.reason = reason

    def send(self, to: str, subject: str, body: str) -> None:
        raise MailTransportError(self.reason)


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_positive_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        return default
    return value if value > 0 else default


def build_mail_transport(data_dir: str) -> MailTransport:
    """Build the transport selected by ``CHAOSMIND_MAIL_TRANSPORT``.

    Default is ``outbox``. ``smtp`` is returned only when the transport
    selection is ``smtp`` and both SMTP host and port are set to valid values.
    """
    choice = os.environ.get(MAIL_TRANSPORT_ENV, "outbox").strip().lower()
    if not choice:
        choice = "outbox"
    if choice == "outbox":
        return OutboxTransport(os.path.join(str(data_dir), OUTBOX_FILENAME))
    if choice == "smtp":
        host = os.environ.get(MAIL_SMTP_HOST_ENV, "").strip()
        port_raw = os.environ.get(MAIL_SMTP_PORT_ENV, "").strip()
        if not host or not port_raw:
            return UnavailableTransport(
                "smtp",
                "smtp transport requires CHAOSMIND_MAIL_SMTP_HOST and "
                "CHAOSMIND_MAIL_SMTP_PORT",
            )
        try:
            port = int(port_raw)
        except ValueError:
            port = 0
        if port < 1 or port > 65535:
            return UnavailableTransport(
                "smtp", "CHAOSMIND_MAIL_SMTP_PORT must be a port number")
        sender = os.environ.get(MAIL_SMTP_FROM_ENV, DEFAULT_SMTP_FROM).strip()
        return SmtpTransport(
            host,
            port,
            sender=sender or DEFAULT_SMTP_FROM,
            username=os.environ.get(MAIL_SMTP_USERNAME_ENV, ""),
            password=os.environ.get(MAIL_SMTP_PASSWORD_ENV, ""),
            starttls=_env_flag(MAIL_SMTP_STARTTLS_ENV, False),
            timeout=_env_positive_int(
                MAIL_SMTP_TIMEOUT_ENV, DEFAULT_SMTP_TIMEOUT_SECONDS),
        )
    return UnavailableTransport(
        choice, "unknown mail transport: %s" % choice)
