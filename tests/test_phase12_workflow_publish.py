"""Tests for publishing a problem workflow result to the knowledge base."""

import json
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.errors import ForbiddenError, NotFoundError, ValidationError

from tests.test_phase10_7c import make_service
from tests.test_phase11_workflow import make_single_problem, simple_evaluator
from chaosmind.core.workflow import run_problem_workflow


def build_workflow():
    problem = make_single_problem()
    return run_problem_workflow(problem, simple_evaluator)


class ProblemWorkflowPublishTests(unittest.TestCase):
    def setUp(self):
        self.svc, self.actor, self.tmp = make_service("wfpub")
        reg = self.svc.login("user", "password123")
        self.token = reg["token"]
        self.project = self.svc.create_project(
            self.actor, "WF Publish Project", "desc", visibility="private")
        result = build_workflow()
        self.workflow = self.svc.save_problem_workflow(
            self.actor, self.project["id"], result, domain="test")
        self.api = PlatformAPI(self.svc)

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _register(self, username):
        email = username + "@example.com"
        reg = self.svc.register(username, email, "password123")
        return reg["user"]["id"], reg["token"]

    def _add_project_member(self, user_id, email, role="viewer"):
        inv = self.svc.invite_project_member(
            self.actor, self.project["id"], email, role)
        self.svc.accept_invitation(user_id, inv["token"])

    def _dispatch(self, method, path, headers=None, body=None):
        return self.api.dispatch(method, path, headers=headers, body=body)

    def _post(self, path, payload, token=None):
        headers = {}
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        body = json.dumps(payload).encode("utf-8")
        return self._dispatch("POST", path, headers=headers, body=body)

    def test_creator_publishes_workflow(self):
        wf_id = self.workflow["id"]
        st, _, body = self._post(
            f"/api/workflows/{wf_id}/publish", {}, token=self.token)
        self.assertEqual(st, 201)
        data = json.loads(body.decode("utf-8"))
        self.assertIn("id", data)
        self.assertEqual(data["workflow_id"], wf_id)
        self.assertEqual(data["metadata"]["problem_workflow_id"], wf_id)
        got = self.svc.get_knowledge(self.actor, data["id"])
        self.assertEqual(got["id"], data["id"])
        self.assertEqual(got["metadata"]["problem_workflow_id"], wf_id)
        listed = self.svc.list_knowledge(
            actor_id=self.actor, source_project=self.project["id"])
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["assets"][0]["id"], data["id"])

    def test_non_creator_non_admin_cannot_publish(self):
        member_id, token = self._register("memberpub")
        self._add_project_member(member_id, "memberpub@example.com")
        with self.assertRaises(ForbiddenError):
            self.svc.publish_problem_workflow(
                member_id, self.workflow["id"])
        st, _, body = self._post(
            f"/api/workflows/{self.workflow['id']}/publish", {},
            token=token)
        self.assertEqual(st, 403)

    def test_publish_workflow_with_no_result_fails(self):
        wf_id = self.workflow["id"]
        with self.svc.db.transaction() as conn:
            conn.execute(
                "UPDATE problem_workflows SET result_json = '{}' "
                "WHERE id = ?", (wf_id,))
        with self.assertRaises(ValidationError):
            self.svc.publish_problem_workflow(self.actor, wf_id)
        st, _, body = self._post(
            f"/api/workflows/{wf_id}/publish", {}, token=self.token)
        self.assertEqual(st, 400)

    def test_revoking_read_access_does_not_break_asset_read_for_author(self):
        wf_id = self.workflow["id"]
        outsider_id, _ = self._register("outsiderrev")
        share = self.svc.share_problem_workflow(
            self.actor, wf_id, outsider_id)
        st, _, body = self._post(
            f"/api/workflows/{wf_id}/publish", {}, token=self.token)
        self.assertEqual(st, 201)
        data = json.loads(body.decode("utf-8"))
        asset_id = data["id"]
        self.svc.revoke_problem_workflow_share(
            self.actor, wf_id, outsider_id)
        got = self.svc.get_knowledge(self.actor, asset_id)
        self.assertEqual(got["id"], asset_id)
        with self.assertRaises(NotFoundError):
            self.svc.get_problem_workflow(outsider_id, wf_id)


if __name__ == "__main__":
    unittest.main()
