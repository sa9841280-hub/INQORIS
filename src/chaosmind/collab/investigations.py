"""Project-linked INQORIS investigations with provenance and access control."""

from __future__ import annotations

import json
import math
from typing import Any, Dict, List, Optional

from .errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    PlatformError,
    ValidationError,
)
from .investigation_model import lifecycle_status_pair
from .security import MAX_METADATA_BYTES, MAX_TEXT_CHARS, clean_text

_ALLOWED_FINDING_SEVERITIES = ("info", "low", "medium", "high", "critical")


def _ensure_manual_evidence_table(conn: Any) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS investigation_manual_evidence ("
        "id TEXT PRIMARY KEY, "
        "investigation_id TEXT NOT NULL, "
        "project_id TEXT NOT NULL, "
        "author_id TEXT NOT NULL, "
        "evidence_type TEXT NOT NULL DEFAULT 'note', "
        "summary TEXT NOT NULL, "
        "detail_json TEXT NOT NULL DEFAULT '{}', "
        "source_ref TEXT, "
        "created_at TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_inv_manual_evidence_inv "
        "ON investigation_manual_evidence(investigation_id)"
    )


def _ensure_manual_findings_table(conn: Any) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS investigation_manual_findings ("
        "id TEXT PRIMARY KEY, "
        "investigation_id TEXT NOT NULL, "
        "project_id TEXT NOT NULL, "
        "author_id TEXT NOT NULL, "
        "finding_type TEXT NOT NULL DEFAULT 'observation', "
        "severity TEXT NOT NULL DEFAULT 'info', "
        "summary TEXT NOT NULL, "
        "evidence_refs_json TEXT NOT NULL DEFAULT '[]', "
        "detail_json TEXT NOT NULL DEFAULT '{}', "
        "created_at TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_inv_manual_findings_inv "
        "ON investigation_manual_findings(investigation_id)"
    )


