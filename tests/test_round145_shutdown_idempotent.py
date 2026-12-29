"""Round 145: shutdown and close are idempotent and tolerate a closed socket."""

from __future__ import annotations

import os
import tempfile
import threading
import unittest
from unittest.mock import patch

from chaosmind.collab.federation_transport_server import start_transport_server
from chaosmind.collab.federation_transport import FederationTransport
from chaosmind.collab.server import _is_already_closed_socket, create_server


class TestRound145ShutdownIdempotent(unittest.TestCase):
    def test_already_closed_socket_detection(self):
        exc = OSError(9, "Bad file descriptor")
        self.assertTrue(_is_already_closed_socket(exc))
        win = OSError("not a socket")
        win.winerror = 10038
        self.assertTrue(_is_already_closed_socket(win))
        self.assertFalse(_is_already_closed_socket(OSError(2, "No such file")))

    def test_server_close_twice_is_safe(self):
        tmp = tempfile.mkdtemp(prefix="r145-")
        httpd, svc = create_server(
            db_path=os.path.join(tmp, "a.db"), host="127.0.0.1", port=0)
        try:
            httpd.server_close()
            httpd.server_close()
        finally:
            svc.close()

    def test_shutdown_twice_is_safe(self):
        tmp = tempfile.mkdtemp(prefix="r145-")
        httpd, svc = create_server(
            db_path=os.path.join(tmp, "b.db"), host="127.0.0.1", port=0)
        try:
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            httpd.shutdown()
            httpd.shutdown()
            t.join(timeout=5)
            self.assertFalse(t.is_alive())
            httpd.server_close()
            httpd.server_close()
        finally:
            svc.close()

    def test_transport_shutdown_without_serve_is_safe(self):
        tmp = tempfile.mkdtemp(prefix="r145-")
        httpd, svc = create_server(
            db_path=os.path.join(tmp, "c.db"), host="127.0.0.1", port=0)
        try:
            ts = start_transport_server(
                FederationTransport(svc, allow_loopback=True), "127.0.0.1", 0)
            ts.shutdown()
            ts.server_close()
            ts.shutdown()
            ts.server_close()
        finally:
            svc.close()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
