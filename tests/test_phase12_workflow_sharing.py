"""Tests for Phase 12 problem workflow sharing."""

import unittest

from chaosmind.collab.errors import ForbiddenError, NotFoundError, ValidationError
from chaosmind.core.workflow import run_problem_workflow

from tests.test_phase10_7c import make_service
from tests.test_phase11_workflow import make_single_problem, simple_evaluator


def build_workflow():
    problem = make_single_problem()
    return run_problem_workflow(problem, simple_evaluator)


class ProblemWorkflowSharingTests(unittest.TestCase):
    def setUp(self):
        self.svc, self.actor, self.tmp = make_service("wfshare")
        self.project = self.svc.create_project(
            self.actor, "WF Share Project", "desc", visibility="private")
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

    def test_default_visibility_is_project(self):
        self.assertEqual(self.workflow["visibility"], "project")

    def test_project_viewer_can_read_default_visibility(self):
        viewer_id, viewer_email = self._register("viewer1")
        self._add_project_member(viewer_id, viewer_email)
        data = self.svc.get_problem_workflow(
            viewer_id, self.workflow["id"])
        self.assertEqual(data["id"], self.workflow["id"])

    def test_non_member_without_share_refused(self):
        outsider_id, _ = self._register("outsider1")
        with self.assertRaises(NotFoundError):
            self.svc.get_problem_workflow(
                outsider_id, self.workflow["id"])

    def test_share_grants_read_and_revoke_refuses(self):
        outsider_id, _ = self._register("outsider2")
        share = self.svc.share_problem_workflow(
            self.actor, self.workflow["id"], outsider_id)
        self.assertEqual(share["user_id"], outsider_id)
        self.assertEqual(share["workflow_id"], self.workflow["id"])
        self.assertEqual(share["permission"], "view")
        data = self.svc.get_problem_workflow(
            outsider_id, self.workflow["id"])
        self.assertEqual(data["id"], self.workflow["id"])
        shares = self.svc.list_problem_workflow_shares(
            self.actor, self.workflow["id"])
        self.assertEqual(len(shares), 1)
        self.assertEqual(shares[0]["user_id"], outsider_id)
        self.svc.revoke_problem_workflow_share(
            self.actor, self.workflow["id"], outsider_id)
        with self.assertRaises(NotFoundError):
            self.svc.get_problem_workflow(
                outsider_id, self.workflow["id"])

    def test_private_visibility_hides_from_project_viewer(self):
        viewer_id, viewer_email = self._register("viewer2")
        self._add_project_member(viewer_id, viewer_email)
        self.svc.set_problem_workflow_visibility(
            self.actor, self.workflow["id"], "private")
        with self.assertRaises(NotFoundError):
            self.svc.get_problem_workflow(
                viewer_id, self.workflow["id"])
        data = self.svc.get_problem_workflow(
            self.actor, self.workflow["id"])
        self.assertEqual(data["id"], self.workflow["id"])

    def test_non_creator_non_admin_cannot_share(self):
        viewer_id, viewer_email = self._register("viewer3")
        self._add_project_member(viewer_id, viewer_email)
        outsider_id, _ = self._register("outsider3")
        with self.assertRaises(ForbiddenError):
            self.svc.share_problem_workflow(
                viewer_id, self.workflow["id"], outsider_id)

    def test_share_with_missing_user_fails(self):
        with self.assertRaises(NotFoundError):
            self.svc.share_problem_workflow(
                self.actor, self.workflow["id"], "ghost")

    def test_invalid_visibility_fails(self):
        with self.assertRaises(ValidationError):
            self.svc.set_problem_workflow_visibility(
                self.actor, self.workflow["id"], "bogus")


if __name__ == "__main__":
    unittest.main()
