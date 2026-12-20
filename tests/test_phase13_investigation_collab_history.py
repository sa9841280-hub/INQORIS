"""Tests for Phase 13 investigation activity history and member comments."""

import json
import unittest

from chaosmind.collab.errors import NotFoundError

from tests.test_phase12_workspaces import WorkspaceTestCase


class Phase13InvestigationCollabHistoryTests(WorkspaceTestCase):
    def setUp(self):
        super().setUp()
        self.project = self._create_project(
            self.alice, "History Project", org_id=self.org["id"])
        self.rec = self.svc.create_investigation_record(
            self.alice["id"], self.project["id"],
            "Thermal study", "Why does cell 3 overheat?")

    def _events(self, action):
        conn = self.svc.db.connect()
        rows = conn.execute(
            "SELECT * FROM activity_events WHERE action = ? "
            "ORDER BY created_at ASC, id ASC", (action,)).fetchall()
        return [dict(r) for r in rows]

    def test_adding_member_writes_activity_event(self):
        self.svc.add_investigation_member(
            self.alice["id"], self.rec["id"], self.bob["id"],
            role="contributor")
        events = self._events("investigation.member_added")
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event["target_type"], "investigation")
        self.assertEqual(event["target_id"], self.rec["id"])
        self.assertEqual(event["project_id"], self.project["id"])
        self.assertEqual(event["org_id"], self.org["id"])
        self.assertIn("contributor", event["summary"])
        metadata = json.loads(event["metadata_json"])
        self.assertEqual(metadata["member_user_id"], self.bob["id"])
        self.assertEqual(metadata["role"], "contributor")

    def test_removing_member_writes_activity_event(self):
        self.svc.add_investigation_member(
            self.alice["id"], self.rec["id"], self.bob["id"])
        self.svc.remove_investigation_member(
            self.alice["id"], self.rec["id"], self.bob["id"])
        events = self._events("investigation.member_removed")
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event["target_type"], "investigation")
        self.assertEqual(event["target_id"], self.rec["id"])
        self.assertEqual(event["project_id"], self.project["id"])
        self.assertEqual(event["org_id"], self.org["id"])
        metadata = json.loads(event["metadata_json"])
        self.assertEqual(metadata["member_user_id"], self.bob["id"])

    def test_recording_decision_writes_activity_event(self):
        decision = self.svc.record_investigation_decision(
            self.alice["id"], self.rec["id"], "Proceed with the test plan")
        events = self._events("investigation.decision_recorded")
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event["target_type"], "investigation")
        self.assertEqual(event["target_id"], self.rec["id"])
        self.assertEqual(event["project_id"], self.project["id"])
        self.assertEqual(event["summary"], "Proceed with the test plan")
        metadata = json.loads(event["metadata_json"])
        self.assertEqual(metadata["decision_id"], decision["id"])

    def test_investigation_member_can_comment_and_list(self):
        self.svc.add_investigation_member(
            self.alice["id"], self.rec["id"], self.bob["id"],
            role="contributor")
        comment = self.svc.add_investigation_comment(
            self.bob["id"], self.rec["id"], "Looks good to me")
        self.assertEqual(comment["target_type"], "investigation")
        self.assertEqual(comment["target_id"], self.rec["id"])
        self.assertEqual(comment["body"], "Looks good to me")
        self.assertEqual(comment["author"]["id"], self.bob["id"])
        listed = self.svc.list_investigation_comments(
            self.bob["id"], self.rec["id"])
        self.assertEqual(listed["target_type"], "investigation")
        self.assertEqual(listed["target_id"], self.rec["id"])
        self.assertEqual(listed["project_id"], self.project["id"])
        self.assertEqual(len(listed["comments"]), 1)
        self.assertEqual(listed["comments"][0]["id"], comment["id"])
        self.assertEqual(listed["comments"][0]["author"]["id"],
                         self.bob["id"])

    def test_outsider_cannot_comment_on_investigation(self):
        dave = self._reg("dave")
        with self.assertRaises(NotFoundError):
            self.svc.add_investigation_comment(
                dave["id"], self.rec["id"], "Outsider comment")
        listed = self.svc.list_investigation_comments(
            self.alice["id"], self.rec["id"])
        self.assertEqual(listed["comments"], [])


if __name__ == "__main__":
    unittest.main()
