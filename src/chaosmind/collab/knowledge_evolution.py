"""Knowledge evolution engine.

Extends the existing reusable knowledge assets with a validation lifecycle,
version history, relationships, cross-project discovery, investigation
retrieval, recurring pattern detection and knowledge-assisted planning.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from .security import clean_text

EVOLUTION_STATUSES = (
    "proposed", "under_review", "evidence_supported",
    "independently_validated", "contradicted", "outdated", "withdrawn",
)

EVO_TRANSITIONS = {
    "proposed": {"under_review", "withdrawn"},
    "under_review": {"proposed", "evidence_supported", "contradicted", "withdrawn"},
    "evidence_supported": {"independently_validated", "contradicted", "outdated", "withdrawn"},
    "independently_validated": {"contradicted", "outdated", "withdrawn"},
    "contradicted": {"under_review", "withdrawn"},
    "outdated": {"under_review", "withdrawn"},
    "withdrawn": set(),
}

RELATION_TYPES = (
    "supports", "contradicts", "extends", "depends_on", "related_to",
    "derived_from", "supersedes", "applies_to", "does_not_apply_to",
)


class KnowledgeEvolutionMixin:

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _evo_row(self, conn, asset_id):
        return conn.execute(
            "SELECT * FROM knowledge_assets WHERE id = ?", (asset_id,)).fetchone()

    def _evo_status(self, row):
        status = row["evolution_status"] if "evolution_status" in row.keys() else None
        return status or "proposed"

    def _knowledge_evo_dict(self, conn, row):
        base = self._knowledge_dict(conn, row)
        base["evolution_status"] = self._evo_status(row)
        base["confidence"] = row["confidence"] if "confidence" in row.keys() else None
        base["applicability"] = row["applicability"] if "applicability" in row.keys() else ""
        base["limitations"] = row["limitations"] if "limitations" in row.keys() else ""
        base["version"] = row["version"] if "version" in row.keys() else 1
        return base

    def _can_manage_knowledge(self, conn, row, actor_id):
        project = self._project_row(conn, row["source_project_id"])
        if project is None:
            raise NotFoundError("knowledge asset not found")
        self._require_project_role(conn, project["id"], actor_id, "admin")
        return project

    def _record_validation_event(self, conn, knowledge_id, from_status, to_status,
                                 actor_id, evidence_refs=None, comment=""):
        conn.execute(
            "INSERT INTO knowledge_validation_events("
            "id, knowledge_id, from_status, to_status, actor_id, evidence_refs, "
            "comment, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (self.new_id(), knowledge_id, from_status, to_status, actor_id,
             json.dumps(list(evidence_refs or [])), clean_text(comment, "comment",
                                                              max_length=2000, allow_empty=True),
             self.now_iso()),
        )

    def _snapshot_version(self, conn, row, actor_id, reason=""):
        version = int(row["version"]) if row["version"] is not None else 1
        conn.execute(
            "INSERT OR IGNORE INTO knowledge_versions("
            "id, knowledge_id, version, title, description, content_text, "
            "metadata_json, validation_status, evolution_status, confidence, "
            "applicability, limitations, changed_by, change_reason, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (self.new_id(), row["id"], version, row["title"], row["description"],
             row["content_text"], row["metadata_json"], row["validation_status"],
             self._evo_status(row), row["confidence"], row["applicability"],
             row["limitations"], actor_id, clean_text(reason, "reason",
                                                     max_length=500, allow_empty=True),
             self.now_iso()),
        )

    # ------------------------------------------------------------------
    # Validation lifecycle
    # ------------------------------------------------------------------
    def propose_knowledge_evolution(self, actor_id, asset_id, confidence=None,
                                    applicability="", limitations="",
                                    evidence_refs=None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._evo_row(conn, asset_id)
            if row is None:
                raise NotFoundError("knowledge asset not found")
            self._can_manage_knowledge(conn, row, actor_id)
            old = self._evo_status(row)
            if old not in ("proposed",):
                # allow re-proposal only from proposed
                if old != "proposed":
                    raise ConflictError("knowledge is not in proposed state")
            now = self.now_iso()
            conn.execute(
                "UPDATE knowledge_assets SET evolution_status='proposed', confidence=?, "
                "applicability=?, limitations=?, updated_at=? WHERE id=?",
                (confidence, clean_text(applicability, "applicability", max_length=2000, allow_empty=True),
                 clean_text(limitations, "limitations", max_length=4000, allow_empty=True),
                 now, asset_id),
            )
            self._record_validation_event(conn, asset_id, old, "proposed", actor_id,
                                         evidence_refs=evidence_refs, comment="proposed")
            updated = self._evo_row(conn, asset_id)
            return self._knowledge_evo_dict(conn, updated)

    def submit_knowledge_for_review(self, actor_id, asset_id, comment="") -> Dict[str, Any]:
        return self._transition_evolution(actor_id, asset_id, "under_review",
                                          evidence_refs=None, comment=comment)

    def mark_knowledge_evidence_supported(self, actor_id, asset_id,
                                          evidence_refs=None, comment="") -> Dict[str, Any]:
        return self._transition_evolution(actor_id, asset_id, "evidence_supported",
                                          evidence_refs=evidence_refs, comment=comment)

    def validate_knowledge_independently(self, actor_id, asset_id,
                                         evidence_refs=None, comment="") -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._evo_row(conn, asset_id)
            if row is None:
                raise NotFoundError("knowledge asset not found")
            self._can_manage_knowledge(conn, row, actor_id)
            ai_generated = bool(row["ai_generated"])
            if ai_generated:
                raise ForbiddenError("AI-generated knowledge cannot be independently validated without human verification")
            old = self._evo_status(row)
            if "independently_validated" not in EVO_TRANSITIONS.get(old, set()):
                raise ConflictError("invalid knowledge state transition: %s to independently_validated" % old)
            if not evidence_refs:
                raise ValidationError("evidence references are required for independent validation")
            self._snapshot_version(conn, row, actor_id, reason="independent validation")
            now = self.now_iso()
            conn.execute(
                "UPDATE knowledge_assets SET evolution_status='independently_validated', "
                "version=version+1, updated_at=? WHERE id=?",
                (now, asset_id),
            )
            self._record_validation_event(conn, asset_id, old, "independently_validated",
                                         actor_id, evidence_refs=evidence_refs, comment=comment)
            updated = self._evo_row(conn, asset_id)
            return self._knowledge_evo_dict(conn, updated)

    def mark_knowledge_contradicted(self, actor_id, asset_id, evidence_refs=None,
                                    comment="") -> Dict[str, Any]:
        return self._transition_evolution(actor_id, asset_id, "contradicted",
                                          evidence_refs=evidence_refs, comment=comment)

    def mark_knowledge_outdated(self, actor_id, asset_id, comment="") -> Dict[str, Any]:
        return self._transition_evolution(actor_id, asset_id, "outdated",
                                          evidence_refs=None, comment=comment)

    def withdraw_knowledge(self, actor_id, asset_id, comment="") -> Dict[str, Any]:
        return self._transition_evolution(actor_id, asset_id, "withdrawn",
                                          evidence_refs=None, comment=comment)

    def _transition_evolution(self, actor_id, asset_id, new_status,
                               evidence_refs=None, comment=""):
        if new_status not in EVOLUTION_STATUSES:
            raise ValidationError("invalid evolution status")
        with self.db.transaction() as conn:
            row = self._evo_row(conn, asset_id)
            if row is None:
                raise NotFoundError("knowledge asset not found")
            self._can_manage_knowledge(conn, row, actor_id)
            old = self._evo_status(row)
            if new_status not in EVO_TRANSITIONS.get(old, set()):
                raise ConflictError("invalid knowledge state transition: %s to %s" % (old, new_status))
            # evidence_supported requires evidence refs
            if new_status == "evidence_supported" and not evidence_refs:
                raise ValidationError("evidence references are required")
            self._snapshot_version(conn, row, actor_id, reason=new_status)
            now = self.now_iso()
            conn.execute(
                "UPDATE knowledge_assets SET evolution_status=?, version=version+1, updated_at=? WHERE id=?",
                (new_status, now, asset_id),
            )
            self._record_validation_event(conn, asset_id, old, new_status, actor_id,
                                         evidence_refs=evidence_refs, comment=comment)
            updated = self._evo_row(conn, asset_id)
            return self._knowledge_evo_dict(conn, updated)

    # ------------------------------------------------------------------
    # Version history
    # ------------------------------------------------------------------
    def list_knowledge_versions(self, actor_id, asset_id) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._evo_row(conn, asset_id)
            if row is None or not self._can_view_knowledge(conn, row, actor_id):
                raise NotFoundError("knowledge asset not found")
            rows = conn.execute(
                "SELECT * FROM knowledge_versions WHERE knowledge_id = ? ORDER BY version DESC",
                (asset_id,)).fetchall()
            versions = []
            for r in rows:
                versions.append({
                    "id": r["id"], "knowledge_id": r["knowledge_id"],
                    "version": r["version"], "title": r["title"],
                    "description": r["description"], "content_text": r["content_text"],
                    "metadata": self._json_load(r["metadata_json"], {}),
                    "validation_status": r["validation_status"],
                    "evolution_status": r["evolution_status"],
                    "confidence": r["confidence"], "applicability": r["applicability"],
                    "limitations": r["limitations"], "changed_by": r["changed_by"],
                    "change_reason": r["change_reason"], "created_at": r["created_at"],
                })
            return {"knowledge_id": asset_id, "versions": versions}

    # ------------------------------------------------------------------
    # Relationships
    # ------------------------------------------------------------------
    def add_knowledge_relationship(self, actor_id, source_id, target_id,
                                   relation_type, reason="", ai_generated=False) -> Dict[str, Any]:
        if relation_type not in RELATION_TYPES:
            raise ValidationError("invalid relation type")
        if source_id == target_id:
            raise ValidationError("a knowledge record cannot relate to itself")
        with self.db.transaction() as conn:
            src = self._evo_row(conn, source_id)
            tgt = self._evo_row(conn, target_id)
            if src is None or tgt is None:
                raise NotFoundError("knowledge asset not found")
            # permission: must manage source project
            self._can_manage_knowledge(conn, src, actor_id)
            # cycle prevention for depends_on / derived_from / supersedes
            if relation_type in ("depends_on", "derived_from", "supersedes"):
                if self._creates_cycle(conn, source_id, target_id, relation_type):
                    raise ConflictError("relationship would create a cycle")
            # permission to view target
            if not self._can_view_knowledge(conn, tgt, actor_id):
                raise NotFoundError("knowledge asset not found")
            rid = self.new_id()
            now = self.now_iso()
            try:
                conn.execute(
                    "INSERT INTO knowledge_relationships("
                    "id, source_knowledge_id, target_knowledge_id, relation_type, reason, "
                    "provenance, ai_generated, created_by, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (rid, source_id, target_id, relation_type,
                     clean_text(reason, "reason", max_length=1000, allow_empty=True),
                     "user", 1 if ai_generated else 0, actor_id, now),
                )
            except Exception as exc:
                raise ConflictError("relationship already exists") from exc
            self._activity(conn, actor_id, "knowledge.relationship_added",
                           target_type="knowledge_relationship", target_id=rid,
                           summary="added %s relationship" % relation_type)
            row = conn.execute(
                "SELECT * FROM knowledge_relationships WHERE id = ?", (rid,)).fetchone()
            return self._rel_dict(row)

    def _creates_cycle(self, conn, source_id, target_id, relation_type):
        # Check if target already reaches source via same relation type.
        seen = set()
        stack = [target_id]
        while stack:
            cur = stack.pop()
            if cur == source_id:
                return True
            if cur in seen:
                continue
            seen.add(cur)
            rows = conn.execute(
                "SELECT target_knowledge_id FROM knowledge_relationships "
                "WHERE source_knowledge_id = ? AND relation_type = ?",
                (cur, relation_type),
            ).fetchall()
            for r in rows:
                stack.append(r["target_knowledge_id"])
        return False

    def _rel_dict(self, row):
        return {
            "id": row["id"],
            "source_knowledge_id": row["source_knowledge_id"],
            "target_knowledge_id": row["target_knowledge_id"],
            "relation_type": row["relation_type"],
            "reason": row["reason"],
            "provenance": row["provenance"],
            "ai_generated": bool(row["ai_generated"]),
            "created_by": row["created_by"],
            "created_at": row["created_at"],
        }

    def list_knowledge_relationships(self, actor_id, asset_id) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._evo_row(conn, asset_id)
            if row is None or not self._can_view_knowledge(conn, row, actor_id):
                raise NotFoundError("knowledge asset not found")
            rows = conn.execute(
                "SELECT * FROM knowledge_relationships "
                "WHERE source_knowledge_id = ? OR target_knowledge_id = ?",
                (asset_id, asset_id),
            ).fetchall()
            rels = []
            for r in rows:
                # visibility check on both endpoints
                src = self._evo_row(conn, r["source_knowledge_id"])
                tgt = self._evo_row(conn, r["target_knowledge_id"])
                if src is None or tgt is None:
                    continue
                if not (self._can_view_knowledge(conn, src, actor_id) and
                        self._can_view_knowledge(conn, tgt, actor_id)):
                    continue
                rels.append(self._rel_dict(r))
            return {"knowledge_id": asset_id, "relationships": rels}

    def remove_knowledge_relationship(self, actor_id, relationship_id) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM knowledge_relationships WHERE id = ?", (relationship_id,)).fetchone()
            if row is None:
                raise NotFoundError("relationship not found")
            src = self._evo_row(conn, row["source_knowledge_id"])
            if src is None:
                raise NotFoundError("relationship not found")
            self._can_manage_knowledge(conn, src, actor_id)
            conn.execute("DELETE FROM knowledge_relationships WHERE id = ?", (relationship_id,))
            return {"deleted": True, "id": relationship_id}

    # ------------------------------------------------------------------
    # Cross-project discovery and retrieval
    # ------------------------------------------------------------------
    def search_knowledge_evolution(self, actor_id=None, q=None, domain=None,
                                   evolution_status=None, asset_type=None,
                                   limit=20, offset=0) -> Dict[str, Any]:
        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))
        clauses = []
        params = []
        if asset_type:
            clauses.append("asset_type = ?")
            params.append(asset_type)
        if evolution_status:
            if evolution_status not in EVOLUTION_STATUSES:
                raise ValidationError("invalid evolution status filter")
            clauses.append("evolution_status = ?")
            params.append(evolution_status)
        if q:
            like = "%" + q.strip() + "%"
            clauses.append("(LOWER(title) LIKE LOWER(?) OR LOWER(description) LIKE LOWER(?) OR LOWER(COALESCE(content_text,'')) LIKE LOWER(?))")
            params.extend([like, like, like])
        where = " AND ".join(clauses) if clauses else "1=1"
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM knowledge_assets WHERE " + where + " ORDER BY created_at DESC",
                params,
            ).fetchall()
            items = []
            for row in rows:
                if not self._can_view_knowledge(conn, row, actor_id):
                    continue
                if actor_id is None and row["visibility"] != "public":
                    continue
                # domain filter via metadata or applicability (best-effort)
                if domain:
                    meta = self._json_load(row["metadata_json"], {})
                    if str(meta.get("domain", "")).lower() != str(domain).lower() and \
                       str(row["applicability"]).lower().find(str(domain).lower()) < 0:
                        continue
                items.append(self._knowledge_evo_dict(conn, row))
            total = len(items)
            return {"assets": items[offset:offset + limit], "total": total,
                    "limit": limit, "offset": offset}

    def retrieve_relevant_knowledge(self, actor_id, problem_text, domain=None,
                                    limit=10) -> Dict[str, Any]:
        # Simple deterministic retrieval: keyword overlap + status weighting.
        terms = set((problem_text or "").lower().split())
        with self.db.transaction() as conn:
            rows = conn.execute("SELECT * FROM knowledge_assets").fetchall()
            scored = []
            for row in rows:
                if not self._can_view_knowledge(conn, row, actor_id):
                    continue
                if actor_id is None and row["visibility"] != "public":
                    continue
                text = " ".join([row["title"] or "", row["description"] or "",
                                 row["content_text"] or "", row["applicability"] or ""])
                rterms = set(text.lower().split())
                overlap = len(terms & rterms)
                if overlap == 0:
                    continue
                status = self._evo_status(row)
                weight = {"independently_validated": 5, "evidence_supported": 4,
                          "under_review": 2, "proposed": 1, "contradicted": -2,
                          "outdated": -3, "withdrawn": -10}.get(status, 0)
                score = overlap + weight
                scored.append((score, row))
            scored.sort(key=lambda x: x[0], reverse=True)
            items = []
            for score, row in scored[:limit]:
                d = self._knowledge_evo_dict(conn, row)
                d["relevance_score"] = score
                items.append(d)
            return {"problem": problem_text, "domain": domain,
                    "knowledge": items, "count": len(items)}

    # ------------------------------------------------------------------
    # Pattern detection
    # ------------------------------------------------------------------
    def detect_knowledge_patterns(self, actor_id, domain=None) -> Dict[str, Any]:
        # Group investigations by domain and find repeated objectives keywords.
        with self.db.transaction() as conn:
            q = "SELECT * FROM autonomous_investigations"
            params = []
            if domain:
                q += " WHERE domain = ?"
                params.append(domain)
            rows = conn.execute(q, params).fetchall()
            # Collect objective keywords from problem statements
            from collections import Counter
            words = Counter()
            inv_ids = []
            for r in rows:
                try:
                    self._autonomous_permission(conn, r, actor_id, "viewer")
                except Exception:
                    continue
                inv_ids.append(r["id"])
                for w in (r["problem_statement"] or "").lower().split():
                    if len(w) > 4:
                        words[w] += 1
            patterns = []
            for w, c in words.most_common(5):
                if c < 2:
                    continue
                pid = self.new_id()
                now = self.now_iso()
                conn.execute(
                    "INSERT INTO knowledge_patterns("
                    "id, domain, pattern_type, title, description, "
                    "supporting_investigations, evidence_refs, detection_method, "
                    "validation_status, created_by, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'proposed', ?, ?, ?)",
                    (pid, domain or "general", "recurring_term", "Recurring term: " + w,
                     "Term appears in %d investigations." % c,
                     json.dumps(inv_ids), "[]", "term_frequency", actor_id, now, now),
                )
                patterns.append({"id": pid, "term": w, "count": c})
            return {"domain": domain, "patterns": patterns, "investigations": len(inv_ids)}

    # ------------------------------------------------------------------
    # Investigation knowledge links
    # ------------------------------------------------------------------
    def link_knowledge_to_investigation(self, actor_id, investigation_id,
                                        knowledge_id, influence_type="retrieved",
                                        note="") -> Dict[str, Any]:
        with self.db.transaction() as conn:
            inv_row = self._autonomous_row(conn, investigation_id)
            if inv_row is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, inv_row, actor_id, "contributor")
            krow = self._evo_row(conn, knowledge_id)
            if krow is None or not self._can_view_knowledge(conn, krow, actor_id):
                raise NotFoundError("knowledge asset not found")
            lid = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO investigation_knowledge_links("
                "id, investigation_id, knowledge_id, influence_type, note, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (lid, investigation_id, knowledge_id, influence_type,
                 clean_text(note, "note", max_length=500, allow_empty=True), now),
            )
            return {"id": lid, "investigation_id": investigation_id,
                    "knowledge_id": knowledge_id, "influence_type": influence_type,
                    "note": note, "created_at": now}

    def list_investigation_knowledge(self, actor_id, investigation_id) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            inv_row = self._autonomous_row(conn, investigation_id)
            if inv_row is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, inv_row, actor_id, "viewer")
            rows = conn.execute(
                "SELECT * FROM investigation_knowledge_links WHERE investigation_id = ?",
                (investigation_id,)).fetchall()
            links = []
            for r in rows:
                krow = self._evo_row(conn, r["knowledge_id"])
                if krow is None or not self._can_view_knowledge(conn, krow, actor_id):
                    continue
                links.append({
                    "id": r["id"], "knowledge_id": r["knowledge_id"],
                    "influence_type": r["influence_type"], "note": r["note"],
                    "created_at": r["created_at"],
                    "knowledge": self._knowledge_evo_dict(conn, krow),
                })
            return {"investigation_id": investigation_id, "links": links}

    # ------------------------------------------------------------------
    # Knowledge-assisted planning
    # ------------------------------------------------------------------
    def enrich_autonomous_plan_with_knowledge(self, actor_id, investigation_id) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._autonomous_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, row, actor_id, "contributor")
            text = row["problem_statement"]
            domain = row["domain"]
        retrieval = self.retrieve_relevant_knowledge(actor_id, text, domain)
        for item in retrieval["knowledge"][:5]:
            try:
                self.link_knowledge_to_investigation(actor_id, investigation_id,
                                                     item["id"], influence_type="retrieved",
                                                     note="auto-retrieved for planning")
            except Exception:
                pass
        return {"investigation_id": investigation_id, "retrieved": retrieval["count"],
                "knowledge": retrieval["knowledge"]}
