"""Phase 19.5.31 real investigation findings route tests (Round 56)."""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.service import PlatformService


def _call(api: PlatformAPI, method: str, path: str, token: str | None = None,
          data: dict | None = None):
    headers = {}
    body = b""
    if token:
        headers["Authorization"] = "Bearer " + token
    if data is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(data).encode("utf-8")
    return api.dispatch(method, path, headers=headers, body=body)


class InvestigationFindingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-31-findings-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.svc = PlatformService(
            db_path=os.path.join(self.tmp.name, "platform.db"),
            storage_dir=os.path.join(self.tmp.name, "uploads"),
        )
        self.addCleanup(self.svc.close)
        self.api = PlatformAPI(self.svc)

        owner = self.svc.register("owner", "owner@example.com", "strong-pw-123")
        viewer = self.svc.register("viewer", "viewer@example.com", "strong-pw-123")
        outsider = self.svc.register("outsider", "outsider@example.com", "strong-pw-123")
        self.owner_tok = owner["token"]
        self.viewer_tok = viewer["token"]
        self.outsider_tok = outsider["token"]

        proj = self.svc.create_project(
            owner["user"]["id"], "Private Investigation Project",
            visibility="private",
        )
        self.project_id = proj["id"]
        with self.svc.db.transaction() as conn:
            conn.execute(
                "INSERT INTO project_members "
                "(project_id, user_id, role, added_by, joined_at) "
                "VALUES (?, ?, 'viewer', ?, '2026-01-01T00:00:00Z')",
                (self.project_id, viewer["user"]["id"], owner["user"]["id"]),
            )
        st, _h, body = _call(
            self.api, "POST",
            "/api/v1/projects/%s/investigations" % self.project_id,
            token=self.owner_tok,
            data={"domain": "software_debugging", "seed": 1},
        )
        self.assertEqual(201, st, body)
        self.inv = json.loads(body)
        self.inv_id = self.inv["id"]
        self.path = "/api/v1/investigations/%s/findings" % self.inv_id

    def test_01_happy_path_returns_real_findings_from_stored_run(self):
        st, _h, body = _call(self.api, "GET", self.path, token=self.owner_tok)
        self.assertEqual(200, st, body)
        data = json.loads(body)
        self.assertEqual(data["investigation_id"], self.inv_id)
        self.assertEqual(data["project_id"], self.project_id)
        self.assertEqual(data["domain"], "software_debugging")
        self.assertEqual(data["count"], len(data["findings"]))
        self.assertGreaterEqual(data["count"], 1)

        # Must match the actual stored domain run output (not a stub echo).
        expected_best = self.inv["result"]["final"]["best"]
        best_findings = [
            f for f in data["findings"] if f["finding_type"] == "best_candidate"
        ]
        self.assertEqual(len(best_findings), 1)
        self.assertEqual(best_findings[0]["candidate_id"], expected_best["candidate_id"])
        self.assertEqual(best_findings[0]["objective"], expected_best["objective"])
        self.assertEqual(best_findings[0]["feasible"], bool(expected_best["feasible"]))
        self.assertEqual(data["provenance"]["source"], "investigation_record")
        self.assertEqual(data["provenance"]["investigation_id"], self.inv_id)

        # Tradeoffs from the run are also surfaced as real finding items.
        tradeoff_findings = [
            f for f in data["findings"] if f["finding_type"] == "tradeoff"
        ]
        self.assertEqual(
            [f["summary"] for f in tradeoff_findings],
            [str(t) for t in self.inv["result"]["final"].get("tradeoffs") or []],
        )

        # A project viewer can also read the findings.
        vst, _h, vbody = _call(self.api, "GET", self.path, token=self.viewer_tok)
        self.assertEqual(200, vst, vbody)
        self.assertEqual(json.loads(vbody)["count"], data["count"])

    def test_02_outsider_cannot_read_private_investigation_findings(self):
        st, _h, body = _call(self.api, "GET", self.path, token=self.outsider_tok)
        self.assertEqual(404, st, body)

    def test_03_unauthenticated_request_is_rejected(self):
        st, _h, body = _call(self.api, "GET", self.path)
        self.assertEqual(401, st, body)

    def test_04_other_two_write_routes_remain_capability_unavailable(self):
        for path in (
            "/api/v1/investigations/%s/evidence" % self.inv_id,
            "/api/v1/investigations/%s/findings" % self.inv_id,
        ):
            st, _h, body = _call(
                self.api, "POST", path,
                token=self.owner_tok, data={"summary": "manual"},
            )
            self.assertEqual(422, st, body)
            self.assertEqual(json.loads(body)["error"]["code"],
                             "capability_unavailable")


if __name__ == "__main__":
    unittest.main()
