"""Phase 15 agent registry, adapters, permissions and schema tests."""

from __future__ import annotations

import json
import unittest

from chaosmind.collab.agent_adapters import (
    AgentContractError,
    DeterministicSpecialistAdapter,
    LLMAdapterInterface,
    ProviderUnavailableError,
    get_agent_adapter,
    register_agent_adapter,
    validate_agent_output,
)
from chaosmind.collab.agent_schema import (
    AGENT_SCHEMA_VERSION,
    ensure_agent_schema,
)
from chaosmind.collab.errors import (
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from tests.phase15_support import CLAIMS, OBJECTIVE, Phase15Case, make_service


class AgentAdapterContractTests(unittest.TestCase):
    def test_deterministic_adapter_is_explicitly_not_a_model(self):
        adapter = DeterministicSpecialistAdapter()
        caps = adapter.capabilities()
        self.assertTrue(adapter.deterministic)
        self.assertFalse(caps["llm"])
        self.assertFalse(caps["real_world_validation"])
        self.assertIn("not model research", caps["notes"])
        identity = adapter.identity()
        self.assertEqual(identity["provider"], "deterministic")
        self.assertTrue(identity["available"])

    def test_llm_interface_is_unavailable_by_default(self):
        adapter = LLMAdapterInterface()
        self.assertFalse(adapter.available())
        self.assertFalse(adapter.deterministic)
        self.assertEqual(adapter.provider, "unconfigured")
        brief = {"role": "researcher", "objective": "x", "seed": 0}
        with self.assertRaises(ProviderUnavailableError):
            adapter.execute(brief)

    def test_deterministic_adapter_output_is_stable(self):
        adapter = DeterministicSpecialistAdapter()
        brief = {
            "role": "researcher",
            "objective": OBJECTIVE,
            "seed": 4,
            "task_id": "t1",
            "context": {"claims": CLAIMS},
            "evidence_refs": [
                {"type": "evidence", "id": "ev-%d" % i, "label": "e"}
                for i in range(1, 5)
            ],
        }
        first = adapter.execute(brief)
        second = adapter.execute(brief)
        self.assertEqual(first["findings"], second["findings"])
        self.assertEqual(first["summary"], second["summary"])
        self.assertEqual(first["contract_version"], "1")

    def test_output_contract_rejects_bad_payloads(self):
        with self.assertRaises(AgentContractError):
            validate_agent_output({"role": "researcher"}, role="researcher")
        bad_role = {
            "role": "critic", "summary": "x", "findings": [],
            "evidence_refs": [], "questions": [], "challenges": [],
            "uncertainty": {},
        }
        with self.assertRaises(AgentContractError):
            validate_agent_output(bad_role, role="researcher")
        bad_confidence = {
            "role": "researcher", "summary": "x",
            "findings": [{"statement": "s", "confidence": 1.5}],
            "evidence_refs": [], "questions": [], "challenges": [],
            "uncertainty": {},
        }
        with self.assertRaises(AgentContractError):
            validate_agent_output(bad_confidence, role="researcher")
        bad_kind = {
            "role": "critic", "summary": "x", "findings": [],
            "evidence_refs": [], "questions": [],
            "challenges": [{"kind": "made_up", "argument": "a"}],
            "uncertainty": {},
        }
        with self.assertRaises(AgentContractError):
            validate_agent_output(bad_kind, role="critic")

    def test_adapter_registration_rejects_duplicates(self):
        registered = get_agent_adapter("deterministic_specialist")
        self.assertIsInstance(registered, DeterministicSpecialistAdapter)
        duplicate = DeterministicSpecialistAdapter()
        with self.assertRaises(ValidationError):
            register_agent_adapter(duplicate, replace=False)

    def test_unregistered_adapter_is_rejected(self):
        with self.assertRaises(ValidationError):
            get_agent_adapter("no-such-adapter")


class AgentRegistryTests(Phase15Case):
    def test_builtin_agents_are_seeded_and_listed(self):
        listing = self.svc.list_agents(self.actor_id)
        names = sorted(agent["name"] for agent in listing["agents"])
        self.assertEqual(len(listing["agents"]), 5)
        self.assertIn("inqoris-researcher", names)
        self.assertIn("inqoris-synthesizer", names)
        for agent in listing["agents"]:
            self.assertTrue(agent["is_builtin"])
            self.assertTrue(agent["deterministic"])
            self.assertEqual(agent["adapter_id"], "deterministic_specialist")

    def test_register_agent_and_conflicts(self):
        created = self.svc.register_agent(
            self.actor_id, "custom-researcher", "researcher",
            description="test agent", capabilities=["evidence_collection"],
            task_types=["evidence_review"],
        )
        agent = created["agent"]
        self.assertEqual(agent["name"], "custom-researcher")
        self.assertFalse(agent["is_builtin"])
        self.assertEqual(agent["status"], "active")
        self.assertEqual(agent["provider"], "deterministic")
        with self.assertRaises(Exception) as ctx:
            self.svc.register_agent(
                self.actor_id, "custom-researcher", "researcher")
        self.assertEqual(getattr(ctx.exception, "status", None), 409)
        with self.assertRaises(ValidationError):
            self.svc.register_agent(
                self.actor_id, "bad-role", "wizard")
        with self.assertRaises(ValidationError):
            self.svc.register_agent(
                self.actor_id, "bad-adapter", "researcher",
                adapter_id="missing-adapter")

    def test_agent_cannot_claim_unavailable_adapter(self):
        with self.assertRaises(ValidationError):
            self.svc.register_agent(
                self.actor_id, "llm-researcher", "researcher",
                adapter_id="llm_interface")

    def test_deterministic_agent_cannot_claim_a_model_id(self):
        with self.assertRaises(ValidationError):
            self.svc.register_agent(
                self.actor_id, "model-researcher", "researcher",
                model_id="not-allowed")

    def test_unknown_or_unsafe_permission_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.svc.register_agent(
                self.actor_id, "unsafe-agent", "analyst",
                permissions=["write_evidence", "delete_history"])

    def test_only_owner_can_change_custom_agent_status(self):
        agent = self.svc.register_agent(
            self.actor_id, "owner-agent", "analyst")["agent"]
        with self.assertRaises(ForbiddenError):
            self.svc.deactivate_agent(self.other_id, agent["id"])
        result = self.svc.deactivate_agent(self.actor_id, agent["id"], "test")
        self.assertEqual(result["agent"]["status"], "inactive")
        self.assertTrue(result["changed"])
        second = self.svc.deactivate_agent(self.actor_id, agent["id"], "test")
        self.assertFalse(second["changed"])
        activated = self.svc.activate_agent(self.actor_id, agent["id"])
        self.assertEqual(activated["agent"]["status"], "active")

    def test_builtin_agent_cannot_be_changed_by_a_user(self):
        builtin = self.svc.get_agent(
            self.actor_id, "inqoris-researcher")["agent"]
        with self.assertRaises(ForbiddenError):
            self.svc.deactivate_agent(self.actor_id, builtin["id"])

    def test_capability_matching_finds_role_agent(self):
        result = self.svc.match_agents(self.actor_id, "evidence_review")
        self.assertGreaterEqual(len(result["matches"]), 1)
        top = result["matches"][0]
        self.assertEqual(top["role"], "researcher")
        self.assertEqual(top["name"], "inqoris-researcher")
        self.assertTrue(top["available"])

    def test_capability_matching_requires_declared_capabilities(self):
        self.svc.register_agent(
            self.actor_id, "narrow-researcher", "researcher",
            capabilities=["evidence_collection"], task_types=["evidence_review"],
        )
        result = self.svc.match_agents(
            self.actor_id, "evidence_review",
            required_capabilities=["experiment_design"],
        )
        names = [m["name"] for m in result["matches"]]
        self.assertNotIn("narrow-researcher", names)

    def test_inactive_agent_is_not_matched(self):
        agent = self.svc.register_agent(
            self.actor_id, "paused-analyst", "analyst")["agent"]
        self.svc.deactivate_agent(self.actor_id, agent["id"])
        result = self.svc.match_agents(self.actor_id, "causal_analysis")
        names = [m["name"] for m in result["matches"]]
        self.assertNotIn("paused-analyst", names)

    def test_get_agent_by_unknown_id_raises_not_found(self):
        with self.assertRaises(NotFoundError):
            self.svc.get_agent(self.actor_id, "no-such-agent")

    def test_adapters_endpoint_lists_both_adapters(self):
        adapters = self.svc.list_agent_adapters(self.actor_id)["adapters"]
        ids = [a["adapter_id"] for a in adapters]
        self.assertIn("deterministic_specialist", ids)
        self.assertIn("llm_interface", ids)
        llm = [a for a in adapters if a["adapter_id"] == "llm_interface"][0]
        self.assertFalse(llm["available"])


class AgentMigrationTests(Phase15Case):
    def test_schema_versions_are_separate_and_stable(self):
        self.assertEqual(self.svc.db.schema_version(), 24)
        self.assertEqual(self.svc.agent_schema_version(), AGENT_SCHEMA_VERSION)
        self.assertEqual(ensure_agent_schema(self.svc.db), [])
        self.assertEqual(self.svc.agent_schema_version(), 1)

    def test_fresh_database_gets_the_same_schema(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory(prefix="phase15schema")
        try:
            svc = make_service(tmp.name)
            try:
                self.assertEqual(svc.db.schema_version(), 24)
                self.assertEqual(svc.agent_schema_version(), 1)
                with svc.db.transaction() as conn:
                    tables = {row[0] for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    ).fetchall()}
                    triggers = {row[0] for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'trigger'"
                    ).fetchall()}
                for name in ("agents", "agent_runs", "agent_tasks",
                             "agent_task_dependencies", "agent_run_evidence",
                             "agent_findings", "agent_challenges",
                             "agent_messages", "agent_execution_events"):
                    self.assertIn(name, tables)
                for name in ("agent_messages_no_update",
                             "agent_messages_no_delete",
                             "agent_execution_events_no_update",
                             "agent_execution_events_no_delete",
                             "agent_findings_immutable_content"):
                    self.assertIn(name, triggers)
            finally:
                svc.close()
        finally:
            tmp.cleanup()

    def test_messages_and_events_are_append_only(self):
        run_id = self.create_run()["run"]["id"]
        with self.svc.db.transaction() as conn:
            message = conn.execute(
                "SELECT id FROM agent_messages WHERE run_id = ? LIMIT 1",
                (run_id,)).fetchone()
            event = conn.execute(
                "SELECT id FROM agent_execution_events WHERE run_id = ? LIMIT 1",
                (run_id,)).fetchone()
        self.assertIsNotNone(message)
        self.assertIsNotNone(event)
        with self.assertRaises(Exception):
            with self.svc.db.transaction() as conn:
                conn.execute(
                    "UPDATE agent_messages SET kind = 'status' WHERE id = ?",
                    (message["id"],))
        with self.assertRaises(Exception):
            with self.svc.db.transaction() as conn:
                conn.execute("DELETE FROM agent_messages WHERE id = ?",
                             (message["id"],))
        with self.assertRaises(Exception):
            with self.svc.db.transaction() as conn:
                conn.execute(
                    "UPDATE agent_execution_events SET event = 'x' WHERE id = ?",
                    (event["id"],))
        with self.assertRaises(Exception):
            with self.svc.db.transaction() as conn:
                conn.execute("DELETE FROM agent_execution_events WHERE id = ?",
                             (event["id"],))


