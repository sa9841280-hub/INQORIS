"""Agent registry and capability contracts for Phase 15.

The registry separates three things that are easy to confuse:

* agent identity — a stable name and version,
* agent capability — declared roles, task types, domains and permissions,
* model/provider identity — recorded from the execution adapter only.

An agent cannot be registered with an adapter that is unavailable, so a
provider name is never stored without a working adapter behind it.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from .agent_adapters import (
    DeterministicSpecialistAdapter,
    AGENT_ROLES,
    ALLOWED_PERMISSIONS,
    get_agent_adapter,
    list_agent_adapters,
)
from .errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from .security import clean_text

ROLE_CAPABILITIES: Dict[str, Tuple[str, ...]] = {
    "researcher": ("evidence_collection", "source_assessment", "gap_analysis"),
    "analyst": ("causal_analysis", "assumption_analysis", "pattern_detection"),
    "experimenter": ("experiment_design", "execution", "measurement"),
    "critic": ("claim_verification", "contradiction_detection", "method_review"),
    "synthesizer": ("evidence_synthesis", "uncertainty_reporting",
                    "traceability"),
}

ROLE_TASK_TYPES: Dict[str, Tuple[str, ...]] = {
    "researcher": ("evidence_review", "re_verification"),
    "analyst": ("causal_analysis",),
    "experimenter": ("experiment_design",),
    "critic": ("critique_review",),
    "synthesizer": ("synthesis",),
}

ROLE_DEFAULT_PERMISSIONS: Dict[str, Tuple[str, ...]] = {
    "researcher": ("read_evidence", "read_context", "create_findings",
                   "propose_tasks"),
    "analyst": ("read_evidence", "read_context", "create_findings"),
    "experimenter": ("read_evidence", "read_context", "create_findings",
                     "run_experiments"),
    "critic": ("read_evidence", "read_context", "raise_challenges"),
    "synthesizer": ("read_evidence", "read_context", "create_findings"),
}

BUILTIN_AGENTS: Tuple[Dict[str, Any], ...] = (
    {"name": "inqoris-researcher", "role": "researcher", "version": "1.0.0",
     "description": "Collects evidence and records evidence gaps."},
    {"name": "inqoris-analyst", "role": "analyst", "version": "1.0.0",
     "description": "Examines causes, relationships and assumptions."},
    {"name": "inqoris-experimenter", "role": "experimenter", "version": "1.0.0",
     "description": "Designs and records experiments."},
    {"name": "inqoris-critic", "role": "critic", "version": "1.0.0",
     "description": "Challenges unsupported claims and contradictions."},
    {"name": "inqoris-synthesizer", "role": "synthesizer", "version": "1.0.0",
     "description": "Combines accepted findings into one traceable result."},
)

MAX_CAPABILITIES = 20
MAX_TASK_TYPES = 20
MAX_DOMAINS = 20
MAX_AGENT_LIMITS_BYTES = 4096


def _string_list(value: Any, field: str, *,
                 allow_empty: bool = True) -> List[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValidationError(field + " must be a list of strings")
    cleaned: List[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ValidationError(field + " must be strings")
        text = item.strip()
        if not text:
            continue
        if len(text) > 64:
            raise ValidationError(field + " entries must be 64 characters or less")
        if text not in cleaned:
            cleaned.append(text)
    if not cleaned and not allow_empty:
        raise ValidationError(field + " must not be empty")
    return cleaned


def _json_object(value: Any, field: str) -> Dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValidationError(field + " must be a JSON object")
    try:
        encoded = json.dumps(value, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValidationError(field + " must be finite JSON data") from exc
    if len(encoded.encode("utf-8")) > MAX_AGENT_LIMITS_BYTES:
        raise ValidationError(field + " is too large")
    return json.loads(encoded)


class AgentRegistryMixin:

    # ------------------------------------------------------------------
    # Rows and serializers
    # ------------------------------------------------------------------
    def _agent_row(self, conn: Any, agent_id: str) -> Any:
        return conn.execute("SELECT * FROM agents WHERE id = ?",
                            (agent_id,)).fetchone()

    def _agent_by_name(self, conn: Any, name: str) -> Any:
        return conn.execute(
            "SELECT * FROM agents WHERE name = ? COLLATE NOCASE", (name,)
        ).fetchone()

    def _agent_dict(self, row: Any) -> Dict[str, Any]:
        adapter_identity: Dict[str, Any] = {}
        try:
            adapter_identity = get_agent_adapter(row["adapter_id"]).identity()
        except ValidationError:
            adapter_identity = {"adapter_id": row["adapter_id"],
                               "available": False,
                               "registered": False}
        return {
            "id": row["id"],
            "name": row["name"],
            "role": row["role"],
            "version": row["version"],
            "description": row["description"],
            "capabilities": self._json_load(row["capabilities_json"], []),
            "task_types": self._json_load(row["task_types_json"], []),
            "domains": self._json_load(row["domains_json"], []),
            "input_contract": self._json_load(row["input_contract_json"], {}),
            "output_contract": self._json_load(row["output_contract_json"], {}),
            "adapter_id": row["adapter_id"],
            "provider": row["provider"],
            "model_id": row["model_id"],
            "deterministic": bool(row["deterministic"]),
            "permissions": self._json_load(row["permissions_json"], []),
            "limits": self._json_load(row["limits_json"], {}),
            "status": row["status"],
            "is_builtin": bool(row["is_builtin"]),
            "created_by": row["created_by"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "deactivated_at": row["deactivated_at"],
            "version_number": int(row["version_number"]),
            "adapter": adapter_identity,
        }

    def agent_schema_version(self) -> int:
        from .agent_schema import agent_schema_version
        return agent_schema_version(self.db)

    def list_agent_adapters(self, actor_id: Optional[str] = None) -> Dict[str, Any]:
        return {"adapters": list_agent_adapters()}

    # ------------------------------------------------------------------
    # Built-in agents
    # ------------------------------------------------------------------
    def _ensure_builtin_agents(self, conn: Any) -> None:
        adapter = get_agent_adapter("deterministic_specialist")
        identity = adapter.identity()
        now = self.now_iso()
        for spec in BUILTIN_AGENTS:
            if self._agent_by_name(conn, spec["name"]) is not None:
                continue
            role = spec["role"]
            conn.execute(
                "INSERT INTO agents (id, name, role, version, description, "
                "capabilities_json, task_types_json, domains_json, "
                "input_contract_json, output_contract_json, adapter_id, "
                "provider, model_id, deterministic, permissions_json, "
                "limits_json, status, created_by, created_at, updated_at, "
                "deactivated_at, is_builtin, version_number) VALUES "
                "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', "
                "'system:agent-registry', ?, ?, NULL, 1, 1)",
                (
                    self.new_id(), spec["name"], role, spec["version"],
                    spec["description"],
                    json.dumps(list(ROLE_CAPABILITIES[role]), sort_keys=True),
                    json.dumps(list(ROLE_TASK_TYPES[role]), sort_keys=True),
                    json.dumps(["any"], sort_keys=True),
                    json.dumps({"objective": "string", "context": "object",
                                "evidence_refs": "array"}, sort_keys=True),
                    json.dumps({"findings": "array", "challenges": "array",
                                "uncertainty": "object"}, sort_keys=True),
                    identity["adapter_id"], identity["provider"],
                    identity["model_id"], 1,
                    json.dumps(list(ROLE_DEFAULT_PERMISSIONS[role]),
                               sort_keys=True),
                    json.dumps({"max_output_bytes": 65536}, sort_keys=True),
                    now, now,
                ),
            )

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------
    def register_agent(
            self, actor_id: Optional[str], name: str, role: str,
            version: str = "1",
            description: Optional[str] = None,
            capabilities: Optional[List[str]] = None,
            task_types: Optional[List[str]] = None,
            domains: Optional[List[str]] = None,
            input_contract: Optional[Dict[str, Any]] = None,
            output_contract: Optional[Dict[str, Any]] = None,
            adapter_id: Optional[str] = None,
            permissions: Optional[List[str]] = None,
            limits: Optional[Dict[str, Any]] = None,
            model_id: Optional[str] = None) -> Dict[str, Any]:
        name = clean_text(name, "name", max_length=80)
        if role not in AGENT_ROLES:
            raise ValidationError(
                "role must be one of: " + ", ".join(AGENT_ROLES))
        version = clean_text(version, "version", max_length=32)
        description = (clean_text(description, "description", max_length=500,
                                  allow_empty=True)
                       if description is not None else "")
        adapter_id = (clean_text(adapter_id, "adapter_id", max_length=80)
                      if adapter_id else "deterministic_specialist")
        adapter = get_agent_adapter(adapter_id)
        if role not in adapter.roles:
            raise ValidationError(
                "adapter %s does not support role %s" % (adapter_id, role))
        if not adapter.available():
            raise ValidationError(
                "adapter %s is not available; an agent needs a working "
                "adapter" % adapter_id)
        identity = adapter.identity()
        if model_id is not None and not isinstance(model_id, str):
            raise ValidationError("model_id must be a string or null")
        if model_id and identity["provider"] == "deterministic":
            raise ValidationError(
                "a deterministic adapter has no model identity")
        caps = _string_list(capabilities, "capabilities")
        if not caps:
            caps = list(ROLE_CAPABILITIES[role])
        if len(caps) > MAX_CAPABILITIES:
            raise ValidationError("too many capabilities")
        types = _string_list(task_types, "task_types", allow_empty=False)
        if not types:
            types = list(ROLE_TASK_TYPES[role])
        if len(types) > MAX_TASK_TYPES:
            raise ValidationError("too many task types")
        domain_list = _string_list(domains, "domains")
        if not domain_list:
            domain_list = ["any"]
        if len(domain_list) > MAX_DOMAINS:
            raise ValidationError("too many domains")
        perms = _string_list(permissions, "permissions")
        if not perms:
            perms = list(ROLE_DEFAULT_PERMISSIONS[role])
        unknown = [p for p in perms if p not in ALLOWED_PERMISSIONS]
        if unknown:
            raise ValidationError(
                "unknown or unsafe agent permission: " + ", ".join(sorted(unknown)))
        input_contract = _json_object(input_contract, "input_contract")
        output_contract = _json_object(output_contract, "output_contract")
        agent_limits = _json_object(limits, "limits")
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            if self._agent_by_name(conn, name) is not None:
                raise ConflictError("an agent with this name already exists")
            agent_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO agents (id, name, role, version, description, "
                "capabilities_json, task_types_json, domains_json, "
                "input_contract_json, output_contract_json, adapter_id, "
                "provider, model_id, deterministic, permissions_json, "
                "limits_json, status, created_by, created_at, updated_at, "
                "deactivated_at, is_builtin, version_number) VALUES "
                "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', "
                "?, ?, ?, NULL, 0, 1)",
                (agent_id, name, role, version, description,
                 json.dumps(caps, sort_keys=True),
                 json.dumps(types, sort_keys=True),
                 json.dumps(domain_list, sort_keys=True),
                 json.dumps(input_contract, sort_keys=True),
                 json.dumps(output_contract, sort_keys=True),
                 identity["adapter_id"], identity["provider"],
                 model_id or identity["model_id"],
                 1 if identity["deterministic"] else 0,
                 json.dumps(perms, sort_keys=True),
                 json.dumps(agent_limits, sort_keys=True),
                 actor["id"], now, now),
            )
            self._activity(
                conn, actor["id"], "agent.registered",
                target_type="agent", target_id=agent_id,
                summary="registered agent " + name,
                metadata={"role": role, "adapter_id": identity["adapter_id"],
                          "provider": identity["provider"]},
            )
            row = self._agent_row(conn, agent_id)
            return {"agent": self._agent_dict(row)}

    def list_agents(self, actor_id: Optional[str] = None,
                    role: Optional[str] = None,
                    status: Optional[str] = None,
                    task_type: Optional[str] = None,
                    domain: Optional[str] = None) -> Dict[str, Any]:
        if role is not None and role not in AGENT_ROLES:
            raise ValidationError("unknown role filter")
        if status is not None and status not in ("active", "inactive"):
            raise ValidationError("status must be 'active' or 'inactive'")
        clauses = []
        params: List[Any] = []
        if role:
            clauses.append("role = ?")
            params.append(role)
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            self._ensure_builtin_agents(conn)
            rows = conn.execute(
                "SELECT * FROM agents" + where + " ORDER BY role, name", params
            ).fetchall()
            agents = [self._agent_dict(row) for row in rows]
        if task_type:
            task_type = clean_text(task_type, "task_type", max_length=64)
            agents = [a for a in agents
                      if task_type in a["task_types"] or "any" in a["task_types"]]
        if domain:
            domain = clean_text(domain, "domain", max_length=64)
            agents = [a for a in agents
                      if domain in a["domains"] or "any" in a["domains"]]
        return {"agents": agents, "count": len(agents),
                "actor_id": actor["id"]}

    def get_agent(self, actor_id: Optional[str], agent_id: str) -> Dict[str, Any]:
        if not isinstance(agent_id, str) or not agent_id:
            raise ValidationError("agent_id is required")
        with self.db.transaction() as conn:
            self._require_actor(conn, actor_id)
            self._ensure_builtin_agents(conn)
            row = self._agent_row(conn, agent_id)
            if row is None:
                row = self._agent_by_name(conn, agent_id)
            if row is None:
                raise NotFoundError("agent not found")
            return {"agent": self._agent_dict(row)}

    def set_agent_status(self, actor_id: Optional[str], agent_id: str,
                         status: str, reason: Optional[str] = None) -> Dict[str, Any]:
        if status not in ("active", "inactive"):
            raise ValidationError("status must be 'active' or 'inactive'")
        reason = (clean_text(reason, "reason", max_length=500, allow_empty=True)
                  if reason is not None else "")
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = self._agent_row(conn, agent_id)
            if row is None:
                raise NotFoundError("agent not found")
            if row["created_by"] != actor["id"] and not row["is_builtin"]:
                raise ForbiddenError(
                    "only the registering user can change this agent")
            if row["created_by"] != actor["id"]:
                raise ForbiddenError(
                    "built-in agents can only be changed by their system owner")
            if row["status"] == status:
                return {"agent": self._agent_dict(row), "changed": False}
            now = self.now_iso()
            conn.execute(
                "UPDATE agents SET status = ?, updated_at = ?, "
                "deactivated_at = ? WHERE id = ?",
                (status, now,
                 now if status == "inactive" else None, row["id"]),
            )
            self._activity(
                conn, actor["id"],
                "agent.deactivated" if status == "inactive" else "agent.activated",
                target_type="agent", target_id=row["id"],
                summary="set agent status to " + status,
                metadata={"reason": reason},
            )
            return {"agent": self._agent_dict(self._agent_row(conn, row["id"])),
                    "changed": True}

    def deactivate_agent(self, actor_id: Optional[str], agent_id: str,
                         reason: Optional[str] = None) -> Dict[str, Any]:
        return self.set_agent_status(actor_id, agent_id, "inactive", reason)

    def activate_agent(self, actor_id: Optional[str], agent_id: str,
                       reason: Optional[str] = None) -> Dict[str, Any]:
        return self.set_agent_status(actor_id, agent_id, "active", reason)

    # ------------------------------------------------------------------
    # Capability matching
    # ------------------------------------------------------------------
    def match_agents(self, actor_id: Optional[str], task_type: str,
                     domain: Optional[str] = None,
                     required_capabilities: Optional[List[str]] = None,
                     role: Optional[str] = None) -> Dict[str, Any]:
        task_type = clean_text(task_type, "task_type", max_length=64)
        if role is not None and role not in AGENT_ROLES:
            raise ValidationError("unknown role")
        if isinstance(required_capabilities, str):
            required_capabilities = [part.strip() for part in
                                     required_capabilities.split(",") if part.strip()]
        required = _string_list(required_capabilities, "required_capabilities")
        domain = (clean_text(domain, "domain", max_length=64)
                  if domain else None)
        with self.db.transaction() as conn:
            self._require_actor(conn, actor_id)
            self._ensure_builtin_agents(conn)
            rows = conn.execute(
                "SELECT * FROM agents WHERE status = 'active' "
                "ORDER BY role, name").fetchall()
            matches = []
            for row in rows:
                agent = self._agent_dict(row)
                if role and agent["role"] != role:
                    continue
                reasons = []
                score = 0
                if task_type in agent["task_types"]:
                    score += 3
                    reasons.append("declared task type " + task_type)
                elif "any" in agent["task_types"]:
                    score += 1
                    reasons.append("accepts any task type")
                else:
                    continue
                if domain and (domain in agent["domains"]
                               or "any" in agent["domains"]):
                    score += 2
                    reasons.append("domain " + domain)
                capabilities = set(agent["capabilities"])
                if required:
                    if not set(required).issubset(capabilities):
                        continue
                    score += len(required)
                    reasons.append("capabilities " + ", ".join(sorted(required)))
                adapter_ok = bool(agent["adapter"].get("available", False))
                if not adapter_ok:
                    reasons.append("adapter unavailable")
                    score = 0
                matches.append({
                    "agent_id": agent["id"],
                    "name": agent["name"],
                    "role": agent["role"],
                    "score": score,
                    "reasons": reasons,
                    "available": adapter_ok,
                    "deterministic": agent["deterministic"],
                })
            matches.sort(key=lambda item: (-item["score"], item["name"]))
            return {"task_type": task_type, "domain": domain,
                    "matches": matches}

    def _select_agent(self, conn: Any, role: str, task_type: str,
                      domain: Optional[str] = None,
                      required_capabilities: Optional[List[str]] = None) -> Any:
        """Choose the highest-scoring active agent for a task type."""
        self._ensure_builtin_agents(conn)
        rows = conn.execute(
            "SELECT * FROM agents WHERE status = 'active' AND role = ? "
            "ORDER BY is_builtin DESC, name", (role,)
        ).fetchall()
        best = None
        best_score = -1
        required = set(required_capabilities or [])
        for row in rows:
            task_types = self._json_load(row["task_types_json"], [])
            domains = self._json_load(row["domains_json"], [])
            caps = set(self._json_load(row["capabilities_json"], []))
            if task_type not in task_types and "any" not in task_types:
                continue
            # A registered agent with its own adapter is preferred over the
            # built-in adapter, so a provider integration is actually used.
            if row["is_builtin"] and any(
                    not candidate["is_builtin"]
                    and candidate["role"] == role
                    for candidate in rows):
                continue
            # A registered agent with its own adapter is preferred over the
            # built-in adapter, so a provider integration is actually used.
            if domain and domain not in domains and "any" not in domains:
                continue
            if required and not required.issubset(caps):
                continue
            try:
                adapter = get_agent_adapter(row["adapter_id"])
            except ValidationError:
                continue
            if not adapter.available():
                continue
            score = 3 + (2 if domain else 0) + len(required)
            if score > best_score:
                best, best_score = row, score
        if best is None:
            # Time-out/retry fallback: only when a registered agent for the
            # role is unavailable or missing a task type. The built-in set is
            # the fallback for the fixed orchestration plan task types.
            for row in conn.execute(
                    "SELECT * FROM agents WHERE status = 'active' AND role = ? "
                    "AND is_builtin = 1 ORDER BY name", (role,)).fetchall():
                best = row
                break
        if False:
            # Research-time fallback: the built-in agent always supports the
            # fixed task types used by the orchestration plan.
            for row in conn.execute(
                    "SELECT * FROM agents WHERE status = 'active' AND role = ? "
                    "AND is_builtin = 1 ORDER BY name", (role,)).fetchall():
                best = row
                break
        return best
