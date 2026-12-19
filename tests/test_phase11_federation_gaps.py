"""Federation verification gap tests (server_busy 503 and key fingerprint mismatch)."""

from __future__ import annotations

import os
import tempfile
import threading
import unittest

from chaosmind.collab.federation_transport import (FederationTransport,
                                                   TransportError)
from chaosmind.collab.federation_transport_client import FederationTransportClient
from chaosmind.collab.federation_transport_server import start_transport_server
from chaosmind.collab.service import PlatformService


def make_service(prefix: str):
    tmp = tempfile.TemporaryDirectory(prefix=prefix)
    svc = PlatformService(
        db_path=os.path.join(tmp.name, "platform.db"),
        storage_dir=os.path.join(tmp.name, "uploads"),
    )
    reg = svc.register("user", f"{prefix}@example.com", "password123")
    actor_id = reg["user"]["id"]
    return svc, actor_id, tmp


class FederationGapTests(unittest.TestCase):
    def setUp(self):
        self.svc_a, self.actor_a, self.tmp_a = make_service("ta")
        self.svc_b, self.actor_b, self.tmp_b = make_service("tb")
        self.svc_c, self.actor_c, self.tmp_c = make_service("tc")
        self.identity_a = self.svc_a.get_federation_identity(self.actor_a)
        self.identity_b = self.svc_b.get_federation_identity(self.actor_b)
        self.identity_c = self.svc_c.get_federation_identity(self.actor_c)
        self.transport_a = FederationTransport(self.svc_a, allow_loopback=True)
        self.transport_b = FederationTransport(self.svc_b, allow_loopback=True)
        peer_b_on_a = self.svc_a.register_federation_peer(
            self.actor_a, self.identity_b["installation_id"],
            self.identity_b["public_key"])
        self.peer_b_on_a = peer_b_on_a
        self.svc_a.approve_federation_peer(self.actor_a, peer_b_on_a["id"])
        peer_a_on_b = self.svc_b.register_federation_peer(
            self.actor_b, self.identity_a["installation_id"],
            self.identity_a["public_key"])
        self.svc_b.approve_federation_peer(self.actor_b, peer_a_on_b["id"])
        peer_c_on_b = self.svc_b.register_federation_peer(
            self.actor_b, self.identity_c["installation_id"],
            self.identity_c["public_key"])

    def tearDown(self):
        self.svc_a.close()
        self.svc_b.close()
        self.svc_c.close()
        self.tmp_a.cleanup()
        self.tmp_b.cleanup()
        self.tmp_c.cleanup()

    def _wire_endpoint(self, server, peer_id):
        port = server.server_address[1]
        with self.svc_a.db.transaction() as conn:
            conn.execute(
                "UPDATE federation_peers SET endpoint = ? WHERE id = ?",
                (f"http://127.0.0.1:{port}", peer_id))
        return port

    def test_server_busy_returns_503(self):
        server = start_transport_server(
            self.transport_b, "127.0.0.1", 0, worker_limit=1)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        self._wire_endpoint(server, self.peer_b_on_a["id"])
        client = FederationTransportClient(self.svc_a, allow_loopback=True)
        server._slots.acquire()
        try:
            with self.assertRaises(TransportError) as ctx:
                client.request(self.identity_b["installation_id"], "ping", {})
            self.assertEqual(ctx.exception.status, 503)
            self.assertIn("server_busy", str(ctx.exception))
        finally:
            server._slots.release()

    def test_key_fingerprint_mismatch_returns_403(self):
        server = start_transport_server(self.transport_b, "127.0.0.1", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        self._wire_endpoint(server, self.peer_b_on_a["id"])
        with self.svc_b.db.transaction() as conn:
            conn.execute(
                "UPDATE federation_peers SET public_key = ? WHERE installation_id = ?",
                (self.identity_c["public_key"], self.identity_a["installation_id"]))
        client = FederationTransportClient(self.svc_a, allow_loopback=True)
        with self.assertRaises(TransportError) as ctx:
            client.request(self.identity_b["installation_id"], "ping", {})
        self.assertEqual(ctx.exception.status, 403)
        self.assertIn("key fingerprint mismatch", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
