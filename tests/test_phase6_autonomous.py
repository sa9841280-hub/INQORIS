"""Phase 6 tests: autonomous investigation intelligence."""

from __future__ import annotations

import os
import tempfile
import unittest

from chaosmind.collab.db import Database
from chaosmind.collab.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from chaosmind.collab.service import PlatformService


class Phase6AutonomousTestCase(unittest.TestCase):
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

    def tearDown(self):
        try:
            self.svc.close()
        finally:
            self.tmp.cleanup()

    def reg(self, username, password="password123"):
        email = username + "@example.com"
        data = self.svc.register(username, email, password)
        return {"id": data["user"]["id"], "username": username,
                "email": email, "token": data["token"]}

    def make_project(self, owner, name="proj"):
        return self.svc.create_project(owner["id"], name, visibility="private")

    def create_inv(self, owner, project=None, title="Autonomous investigation"):
        if project is None:
            project = self.make_project(owner)
        return self.svc.create_autonomous_investigation(
            owner["id"], title=title,
            problem_statement="diagnose why throughput dropped in the assembly line",
            project_reference=project["id"],
            objectives=["restore throughput"],
            variables=[{"name": "speed", "min": 0, "max": 10}],
        ), project

    def test_schema_version_5_and_migration_idempotency(self):
        self.assertEqual(self.svc.db.schema_version(), 19)
        db2 = Database(self.db_path)
        self.assertEqual(db2.migrate(), [])
        self.assertEqual(db2.schema_version(), 19)
        db2.close()
        self.svc.close()
        reopened = PlatformService(self.db_path, self.storage_dir,
                                   clock=lambda: self.now[0])
        self.assertEqual(reopened.db.schema_version(), 19)
        reopened.close()
        self.svc = PlatformService(self.db_path, self.storage_dir,
                                   clock=lambda: self.now[0])

    def test_migration_5_tables(self):
        with self.svc.db.transaction() as conn:
            tables = {r["name"] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("autonomous_investigations", tables)
            self.assertIn("autonomous_approvals", tables)
            versions = [r["version"] for r in conn.execute(
                "SELECT version FROM schema_migrations ORDER BY version")]
            self.assertIn(5, versions)

    def test_lifecycle_formalize_and_invalid_transition(self):
        alice = self.reg("alice")
        inv, _ = self.create_inv(alice)
        self.assertEqual(inv["status"], "draft")
        with self.assertRaises(ConflictError):
            self.svc.start_investigation(alice["id"], inv["id"])
        inv = self.svc.formalize_problem(alice["id"], inv["id"])
        self.assertEqual(inv["status"], "ready")
        self.assertTrue(inv["problem_spec"].get("objectives"))
        inv = self.svc.start_investigation(alice["id"], inv["id"])
        self.assertEqual(inv["status"], "running")
        inv = self.svc.pause_investigation(alice["id"], inv["id"])
        self.assertEqual(inv["status"], "paused")
        inv = self.svc.resume_investigation(alice["id"], inv["id"])
        self.assertEqual(inv["status"], "running")
        inv = self.svc.cancel_investigation(alice["id"], inv["id"])
        self.assertEqual(inv["status"], "cancelled")

    def test_execution_completes_and_records_measured_step(self):
        alice = self.reg("alice")
        inv, _ = self.create_inv(alice)
        inv = self.svc.formalize_problem(alice["id"], inv["id"])
        inv = self.svc.generate_hypotheses(alice["id"], inv["id"])
        inv = self.svc.analyze_evidence_gaps(alice["id"], inv["id"])
        inv = self.svc.plan_investigation(alice["id"], inv["id"])
        inv = self.svc.start_investigation(alice["id"], inv["id"])
        seen = []
        for _ in range(10):
            inv = self.svc.execute_step(alice["id"], inv["id"])
            seen.append(inv["status"])
            if inv["status"] in ("completed", "failed", "cancelled"):
                break
        self.assertEqual(inv["status"], "completed")
        self.assertGreater(inv["steps_executed"], 0)
        self.assertGreater(len(inv["execution_history"]), 0)
        self.assertTrue(any(e.get("measured") for e in inv["execution_history"]))
        self.assertGreaterEqual(len(inv["hypotheses"]), 3)

    def test_approval_request_approve_reject_replay_and_expiry(self):
        alice = self.reg("alice")
        admin = self.reg("admin")
        inv, project = self.create_inv(alice)
        invite = self.svc.invite_project_member(alice["id"], project["id"], admin["email"], "admin")
        self.svc.accept_invitation(admin["id"], invite["token"])
        inv = self.svc.formalize_problem(alice["id"], inv["id"])
        approval = self.svc.request_approval(
            alice["id"], inv["id"], "run external benchmark",
            "approval_required", "needs human review", expires_in=10)
        self.assertEqual(approval["status"], "pending")
        inv = self.svc.get_autonomous_investigation(alice["id"], inv["id"])
        self.assertEqual(inv["status"], "awaiting_approval")
        approved = self.svc.approve_action(admin["id"], approval["id"], "approved")
        self.assertEqual(approved["status"], "approved")
        with self.assertRaises(ConflictError):
            self.svc.approve_action(admin["id"], approval["id"], "again")

        inv2, _ = self.create_inv(alice, title="reject case")
        inv2 = self.svc.formalize_problem(alice["id"], inv2["id"])
        approval2 = self.svc.request_approval(
            alice["id"], inv2["id"], "risky action", "approval_required",
            "reject me", expires_in=10)
        rejected = self.svc.reject_action(alice["id"], approval2["id"], "no")
        self.assertEqual(rejected["status"], "rejected")
        inv2 = self.svc.get_autonomous_investigation(alice["id"], inv2["id"])
        self.assertEqual(inv2["status"], "cancelled")

        inv3, _ = self.create_inv(alice, title="expiry case")
        inv3 = self.svc.formalize_problem(alice["id"], inv3["id"])
        approval3 = self.svc.request_approval(
            alice["id"], inv3["id"], "expiring action", "approval_required",
            "expires", expires_in=10)
        self.now[0] += 20
        with self.assertRaises(ValidationError):
            self.svc.approve_action(alice["id"], approval3["id"], "too late")

    def test_approval_authorization(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        carol = self.reg("carol")
        inv, project = self.create_inv(alice)
        inv = self.svc.formalize_problem(alice["id"], inv["id"])
        invite_bob = self.svc.invite_project_member(alice["id"], project["id"], bob["email"], "contributor")
        self.svc.accept_invitation(bob["id"], invite_bob["token"])
        invite_carol = self.svc.invite_project_member(alice["id"], project["id"], carol["email"], "admin")
        self.svc.accept_invitation(carol["id"], invite_carol["token"])
        approval = self.svc.request_approval(alice["id"], inv["id"], "action", "approval_required", "reason")
        with self.assertRaises(ForbiddenError):
            self.svc.approve_action(bob["id"], approval["id"], "not admin")
        # requester cannot self-approve
        with self.assertRaises(ForbiddenError):
            self.svc.approve_action(alice["id"], approval["id"], "self")
        # independent admin can approve
        approved = self.svc.approve_action(carol["id"], approval["id"], "ok")
        self.assertEqual(approved["status"], "approved")

    def test_private_project_isolation(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        inv, project = self.create_inv(alice)
        inv = self.svc.formalize_problem(alice["id"], inv["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_autonomous_investigation(bob["id"], inv["id"])
        with self.assertRaises(NotFoundError):
            self.svc.list_autonomous_investigations(bob["id"], project_reference=project["id"])
        with self.assertRaises(NotFoundError):
            self.svc.execute_step(bob["id"], inv["id"])

    def test_cross_organization_isolation(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        org1 = self.svc.create_organization(alice["id"], "Org One")
        org2 = self.svc.create_organization(bob["id"], "Org Two")
        inv = self.svc.create_autonomous_investigation(
            alice["id"], title="org inv", problem_statement="diagnose why throughput dropped in assembly line",
            org_reference=org1["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_autonomous_investigation(bob["id"], inv["id"])
        listed = self.svc.list_autonomous_investigations(bob["id"], org_reference=org2["id"])
        self.assertEqual(listed["investigations"], [])

    def test_model_assist_is_advisory_and_mock_not_real(self):
        alice = self.reg("alice")
        inv, _ = self.create_inv(alice)
        inv = self.svc.formalize_problem(alice["id"], inv["id"])
        result = self.svc.model_assist(alice["id"], inv["id"], "mock")
        assistance = result["model_assistance"]
        self.assertEqual(assistance["status"], "completed")
        self.assertTrue(assistance["ai_generated"])
        self.assertEqual(assistance["authority"], "advisory")
        self.assertFalse(assistance["real_inference"])
        self.assertFalse(assistance["verified_by_domain"])

    def test_report_contains_required_sections(self):
        alice = self.reg("alice")
        inv, _ = self.create_inv(alice)
        inv = self.svc.formalize_problem(alice["id"], inv["id"])
        inv = self.svc.generate_hypotheses(alice["id"], inv["id"])
        inv = self.svc.analyze_evidence_gaps(alice["id"], inv["id"])
        inv = self.svc.plan_investigation(alice["id"], inv["id"])
        inv = self.svc.start_investigation(alice["id"], inv["id"])
        while inv["status"] not in ("completed", "failed", "cancelled"):
            inv = self.svc.execute_step(alice["id"], inv["id"])
        inv = self.svc.build_report(alice["id"], inv["id"])
        report = inv["report"]
        for key in ("original_problem", "formalized_problem", "hypotheses",
                    "investigation_plan", "experiments_executed", "limitations",
                    "conclusions", "recommendations", "decision_history",
                    "reproduction", "measured_findings"):
            self.assertIn(key, report)
        self.assertEqual(report["original_problem"], inv["problem_statement"])

    def test_restart_recovery_preserves_state(self):
        alice = self.reg("alice")
        inv, _ = self.create_inv(alice)
        inv = self.svc.formalize_problem(alice["id"], inv["id"])
        inv = self.svc.start_investigation(alice["id"], inv["id"])
        inv_id = inv["id"]
        self.svc.close()
        reopened = PlatformService(self.db_path, self.storage_dir,
                                   clock=lambda: self.now[0])
        restored = reopened.get_autonomous_investigation(alice["id"], inv_id)
        self.assertEqual(restored["status"], "running")
        self.assertEqual(restored["id"], inv_id)
        reopened.close()
        self.svc = PlatformService(self.db_path, self.storage_dir,
                                   clock=lambda: self.now[0])

    def test_state_transition_validation(self):
        alice = self.reg("alice")
        inv, _ = self.create_inv(alice)
        with self.assertRaises(ConflictError):
            self.svc.pause_investigation(alice["id"], inv["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_autonomous_investigation(alice["id"], "missing")
        with self.assertRaises(ValidationError):
            self.svc.create_autonomous_investigation(
                alice["id"], title="x", problem_statement="too short",
                project_reference=inv["project"]["id"] if inv.get("project") else None)

    def test_budget_enforcement_rejects_when_exhausted(self):
        alice = self.reg("alice")
        inv, _ = self.create_inv(alice)
        # budget 0 cannot afford any experiment (cost 3)
        inv = self.svc.create_autonomous_investigation(
            alice["id"], title="budget test",
            problem_statement="diagnose why throughput dropped in the assembly line",
            project_reference=inv["project"]["id"],
            objectives=["restore throughput"],
            variables=[{"name": "speed", "min": 0, "max": 10}],
            budget=0.0, max_steps=5)
        inv = self.svc.formalize_problem(alice["id"], inv["id"])
        inv = self.svc.generate_hypotheses(alice["id"], inv["id"])
        inv = self.svc.analyze_evidence_gaps(alice["id"], inv["id"])
        inv = self.svc.plan_investigation(alice["id"], inv["id"])
        inv = self.svc.start_investigation(alice["id"], inv["id"])
        # execute the experiment step
        inv = self.svc.execute_step(alice["id"], inv["id"])
        # budget-exhausted experiment should be skipped, not measured
        budget_entry = [e for e in inv["execution_history"]
                        if e.get("step_name") == "run_bounded_experiment"]
        self.assertTrue(budget_entry)
        self.assertFalse(budget_entry[0].get("measured"))
        self.assertEqual(budget_entry[0].get("result", {}).get("rejected"), "budget_exhausted")

    def test_org_level_execution_with_linked_project(self):
        alice = self.reg("alice")
        org = self.svc.create_organization(alice["id"], "Org")
        project = self.svc.create_project(alice["id"], "execproj", visibility="private")
        inv = self.svc.create_autonomous_investigation(
            alice["id"], title="org exec",
            problem_statement="diagnose why throughput dropped in the assembly line",
            org_reference=org["id"],
            execution_project_reference=project["id"],
            objectives=["restore throughput"],
            variables=[{"name": "speed", "min": 0, "max": 10}],
            budget=10.0, max_steps=5)
        inv = self.svc.formalize_problem(alice["id"], inv["id"])
        inv = self.svc.generate_hypotheses(alice["id"], inv["id"])
        inv = self.svc.analyze_evidence_gaps(alice["id"], inv["id"])
        inv = self.svc.plan_investigation(alice["id"], inv["id"])
        inv = self.svc.start_investigation(alice["id"], inv["id"])
        inv = self.svc.execute_step(alice["id"], inv["id"])
        exp_entry = [e for e in inv["execution_history"]
                     if e.get("step_name") == "run_bounded_experiment"]
        self.assertTrue(exp_entry)
        self.assertTrue(exp_entry[0].get("measured"))

    def test_self_approval_blocked_for_approval_required(self):
        alice = self.reg("alice")
        inv, _ = self.create_inv(alice)
        inv = self.svc.formalize_problem(alice["id"], inv["id"])
        approval = self.svc.request_approval(
            alice["id"], inv["id"], "action", "approval_required", "reason")
        with self.assertRaises(ForbiddenError):
            self.svc.approve_action(alice["id"], approval["id"], "self")

    def test_approval_after_cancellation_rejected(self):
        alice = self.reg("alice")
        inv, _ = self.create_inv(alice)
        inv = self.svc.formalize_problem(alice["id"], inv["id"])
        inv = self.svc.start_investigation(alice["id"], inv["id"])
        inv = self.svc.cancel_investigation(alice["id"], inv["id"])
        with self.assertRaises(ConflictError):
            self.svc.request_approval(alice["id"], inv["id"], "action", "approval_required", "reason")
