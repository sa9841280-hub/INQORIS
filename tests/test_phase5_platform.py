"""Phase 5 tests: organization-scale research operations."""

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


class Phase5PlatformTestCase(unittest.TestCase):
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

    def join_project(self, project_id, inviter_id, user, role="contributor"):
        inv = self.svc.invite_project_member(inviter_id, project_id, user["email"], role)
        return self.svc.accept_invitation(user["id"], inv["token"])

    def join_org(self, org_id, inviter_id, user, role="viewer"):
        inv = self.svc.invite_org_member(inviter_id, org_id, user["email"], role)
        return self.svc.accept_invitation(user["id"], inv["token"])

    def test_schema_version_4_and_migration_idempotency(self):
        self.assertEqual(self.svc.db.schema_version(), 23)
        db2 = Database(self.db_path)
        self.assertEqual(db2.migrate(), [])
        self.assertEqual(db2.schema_version(), 23)
        db2.close()
        # Reopening preserves the database and schema.
        self.svc.close()
        reopened = PlatformService(self.db_path, self.storage_dir,
                                   clock=lambda: self.now[0])
        self.assertEqual(reopened.db.schema_version(), 23)
        reopened.close()
        self.svc = PlatformService(self.db_path, self.storage_dir,
                                   clock=lambda: self.now[0])

    def test_migration_4_tables_and_columns(self):
        with self.svc.db.transaction() as conn:
            tables = {r["name"] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            for table in ("research_programmes", "project_relationships",
                          "investigation_links", "milestones", "task_dependencies"):
                self.assertIn(table, tables)
            project_cols = {r["name"] for r in conn.execute("PRAGMA table_info(projects)")}
            task_cols = {r["name"] for r in conn.execute("PRAGMA table_info(tasks)")}
            self.assertIn("programme_id", project_cols)
            self.assertIn("milestone_id", task_cols)
            versions = [r["version"] for r in conn.execute(
                "SELECT version FROM schema_migrations ORDER BY version")]
            self.assertIn(4, versions)

    def test_research_programme_creation_and_authorization(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        outsider = self.reg("outsider")
        org = self.svc.create_organization(alice["id"], "Acme")
        self.join_org(org["id"], alice["id"], bob, "viewer")

        prog = self.svc.create_research_programme(
            alice["id"], org["id"], "Programme One", slug="prog-one",
            discipline="Engineering", status="active")
        self.assertEqual(prog["slug"], "prog-one")
        self.assertEqual(prog["status"], "active")
        self.assertEqual(prog["owner"]["id"], alice["id"])

        listed = self.svc.list_research_programmes(bob["id"], org["id"])
        self.assertEqual(len(listed["programmes"]), 1)

        with self.assertRaises(ForbiddenError):
            self.svc.create_research_programme(bob["id"], org["id"], "Nope")
        with self.assertRaises(ValidationError):
            self.svc.create_research_programme(alice["id"], org["id"], "Bad", status="draft")
        with self.assertRaises(ConflictError):
            self.svc.create_research_programme(alice["id"], org["id"], "Duplicate", slug="prog-one")
        with self.assertRaises(NotFoundError):
            self.svc.get_organization(outsider["id"], org["id"])

    def test_project_programme_assignment(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        org = self.svc.create_organization(alice["id"], "Acme")
        prog = self.svc.create_research_programme(alice["id"], org["id"], "Programme")
        project = self.svc.create_project(alice["id"], "Org Project", visibility="organization",
                                         org_id=org["id"])
        standalone = self.svc.create_project(alice["id"], "Standalone", visibility="private")

        assigned = self.svc.assign_project_programme(alice["id"], project["id"], prog["id"])
        self.assertEqual(assigned["programme_id"], prog["id"])

        cleared = self.svc.assign_project_programme(alice["id"], project["id"], None)
        self.assertIsNone(cleared["programme_id"])

        with self.assertRaises(ValidationError):
            self.svc.assign_project_programme(alice["id"], standalone["id"], prog["id"])

        self.join_org(org["id"], alice["id"], bob, "viewer")
        with self.assertRaises(ForbiddenError):
            self.svc.assign_project_programme(bob["id"], project["id"], prog["id"])

    def test_project_relationship_permissions(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        partial = self.reg("partial")
        outsider = self.reg("outsider")
        org = self.svc.create_organization(alice["id"], "Acme")
        p1 = self.svc.create_project(alice["id"], "Project One", visibility="organization",
                                     org_id=org["id"])
        p2 = self.svc.create_project(alice["id"], "Project Two", visibility="organization",
                                     org_id=org["id"])
        self.join_project(p1["id"], alice["id"], bob, "contributor")
        self.join_project(p2["id"], alice["id"], bob, "contributor")
        self.join_project(p1["id"], alice["id"], partial, "contributor")

        rel = self.svc.create_project_relationship(alice["id"], p1["id"], p2["id"], "related")
        self.assertEqual(rel["relation_type"], "related")
        self.assertEqual(rel["source_project_id"], p1["id"])
        self.assertEqual(rel["target_project_id"], p2["id"])

        with self.assertRaises(ConflictError):
            self.svc.create_project_relationship(alice["id"], p1["id"], p2["id"], "related")
        with self.assertRaises(ValidationError):
            self.svc.create_project_relationship(alice["id"], p1["id"], p2["id"], "invalid")
        with self.assertRaises(ValidationError):
            self.svc.create_project_relationship(alice["id"], p1["id"], p1["id"], "related")

        listed = self.svc.list_project_relationships(alice["id"], p1["id"])
        self.assertEqual(len(listed["outgoing"]), 1)

        # A contributor on both projects can create a relationship.
        self.svc.create_project_relationship(bob["id"], p2["id"], p1["id"], "depends_on")
        listed = self.svc.list_project_relationships(bob["id"], p1["id"])
        self.assertEqual(len(listed["incoming"]), 1)

        # A user lacking access to the target cannot create a relationship.
        with self.assertRaises(NotFoundError):
            self.svc.create_project_relationship(partial["id"], p1["id"], p2["id"], "related")
        with self.assertRaises(NotFoundError):
            self.svc.list_project_relationships(outsider["id"], p1["id"])

    def test_investigation_linking_and_cross_project_authorization(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        outsider = self.reg("outsider")
        org = self.svc.create_organization(alice["id"], "Acme")
        p1 = self.svc.create_project(alice["id"], "Project One", visibility="organization",
                                     org_id=org["id"])
        p2 = self.svc.create_project(alice["id"], "Project Two", visibility="organization",
                                     org_id=org["id"])
        self.join_project(p1["id"], alice["id"], bob, "contributor")
        self.join_project(p2["id"], alice["id"], bob, "contributor")

        inv1 = self.svc.run_investigation(alice["id"], p1["id"], "engineering", seed=1,
                                          n_candidates=3, title="Investigation One")
        inv2 = self.svc.run_investigation(bob["id"], p2["id"], "engineering", seed=2,
                                          n_candidates=3, title="Investigation Two")

        link = self.svc.link_investigations(alice["id"], inv1["id"], inv2["id"], "related")
        self.assertEqual(link["relation_type"], "related")
        self.assertEqual(link["source_investigation_id"], inv1["id"])
        self.assertEqual(link["target_investigation_id"], inv2["id"])

        with self.assertRaises(ConflictError):
            self.svc.link_investigations(alice["id"], inv1["id"], inv2["id"], "related")
        with self.assertRaises(ValidationError):
            self.svc.link_investigations(alice["id"], inv1["id"], inv2["id"], "invalid")
        with self.assertRaises(ValidationError):
            self.svc.link_investigations(alice["id"], inv1["id"], inv1["id"], "related")

        links = self.svc.list_investigation_links(bob["id"], inv1["id"])
        self.assertEqual(len(links["outgoing"]), 1)

        with self.assertRaises((NotFoundError, ForbiddenError)):
            self.svc.link_investigations(outsider["id"], inv1["id"], inv2["id"], "related")
        with self.assertRaises(NotFoundError):
            self.svc.get_investigation(outsider["id"], inv1["id"])

    def test_milestone_creation_and_task_association(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        org = self.svc.create_organization(alice["id"], "Acme")
        project = self.svc.create_project(alice["id"], "Project", visibility="organization",
                                         org_id=org["id"])
        self.join_project(project["id"], alice["id"], bob, "contributor")

        milestone = self.svc.create_milestone(alice["id"], "Milestone One", project_reference=project["id"])
        self.assertEqual(milestone["title"], "Milestone One")
        self.assertEqual(milestone["status"], "open")
        self.assertEqual(milestone["project"]["id"], project["id"])
        self.assertEqual(milestone["organization"]["id"], org["id"])

        with self.assertRaises(ForbiddenError):
            self.svc.create_milestone(bob["id"], "No Admin", project_reference=project["id"])
        with self.assertRaises(ValidationError):
            self.svc.create_milestone(alice["id"], "Bad", project_reference=project["id"],
                                     status="not-a-status")

        task = self.svc.create_task(alice["id"], project["id"], "Task One", milestone_id=milestone["id"])
        self.assertEqual(task["milestone_id"], milestone["id"])

        other_project = self.svc.create_project(alice["id"], "Other", visibility="organization",
                                                org_id=org["id"])
        other_milestone = self.svc.create_milestone(alice["id"], "Other Milestone",
                                                    project_reference=other_project["id"])
        with self.assertRaises(ValidationError):
            self.svc.create_task(alice["id"], project["id"], "Bad Task",
                                 milestone_id=other_milestone["id"])

        listed = self.svc.list_milestones(alice["id"], project_reference=project["id"])
        self.assertEqual(len(listed["milestones"]), 1)

        updated = self.svc.update_milestone(alice["id"], milestone["id"], status="completed")
        self.assertEqual(updated["status"], "completed")
        with self.assertRaises(ForbiddenError):
            self.svc.update_milestone(bob["id"], milestone["id"], status="blocked")

    def test_task_dependency_cycle_detection(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        org = self.svc.create_organization(alice["id"], "Acme")
        project = self.svc.create_project(alice["id"], "Project", visibility="organization",
                                         org_id=org["id"])
        self.join_project(project["id"], alice["id"], bob, "contributor")
        t1 = self.svc.create_task(alice["id"], project["id"], "Task 1")
        t2 = self.svc.create_task(alice["id"], project["id"], "Task 2")
        t3 = self.svc.create_task(alice["id"], project["id"], "Task 3")

        self.svc.add_task_dependency(alice["id"], t2["id"], t1["id"])
        self.svc.add_task_dependency(alice["id"], t3["id"], t2["id"])

        with self.assertRaises(ValidationError):
            self.svc.add_task_dependency(alice["id"], t1["id"], t3["id"])
        with self.assertRaises(ValidationError):
            self.svc.add_task_dependency(alice["id"], t1["id"], t1["id"])
        with self.assertRaises(ConflictError):
            self.svc.add_task_dependency(alice["id"], t2["id"], t1["id"])

        deps = self.svc.list_task_dependencies(alice["id"], t3["id"])
        self.assertEqual(len(deps["dependencies"]), 1)
        self.assertEqual(deps["dependencies"][0]["id"], t2["id"])
        self.assertTrue(deps["blocked"])

        other_project = self.svc.create_project(alice["id"], "Other", visibility="organization",
                                                org_id=org["id"])
        other_task = self.svc.create_task(alice["id"], other_project["id"], "Other Task")
        with self.assertRaises(ValidationError):
            self.svc.add_task_dependency(alice["id"], t1["id"], other_task["id"])

        # A viewer cannot add dependencies.
        viewer = self.reg("viewer")
        self.join_project(project["id"], alice["id"], viewer, "viewer")
        with self.assertRaises(ForbiddenError):
            self.svc.add_task_dependency(viewer["id"], t1["id"], t2["id"])

        removed = self.svc.remove_task_dependency(alice["id"], t2["id"], t1["id"])
        self.assertTrue(removed["removed"])

    def test_organization_knowledge_access_and_provenance(self):
        alice = self.reg("alice")
        bob = self.reg("bob")
        outsider = self.reg("outsider")
        org = self.svc.create_organization(alice["id"], "Acme")
        project = self.svc.create_project(alice["id"], "Project", visibility="organization",
                                         org_id=org["id"])
        self.join_org(org["id"], alice["id"], bob, "viewer")

        artifact = self.svc.create_artifact(alice["id"], project["id"], "document", "Source Note",
                                            content_text="evidence")
        inv = self.svc.run_investigation(alice["id"], project["id"], "engineering", seed=1,
                                         n_candidates=2, title="Investigation")
        asset = self.svc.publish_knowledge(
            alice["id"], project["id"], "research_finding", "Finding",
            description="desc", content_text="result", source_artifact_id=artifact["id"],
            source_investigation_id=inv["id"], source_version=1,
            validation_status="human_authored", metadata={"k": 1})
        self.assertEqual(asset["source_project"]["id"], project["id"])
        self.assertEqual(asset["source_artifact_id"], artifact["id"])
        self.assertEqual(asset["source_investigation_id"], inv["id"])
        self.assertEqual(asset["source_version"], 1)
        self.assertEqual(asset["author"]["id"], alice["id"])
        self.assertEqual(asset["validation_status"], "human_authored")
        self.assertEqual(asset["metadata"], {"k": 1})

        listed = self.svc.list_organization_knowledge(alice["id"], org["id"])
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["assets"][0]["id"], asset["id"])

        filtered = self.svc.list_organization_knowledge(
            bob["id"], org["id"], q="result", asset_type="research_finding",
            validation_status="human_authored")
        self.assertEqual(filtered["total"], 1)

        with self.assertRaises(NotFoundError):
            self.svc.list_organization_knowledge(outsider["id"], org["id"])

    def test_dashboard_data_isolation(self):
        alice = self.reg("alice")
        carol = self.reg("carol")
        org_a = self.svc.create_organization(alice["id"], "Org A")
        org_b = self.svc.create_organization(carol["id"], "Org B")
        project_a = self.svc.create_project(alice["id"], "Project A", visibility="organization",
                                           org_id=org_a["id"])
        project_b = self.svc.create_project(carol["id"], "Project B", visibility="organization",
                                           org_id=org_b["id"])
        self.svc.create_research_programme(alice["id"], org_a["id"], "Programme A")
        self.svc.publish_knowledge(alice["id"], project_a["id"], "research_finding", "Finding A",
                                   content_text="a")
        self.svc.create_milestone(alice["id"], "Milestone A", project_reference=project_a["id"])

        dash_a = self.svc.get_org_dashboard(alice["id"], org_a["id"])
        self.assertEqual(dash_a["counts"]["research_programmes"], 1)
        self.assertEqual(dash_a["counts"]["projects"], 1)
        self.assertEqual(dash_a["counts"]["knowledge_assets"], 1)
        self.assertEqual(dash_a["counts"]["milestones"], 1)
        self.assertEqual(dash_a["metrics_basis"], "measured_from_database")

        dash_b = self.svc.get_org_dashboard(carol["id"], org_b["id"])
        self.assertEqual(dash_b["counts"]["research_programmes"], 0)
        self.assertEqual(dash_b["counts"]["projects"], 1)
        self.assertEqual(dash_b["counts"]["knowledge_assets"], 0)
        self.assertEqual(dash_b["counts"]["milestones"], 0)

        outsider = self.reg("outsider")
        with self.assertRaises(NotFoundError):
            self.svc.get_org_dashboard(outsider["id"], org_a["id"])
        with self.assertRaises(NotFoundError):
            self.svc.get_org_research_workspace(outsider["id"], org_a["id"])

        ws_a = self.svc.get_org_research_workspace(alice["id"], org_a["id"])
        self.assertEqual(ws_a["organization"]["id"], org_a["id"])
        self.assertEqual(len(ws_a["programmes"]), 1)
        self.assertEqual(len(ws_a["projects"]), 1)


if __name__ == "__main__":
    unittest.main()
