"""Shared setup for the Phase 16 examples.

Each example starts a real INQORIS HTTP server on a loopback port with a
temporary database, so every SDK call in the examples is a real request. The
server and the database are removed when the example ends.
"""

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


class DemoEnvironment:
    def __init__(self, base_url, service):
        self.base_url = base_url
        self.service = service

    def connect(self):
        """Return an SDK client that is already signed in as the demo user."""
        from inqoris.sdk import InqorisClient

        client = InqorisClient(self.base_url)
        client.register("demouser", "demouser@example.com", DEMO_PASSWORD)
        self.user_id = client.me()["user"]["id"]
        self.org = self.service.create_organization(self.user_id, "Demo Labs")
        self.org_slug = self.org["slug"]
        return client


@contextlib.contextmanager
def demo_server():
    tmp = tempfile.TemporaryDirectory(prefix="inqoris_demo")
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
        yield DemoEnvironment(base_url, service)
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)
        service.close()
        tmp.cleanup()