class AgentAPIPermissionTests(Phase15Case):
    def test_agent_endpoints_require_authentication(self):
        status, _, _ = self.dispatch("GET", "/api/agents")
        self.assertEqual(status, 401)
        status, _, _ = self.dispatch("GET", "/api/agents/adapters")
        self.assertEqual(status, 401)

    def test_authenticated_agent_list_works(self):
        status, _, body = self.dispatch("GET", "/api/agents", token=self.token)
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["count"], 5)

    def test_cross_tenant_orchestration_access_is_hidden(self):
        path = f"/api/projects/{self.project['id']}/orchestrations"
        status, _, body = self.dispatch(
            "POST", path, token=self.token,
            body={"objective": OBJECTIVE, "claims": CLAIMS},
        )
        self.assertEqual(status, 201)
        created = json.loads(body.decode("utf-8"))
        run_id = created["run"]["id"]
        self.assertEqual(len(created["tasks"]), 5)
        for suffix in ("", "/tasks", "/messages", "/result", "/report",
                       "/events", "/findings", "/challenges"):
            status, _, _ = self.dispatch(
                "GET", f"/api/orchestrations/{run_id}{suffix}",
                token=self.other_token)
            self.assertIn(status, (403, 404),
                          "unexpected status for %s" % suffix)
            self.assertNotEqual(status, 200)
        status, _, _ = self.dispatch(
            "GET", f"/api/projects/{self.project['id']}/orchestrations",
            token=self.other_token)
        self.assertIn(status, (403, 404))

    def test_unauthenticated_run_access_returns_401(self):
        created = self.create_run()
        run_id = created["run"]["id"]
        status, _, _ = self.dispatch(
            "GET", f"/api/orchestrations/{run_id}/tasks")
        self.assertEqual(status, 401)
        status, _, _ = self.dispatch(
            "POST", f"/api/orchestrations/{run_id}/run", body={})
        self.assertEqual(status, 401)


if __name__ == "__main__":
    unittest.main()
