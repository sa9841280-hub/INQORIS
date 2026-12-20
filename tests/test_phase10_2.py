"""Phase 10.2 tests: reusable investigation templates."""

from __future__ import annotations

import json
import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.service import PlatformService


class Phase102Templates(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.svc = PlatformService(db_path=self.db_path, storage_dir=self.storage_dir)
        self.api = PlatformAPI(self.svc)
        self.owner = self.svc.register("owner", "owner@example.com", "password123")
        self.other = self.svc.register("other", "other@example.com", "password123")
        self.owner_id = self.owner["user"]["id"]
        self.other_id = self.other["user"]["id"]
        self.owner_token = self.owner["token"]
        self.other_token = self.other["token"]

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _create_project(self, token, name="Proj"):
        st, _, body = self.api.dispatch(
            "POST", "/api/projects", headers={"Authorization": "Bearer " + token},
            body=json.dumps({"name": name, "visibility": "public"}).encode())
        self.assertEqual(st, 201)
        return json.loads(body)

    def _create_template(self, token, name="Tpl", domain="engineering",
                         visibility="private", **extra):
        payload = {"name": name, "domain": domain, "visibility": visibility}
        payload.update(extra)
        st, _, body = self.api.dispatch(
            "POST", "/api/templates", headers={"Authorization": "Bearer " + token},
            body=json.dumps(payload).encode())
        self.assertEqual(st, 201, body.decode())
        return json.loads(body)

    def test_create_and_get_template(self):
        tpl = self._create_template(self.owner_token)
        self.assertEqual(tpl["name"], "Tpl")
        self.assertEqual(tpl["status"], "draft")
        self.assertEqual(tpl["current_version"], 1)
        got = self.svc.get_investigation_template(self.owner_id, tpl["id"])
        self.assertEqual(got["id"], tpl["id"])

    def test_edit_creates_new_version(self):
        tpl = self._create_template(self.owner_token)
        updated = self.svc.update_investigation_template(
            self.owner_id, tpl["id"], objectives=["obj1"])
        self.assertEqual(updated["current_version"], 2)
        versions = self.svc.list_template_versions(self.owner_id, tpl["id"])
        self.assertEqual(len(versions["versions"]), 2)

    def test_published_version_immutable(self):
        tpl = self._create_template(self.owner_token)
        self.svc.publish_investigation_template(self.owner_id, tpl["id"])
        updated = self.svc.update_investigation_template(
            self.owner_id, tpl["id"], objectives=["new"])
        self.assertEqual(updated["current_version"], 2)
        v1 = self.svc.get_investigation_template(self.owner_id, tpl["id"], version=1)
        self.assertEqual(v1["version"]["objectives"], [])

    def test_private_template_hidden(self):
        tpl = self._create_template(self.owner_token, visibility="private")
        with self.assertRaises(Exception):
            self.svc.get_investigation_template(self.other_id, tpl["id"])
        listed = self.svc.list_investigation_templates(self.other_id, scope="accessible")
        self.assertFalse(any(t["id"] == tpl["id"] for t in listed["templates"]))

    def test_public_template_discoverable(self):
        tpl = self._create_template(self.owner_token, visibility="public")
        self.svc.publish_investigation_template(self.owner_id, tpl["id"])
        listed = self.svc.list_investigation_templates(None, scope="public")
        self.assertTrue(any(t["id"] == tpl["id"] for t in listed["templates"]))

    def test_instantiation_provenance(self):
        tpl = self._create_template(self.owner_token, visibility="public")
        self.svc.publish_investigation_template(self.owner_id, tpl["id"])
        proj = self._create_project(self.owner_token)
        inv = self.svc.instantiate_investigation_template(
            self.owner_id, tpl["id"], proj["id"], overrides={"seed": 7})
        self.assertEqual(inv["template_id"], tpl["id"])
        self.assertEqual(inv["template_version"], 1)

    def test_instantiation_requires_project_access(self):
        tpl = self._create_template(self.owner_token, visibility="public")
        self.svc.publish_investigation_template(self.owner_id, tpl["id"])
        proj = self._create_project(self.owner_token)
        # other user not contributor
        with self.assertRaises(Exception):
            self.svc.instantiate_investigation_template(
                self.other_id, tpl["id"], proj["id"])

    def test_unpublished_template_instantiation_by_non_editor_fails(self):
        tpl = self._create_template(self.owner_token, visibility="public")
        proj = self._create_project(self.other_token)
        with self.assertRaises(Exception):
            self.svc.instantiate_investigation_template(
                self.other_id, tpl["id"], proj["id"])

    def test_archive_template(self):
        tpl = self._create_template(self.owner_token)
        archived = self.svc.archive_investigation_template(self.owner_id, tpl["id"])
        self.assertEqual(archived["status"], "archived")

    def test_version_list_non_editor_only_published(self):
        tpl = self._create_template(self.owner_token, visibility="public")
        self.svc.update_investigation_template(self.owner_id, tpl["id"], objectives=["x"])
        self.svc.publish_investigation_template(self.owner_id, tpl["id"], version=2)
        # other cannot see draft v1
        versions = self.svc.list_template_versions(self.other_id, tpl["id"])
        self.assertTrue(all(v["is_published"] for v in versions["versions"]))

    def test_failed_instantiation_no_partial(self):
        tpl = self._create_template(self.owner_token, visibility="public", domain="engineering")
        self.svc.publish_investigation_template(self.owner_id, tpl["id"])
        proj = self._create_project(self.owner_token)
        before = self.svc.list_investigations(self.owner_id, proj["id"])["total"] if hasattr(self.svc, "list_investigations") else None
        # template without domain? use bad overrides? Instead instantiate with missing domain by creating template no domain
        tpl2 = self._create_template(self.owner_token, name="NoDom", visibility="public", domain=None)
        self.svc.publish_investigation_template(self.owner_id, tpl2["id"])
        with self.assertRaises(Exception):
            self.svc.instantiate_investigation_template(self.owner_id, tpl2["id"], proj["id"])
        after = self.svc.list_investigations(self.owner_id, proj["id"])["total"] if hasattr(self.svc, "list_investigations") else None
        if before is not None:
            self.assertEqual(before, after)

    def test_migration_version(self):
        st, _, body = self.api.dispatch("GET", "/api/health")
        self.assertEqual(st, 200)
        data = json.loads(body)
        self.assertEqual(data["schema_version"], 19)


if __name__ == "__main__":
    unittest.main()
