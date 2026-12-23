"""Shared setup for the Phase 17 examples."""

from __future__ import annotations

import contextlib
import os
import tempfile
import threading
from http.server import ThreadingHTTPServer

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.server import PlatformRequestHandler
from chaosmind.collab.service import PlatformService

DEMO_PASSWORD = "password123"


@contextlib.contextmanager
def demo_server():
    tmp = tempfile.TemporaryDirectory(prefix="inqoris_p17")
    service = PlatformService(
        db_path=os.path.join(tmp.name, "platform.db"),
        storage_dir=os.path.join(tmp.name, "uploads"),
    )
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), PlatformRequestHandler)
    httpd.api = PlatformAPI(service)
    httpd.service = service
    thread = threading.Thread(target=httpd.serve_forever,
                              kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    base_url = "http://127.0.0.1:%d" % httpd.server_address[1]
    try:
        yield base_url, service
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)
        service.close()
        tmp.cleanup()
