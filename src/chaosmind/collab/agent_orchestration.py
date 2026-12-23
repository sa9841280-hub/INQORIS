"""Central multi-agent orchestrator for Phase 15.

The orchestrator owns decomposition, dependency-aware scheduling, task
ownership, retries, cancellation, resumption and resource limits. Agent
adapters receive an immutable brief and return a structured result. They get
no database handle, so they cannot write evidence, history or results.

Independent tasks run concurrently in worker threads. Results are persisted in
deterministic task order, so the stored run does not depend on which worker
finished first.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from chaosmind.reproducibility.seeding import config_fingerprint

from .agent_adapters import (
    AGENT_ROLES,
    AgentContractError,
    canonical_json,
    get_agent_adapter,
)
from .agent_communication import CHALLENGE_KINDS
from .errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    PlatformError,
    ValidationError,
)
from .security import clean_text

DEFAULT_LIMITS: Dict[str, int] = {
    "max_agents": 8,
    "max_tasks": 24,
    "max_depth": 3,
    "max_concurrency": 4,
    "task_timeout_seconds": 30,
    "run_timeout_seconds": 120,
    "max_attempts": 2,
    "max_output_bytes": 65536,
    "max_messages": 500,
    "max_delegations_per_task": 3,
}

HARD_LIMITS: Dict[str, int] = {
    "max_agents": 16,
    "max_tasks": 64,
    "max_depth": 5,
    "max_concurrency": 8,
    "task_timeout_seconds": 300,
    "run_timeout_seconds": 900,
    "max_attempts": 5,
    "max_output_bytes": 262144,
    "max_messages": 5000,
    "max_delegations_per_task": 10,
}

PLAN_STEPS = (
    ("researcher", "evidence_review", "Collect and assess evidence", ()),
    ("analyst", "causal_analysis", "Analyse causes and assumptions", ()),
    ("experimenter", "experiment_design",
     "Design discriminating experiments", ()),
    ("critic", "critique_review", "Challenge unsupported claims",
     ("researcher", "analyst", "experimenter")),
    ("synthesizer", "synthesis", "Synthesize a traceable result", ("critic",)),
)

RUN_STATUSES = ("created", "running", "paused", "completed", "failed",
                "cancelled")
TASK_STATUSES = ("pending", "running", "completed", "failed", "timeout",
                 "blocked", "cancelled")
MAX_CONTEXT_BYTES = 32 * 1024
MAX_CLAIMS = 50


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _elapsed_seconds(start_iso: Optional[str]) -> float:
    if not start_iso:
        return 0.0
    try:
        start = datetime.fromisoformat(start_iso)
    except ValueError:
        return 0.0
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    return max(0.0, (datetime.now(timezone.utc) - start).total_seconds())


def _timeout_outcome(timeout_seconds: int) -> Dict[str, Any]:
    """Outcome for a task whose adapter did not finish inside its timeout."""
    return {"status": "timeout",
            "error": {"code": "task_timeout",
                      "message": "agent exceeded the task timeout"},
            "duration_ms": int(timeout_seconds * 1000)}


def _run_adapter(adapter: Any, brief: Dict[str, Any],
                 timeout_seconds: int) -> Dict[str, Any]:
    """Execute one adapter call. Returns a serialisable outcome."""
    started = time.perf_counter()
    try:
        output = adapter.execute(brief)
    except PlatformError as exc:
        return {"status": "failed",
                "error": {"code": exc.code, "type": type(exc).__name__,
                          "message": exc.message},
                "duration_ms": int((time.perf_counter() - started) * 1000)}
    except Exception as exc:  # hostile or broken adapter
        return {"status": "failed",
                "error": {"code": "agent_adapter_error",
                          "type": type(exc).__name__,
                          "message": str(exc)[:500]},
                "duration_ms": int((time.perf_counter() - started) * 1000)}
    elapsed = int((time.perf_counter() - started) * 1000)
    if elapsed > int(timeout_seconds * 1000):
        return {"status": "timeout",
                "error": {"code": "task_timeout",
                          "message": "agent exceeded the task timeout"},
                "duration_ms": elapsed}
    return {"status": "completed", "output": output, "duration_ms": elapsed}


class AgentOrchestrationMixin:

    # ------------------------------------------------------------------
    # Limits
    # ------------------------------------------------------------------
    @staticmethod
    def _normalize_limits(limits: Any) -> Dict[str, int]:
        if limits is not None and not isinstance(limits, dict):
            raise ValidationError("limits must be a JSON object")
        result = dict(DEFAULT_LIMITS)
        for key, value in (limits or {}).items():
            if key not in DEFAULT_LIMITS:
                raise ValidationError("unknown limit: " + str(key))
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValidationError("limit %s must be an integer" % key)
            if value < 1:
                raise ValidationError("limit %s must be at least 1" % key)
            if value > HARD_LIMITS[key]:
                raise ValidationError(
                    "limit %s must not exceed %d" % (key, HARD_LIMITS[key]))
            result[key] = value
        return result

    # ------------------------------------------------------------------
    # Task rows
    # ------------------------------------------------------------------
    def _agent_task_row(self, conn: Any, task_id: str) -> Any:
        return conn.execute("SELECT * FROM agent_tasks WHERE id = ?",
                            (task_id,)).fetchone()

    def _task_dependencies(self, conn: Any, task_id: str) -> List[str]:
        return [row["depends_on_id"] for row in conn.execute(
            "SELECT depends_on_id FROM agent_task_dependencies "
            "WHERE task_id = ? ORDER BY depends_on_id", (task_id,)).fetchall()]

    def _agent_task_dict(self, conn: Any, row: Any,
                         include_payload: bool = True) -> Dict[str, Any]:
        data = {
            "id": row["id"],
            "run_id": row["run_id"],
            "parent_task_id": row["parent_task_id"],
            "agent_id": row["agent_id"],
            "role": row["role"],
            "task_type": row["task_type"],
            "title": row["title"],
            "status": row["status"],
            "depth": int(row["depth"]),
            "order_index": int(row["order_index"]),
            "attempt": int(row["attempt"]),
            "max_attempts": int(row["max_attempts"]),
            "timeout_seconds": int(row["timeout_seconds"]),
            "depends_on": self._task_dependencies(conn, row["id"]),
            "trigger_challenge_id": row["trigger_challenge_id"],
            "result": self._json_load(row["result_json"], None),
            "error": self._json_load(row["error_json"], None),
            "duration_ms": row["duration_ms"],
            "created_at": row["created_at"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
        }
        if include_payload:
            data["output"] = self._json_load(row["output_json"], None)
        return data

    # ------------------------------------------------------------------
    # Input validation
    # ------------------------------------------------------------------
    def _normalize_claims(self, claims: Any) -> List[Dict[str, Any]]:
        if claims is None:
            return []
        if not isinstance(claims, list):
            raise ValidationError("claims must be a list")
        if len(claims) > MAX_CLAIMS:
            raise ValidationError("too many claims; the limit is %d" % MAX_CLAIMS)
        cleaned: List[Dict[str, Any]] = []
        seen: set = set()
        for index, claim in enumerate(claims):
            if not isinstance(claim, dict):
                raise ValidationError("each claim must be an object")
            statement = clean_text(claim.get("statement"), "claim statement",
                                   max_length=2000)
            claim_id = clean_text(claim.get("id") or "claim-%d" % (index + 1),
                                  "claim id", max_length=64)
            if claim_id in seen:
                raise ValidationError("duplicate claim id: " + claim_id)
            seen.add(claim_id)
            evidence = []
            items = claim.get("evidence") or []
            if not isinstance(items, list):
                raise ValidationError("claim evidence must be a list")
            if len(items) > 100:
                raise ValidationError("too many evidence items in one claim")
            for item in items:
                if not isinstance(item, dict):
                    raise ValidationError("each evidence item must be an object")
                direction = item.get("direction", "supports")
                if direction not in ("supports", "contradicts"):
                    raise ValidationError(
                        "evidence direction must be supports or contradicts")
                evidence.append({
                    "id": clean_text(item.get("id"), "evidence id",
                                     max_length=200),
                    "summary": clean_text(item.get("summary"), "evidence summary",
                                          max_length=300, allow_empty=True),
                    "direction": direction,
                })
            cleaned.append({"id": claim_id, "statement": statement,
                            "evidence": evidence})
        return cleaned

    def _normalize_context(self, context: Any) -> Dict[str, Any]:
        if context is None:
            return {}
        if not isinstance(context, dict):
            raise ValidationError("context must be a JSON object")
        encoded = canonical_json(context)
        if len(encoded.encode("utf-8")) > MAX_CONTEXT_BYTES:
            raise ValidationError("context is too large")
        return json.loads(encoded)

    # ------------------------------------------------------------------
    # Creation
    # ------------------------------------------------------------------
    def _ensure_agent_idempotency_table(self, conn: Any) -> None:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS agent_idempotency_keys ("
            "project_id TEXT NOT NULL, key TEXT NOT NULL, "
            "request_hash TEXT NOT NULL, status TEXT NOT NULL, "
            "response_json TEXT, created_at REAL NOT NULL, "
            "expires_at REAL NOT NULL, PRIMARY KEY (project_id, key))"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS agent_idempotency_keys ("
            "project_id TEXT NOT NULL, key TEXT NOT NULL, "
            "request_hash TEXT NOT NULL, status TEXT NOT NULL, "
            "response_json TEXT, created_at REAL NOT NULL, "
            "expires_at REAL NOT NULL, PRIMARY KEY (project_id, key))"
        )

    def _agent_idempotency_reserve(self, project_id: str, key: str,
                                   request_hash: str,
                                   ttl_seconds: int = 3600) -> Any:
        now = time.time()
        expires = now + ttl_seconds
        try:
            with self.db.immediate_transaction() as conn:
                self._ensure_agent_idempotency_table(conn)
                row = conn.execute(
                    "SELECT request_hash, response_json, expires_at "
                    "FROM agent_idempotency_keys WHERE project_id = ? "
                    "AND key = ?", (project_id, key)).fetchone()
                if row is not None:
                    if float(row["expires_at"]) <= now:
                        conn.execute(
                            "DELETE FROM agent_idempotency_keys "
                            "WHERE project_id = ? AND key = ?",
                            (project_id, key))
                    else:
                        if row["request_hash"] != request_hash:
                            raise ConflictError(
                                "idempotency key reused with a different request")
                        if row["response_json"] is not None:
                            return ("replay",
                                    json.loads(row["response_json"]))
                        raise ConflictError(
                            "request with this idempotency key is in progress")
                conn.execute(
                    "INSERT INTO agent_idempotency_keys (project_id, key, "
                    "request_hash, status, response_json, created_at, "
                    "expires_at) VALUES (?, ?, ?, 'in_progress', NULL, ?, ?)",
                    (project_id, key, request_hash, now, expires),
                )
            return ("new", None)
        except sqlite3.IntegrityError:
            with self.db.transaction() as conn:
                row = conn.execute(
                    "SELECT request_hash, response_json, expires_at "
                    "FROM agent_idempotency_keys WHERE project_id = ? "
                    "AND key = ?", (project_id, key)).fetchone()
            if row is None:
                raise
            if row["request_hash"] != request_hash:
                raise ConflictError(
                    "idempotency key reused with a different request")
            if row["response_json"] is not None:
                return ("replay", json.loads(row["response_json"]))
            raise ConflictError(
                "request with this idempotency key is in progress")

    def _agent_idempotency_complete(self, project_id: str, key: str,
                                    response: Any) -> None:
        try:
            with self.db.transaction() as conn:
                conn.execute(
                    "UPDATE agent_idempotency_keys SET response_json = ?, "
                    "status = 'completed' WHERE project_id = ? AND key = ?",
                    (json.dumps(response, sort_keys=True), project_id, key),
                )
        except Exception:  # noqa: BLE001
            pass

    def _agent_idempotency_reserve_conn(self, conn: Any, project_id: str,
                                       key: str, request_hash: str,
                                       ttl_seconds: int = 3600) -> Any:
        self._ensure_agent_idempotency_table(conn)
        now = time.time()
        expires = now + ttl_seconds
        row = conn.execute(
            "SELECT request_hash, response_json, expires_at "
            "FROM agent_idempotency_keys WHERE project_id = ? AND key = ?",
            (project_id, key)).fetchone()
        if row is not None:
            if float(row["expires_at"]) <= now:
                conn.execute(
                    "DELETE FROM agent_idempotency_keys "
                    "WHERE project_id = ? AND key = ?", (project_id, key))
            else:
                if row["request_hash"] != request_hash:
                    raise ConflictError(
                        "idempotency key reused with a different request")
                if row["response_json"] is not None:
                    return ("replay", json.loads(row["response_json"]))
                raise ConflictError(
                    "request with this idempotency key is in progress")
        try:
            conn.execute(
                "INSERT INTO agent_idempotency_keys (project_id, key, "
                "request_hash, status, response_json, created_at, "
                "expires_at) VALUES (?, ?, ?, 'in_progress', NULL, ?, ?)",
                (project_id, key, request_hash, now, expires),
            )
        except sqlite3.IntegrityError:
            row = conn.execute(
                "SELECT request_hash, response_json, expires_at "
                "FROM agent_idempotency_keys WHERE project_id = ? AND key = ?",
                (project_id, key)).fetchone()
            if row is None:
                raise
            if row["request_hash"] != request_hash:
                raise ConflictError(
                    "idempotency key reused with a different request")
            if row["response_json"] is not None:
                return ("replay", json.loads(row["response_json"]))
            raise ConflictError(
                "request with this idempotency key is in progress")
        return ("new", None)

    def _agent_idempotency_complete_conn(self, conn: Any, project_id: str,
                                         key: str, response: Any) -> None:
        conn.execute(
            "UPDATE agent_idempotency_keys SET response_json = ?, "
            "status = 'completed' WHERE project_id = ? AND key = ?",
            (json.dumps(response, sort_keys=True), project_id, key),
        )

    def create_orchestration(
            self, actor_id: Optional[str], project_reference: str,
            objective: str,
            investigation_id: Optional[str] = None,
            context: Optional[Dict[str, Any]] = None,
            evidence: Optional[List[Dict[str, Any]]] = None,
            claims: Optional[List[Dict[str, Any]]] = None,
            seed: int = 0,
            limits: Optional[Dict[str, Any]] = None,
            auto_synthesize: bool = True,
            domain: Optional[str] = None,
            idempotency_key: Optional[str] = None) -> Dict[str, Any]:
        objective = clean_text(objective, "objective", max_length=4000)
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise ValidationError("seed must be an integer")
        if seed < 0:
            raise ValidationError("seed must not be negative")
        if not isinstance(auto_synthesize, bool):
            raise ValidationError("auto_synthesize must be a boolean")
        domain = (clean_text(domain, "domain", max_length=64) if domain else None)
        normalized_limits = self._normalize_limits(limits)
        normalized_context = self._normalize_context(context)
        normalized_claims = self._normalize_claims(claims)
        if normalized_claims:
            normalized_context["claims"] = normalized_claims
        claim_evidence = [
            {"type": "evidence", "id": item["id"],
             "label": item["summary"] or item["id"]}
            for claim in normalized_claims for item in claim["evidence"]
        ]
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            project = self._require_project_role(
                conn, project_reference, actor["id"], "contributor")
            if investigation_id:
                investigation = conn.execute(
                    "SELECT * FROM investigations WHERE id = ?",
                    (investigation_id,)).fetchone()
                if (investigation is None
                        or investigation["project_id"] != project["id"]):
                    raise NotFoundError("investigation not found in this project")
            self._ensure_builtin_agents(conn)
            if idempotency_key:
                request_hash = hashlib.sha256(json.dumps({
                    "objective": objective,
                    "context": normalized_context,
                    "evidence": claim_evidence,
                    "seed": seed,
                    "limits": normalized_limits,
                    "domain": domain,
                    "investigation_id": investigation_id,
                    "auto_synthesize": auto_synthesize,
                }, sort_keys=True).encode("utf-8")).hexdigest()
                status, replay = self._agent_idempotency_reserve_conn(
                    conn, project["id"], idempotency_key, request_hash)
                if status == "replay" and replay is not None:
                    return replay
            run_id = self.new_id()
            now = self.now_iso()
            fingerprint = config_fingerprint({
                "objective": objective,
                "context": normalized_context,
                "evidence": claim_evidence,
                "seed": seed,
                "limits": normalized_limits,
                "domain": domain,
            })
            conn.execute(
                "INSERT INTO agent_runs (id, project_id, investigation_id, "
                "objective, status, limits_json, seed, config_fingerprint, "
                "auto_synthesize, resume_count, cancel_reason, result_json, "
                "report_markdown, result_digest, error_json, created_by, "
                "created_at, started_at, finished_at, updated_at, version) "
                "VALUES (?, ?, ?, ?, 'created', ?, ?, ?, ?, 0, NULL, NULL, "
                "NULL, NULL, NULL, ?, ?, NULL, NULL, ?, 1)",
                (run_id, project["id"], investigation_id or None, objective,
                 json.dumps(normalized_limits, sort_keys=True), seed,
                 fingerprint, 1 if auto_synthesize else 0, actor["id"],
                 now, now),
            )
            self._add_run_evidence(
                conn, run_id, project["id"],
                (evidence or []) + claim_evidence,
                source="user", added_by=actor["id"])
            step_keys: Dict[str, str] = {}
            task_rows: List[Any] = []
            for order, (role, task_type, title, depends) in enumerate(PLAN_STEPS):
                agent = self._select_agent(conn, role, task_type, domain)
                if agent is None:
                    raise ValidationError(
                        "no active %s agent supports task type %s"
                        % (role, task_type))
                task_id = self.new_id()
                step_keys[role] = task_id
                brief = {
                    "objective": objective,
                    "task_type": task_type,
                    "role": role,
                    "domain": domain,
                    "seed": seed,
                    "context": normalized_context,
                    "limits": normalized_limits,
                }
                conn.execute(
                    "INSERT INTO agent_tasks (id, run_id, parent_task_id, "
                    "agent_id, role, task_type, title, brief_json, status, "
                    "depth, order_index, attempt, max_attempts, "
                    "timeout_seconds, result_json, output_json, error_json, "
                    "duration_ms, trigger_challenge_id, created_at, "
                    "started_at, finished_at, updated_at) VALUES "
                    "(?, ?, NULL, ?, ?, ?, ?, ?, 'pending', 1, ?, 0, ?, ?, "
                    "NULL, NULL, NULL, NULL, NULL, ?, NULL, NULL, ?)",
                    (task_id, run_id, agent["id"], role, task_type, title,
                     json.dumps(brief, sort_keys=True), order,
                     normalized_limits["max_attempts"],
                     normalized_limits["task_timeout_seconds"], now, now),
                )
                for dependency_role in depends:
                    conn.execute(
                        "INSERT INTO agent_task_dependencies "
                        "(task_id, depends_on_id, created_at) VALUES (?, ?, ?)",
                        (task_id, step_keys[dependency_role], now))
                task_rows.append(self._agent_task_row(conn, task_id))
            for row in task_rows:
                self._agent_message(
                    conn, run_id, sender_type="orchestrator",
                    sender_id="orchestrator", kind="task_assigned",
                    task_id=row["id"],
                    recipient_type="agent", recipient_id=row["agent_id"],
                    payload={"task_type": row["task_type"],
                             "role": row["role"],
                             "title": row["title"],
                             "depends_on": self._task_dependencies(
                                 conn, row["id"])},
                )
            self._agent_event(
                conn, run_id, "run.created", actor_id=actor["id"],
                details={"objective": objective, "tasks": len(task_rows),
                         "limits": normalized_limits})
            self._activity(
                conn, actor["id"], "agent.orchestration_created",
                project_id=project["id"], target_type="agent_run",
                target_id=run_id, summary="created orchestration run",
                metadata={"tasks": len(task_rows)})
            run_row = self._agent_run_row(conn, run_id)
            result = {
                "run": self._agent_run_dict(run_row),
                "tasks": [self._agent_task_dict(conn, row, False)
                          for row in task_rows],
            }
            if idempotency_key:
                self._agent_idempotency_complete_conn(
                    conn, project["id"], idempotency_key, result)
            return result

    # ------------------------------------------------------------------
    # Reading
    # ------------------------------------------------------------------
    def list_orchestrations(self, actor_id: Optional[str],
                            project_reference: Optional[str] = None,
                            status: Optional[str] = None) -> Dict[str, Any]:
        if status is not None and status not in RUN_STATUSES:
            raise ValidationError("unknown run status filter")
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            clauses = []
            params: List[Any] = []
            if project_reference:
                project = self._require_project_view(
                    conn, project_reference, actor["id"])
                clauses.append("project_id = ?")
                params.append(project["id"])
            if status:
                clauses.append("status = ?")
                params.append(status)
            where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
            rows = conn.execute(
                "SELECT * FROM agent_runs" + where +
                " ORDER BY created_at DESC, id", params).fetchall()
            visible = []
            for row in rows:
                try:
                    self._require_project_role(
                        conn, row["project_id"], actor["id"], "viewer")
                except (ForbiddenError, NotFoundError):
                    continue
                visible.append(self._agent_run_dict(row))
            return {"runs": visible, "count": len(visible)}

    def get_orchestration(self, actor_id: Optional[str],
                          run_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            run = self._require_run_access(conn, run_id, actor_id, "viewer")
            counts = {status: 0 for status in TASK_STATUSES}
            for row in conn.execute(
                    "SELECT status, COUNT(*) AS n FROM agent_tasks "
                    "WHERE run_id = ? GROUP BY status", (run_id,)).fetchall():
                counts[row["status"]] = int(row["n"])
            finding_count = conn.execute(
                "SELECT COUNT(*) AS n FROM agent_findings WHERE run_id = ?",
                (run_id,)).fetchone()["n"]
            challenge_count = conn.execute(
                "SELECT COUNT(*) AS n FROM agent_challenges WHERE run_id = ?",
                (run_id,)).fetchone()["n"]
            return {
                "run": self._agent_run_dict(run),
                "task_counts": counts,
                "findings": int(finding_count),
                "challenges": int(challenge_count),
            }

    def list_orchestration_tasks(self, actor_id: Optional[str],
                                 run_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            self._require_run_access(conn, run_id, actor_id, "viewer")
            rows = conn.execute(
                "SELECT * FROM agent_tasks WHERE run_id = ? "
                "ORDER BY order_index, id", (run_id,)).fetchall()
            tasks = [self._agent_task_dict(conn, row) for row in rows]
            return {"run_id": run_id, "tasks": tasks, "count": len(tasks)}

    def orchestration_events(self, actor_id: Optional[str],
                             run_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            self._require_run_access(conn, run_id, actor_id, "viewer")
            rows = conn.execute(
                "SELECT * FROM agent_execution_events WHERE run_id = ? "
                "ORDER BY sequence", (run_id,)).fetchall()
            events = [{
                "id": row["id"],
                "sequence": int(row["sequence"]),
                "event": row["event"],
                "severity": row["severity"],
                "task_id": row["task_id"],
                "agent_id": row["agent_id"],
                "details": self._json_load(row["details_json"], {}),
                "actor_id": row["actor_id"],
                "created_at": row["created_at"],
            } for row in rows]
            return {"run_id": run_id, "events": events, "count": len(events)}

    # ------------------------------------------------------------------
    # Scheduling
    # ------------------------------------------------------------------
    def _ready_tasks(self, conn: Any, run: Any) -> List[Any]:
        rows = conn.execute(
            "SELECT * FROM agent_tasks WHERE run_id = ? AND status = 'pending' "
            "ORDER BY order_index, created_at, id", (run["id"],)).fetchall()
        ready: List[Any] = []
        terminal_failure = ("failed", "timeout", "blocked", "cancelled")
        for row in rows:
            deps = conn.execute(
                "SELECT t.status FROM agent_task_dependencies d "
                "JOIN agent_tasks t ON t.id = d.depends_on_id "
                "WHERE d.task_id = ?", (row["id"],)).fetchall()
            if any(dep["status"] in terminal_failure for dep in deps):
                conn.execute(
                    "UPDATE agent_tasks SET status = 'blocked', "
                    "updated_at = ? WHERE id = ?",
                    (self.now_iso(), row["id"]))
                self._agent_event(
                    conn, run["id"], "task.blocked", task_id=row["id"],
                    agent_id=row["agent_id"], severity="warning",
                    details={"reason": "dependency did not complete"})
                continue
            if all(dep["status"] == "completed" for dep in deps):
                ready.append(row)
        return ready

    def _task_brief(self, conn: Any, run: Any, task: Any,
                    agent: Any) -> Dict[str, Any]:
        brief = self._json_load(task["brief_json"], {})
        brief = dict(brief)
        brief.update({
            "task_id": task["id"],
            "run_id": run["id"],
            "role": task["role"],
            "agent_name": agent["name"],
            "timeout_seconds": int(task["timeout_seconds"]),
            "evidence_refs": self._run_evidence_refs(conn, run["id"]),
        })
        if task["role"] in ("critic", "synthesizer"):
            findings = conn.execute(
                "SELECT * FROM agent_findings WHERE run_id = ? "
                "ORDER BY created_at, id", (run["id"],)).fetchall()
            brief["prior_findings"] = [{
                "id": row["id"],
                "task_id": row["task_id"],
                "agent_id": row["agent_id"],
                "claim_id": row["claim_id"],
                "statement": row["statement"],
                "status": row["status"],
                "confidence": float(row["confidence"]),
                "evidence_support": self._json_load(
                    row["evidence_support_json"], []),
                "evidence_contradict": self._json_load(
                    row["evidence_contradict_json"], []),
                "assumptions": self._json_load(row["assumptions_json"], []),
                "limitations": self._json_load(row["limitations_json"], []),
            } for row in findings]
            designs = []
            for row in conn.execute(
                    "SELECT * FROM agent_tasks WHERE run_id = ? AND "
                    "role = 'experimenter' AND output_json IS NOT NULL "
                    "ORDER BY order_index", (run["id"],)).fetchall():
                output = self._json_load(row["output_json"], {}) or {}
                for design in output.get("experiments") or []:
                    if isinstance(design, dict):
                        designs.append(design)
            brief["prior_experiments"] = designs
        if task["role"] == "synthesizer":
            challenges = conn.execute(
                "SELECT * FROM agent_challenges WHERE run_id = ? "
                "ORDER BY created_at, id", (run["id"],)).fetchall()
            brief["prior_challenges"] = [{
                "id": row["id"],
                "finding_id": row["finding_id"],
                "kind": row["kind"],
                "argument": row["argument"],
                "status": row["status"],
            } for row in challenges]
        if task["trigger_challenge_id"]:
            challenge = conn.execute(
                "SELECT * FROM agent_challenges WHERE id = ?",
                (task["trigger_challenge_id"],)).fetchone()
            if challenge is not None:
                context = dict(brief.get("context") or {})
                context["challenge_context"] = {
                    "kind": challenge["kind"],
                    "argument": challenge["argument"],
                }
                focus = []
                if challenge["finding_id"]:
                    finding = conn.execute(
                        "SELECT claim_id FROM agent_findings WHERE id = ?",
                        (challenge["finding_id"],)).fetchone()
                    if finding is not None and finding["claim_id"]:
                        focus.append(finding["claim_id"])
                if focus:
                    context["focus_claim_ids"] = focus
                brief["context"] = context
        return brief

    # ------------------------------------------------------------------
    # Task execution
    # ------------------------------------------------------------------
    def _execute_tasks(self, conn: Any, run: Any, tasks: List[Any],
                       actor_id: str) -> None:
        prepared = []
        now = self.now_iso()
        for task in tasks:
            agent = self._agent_row(conn, task["agent_id"])
            adapter = get_agent_adapter(agent["adapter_id"])
            brief = self._task_brief(conn, run, task, agent)
            conn.execute(
                "UPDATE agent_tasks SET status = 'running', started_at = ?, "
                "updated_at = ?, attempt = attempt + 1 WHERE id = ?",
                (now, now, task["id"]))
            self._agent_event(
                conn, run["id"], "task.started", task_id=task["id"],
                agent_id=agent["id"],
                details={"attempt": int(task["attempt"]) + 1,
                         "task_type": task["task_type"]})
            prepared.append((task, agent, adapter, brief))
        limits = self._json_load(run["limits_json"], DEFAULT_LIMITS)
        workers = min(int(limits.get("max_concurrency", 1)), len(prepared))
        outcomes: Dict[str, Dict[str, Any]] = {}
        # A worker thread cannot be killed from Python. The scheduler therefore
        # waits no longer than each task timeout, records a timeout outcome and
        # stops waiting for the rest. A non-cooperative adapter thread can keep
        # running in the background; its result is discarded and never stored.
        pool = ThreadPoolExecutor(max_workers=max(1, workers))
        started = time.monotonic()
        try:
            futures = {
                pool.submit(_run_adapter, item[2], item[3],
                            int(item[0]["timeout_seconds"])): item[0]
                for item in prepared
            }
            for future, task in futures.items():
                timeout_seconds = int(task["timeout_seconds"])
                remaining = timeout_seconds - (time.monotonic() - started)
                if remaining <= 0:
                    future.cancel()
                    outcomes[task["id"]] = _timeout_outcome(timeout_seconds)
                    continue
                try:
                    outcomes[task["id"]] = future.result(timeout=remaining)
                except FuturesTimeoutError:
                    future.cancel()
                    outcomes[task["id"]] = _timeout_outcome(timeout_seconds)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        for task, agent, adapter, brief in prepared:
            self._persist_task_outcome(
                conn, run, self._agent_task_row(conn, task["id"]), agent,
                outcomes[task["id"]], actor_id)

    def _persist_task_outcome(self, conn: Any, run: Any, task: Any,
                              agent: Any, outcome: Dict[str, Any],
                              actor_id: str) -> None:
        now = self.now_iso()
        limits = self._json_load(run["limits_json"], DEFAULT_LIMITS)
        status = outcome.get("status", "failed")
        if status != "completed":
            error = outcome.get("error") or {"code": "agent_adapter_error",
                                             "message": "agent failed"}
            if int(task["attempt"]) < int(task["max_attempts"]):
                conn.execute(
                    "UPDATE agent_tasks SET status = 'pending', "
                    "error_json = ?, duration_ms = ?, updated_at = ? "
                    "WHERE id = ?",
                    (json.dumps(error, sort_keys=True),
                     outcome.get("duration_ms"), now, task["id"]))
                self._agent_event(
                    conn, run["id"], "task.retry", task_id=task["id"],
                    agent_id=agent["id"], severity="warning",
                    details={"error": error,
                             "attempt": int(task["attempt"])})
                self._agent_message(
                    conn, run["id"], sender_type="agent",
                    sender_id=agent["id"], kind="failure",
                    task_id=task["id"], payload={
                        "error": error,
                        "attempt": int(task["attempt"]),
                        "will_retry": True})
                return
            final_status = "timeout" if status == "timeout" else "failed"
            conn.execute(
                "UPDATE agent_tasks SET status = ?, error_json = ?, "
                "duration_ms = ?, finished_at = ?, updated_at = ? WHERE id = ?",
                (final_status, json.dumps(error, sort_keys=True),
                 outcome.get("duration_ms"), now, now, task["id"]))
            self._agent_event(
                conn, run["id"], "task.failed", task_id=task["id"],
                agent_id=agent["id"], severity="error",
                details={"error": error, "status": final_status})
            self._agent_message(
                conn, run["id"], sender_type="agent", sender_id=agent["id"],
                kind="failure", task_id=task["id"],
                payload={"error": error, "will_retry": False,
                         "status": final_status})
            return
        output = outcome["output"]
        try:
            size = len(canonical_json(output).encode("utf-8"))
        except ValidationError:
            size = 0
        if size > int(limits.get("max_output_bytes", 65536)):
            error = {"code": "agent_output_too_large",
                     "message": "agent output exceeds the run limit"}
            conn.execute(
                "UPDATE agent_tasks SET status = 'failed', error_json = ?, "
                "updated_at = ? WHERE id = ?",
                (json.dumps(error, sort_keys=True), now, task["id"]))
            self._agent_event(
                conn, run["id"], "task.failed", task_id=task["id"],
                agent_id=agent["id"], severity="error", details=error)
            return
        findings, challenges = self._record_agent_output(
            conn, run, task, agent, output, limits)
        summary = {
            "summary": output.get("summary", "")[:500],
            "findings": findings,
            "challenges": challenges,
            "uncertainty": output.get("uncertainty") or {},
            "contract_version": output.get("contract_version"),
            "output_digest": config_fingerprint(
                {"output": output, "task_type": task["task_type"]}),
        }
        conn.execute(
            "UPDATE agent_tasks SET status = 'completed', output_json = ?, "
            "result_json = ?, duration_ms = ?, finished_at = ?, "
            "updated_at = ? WHERE id = ?",
            (canonical_json(output), json.dumps(summary, sort_keys=True),
             outcome.get("duration_ms"), now, now, task["id"]))
        self._agent_event(
            conn, run["id"], "task.completed", task_id=task["id"],
            agent_id=agent["id"],
            details={"findings": findings, "challenges": challenges,
                     "duration_ms": outcome.get("duration_ms")})
        self._agent_message(
            conn, run["id"], sender_type="agent", sender_id=agent["id"],
            kind="task_result", task_id=task["id"],
            payload={"summary": summary["summary"],
                     "findings": findings,
                     "challenges": challenges,
                     "uncertainty": summary["uncertainty"]})

    # ------------------------------------------------------------------
    # Output ingestion
    # ------------------------------------------------------------------
    def _record_agent_output(self, conn: Any, run: Any, task: Any,
                             agent: Any, output: Dict[str, Any],
                             limits: Dict[str, Any]) -> tuple:
        finding_ids: List[str] = []
        challenge_count = 0
        known = {(ref["type"], ref["id"])
                 for ref in self._run_evidence_refs(conn, run["id"])}
        reported = output.get("evidence_refs") or []
        unknown = [ref.get("id") for ref in reported
                   if isinstance(ref, dict)
                   and (ref.get("type", "evidence"), ref.get("id")) not in known]
        if unknown:
            self._agent_event(
                conn, run["id"], "agent.unverified_evidence_ref",
                task_id=task["id"], agent_id=agent["id"], severity="warning",
                details={"refs": unknown[:20],
                         "reason": "agents cannot add evidence to the run"})
        for item in (output.get("findings") or [])[:50]:
            finding_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO agent_findings (id, run_id, task_id, agent_id, "
                "claim_id, statement, rationale, status, confidence, "
                "evidence_support_json, evidence_contradict_json, "
                "experiment_refs_json, validation_refs_json, "
                "assumptions_json, limitations_json, uncertainty_json, "
                "created_at, status_updated_at) VALUES "
                "(?, ?, ?, ?, ?, ?, ?, 'reported', ?, ?, ?, '[]', '[]', ?, "
                "?, ?, ?, ?)",
                (finding_id, run["id"], task["id"], agent["id"],
                 item.get("claim_id"), item["statement"],
                 item.get("rationale"), float(item.get("confidence", 0.0)),
                 canonical_json(item.get("evidence_support") or []),
                 canonical_json(item.get("evidence_contradict") or []),
                 canonical_json(item.get("assumptions") or []),
                 canonical_json(item.get("limitations") or []),
                 canonical_json(output.get("uncertainty") or {}),
                 now, now),
            )
            finding_ids.append(finding_id)
            self._agent_message(
                conn, run["id"], sender_type="agent", sender_id=agent["id"],
                kind="finding", task_id=task["id"],
                payload={"finding_id": finding_id,
                         "claim_id": item.get("claim_id"),
                         "statement": item["statement"],
                         "confidence": float(item.get("confidence", 0.0)),
                         "status": "reported"},
                evidence_refs=[
                    {"type": ref.get("type", "evidence"), "id": ref.get("id")}
                    for ref in (item.get("evidence_support") or [])
                    if isinstance(ref, dict) and ref.get("id")],
            )
        questions = output.get("questions") or []
        if questions:
            self._agent_message(
                conn, run["id"], sender_type="agent", sender_id=agent["id"],
                kind="question", task_id=task["id"],
                payload={"questions": [q for q in questions if isinstance(q, str)][:20]})
        hypotheses = output.get("hypotheses") or []
        if hypotheses:
            self._agent_message(
                conn, run["id"], sender_type="agent", sender_id=agent["id"],
                kind="hypothesis", task_id=task["id"],
                payload={"hypotheses": [
                    h for h in hypotheses if isinstance(h, (str, dict))][:20]})
        if output.get("challenges"):
            challenge_count = self._record_challenges(
                conn, run, task, agent, output, limits)
        self._record_delegations(conn, run, task, agent, output, limits)
        return len(finding_ids), challenge_count

    def _record_delegations(self, conn: Any, run: Any, task: Any,
                            agent: Any, output: Dict[str, Any],
                            limits: Dict[str, Any]) -> None:
        requests = output.get("delegations") or []
        if not isinstance(requests, list) or not requests:
            return
        created = 0
        for request in requests:
            if created >= int(limits.get("max_delegations_per_task", 3)):
                self._agent_event(
                    conn, run["id"], "delegation.rejected",
                    task_id=task["id"], agent_id=agent["id"],
                    severity="warning",
                    details={"reason": "delegation limit per task reached"})
                break
            if not isinstance(request, dict):
                continue
            role = request.get("role")
            task_type = clean_text(request.get("task_type") or "",
                                   "task_type", max_length=64)
            if role not in AGENT_ROLES or not task_type:
                self._agent_event(
                    conn, run["id"], "delegation.rejected",
                    task_id=task["id"], agent_id=agent["id"],
                    severity="warning",
                    details={"reason": "invalid delegation request"})
                continue
            created += int(self._maybe_create_followup(
                conn, run, task, role, task_type,
                request.get("brief") if isinstance(request.get("brief"), dict)
                else {}, None, reason="agent delegation"))

    def _record_challenges(self, conn: Any, run: Any, task: Any,
                           agent: Any, output: Dict[str, Any],
                           limits: Dict[str, Any]) -> int:
        created = 0
        for item in (output.get("challenges") or [])[:30]:
            challenge_id = self.new_id()
            now = self.now_iso()
            finding_ref = item.get("finding_ref")
            finding = (conn.execute(
                "SELECT * FROM agent_findings WHERE id = ? AND run_id = ?",
                (finding_ref, run["id"])).fetchone()
                if finding_ref else None)
            conn.execute(
                "INSERT INTO agent_challenges (id, run_id, finding_id, "
                "raised_by_task, raised_by_agent, kind, argument, target_kind, "
                "target_ref, evidence_refs_json, verification_json, status, "
                "resolution, resolved_by, resolved_at, created_at) VALUES "
                "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '{}', 'open', NULL, NULL, "
                "NULL, ?)",
                (challenge_id, run["id"],
                 finding["id"] if finding is not None else None,
                 task["id"], agent["id"], item["kind"], item["argument"],
                 "experiment" if item.get("target_kind") == "experiment"
                 else "finding",
                 item.get("target_ref"),
                 canonical_json(item.get("evidence_refs") or []), now),
            )
            created += 1
            self._agent_message(
                conn, run["id"], sender_type="agent", sender_id=agent["id"],
                kind="challenge", task_id=task["id"],
                payload={"challenge_id": challenge_id,
                         "finding_id": finding["id"] if finding else None,
                         "kind": item["kind"],
                         "argument": item["argument"]})
            self._verify_and_resolve_challenge(
                conn, run, challenge_id, limits)
        return created

    # ------------------------------------------------------------------
    # Challenge verification (evidence-based, no voting)
    # ------------------------------------------------------------------
    def _verify_challenge(self, conn: Any, run: Any,
                          challenge: Any) -> Dict[str, Any]:
        kind = challenge["kind"]
        registry = {(ref["type"], ref["id"])
                    for ref in self._run_evidence_refs(conn, run["id"])}
        finding = None
        if challenge["finding_id"]:
            finding = conn.execute(
                "SELECT * FROM agent_findings WHERE id = ?",
                (challenge["finding_id"],)).fetchone()
        if kind in ("unsupported_claim", "conflicting_evidence",
                    "missing_assumption"):
            if finding is None:
                return {"verified": False,
                        "reason": "target finding does not exist"}
            support = self._json_load(finding["evidence_support_json"], [])
            against = self._json_load(finding["evidence_contradict_json"], [])
            cited = self._json_load(challenge["evidence_refs_json"], [])
            unknown = [ref for ref in cited
                       if isinstance(ref, dict)
                       and (ref.get("type", "evidence"), ref.get("id"))
                       not in registry]
            if kind == "unsupported_claim":
                if not support and not against:
                    return {"verified": True,
                            "reason": "finding has no evidence reference"}
                if unknown:
                    return {"verified": True,
                            "reason": "finding cites evidence that is not in "
                                      "the run record",
                            "unknown_refs": [ref.get("id") for ref in unknown]}
                return {"verified": False,
                        "reason": "finding cites evidence present in the run "
                                  "record"}
            if kind == "conflicting_evidence":
                known_support = [r for r in support
                                 if (r.get("type", "evidence"), r.get("id"))
                                 in registry]
                known_against = [r for r in against
                                 if (r.get("type", "evidence"), r.get("id"))
                                 in registry]
                if known_support and known_against:
                    statement = (finding["statement"] or "").lower()
                    if not any(word in statement for word in
                               ("contradict", "conflict", "mixed", "however")):
                        return {"verified": True,
                                "reason": "finding holds supporting and "
                                          "contradicting evidence and does not "
                                          "report the conflict",
                                "support": len(known_support),
                                "contradict": len(known_against)}
                return {"verified": False,
                        "reason": "the record does not show both supporting "
                                  "and contradicting evidence"}
            if kind == "missing_assumption":
                assumptions = self._json_load(finding["assumptions_json"], [])
                limitations = self._json_load(finding["limitations_json"], [])
                if not assumptions and not limitations:
                    return {"verified": True,
                            "reason": "finding lists no assumption or limitation"}
                return {"verified": False,
                        "reason": "finding states assumptions or limitations"}
        designs: List[Dict[str, Any]] = []
        for row in conn.execute(
                "SELECT output_json FROM agent_tasks WHERE run_id = ? AND "
                "role = 'experimenter' AND output_json IS NOT NULL "
                "ORDER BY order_index", (run["id"],)).fetchall():
            output = self._json_load(row["output_json"], {}) or {}
            designs.extend([d for d in (output.get("experiments") or [])
                            if isinstance(d, dict)])
        target = challenge["target_ref"]
        design = next((d for d in designs if d.get("title") == target), None)
        if design is None:
            return {"verified": False,
                    "reason": "named experiment design was not found"}
        if kind == "weak_methodology":
            if not (design.get("success_criteria") or []):
                return {"verified": True,
                        "reason": "experiment design has no success criteria"}
            return {"verified": False,
                    "reason": "experiment design states success criteria"}
        if kind == "incomplete_comparison":
            if not (design.get("limitations") or []):
                return {"verified": True,
                        "reason": "experiment design names no limitation or "
                                  "baseline comparison"}
            return {"verified": False,
                    "reason": "experiment design states its limitations"}
        return {"verified": False, "reason": "unverifiable challenge kind"}

    def _verify_and_resolve_challenge(self, conn: Any, run: Any,
                                      challenge_id: str,
                                      limits: Dict[str, Any]) -> None:
        challenge = conn.execute(
            "SELECT * FROM agent_challenges WHERE id = ?",
            (challenge_id,)).fetchone()
        verification = self._verify_challenge(conn, run, challenge)
        now = self.now_iso()
        if verification["verified"]:
            status = "accepted"
            resolution = ("Accepted by structural evidence check: "
                          + verification["reason"])
        else:
            status = "rejected"
            resolution = ("Rejected by structural evidence check: "
                          + verification["reason"])
        conn.execute(
            "UPDATE agent_challenges SET status = ?, verification_json = ?, "
            "resolution = ?, resolved_at = ? WHERE id = ?",
            (status, json.dumps(verification, sort_keys=True), resolution,
             now, challenge["id"]))
        self._agent_event(
            conn, run["id"], "challenge.verified",
            task_id=challenge["raised_by_task"],
            details={"challenge_id": challenge["id"], "status": status,
                     "reason": verification["reason"]})
        if challenge["finding_id"] and status == "accepted":
            new_status = {
                "unsupported_claim": "insufficient_evidence",
                "conflicting_evidence": "needs_human",
                "missing_assumption": "unresolved",
            }.get(challenge["kind"])
            if new_status:
                conn.execute(
                    "UPDATE agent_findings SET status = ?, "
                    "status_updated_at = ? WHERE id = ?",
                    (new_status, now, challenge["finding_id"]))
        self._agent_message(
            conn, run["id"], sender_type="orchestrator",
            sender_id="orchestrator", kind="review_decision",
            task_id=challenge["raised_by_task"],
            payload={"challenge_id": challenge["id"], "decision": status,
                     "resolution": resolution,
                     "finding_status": conn.execute(
                         "SELECT status FROM agent_findings WHERE id = ?",
                         (challenge["finding_id"],)).fetchone()["status"]
                     if challenge["finding_id"] else None})
        if status == "accepted":
            role = ("experimenter" if challenge["kind"] in (
                "conflicting_evidence", "weak_methodology",
                "incomplete_comparison") else "researcher")
            task_type = ("experiment_design"
                         if role == "experimenter" else "re_verification")
            self._maybe_create_followup(
                conn, run, conn.execute(
                    "SELECT * FROM agent_tasks WHERE id = ?",
                    (challenge["raised_by_task"],)).fetchone(),
                role, task_type, {}, challenge["id"],
                reason="accepted challenge")

    def _maybe_create_followup(self, conn: Any, run: Any, parent_task: Any,
                               role: str, task_type: str,
                               extra_brief: Dict[str, Any],
                               challenge_id: Optional[str],
                               reason: str) -> Optional[str]:
        limits = self._json_load(run["limits_json"], DEFAULT_LIMITS)
        if parent_task is None:
            return None
        depth = int(parent_task["depth"]) + 1
        if depth > int(limits.get("max_depth", 3)):
            self._agent_event(
                conn, run["id"], "delegation.rejected",
                task_id=parent_task["id"], severity="warning",
                details={"reason": "maximum execution depth reached",
                         "depth": depth})
            return None
        total = conn.execute(
            "SELECT COUNT(*) AS n FROM agent_tasks WHERE run_id = ?",
            (run["id"],)).fetchone()["n"]
        if total >= int(limits.get("max_tasks", 24)):
            self._agent_event(
                conn, run["id"], "delegation.rejected",
                task_id=parent_task["id"], severity="warning",
                details={"reason": "maximum task count reached"})
            return None
        agent = self._select_agent(conn, role, task_type)
        if agent is None:
            self._agent_event(
                conn, run["id"], "delegation.rejected",
                task_id=parent_task["id"], severity="warning",
                details={"reason": "no active agent for %s" % role})
            return None
        max_order = conn.execute(
            "SELECT COALESCE(MAX(order_index), 0) AS n FROM agent_tasks "
            "WHERE run_id = ?", (run["id"],)).fetchone()["n"]
        brief = {
            "objective": run["objective"],
            "task_type": task_type,
            "role": role,
            "seed": int(run["seed"]),
            "context": self._json_load(parent_task["brief_json"], {}).get(
                "context", {}),
            "limits": limits,
        }
        brief.update(extra_brief or {})
        task_id = self.new_id()
        now = self.now_iso()
        conn.execute(
            "INSERT INTO agent_tasks (id, run_id, parent_task_id, agent_id, "
            "role, task_type, title, brief_json, status, depth, order_index, "
            "attempt, max_attempts, timeout_seconds, result_json, "
            "output_json, error_json, duration_ms, trigger_challenge_id, "
            "created_at, started_at, finished_at, updated_at) VALUES "
            "(?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, 0, ?, ?, NULL, NULL, "
            "NULL, NULL, ?, ?, NULL, NULL, ?)",
            (task_id, run["id"], parent_task["id"], agent["id"], role,
             task_type, "Follow-up: " + reason, json.dumps(brief, sort_keys=True),
             depth, int(max_order) + 1, limits["max_attempts"],
             limits["task_timeout_seconds"], challenge_id, now, now),
        )
        conn.execute(
            "INSERT INTO agent_task_dependencies (task_id, depends_on_id, "
            "created_at) VALUES (?, ?, ?)",
            (task_id, parent_task["id"], now))
        for row in conn.execute(
                "SELECT id FROM agent_tasks WHERE run_id = ? AND "
                "role = 'synthesizer' AND status = 'pending'",
                (run["id"],)).fetchall():
            conn.execute(
                "INSERT OR IGNORE INTO agent_task_dependencies "
                "(task_id, depends_on_id, created_at) VALUES (?, ?, ?)",
                (row["id"], task_id, now))
        self._agent_message(
            conn, run["id"], sender_type="orchestrator",
            sender_id="orchestrator", kind="task_assigned", task_id=task_id,
            recipient_type="agent", recipient_id=agent["id"],
            payload={"task_type": task_type, "role": role,
                     "reason": reason, "challenge_id": challenge_id,
                     "depth": depth})
        self._agent_event(
            conn, run["id"], "task.created", task_id=task_id,
            agent_id=agent["id"],
            details={"reason": reason, "depth": depth,
                     "parent_task_id": parent_task["id"],
                     "challenge_id": challenge_id})
        return task_id

    # ------------------------------------------------------------------
    # Run driving
    # ------------------------------------------------------------------
    def _drive_run(self, conn: Any, run: Any, actor_id: str,
                   max_steps: Optional[int] = None) -> Any:
        limits = self._json_load(run["limits_json"], DEFAULT_LIMITS)
        if run["status"] in ("completed", "cancelled"):
            raise ConflictError("orchestration run is already closed")
        now = self.now_iso()
        conn.execute(
            "UPDATE agent_runs SET status = 'running', "
            "started_at = COALESCE(started_at, ?), updated_at = ? WHERE id = ?",
            (now, now, run["id"]))
        self._agent_event(conn, run["id"], "run.started", actor_id=actor_id)
        steps = 0
        while True:
            current = self._agent_run_row(conn, run["id"])
            if current["status"] == "cancelled":
                break
            if _elapsed_seconds(current["started_at"]) > float(
                    limits["run_timeout_seconds"]):
                error = {"code": "run_timeout",
                         "message": "orchestration exceeded the run timeout"}
                conn.execute(
                    "UPDATE agent_runs SET status = 'failed', error_json = ?, "
                    "updated_at = ?, finished_at = ? WHERE id = ?",
                    (json.dumps(error, sort_keys=True), self.now_iso(),
                     self.now_iso(), run["id"]))
                self._agent_event(
                    conn, run["id"], "run.timeout", severity="error",
                    details=error)
                break
            ready = self._ready_tasks(conn, current)
            if not ready:
                break
            batch = ready[:int(limits["max_concurrency"])]
            self._execute_tasks(conn, current, batch, actor_id)
            steps += 1
            if max_steps is not None and steps >= max_steps:
                remaining = conn.execute(
                    "SELECT COUNT(*) AS n FROM agent_tasks WHERE run_id = ? "
                    "AND status IN ('pending','running')",
                    (run["id"],)).fetchone()["n"]
                if remaining:
                    conn.execute(
                        "UPDATE agent_runs SET status = 'paused', "
                        "updated_at = ? WHERE id = ?",
                        (self.now_iso(), run["id"]))
                    self._agent_event(
                        conn, run["id"], "run.paused",
                        details={"remaining_tasks": int(remaining)})
                break
        return self._finish_run(conn, run["id"], actor_id)

    def _finish_run(self, conn: Any, run_id: str, actor_id: str) -> Any:
        run = self._agent_run_row(conn, run_id)
        if run["status"] in ("cancelled", "paused", "failed"):
            return run
        rows = conn.execute(
            "SELECT status, COUNT(*) AS n FROM agent_tasks WHERE run_id = ? "
            "GROUP BY status", (run_id,)).fetchall()
        counts = {row["status"]: int(row["n"]) for row in rows}
        total = sum(counts.values())
        completed = counts.get("completed", 0)
        if counts.get("pending", 0) or counts.get("running", 0):
            return run
        now = self.now_iso()
        error = None
        if total and completed == total:
            status = "completed"
        else:
            status = "failed"
            error = {"code": "task_failures",
                     "message": "one or more agent tasks did not complete",
                     "task_statuses": counts}
        result, digest, markdown = self._compute_result(conn, run)
        conn.execute(
            "UPDATE agent_runs SET status = ?, finished_at = ?, "
            "result_json = ?, result_digest = ?, report_markdown = ?, "
            "error_json = ?, updated_at = ? WHERE id = ?",
            (status, now, json.dumps(result, sort_keys=True), digest,
             markdown, json.dumps(error, sort_keys=True) if error else None,
             now, run_id))
        self._agent_event(
            conn, run_id, "run.completed" if status == "completed"
            else "run.failed", actor_id=actor_id,
            severity="info" if status == "completed" else "error",
            details={"task_statuses": counts, "result_digest": digest})
        self._agent_message(
            conn, run_id, sender_type="orchestrator",
            sender_id="orchestrator", kind="status",
            payload={"status": status, "task_statuses": counts,
                     "result_digest": digest})
        return self._agent_run_row(conn, run_id)

    def run_orchestration(self, actor_id: Optional[str], run_id: str,
                          max_steps: Optional[int] = None) -> Dict[str, Any]:
        if max_steps is not None and (isinstance(max_steps, bool)
                                      or not isinstance(max_steps, int)
                                      or max_steps < 1):
            raise ValidationError("max_steps must be a positive integer")
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            run = self._require_run_access(conn, run_id, actor["id"],
                                          "contributor")
            self._drive_run(conn, run, actor["id"], max_steps)
            updated = self._agent_run_row(conn, run_id)
            return {"run": self._agent_run_dict(updated)}

    def step_orchestration(self, actor_id: Optional[str],
                           run_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            run = self._require_run_access(conn, run_id, actor["id"],
                                          "contributor")
            if run["status"] in ("completed", "cancelled"):
                raise ConflictError("orchestration run is already closed")
            if run["status"] == "paused":
                conn.execute(
                    "UPDATE agent_runs SET status = 'running', updated_at = ? "
                    "WHERE id = ?", (self.now_iso(), run_id))
                run = self._agent_run_row(conn, run_id)
            self._drive_run(conn, run, actor["id"], 1)
            return {"run": self._agent_run_dict(
                self._agent_run_row(conn, run_id))}

    def cancel_orchestration(self, actor_id: Optional[str], run_id: str,
                             reason: Optional[str] = None) -> Dict[str, Any]:
        reason = (clean_text(reason, "reason", max_length=500,
                            allow_empty=True) if reason is not None else "")
        if reason and len("".join(reason.split())) < 3:
            raise ValidationError("a cancellation reason needs at least 3 characters")
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            run = self._require_run_access(conn, run_id, actor["id"],
                                          "contributor")
            if run["status"] in ("completed", "cancelled"):
                raise ConflictError("orchestration run is already closed")
            now = self.now_iso()
            conn.execute(
                "UPDATE agent_tasks SET status = 'cancelled', updated_at = ? "
                "WHERE run_id = ? AND status IN ('pending','running')",
                (now, run_id))
            conn.execute(
                "UPDATE agent_runs SET status = 'cancelled', "
                "cancel_reason = ?, finished_at = ?, updated_at = ? "
                "WHERE id = ?", (reason or None, now, now, run_id))
            self._agent_event(
                conn, run_id, "run.cancelled", actor_id=actor["id"],
                severity="warning", details={"reason": reason})
            self._agent_message(
                conn, run_id, sender_type="user", sender_id=actor["id"],
                kind="status", payload={"status": "cancelled",
                                        "reason": reason})
            return {"run": self._agent_run_dict(
                self._agent_run_row(conn, run_id))}

    def resume_orchestration(self, actor_id: Optional[str], run_id: str,
                             reason: Optional[str] = None) -> Dict[str, Any]:
        reason = (clean_text(reason, "reason", max_length=500,
                            allow_empty=True) if reason is not None else "")
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            run = self._require_run_access(conn, run_id, actor["id"],
                                          "contributor")
            if run["status"] not in ("failed", "paused"):
                raise ConflictError(
                    "only a failed or paused run can be resumed")
            now = self.now_iso()
            reset = 0
            for row in conn.execute(
                    "SELECT id, attempt, max_attempts FROM agent_tasks "
                    "WHERE run_id = ? AND status IN "
                    "('failed','timeout','blocked','running')",
                    (run_id,)).fetchall():
                if int(row["attempt"]) >= int(row["max_attempts"]):
                    conn.execute(
                        "UPDATE agent_tasks SET attempt = 0, error_json = NULL, "
                        "status = 'pending', finished_at = NULL, updated_at = ? "
                        "WHERE id = ?", (now, row["id"]))
                else:
                    conn.execute(
                        "UPDATE agent_tasks SET status = 'pending', "
                        "updated_at = ? WHERE id = ?", (now, row["id"]))
                reset += 1
            conn.execute(
                "UPDATE agent_runs SET status = 'running', error_json = NULL, "
                "resume_count = resume_count + 1, finished_at = NULL, "
                "updated_at = ? WHERE id = ?", (now, run_id))
            self._agent_event(
                conn, run_id, "run.resumed", actor_id=actor["id"],
                details={"tasks_reset": reset, "reason": reason})
            self._agent_message(
                conn, run_id, sender_type="user", sender_id=actor["id"],
                kind="status", payload={"status": "resumed",
                                        "tasks_reset": reset})
            run = self._agent_run_row(conn, run_id)
            self._drive_run(conn, run, actor["id"])
            return {"run": self._agent_run_dict(
                self._agent_run_row(conn, run_id)),
                "tasks_reset": reset}
