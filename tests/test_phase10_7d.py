"""Unit tests for Phase 10.7D transport method allowlist and payload checks."""

import os
import unittest

from chaosmind.collab.federation_transport_protocol import (
    ALLOWED_METHODS,
    PROTOCOL_NAME,
    PROTOCOL_VERSION,
    TRANSPORT_PATH,
    canonical_json,
    new_nonce,
    new_request_id,
    now_iso,
    sha256_hex,
    check_message_shape,
)


def build_request_message(method, payload):
    message = {
        "protocol": PROTOCOL_NAME,
        "version": PROTOCOL_VERSION,
        "request_id": new_request_id(),
        "from_installation": "a" * 16,
        "target_installation": "b" * 16,
        "method": method,
        "path": TRANSPORT_PATH,
        "timestamp": now_iso(),
        "nonce": new_nonce(),
        "content_type": "application/json",
        "payload": payload,
        "payload_hash": sha256_hex(canonical_json(payload)),
        "signature": "00" * 64,
        "key_fingerprint": "00" * 32,
    }
    return message


class TestAllowlist(unittest.TestCase):
    def test_allowlist_contents(self):
        for method in ("ping", "status", "discover", "export", "import"):
            self.assertIn(method, ALLOWED_METHODS)
        self.assertNotIn("bogus", ALLOWED_METHODS)

    def test_check_message_shape_accepts_export(self):
        message = build_request_message("export", {"action": "export"})
        check_message_shape(message, "request")

    def test_check_message_shape_accepts_import(self):
        message = build_request_message("import", {"package": {"format": "x"}})
        check_message_shape(message, "request")

    def test_check_message_shape_rejects_unknown_method(self):
        message = build_request_message("bogus", {})
        with self.assertRaises(ValueError):
            check_message_shape(message, "request")


class ExportPublicBundleTests(unittest.TestCase):
    def setUp(self):
        from tests.test_phase10_7c import make_service
        self.svc, self.actor, self.tmp = make_service("exp")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _register_peer(self):
        ident = self.svc.get_federation_identity(self.actor)
        return self.svc.register_federation_peer(
            self.actor, ident["installation_id"], ident["public_key"])

    def test_transport_export_rejects_bad_peer(self):
        from chaosmind.collab.errors import ForbiddenError, NotFoundError, ValidationError
        with self.assertRaises(NotFoundError):
            self.svc.export_public_bundle("missing", "x" * 16)
        peer = self._register_peer()
        with self.assertRaises(ForbiddenError):
            self.svc.export_public_bundle(peer["id"], peer["installation_id"])
        ident = self.svc.get_federation_identity(self.actor)
        self.svc.approve_federation_peer(self.actor, peer["id"])
        with self.assertRaises(ValidationError):
            self.svc.export_public_bundle(peer["id"], "wrong" + "x" * 14)
        self.svc.revoke_federation_peer(self.actor, peer["id"])
        with self.assertRaises(ForbiddenError):
            self.svc.export_public_bundle(peer["id"], ident["installation_id"])


class ExportPublicOnlyTests(unittest.TestCase):
    def setUp(self):
        from tests.test_phase10_7c import make_service
        self.svc, self.actor, self.tmp = make_service("exponly")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def test_export_public_only(self):
        import json
        public = self.svc.create_project(self.actor, "PubProj", "pub desc",
                                         visibility="public")
        private = self.svc.create_project(self.actor, "PrivProj", "secret desc",
                                          visibility="private")
        kpub = self.svc.publish_knowledge(
            self.actor, public["id"], "problem_spec", "Pub Knowledge",
            description="kdesc", content_text="pub content",
            visibility="public", metadata={"tags": ["beta"]})
        ident = self.svc.get_federation_identity(self.actor)
        peer = self.svc.register_federation_peer(
            self.actor, ident["installation_id"], ident["public_key"])
        self.svc.approve_federation_peer(self.actor, peer["id"])
        result = self.svc.export_public_bundle(peer["id"], ident["installation_id"])
        text = json.dumps(result)
        kid = kpub["id"] if isinstance(kpub, dict) else kpub
        self.assertIn(kid, text)
        self.assertNotIn(private["id"], text)
        self.assertNotIn("secret desc", text)


class RouteExportTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from chaosmind.collab.api import PlatformAPI
        from chaosmind.collab.service import PlatformService
        tmp = tempfile.TemporaryDirectory(prefix="routeexp")
        self._tmp = tmp
        self.svc = PlatformService(
            db_path=os.path.join(tmp.name, "platform.db"),
            storage_dir=os.path.join(tmp.name, "uploads"),
        )
        reg = self.svc.register("admin", "admin@example.com", "password123")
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

    def test_api_export_admin_only(self):
        st, _, body = self.api.dispatch(
            "GET", f"/api/federation/peers/{self.peer['id']}/export",
            headers={"Authorization": "Bearer " + self.token_other})
        self.assertEqual(st, 403)
        st, _, body = self.api.dispatch(
            "GET", "/api/federation/peers/doesnotexist0000000000000000/export",
            headers={"Authorization": "Bearer " + self.token_admin})
        self.assertEqual(st, 404)


class ImportQuarantineTests(unittest.TestCase):
    def setUp(self):
        from tests.test_phase10_6c import make_installation, setup_peers
        self.a_svc, self.a_actor, self.a_tmp = make_installation()
        self.b_svc, self.b_actor, self.b_tmp = make_installation()
        self.a_id = self.a_svc.get_federation_identity(self.a_actor)["installation_id"]
        self.b_id = self.b_svc.get_federation_identity(self.b_actor)["installation_id"]
        setup_peers(self.a_svc, self.a_actor, self.a_id,
                     self.b_svc, self.b_actor, self.b_id)
        project = self.a_svc.create_project(self.a_actor, "P1", visibility="public")
        knowledge = self.a_svc.publish_knowledge(
            self.a_actor, project["id"], "domain_knowledge", "Shared",
            content_text="content", visibility="public")
        self.knowledge_id = knowledge["id"]

    def tearDown(self):
        self.a_svc.close()
        self.a_tmp.cleanup()
        self.b_svc.close()
        self.b_tmp.cleanup()

    def _count(self, svc, table):
        conn = svc.db.connect()
        row = conn.execute(
            "SELECT COUNT(*) AS c FROM " + table).fetchone()
        return row["c"]

    def _peer_for_a_on_b(self):
        peers = self.b_svc.list_federation_peers(self.b_actor)["peers"]
        return [p for p in peers if p["installation_id"] == self.a_id][0]

    def test_transport_import_quarantines_only(self):
        pkg = self.a_svc.export_federation_knowledge(
            self.a_actor, self.knowledge_id, self.b_id)
        peer = self._peer_for_a_on_b()
        before_k = self._count(self.b_svc, "knowledge_assets")
        before_r = self._count(self.b_svc, "knowledge_relationships")
        result = self.b_svc.receive_public_bundle(peer["id"], self.a_id, pkg)
        self.assertIn(result["status"],
                      ("accepted_quarantine", "valid_with_warnings"))
        after_k = self._count(self.b_svc, "knowledge_assets")
        after_r = self._count(self.b_svc, "knowledge_relationships")
        self.assertEqual(before_k, after_k)
        self.assertEqual(before_r, after_r)

    def test_transport_import_rejects_bad_peer(self):
        from chaosmind.collab.errors import NotFoundError, ValidationError
        with self.assertRaises(NotFoundError):
            self.b_svc.receive_public_bundle("missing", self.a_id, {})
        peer = self._peer_for_a_on_b()
        with self.assertRaises(ValidationError):
            self.b_svc.receive_public_bundle(peer["id"], self.b_id, {})
        unknown_peer = [p for p in self.b_svc.list_federation_peers(self.b_actor)["peers"]
                        if p["installation_id"] != self.a_id]
        self.assertEqual(len(unknown_peer), 0)

    def test_transport_import_tampered_body_rejected(self):
        from chaosmind.collab.errors import ValidationError
        pkg = self.a_svc.export_federation_knowledge(
            self.a_actor, self.knowledge_id, self.b_id)
        pkg["knowledge"]["title"] = "Tampered"
        peer = self._peer_for_a_on_b()
        before_k = self._count(self.b_svc, "knowledge_assets")
        with self.assertRaises(ValidationError):
            self.b_svc.receive_public_bundle(peer["id"], self.a_id, pkg)
        after_k = self._count(self.b_svc, "knowledge_assets")
        self.assertEqual(before_k, after_k)

    def test_transport_import_imported_by_system(self):
        from chaosmind.collab.errors import ForbiddenError, UnauthorizedError
        import json as _json
        pkg = self.a_svc.export_federation_knowledge(
            self.a_actor, self.knowledge_id, self.b_id)
        peer = self._peer_for_a_on_b()
        self.b_svc.receive_public_bundle(peer["id"], self.a_id, pkg)
        conn = self.b_svc.db.connect()
        row = conn.execute(
            "SELECT imported_by, inspection_json FROM federation_import_records "
            "ORDER BY created_at DESC LIMIT 1").fetchone()
        self.assertEqual(row["imported_by"],
                         "system:federation-transport")
        insp = _json.loads(row["inspection_json"])
        self.assertEqual(insp.get("sender_peer_id"), peer["id"])
        with self.assertRaises((ForbiddenError, UnauthorizedError)):
            self.b_svc.list_quarantine_pending("system:federation-transport")

    def test_transport_import_duplicate_idempotent(self):
        import glob
        import os
        pkg = self.a_svc.export_federation_knowledge(
            self.a_actor, self.knowledge_id, self.b_id)
        peer = self._peer_for_a_on_b()
        result1 = self.b_svc.receive_public_bundle(peer["id"], self.a_id, pkg)
        self.assertIn(result1["status"],
                      ("accepted_quarantine", "valid_with_warnings"))
        root = None
        if getattr(self.b_svc, "storage", None) is not None:
            root = self.b_svc.storage.root
        if root is None:
            root = os.path.dirname(os.path.abspath(self.b_svc.db.path))
        qroot = os.path.join(root, "federation_quarantine")
        files_before = len(glob.glob(os.path.join(qroot, "*.json")))
        result2 = self.b_svc.receive_public_bundle(peer["id"], self.a_id, pkg)
        self.assertEqual(result2.get("package_id"),
                         result1.get("package_id"))
        files_after = len(glob.glob(os.path.join(qroot, "*.json")))
        self.assertEqual(files_before, files_after)

    def test_transport_import_admin_approve(self):
        from chaosmind.collab.api import PlatformAPI
        pkg = self.a_svc.export_federation_knowledge(
            self.a_actor, self.knowledge_id, self.b_id)
        peer = self._peer_for_a_on_b()
        result = self.b_svc.receive_public_bundle(peer["id"], self.a_id, pkg)
        self.assertIn(result["status"],
                      ("accepted_quarantine", "valid_with_warnings"))
        # 1. list_quarantine_pending shows the queued import
        lst = self.b_svc.list_quarantine_pending(self.b_actor)
        self.assertTrue(any(
            r.get("status") == "ready_for_review" for r in lst["imports"]))
        conn = self.b_svc.db.connect()
        row = conn.execute(
            "SELECT id FROM federation_import_records "
            "WHERE status = 'ready_for_review' ORDER BY imported_at LIMIT 1"
        ).fetchone()
        import_id = row["id"]
        conn.commit()
        # create a project owned by the admin actor
        proj = self.b_svc.create_project(
            self.b_actor, "P1", visibility="public")
        # 2. admin approve via API route, with the project reference
        admin_login = self.b_svc.login("admin", "password123")
        api = PlatformAPI(self.b_svc)
        st, _, _ = api.dispatch(
            "POST",
            "/api/federation/imports/" + import_id + "/approve"
            "?target_project_reference=" + proj["id"],
            headers={"Authorization": "Bearer " + admin_login["token"]})
        self.assertEqual(st, 200)
        # 3. record status is "approved"
        conn = self.b_svc.db.connect()
        rec = conn.execute(
            "SELECT status, approved_by FROM federation_import_records "
            "WHERE id = ?", (import_id,)).fetchone()
        self.assertEqual(rec["status"], "approved")
        # knowledge row exists in that project
        kcount = conn.execute(
            "SELECT COUNT(*) AS c FROM knowledge_assets "
            "WHERE source_project_id = ?",
            (proj["id"],)).fetchone()["c"]
        conn.commit()
        self.assertGreater(kcount, 0)
        # 4. audit row for the approve, actor is the real admin
        arow = conn.execute(
            "SELECT actor_id, event_type FROM federation_import_audit_events "
            "WHERE import_record_id = ? AND event_type = 'federation_import_approved'",
            (import_id,)).fetchone()
        self.assertIsNotNone(arow)
        self.assertEqual(arow["actor_id"], admin_login["user"]["id"])
        # 5. non-admin cannot approve a second queued import
        project2 = self.a_svc.create_project(
            self.a_actor, "P2", visibility="public")
        knowledge2 = self.a_svc.publish_knowledge(
            self.a_actor, project2["id"], "domain_knowledge", "Shared2",
            content_text="content2", visibility="public")
        pkg2 = self.a_svc.export_federation_knowledge(
            self.a_actor, knowledge2["id"], self.b_id)
        res2 = self.b_svc.receive_public_bundle(
            peer["id"], self.a_id, pkg2)
        conn = self.b_svc.db.connect()
        row2 = conn.execute(
            "SELECT id FROM federation_import_records "
            "WHERE status = 'ready_for_review' "
            "ORDER BY imported_at DESC LIMIT 1").fetchone()
        import_id2 = row2["id"]
        conn.commit()
        reg2 = self.b_svc.register(
            "user2", "user2@example.com", "password123")
        st2, _, _ = api.dispatch(
            "POST", "/api/federation/imports/" + import_id2 + "/approve",
            headers={"Authorization": "Bearer " + reg2["token"]})
        self.assertNotEqual(st2, 200)
        rec2 = conn.execute(
            "SELECT status FROM federation_import_records "
            "WHERE id = ?", (import_id2,)).fetchone()
        self.assertEqual(rec2["status"], "ready_for_review")
        # refusal: admin approve without project reference
        st3, _, _ = api.dispatch(
            "POST", "/api/federation/imports/" + import_id2 + "/approve",
            headers={"Authorization": "Bearer " + admin_login["token"]})
        self.assertTrue(400 <= st3 < 500)
        rec3 = conn.execute(
            "SELECT status FROM federation_import_records "
            "WHERE id = ?", (import_id2,)).fetchone()
        self.assertEqual(rec3["status"], "ready_for_review")

    def test_list_quarantine_pending(self):
        from chaosmind.collab.errors import ForbiddenError
        pkg = self.a_svc.export_federation_knowledge(
            self.a_actor, self.knowledge_id, self.b_id)
        report = self.b_svc.submit_federation_import(self.b_actor, pkg)
        imports = self.b_svc.list_federation_imports(self.b_actor)["imports"]
        if imports and imports[0]["status"] == "ready_for_review":
            result = self.b_svc.list_quarantine_pending(self.b_actor)
            self.assertEqual(len(result["imports"]), 1)
            self.assertEqual(result["imports"][0]["package_id"], pkg["package_id"])
        reg2 = self.b_svc.register("other", "other@example.com", "password123")
        other_actor = reg2["user"]["id"]
        with self.assertRaises(ForbiddenError):
            self.b_svc.list_quarantine_pending(other_actor)
