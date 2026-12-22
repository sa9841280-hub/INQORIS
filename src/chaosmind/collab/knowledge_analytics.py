"""Knowledge network analytics and evidence-aware trust indicators."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .errors import NotFoundError, ValidationError


class KnowledgeNetworkAnalyticsMixin:

    def _accessible_knowledge_rows(self, conn: Any, actor_id: Optional[str],
                                   project_reference: Optional[str] = None) -> List[Any]:
        if project_reference is not None:
            project = self._require_project_view(conn, project_reference, actor_id)
            rows = conn.execute(
                "SELECT * FROM knowledge_assets WHERE source_project_id = ?",
                (project["id"],),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM knowledge_assets").fetchall()
        result = []
        for row in rows:
            if self._can_view_knowledge(conn, row, actor_id):
                result.append(row)
        return result

    def analyze_knowledge_network(self, actor_id: Optional[str],
                                  project_reference: Optional[str] = None,
                                  knowledge_id: Optional[str] = None,
                                  limit: int = 100) -> Dict[str, Any]:
        limit = max(1, min(int(limit), 200))
        with self.db.transaction() as conn:
            rows = self._accessible_knowledge_rows(conn, actor_id, project_reference)
            if knowledge_id is not None:
                target = conn.execute(
                    "SELECT * FROM knowledge_assets WHERE id = ?", (knowledge_id,)).fetchone()
                if target is None or not self._can_view_knowledge(conn, target, actor_id):
                    raise NotFoundError("knowledge asset not found")
                rows = [r for r in rows if r["id"] == knowledge_id]
            # index
            by_id = {r["id"]: r for r in rows}
            # relationships among accessible knowledge
            rel_rows = conn.execute(
                "SELECT * FROM knowledge_relationships").fetchall()
            edges = []
            for r in rel_rows:
                src = by_id.get(r["source_knowledge_id"])
                tgt = by_id.get(r["target_knowledge_id"])
                if src is None or tgt is None:
                    continue
                edges.append({
                    "id": r["id"],
                    "source": r["source_knowledge_id"],
                    "target": r["target_knowledge_id"],
                    "relation_type": r["relation_type"],
                    "reason": r["reason"],
                    "provenance": r["provenance"],
                })
                if len(edges) >= limit:
                    break
            # reuse references
            reuse_rows = conn.execute(
                "SELECT * FROM knowledge_reuse_references").fetchall()
            reuse_edges = []
            for r in reuse_rows:
                asset = by_id.get(r["source_knowledge_id"])
                if asset is None:
                    continue
                receiving_project = self._project_row(conn, r["receiving_project_id"])
                if receiving_project is None or not self._can_view_project(conn, receiving_project, actor_id):
                    continue
                reuse_edges.append({
                    "knowledge_id": r["source_knowledge_id"],
                    "receiving_project_id": r["receiving_project_id"],
                    "receiving_project": receiving_project["name"],
                })
                if len(reuse_edges) >= limit:
                    break
            # validation distribution
            validation_counts = {}
            for r in rows:
                validation_counts[r["validation_status"]] = validation_counts.get(r["validation_status"], 0) + 1
            # orphaned knowledge: no relationships and no reuse
            connected_ids = set()
            for e in edges:
                connected_ids.add(e["source"])
                connected_ids.add(e["target"])
            reused_ids = {e["knowledge_id"] for e in reuse_edges}
            orphaned = [r["id"] for r in rows if r["id"] not in connected_ids and r["id"] not in reused_ids]
            # conflicting pairs
            conflicting = [e for e in edges if e["relation_type"] in ("contradicts",)]
            # review counts
            review_counts = {}
            for r in rows:
                cnt = conn.execute(
                    "SELECT COUNT(*) AS c FROM knowledge_reviews WHERE knowledge_id = ?",
                    (r["id"],)).fetchone()["c"]
                review_counts[r["id"]] = cnt
            unresolved_reviews = sum(1 for k, v in review_counts.items() if v > 0)
            # investigations linked
            linked_investigations = 0
            for r in rows:
                if r["source_investigation_id"]:
                    linked_investigations += 1
            return {
                "scope": "project" if project_reference else "accessible",
                "knowledge_count": len(rows),
                "nodes": [{"id": r["id"], "title": r["title"],
                           "asset_type": r["asset_type"],
                           "validation_status": r["validation_status"],
                           "source_project_id": r["source_project_id"]} for r in rows[:limit]],
                "edges": edges,
                "reuse_edges": reuse_edges,
                "validation_distribution": validation_counts,
                "orphaned_knowledge_ids": orphaned[:limit],
                "conflicting_relationships": conflicting[:limit],
                "unresolved_review_knowledge_count": unresolved_reviews,
                "investigation_linked_count": linked_investigations,
                "limits": {"limit": limit},
            }

    def get_knowledge_trust_indicators(self, actor_id: Optional[str],
                                      asset_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            asset = conn.execute(
                "SELECT * FROM knowledge_assets WHERE id = ?", (asset_id,)).fetchone()
            if asset is None or not self._can_view_knowledge(conn, asset, actor_id):
                raise NotFoundError("knowledge asset not found")
            # provenance completeness
            provenance = {
                "has_source_project": bool(asset["source_project_id"]),
                "has_author": bool(asset["author_id"]),
                "has_source_version": asset["source_version"] is not None,
                "has_source_artifact": bool(asset["source_artifact_id"]),
                "has_source_investigation": bool(asset["source_investigation_id"]),
            }
            provenance_complete = all(provenance.values()) if asset["source_artifact_id"] or asset["source_investigation_id"] else (provenance["has_source_project"] and provenance["has_author"])
            # evidence relationships
            supports = conn.execute(
                "SELECT COUNT(*) AS c FROM knowledge_relationships "
                "WHERE target_knowledge_id = ? AND relation_type = 'supports'",
                (asset_id,)).fetchone()["c"]
            contradicts = conn.execute(
                "SELECT COUNT(*) AS c FROM knowledge_relationships "
                "WHERE (source_knowledge_id = ? OR target_knowledge_id = ?) AND relation_type = 'contradicts'",
                (asset_id, asset_id)).fetchone()["c"]
            # review evidence
            review_supporting = conn.execute(
                "SELECT COUNT(*) AS c FROM knowledge_review_evidence kre "
                "JOIN knowledge_reviews kr ON kr.id = kre.review_id "
                "WHERE kr.knowledge_id = ? AND kre.evidence_type = 'supporting'",
                (asset_id,)).fetchone()["c"]
            review_contradictory = conn.execute(
                "SELECT COUNT(*) AS c FROM knowledge_review_evidence kre "
                "JOIN knowledge_reviews kr ON kr.id = kre.review_id "
                "WHERE kr.knowledge_id = ? AND kre.evidence_type = 'contradictory'",
                (asset_id,)).fetchone()["c"]
            # governance decisions
            gov_rows = conn.execute(
                "SELECT * FROM knowledge_governance_decisions WHERE knowledge_id = ? "
                "ORDER BY created_at DESC", (asset_id,)).fetchall()
            # reuse references
            reuse_count = conn.execute(
                "SELECT COUNT(*) AS c FROM knowledge_reuse_references WHERE source_knowledge_id = ?",
                (asset_id,)).fetchone()["c"]
            # unresolved reviews
            open_reviews = conn.execute(
                "SELECT COUNT(*) AS c FROM knowledge_reviews WHERE knowledge_id = ? "
                "AND status IN ('open','escalated')", (asset_id,)).fetchone()["c"]
            # version freshness
            source_freshness = "unknown"
            if asset["source_artifact_id"]:
                art = conn.execute(
                    "SELECT current_version FROM artifacts WHERE id = ? AND deleted_at IS NULL",
                    (asset["source_artifact_id"],)).fetchone()
                if art is not None:
                    if asset["source_version"] == art["current_version"]:
                        source_freshness = "current"
                    else:
                        source_freshness = "stale"
            return {
                "knowledge_id": asset_id,
                "validation_status": asset["validation_status"],
                "ai_generated": bool(asset["ai_generated"]),
                "provenance": provenance,
                "provenance_complete": provenance_complete,
                "evidence": {
                    "supporting_relationships": supports,
                    "contradictory_relationships": contradicts,
                    "supporting_review_evidence": review_supporting,
                    "contradictory_review_evidence": review_contradictory,
                },
                "governance": {
                    "decision_count": len(gov_rows),
                    "latest_decision": ({"decision_type": gov_rows[0]["decision_type"],
                                         "new_status": gov_rows[0]["new_status"],
                                         "created_at": gov_rows[0]["created_at"]}
                                        if gov_rows else None),
                },
                "reuse_reference_count": reuse_count,
                "open_review_count": open_reviews,
                "source_version_freshness": source_freshness,
                "limitations": [
                    "Indicators are based on recorded evidence and governance history.",
                    "They do not prove correctness.",
                ],
            }

    def detect_knowledge_gaps(self, actor_id: Optional[str],
                              project_reference: Optional[str] = None,
                              limit: int = 50) -> Dict[str, Any]:
        limit = max(1, min(int(limit), 200))
        with self.db.transaction() as conn:
            rows = self._accessible_knowledge_rows(conn, actor_id, project_reference)
            gaps = []
            for r in rows:
                asset_id = r["id"]
                supports = conn.execute(
                    "SELECT COUNT(*) AS c FROM knowledge_relationships "
                    "WHERE target_knowledge_id = ? AND relation_type = 'supports'",
                    (asset_id,)).fetchone()["c"]
                has_provenance = bool(r["source_project_id"] and r["author_id"])
                open_reviews = conn.execute(
                    "SELECT COUNT(*) AS c FROM knowledge_reviews WHERE knowledge_id = ? "
                    "AND status IN ('open','escalated')", (asset_id,)).fetchone()["c"]
                connected = conn.execute(
                    "SELECT COUNT(*) AS c FROM knowledge_relationships "
                    "WHERE source_knowledge_id = ? OR target_knowledge_id = ?",
                    (asset_id, asset_id)).fetchone()["c"]
                gap_types = []
                if supports == 0:
                    gap_types.append("no_supporting_evidence")
                if not has_provenance:
                    gap_types.append("missing_provenance")
                if open_reviews > 0:
                    gap_types.append("unresolved_reviews")
                if connected == 0:
                    gap_types.append("weakly_connected")
                if gap_types:
                    gaps.append({
                        "knowledge_id": asset_id,
                        "title": r["title"],
                        "validation_status": r["validation_status"],
                        "gap_types": gap_types,
                        "open_review_count": open_reviews,
                    })
                if len(gaps) >= limit:
                    break
            # investigations with incomplete evidence
            inv_gaps = []
            inv_rows = conn.execute("SELECT * FROM investigations").fetchall()
            for inv in inv_rows:
                project = self._project_row(conn, inv["project_id"])
                if project is None or not self._can_view_project(conn, project, actor_id):
                    continue
                evidence = self._json_load(inv["evidence_json"], {})
                if not evidence:
                    inv_gaps.append({"investigation_id": inv["id"], "project_id": inv["project_id"]})
                if len(inv_gaps) >= limit:
                    break
            return {
                "knowledge_gaps": gaps,
                "investigation_evidence_gaps": inv_gaps,
                "total_knowledge_gaps": len(gaps),
            }

    def get_cross_project_insights(self, actor_id: Optional[str],
                                   problem_text: Optional[str] = None,
                                   domain: Optional[str] = None,
                                   limit: int = 20) -> Dict[str, Any]:
        limit = max(1, min(int(limit), 100))
        relevant = self.retrieve_relevant_knowledge(actor_id, problem_text or "", domain=domain, limit=limit)
        with self.db.transaction() as conn:
            # conflicting findings among accessible knowledge
            rows = self._accessible_knowledge_rows(conn, actor_id)
            by_id = {r["id"]: r for r in rows}
            conflicts = []
            rels = conn.execute(
                "SELECT * FROM knowledge_relationships WHERE relation_type = 'contradicts'").fetchall()
            for r in rels:
                if r["source_knowledge_id"] in by_id and r["target_knowledge_id"] in by_id:
                    conflicts.append({
                        "source": r["source_knowledge_id"],
                        "target": r["target_knowledge_id"],
                        "reason": r["reason"],
                    })
                if len(conflicts) >= limit:
                    break
            # collaboration opportunities: projects sharing knowledge via reuse references
            reuse_rows = conn.execute("SELECT * FROM knowledge_reuse_references").fetchall()
            project_pairs = set()
            for r in reuse_rows:
                asset = conn.execute("SELECT * FROM knowledge_assets WHERE id = ?",
                                     (r["source_knowledge_id"],)).fetchone()
                if asset is None or not self._can_view_knowledge(conn, asset, actor_id):
                    continue
                source_project = self._project_row(conn, asset["source_project_id"])
                receiving_project = self._project_row(conn, r["receiving_project_id"])
                if source_project is None or receiving_project is None:
                    continue
                if not (self._can_view_project(conn, source_project, actor_id) and
                        self._can_view_project(conn, receiving_project, actor_id)):
                    continue
                if source_project["id"] != receiving_project["id"]:
                    project_pairs.add((source_project["id"], receiving_project["id"]))
            collaboration = [{"source_project_id": a, "receiving_project_id": b}
                             for a, b in list(project_pairs)[:limit]]
            return {
                "relevant_knowledge": relevant.get("knowledge", []),
                "conflicting_findings": conflicts,
                "collaboration_opportunities": collaboration,
                "count": len(relevant.get("knowledge", [])),
            }
