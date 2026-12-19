"""Phase 4 tests: global knowledge and contribution ecosystem."""

from __future__ import annotations

import json
import os
import tempfile
import unittest

from chaosmind.collab.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
    VersionConflictError,
)
from chaosmind.collab.service import PlatformService
from chaosmind.collab.api import PlatformAPI


class Phase4TestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.now = [1_700_000_000.0]
        self.svc = PlatformService(
            db_path=self.db_path,
            storage_dir=self.storage_dir,
            clock=lambda: self.now[0],
            session_ttl_seconds=3600,
            invitation_ttl_seconds=600,
            max_upload_bytes=2048,
        )
        self.api = PlatformAPI(self.svc)

    def tearDown(self):
        try:
            self.svc.close()
        finally:
            self.tmp.cleanup()

    def reg(self, username, password="password123"):
        email = username + "@example.com"
        data = self.svc.register(username, email, password)
        return {"id": data["user"]["id"], "username": username, "email": email,
                "token": data["token"]}

    def call(self, method, path, token=None, body=None):
        hdrs = {}
        if token:
            hdrs["Authorization"] = "Bearer " + token
        payload = json.dumps(body).encode("utf-8") if body is not None else b""
        status, resp_headers, out = self.api.dispatch(method, path, headers=hdrs, body=payload)
        ctype = resp_headers.get("Content-Type", "")
        body_out = json.loads(out.decode("utf-8")) if (ctype.startswith("application/json") and out) else out
        return status, body_out, resp_headers

    def join_project(self, project_id, inviter_id, user, role="contributor"):
        inv = self.svc.invite_project_member(inviter_id, project_id, user["email"], role)
        return self.svc.accept_invitation(user["id"], inv["token"])

    def test_schema_version_3(self):
        self.assertEqual(self.svc.db.schema_version(), 17)

    def test_contribution_workflow(self):
        owner = self.reg("owner")
        contributor = self.reg("contributor")
        maintainer2 = self.reg("maint2")
        project = self.svc.create_project(owner["id"], "Public Proj", visibility="public")
        self.join_project(project["id"], owner["id"], maintainer2, "admin")
        art = self.svc.create_artifact(owner["id"], project["id"], "document", "Spec",
                                       content_text="original text", metadata={"v": 1})
        # contributor (external) submits contribution
        contrib = self.svc.create_contribution(
            contributor["id"], project["id"], "artifact", art["id"],
            "Improve spec", description="add detail", evidence="lab note",
            proposed_title="Spec v2", proposed_content_text="original text\nmore",
            proposed_metadata={"v": 2}, base_version=1)
        self.assertEqual(contrib["status"], "open")
        self.assertEqual(contrib["author"]["id"], contributor["id"])
        # maintainer gets notification
        notifs = self.svc.list_notifications(owner["id"])["notifications"]
        self.assertTrue(any("contribution" in (n["kind"] + n["message"]).lower() for n in notifs))
        # maintainer requests changes
        decided = self.svc.decide_contribution(owner["id"], contrib["id"], "request_changes",
                                               comment="please clarify")
        self.assertEqual(decided["status"], "changes_requested")
        # contributor revises
        revised = self.svc.revise_contribution(contributor["id"], contrib["id"],
                                               evidence="clarified", change_message="rev2")
        self.assertEqual(revised["status"], "open")
        self.assertEqual(revised["current_revision"], 2)
        # maintainer approves
        approved = self.svc.decide_contribution(owner["id"], contrib["id"], "approve",
                                                comment="ok")
        self.assertEqual(approved["status"], "approved")
        self.assertIsNotNone(approved["accepted_version"])
        # artifact updated with contributor attribution as author of new version
        updated_art = self.svc.get_artifact(owner["id"], art["id"])
        self.assertEqual(updated_art["current_version"], 2)
        self.assertEqual(updated_art["current"]["author"]["id"], contributor["id"])
        self.assertIn("accepted contribution", updated_art["current"]["change_message"])
        # attribution preserved: original version 1 still authored by owner
        versions = self.svc.list_artifact_versions(owner["id"], art["id"])["versions"]
        v1 = [v for v in versions if v["version"] == 1][0]
        self.assertEqual(v1["author"]["id"], owner["id"])
        # contributor notified
        cnotifs = self.svc.list_notifications(contributor["id"])["notifications"]
        self.assertTrue(any("accepted" in n["message"].lower() for n in cnotifs))

    def test_contribution_reject_and_withdraw(self):
        owner = self.reg("owner")
        contributor = self.reg("contributor")
        project = self.svc.create_project(owner["id"], "Public Proj", visibility="public")
        art = self.svc.create_artifact(owner["id"], project["id"], "document", "Spec",
                                       content_text="text")
        c1 = self.svc.create_contribution(contributor["id"], project["id"], "artifact", art["id"],
                                          "Bad idea", proposed_content_text="x", base_version=1)
        rejected = self.svc.decide_contribution(owner["id"], c1["id"], "reject", comment="no")
        self.assertEqual(rejected["status"], "rejected")
        # cannot revise rejected
        with self.assertRaises(ConflictError):
            self.svc.revise_contribution(contributor["id"], c1["id"], title="x")
        # withdraw flow
        c2 = self.svc.create_contribution(contributor["id"], project["id"], "artifact", art["id"],
                                          "Withdraw me", proposed_content_text="y", base_version=1)
        self.svc.withdraw_contribution(contributor["id"], c2["id"])
        w = self.svc.get_contribution(contributor["id"], c2["id"])
        self.assertEqual(w["status"], "withdrawn")
        # unauthorized decide
        with self.assertRaises(ForbiddenError):
            self.svc.decide_contribution(contributor["id"], c1["id"], "approve")

    def test_contribution_version_conflict(self):
        owner = self.reg("owner")
        contributor = self.reg("contributor")
        project = self.svc.create_project(owner["id"], "Public Proj", visibility="public")
        art = self.svc.create_artifact(owner["id"], project["id"], "document", "Spec",
                                       content_text="v1")
        # owner updates artifact to v2
        self.svc.update_artifact(owner["id"], art["id"], 1, content_text="v2")
        # contributor submits based on stale base 1
        contrib = self.svc.create_contribution(contributor["id"], project["id"], "artifact", art["id"],
                                               "Update", proposed_content_text="v3", base_version=1)
        # approval should raise version conflict
        with self.assertRaises(VersionConflictError):
            self.svc.decide_contribution(owner["id"], contrib["id"], "approve")

    def test_contribution_private_project_access(self):
        owner = self.reg("owner")
        outsider = self.reg("outsider")
        project = self.svc.create_project(owner["id"], "Private Proj", visibility="private")
        art = self.svc.create_artifact(owner["id"], project["id"], "document", "Spec",
                                       content_text="secret")
        # outsider cannot view/contribute
        with self.assertRaises(NotFoundError):
            self.svc.create_contribution(outsider["id"], project["id"], "artifact", art["id"],
                                        "x", proposed_content_text="y")
        # anonymous cannot
        with self.assertRaises(NotFoundError):
            self.svc.list_contributions(None, project["id"])

    def test_fork_project_and_lineage(self):
        owner = self.reg("owner")
        forker = self.reg("forker")
        project = self.svc.create_project(owner["id"], "Original", visibility="public",
                                         category="Science", tags=["a"])
        art = self.svc.create_artifact(owner["id"], project["id"], "document", "Note",
                                       content_text="hello", metadata={"k": 1})
        # fork
        forked = self.svc.fork_project(forker["id"], project["id"], name="Forked",
                                       visibility="private")
        self.assertEqual(forked["forked_from_project_id"], project["id"])
        self.assertNotEqual(forked["id"], project["id"])
        self.assertEqual(forked["owner"]["id"] if "owner" in forked else None, forker["id"])
        # lineage
        lin = self.svc.get_project_lineage(forker["id"], forked["id"])
        self.assertIsNotNone(lin["source"])
        self.assertEqual(lin["source"]["id"], project["id"])
        self.assertEqual(lin["forked_by"]["id"], forker["id"])
        # artifact copied
        arts = self.svc.list_artifacts(forker["id"], forked["id"])["artifacts"]
        self.assertEqual(len(arts), 1)
        self.assertEqual(arts[0]["title"], "Note")
        copied = self.svc.get_artifact(forker["id"], arts[0]["id"])
        self.assertEqual(copied["current"]["content_text"], "hello")
        # independent: modify fork artifact doesn't affect original
        self.svc.update_artifact(forker["id"], arts[0]["id"], 1, content_text="fork changed")
        orig_art = self.svc.get_artifact(owner["id"], art["id"])
        self.assertEqual(orig_art["current"]["content_text"], "hello")
        # original project lineage shows derived
        lin2 = self.svc.get_project_lineage(owner["id"], project["id"])
        self.assertEqual(len(lin2["derived"]), 1)
        self.assertEqual(lin2["derived"][0]["id"], forked["id"])
        # private source cannot be forked
        priv = self.svc.create_project(owner["id"], "Private", visibility="private")
        with self.assertRaises(ForbiddenError):
            self.svc.fork_project(forker["id"], priv["id"])

    def test_fork_file_copy(self):
        owner = self.reg("owner")
        forker = self.reg("forker")
        project = self.svc.create_project(owner["id"], "Original", visibility="public")
        art = self.svc.create_artifact(owner["id"], project["id"], "file", "File",
                                       filename="a.txt", content_bytes=b"filedata")
        forked = self.svc.fork_project(forker["id"], project["id"])
        arts = self.svc.list_artifacts(forker["id"], forked["id"])["artifacts"]
        self.assertEqual(len(arts), 1)
        copied = self.svc.get_artifact(forker["id"], arts[0]["id"])
        fid = copied["current"]["file"]["id"]
        downloaded = self.svc.download_file(forker["id"], fid)
        self.assertEqual(downloaded["content"], b"filedata")

    def test_knowledge_publish_and_discovery(self):
        owner = self.reg("owner")
        contributor = self.reg("contributor")
        project = self.svc.create_project(owner["id"], "Public Proj", visibility="public")
        art = self.svc.create_artifact(owner["id"], project["id"], "document", "Finding",
                                       content_text="result data", metadata={"x": 1})
        inv = self.svc.run_investigation(owner["id"], project["id"], "software_debugging_generic",
                                         seed=1, n_candidates=10)
        # publish knowledge from artifact
        asset = self.svc.publish_knowledge(
            owner["id"], project["id"], "research_finding", "Finding 1",
            description="a finding", content_text="result data",
            source_artifact_id=art["id"], source_version=1,
            validation_status="experimentally_evaluated", ai_generated=False,
            metadata={"source": "lab"})
        self.assertEqual(asset["validation_status"], "experimentally_evaluated")
        self.assertFalse(asset["ai_generated"])
        # publish from investigation
        k2 = self.svc.publish_knowledge(
            owner["id"], project["id"], "investigation_report", "Report",
            content_text="report", source_investigation_id=inv["id"],
            validation_status="human_authored", ai_generated=False)
        self.assertIsNotNone(k2["id"])
        # AI-generated cannot be marked evaluated
        with self.assertRaises(ValidationError):
            self.svc.publish_knowledge(owner["id"], project["id"], "research_finding",
                                       "AI claim", content_text="x",
                                       validation_status="experimentally_evaluated",
                                       ai_generated=True)
        # public discovery
        listed = self.svc.list_knowledge(q="Finding")
        self.assertEqual(len(listed["assets"]), 1)
        self.assertEqual(listed["assets"][0]["id"], asset["id"])
        # project-scoped listing
        proj_list = self.svc.list_knowledge(source_project=project["id"])
        self.assertEqual(proj_list["total"], 2)
        # get
        got = self.svc.get_knowledge(None, asset["id"])
        self.assertEqual(got["title"], "Finding 1")
        # update validation status
        upd = self.svc.update_knowledge(owner["id"], asset["id"],
                                        validation_status="independently_validated")
        self.assertEqual(upd["validation_status"], "independently_validated")
        # private project knowledge not public
        priv = self.svc.create_project(owner["id"], "Private", visibility="private")
        with self.assertRaises(ValidationError):
            self.svc.publish_knowledge(owner["id"], priv["id"], "other", "Secret",
                                       visibility="public")

    def test_knowledge_reuse_in_investigation(self):
        owner = self.reg("owner")
        project = self.svc.create_project(owner["id"], "Public Proj", visibility="public")
        asset = self.svc.publish_knowledge(owner["id"], project["id"], "domain_knowledge",
                                          "Knowledge", content_text="fact",
                                          validation_status="human_authored")
        inv = self.svc.run_investigation(owner["id"], project["id"],
                                         "software_debugging_generic", seed=1,
                                         n_candidates=5,
                                         knowledge_asset_ids=[asset["id"]])
        self.assertIn(asset["id"], inv["config"]["knowledge_asset_ids"])
        # invalid knowledge asset rejected
        with self.assertRaises(NotFoundError):
            self.svc.run_investigation(owner["id"], project["id"],
                                       "software_debugging_generic", seed=1,
                                       knowledge_asset_ids=["nope"])

    def test_discovery_sort_and_counts(self):
        owner = self.reg("owner")
        p1 = self.svc.create_project(owner["id"], "Alpha", visibility="public", category="Eng")
        p2 = self.svc.create_project(owner["id"], "Beta", visibility="public", category="Eng")
        self.svc.create_artifact(owner["id"], p1["id"], "document", "a", content_text="x")
        res = self.svc.discover_projects(sort="recent")
        self.assertEqual(len(res["projects"]), 2)
        # contribution_count present
        self.assertIn("contribution_count", res["projects"][0])
        self.assertIn("fork_count", res["projects"][0])
        self.assertIn("knowledge_count", res["projects"][0])
        # relevance sort with q
        r2 = self.svc.discover_projects(q="Alpha", sort="relevance")
        self.assertEqual(r2["projects"][0]["name"], "Alpha")
        # invalid sort
        with self.assertRaises(ValidationError):
            self.svc.discover_projects(sort="bogus")

    def test_http_contribution_flow(self):
        owner = self.reg("owner")
        contributor = self.reg("contributor")
        status, proj, _ = self.call("POST", "/api/projects", owner["token"],
                                    {"name": "P", "visibility": "public"})
        self.assertEqual(status, 201)
        pid = proj["id"]
        status, art, _ = self.call("POST", f"/api/projects/{pid}/artifacts", owner["token"],
                                   {"artifact_type": "document", "title": "Spec", "content_text": "orig"})
        self.assertEqual(status, 201)
        aid = art["id"]
        # contributor submits
        status, contrib, _ = self.call("POST", f"/api/projects/{pid}/contributions", contributor["token"],
                                       {"target_type": "artifact", "target_id": aid, "title": "Fix",
                                        "proposed_content_text": "orig\nmore", "base_version": 1})
        self.assertEqual(status, 201)
        cid = contrib["id"]
        # list
        status, clist, _ = self.call("GET", f"/api/projects/{pid}/contributions", owner["token"])
        self.assertEqual(status, 200)
        self.assertEqual(clist["total"], 1)
        # request changes
        status, dec, _ = self.call("POST", f"/api/contributions/{cid}/decision", owner["token"],
                                   {"decision": "request_changes", "comment": "clarify"})
        self.assertEqual(status, 200)
        self.assertEqual(dec["status"], "changes_requested")
        # revise
        status, rev, _ = self.call("PATCH", f"/api/contributions/{cid}", contributor["token"],
                                   {"evidence": "clarified"})
        self.assertEqual(status, 200)
        self.assertEqual(rev["status"], "open")
        # approve
        status, appr, _ = self.call("POST", f"/api/contributions/{cid}/decision", owner["token"],
                                    {"decision": "approve"})
        self.assertEqual(status, 200)
        self.assertEqual(appr["status"], "approved")
        # knowledge http
        status, k, _ = self.call("POST", f"/api/projects/{pid}/knowledge", owner["token"],
                                 {"asset_type": "research_finding", "title": "K", "content_text": "x",
                                  "validation_status": "human_authored"})
        self.assertEqual(status, 201)
        status, klist, _ = self.call("GET", "/api/knowledge")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(klist["total"], 1)
        # fork http
        status, forked, _ = self.call("POST", f"/api/projects/{pid}/fork", contributor["token"],
                                     {"name": "Forked", "visibility": "private"})
        self.assertEqual(status, 201)
        self.assertEqual(forked["forked_from_project_id"], pid)
        # lineage http
        status, lin, _ = self.call("GET", f"/api/projects/{forked['id']}/lineage", contributor["token"])
        self.assertEqual(status, 200)
        self.assertEqual(lin["source"]["id"], pid)


if __name__ == "__main__":
    unittest.main()
