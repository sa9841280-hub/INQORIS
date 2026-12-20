"""Tests for Phase 13 workflow sharing access checks."""

import unittest

from chaosmind.collab.errors import ForbiddenError, NotFoundError
from chaosmind.core.workflow import run_problem_workflow

from tests.test_phase10_7c import make_service
from tests.test_phase11_workflow import make_single_problem, simple_evaluator


def build_workflow():
    problem = make_single_problem()
    return run_problem_workflow(problem, simple_evaluator)


class Phase13SharingAccessTests(unittest.TestCase):
    def setUp(self):
        self.svc, self.actor, self.tmp = make_service("wfshare13")
        self.project = self.svc.create_project(
            self.actor, "WF Share 13 Project", "desc", visibility="private")
        result = build_workflow()
        self.workflow = self.svc.save_problem_workflow(
            self.actor, self.project["id"], result, domain="test")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _register(self, username):
        email = username + "@example.com"
        reg = self.svc.register(username, email, "password123")
        return reg["user"]["id"], email

    def _add_project_member(self, user_id, email, role="viewer"):
        inv = self.svc.invite_project_member(
            self.actor, self.project["id"], email, role)
        self.svc.accept_invitation(user_id, inv["token"])

    def test_share_grants_read_to_private_workflow(self):
        wf_id = self.workflow["id"]
        private = self.svc.set_problem_workflow_visibility(
            self.actor, wf_id, "private")
        self.assertEqual(private["visibility"], "private")
        user_b, _ = self._register("shareb")
        user_c, _ = self._register("sharec")
        share = self.svc.share_problem_workflow(
            self.actor, wf_id, user_b)
        self.assertEqual(share["user_id"], user_b)
        self.assertEqual(share["permission"], "view")
        data = self.svc.get_problem_workflow(user_b, wf_id)
        self.assertEqual(data["id"], wf_id)
        with self.assertRaises((ForbiddenError, NotFoundError)):
            self.svc.get_problem_workflow(user_c, wf_id)

    def test_revoke_removes_access_at_once(self):
        wf_id = self.workflow["id"]
        self.svc.set_problem_workflow_visibility(
            self.actor, wf_id, "private")
        user_b, _ = self._register("revokeb")
        self.svc.share_problem_workflow(self.actor, wf_id, user_b)
        data = self.svc.get_problem_workflow(user_b, wf_id)
        self.assertEqual(data["id"], wf_id)
        self.svc.revoke_problem_workflow_share(
            self.actor, wf_id, user_b)
        with self.assertRaises((ForbiddenError, NotFoundError)):
            self.svc.get_problem_workflow(user_b, wf_id)

    def test_ordinary_member_cannot_manage_sharing(self):
        wf_id = self.workflow["id"]
        member_id, member_email = self._register("ordinary")
        self._add_project_member(member_id, member_email, role="contributor")
        target_id, _ = self._register("target")
        with self.assertRaises(ForbiddenError):
            self.svc.share_problem_workflow(
                member_id, wf_id, target_id)
        with self.assertRaises(ForbiddenError):
            self.svc.revoke_problem_workflow_share(
                member_id, wf_id, target_id)
        with self.assertRaises(ForbiddenError):
            self.svc.set_problem_workflow_visibility(
                member_id, wf_id, "private")
        with self.assertRaises(ForbiddenError):
            self.svc.publish_problem_workflow(member_id, wf_id)

    def test_private_publish_records_project_knowledge(self):
        wf_id = self.workflow["id"]
        self.svc.set_problem_workflow_visibility(
            self.actor, wf_id, "private")
        asset = self.svc.publish_problem_workflow(self.actor, wf_id)
        self.assertEqual(asset["workflow_id"], wf_id)
        got = self.svc.get_knowledge(self.actor, asset["id"])
        self.assertEqual(got["asset_type"], "problem_spec")
        self.assertEqual(got["visibility"], "project")
        self.assertEqual(got["metadata"]["problem_workflow_id"], wf_id)


if __name__ == "__main__":
    unittest.main()
