"""Phase 10.7B tests: federated discovery."""

from __future__ import annotations

import os
import socket
import tempfile
import threading
import unittest

from chaosmind.collab.federation_transport import FederationTransport, TransportError
from chaosmind.collab.federation_transport_client import FederationTransportClient
from chaosmind.collab.federation_transport_protocol import ALLOWED_METHODS
from chaosmind.collab.federation_transport_server import MAX_BODY_BYTES, start_transport_server
from chaosmind.collab.service import PlatformService


def make_service(prefix: str):
    tmp = tempfile.TemporaryDirectory(prefix=prefix)
    svc = PlatformService(
        db_path=os.path.join(tmp.name, "platform.db"),
        storage_dir=os.path.join(tmp.name, "uploads"),
    )
    reg = svc.register("user", f"{prefix}@example.com", "password123")
    actor_id = reg["user"]["id"]
    identity = svc.get_federation_identity(actor_id)
    return svc, actor_id, identity, tmp


class Phase107BDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.svc_a, self.actor_a, self.identity_a, self.tmp_a = make_service("a")
        self.svc_b, self.actor_b, self.identity_b, self.tmp_b = make_service("b")
        self.server_a = start_transport_server(FederationTransport(self.svc_a, allow_loopback=True), "127.0.0.1", 0)
        self.server_b = start_transport_server(FederationTransport(self.svc_b, allow_loopback=True), "127.0.0.1", 0)
        self.thread_a = threading.Thread(target=self.server_a.serve_forever, daemon=True)
        self.thread_b = threading.Thread(target=self.server_b.serve_forever, daemon=True)
        self.thread_a.start()
        self.thread_b.start()
        def cleanup_servers():
            for server in (self.server_a, self.server_b):
                server.shutdown()
            for thread in (self.thread_a, self.thread_b):
                thread.join()
            for server in (self.server_a, self.server_b):
                server.server_close()
        self.addCleanup(cleanup_servers)
        self.port_a = self.server_a.server_address[1]
        self.port_b = self.server_b.server_address[1]
        self._register_peers()

    def tearDown(self):
        self.svc_a.close()
        self.svc_b.close()
        self.tmp_a.cleanup()
        self.tmp_b.cleanup()

    def _register_peer(self, svc, actor_id, other_identity, endpoint=""):
        peer = svc.register_federation_peer(
            actor_id,
            other_identity["installation_id"],
            other_identity["public_key"],
            endpoint=endpoint,
        )
        return peer

    def _approve_peer(self, svc, actor_id, peer):
        svc.approve_federation_peer(actor_id, peer["id"])

    def _register_peers(self):
        peer_a_on_b = self._register_peer(self.svc_b, self.actor_b, self.identity_a, endpoint=f"http://127.0.0.1:{self.port_a}")
        self._approve_peer(self.svc_b, self.actor_b, peer_a_on_b)
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b, endpoint=f"http://127.0.0.1:{self.port_b}")
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)

    def _set_items(self, items):
        self.svc_b._discovery_items = items

    def _items(self):
        return [
            {"id": "i1", "title": "alpha", "summary": "s1", "tags": ["alpha"], "version": "1", "origin_installation": self.identity_b["installation_id"], "discoverable": True},
            {"id": "i2", "title": "beta", "summary": "s2", "tags": ["beta"], "version": "1", "origin_installation": self.identity_b["installation_id"], "discoverable": True},
            {"id": "i3", "title": "secret", "summary": "s3", "tags": ["secret"], "version": "1", "origin_installation": self.identity_b["installation_id"], "discoverable": False},
        ]

    def test_discover_shared_only(self):
        self._set_items(self._items())
        client_a = FederationTransportClient(self.svc_a, allow_loopback=True)
        response = client_a.request(self.identity_b["installation_id"], "discover", {"query": "", "limit": 20})
        ids = [i["id"] for i in response["payload"]["items"]]
        self.assertEqual(ids, ["i1", "i2"])

    def test_discover_query_filter(self):
        self._set_items(self._items())
        client_a = FederationTransportClient(self.svc_a, allow_loopback=True)
        response = client_a.request(self.identity_b["installation_id"], "discover", {"query": "alpha", "limit": 20})
        ids = [i["id"] for i in response["payload"]["items"]]
        self.assertEqual(ids, ["i1"])

    def test_discover_sharing_disabled(self):
        self.svc_b.discovery_enabled = False
        self._set_items(self._items())
        client_a = FederationTransportClient(self.svc_a, allow_loopback=True)
        response = client_a.request(self.identity_b["installation_id"], "discover", {"query": "", "limit": 20})
        self.assertEqual(response["payload"]["items"], [])

    def test_discover_unapproved_peer(self):
        svc_c, actor_c, identity_c, tmp_c = make_service("c")
        peer = self.svc_b.register_federation_peer(
            self.actor_b,
            identity_c["installation_id"],
            identity_c["public_key"],
        )
        transport_c = FederationTransport(svc_c)
        transport_b = FederationTransport(self.svc_b)
        request = transport_c.build_request(self.identity_b["installation_id"], "discover", {"query": "", "limit": 20})
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 403)
        svc_c.close()
        tmp_c.cleanup()

    def test_discover_revoked_peer(self):
        svc_c, actor_c, identity_c, tmp_c = make_service("c")
        peer = self.svc_b.register_federation_peer(
            self.actor_b,
            identity_c["installation_id"],
            identity_c["public_key"],
        )
        self._approve_peer(self.svc_b, self.actor_b, peer)
        self.svc_b.revoke_federation_peer(self.actor_b, peer["id"])
        transport_c = FederationTransport(svc_c)
        transport_b = FederationTransport(self.svc_b)
        request = transport_c.build_request(self.identity_b["installation_id"], "discover", {"query": "", "limit": 20})
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 403)
        svc_c.close()
        tmp_c.cleanup()

    def test_discover_oversized_body_rejected_over_http(self):
        self._set_items(self._items())
        client_a = FederationTransportClient(self.svc_a, allow_loopback=True)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(2)
        try:
            sock.connect(("127.0.0.1", self.port_b))
            CRLF = bytes([13, 10])
            lines = [
                "POST /federation-transport HTTP/1.1",
                f"Host: 127.0.0.1:{self.port_b}",
                "Content-Type: application/json",
                f"Content-Length: {MAX_BODY_BYTES + 1}",
                "Connection: close",
                "",
            ]
            request = CRLF.join(line.encode("ascii") for line in lines) + CRLF
            sock.sendall(request)
            data = b""
            while CRLF not in data:
                chunk = sock.recv(1024)
                if not chunk:
                    break
                data += chunk
            head = data.split(CRLF)[0]
            self.assertIn(b"413", head)
        finally:
            sock.close()
        response = client_a.request(self.identity_b["installation_id"], "discover", {"query": "", "limit": 20})
        self.assertEqual(len(response["payload"]["items"]), 2)

    def test_discover_unknown_installation(self):
        transport_a = FederationTransport(self.svc_a)
        request = transport_a.build_request(self.identity_b["installation_id"], "discover", {"query": "", "limit": 20})
        request["from_installation"] = "0" * 32
        transport_b = FederationTransport(self.svc_b)
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 404)

    def test_discover_wrong_signature(self):
        transport_a = FederationTransport(self.svc_a)
        request = transport_a.build_request(self.identity_b["installation_id"], "discover", {"query": "", "limit": 20})
        request["signature"] = "00" * 64
        transport_b = FederationTransport(self.svc_b)
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 401)

    def test_discover_modified_payload(self):
        transport_a = FederationTransport(self.svc_a)
        request = transport_a.build_request(self.identity_b["installation_id"], "discover", {"query": "", "limit": 20})
        request["payload"]["limit"] = 999
        transport_b = FederationTransport(self.svc_b)
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 400)

    def test_discover_wrong_path(self):
        transport_a = FederationTransport(self.svc_a)
        request = transport_a.build_request(self.identity_b["installation_id"], "discover", {"query": "", "limit": 20})
        request["path"] = "/wrong"
        transport_b = FederationTransport(self.svc_b)
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 400)

    def test_discover_replay(self):
        transport_a = FederationTransport(self.svc_a)
        request = transport_a.build_request(self.identity_b["installation_id"], "discover", {"query": "", "limit": 20})
        transport_b = FederationTransport(self.svc_b)
        transport_b.handle_request(request)
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(dict(request))
        self.assertEqual(ctx.exception.status, 409)

    def test_discover_page_and_cursor(self):
        items = [{"id": f"i{i}", "title": f"t{i}", "summary": f"s{i}", "tags": [], "version": "1", "origin_installation": self.identity_b["installation_id"], "discoverable": True} for i in range(1, 6)]
        self._set_items(items)
        client_a = FederationTransportClient(self.svc_a, allow_loopback=True)
        r1 = client_a.request(self.identity_b["installation_id"], "discover", {"query": "", "limit": 2})
        self.assertEqual(len(r1["payload"]["items"]), 2)
        cursor = r1["payload"]["next_cursor"]
        r2 = client_a.request(self.identity_b["installation_id"], "discover", {"query": "", "limit": 2, "cursor": cursor})
        self.assertEqual(len(r2["payload"]["items"]), 2)
        self.assertIsNotNone(r2["payload"]["next_cursor"])
        cursor2 = r2["payload"]["next_cursor"]
        r3 = client_a.request(self.identity_b["installation_id"], "discover", {"query": "", "limit": 2, "cursor": cursor2})
        self.assertEqual(len(r3["payload"]["items"]), 1)
        self.assertIsNone(r3["payload"]["next_cursor"])

    def test_discover_oversized_limit_rejected(self):
        transport_a = FederationTransport(self.svc_a)
        request = transport_a.build_request(self.identity_b["installation_id"], "discover", {"query": "", "limit": 51})
        transport_b = FederationTransport(self.svc_b)
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 400)

    def test_unknown_operation(self):
        transport_a = FederationTransport(self.svc_a)
        with self.assertRaises(TransportError) as ctx:
            transport_a.build_request(self.identity_b["installation_id"], "evil", {})
        self.assertEqual(ctx.exception.status, 404)

    def test_allowed_methods(self):
        self.assertEqual(ALLOWED_METHODS, {"ping", "status", "discover", "export", "import"})

    def test_response_request_id_matches_request(self):
        self._set_items(self._items())
        transport_a = FederationTransport(self.svc_a)
        transport_b = FederationTransport(self.svc_b)
        request = transport_a.build_request(self.identity_b["installation_id"], "discover", {"query": "", "limit": 20})
        response = transport_b.handle_request(request)
        self.assertEqual(response["request_id"], request["request_id"])
