"""Phase 10.7D two-installation E2E (transport import flow)."""

from __future__ import annotations

import glob
import json
import os
import sys
import tempfile
import threading


def main() -> int:
    os.environ["CHAOSMIND_FEDERATION_TRANSPORT_ENABLED"] = "1"
    os.environ["CHAOSMIND_FEDERATION_TRANSPORT_HOST"] = "127.0.0.1"
    os.environ["CHAOSMIND_FEDERATION_TRANSPORT_PORT"] = "0"
    os.environ["CHAOSMIND_FEDERATION_ALLOW_LOOPBACK"] = "1"

    tmp_a = tempfile.TemporaryDirectory(prefix="e2e_a_")
    tmp_b = tempfile.TemporaryDirectory(prefix="e2e_b_")
    servers = []
    try:
        from chaosmind.collab.server import create_server

        httpd_a, svc_a = create_server(
            os.path.join(tmp_a.name, "a.db"),
            storage_dir=os.path.join(tmp_a.name, "uploads"),
            host="127.0.0.1", port=0)
        httpd_b, svc_b = create_server(
            os.path.join(tmp_b.name, "b.db"),
            storage_dir=os.path.join(tmp_b.name, "uploads"),
            host="127.0.0.1", port=0)
        threads = []
        for httpd in (httpd_a, httpd_b):
            ts = getattr(httpd, "transport_server", None)
            if ts is not None:
                t = threading.Thread(target=ts.serve_forever, daemon=True)
                t.start()
                threads.append((ts, t))
                servers.append(ts)

        reg_a = svc_a.register("user", "a@example.com", "password123")
        reg_b = svc_b.register("user", "b@example.com", "password123")
        actor_a = reg_a["user"]["id"]
        actor_b = reg_b["user"]["id"]
        identity_a = svc_a.get_federation_identity(actor_a)
        identity_b = svc_b.get_federation_identity(actor_b)

        port_a = httpd_a.transport_server.server_address[1]
        port_b = httpd_b.transport_server.server_address[1]

        peer_b_on_a = svc_a.register_federation_peer(
            actor_a, identity_b["installation_id"],
            identity_b["public_key"],
            endpoint=f"http://127.0.0.1:{port_b}")
        svc_a.approve_federation_peer(actor_a, peer_b_on_a["id"])
        peer_a_on_b = svc_b.register_federation_peer(
            actor_b, identity_a["installation_id"],
            identity_a["public_key"],
            endpoint=f"http://127.0.0.1:{port_a}")
        svc_b.approve_federation_peer(actor_b, peer_a_on_b["id"])

        peer_id_on_a = None
        for peer in svc_a.list_federation_peers(actor_a)["peers"]:
            if peer["installation_id"] == identity_b["installation_id"]:
                peer_id_on_a = peer["id"]
        peer_id_on_b = None
        for peer in svc_b.list_federation_peers(actor_b)["peers"]:
            if peer["installation_id"] == identity_a["installation_id"]:
                peer_id_on_b = peer["id"]
        assert peer_id_on_a is not None, "peer on A for B missing"
        assert peer_id_on_b is not None, "peer on B for A missing"

        proj_b = svc_b.create_project(
            actor_b, "Public Project B", "d", visibility="public")
        knowledge = svc_b.publish_knowledge(
            actor_b, proj_b["id"], "domain_knowledge", "Shared B",
            content_text="content", visibility="public")

        api = httpd_a.api
        st, _, body = api.dispatch(
            "GET",
            f"/api/federation/peers/{peer_id_on_a}/export",
            headers={"Authorization": "Bearer " + reg_a["token"]})
        assert st == 200, (st, body)
        payload = json.loads(body.decode("utf-8"))
        assert "packages" in payload and payload["packages"], payload
        bundle = payload["packages"][0]
        assert "package_id" in bundle, bundle

        fetched = svc_a.fetch_peer_export(actor_a, peer_id_on_a)
        assert isinstance(fetched, dict) and fetched.get("packages"), fetched
        bundle = fetched["packages"][0]
        assert "package_id" in bundle, bundle

        # trust-event leak check on the exporting installation (B)
        found_export_ev = False
        for svc_t in (svc_a, svc_b):
            conn_t = svc_t.db.connect()
            evs = conn_t.execute(
                "SELECT details_json FROM federation_trust_events "
                "WHERE event_type = 'transport_request'").fetchall()
            for r in evs:
                d = json.loads(r[0])
                if d.get("method") == "export" and d.get("action") == "export":
                    found_export_ev = True
                for k in ("package", "bundle", "content", "body", "payload"):
                    assert not d.get(k), (k, d)
                for v in d.values():
                    if isinstance(v, str):
                        assert "password" not in v and "token" not in v, v
            conn_t.commit()
        assert found_export_ev

        result = svc_a.receive_public_bundle(
            peer_id_on_a, identity_b["installation_id"], bundle)
        assert result["status"] in (
            "accepted_quarantine", "valid_with_warnings"), result

        conn = svc_a.db.connect()
        row = conn.execute(
            "SELECT * FROM federation_import_records "
            "WHERE package_id = ?", (bundle["package_id"],)).fetchone()
        assert row is not None, "no import record on B"
        assert row["status"] == "ready_for_review", dict(row)
        assert row["imported_by"] == "system:federation-transport", row["imported_by"]
        insp = json.loads(row["inspection_json"])
        assert insp.get("sender_peer_id") == peer_id_on_a, insp
        qroot = os.path.join(tmp_a.name, "uploads", "federation_quarantine")
        files = glob.glob(os.path.join(qroot, "*.json"))
        assert any(bundle["package_id"] + ".json" in f for f in files), files
        kcount = conn.execute(
            "SELECT COUNT(*) AS c FROM knowledge_assets").fetchone()["c"]
        conn.commit()
        assert kcount == 0, kcount

        # a. list_quarantine_pending shows the import
        lst = svc_a.list_quarantine_pending(actor_a)
        listed = [r.get("package_id") for r in lst["imports"]]
        assert bundle["package_id"] in listed, lst
        import_id = row["id"]
        # b. approve via API route with a target project reference
        proj = svc_a.create_project(
            actor_a, "Target Project A", "d", visibility="public")
        api_a = httpd_a.api
        st, _, _ = api_a.dispatch(
            "POST",
            "/api/federation/imports/" + import_id + "/approve"
            "?target_project_reference=" + proj["id"],
            headers={"Authorization": "Bearer " + reg_a["token"]})
        assert st == 200, (st, _)
        # c. knowledge row exists in that project
        kcount2 = conn.execute(
            "SELECT COUNT(*) AS c FROM knowledge_assets "
            "WHERE source_project_id = ?",
            (proj["id"],)).fetchone()["c"]
        conn.commit()
        assert kcount2 > 0, kcount2
        # d. audit row for the approve, actor is the real admin
        arow = conn.execute(
            "SELECT actor_id, event_type FROM federation_import_audit_events "
            "WHERE import_record_id = ? AND event_type = 'federation_import_approved'",
            (import_id,)).fetchone()
        assert arow is not None
        assert arow["actor_id"] == actor_a, arow

        print("E2E_OK")
        return 0
    finally:
        for ts in servers:
            try:
                ts.shutdown()
            except Exception:
                pass
        for ts, t in threads:
            try:
                t.join(timeout=2)
            except Exception:
                pass
        for ts in servers:
            try:
                ts.server_close()
            except Exception:
                pass
        try:
            httpd_a.server_close()
            httpd_b.server_close()
        except Exception:
            pass
        try:
            svc_a.close()
            svc_b.close()
        except Exception:
            pass
        tmp_a.cleanup()
        tmp_b.cleanup()


if __name__ == "__main__":
    sys.exit(main())
