"""Cross-project knowledge reuse and evidence relationships."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from .security import clean_text
from .base import ROLE_RANK

ENTITY_TYPES = ("project", "investigation", "knowledge", "artifact")
RELATION_TYPES = ("related", "supports", "contradicts", "derived_from",
                  "reuses", "depends_on", "extends", "references")
ACYCLIC_TYPES = ("depends_on", "derived_from", "extends")


class CrossProjectKnowledgeMixin:

    def _entity_project_id(self, conn: Any, entity_type: str,
                           entity_id: str) -> Optional[str]:
        if entity_type == "project":
            row = self._project_row(conn, entity_id)
            return row["id"] if row else None
        if entity_type == "investigation":
            row = conn.execute("SELECT * FROM investigations WHERE id = ?",
                               (entity_id,)).fetchone()
            return row["project_id"] if row else None
        if entity_type == "knowledge":
            row = conn.execute("SELECT * FROM knowledge_assets WHERE id = ?",
                               (entity_id,)).fetchone()
            return row["source_project_id"] if row else None
        if entity_type == "artifact":
            row = conn.execute("SELECT * FROM artifacts WHERE id = ? AND deleted_at IS NULL",
                               (entity_id,)).fetchone()
            return row["project_id"] if row else None
        return None

    def _can_view_entity(self, conn: Any, entity_type: str,
                         entity_id: str, actor_id: Optional[str]) -> bool:
        if entity_type == "project":
            row = self._project_row(conn, entity_id)
            return row is not None and self._can_view_project(conn, row, actor_id)
        if entity_type == "investigation":
            row = conn.execute("SELECT * FROM investigations WHERE id = ?",
                               (entity_id,)).fetchone()
            if row is None:
                return False
            project = self._project_row(conn, row["project_id"])
            return project is not None and self._can_view_project(conn, project, actor_id)
        if entity_type == "knowledge":
            row = conn.execute("SELECT * FROM knowledge_assets WHERE id = ?",
                               (entity_id,)).fetchone()
            return row is not None and self._can_view_knowledge(conn, row, actor_id)
        if entity_type == "artifact":
            row = conn.execute("SELECT * FROM artifacts WHERE id = ? AND deleted_at IS NULL",
                               (entity_id,)).fetchone()
            if row is None:
                return False
            project = self._project_row(conn, row["project_id"])
            return project is not None and self._can_view_project(conn, project, actor_id)
        return False

    def _require_view_entity(self, conn: Any, entity_type: str,
                             entity_id: str, actor_id: Optional[str]) -> None:
        if entity_type not in ENTITY_TYPES:
            raise ValidationError("invalid entity type")
        if not self._can_view_entity(conn, entity_type, entity_id, actor_id):
            raise NotFoundError("entity not found")

    def reference_knowledge(self, actor_id: Optional[str],
                            source_knowledge_id: str,
                            receiving_project_reference: str,
                            receiving_investigation_reference: Optional[str] = None,
                            note: str = "") -> Dict[str, Any]:
        note = clean_text(note, "note", max_length=2000, allow_empty=True)
        with self.db.transaction() as conn:
            asset = conn.execute(
                "SELECT * FROM knowledge_assets WHERE id = ?", (source_knowledge_id,)).fetchone()
            if asset is None or not self._can_view_knowledge(conn, asset, actor_id):
                raise NotFoundError("knowledge asset not found")
            project = self._require_project_role(conn, receiving_project_reference,
                                                actor_id, "contributor")
            investigation_id = None
            if receiving_investigation_reference is not None:
                inv = conn.execute(
                    "SELECT * FROM investigations WHERE id = ? OR id = ?",
                    (receiving_investigation_reference, receiving_investigation_reference),
                ).fetchone()
                if inv is None or inv["project_id"] != project["id"]:
                    raise ValidationError("investigation does not belong to this project")
                investigation_id = inv["id"]
            # duplicate handling
            existing = conn.execute(
                "SELECT * FROM knowledge_reuse_references "
                "WHERE source_knowledge_id = ? AND receiving_project_id = ? "
                "AND (receiving_investigation_id IS ? OR receiving_investigation_id = ?)",
                (source_knowledge_id, project["id"], investigation_id, investigation_id),
            ).fetchone()
            if existing is not None:
                return self._reuse_ref_dict(conn, existing)
            ref_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO knowledge_reuse_references(id, source_knowledge_id, "
                "receiving_project_id, receiving_investigation_id, note, created_by, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (ref_id, source_knowledge_id, project["id"], investigation_id,
                 note, actor_id, now),
            )
            self._activity(conn, actor_id, "knowledge.reused",
                           project_id=project["id"], target_type="knowledge_reuse_reference",
                           target_id=ref_id,
                           summary="referenced knowledge in receiving project")
            row = conn.execute(
                "SELECT * FROM knowledge_reuse_references WHERE id = ?", (ref_id,)).fetchone()
            return self._reuse_ref_dict(conn, row)

    def _reuse_ref_dict(self, conn: Any, row: Any) -> Dict[str, Any]:
        asset = conn.execute(
            "SELECT * FROM knowledge_assets WHERE id = ?", (row["source_knowledge_id"],)).fetchone()
        source_project = self._project_row(conn, asset["source_project_id"]) if asset else None
        receiving_project = self._project_row(conn, row["receiving_project_id"])
        return {
            "id": row["id"],
            "source_knowledge": {
                "id": asset["id"],
                "title": asset["title"],
                "asset_type": asset["asset_type"],
                "validation_status": asset["validation_status"],
                "source_version": asset["source_version"],
                "source_project": ({"id": source_project["id"], "slug": source_project["slug"],
                                    "name": source_project["name"]}
                                   if source_project else None),
                "author_id": asset["author_id"],
            } if asset else None,
            "receiving_project": ({"id": receiving_project["id"],
                                   "slug": receiving_project["slug"],
                                   "name": receiving_project["name"]}
                                  if receiving_project else None),
            "receiving_investigation_id": row["receiving_investigation_id"],
            "note": row["note"],
            "created_by": row["created_by"],
            "created_at": row["created_at"],
        }

    def list_knowledge_references(self, actor_id: Optional[str],
                                  project_reference: Optional[str] = None,
                                  knowledge_id: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            clauses = []
            params: List[Any] = []
            if project_reference is not None:
                project = self._require_project_view(conn, project_reference, actor_id)
                clauses.append("receiving_project_id = ?")
                params.append(project["id"])
            if knowledge_id is not None:
                asset = conn.execute(
                    "SELECT * FROM knowledge_assets WHERE id = ?", (knowledge_id,)).fetchone()
                if asset is None or not self._can_view_knowledge(conn, asset, actor_id):
                    raise NotFoundError("knowledge asset not found")
                clauses.append("source_knowledge_id = ?")
                params.append(knowledge_id)
            where = " AND ".join(clauses) if clauses else "1=1"
            rows = conn.execute(
                "SELECT * FROM knowledge_reuse_references WHERE " + where +
                " ORDER BY created_at DESC", params,
            ).fetchall()
            items = []
            for row in rows:
                asset = conn.execute(
                    "SELECT * FROM knowledge_assets WHERE id = ?",
                    (row["source_knowledge_id"],)).fetchone()
                if asset is None or not self._can_view_knowledge(conn, asset, actor_id):
                    continue
                receiving_project = self._project_row(conn, row["receiving_project_id"])
                if receiving_project is None or not self._can_view_project(conn, receiving_project, actor_id):
                    continue
                items.append(self._reuse_ref_dict(conn, row))
            return {"references": items, "total": len(items)}

    def remove_knowledge_reference(self, actor_id: Optional[str],
                                   reference_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM knowledge_reuse_references WHERE id = ?", (reference_id,)).fetchone()
            if row is None:
                raise NotFoundError("knowledge reference not found")
            project = self._project_row(conn, row["receiving_project_id"])
            if project is None:
                raise NotFoundError("knowledge reference not found")
            # allow creator or project admin
            role = self._project_role(conn, project, actor_id)
            if not (row["created_by"] == actor_id or (role is not None and
                    __import__("chaosmind.collab.base", fromlist=["ROLE_RANK"]).ROLE_RANK.get(role, 0) >=
                    __import__("chaosmind.collab.base", fromlist=["ROLE_RANK"]).ROLE_RANK["admin"])):
                raise ForbiddenError("insufficient permission")
            conn.execute("DELETE FROM knowledge_reuse_references WHERE id = ?", (reference_id,))
            return {"deleted": True, "id": reference_id}

    def get_knowledge_provenance(self, actor_id: Optional[str],
                                 asset_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            asset = conn.execute(
                "SELECT * FROM knowledge_assets WHERE id = ?", (asset_id,)).fetchone()
            if asset is None or not self._can_view_knowledge(conn, asset, actor_id):
                raise NotFoundError("knowledge asset not found")
            # versions
            try:
                versions = self.list_knowledge_versions(actor_id, asset_id)
            except Exception:
                versions = {"versions": []}
            # relationships
            try:
                rels = self.list_knowledge_relationships(actor_id, asset_id)
            except Exception:
                rels = {"relationships": []}
            # reuse references
            refs = self.list_knowledge_references(actor_id, knowledge_id=asset_id)
            source_project = self._project_row(conn, asset["source_project_id"])
            return {
                "asset": self._knowledge_dict(conn, asset),
                "source_project": ({"id": source_project["id"], "slug": source_project["slug"],
                                    "name": source_project["name"]}
                                   if source_project else None),
                "source_version": asset["source_version"],
                "validation_status": asset["validation_status"],
                "versions": versions.get("versions", []),
                "relationships": rels.get("relationships", []),
                "reuse_references": refs.get("references", []),
            }

    def create_entity_relationship(self, actor_id: Optional[str],
                                   source_type: str, source_id: str,
                                   target_type: str, target_id: str,
                                   relation_type: str,
                                   origin_project_reference: Optional[str] = None,
                                   context: str = "",
                                   validation_state: Optional[str] = None) -> Dict[str, Any]:
        if source_type not in ENTITY_TYPES or target_type not in ENTITY_TYPES:
            raise ValidationError("invalid entity type")
        if relation_type not in RELATION_TYPES:
            raise ValidationError("invalid relation type")
        if source_type == target_type and source_id == target_id:
            raise ValidationError("an entity cannot relate to itself")
        context = clean_text(context, "context", max_length=2000, allow_empty=True)
        with self.db.transaction() as conn:
            self._require_view_entity(conn, source_type, source_id, actor_id)
            self._require_view_entity(conn, target_type, target_id, actor_id)
            # permission: contributor on origin or endpoint project
            project_ids = set()
            for et, eid in ((source_type, source_id), (target_type, target_id)):
                pid = self._entity_project_id(conn, et, eid)
                if pid:
                    project_ids.add(pid)
            origin_project_id = None
            if origin_project_reference is not None:
                origin = self._require_project_role(conn, origin_project_reference,
                                                   actor_id, "contributor")
                origin_project_id = origin["id"]
                project_ids.add(origin["id"])
            else:
                # require contributor on at least one endpoint project
                allowed = False
                for pid in project_ids:
                    project = self._project_row(conn, pid)
                    role = self._project_role(conn, project, actor_id)
                    if role is not None and ROLE_RANK.get(role, 0) >= ROLE_RANK["contributor"]:
                        allowed = True
                        break
                if not allowed:
                    raise ForbiddenError("insufficient permission")
            # cycle prevention
            if relation_type in ACYCLIC_TYPES:
                if self._entity_creates_cycle(conn, source_type, source_id,
                                             target_type, target_id, relation_type):
                    raise ConflictError("relationship would create a cycle")
            rid = self.new_id()
            now = self.now_iso()
            try:
                conn.execute(
                    "INSERT INTO entity_relationships(id, source_type, source_id, "
                    "target_type, target_id, relation_type, origin_project_id, context, "
                    "provenance, validation_state, created_by, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (rid, source_type, source_id, target_type, target_id, relation_type,
                     origin_project_id, context, "user", validation_state, actor_id, now),
                )
            except Exception as exc:
                raise ConflictError("relationship already exists") from exc
            self._activity(conn, actor_id, "entity.relationship_created",
                           target_type="entity_relationship", target_id=rid,
                           summary="created %s relationship" % relation_type)
            row = conn.execute(
                "SELECT * FROM entity_relationships WHERE id = ?", (rid,)).fetchone()
            return self._entity_rel_dict(row)

    def _entity_creates_cycle(self, conn: Any, source_type: str, source_id: str,
                              target_type: str, target_id: str,
                              relation_type: str) -> bool:
        if source_type != target_type:
            return False
        seen = set()
        stack = [(target_type, target_id)]
        while stack:
            ct, ci = stack.pop()
            if (ct, ci) == (source_type, source_id):
                return True
            if (ct, ci) in seen:
                continue
            seen.add((ct, ci))
            rows = conn.execute(
                "SELECT target_type, target_id FROM entity_relationships "
                "WHERE source_type = ? AND source_id = ? AND relation_type = ?",
                (ct, ci, relation_type),
            ).fetchall()
            for r in rows:
                stack.append((r["target_type"], r["target_id"]))
        return False

    def _entity_rel_dict(self, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "source": {"type": row["source_type"], "id": row["source_id"]},
            "target": {"type": row["target_type"], "id": row["target_id"]},
            "relation_type": row["relation_type"],
            "origin_project_id": row["origin_project_id"],
            "context": row["context"],
            "provenance": row["provenance"],
            "validation_state": row["validation_state"],
            "created_by": row["created_by"],
            "created_at": row["created_at"],
        }

    def list_entity_relationships(self, actor_id: Optional[str],
                                  entity_type: str, entity_id: str) -> Dict[str, Any]:
        if entity_type not in ENTITY_TYPES:
            raise ValidationError("invalid entity type")
        with self.db.transaction() as conn:
            self._require_view_entity(conn, entity_type, entity_id, actor_id)
            rows = conn.execute(
                "SELECT * FROM entity_relationships "
                "WHERE (source_type = ? AND source_id = ?) "
                "OR (target_type = ? AND target_id = ?)",
                (entity_type, entity_id, entity_type, entity_id),
            ).fetchall()
            items = []
            for r in rows:
                if not (self._can_view_entity(conn, r["source_type"], r["source_id"], actor_id) and
                        self._can_view_entity(conn, r["target_type"], r["target_id"], actor_id)):
                    continue
                items.append(self._entity_rel_dict(r))
            return {"entity": {"type": entity_type, "id": entity_id},
                    "relationships": items, "total": len(items)}

    def remove_entity_relationship(self, actor_id: Optional[str],
                                   relationship_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM entity_relationships WHERE id = ?", (relationship_id,)).fetchone()
            if row is None:
                raise NotFoundError("relationship not found")
            # permission: creator or contributor on origin/endpoints
            allowed = row["created_by"] == actor_id
            if not allowed:
                for et, eid in ((row["source_type"], row["source_id"]),
                                (row["target_type"], row["target_id"])):
                    pid = self._entity_project_id(conn, et, eid)
                    if pid:
                        project = self._project_row(conn, pid)
                        role = self._project_role(conn, project, actor_id)
                        if role is not None and ROLE_RANK.get(role, 0) >= ROLE_RANK["contributor"]:
                            allowed = True
                            break
            if not allowed:
                raise ForbiddenError("insufficient permission")
            conn.execute("DELETE FROM entity_relationships WHERE id = ?", (relationship_id,))
            return {"deleted": True, "id": relationship_id}

    def get_relationship_graph(self, actor_id: Optional[str],
                               entity_type: str, entity_id: str,
                               depth: int = 1, limit: int = 50) -> Dict[str, Any]:
        if entity_type not in ENTITY_TYPES:
            raise ValidationError("invalid entity type")
        depth = max(1, min(int(depth), 2))
        limit = max(1, min(int(limit), 100))
        with self.db.transaction() as conn:
            self._require_view_entity(conn, entity_type, entity_id, actor_id)
            nodes = {}
            edges = []
            seen_edges = set()
            frontier = [(entity_type, entity_id)]
            current_level = [(entity_type, entity_id)]
            nodes[(entity_type, entity_id)] = {"type": entity_type, "id": entity_id}
            for _ in range(depth):
                next_level = []
                for et, eid in current_level:
                    rows = conn.execute(
                        "SELECT * FROM entity_relationships "
                        "WHERE (source_type = ? AND source_id = ?) "
                        "OR (target_type = ? AND target_id = ?)",
                        (et, eid, et, eid),
                    ).fetchall()
                    for r in rows:
                        if not (self._can_view_entity(conn, r["source_type"], r["source_id"], actor_id) and
                                self._can_view_entity(conn, r["target_type"], r["target_id"], actor_id)):
                            continue
                        if len(edges) >= limit:
                            break
                        key = (r["id"])
                        if key in seen_edges:
                            continue
                        seen_edges.add(key)
                        edges.append(self._entity_rel_dict(r))
                        for nt, nid in ((r["source_type"], r["source_id"]),
                                        (r["target_type"], r["target_id"])):
                            if (nt, nid) not in nodes:
                                nodes[(nt, nid)] = {"type": nt, "id": nid}
                                next_level.append((nt, nid))
                    if len(edges) >= limit:
                        break
                current_level = next_level
                if not current_level or len(edges) >= limit:
                    break
            return {
                "root": {"type": entity_type, "id": entity_id},
                "nodes": list(nodes.values()),
                "edges": edges,
                "depth": depth,
            }

    def discover_knowledge(self, actor_id: Optional[str] = None,
                            q: Optional[str] = None,
                            asset_type: Optional[str] = None,
                            validation_status: Optional[str] = None,
                            source_project: Optional[str] = None,
                            domain: Optional[str] = None,
                            limit: int = 20, offset: int = 0) -> Dict[str, Any]:
        # Reuse existing knowledge list for permission-aware discovery.
        result = self.list_knowledge(actor_id, q=q, asset_type=asset_type,
                                     validation_status=validation_status,
                                     source_project=source_project, limit=limit,
                                     offset=offset)
        if domain:
            filtered = []
            for a in result["assets"]:
                meta = a.get("metadata") or {}
                if str(meta.get("domain", "")).lower() == str(domain).lower():
                    filtered.append(a)
                elif domain.lower() in (a.get("description") or "").lower():
                    filtered.append(a)
            result["assets"] = filtered
            result["total"] = len(filtered)
        return result
