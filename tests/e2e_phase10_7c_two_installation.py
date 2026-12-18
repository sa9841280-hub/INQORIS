"""Phase 10.7C two-installation E2E."""

from __future__ import annotations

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

        public = svc_b.create_project(actor_b, "Public Project B", "d",
                                       visibility="public")
        private = svc_b.create_project(actor_b, "Private Project B", "d",
                                        visibility="private")

        peer_id_on_a = None
        for peer in svc_a.list_federation_peers(actor_a)["peers"]:
            if peer["installation_id"] == identity_b["installation_id"]:
                peer_id_on_a = peer["id"]
        assert peer_id_on_a is not None

        api = httpd_a.api
        st, _, body = api.dispatch(
            "GET",
            f"/api/federation/peers/{peer_id_on_a}/discovery",
            headers={"Authorization": "Bearer " + reg_a["token"]})
        assert st == 200, body
        payload = json.loads(body.decode("utf-8"))
        titles = [item["title"] for item in payload["items"]]
        assert "Public Project B" in titles, titles
        assert "Private Project B" not in titles, titles

        events_a = svc_a.list_federation_trust_events(actor_a, limit=100)
        rows_a = events_a["events"] if isinstance(events_a, dict) else events_a
        assert any(row["event_type"] == "transport_response" for row in rows_a)
        events_b = svc_b.list_federation_trust_events(actor_b, limit=100)
        rows_b = events_b["events"] if isinstance(events_b, dict) else events_b
        assert any(row["event_type"] == "transport_request" for row in rows_b)

        print("E2E_OK items=%d" % len(payload["items"]))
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
    return 1


if __name__ == "__main__":
    sys.exit(main())
