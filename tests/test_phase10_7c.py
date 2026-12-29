"""Phase 10.7C unit tests."""

from __future__ import annotations

import os
import tempfile
import time
import unittest

from chaosmind.collab.errors import ForbiddenError, NotFoundError
from chaosmind.collab.federation_transport_security import ReplayStore, parse_endpoint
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


def _write_self_signed_cert(cert_path, key_path, not_valid_before, not_valid_after):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "localhost"),
    ])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(not_valid_before)
        .not_valid_after(not_valid_after)
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("localhost")]),
            critical=False,
        )
        .add_extension(
            x509.BasicConstraints(ca=True, path_length=None),
            critical=True,
        )
        .sign(key, hashes.SHA256())
    )
    with open(key_path, "wb") as fh:
        fh.write(key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        ))
    with open(cert_path, "wb") as fh:
        fh.write(cert.public_bytes(serialization.Encoding.PEM))




class ReplayStoreTests(unittest.TestCase):
    def test_ttl_and_cap(self):
        with tempfile.TemporaryDirectory() as td:
            store = ReplayStore(os.path.join(td, "replay.json"),
                                ttl_seconds=1, max_entries=3)
            for i in range(5):
                self.assertTrue(store.record_if_new(f"id{i}", f"nonce{i}"))
            self.assertFalse(store.check("id0", "nonce0"))
            self.assertTrue(store.check("id4", "nonce4"))
            self.assertFalse(store.record_if_new("id4", "nonce4"))
            time.sleep(1.1)
            self.assertFalse(store.check("id4", "nonce4"))

    def test_duplicate_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            store = ReplayStore(os.path.join(td, "replay.json"))
            self.assertTrue(store.record_if_new("id1", "nonce1"))
            self.assertFalse(store.record_if_new("id1", "nonce1"))
            self.assertFalse(store.record_if_new("id2", "nonce1"))


class ParseEndpointTests(unittest.TestCase):
    def test_rejects_unsafe_endpoint(self):
        with self.assertRaises(ValueError):
            parse_endpoint("http://host:80/extra")

    def test_rejects_bad_scheme(self):
        with self.assertRaises(ValueError):
            parse_endpoint("ftp://host:80")

    def test_rejects_bad_port(self):
        with self.assertRaises(ValueError):
            parse_endpoint("host:abc")

    def test_rejects_private_ip_without_allow_loopback(self):
        with self.assertRaises(ValueError):
            parse_endpoint("192.168.1.1:80")

    def test_allows_loopback_with_flag(self):
        host, port, scheme = parse_endpoint("127.0.0.1:18765", allow_loopback=True)
        self.assertEqual(host, "127.0.0.1")
        self.assertEqual(port, 18765)
        self.assertEqual(scheme, "http")



class DiscoveryPopulationTests(unittest.TestCase):
    def setUp(self):
        self.svc, self.actor, self.tmp = make_service("disc")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def test_only_public_active_items_included(self):
        public = self.svc.create_project(self.actor, "Public Project", "public desc",
                                         visibility="public", tags=["alpha"])
        private = self.svc.create_project(self.actor, "Private Project", "secret desc",
                                           visibility="private")
        self.svc.publish_knowledge(self.actor, public["id"], "problem_spec",
                                   "Public Knowledge", description="kdesc",
                                   content_text="text", visibility="public",
                                   metadata={"tags": ["beta"]})
        from chaosmind.collab.federation_discovery import populate_discovery_items
        items = populate_discovery_items(self.svc)
        ids = [item["id"] for item in items]
        self.assertIn(public["id"], ids)
        self.assertNotIn(private["id"], ids)
        by_id = {item["id"]: item for item in items}
        self.assertEqual(by_id[public["id"]]["title"], "Public Project")
        self.assertEqual(by_id[public["id"]]["summary"], "public desc")
        self.assertEqual(by_id[public["id"]]["tags"], ["alpha"])
        self.assertTrue(by_id[public["id"]]["discoverable"])
        self.assertIsNone(by_id[public["id"]]["version"])
        self.assertTrue(by_id[public["id"]]["origin_installation"])
        kitems = [item for item in items if item["title"] == "Public Knowledge"]
        self.assertEqual(len(kitems), 1)
        self.assertEqual(kitems[0]["version"], 1)
        self.assertEqual(kitems[0]["tags"], ["beta"])

    def test_discover_items_returns_public_only(self):
        public = self.svc.create_project(self.actor, "Public Project", "d",
                                         visibility="public")
        private = self.svc.create_project(self.actor, "Private Project", "d",
                                           visibility="private")
        from chaosmind.collab.federation_discovery import discover_items
        result = discover_items(self.svc, {"query": "", "cursor": None, "limit": 20})
        self.assertEqual(len(result[0]), 1)
        self.assertEqual(result[0][0]["title"], "Public Project")
        self.assertNotIn(private["id"], [i["id"] for i in result[0]])



class FetchPeerDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.svc, self.actor, self.tmp = make_service("fetchdisc")
        reg2 = self.svc.register("user2", "user2@example.com", "password123")
        self.actor2 = reg2["user"]["id"]

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _identity(self, svc, actor):
        return svc.get_federation_identity(actor)

    def _register_peer(self, svc, actor, identity, endpoint=""):
        return svc.register_federation_peer(
            actor, identity["installation_id"], identity["public_key"],
            endpoint=endpoint)

    def test_unknown_peer_not_found(self):
        with self.assertRaises(NotFoundError):
            self.svc.fetch_peer_discovery(self.actor, "missing" + "0" * 31)

    def test_unapproved_peer_forbidden(self):
        identity = self._identity(self.svc, self.actor)
        peer = self._register_peer(self.svc, self.actor, identity)
        with self.assertRaises(ForbiddenError):
            self.svc.fetch_peer_discovery(self.actor, peer["id"])

    def test_revoked_peer_forbidden(self):
        identity = self._identity(self.svc, self.actor)
        peer = self._register_peer(self.svc, self.actor, identity,
                                   endpoint="http://127.0.0.1:1")
        self.svc.approve_federation_peer(self.actor, peer["id"])
        self.svc.revoke_federation_peer(self.actor, peer["id"])
        with self.assertRaises(ForbiddenError):
            self.svc.fetch_peer_discovery(self.actor, peer["id"])

    def test_non_admin_forbidden(self):
        identity = self._identity(self.svc, self.actor)
        peer = self._register_peer(self.svc, self.actor, identity,
                                   endpoint="http://127.0.0.1:1")
        with self.assertRaises(ForbiddenError):
            self.svc.fetch_peer_discovery(self.actor2, peer["id"])

    def test_bad_query_rejected(self):
        from unittest import mock
        identity = self._identity(self.svc, self.actor)
        peer = self._register_peer(self.svc, self.actor, identity,
                                   endpoint="http://127.0.0.1:1")
        self.svc.approve_federation_peer(self.actor, peer["id"])
        with mock.patch.dict("os.environ", {"CHAOSMIND_FEDERATION_ALLOW_LOOPBACK": "1"}):
            with self.assertRaises(Exception):
                self.svc.fetch_peer_discovery(self.actor, peer["id"], query="x" * 501)

    def test_bad_limit_rejected(self):
        from unittest import mock
        identity = self._identity(self.svc, self.actor)
        peer = self._register_peer(self.svc, self.actor, identity,
                                   endpoint="http://127.0.0.1:1")
        self.svc.approve_federation_peer(self.actor, peer["id"])
        with mock.patch.dict("os.environ", {"CHAOSMIND_FEDERATION_ALLOW_LOOPBACK": "1"}):
            with self.assertRaises(Exception):
                self.svc.fetch_peer_discovery(self.actor, peer["id"], limit=0)


class RouteDiscoveryTests(unittest.TestCase):
    def setUp(self):
        from chaosmind.collab.api import PlatformAPI
        tmp = tempfile.TemporaryDirectory(prefix="routedisc")
        self._tmp = tmp
        self.svc = PlatformService(
            db_path=os.path.join(tmp.name, "platform.db"),
            storage_dir=os.path.join(tmp.name, "uploads"),
        )
        reg = self.svc.register("user", "admin@example.com", "password123")
        self.token_admin = reg["token"]
        reg2 = self.svc.register("user2", "user2@example.com", "password123")
        self.token_other = reg2["token"]
        self.api = PlatformAPI(self.svc)
        identity = self.svc.get_federation_identity(reg["user"]["id"])
        self.peer = self.svc.register_federation_peer(
            reg["user"]["id"], identity["installation_id"],
            identity["public_key"])

    def tearDown(self):
        self.svc.close()
        self._tmp.cleanup()

    def test_route_requires_auth(self):
        st, _, body = self.api.dispatch(
            "GET", f"/api/federation/peers/{self.peer['id']}/discovery")
        self.assertEqual(st, 401)

    def test_route_unknown_peer(self):
        st, _, body = self.api.dispatch(
            "GET", f"/api/federation/peers/doesnotexist0000000000000000/discovery",
            headers={"Authorization": "Bearer " + self.token_admin})
        self.assertEqual(st, 404)

    def test_route_non_admin_forbidden(self):
        st, _, body = self.api.dispatch(
            "GET", f"/api/federation/peers/{self.peer['id']}/discovery",
            headers={"Authorization": "Bearer " + self.token_other})
        self.assertEqual(st, 403)



