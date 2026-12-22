"""Reusable investigation templates and instantiation."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from .security import clean_text, slugify, validate_slug

TEMPLATE_STATUSES = ("draft", "published", "deprecated", "archived")
TEMPLATE_VISIBILITIES = ("private", "organization", "public")


class TemplateMixin:

    def _template_row(self, conn: Any, reference: str) -> Optional[Any]:
        return conn.execute(
            "SELECT * FROM investigation_templates WHERE id = ? OR slug = ? COLLATE NOCASE",
            (reference, reference),
        ).fetchone()

    def _template_version_row(self, conn: Any, template_id: str,
                              version: Optional[int] = None) -> Optional[Any]:
        if version is None:
            return conn.execute(
                "SELECT * FROM investigation_template_versions WHERE template_id = ? "
                "ORDER BY version DESC LIMIT 1",
                (template_id,),
            ).fetchone()
        return conn.execute(
            "SELECT * FROM investigation_template_versions WHERE template_id = ? AND version = ?",
            (template_id, version),
        ).fetchone()

    def _can_edit_template(self, conn: Any, template: Any,
                           actor_id: Optional[str]) -> bool:
        if not actor_id:
            return False
        if template["owner_id"] == actor_id:
            return True
        org_role = self._org_role(conn, template["org_id"], actor_id)
        return org_role in ("owner", "admin")

    def _can_view_template(self, conn: Any, template: Any,
                           actor_id: Optional[str]) -> bool:
        if template["status"] == "archived":
            if not self._can_edit_template(conn, template, actor_id):
                return False
        if self._can_edit_template(conn, template, actor_id):
            return True
        if template["status"] != "published":
            return False
        if template["visibility"] == "public":
            return True
        if template["visibility"] == "organization":
            role = self._org_role(conn, template["org_id"], actor_id)
            return role is not None
        return False

    def _template_version_dict(self, conn: Any, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "template_id": row["template_id"],
            "version": row["version"],
            "problem_definition": row["problem_definition"],
            "objectives": self._json_load(row["objectives_json"], []),
            "hypotheses": self._json_load(row["hypotheses_json"], []),
            "evidence_requirements": self._json_load(row["evidence_requirements_json"], []),
            "experiments": self._json_load(row["experiments_json"], []),
            "validation_criteria": self._json_load(row["validation_criteria_json"], []),
            "reporting_structure": self._json_load(row["reporting_structure_json"], {}),
            "tasks": self._json_load(row["tasks_json"], []),
            "milestones": self._json_load(row["milestones_json"], []),
            "config": self._json_load(row["config_json"], {}),
            "created_by": self._user_brief(conn, row["created_by"]),
            "created_at": row["created_at"],
            "published_at": row["published_at"],
            "is_published": bool(row["is_published"]),
        }

    def _template_summary(self, conn: Any, template: Any) -> Dict[str, Any]:
        return {
            "id": template["id"],
            "slug": template["slug"],
            "name": template["name"],
            "description": template["description"],
            "domain": template["domain"],
            "owner": self._user_brief(conn, template["owner_id"]),
            "org_id": template["org_id"],
            "visibility": template["visibility"],
            "status": template["status"],
            "current_version": template["current_version"],
            "created_at": template["created_at"],
            "updated_at": template["updated_at"],
        }

    def _template_detail(self, conn: Any, template: Any,
                         version: Optional[Any] = None) -> Dict[str, Any]:
        data = self._template_summary(conn, template)
        if version is None:
            version = self._template_version_row(conn, template["id"],
                                                template["current_version"])
        if version is not None:
            data["version"] = self._template_version_dict(conn, version)
        else:
            data["version"] = None
        data["permissions"] = {
            "can_view": self._can_view_template(conn, template, None) if False else True,
            "can_edit": False,
        }
        return data

    def create_investigation_template(self, actor_id: Optional[str],
                                      name: str,
                                      description: str = "",
                                      domain: Optional[str] = None,
                                      org_id: Optional[str] = None,
                                      visibility: str = "private",
                                      problem_definition: str = "",
                                      objectives: Any = None,
                                      hypotheses: Any = None,
                                      evidence_requirements: Any = None,
                                      experiments: Any = None,
                                      validation_criteria: Any = None,
                                      reporting_structure: Any = None,
                                      tasks: Any = None,
                                      milestones: Any = None,
                                      config: Any = None,
                                      slug: Optional[str] = None) -> Dict[str, Any]:
        name = clean_text(name, "name", max_length=120)
        if len(name) < 2:
            raise ValidationError("template name is too short")
        description = clean_text(description, "description", max_length=4000,
                                 allow_empty=True)
        problem_definition = clean_text(problem_definition, "problem_definition",
                                       max_length=8000, allow_empty=True)
        if visibility not in TEMPLATE_VISIBILITIES:
            raise ValidationError("invalid template visibility")
        if domain is not None:
            from chaosmind.unified.registry import list_domains
            domains = {row["name"] for row in list_domains()}
            if domain not in domains:
                raise ValidationError("unknown domain")
        objectives = self._list_field(objectives, "objectives")
        hypotheses = self._list_field(hypotheses, "hypotheses")
        evidence_requirements = self._list_field(evidence_requirements, "evidence_requirements")
        experiments = self._list_field(experiments, "experiments")
        validation_criteria = self._list_field(validation_criteria, "validation_criteria")
        tasks = self._list_field(tasks, "tasks")
        milestones = self._list_field(milestones, "milestones")
        if reporting_structure is None:
            reporting_structure = {}
        if not isinstance(reporting_structure, dict):
            raise ValidationError("reporting_structure must be an object")
        if config is None:
            config = {}
        if not isinstance(config, dict):
            raise ValidationError("config must be an object")
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            org = None
            if org_id is not None:
                org = self._require_org_role(conn, org_id, actor["id"], "contributor")
                org_id = org["id"]
            if slug is not None:
                slug = validate_slug(slug)
                if conn.execute(
                        "SELECT 1 FROM investigation_templates WHERE slug = ? COLLATE NOCASE",
                        (slug,)).fetchone() is not None:
                    raise ConflictError("template slug is already in use")
            else:
                slug = self._unique_slug(conn, "investigation_templates",
                                         slugify(name, "template"))
            template_id = self.new_id()
            version_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO investigation_templates(id, slug, name, description, domain, "
                "owner_id, org_id, visibility, status, current_version, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'draft', 1, ?, ?)",
                (template_id, slug, name, description, domain, actor["id"], org_id,
                 visibility, now, now),
            )
            conn.execute(
                "INSERT INTO investigation_template_versions(id, template_id, version, "
                "problem_definition, objectives_json, hypotheses_json, "
                "evidence_requirements_json, experiments_json, validation_criteria_json, "
                "reporting_structure_json, tasks_json, milestones_json, config_json, "
                "created_by, created_at, is_published) VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
                (version_id, template_id, problem_definition,
                 json.dumps(objectives), json.dumps(hypotheses),
                 json.dumps(evidence_requirements), json.dumps(experiments),
                 json.dumps(validation_criteria), json.dumps(reporting_structure),
                 json.dumps(tasks), json.dumps(milestones), json.dumps(config),
                 actor["id"], now),
            )
            self._activity(conn, actor["id"], "template.created",
                           target_type="template", target_id=template_id,
                           summary="created investigation template " + name)
            template = self._template_row(conn, template_id)
            version = self._template_version_row(conn, template_id, 1)
            return self._template_detail_with_permissions(conn, template, version,
                                                          actor["id"])

    def _list_field(self, value: Any, field_name: str) -> List[Any]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValidationError(field_name + " must be a list")
        return value

    def _template_detail_with_permissions(self, conn: Any, template: Any,
                                         version: Optional[Any],
                                         actor_id: Optional[str]) -> Dict[str, Any]:
        data = self._template_summary(conn, template)
        if version is None:
            version = self._template_version_row(conn, template["id"],
                                                template["current_version"])
        data["version"] = self._template_version_dict(conn, version) if version else None
        data["permissions"] = {
            "can_view": self._can_view_template(conn, template, actor_id),
            "can_edit": self._can_edit_template(conn, template, actor_id),
            "can_publish": self._can_edit_template(conn, template, actor_id),
        }
        return data

    def get_investigation_template(self, actor_id: Optional[str],
                                   template_reference: str,
                                   version: Optional[int] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            template = self._template_row(conn, template_reference)
            if template is None:
                raise NotFoundError("template not found")
            if not self._can_view_template(conn, template, actor_id):
                raise NotFoundError("template not found")
            vrow = self._template_version_row(conn, template["id"], version)
            if vrow is None:
                raise NotFoundError("template version not found")
            if not vrow["is_published"] and not self._can_edit_template(conn, template, actor_id):
                raise NotFoundError("template version not found")
            return self._template_detail_with_permissions(conn, template, vrow, actor_id)

    def list_investigation_templates(self, actor_id: Optional[str],
                                     scope: str = "accessible",
                                     q: Optional[str] = None,
                                     domain: Optional[str] = None,
                                     status: Optional[str] = None,
                                     org_id: Optional[str] = None,
                                     limit: int = 20,
                                     offset: int = 0) -> Dict[str, Any]:
        if scope not in ("accessible", "mine", "public"):
            raise ValidationError("invalid scope")
        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))
        if status is not None and status not in TEMPLATE_STATUSES:
            raise ValidationError("invalid status filter")
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id) if scope != "public" else None
            rows = conn.execute(
                "SELECT * FROM investigation_templates ORDER BY updated_at DESC"
            ).fetchall()
            items = []
            for t in rows:
                if scope == "public":
                    if not (t["visibility"] == "public" and t["status"] == "published"):
                        continue
                elif scope == "mine":
                    if not (t["owner_id"] == (actor["id"] if actor else None) or
                            self._can_edit_template(conn, t, actor["id"] if actor else None)):
                        continue
                else:
                    if not self._can_view_template(conn, t, actor["id"] if actor else None):
                        continue
                    # Hide drafts from non-editors in accessible scope.
                    if t["status"] == "draft" and not self._can_edit_template(conn, t, actor["id"] if actor else None):
                        continue
                if org_id is not None:
                    if t["org_id"] != org_id:
                        continue
                if domain:
                    if t["domain"] != domain:
                        continue
                if status:
                    if t["status"] != status:
                        continue
                if q:
                    needle = q.strip().lower()
                    if needle not in ((t["name"] or "") + " " + (t["description"] or "")).lower():
                        continue
                item = self._template_summary(conn, t)
                item["permissions"] = {
                    "can_view": self._can_view_template(conn, t, actor["id"] if actor else None),
                    "can_edit": self._can_edit_template(conn, t, actor["id"] if actor else None),
                }
                items.append(item)
            total = len(items)
            return {"templates": items[offset:offset + limit], "total": total,
                    "limit": limit, "offset": offset}

    def update_investigation_template(self, actor_id: Optional[str],
                                      template_reference: str,
                                      name: Optional[str] = None,
                                      description: Optional[str] = None,
                                      visibility: Optional[str] = None,
                                      domain: Optional[str] = None,
                                      problem_definition: Optional[str] = None,
                                      objectives: Any = None,
                                      hypotheses: Any = None,
                                      evidence_requirements: Any = None,
                                      experiments: Any = None,
                                      validation_criteria: Any = None,
                                      reporting_structure: Any = None,
                                      tasks: Any = None,
                                      milestones: Any = None,
                                      config: Any = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            template = self._template_row(conn, template_reference)
            if template is None:
                raise NotFoundError("template not found")
            if not self._can_edit_template(conn, template, actor_id):
                raise NotFoundError("template not found")
            updates = []
            params: List[Any] = []
            if name is not None:
                name = clean_text(name, "name", max_length=120)
                if len(name) < 2:
                    raise ValidationError("template name is too short")
                updates.append("name = ?")
                params.append(name)
            if description is not None:
                updates.append("description = ?")
                params.append(clean_text(description, "description", max_length=4000, allow_empty=True))
            if visibility is not None:
                if visibility not in TEMPLATE_VISIBILITIES:
                    raise ValidationError("invalid template visibility")
                updates.append("visibility = ?")
                params.append(visibility)
            if domain is not None:
                if domain != "":
                    from chaosmind.unified.registry import list_domains
                    domains = {row["name"] for row in list_domains()}
                    if domain not in domains:
                        raise ValidationError("unknown domain")
                updates.append("domain = ?")
                params.append(domain or None)
            content_fields = {
                "problem_definition": problem_definition,
                "objectives": objectives,
                "hypotheses": hypotheses,
                "evidence_requirements": evidence_requirements,
                "experiments": experiments,
                "validation_criteria": validation_criteria,
                "reporting_structure": reporting_structure,
                "tasks": tasks,
                "milestones": milestones,
                "config": config,
            }
            has_content = any(v is not None for v in content_fields.values())
            if updates:
                updates.append("updated_at = ?")
                params.append(self.now_iso())
                params.append(template["id"])
                conn.execute("UPDATE investigation_templates SET " + ", ".join(updates) + " WHERE id = ?",
                             params)
            if has_content:
                current = self._template_version_row(conn, template["id"], template["current_version"])
                current_data = self._template_version_dict(conn, current) if current else {}
                new_version = template["current_version"] + 1
                problem = problem_definition if problem_definition is not None else current_data.get("problem_definition", "")
                objectives_val = objectives if objectives is not None else current_data.get("objectives", [])
                hypotheses_val = hypotheses if hypotheses is not None else current_data.get("hypotheses", [])
                evidence_val = evidence_requirements if evidence_requirements is not None else current_data.get("evidence_requirements", [])
                experiments_val = experiments if experiments is not None else current_data.get("experiments", [])
                validation_val = validation_criteria if validation_criteria is not None else current_data.get("validation_criteria", [])
                reporting_val = reporting_structure if reporting_structure is not None else current_data.get("reporting_structure", {})
                tasks_val = tasks if tasks is not None else current_data.get("tasks", [])
                milestones_val = milestones if milestones is not None else current_data.get("milestones", [])
                config_val = config if config is not None else current_data.get("config", {})
                if not isinstance(objectives_val, list):
                    raise ValidationError("objectives must be a list")
                if not isinstance(hypotheses_val, list):
                    raise ValidationError("hypotheses must be a list")
                if not isinstance(evidence_val, list):
                    raise ValidationError("evidence_requirements must be a list")
                if not isinstance(experiments_val, list):
                    raise ValidationError("experiments must be a list")
                if not isinstance(validation_val, list):
                    raise ValidationError("validation_criteria must be a list")
                if not isinstance(reporting_val, dict):
                    raise ValidationError("reporting_structure must be an object")
                if not isinstance(tasks_val, list):
                    raise ValidationError("tasks must be a list")
                if not isinstance(milestones_val, list):
                    raise ValidationError("milestones must be a list")
                if not isinstance(config_val, dict):
                    raise ValidationError("config must be an object")
                version_id = self.new_id()
                now = self.now_iso()
                conn.execute(
                    "INSERT INTO investigation_template_versions(id, template_id, version, "
                    "problem_definition, objectives_json, hypotheses_json, "
                    "evidence_requirements_json, experiments_json, validation_criteria_json, "
                    "reporting_structure_json, tasks_json, milestones_json, config_json, "
                    "created_by, created_at, is_published) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
                    (version_id, template["id"], new_version,
                     clean_text(problem, "problem_definition", max_length=8000, allow_empty=True),
                     json.dumps(objectives_val), json.dumps(hypotheses_val),
                     json.dumps(evidence_val), json.dumps(experiments_val),
                     json.dumps(validation_val), json.dumps(reporting_val),
                     json.dumps(tasks_val), json.dumps(milestones_val),
                     json.dumps(config_val), actor_id, now),
                )
                conn.execute(
                    "UPDATE investigation_templates SET current_version = ?, status = 'draft', "
                    "updated_at = ? WHERE id = ?",
                    (new_version, now, template["id"]),
                )
            self._activity(conn, actor_id, "template.updated",
                           target_type="template", target_id=template["id"],
                           summary="updated investigation template")
            updated = self._template_row(conn, template["id"])
            vrow = self._template_version_row(conn, template["id"], updated["current_version"])
            return self._template_detail_with_permissions(conn, updated, vrow, actor_id)

    def publish_investigation_template(self, actor_id: Optional[str],
                                       template_reference: str,
                                       version: Optional[int] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            template = self._template_row(conn, template_reference)
            if template is None:
                raise NotFoundError("template not found")
            if not self._can_edit_template(conn, template, actor_id):
                raise NotFoundError("template not found")
            if version is None:
                version = template["current_version"]
            vrow = self._template_version_row(conn, template["id"], version)
            if vrow is None:
                raise NotFoundError("template version not found")
            if not vrow["is_published"]:
                now = self.now_iso()
                conn.execute(
                    "UPDATE investigation_template_versions SET is_published = 1, published_at = ? "
                    "WHERE id = ?", (now, vrow["id"]),
                )
            conn.execute(
                "UPDATE investigation_templates SET status = 'published', current_version = ?, "
                "updated_at = ? WHERE id = ?",
                (version, self.now_iso(), template["id"]),
            )
            self._activity(conn, actor_id, "template.published",
                           target_type="template", target_id=template["id"],
                           summary="published investigation template version %d" % version)
            updated = self._template_row(conn, template["id"])
            vrow = self._template_version_row(conn, template["id"], version)
            return self._template_detail_with_permissions(conn, updated, vrow, actor_id)

    def archive_investigation_template(self, actor_id: Optional[str],
                                       template_reference: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            template = self._template_row(conn, template_reference)
            if template is None:
                raise NotFoundError("template not found")
            if not self._can_edit_template(conn, template, actor_id):
                raise NotFoundError("template not found")
            conn.execute(
                "UPDATE investigation_templates SET status = 'archived', updated_at = ? WHERE id = ?",
                (self.now_iso(), template["id"]),
            )
            self._activity(conn, actor_id, "template.archived",
                           target_type="template", target_id=template["id"],
                           summary="archived investigation template")
            updated = self._template_row(conn, template["id"])
            vrow = self._template_version_row(conn, template["id"], updated["current_version"])
            return self._template_detail_with_permissions(conn, updated, vrow, actor_id)

    def list_template_versions(self, actor_id: Optional[str],
                               template_reference: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            template = self._template_row(conn, template_reference)
            if template is None or not self._can_view_template(conn, template, actor_id):
                raise NotFoundError("template not found")
            can_edit = self._can_edit_template(conn, template, actor_id)
            if can_edit:
                rows = conn.execute(
                    "SELECT * FROM investigation_template_versions WHERE template_id = ? "
                    "ORDER BY version DESC", (template["id"],),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM investigation_template_versions WHERE template_id = ? "
                    "AND is_published = 1 ORDER BY version DESC", (template["id"],),
                ).fetchall()
            return {
                "template_id": template["id"],
                "versions": [self._template_version_dict(conn, r) for r in rows],
            }

    def instantiate_investigation_template(self, actor_id: Optional[str],
                                          template_reference: str,
                                          project_reference: str,
                                          version: Optional[int] = None,
                                          overrides: Any = None) -> Dict[str, Any]:
        if overrides is None:
            overrides = {}
        if not isinstance(overrides, dict):
            raise ValidationError("overrides must be an object")
        with self.db.transaction() as conn:
            template = self._template_row(conn, template_reference)
            if template is None or not self._can_view_template(conn, template, actor_id):
                raise NotFoundError("template not found")
            if version is None:
                version = template["current_version"]
            vrow = self._template_version_row(conn, template["id"], version)
            if vrow is None:
                raise NotFoundError("template version not found")
            if not vrow["is_published"] and not self._can_edit_template(conn, template, actor_id):
                raise NotFoundError("template version not found")
            project = self._require_project_role(conn, project_reference, actor_id, "contributor")
            project_id = project["id"]
            template_id = template["id"]
            template_version = vrow["version"]
            version_data = self._template_version_dict(conn, vrow)
        # Build config from template version + overrides.
        base_config = dict(version_data.get("config") or {})
        if version_data.get("domain") is None and template["domain"]:
            base_config.setdefault("domain", template["domain"])
        domain = overrides.get("domain", template["domain"])
        if not domain:
            raise ValidationError("template does not define a domain")
        seed = overrides.get("seed", base_config.get("seed", 0))
        n_candidates = overrides.get("n_candidates", base_config.get("n_candidates", 40))
        adaptive = overrides.get("adaptive", base_config.get("adaptive", False))
        tolerance = overrides.get("tolerance", base_config.get("tolerance", None))
        model = overrides.get("model", base_config.get("model", None))
        title = overrides.get("title", base_config.get("title") or ("Investigation from " + template["name"]))
        knowledge_ids = overrides.get("knowledge_asset_ids", base_config.get("knowledge_asset_ids", []))
        # Run through the existing investigation lifecycle, preserving provenance.
        return self.run_investigation(
            actor_id, project_id, domain, seed=seed, n_candidates=n_candidates,
            adaptive=bool(adaptive), tolerance=tolerance, model=model, title=title,
            knowledge_asset_ids=knowledge_ids, template_id=template_id,
            template_version=template_version,
        )
