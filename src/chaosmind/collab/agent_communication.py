"""Structured agent communication, findings and challenges for Phase 15.

Every message, finding, challenge and execution event is attributed to its
sender and orchestration run. Messages and execution events are append-only:
database triggers reject updates and deletes. Finding statements are immutable
after insert; only the classification status can change, and only through a
recorded challenge resolution.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .agent_adapters import canonical_json
from .errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from .security import clean_text

MESSAGE_KINDS = (
    "task_assigned", "task_result", "finding", "evidence_ref", "hypothesis",
    "question", "contradiction", "challenge", "review_decision", "failure",
    "status",
)
EVIDENCE_REF_TYPES = (
    "evidence", "experiment", "artifact", "knowledge", "hypothesis",
    "validation", "external",
)
CHALLENGE_KINDS = (
    "unsupported_claim", "conflicting_evidence", "missing_assumption",
    "weak_methodology", "incomplete_comparison",
)
CHALLENGE_STATUSES = ("open", "accepted", "rejected", "unresolved")
FINDING_STATUSES = (
    "reported", "supported", "contradicted", "unresolved",
    "insufficient_evidence", "needs_human",
)
MAX_MESSAGE_BYTES = 16 * 1024
MAX_EVIDENCE_REFS = 50


class AgentCommunicationMixin:

    # ------------------------------------------------------------------
    # Run access
    # ------------------------------------------------------------------
    def _agent_run_row(self, conn: Any, run_id: str) -> Any:
        if not isinstance(run_id, str) or not run_id:
            raise ValidationError("run_id is required")
        return conn.execute(
            "SELECT * FROM agent_runs WHERE id = ?", (run_id,)).fetchone()

    def _require_run_access(self, conn: Any, run_id: str,
                            actor_id: Optional[str],
                            minimum: str = "viewer") -> Any:
        run = self._agent_run_row(conn, run_id)
        if run is None:
            raise NotFoundError("orchestration run not found")
        self._require_project_role(conn, run["project_id"], actor_id, minimum)
        return run

    def _agent_run_dict(self, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "investigation_id": row["investigation_id"],
            "objective": row["objective"],
            "status": row["status"],
            "limits": self._json_load(row["limits_json"], {}),
            "seed": int(row["seed"]),
            "config_fingerprint": row["config_fingerprint"],
            "auto_synthesize": bool(row["auto_synthesize"]),
            "resume_count": int(row["resume_count"]),
            "cancel_reason": row["cancel_reason"],
            "result": self._json_load(row["result_json"], None),
            "result_digest": row["result_digest"],
            "error": self._json_load(row["error_json"], None),
            "created_by": row["created_by"],
            "created_at": row["created_at"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "updated_at": row["updated_at"],
            "version": int(row["version"]),
        }

    # ------------------------------------------------------------------
    # Append-only events and messages
    # ------------------------------------------------------------------
    def _agent_event(self, conn: Any, run_id: str, event: str, *,
                     task_id: Optional[str] = None,
                     agent_id: Optional[str] = None,
                     severity: str = "info",
                     details: Optional[Dict[str, Any]] = None,
                     actor_id: Optional[str] = None) -> None:
        row = conn.execute(
            "SELECT COALESCE(MAX(sequence), 0) + 1 AS n "
            "FROM agent_execution_events WHERE run_id = ?", (run_id,)
        ).fetchone()
        conn.execute(
            "INSERT INTO agent_execution_events (id, run_id, task_id, "
            "agent_id, event, severity, details_json, actor_id, created_at, "
            "sequence) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (self.new_id(), run_id, task_id, agent_id, event[:80], severity,
             json.dumps(details or {}, sort_keys=True, default=str),
             actor_id, self.now_iso(), int(row["n"])),
        )

    def _agent_message(self, conn: Any, run_id: str, *,
                       sender_type: str, sender_id: str, kind: str,
                       payload: Optional[Dict[str, Any]] = None,
                       task_id: Optional[str] = None,
                       recipient_type: str = "run",
                       recipient_id: Optional[str] = None,
                       evidence_refs: Optional[List[Dict[str, Any]]] = None,
                       created_at: Optional[str] = None) -> str:
        row = conn.execute(
            "SELECT COALESCE(MAX(sequence), 0) + 1 AS n "
            "FROM agent_messages WHERE run_id = ?", (run_id,)
        ).fetchone()
        message_id = self.new_id()
        conn.execute(
            "INSERT INTO agent_messages (id, run_id, task_id, sequence, "
            "sender_type, sender_id, recipient_type, recipient_id, kind, "
            "payload_json, evidence_refs_json, created_at) VALUES "
            "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (message_id, run_id, task_id, int(row["n"]), sender_type,
             sender_id, recipient_type, recipient_id, kind,
             canonical_json(payload or {}),
             canonical_json(evidence_refs or []),
             created_at or self.now_iso()),
        )
        return message_id

    def _agent_message_dict(self, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "run_id": row["run_id"],
            "task_id": row["task_id"],
            "sequence": int(row["sequence"]),
            "sender_type": row["sender_type"],
            "sender_id": row["sender_id"],
            "recipient_type": row["recipient_type"],
            "recipient_id": row["recipient_id"],
            "kind": row["kind"],
            "payload": self._json_load(row["payload_json"], {}),
            "evidence_refs": self._json_load(row["evidence_refs_json"], []),
            "created_at": row["created_at"],
        }

    # ------------------------------------------------------------------
    # Run evidence registry
    # ------------------------------------------------------------------
    def _run_evidence_rows(self, conn: Any, run_id: str) -> List[Any]:
        return conn.execute(
            "SELECT * FROM agent_run_evidence WHERE run_id = ? "
            "ORDER BY created_at, id", (run_id,)).fetchall()

    def _run_evidence_refs(self, conn: Any, run_id: str) -> List[Dict[str, Any]]:
        return [{
            "type": row["ref_type"],
            "id": row["ref_id"],
            "label": row["label"] or "",
            "note": row["note"] or "",
            "source": row["source"],
        } for row in self._run_evidence_rows(conn, run_id)]

    def _validate_evidence_ref(self, conn: Any, project_id: str,
                               ref: Any) -> Dict[str, str]:
        if not isinstance(ref, dict):
            raise ValidationError("each evidence reference must be an object")
        ref_type = ref.get("type") or "evidence"
        if ref_type not in EVIDENCE_REF_TYPES:
            raise ValidationError(
                "evidence reference type must be one of: "
                + ", ".join(EVIDENCE_REF_TYPES))
        ref_id = ref.get("id") or ref.get("ref_id")
        if not isinstance(ref_id, str) or not ref_id.strip():
            raise ValidationError("each evidence reference needs an id")
        ref_id = clean_text(ref_id, "evidence id", max_length=200)
        label = (clean_text(ref.get("label"), "label", max_length=200,
                            allow_empty=True) if ref.get("label") else "")
        note = (clean_text(ref.get("note"), "note", max_length=500,
                           allow_empty=True) if ref.get("note") else "")
        # Project-scoped entities must exist in the same project. This stops
        # an agent or user from citing evidence from another tenant.
        scoped = {"experiment": ("experiments", "project_id"),
                  "artifact": ("artifacts", "project_id"),
                  "knowledge": ("knowledge_assets", "source_project_id")}
        target = scoped.get(ref_type)
        if target:
            table, column = target
            row = conn.execute(
                "SELECT " + column + " AS project_id FROM " + table +
                " WHERE id = ?", (ref_id,)).fetchone()
            if row is None or row["project_id"] != project_id:
                raise ValidationError(
                    "evidence reference %s:%s is not in this project"
                    % (ref_type, ref_id))
        return {"type": ref_type, "id": ref_id, "label": label, "note": note}

    def _add_run_evidence(self, conn: Any, run_id: str, project_id: str,
                          refs: Any, *, source: str, added_by: str,
                          task_id: Optional[str] = None) -> List[Dict[str, str]]:
        if refs is None:
            return []
        if not isinstance(refs, list):
            raise ValidationError("evidence must be a list of references")
        if len(refs) > MAX_EVIDENCE_REFS:
            raise ValidationError("too many evidence references")
        added: List[Dict[str, str]] = []
        for ref in refs:
            cleaned = self._validate_evidence_ref(conn, project_id, ref)
            existing = conn.execute(
                "SELECT * FROM agent_run_evidence WHERE run_id = ? AND "
                "ref_type = ? AND ref_id = ?",
                (run_id, cleaned["type"], cleaned["id"])).fetchone()
            if existing is not None:
                added.append({"type": cleaned["type"], "id": cleaned["id"],
                              "label": existing["label"] or cleaned["label"]})
                continue
            conn.execute(
                "INSERT INTO agent_run_evidence (id, run_id, ref_type, ref_id, "
                "label, note, source, task_id, added_by, created_at) VALUES "
                "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (self.new_id(), run_id, cleaned["type"], cleaned["id"],
                 cleaned["label"], cleaned["note"], source, task_id,
                 added_by, self.now_iso()),
            )
            added.append({"type": cleaned["type"], "id": cleaned["id"],
                          "label": cleaned["label"]})
        return added

    # ------------------------------------------------------------------
    # Findings and challenges serializers
    # ------------------------------------------------------------------
    def _finding_dict(self, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "run_id": row["run_id"],
            "task_id": row["task_id"],
            "agent_id": row["agent_id"],
            "claim_id": row["claim_id"],
            "statement": row["statement"],
            "rationale": row["rationale"],
            "status": row["status"],
            "confidence": float(row["confidence"]),
            "evidence_support": self._json_load(row["evidence_support_json"], []),
            "evidence_contradict": self._json_load(
                row["evidence_contradict_json"], []),
            "experiment_refs": self._json_load(row["experiment_refs_json"], []),
            "validation_refs": self._json_load(row["validation_refs_json"], []),
            "assumptions": self._json_load(row["assumptions_json"], []),
            "limitations": self._json_load(row["limitations_json"], []),
            "uncertainty": self._json_load(row["uncertainty_json"], {}),
            "created_at": row["created_at"],
            "status_updated_at": row["status_updated_at"],
        }

    def _challenge_dict(self, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "run_id": row["run_id"],
            "finding_id": row["finding_id"],
            "raised_by_task": row["raised_by_task"],
            "raised_by_agent": row["raised_by_agent"],
            "kind": row["kind"],
            "argument": row["argument"],
            "target_kind": row["target_kind"],
            "target_ref": row["target_ref"],
            "evidence_refs": self._json_load(row["evidence_refs_json"], []),
            "verification": self._json_load(row["verification_json"], {}),
            "status": row["status"],
            "resolution": row["resolution"],
            "resolved_by": row["resolved_by"],
            "resolved_at": row["resolved_at"],
            "created_at": row["created_at"],
        }

    # ------------------------------------------------------------------
    # Public communication API
    # ------------------------------------------------------------------
    def post_agent_message(self, actor_id: Optional[str], run_id: str,
                           kind: str, payload: Optional[Dict[str, Any]] = None,
                           task_id: Optional[str] = None,
                           sender_type: str = "user",
                           sender_id: Optional[str] = None,
                           recipient_type: str = "run",
                           recipient_id: Optional[str] = None,
                           evidence_refs: Optional[List[Dict[str, Any]]] = None
                           ) -> Dict[str, Any]:
        if kind not in MESSAGE_KINDS:
            raise ValidationError(
                "message kind must be one of: " + ", ".join(MESSAGE_KINDS))
        if sender_type not in ("user", "agent", "orchestrator"):
            raise ValidationError("sender_type must be user, agent or orchestrator")
        if recipient_type not in ("run", "agent", "orchestrator", "user"):
            raise ValidationError("invalid recipient_type")
        if payload is None:
            payload = {}
        if not isinstance(payload, dict):
            raise ValidationError("payload must be a JSON object")
        encoded = canonical_json(payload)
        if len(encoded.encode("utf-8")) > MAX_MESSAGE_BYTES:
            raise ValidationError("message payload is too large")
        with self.db.transaction() as conn:
            run = self._require_run_access(conn, run_id, actor_id, "contributor")
            actor = self._require_actor(conn, actor_id)
            limits = self._json_load(run["limits_json"], {})
            count = conn.execute(
                "SELECT COUNT(*) AS n FROM agent_messages WHERE run_id = ?",
                (run_id,)).fetchone()["n"]
            if count >= int(limits.get("max_messages", 500)):
                raise ConflictError("message limit for this run is reached")
            if sender_type == "agent":
                if not sender_id:
                    raise ValidationError("agent messages need a sender_id")
                agent = conn.execute(
                    "SELECT * FROM agents WHERE id = ? OR name = ? COLLATE NOCASE",
                    (sender_id, sender_id)).fetchone()
                if agent is None:
                    raise NotFoundError("sender agent not found")
                assigned = conn.execute(
                    "SELECT 1 FROM agent_tasks WHERE run_id = ? AND agent_id = ?",
                    (run_id, agent["id"])).fetchone()
                if assigned is None:
                    raise ForbiddenError(
                        "agent is not assigned to this orchestration run")
                if kind == "review_decision":
                    raise ForbiddenError(
                        "agents cannot record review decisions")
                sender_id = agent["id"]
            elif sender_type == "user":
                sender_id = actor["id"]
            else:
                sender_id = sender_id or "orchestrator"
            if task_id is not None:
                task = conn.execute(
                    "SELECT * FROM agent_tasks WHERE id = ? AND run_id = ?",
                    (task_id, run_id)).fetchone()
                if task is None:
                    raise NotFoundError("task not found in this run")
            if recipient_type == "agent" and recipient_id:
                recipient = conn.execute(
                    "SELECT 1 FROM agent_tasks WHERE run_id = ? AND agent_id = ?",
                    (run_id, recipient_id)).fetchone()
                if recipient is None:
                    raise ForbiddenError(
                        "recipient agent is not part of this run")
            if evidence_refs:
                # Agents may only cite evidence already in the run record.
                known = {(r["type"], r["id"])
                         for r in self._run_evidence_refs(conn, run_id)}
                for ref in evidence_refs:
                    if not isinstance(ref, dict):
                        raise ValidationError(
                            "evidence references must be objects")
                    key = (ref.get("type") or "evidence", ref.get("id"))
                    if key not in known:
                        raise ValidationError(
                            "evidence reference is not in the run record: "
                            "%s:%s" % key)
            message_id = self._agent_message(
                conn, run_id, sender_type=sender_type, sender_id=sender_id,
                kind=kind, payload=json.loads(encoded), task_id=task_id,
                recipient_type=recipient_type, recipient_id=recipient_id,
                evidence_refs=evidence_refs or [])
            self._agent_event(
                conn, run_id, "message.posted", task_id=task_id,
                details={"kind": kind, "sender_type": sender_type},
                actor_id=actor["id"])
            row = conn.execute(
                "SELECT * FROM agent_messages WHERE id = ?",
                (message_id,)).fetchone()
            return {"message": self._agent_message_dict(row)}

    def list_agent_messages(self, actor_id: Optional[str], run_id: str,
                            task_id: Optional[str] = None,
                            kind: Optional[str] = None) -> Dict[str, Any]:
        if kind is not None and kind not in MESSAGE_KINDS:
            raise ValidationError("unknown message kind filter")
        with self.db.transaction() as conn:
            self._require_run_access(conn, run_id, actor_id, "viewer")
            clauses = ["run_id = ?"]
            params: List[Any] = [run_id]
            if task_id:
                clauses.append("task_id = ?")
                params.append(task_id)
            if kind:
                clauses.append("kind = ?")
                params.append(kind)
            rows = conn.execute(
                "SELECT * FROM agent_messages WHERE " + " AND ".join(clauses)
                + " ORDER BY sequence", params).fetchall()
            messages = [self._agent_message_dict(row) for row in rows]
            return {"run_id": run_id, "messages": messages,
                    "count": len(messages)}

    def list_run_findings(self, actor_id: Optional[str], run_id: str,
                          status: Optional[str] = None) -> Dict[str, Any]:
        if status is not None and status not in FINDING_STATUSES:
            raise ValidationError("unknown finding status filter")
        with self.db.transaction() as conn:
            self._require_run_access(conn, run_id, actor_id, "viewer")
            clauses = ["run_id = ?"]
            params: List[Any] = [run_id]
            if status:
                clauses.append("status = ?")
                params.append(status)
            rows = conn.execute(
                "SELECT * FROM agent_findings WHERE " + " AND ".join(clauses)
                + " ORDER BY created_at, id", params).fetchall()
            findings = [self._finding_dict(row) for row in rows]
            return {"run_id": run_id, "findings": findings,
                    "count": len(findings)}

    def list_run_challenges(self, actor_id: Optional[str], run_id: str,
                            status: Optional[str] = None) -> Dict[str, Any]:
        if status is not None and status not in CHALLENGE_STATUSES:
            raise ValidationError("unknown challenge status filter")
        with self.db.transaction() as conn:
            self._require_run_access(conn, run_id, actor_id, "viewer")
            clauses = ["run_id = ?"]
            params: List[Any] = [run_id]
            if status:
                clauses.append("status = ?")
                params.append(status)
            rows = conn.execute(
                "SELECT * FROM agent_challenges WHERE " + " AND ".join(clauses)
                + " ORDER BY created_at, id", params).fetchall()
            challenges = [self._challenge_dict(row) for row in rows]
            return {"run_id": run_id, "challenges": challenges,
                    "count": len(challenges)}

    def resolve_challenge(self, actor_id: Optional[str], challenge_id: str,
                          decision: str, resolution: str,
                          evidence_refs: Optional[List[Dict[str, Any]]] = None
                          ) -> Dict[str, Any]:
        if decision not in ("accepted", "rejected", "unresolved"):
            raise ValidationError(
                "decision must be accepted, rejected or unresolved")
        resolution = clean_text(resolution, "resolution", max_length=2000)
        if len("".join(resolution.split())) < 3:
            raise ValidationError("a resolution of at least 3 characters is required")
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = conn.execute(
                "SELECT * FROM agent_challenges WHERE id = ?",
                (challenge_id,)).fetchone()
            if row is None:
                raise NotFoundError("challenge not found")
            run = self._require_run_access(
                conn, row["run_id"], actor["id"], "contributor")
            if row["status"] != "open":
                raise ConflictError("challenge is already resolved")
            refs = self._add_run_evidence(
                conn, run["id"], run["project_id"], evidence_refs or [],
                source="user", added_by=actor["id"])
            now = self.now_iso()
            conn.execute(
                "UPDATE agent_challenges SET status = ?, resolution = ?, "
                "resolved_by = ?, resolved_at = ? WHERE id = ?",
                (decision, resolution, actor["id"], now, row["id"]))
            if row["finding_id"]:
                finding = conn.execute(
                    "SELECT * FROM agent_findings WHERE id = ?",
                    (row["finding_id"],)).fetchone()
                if finding is not None:
                    new_status = None
                    if decision == "accepted":
                        new_status = {
                            "unsupported_claim": "insufficient_evidence",
                            "conflicting_evidence": "needs_human",
                            "missing_assumption": "unresolved",
                        }.get(row["kind"])
                    elif decision == "unresolved":
                        new_status = "unresolved"
                    if new_status and new_status != finding["status"]:
                        conn.execute(
                            "UPDATE agent_findings SET status = ?, "
                            "status_updated_at = ? WHERE id = ?",
                            (new_status, now, finding["id"]))
            self._agent_message(
                conn, run["id"], sender_type="user", sender_id=actor["id"],
                kind="review_decision",
                payload={"challenge_id": row["id"], "decision": decision,
                         "resolution": resolution},
                task_id=row["raised_by_task"],
                evidence_refs=refs)
            self._agent_event(
                conn, run["id"], "challenge.resolved",
                task_id=row["raised_by_task"], actor_id=actor["id"],
                details={"challenge_id": row["id"], "decision": decision})
            updated = conn.execute(
                "SELECT * FROM agent_challenges WHERE id = ?",
                (row["id"],)).fetchone()
            return {"challenge": self._challenge_dict(updated)}
