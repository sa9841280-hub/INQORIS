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

    def test_04_manual_evidence_and_findings_roundtrip_and_persist_restart(self):
        ev_path = "/api/v1/investigations/%s/evidence" % self.inv_id
        fd_path = "/api/v1/investigations/%s/findings" % self.inv_id

        # Auth and permission checks on both POST routes.
        for path in (ev_path, fd_path):
            st, _h, _b = _call(self.api, "POST", path, data={"summary": "x"})
            self.assertEqual(401, st)
            st, _h, _b = _call(self.api, "POST", path, token=self.outsider_tok,
                               data={"summary": "x"})
            self.assertEqual(404, st)
            st, _h, _b = _call(self.api, "POST", path, token=self.viewer_tok,
                               data={"summary": "x"})
            self.assertEqual(403, st)

        # Validation rejects bad bodies with 400 validation_error.
        for bad_ev in ({}, {"summary": "   "}, {"summary": "ok", "detail": ["not-obj"]}):
            st, _h, body = _call(self.api, "POST", ev_path, token=self.owner_tok,
                                 data=bad_ev)
            self.assertEqual(400, st, body)
        for bad_fd in (
            {},
            {"summary": "ok", "severity": "extreme"},
            {"summary": "ok", "evidence_refs": "not-a-list"},
            {"summary": "ok", "detail": "not-an-object"},
        ):
            st, _h, body = _call(self.api, "POST", fd_path, token=self.owner_tok,
                                 data=bad_fd)
            self.assertEqual(400, st, body)

        # Write real manual evidence and read back via GET /evidence.
        st, _h, body = _call(
            self.api, "POST", ev_path, token=self.owner_tok,
            data={
                "summary": "Captured stack trace from repro",
                "evidence_type": "log",
                "source_ref": "logs/repro.txt",
                "detail": {"line": 42},
            },
        )
        self.assertEqual(201, st, body)
        ev = json.loads(body)
        self.assertEqual(ev["source"], "manual")
        self.assertEqual(ev["evidence_type"], "log")
        self.assertEqual(ev["source_ref"], "logs/repro.txt")

        # Write real manual finding referencing the evidence entry.
        st, _h, body = _call(
            self.api, "POST", fd_path, token=self.owner_tok,
            data={
                "summary": "Null guard missing before dereference",
                "finding_type": "defect",
                "severity": "HIGH",
                "evidence_refs": [ev["id"]],
                "detail": {"file": "app.py"},
            },
        )
        self.assertEqual(201, st, body)
        fd = json.loads(body)
        self.assertEqual(fd["source"], "manual")
        self.assertEqual(fd["severity"], "high")
        self.assertEqual(fd["evidence_refs"], [ev["id"]])

        # Close and reopen PlatformService to prove durability across restart.
        db_path = os.path.join(self.tmp.name, "platform.db")
        storage_dir = os.path.join(self.tmp.name, "uploads")
        self.svc.close()
        svc2 = PlatformService(db_path=db_path, storage_dir=storage_dir)
        self.addCleanup(svc2.close)
        api2 = PlatformAPI(svc2)

        st, _h, ebody = _call(api2, "GET", ev_path, token=self.viewer_tok)
        self.assertEqual(200, st, ebody)
        edata = json.loads(ebody)
        self.assertEqual(edata["manual_evidence_count"], 1)
        self.assertEqual(edata["manual_evidence"][0]["id"], ev["id"])
        self.assertEqual(edata["manual_evidence"][0]["summary"],
                         "Captured stack trace from repro")
        self.assertEqual(edata["manual_evidence"][0]["source"], "manual")

        st, _h, fbody = _call(api2, "GET", fd_path, token=self.viewer_tok)
        self.assertEqual(200, st, fbody)
        fdata = json.loads(fbody)
        self.assertEqual(fdata["manual_count"], 1)
        self.assertEqual(fdata["count"], len(fdata["findings"]))
        sources = {f["source"] for f in fdata["findings"]}
        self.assertIn("investigation_record", sources)
        self.assertIn("manual", sources)
        manual_items = [f for f in fdata["findings"] if f["source"] == "manual"]
        self.assertEqual(len(manual_items), 1)
        self.assertEqual(manual_items[0]["id"], fd["id"])
        self.assertEqual(manual_items[0]["summary"],
                         "Null guard missing before dereference")
        self.assertEqual(manual_items[0]["severity"], "high")
        self.assertEqual(manual_items[0]["evidence_refs"], [ev["id"]])


if __name__ == "__main__":
    unittest.main()