class InvestigationMixin:

    def _investigation_config(self, domain: str, seed: Any,
                              n_candidates: Any, adaptive: Any,
                              tolerance: Any, model: Any, title: Optional[str],
                              parent_ids: List[str],
                              knowledge_asset_ids: Optional[List[str]] = None) -> Dict[str, Any]:
        from chaosmind.unified.registry import list_domains
        domains = {row["name"] for row in list_domains()}
        if domain not in domains:
            raise ValidationError("unknown domain; choose one of: " + ", ".join(sorted(domains)))
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise ValidationError("seed must be an integer")
        if n_candidates is not None:
            if isinstance(n_candidates, bool) or not isinstance(n_candidates, int):
                raise ValidationError("n_candidates must be an integer or null")
            if n_candidates < 1 or n_candidates > 500:
                raise ValidationError("n_candidates must be between 1 and 500")
        if not isinstance(adaptive, bool):
            raise ValidationError("adaptive must be a boolean")
        if tolerance is not None:
            if isinstance(tolerance, bool) or not isinstance(tolerance, (int, float)):
                raise ValidationError("tolerance must be a number or null")
            if not math.isfinite(float(tolerance)) or float(tolerance) < 0:
                raise ValidationError("tolerance must be finite and non-negative")
            tolerance = float(tolerance)
        if model is not None:
            if not isinstance(model, str) or model not in ("local", "mock"):
                raise ValidationError("model must be null, 'local' or 'mock'")
        if title is not None:
            title = clean_text(title, "title", max_length=200)
        return {
            "domain": domain, "seed": seed, "n_candidates": n_candidates,
            "adaptive": bool(adaptive), "tolerance": tolerance,
            "model": model, "title": title,
            "parent_investigation_ids": list(parent_ids),
            "knowledge_asset_ids": list(knowledge_asset_ids or []),
        }

    def list_evidence(self, actor_id: Optional[str],
                      investigation_id: str) -> Dict[str, Any]:
        """Return the recorded evidence of one investigation with provenance.

        The evidence is read from the stored investigation record. It is not
        recomputed, so what a caller reads is what the run recorded.
        """
        with self.db.transaction() as conn:
            row = self._investigation_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("investigation not found")
            try:
                self._require_project_role(conn, row["project_id"], actor_id,
                                           "viewer")
            except PlatformError:
                raise NotFoundError("investigation not found")
            payload = self._json_load(row["evidence_json"], {}) or {}
            evidence = payload.get("evidence", {}) if isinstance(payload, dict) else {}
            final = payload.get("final", {}) if isinstance(payload, dict) else {}
            _ensure_manual_evidence_table(conn)
            manual_rows = conn.execute(
                "SELECT * FROM investigation_manual_evidence "
                "WHERE investigation_id = ? ORDER BY created_at ASC, rowid ASC",
                (row["id"],),
            ).fetchall()
            manual_evidence = [
                {
                    "id": r["id"],
                    "investigation_id": r["investigation_id"],
                    "project_id": r["project_id"],
                    "author_id": r["author_id"],
                    "author": self._user_brief(conn, r["author_id"]),
                    "evidence_type": r["evidence_type"],
                    "summary": r["summary"],
                    "detail": self._json_load(r["detail_json"], {}),
                    "source_ref": r["source_ref"],
                    "source": "manual",
                    "created_at": r["created_at"],
                }
                for r in manual_rows
            ]
            return {
                "investigation_id": row["id"],
                "project_id": row["project_id"],
                "domain": row["domain"],
                "status": row["status"],
                "validation_status": row["validation_status"],
                "evidence": evidence,
                "final": final,
                "manual_evidence": manual_evidence,
                "manual_evidence_count": len(manual_evidence),
                "provenance": {
                    "source": "investigation_record",
                    "investigation_id": row["id"],
                    "execution_id": row["execution_id"],
                    "artifact_id": row["artifact_id"],
                    "initiator": self._user_brief(conn, row["initiator_id"]),
                    "recorded_at": row["updated_at"],
                    "config": self._json_load(row["config_json"], {}),
                    "note": ("Evidence recorded by the domain run plus any "
                             "manual entries stored in investigation_manual_evidence."),
                },
            }

    def _require_investigation_access(self, conn: Any, investigation_id: str,
                                      actor_id: Optional[str],
                                      role: str = "viewer") -> Any:
        row = self._investigation_row(conn, investigation_id)
        if row is None:
            raise NotFoundError("investigation not found")
        try:
            self._require_project_role(conn, row["project_id"], actor_id,
                                       "viewer")
        except PlatformError:
            raise NotFoundError("investigation not found")
        if role != "viewer":
            self._require_project_role(conn, row["project_id"], actor_id, role)
        return row

    def add_evidence(self, actor_id: Optional[str],
                     investigation_id: str,
                     summary: Any = None,
                     evidence_type: Any = "note",
                     detail: Any = None,
                     source_ref: Any = None) -> Dict[str, Any]:
        """Record a manual evidence entry on an investigation."""
        with self.db.transaction() as conn:
            row = self._require_investigation_access(
                conn, investigation_id, actor_id, role="contributor")
            clean_summary = clean_text(summary, "summary", max_length=2000)
            clean_type = clean_text(evidence_type, "evidence_type", max_length=64)
            clean_source_ref = (
                None if source_ref is None
                else clean_text(source_ref, "source_ref", max_length=512,
                                allow_empty=True) or None
            )
            if detail is None:
                detail_obj: Dict[str, Any] = {}
            elif isinstance(detail, dict):
                detail_obj = detail
            else:
                raise ValidationError("detail must be a JSON object")
            try:
                detail_json = json.dumps(detail_obj, sort_keys=True, default=str)
            except (TypeError, ValueError) as exc:
                raise ValidationError("detail must be JSON serializable") from exc
            if len(detail_json.encode("utf-8")) > MAX_METADATA_BYTES:
                raise ValidationError("detail exceeds maximum size")
            _ensure_manual_evidence_table(conn)
            entry_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO investigation_manual_evidence "
                "(id, investigation_id, project_id, author_id, evidence_type, "
                "summary, detail_json, source_ref, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (entry_id, row["id"], row["project_id"], actor_id, clean_type,
                 clean_summary, detail_json, clean_source_ref, now),
            )
            self._activity(
                conn, actor_id, "investigation.evidence_added",
                project_id=row["project_id"],
                target_type="investigation", target_id=row["id"],
                summary="added manual evidence",
            )
            return {
                "id": entry_id,
                "investigation_id": row["id"],
                "project_id": row["project_id"],
                "author_id": actor_id,
                "author": self._user_brief(conn, actor_id),
                "evidence_type": clean_type,
                "summary": clean_summary,
                "detail": detail_obj,
                "source_ref": clean_source_ref,
                "source": "manual",
                "created_at": now,
            }

    def add_finding(self, actor_id: Optional[str],
                    investigation_id: str,
                    summary: Any = None,
                    finding_type: Any = "observation",
                    severity: Any = "info",
                    evidence_refs: Any = None,
                    detail: Any = None) -> Dict[str, Any]:
        """Record a manual finding entry on an investigation."""
        with self.db.transaction() as conn:
            row = self._require_investigation_access(
                conn, investigation_id, actor_id, role="contributor")
            clean_summary = clean_text(summary, "summary", max_length=2000)
            clean_type = clean_text(finding_type, "finding_type", max_length=64)
            if not isinstance(severity, str):
                raise ValidationError(
                    "severity must be one of: " + ", ".join(_ALLOWED_FINDING_SEVERITIES))
            norm_severity = severity.strip().lower()
            if norm_severity not in _ALLOWED_FINDING_SEVERITIES:
                raise ValidationError(
                    "severity must be one of: " + ", ".join(_ALLOWED_FINDING_SEVERITIES))
            if evidence_refs is None:
                clean_refs: List[str] = []
            elif isinstance(evidence_refs, list):
                clean_refs = []
                for item in evidence_refs:
                    if not isinstance(item, str) or not item.strip():
                        raise ValidationError("evidence_refs entries must be non-empty strings")
                    clean_refs.append(item.strip()[:256])
            else:
                raise ValidationError("evidence_refs must be a list of strings")
            if detail is None:
                detail_obj: Dict[str, Any] = {}
            elif isinstance(detail, dict):
                detail_obj = detail
            else:
                raise ValidationError("detail must be a JSON object")
            try:
                detail_json = json.dumps(detail_obj, sort_keys=True, default=str)
            except (TypeError, ValueError) as exc:
                raise ValidationError("detail must be JSON serializable") from exc
            if len(detail_json.encode("utf-8")) > MAX_METADATA_BYTES:
                raise ValidationError("detail exceeds maximum size")
            refs_json = json.dumps(clean_refs)
            _ensure_manual_findings_table(conn)
            entry_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO investigation_manual_findings "
                "(id, investigation_id, project_id, author_id, finding_type, "
                "severity, summary, evidence_refs_json, detail_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (entry_id, row["id"], row["project_id"], actor_id, clean_type,
                 norm_severity, clean_summary, refs_json, detail_json, now),
            )
            self._activity(
                conn, actor_id, "investigation.finding_added",
                project_id=row["project_id"],
                target_type="investigation", target_id=row["id"],
                summary="added manual finding",
            )
            return {
                "id": entry_id,
                "investigation_id": row["id"],
                "project_id": row["project_id"],
                "author_id": actor_id,
                "author": self._user_brief(conn, actor_id),
                "finding_type": clean_type,
                "severity": norm_severity,
                "summary": clean_summary,
                "evidence_refs": clean_refs,
                "detail": detail_obj,
                "source": "manual",
                "created_at": now,
            }

    def list_findings(self, actor_id: Optional[str],
                      investigation_id: str) -> Dict[str, Any]:
        """Return findings derived from the stored investigation record.

        Reads ``evidence_json`` recorded by the domain run (no re-execution,
        no new table) and projects structured finding entries with provenance.
        """
        with self.db.transaction() as conn:
            row = self._require_investigation_access(
                conn, investigation_id, actor_id, role="viewer")
            payload = self._json_load(row["evidence_json"], {}) or {}
            if not isinstance(payload, dict):
                payload = {}
            evidence = payload.get("evidence") or {}
            if not isinstance(evidence, dict):
                evidence = {}
            final = payload.get("final") or {}
            if not isinstance(final, dict):
                final = {}
            limitations = payload.get("limitations") or []
            if not isinstance(limitations, list):
                limitations = []

            findings: List[Dict[str, Any]] = []
            best = final.get("best")
            if isinstance(best, dict):
                cand = best.get("candidate_id")
                obj = best.get("objective")
                feasible = bool(best.get("feasible"))
                findings.append({
                    "id": "%s:best" % row["id"],
                    "finding_type": "best_candidate",
                    "severity": "info",
                    "summary": (
                        "Best candidate %s (objective=%s, feasible=%s)"
                        % (cand, obj, feasible)
                    ),
                    "candidate_id": cand,
                    "objective": obj,
                    "feasible": feasible,
                    "cost": best.get("cost"),
                    "source": "investigation_record",
                })
            if final.get("abstain"):
                findings.append({
                    "id": "%s:abstain" % row["id"],
                    "finding_type": "abstention",
                    "severity": "warning",
                    "summary": str(
                        final.get("reason") or "investigation abstained"
                    ),
                    "source": "investigation_record",
                })
            for idx, item in enumerate(evidence.get("contradictions") or []):
                findings.append({
                    "id": "%s:contradiction:%d" % (row["id"], idx),
                    "finding_type": "contradiction",
                    "severity": "warning",
                    "summary": (
                        item if isinstance(item, str)
                        else json.dumps(item, sort_keys=True, default=str)
                    ),
                    "detail": item,
                    "source": "investigation_record",
                })
            for idx, tradeoff in enumerate(final.get("tradeoffs") or []):
                findings.append({
                    "id": "%s:tradeoff:%d" % (row["id"], idx),
                    "finding_type": "tradeoff",
                    "severity": "info",
                    "summary": str(tradeoff),
                    "source": "investigation_record",
                })
            for idx, note in enumerate(limitations):
                findings.append({
                    "id": "%s:limitation:%d" % (row["id"], idx),
                    "finding_type": "limitation",
                    "severity": "info",
                    "summary": str(note),
                    "source": "investigation_record",
                })

            _ensure_manual_findings_table(conn)
            manual_rows = conn.execute(
                "SELECT * FROM investigation_manual_findings "
                "WHERE investigation_id = ? ORDER BY created_at ASC, rowid ASC",
                (row["id"],),
            ).fetchall()
            for r in manual_rows:
                findings.append({
                    "id": r["id"],
                    "finding_type": r["finding_type"],
                    "severity": r["severity"],
                    "summary": r["summary"],
                    "author_id": r["author_id"],
                    "author": self._user_brief(conn, r["author_id"]),
                    "evidence_refs": self._json_load(r["evidence_refs_json"], []),
                    "detail": self._json_load(r["detail_json"], {}),
                    "source": "manual",
                    "created_at": r["created_at"],
                })

            return {
                "investigation_id": row["id"],
                "project_id": row["project_id"],
                "domain": row["domain"],
                "status": row["status"],
                "validation_status": row["validation_status"],
                "findings": findings,
                "count": len(findings),
                "manual_count": len(manual_rows),
                "provenance": {
                    "source": "investigation_record",
                    "investigation_id": row["id"],
                    "execution_id": row["execution_id"],
                    "artifact_id": row["artifact_id"],
                    "initiator": self._user_brief(conn, row["initiator_id"]),
                    "recorded_at": row["updated_at"],
                    "note": (
                        "Findings combine run-synthesized entries "
                        "(source='investigation_record') and durable manual "
                        "entries (source='manual')."
                    ),
                },
            }

    @staticmethod
    def _validation_status(result: Dict[str, Any]) -> str:
        final = result.get("final") or {}
        best = final.get("best")
        abstain = bool(final.get("abstain"))
        contradictions = list((result.get("evidence") or {}).get("contradictions") or [])
        if abstain:
            return "abstained"
        if best and best.get("feasible") and not contradictions:
            return "evaluator_validated"
        return "unvalidated"

    def _investigation_row(self, conn: Any, investigation_id: str) -> Any:
        return conn.execute("SELECT * FROM investigations WHERE id = ?",
                            (investigation_id,)).fetchone()

    def _investigation_summary(self, conn: Any, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "initiator": self._user_brief(conn, row["initiator_id"]),
            "execution_id": row["execution_id"],
            "domain": row["domain"],
            "config": self._json_load(row["config_json"], {}),
            "status": row["status"],
            "validation_status": row["validation_status"],
            "ai_assisted": bool(row["ai_assisted"]),
            "shared_public": bool(row["shared_public"]),
            "parent_investigation_ids": self._json_load(row["parent_ids_json"], []),
            "artifact_id": row["artifact_id"],
            "template_id": row["template_id"] if "template_id" in row.keys() else None,
            "template_version": row["template_version"] if "template_version" in row.keys() else None,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def _investigation_detail(self, conn: Any, row: Any) -> Dict[str, Any]:
        data = self._investigation_summary(conn, row)
        data["result"] = self._json_load(row["result_json"], {})
        data["evidence"] = self._json_load(row["evidence_json"], {})
        parent_ids = data["parent_investigation_ids"]
        parents = []
        for parent_id in parent_ids:
            parent = self._investigation_row(conn, parent_id)
            if parent is not None and parent["project_id"] == row["project_id"]:
                parents.append(self._investigation_summary(conn, parent))
        data["parents"] = parents
        if row["artifact_id"]:
            artifact = conn.execute(
                "SELECT * FROM artifacts WHERE id = ? AND deleted_at IS NULL",
                (row["artifact_id"],),
            ).fetchone()
            if artifact is not None:
                data["artifact"] = self._artifact_summary(conn, artifact)
        return data

    def run_investigation(self, actor_id: Optional[str], project_reference: str,
                          domain: str, seed: int = 0,
                          n_candidates: Optional[int] = None,
                          adaptive: bool = False,
                          tolerance: Optional[float] = None,
                          model: Optional[str] = None,
                          title: Optional[str] = None,
                          parent_investigation_ids: Optional[List[str]] = None,
                          knowledge_asset_ids: Optional[List[str]] = None,
                          template_id: Optional[str] = None,
                          template_version: Optional[int] = None) -> Dict[str, Any]:
        parent_ids = list(parent_investigation_ids or [])
        if not isinstance(parent_investigation_ids, (list, type(None))):
            raise ValidationError("parent_investigation_ids must be a list")
        knowledge_ids = list(knowledge_asset_ids or [])
        if not isinstance(knowledge_asset_ids, (list, type(None))):
            raise ValidationError("knowledge_asset_ids must be a list")
        with self.db.transaction() as conn:
            project = self._require_project_role(conn, project_reference, actor_id,
                                                 "contributor")
            config = self._investigation_config(
                domain, seed, n_candidates, adaptive, tolerance, model, title,
                parent_ids, knowledge_ids)
            for parent_id in parent_ids:
                if not isinstance(parent_id, str):
                    raise ValidationError("parent investigation ids must be strings")
                parent = self._investigation_row(conn, parent_id)
                if parent is None or parent["project_id"] != project["id"]:
                    raise NotFoundError("parent investigation not found in this project")
            for kid in knowledge_ids:
                if not isinstance(kid, str):
                    raise ValidationError("knowledge asset ids must be strings")
                krow = conn.execute("SELECT * FROM knowledge_assets WHERE id = ?", (kid,)).fetchone()
                if krow is None or not self._can_view_knowledge(conn, krow, actor_id):
                    raise NotFoundError("knowledge asset not found")
            project_id = project["id"]
            org_id = project["org_id"]

        # Run outside the database lock so long investigations do not block
        # other platform requests.
        from chaosmind.unified.runner import run_domain
        try:
            result = run_domain(
                domain, seed=seed, n_candidates=n_candidates,
                adaptive=bool(adaptive), tolerance=config["tolerance"],
                model=model,
            )
        except ValueError as exc:
            raise ValidationError("investigation configuration is invalid: " + str(exc)) from exc
        except PlatformError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise PlatformError("investigation execution failed: " + str(exc),
                                code="investigation_failed", status=500) from exc

        result_json = json.dumps(result, indent=2, default=str)
        validation_status = self._validation_status(result)
        extensions = result.get("extensions") or {}
        model_info = extensions.get("model") or {}
        ai_assisted = bool(model_info.get("executed"))
        evidence_payload = {
            "evidence": result.get("evidence", {}),
            "final": result.get("final", {}),
            "limitations": result.get("limitations", []),
            "analysis": result.get("analysis", {}),
        }
        evidence_json = json.dumps(evidence_payload, indent=2, default=str)

        with self.db.transaction() as conn:
            project = self._require_project_role(conn, project_id, actor_id,
                                                 "contributor")
            investigation_id = self.new_id()
            run_id = str(result.get("run_id") or investigation_id)
            now = self.now_iso()
            lifecycle_state, lifecycle_status = lifecycle_status_pair(
                "concluded", "completed")
            conn.execute(
                "INSERT INTO investigations(id, project_id, initiator_id, execution_id, "
                "domain, config_json, status, validation_status, ai_assisted, "
                "shared_public, parent_ids_json, result_json, evidence_json, "
                "artifact_id, template_id, template_version, created_at, updated_at, "
                "lifecycle_state) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, NULL, ?, ?, ?, ?, ?)",
                (investigation_id, project["id"], actor_id, run_id, domain,
                 json.dumps(config, sort_keys=True), lifecycle_status,
                 validation_status,
                 1 if ai_assisted else 0, json.dumps(parent_ids), result_json,
                 evidence_json, template_id, template_version, now, now,
                 lifecycle_state),
            )
            # Create a linked report artifact containing the evidence summary.
            artifact_title = title or ("Investigation result: " + domain)
            summary_text = json.dumps({
                "investigation_id": investigation_id,
                "execution_id": run_id,
                "domain": domain,
                "validation_status": validation_status,
                "ai_assisted": ai_assisted,
                "final": result.get("final", {}),
                "evidence": result.get("evidence", {}),
                "limitations": result.get("limitations", []),
            }, indent=2, default=str)
            if len(summary_text) > MAX_TEXT_CHARS:
                summary_text = json.dumps({
                    "investigation_id": investigation_id,
                    "execution_id": run_id,
                    "domain": domain,
                    "validation_status": validation_status,
                    "final": result.get("final", {}),
                    "limitations": result.get("limitations", []),
                }, indent=2, default=str)
            metadata_json = self._metadata_json({
                "investigation_id": investigation_id,
                "execution_id": run_id,
                "domain": domain,
                "validation_status": validation_status,
                "ai_assisted": ai_assisted,
            })
            artifact_id = self.new_id()
            conn.execute(
                "INSERT INTO artifacts(id, project_id, author_id, artifact_type, "
                "title, description, metadata_json, current_version, created_at, "
                "updated_at) VALUES (?, ?, ?, 'report', ?, ?, ?, 1, ?, ?)",
                (artifact_id, project["id"], actor_id, artifact_title,
                 "Auto-generated report for investigation " + run_id,
                 metadata_json, now, now),
            )
            conn.execute(
                "INSERT INTO artifact_versions(id, artifact_id, version, author_id, "
                "created_at, title, description, content_text, metadata_json, "
                "file_id, filename, checksum, size_bytes, change_message) "
                "VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, NULL, NULL, NULL, 0, ?)",
                (self.new_id(), artifact_id, actor_id, now, artifact_title,
                 "Auto-generated report for investigation " + run_id,
                 summary_text, metadata_json, "initial investigation report"),
            )
            conn.execute("UPDATE investigations SET artifact_id = ? WHERE id = ?",
                         (artifact_id, investigation_id))
            self._activity(conn, actor_id, "investigation.completed",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="investigation", target_id=investigation_id,
                           summary="completed %s investigation (%s)" % (
                               domain, validation_status),
                           metadata={"execution_id": run_id,
                                     "domain": domain,
                                     "validation_status": validation_status,
                                     "ai_assisted": ai_assisted,
                                     "artifact_id": artifact_id})
            self._activity(conn, actor_id, "artifact.created",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="artifact", target_id=artifact_id,
                           summary="created investigation report artifact: " + artifact_title)
            row = self._investigation_row(conn, investigation_id)
            detail = self._investigation_detail(conn, row)
            return detail

    def list_investigations(self, actor_id: Optional[str], project_reference: str,
                            limit: int = 50, offset: int = 0) -> Dict[str, Any]:
        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))
        with self.db.transaction() as conn:
            project = self._require_project_role(conn, project_reference, actor_id,
                                                 "viewer")
            total = conn.execute(
                "SELECT COUNT(*) AS n FROM investigations WHERE project_id = ?",
                (project["id"],),
            ).fetchone()["n"]
            rows = conn.execute(
                "SELECT * FROM investigations WHERE project_id = ? "
                "ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (project["id"], limit, offset),
            ).fetchall()
            return {"project_id": project["id"],
                    "investigations": [self._investigation_summary(conn, r)
                                       for r in rows],
                    "total": total, "limit": limit, "offset": offset}

    def get_investigation(self, actor_id: Optional[str],
                          investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._investigation_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("investigation not found")
            try:
                self._require_project_role(conn, row["project_id"], actor_id, "viewer")
            except Exception:
                # Hide private investigation existence from unauthorized callers.
                raise NotFoundError("investigation not found")
            return self._investigation_detail(conn, row)

    def share_investigation(self, actor_id: Optional[str], investigation_id: str,
                            share_public: bool) -> Dict[str, Any]:
        if not isinstance(share_public, bool):
            raise ValidationError("share_public must be a boolean")
        with self.db.transaction() as conn:
            row = self._investigation_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("investigation not found")
            project = self._project_row(conn, row["project_id"])
            if project is None:
                raise NotFoundError("investigation not found")
            self._require_project_role(conn, project["id"], actor_id, "admin")
            if share_public and (project["visibility"] != "public"
                                 or project["status"] != "active"):
                raise ForbiddenError(
                    "public sharing requires an active public project; private projects cannot leak")
            now = self.now_iso()
            conn.execute(
                "UPDATE investigations SET shared_public = ?, updated_at = ? WHERE id = ?",
                (1 if share_public else 0, now, investigation_id),
            )
            self._activity(conn, actor_id,
                           "investigation.shared" if share_public else "investigation.unshared",
                           project_id=project["id"], org_id=project["org_id"],
                           target_type="investigation", target_id=investigation_id,
                           summary=("made investigation results public"
                                    if share_public else "removed public investigation share"))
            updated = self._investigation_row(conn, investigation_id)
            return self._investigation_detail(conn, updated)

    def get_public_investigation(self, investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._investigation_row(conn, investigation_id)
            if row is None or not row["shared_public"]:
                raise NotFoundError("public investigation not found")
            project = self._project_row(conn, row["project_id"])
            if project is None or project["visibility"] != "public" \
                    or project["status"] != "active":
                raise NotFoundError("public investigation not found")
            result = self._json_load(row["result_json"], {})
            extensions = result.get("extensions") or {}
            assistance = extensions.get("ai_assistance") or {}
            model_info = extensions.get("model") or {}
            return {
                "id": row["id"],
                "project": self._project_summary(conn, project),
                "initiator": self._user_brief(conn, row["initiator_id"]),
                "execution_id": row["execution_id"],
                "domain": row["domain"],
                "config": self._json_load(row["config_json"], {}),
                "status": row["status"],
                "validation_status": row["validation_status"],
                "ai_assisted": bool(row["ai_assisted"]),
                "parent_investigation_ids": self._json_load(row["parent_ids_json"], []),
                "problem": result.get("problem", {}),
                "analysis": result.get("analysis", {}),
                "final": result.get("final", {}),
                "evidence": result.get("evidence", {}),
                "limitations": result.get("limitations", []),
                "ai_assistance": {
                    "provider": assistance.get("provider"),
                    "model": assistance.get("model"),
                    "real_inference": assistance.get("real_inference"),
                    "mock": assistance.get("mock"),
                    "authority": "advisory",
                    "verified_by_domain": False,
                    "stage_summary": assistance.get("stage_summary"),
                    "final_report": assistance.get("final_report"),
                    "model_claims_are_authoritative": False,
                } if assistance else None,
                "model": {
                    "status": model_info.get("status"),
                    "provider": model_info.get("provider"),
                    "model": model_info.get("model"),
                    "executed": model_info.get("executed"),
                    "real_inference": model_info.get("real_inference"),
                    "mock": model_info.get("mock"),
                } if model_info else None,
                "artifact_id": row["artifact_id"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
