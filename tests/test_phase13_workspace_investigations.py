"""Tests for Phase 13 investigation data in the workspace overview."""

import unittest

from tests.test_phase12_workspaces import WorkspaceTestCase


class Phase13WorkspaceInvestigationTests(WorkspaceTestCase):
    def setUp(self):
        super().setUp()
        self.ws = self.svc.create_workspace(
            self.alice["id"], self.org["id"], "Team Space")

    def _add_project(self, project):
        self.svc.add_workspace_project(
            self.alice["id"], self.ws["id"], project["id"])
        return project

    def _overview(self, actor=None):
        actor = actor or self.alice
        return self.svc.workspace_overview(actor["id"], self.ws["id"])

    def test_two_projects_report_counts(self):
        p1 = self._add_project(self._create_project(
            self.alice, "Project One", org_id=self.org["id"]))
        p2 = self._add_project(self._create_project(
            self.alice, "Project Two", org_id=self.org["id"]))
        inv1 = self.svc.create_investigation_record(
            self.alice["id"], p1["id"], "Study One", "Question one?",
            lifecycle_state="active")
        inv2 = self.svc.create_investigation_record(
            self.alice["id"], p2["id"], "Study Two", "Question two?",
            lifecycle_state="active")
        for inv in (inv1, inv2):
            self.svc.add_investigation_member(
                self.alice["id"], inv["id"], self.bob["id"], role="contributor")
            self.svc.add_investigation_member(
                self.alice["id"], inv["id"], self.carol["id"], role="viewer")
            self.svc.record_investigation_decision(
                self.alice["id"], inv["id"], "Decision for " + inv["title"])
        data = self._overview()
        by_project = {e["project_id"]: e for e in data["projects"]}
        for project, inv, title in (
                (p1, inv1, "Study One"), (p2, inv2, "Study Two")):
            entry = by_project[project["id"]]
            self.assertEqual(len(entry["investigations"]), 1)
            item = entry["investigations"][0]
            self.assertEqual(item["id"], inv["id"])
            self.assertEqual(item["title"], title)
            self.assertEqual(item["question"], inv["question"])
            self.assertEqual(item["lifecycle_state"], "active")
            self.assertEqual(item["member_count"], 2)
            self.assertEqual(item["decision_count"], 1)
            self.assertEqual(item["ref_count"], 0)
            self.assertEqual(item["promoted_knowledge_count"], 0)

    def test_private_project_contributes_nothing_to_outsider(self):
        private = self._add_project(self._create_project(
            self.alice, "Private Project", org_id=self.org["id"]))
        inv = self.svc.create_investigation_record(
            self.alice["id"], private["id"], "Private Study",
            "Private question?", lifecycle_state="active")
        self.svc.add_investigation_member(
            self.alice["id"], inv["id"], self.carol["id"], role="contributor")
        self.svc.record_investigation_decision(
            self.alice["id"], inv["id"], "Private decision")
        self.svc.promote_investigation_finding(
            self.alice["id"], inv["id"], "Private finding")
        data = self._overview(actor=self.bob)
        entry = data["projects"][0]
        self.assertFalse(entry["accessible"])
        self.assertEqual(entry["investigations"], [])
        self.assertEqual(data["active_investigations"], [])
        self.assertEqual(data["participants"], [])
        self.assertEqual(data["findings_ready_for_reuse"], [])

    def test_archived_absent_and_concluded_present(self):
        project = self._add_project(self._create_project(
            self.alice, "Lifecycle Project", org_id=self.org["id"]))
        archived = self.svc.create_investigation_record(
            self.alice["id"], project["id"], "Archived Study",
            "Archived question?", lifecycle_state="active")
        self.svc.archive_investigation_record(
            self.alice["id"], archived["id"], reason="no longer needed")
        concluded = self.svc.create_investigation_record(
            self.alice["id"], project["id"], "Concluded Study",
            "Concluded question?", lifecycle_state="concluded")
        data = self._overview()
        items = data["projects"][0]["investigations"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], concluded["id"])
        self.assertEqual(items[0]["lifecycle_state"], "concluded")
        self.assertEqual(data["active_investigations"], [])

    def test_participants_distinct_with_shared_user(self):
        project = self._add_project(self._create_project(
            self.alice, "People Project", org_id=self.org["id"]))
        inv1 = self.svc.create_investigation_record(
            self.alice["id"], project["id"], "Study A", "Question A?",
            lifecycle_state="active")
        inv2 = self.svc.create_investigation_record(
            self.alice["id"], project["id"], "Study B", "Question B?",
            lifecycle_state="active")
        self.svc.add_investigation_member(
            self.alice["id"], inv1["id"], self.bob["id"], role="contributor")
        self.svc.add_investigation_member(
            self.alice["id"], inv2["id"], self.bob["id"], role="contributor")
        self.svc.add_investigation_member(
            self.alice["id"], inv1["id"], self.carol["id"], role="viewer")
        data = self._overview()
        participants = data["participants"]
        self.assertEqual(len(participants), 2)
        ids = [p["user_id"] for p in participants]
        self.assertEqual(len(ids), len(set(ids)))
        counts = {p["user_id"]: p["investigation_count"] for p in participants}
        self.assertEqual(counts[self.bob["id"]], 2)
        self.assertEqual(counts[self.carol["id"]], 1)
        self.assertEqual(participants[0]["user_id"], self.bob["id"])
        self.assertTrue(participants[0]["display_name"])
        self.assertEqual(len(data["active_investigations"]), 2)

    def test_promoted_finding_appears_with_honest_status(self):
        project = self._add_project(self._create_project(
            self.alice, "Finding Project", org_id=self.org["id"]))
        inv = self.svc.create_investigation_record(
            self.alice["id"], project["id"], "Finding Study",
            "Finding question?", lifecycle_state="active")
        with self.svc.db.transaction() as conn:
            conn.execute(
                "UPDATE investigations SET validation_status = ? WHERE id = ?",
                ("evaluator_validated", inv["id"]))
        asset = self.svc.promote_investigation_finding(
            self.alice["id"], inv["id"], "Reusable finding")
        self.assertEqual(asset["validation_status"], "human_authored")
        data = self._overview()
        findings = data["findings_ready_for_reuse"]
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["id"], asset["id"])
        self.assertEqual(findings[0]["title"], "Reusable finding")
        self.assertEqual(findings[0]["validation_status"], "human_authored")
        self.assertEqual(findings[0]["source_investigation_id"], inv["id"])
        item = data["projects"][0]["investigations"][0]
        self.assertEqual(item["promoted_knowledge_count"], 1)
        self.assertEqual(item["ref_count"], 1)


if __name__ == "__main__":
    unittest.main()