from chaosmind.collab.federation_transport import FederationTransport, TransportError
from chaosmind.collab.federation_transport_server import MAX_BODY_BYTES, start_transport_server
from chaosmind.collab.federation_transport_client import FederationTransportClient
import http.client
import threading


class TransportSecurityTests(unittest.TestCase):
    def setUp(self):
        self.svc_a, self.actor_a, self.tmp_a = make_service("ta")
        self.svc_b, self.actor_b, self.tmp_b = make_service("tb")
        self.svc_c, self.actor_c, self.tmp_c = make_service("tc")
        self.identity_a = self.svc_a.get_federation_identity(self.actor_a)
        self.identity_b = self.svc_b.get_federation_identity(self.actor_b)
        self.identity_c = self.svc_c.get_federation_identity(self.actor_c)
        self.transport_a = FederationTransport(self.svc_a, allow_loopback=True)
        self.transport_b = FederationTransport(self.svc_b, allow_loopback=True)
        self.transport_c = FederationTransport(self.svc_c, allow_loopback=True)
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

    def test_wrong_target_installation_rejected(self):
        request = self.transport_a.build_request("f" * 32, "ping", {})
        with self.assertRaises(TransportError) as ctx:
            self.transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 400)

    def test_invalid_signature_rejected(self):
        request = self.transport_a.build_request(
            self.identity_b["installation_id"], "ping", {"ok": True})
        request["signature"] = "00" * 64
        with self.assertRaises(TransportError) as ctx:
            self.transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 401)

    def test_replayed_request_rejected(self):
        request = self.transport_a.build_request(
            self.identity_b["installation_id"], "ping", {})
        self.transport_b.handle_request(request)
        with self.assertRaises(TransportError) as ctx:
            self.transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 409)

    def test_unapproved_peer_rejected(self):
        request = self.transport_c.build_request(
            self.identity_b["installation_id"], "ping", {})
        with self.assertRaises(TransportError) as ctx:
            self.transport_b.handle_request(request)
        self.assertEqual(ctx.exception.status, 403)

    def test_audit_event_rows_created(self):
        server = start_transport_server(self.transport_b, "127.0.0.1", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_address[1]
        with self.svc_a.db.transaction() as conn:
            conn.execute(
                "UPDATE federation_peers SET endpoint = ? WHERE id = ?",
                (f"http://127.0.0.1:{port}", self.peer_b_on_a["id"]))
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        client = FederationTransportClient(self.svc_a, allow_loopback=True)
        client.request(self.identity_b["installation_id"], "ping", {})
        events = self.svc_b.list_federation_trust_events(self.actor_b, limit=100)
        rows = events["events"] if isinstance(events, dict) else events
        self.assertTrue(any(row["event_type"] == "transport_request"
                             for row in rows))

    def test_oversized_request_body_rejected(self):
        server = start_transport_server(self.transport_b, "127.0.0.1", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        port = server.server_address[1]
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.putrequest("POST", "/federation-transport")
        conn.putheader("Content-Type", "application/json")
        conn.putheader("Content-Length", str(MAX_BODY_BYTES + 1))
        conn.endheaders()
        resp = conn.getresponse()
        self.assertEqual(resp.status, 413)



class TLSTransportTests(unittest.TestCase):
    def setUp(self):
        from datetime import datetime, timedelta, timezone
        self.td = tempfile.TemporaryDirectory(prefix="tls_")
        self.cert = os.path.join(self.td.name, "cert.pem")
        self.key = os.path.join(self.td.name, "key.pem")
        now = datetime.now(timezone.utc)
        _write_self_signed_cert(
            self.cert, self.key, now - timedelta(days=1),
            now + timedelta(days=10))
        self.svc, self.actor, self.tmp = make_service("tls")
        identity = self.svc.get_federation_identity(self.actor)
        self.identity = identity
        self.transport = FederationTransport(self.svc, allow_loopback=True)
        self.server = start_transport_server(
            self.transport, "127.0.0.1", 0, certfile=self.cert, keyfile=self.key)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.server_close)
        port = self.server.server_address[1]
        peer = self.svc.register_federation_peer(
            self.actor, identity["installation_id"], identity["public_key"],
            endpoint=f"https://localhost:{port}")
        self.svc.approve_federation_peer(self.actor, peer["id"])

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()
        self.td.cleanup()

    def test_https_client_with_ca_bundle_succeeds(self):
        client = FederationTransportClient(self.svc, allow_loopback=True,
                                            ca_bundle=self.cert)
        response = client.request(self.identity["installation_id"], "ping", {})
        self.assertTrue(response["payload"]["ok"])

    def test_untrusted_ca_rejected(self):
        client = FederationTransportClient(self.svc, allow_loopback=True)
        with self.assertRaises(TransportError):
            client.request(self.identity["installation_id"], "ping", {})

    def test_hostname_mismatch_rejected(self):
        with self.svc.db.transaction() as conn:
            row = conn.execute(
                "SELECT id FROM federation_peers WHERE installation_id = ?",
                (self.identity["installation_id"],)).fetchone()
            conn.execute(
                "UPDATE federation_peers SET endpoint = ? WHERE id = ?",
                (f"https://127.0.0.1:{self.server.server_address[1]}",
                 row[0]))
        client = FederationTransportClient(self.svc, allow_loopback=True,
                                            ca_bundle=self.cert)
        with self.assertRaises(TransportError):
            client.request(self.identity["installation_id"], "ping", {})



class ExpiredCertTests(unittest.TestCase):
    def setUp(self):
        from datetime import datetime, timezone
        self.td = tempfile.TemporaryDirectory(prefix="tls_exp_")
        self.cert = os.path.join(self.td.name, "cert.pem")
        self.key = os.path.join(self.td.name, "key.pem")
        _write_self_signed_cert(
            self.cert, self.key,
            datetime(2020, 1, 1, tzinfo=timezone.utc),
            datetime(2021, 1, 1, tzinfo=timezone.utc))
        self.svc, self.actor, self.tmp = make_service("tls_exp")
        identity = self.svc.get_federation_identity(self.actor)
        self.identity = identity
        self.transport = FederationTransport(self.svc, allow_loopback=True)
        self.server = start_transport_server(
            self.transport, "127.0.0.1", 0, certfile=self.cert, keyfile=self.key)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.server_close)
        port = self.server.server_address[1]
        peer = self.svc.register_federation_peer(
            self.actor, identity["installation_id"], identity["public_key"],
            endpoint=f"https://localhost:{port}")
        self.svc.approve_federation_peer(self.actor, peer["id"])

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()
        self.td.cleanup()

    def test_expired_certificate_rejected(self):
        client = FederationTransportClient(self.svc, allow_loopback=True,
                                            ca_bundle=self.cert)
        with self.assertRaises(TransportError):
            client.request(self.identity["installation_id"], "ping", {})


