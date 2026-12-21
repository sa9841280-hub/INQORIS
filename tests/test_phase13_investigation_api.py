"""Tests for the Phase 13 investigation model API routes."""

import json
import unittest

from tests.test_phase12_workspace_api import WorkspaceAPITests


class Phase13InvestigationAPITests(WorkspaceAPITests):
    def setUp(self):
        super().setUp()
        self.project = self.svc.create_project(
            self.alice_id, "Model API Project", org_id=self.org["id"])

    def _create_record(self, payload=None, token=None):
        body = {"title": "Thermal study",
                "question": "Why does cell 3 overheat?"}
        if payload:
            body.update(payload)
        st, _, raw = self._post(
            f"/api/projects/{self.project['id']}/investigation-records",
            body, token=token or self.alice_token)
        return st, json.loads(raw.decode("utf-8"))

    def test_create_then_get_returns_same_fields(self):
        st, created = self._create_record(
            {"lifecycle_state": "active"})
        self.assertEqual(st, 201)
        self.assertEqual(created["title"], "Thermal study")
        self.assertEqual(created["question"], "Why does cell 3 overheat?")
        self.assertEqual(created["lifecycle_state"], "active")
        st, _, raw = self._get(
            f"/api/investigation-records/{created['id']}",
            token=self.alice_token)
        self.assertEqual(st, 200)
        got = json.loads(raw.decode("utf-8"))
        self.assertEqual(got["id"], created["id"])
        self.assertEqual(got["title"], "Thermal study")
        self.assertEqual(got["question"], "Why does cell 3 overheat?")
        self.assertEqual(got["lifecycle_state"], "active")

    def test_list_returns_record_and_filters_by_lifecycle_state(self):
        _, created = self._create_record({"lifecycle_state": "active"})
        path = f"/api/projects/{self.project['id']}/investigation-records"
        st, _, raw = self._get(path, token=self.alice_token)
        self.assertEqual(st, 200)
        data = json.loads(raw.decode("utf-8"))
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["id"], created["id"])
        st, _, raw = self._get(
            path + "?lifecycle_state=active", token=self.alice_token)
        self.assertEqual(st, 200)
        data = json.loads(raw.decode("utf-8"))
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["id"], created["id"])
        st, _, raw = self._get(
            path + "?lifecycle_state=concluded", token=self.alice_token)
        self.assertEqual(st, 200)
        data = json.loads(raw.decode("utf-8"))
        self.assertEqual(data["total"], 0)
        self.assertEqual(data["items"], [])

    def test_patch_changes_title_and_keeps_question(self):
        _, created = self._create_record()
        st, _, raw = self._patch(
            f"/api/investigation-records/{created['id']}",
            {"title": "Updated title"}, token=self.alice_token)
        self.assertEqual(st, 200)
        updated = json.loads(raw.decode("utf-8"))
        self.assertEqual(updated["title"], "Updated title")
        self.assertEqual(updated["question"], created["question"])
        st, _, raw = self._get(
            f"/api/investigation-records/{created['id']}",
            token=self.alice_token)
        self.assertEqual(st, 200)
        got = json.loads(raw.decode("utf-8"))
        self.assertEqual(got["title"], "Updated title")
        self.assertEqual(got["question"], created["question"])

    def test_archive_then_patch_refused_and_get_shows_archived(self):
        _, created = self._create_record()
        st_unknown, _, _ = self._patch(
            "/api/investigation-records/unknown-record-id",
            {"title": "Nope"}, token=self.alice_token)
        st, _, raw = self._post(
            f"/api/investigation-records/{created['id']}/archive",
            {"reason": "no longer needed"}, token=self.alice_token)
        self.assertEqual(st, 200)
        archived = json.loads(raw.decode("utf-8"))
        self.assertEqual(archived["lifecycle_state"], "archived")
        self.assertIsNotNone(archived["archived_at"])
        st_patch, _, _ = self._patch(
            f"/api/investigation-records/{created['id']}",
            {"title": "After archive"}, token=self.alice_token)
        self.assertEqual(st_patch, st_unknown)
        self.assertEqual(st_patch, 404)
        st_get, _, raw = self._get(
            f"/api/investigation-records/{created['id']}",
            token=self.alice_token)
        self.assertEqual(st_get, 200)
        got = json.loads(raw.decode("utf-8"))
        self.assertEqual(got["lifecycle_state"], "archived")


if __name__ == "__main__":
    unittest.main()
