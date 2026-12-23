"""Shared setup for the Phase 16 developer platform tests."""

from __future__ import annotations

import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.server import PlatformRequestHandler
from chaosmind.collab.service import PlatformService

EXTERNAL_MANIFEST = {
    "manifest_version": "1",
    "name": "acme.latency-check",
    "version": "1.2.0",
    "kind": "external",
    "description": "Reads context and reports a latency note.",
    "capabilities": ["external_service"],
    "permissions": ["read_context"],
    "config_schema": {
        "endpoint": {"type": "string", "required": True},
        "timeout_ms": {"type": "integer"},
    },
    "config": {"endpoint": "https://example.test/latency", "timeout_ms": 500},
    "integration": {"base_url": "https://example.test"},
    "metadata": {"publisher": "acme"},
}

IN_PROCESS_MANIFEST = {
    "manifest_version": "1",
    "name": "acme.domain-note",
    "version": "0.1.0",
    "kind": "in_process",
    "description": "Declares a domain module. Nothing is imported.",
    "capabilities": ["domain_module"],
    "permissions": ["read_context"],
    "integration": {
        "module": "acme_ext_never_imported",
        "factory": "build",
    },
}


class Phase16HTTPTest(unittest.TestCase):
    """A real HTTP server on a loopback port and a temporary database."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="p16http")
        cls.svc = PlatformService(
            db_path=os.path.join(cls.tmp.name, "platform.db"),
            storage_dir=os.path.join(cls.tmp.name, "uploads"),
        )
        cls.api = PlatformAPI(cls.svc)  # no rate limiter in tests
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), PlatformRequestHandler)
        cls.httpd.api = cls.api
        cls.httpd.service = cls.svc
        cls.thread = threading.Thread(
            target=cls.httpd.serve_forever, kwargs={"poll_interval": 0.05},
            daemon=True)
        cls.thread.start()
        cls.base_url = "http://127.0.0.1:%d" % cls.httpd.server_address[1]
        cls.owner = cls.svc.register(
            "ownerone", "ownerone@example.com", "password123")
        cls.owner_token = cls.owner["token"]
        cls.owner_id = cls.owner["user"]["id"]
        cls.org = cls.svc.create_organization(cls.owner_id, "Acme Labs")
        cls.org_slug = cls.org["slug"]
        cls.org_id = cls.org["id"]

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)
        cls.svc.close()
        cls.tmp.cleanup()

    @classmethod
    def call(cls, method, path, token=None, data=None):
        import json
        headers = {}
        body = b""
        if token:
            headers["Authorization"] = "Bearer " + token
        if data is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(data).encode()
        status, response_headers, payload = cls.api.dispatch(
            method, path, headers=headers, body=body)
        return status, response_headers, payload


class Phase16ServiceTest(unittest.TestCase):
    """A temporary service with one owner, one outsider and one organization."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p16svc")
        self.svc = PlatformService(
            db_path=os.path.join(self.tmp.name, "platform.db"),
            storage_dir=os.path.join(self.tmp.name, "uploads"),
        )
        self.owner = self.svc.register(
            "ownerone", "ownerone@example.com", "password123")
        self.owner_id = self.owner["user"]["id"]
        self.outsider = self.svc.register(
            "outsider1", "outsider1@example.com", "password123")
        self.outsider_id = self.outsider["user"]["id"]
        self.org = self.svc.create_organization(self.owner_id, "Acme Labs")
        self.org_id = self.org["id"]

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def join_org(self, user, email, role="contributor"):
        invitation = self.svc.invite_org_member(
            self.owner_id, self.org_id, email, role)
        self.svc.accept_invitation(user["user"]["id"], invitation["token"])