class ClientTimeoutTests(unittest.TestCase):
    def test_client_timeout(self):
        import socket
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]
        self.addCleanup(srv.close)
        svc, actor, tmp = make_service("timeout")
        self.addCleanup(tmp.cleanup)
        self.addCleanup(svc.close)
        identity = svc.get_federation_identity(actor)
        peer = svc.register_federation_peer(
            actor, identity["installation_id"], identity["public_key"],
            endpoint=f"http://127.0.0.1:{port}")
        svc.approve_federation_peer(actor, peer["id"])
        client = FederationTransportClient(svc, allow_loopback=True, timeout=0.5)
        with self.assertRaises(TransportError):
            client.request(identity["installation_id"], "ping", {})


class UnavailablePeerTests(unittest.TestCase):
    def test_unavailable_peer_transport_error_and_audit_row(self):
        import socket
        from unittest import mock
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        svc, actor, tmp = make_service("unavail")
        self.addCleanup(tmp.cleanup)
        self.addCleanup(svc.close)
        identity = svc.get_federation_identity(actor)
        peer = svc.register_federation_peer(
            actor, identity["installation_id"], identity["public_key"],
            endpoint=f"http://127.0.0.1:{port}")
        svc.approve_federation_peer(actor, peer["id"])
        with mock.patch.dict("os.environ",
                             {"CHAOSMIND_FEDERATION_ALLOW_LOOPBACK": "1"}):
            with self.assertRaises(TransportError):
                svc.fetch_peer_discovery(actor, peer["id"])
        events = svc.list_federation_trust_events(actor, limit=100)
        rows = events["events"] if isinstance(events, dict) else events
        self.assertTrue(any(row["event_type"] == "transport_response"
                             and row["outcome"] == "error" for row in rows))


if __name__ == "__main__":
    unittest.main()
