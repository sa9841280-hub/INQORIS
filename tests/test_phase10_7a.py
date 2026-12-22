"""Phase 10.7A tests: secure federation remote transport."""

from __future__ import annotations

import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
import socket
import tempfile
import threading
import time
import unittest

from chaosmind.collab.federation_transport import FederationTransport, TransportError
from chaosmind.collab.federation_transport_client import FederationTransportClient
from chaosmind.collab.federation_transport_protocol import canonical_json, check_message_shape
from chaosmind.collab.federation_transport_security import ReplayStore, parse_endpoint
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


class Phase107ATransportTests(unittest.TestCase):
    def setUp(self):
        self.svc_a, self.actor_a, self.identity_a, self.tmp_a = make_service("a")
        self.svc_b, self.actor_b, self.identity_b, self.tmp_b = make_service("b")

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

    def _get_peer_id(self, svc, actor_id, installation_id):
        data = svc.list_federation_peers(actor_id)
        for peer in data["peers"]:
            if peer["installation_id"] == installation_id:
                return peer["id"]
        raise AssertionError("peer not found")

    def test_endpoint_parse_valid_loopback(self):
        host, port, scheme = parse_endpoint("127.0.0.1:18765", allow_loopback=True)
        self.assertEqual(host, "127.0.0.1")
        self.assertEqual(port, 18765)
        self.assertEqual(scheme, "http")

    def test_endpoint_parse_rejects_private(self):
        with self.assertRaises(ValueError):
            parse_endpoint("192.168.1.1:80")

    def test_replay_store(self):
        store = ReplayStore(os.path.join(tempfile.mkdtemp(), "replay.json"))
        self.assertFalse(store.check("id1", "nonce1"))
        store.record("id1", "nonce1")
        self.assertTrue(store.check("id1", "nonce1"))
        self.assertTrue(store.check("id2", "nonce1"))

    def test_request_response_roundtrip(self):
        peer_a_on_b = self._register_peer(self.svc_b, self.actor_b, self.identity_a)
        self._approve_peer(self.svc_b, self.actor_b, peer_a_on_b)
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b)
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        transport_a = FederationTransport(self.svc_a)
        transport_b = FederationTransport(self.svc_b)
        request = transport_a.build_request(self.identity_b["installation_id"], "ping", {"ping": True})
        response = transport_b.handle_request(request)
        check_message_shape(response, "response")
        self.assertEqual(response["status"], "ok")
        self.assertEqual(response["payload"]["message"], "pong")
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 409)

    def test_wrong_target_rejected(self):
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b)
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        transport_a = FederationTransport(self.svc_a)
        transport_b = FederationTransport(self.svc_b)
        request = transport_a.build_request("0" * 32, "ping", {})
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 400)

    def test_forged_signature_rejected(self):
        peer_a_on_b = self._register_peer(self.svc_b, self.actor_b, self.identity_a)
        self._approve_peer(self.svc_b, self.actor_b, peer_a_on_b)
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b)
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        transport_a = FederationTransport(self.svc_a)
        transport_b = FederationTransport(self.svc_b)
        request = transport_a.build_request(self.identity_b["installation_id"], "ping", {})
        request["signature"] = "00" * 64
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 401)

    def test_http_roundtrip(self):
        server_a = start_transport_server(FederationTransport(self.svc_a, allow_loopback=True), "127.0.0.1", 0)
        server_b = start_transport_server(FederationTransport(self.svc_b, allow_loopback=True), "127.0.0.1", 0)
        thread_a = threading.Thread(target=server_a.serve_forever, daemon=True)
        thread_b = threading.Thread(target=server_b.serve_forever, daemon=True)
        thread_a.start()
        thread_b.start()
        self.addCleanup(server_a.shutdown)
        self.addCleanup(server_b.shutdown)
        port_a = server_a.server_address[1]
        port_b = server_b.server_address[1]
        peer_a_on_b = self._register_peer(self.svc_b, self.actor_b, self.identity_a, endpoint=f"http://127.0.0.1:{port_a}")
        self._approve_peer(self.svc_b, self.actor_b, peer_a_on_b)
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b, endpoint=f"http://127.0.0.1:{port_b}")
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        client_a = FederationTransportClient(self.svc_a, allow_loopback=True)
        response = client_a.request(self.identity_b["installation_id"], "ping", {"ping": True})
        self.assertEqual(response["status"], "ok")
        self.assertEqual(response["payload"]["message"], "pong")
    def test_modified_payload_rejected(self):
        peer_a_on_b = self._register_peer(self.svc_b, self.actor_b, self.identity_a)
        self._approve_peer(self.svc_b, self.actor_b, peer_a_on_b)
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b)
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        transport_a = FederationTransport(self.svc_a)
        transport_b = FederationTransport(self.svc_b)
        request = transport_a.build_request(self.identity_b["installation_id"], "ping", {"ping": True})
        request["payload"]["tampered"] = True
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 400)

    def test_modified_timestamp_rejected(self):
        peer_a_on_b = self._register_peer(self.svc_b, self.actor_b, self.identity_a)
        self._approve_peer(self.svc_b, self.actor_b, peer_a_on_b)
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b)
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        transport_a = FederationTransport(self.svc_a)
        transport_b = FederationTransport(self.svc_b)
        request = transport_a.build_request(self.identity_b["installation_id"], "ping", {})
        request["timestamp"] = "2000-01-01T00:00:00+00:00"
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 400)

    def test_expired_request_rejected(self):
        peer_a_on_b = self._register_peer(self.svc_b, self.actor_b, self.identity_a)
        self._approve_peer(self.svc_b, self.actor_b, peer_a_on_b)
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b)
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        transport_a = FederationTransport(self.svc_a)
        transport_b = FederationTransport(self.svc_b)
        request = transport_a.build_request(self.identity_b["installation_id"], "ping", {})
        request["timestamp"] = "2999-01-01T00:00:00+00:00"
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 400)

    def test_duplicate_request_id_rejected(self):
        peer_a_on_b = self._register_peer(self.svc_b, self.actor_b, self.identity_a)
        self._approve_peer(self.svc_b, self.actor_b, peer_a_on_b)
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b)
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        transport_a = FederationTransport(self.svc_a)
        transport_b = FederationTransport(self.svc_b)
        request = transport_a.build_request(self.identity_b["installation_id"], "ping", {})
        transport_b.handle_request(request)
        duplicate = dict(request)
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(duplicate)
        self.assertEqual(ctx.exception.status, 409)

    def test_malformed_request_rejected(self):
        peer_a_on_b = self._register_peer(self.svc_b, self.actor_b, self.identity_a)
        self._approve_peer(self.svc_b, self.actor_b, peer_a_on_b)
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b)
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        transport_b = FederationTransport(self.svc_b)
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request([])
        self.assertEqual(ctx.exception.status, 400)

    def test_unsafe_endpoint_rejected(self):
        with self.assertRaises(ValueError):
            parse_endpoint("http://user:pass@host:80")

    def test_dns_ssrf_refusal(self):
        with self.assertRaises(ValueError):
            parse_endpoint("localhost:80")

    def test_unauthorized_operation_rejected(self):
        peer_a_on_b = self._register_peer(self.svc_b, self.actor_b, self.identity_a)
        self._approve_peer(self.svc_b, self.actor_b, peer_a_on_b)
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b)
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        transport_a = FederationTransport(self.svc_a)
        with self.assertRaises(TransportError) as ctx:
            transport_a.build_request(self.identity_b["installation_id"], "evil", {})
        self.assertEqual(ctx.exception.status, 404)

    def test_replay_persistence_across_instance(self):
        path = os.path.join(tempfile.mkdtemp(), "replay.json")
        store1 = ReplayStore(path)
        store1.record("id1", "nonce1")
        store2 = ReplayStore(path)
        self.assertTrue(store2.check("id1", "nonce1"))

    def test_response_substitution_rejected(self):
        peer_a_on_b = self._register_peer(self.svc_b, self.actor_b, self.identity_a)
        self._approve_peer(self.svc_b, self.actor_b, peer_a_on_b)
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b)
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        transport_a = FederationTransport(self.svc_a)
        transport_b = FederationTransport(self.svc_b)
        request = transport_a.build_request(self.identity_b["installation_id"], "ping", {})
        response = transport_b.build_response(request, {"ok": True})
        response["payload"]["tampered"] = True
        self.assertFalse(transport_b._verify_message_signature(response, self.identity_b["public_key"]))

    def test_unavailable_peer_rejected(self):
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b, endpoint="http://127.0.0.1:19999")
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        client_a = FederationTransportClient(self.svc_a, allow_loopback=True)
        with self.assertRaises(Exception):
            client_a.request(self.identity_b["installation_id"], "ping", {})

    def test_unknown_installation_rejected(self):
        peer_a_on_b = self._register_peer(self.svc_b, self.actor_b, self.identity_a)
        self._approve_peer(self.svc_b, self.actor_b, peer_a_on_b)
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b)
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        transport_a = FederationTransport(self.svc_a)
        transport_b = FederationTransport(self.svc_b)
        request = transport_a.build_request(self.identity_b["installation_id"], "ping", {})
        request["from_installation"] = "0" * 32
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 404)

    def test_modified_request_path_rejected(self):
        peer_a_on_b = self._register_peer(self.svc_b, self.actor_b, self.identity_a)
        self._approve_peer(self.svc_b, self.actor_b, peer_a_on_b)
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b)
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        transport_a = FederationTransport(self.svc_a)
        transport_b = FederationTransport(self.svc_b)
        request = transport_a.build_request(self.identity_b["installation_id"], "ping", {})
        request["path"] = "/wrong"
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 400)
    def test_duplicate_request_id_over_http(self):
        server_b = start_transport_server(FederationTransport(self.svc_b, allow_loopback=True), "127.0.0.1", 0)
        thread = threading.Thread(target=server_b.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server_b.shutdown)
        port_b = server_b.server_address[1]
        peer_a_on_b = self._register_peer(self.svc_b, self.actor_b, self.identity_a, endpoint=f"http://127.0.0.1:{port_b}")
        self._approve_peer(self.svc_b, self.actor_b, peer_a_on_b)
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b, endpoint=f"http://127.0.0.1:{port_b}")
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        transport_a = FederationTransport(self.svc_a)
        request = transport_a.build_request(self.identity_b["installation_id"], "ping", {})
        row = transport_a.peer_by_installation(self.identity_b["installation_id"])
        host, port, _ = parse_endpoint(row["endpoint"], allow_loopback=True)
        conn = http.client.HTTPConnection(host, port, timeout=2)
        body = canonical_json(request)
        try:
            for expected in (200, 409):
                conn.request("POST", "/federation-transport", body=body, headers={"Content-Type": "application/json"})
                response = conn.getresponse()
                response.read()
                self.assertEqual(response.status, expected)
        finally:
            conn.close()
    def test_oversized_http_body_rejected(self):
        server = start_transport_server(FederationTransport(self.svc_a, allow_loopback=True), "127.0.0.1", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        port = server.server_address[1]
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(2)
        try:
            sock.connect(("127.0.0.1", port))
            request = (
                f"POST /federation-transport HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{port}\r\n"
                "Content-Type: application/json\r\n"
                f"Content-Length: {MAX_BODY_BYTES + 1}\r\n"
                "Connection: close\r\n"
                "\r\n"
            ).encode("ascii")
            sock.sendall(request)
            data = b""
            while b"\r\n" not in data:
                data += sock.recv(1024)
            head = data.split(b"\r\n")[0]
            self.assertIn(b"413", head)
        finally:
            sock.close()
    def test_redirect_refused(self):
        class RedirectHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.send_response(302)
                self.send_header("Location", "http://evil.example.com/")
                self.send_header("Content-Length", "0")
                self.end_headers()

        redirect_srv = HTTPServer(("127.0.0.1", 0), RedirectHandler)
        redirect_port = redirect_srv.server_address[1]
        thread = threading.Thread(target=redirect_srv.serve_forever, daemon=True)
        thread.start()
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b, endpoint=f"http://127.0.0.1:{redirect_port}")
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        client_a = FederationTransportClient(self.svc_a, allow_loopback=True)
        with self.assertRaises(TransportError) as ctx:
            client_a.request(self.identity_b["installation_id"], "ping", {})
        self.assertNotEqual(ctx.exception.status, 200)
        redirect_srv.shutdown()
    def test_concurrent_replay_attempts(self):
        peer_a_on_b = self._register_peer(self.svc_b, self.actor_b, self.identity_a)
        self._approve_peer(self.svc_b, self.actor_b, peer_a_on_b)
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b)
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        transport_a = FederationTransport(self.svc_a)
        transport_b = FederationTransport(self.svc_b)
        request = transport_a.build_request(self.identity_b["installation_id"], "ping", {})
        barrier = threading.Barrier(5)
        results = []
        errors = []

        def call():
            try:
                barrier.wait()
                transport_b.handle_request(request)
                results.append("ok")
            except TransportError as exc:
                errors.append(exc.status)

        threads = [threading.Thread(target=call) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(results), 1)
        self.assertEqual(len(errors), 4)
        self.assertTrue(all(status == 409 for status in errors))
    def test_slow_remote_peer(self):
        slow_srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        slow_srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        slow_srv.bind(("127.0.0.1", 0))
        slow_srv.listen(1)
        slow_port = slow_srv.getsockname()[1]

        def hold():
            try:
                slow_srv.accept()
                time.sleep(1)
            except Exception:
                pass

        thread = threading.Thread(target=hold)
        thread.start()
        try:
            peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b, endpoint=f"http://127.0.0.1:{slow_port}")
            self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
            client_a = FederationTransportClient(self.svc_a, allow_loopback=True, timeout=0.2)
            with self.assertRaises(Exception):
                client_a.request(self.identity_b["installation_id"], "ping", {})
        finally:
            slow_srv.close()
    def test_invalid_tls_endpoint_rejected(self):
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b, endpoint="https://127.0.0.1:19999")
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        client_a = FederationTransportClient(self.svc_a, allow_loopback=True)
        with self.assertRaises(TransportError) as ctx:
            client_a.request(self.identity_b["installation_id"], "ping", {})
        self.assertEqual(ctx.exception.status, 400)
    def test_unapproved_peer_rejected(self):
        peer_a_on_b = self._register_peer(self.svc_b, self.actor_b, self.identity_a)
        transport_a = FederationTransport(self.svc_a)
        transport_b = FederationTransport(self.svc_b)
        request = transport_a.build_request(self.identity_b["installation_id"], "ping", {})
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 403)

    def test_revoked_peer_rejected(self):
        peer_a_on_b = self._register_peer(self.svc_b, self.actor_b, self.identity_a)
        self._approve_peer(self.svc_b, self.actor_b, peer_a_on_b)
        peer_b_on_a = self._register_peer(self.svc_a, self.actor_a, self.identity_b)
        self._approve_peer(self.svc_a, self.actor_a, peer_b_on_a)
        peer_id = self._get_peer_id(self.svc_b, self.actor_b, self.identity_a["installation_id"])
        self.svc_b.revoke_federation_peer(self.actor_b, peer_id)
        transport_a = FederationTransport(self.svc_a)
        transport_b = FederationTransport(self.svc_b)
        request = transport_a.build_request(self.identity_b["installation_id"], "ping", {})
        with self.assertRaises(TransportError) as ctx:
            transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 403)


if __name__ == "__main__":
    unittest.main()
