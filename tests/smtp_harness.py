"""Standard-library-only local SMTP test harness.

This module speaks just enough SMTP to accept one message per connection. It
binds only to 127.0.0.1 on an ephemeral port. It is intended for tests only.
"""

from __future__ import annotations

import re
import socket
import socketserver
import threading


class SmtpHarness:
    def __init__(self, *, refuse_mail_from: bool = False):
        self.refuse_mail_from = refuse_mail_from
        self.envelope_from = None
        self.envelope_to = []
        self.data_bytes = b""
        self.commands = []
        class _Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
        self._server = _Server(
            ("127.0.0.1", 0), self._handler_factory())
        self._server.harness = self
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever,
                                       daemon=True)

    def _handler_factory(self):
        harness = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                wfile = self.wfile
                rfile = self.rfile
                wfile.write(b"220 localhost ESMTP ready\r\n")
                wfile.flush()
                while True:
                    raw = rfile.readline()
                    if not raw:
                        break
                    line = raw.decode("utf-8", "replace").rstrip("\r\n")
                    harness.commands.append(line)
                    upper = line.strip().upper()
                    if upper == "QUIT" or upper.startswith("QUIT "):
                        wfile.write(b"221 bye\r\n")
                        wfile.flush()
                        break
                    if upper.startswith("EHLO") or upper.startswith("HELO"):
                        wfile.write(b"250-localhost\r\n250-STARTTLS\r\n250 SIZE 10485760\r\n")
                        wfile.flush()
                        continue
                    if upper.startswith("STARTTLS"):
                        wfile.write(b"502 Command not implemented\r\n")
                        wfile.flush()
                        continue
                    if upper.startswith("MAIL FROM"):
                        if harness.refuse_mail_from:
                            wfile.write(b"550 rejected\r\n")
                            wfile.flush()
                            continue
                        match = re.search(r"<([^>]*)>", line)
                        sender = match.group(1) if match else ""
                        harness.envelope_from = sender
                        wfile.write(b"250 OK\r\n")
                        wfile.flush()
                        continue
                    if upper.startswith("RCPT TO"):
                        match = re.search(r"<([^>]*)>", line)
                        recipient = match.group(1) if match else ""
                        harness.envelope_to.append(recipient)
                        wfile.write(b"250 OK\r\n")
                        wfile.flush()
                        continue
                    if upper == "DATA":
                        wfile.write(b"354 End data with <CRLF>.<CRLF>\r\n")
                        wfile.flush()
                        collected = bytearray()
                        while True:
                            data_line = rfile.readline()
                            if not data_line:
                                break
                            if data_line in (b".\r\n", b".\n", b".\r", b"."):
                                break
                            if data_line.startswith(b"."):
                                data_line = data_line[1:]
                            collected.extend(data_line)
                        harness.data_bytes = bytes(collected)
                        wfile.write(b"250 OK\r\n")
                        wfile.flush()
                        continue
                    if upper.startswith("RSET") or upper.startswith("NOOP"):
                        wfile.write(b"250 OK\r\n")
                        wfile.flush()
                        continue
                    wfile.write(b"500 unrecognized command\r\n")
                    wfile.flush()

        return Handler

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)
        return False

    @property
    def host(self):
        return "127.0.0.1"

    @property
    def port_number(self):
        return self.port
