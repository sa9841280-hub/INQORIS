"""Permission-aware server-side workspace search for Ctrl+K and Search view.

Authorisation contract:
- Every private row (project, execution, investigation, report, evidence) is
  queried ONLY inside the set of project IDs returned by
  ``service.list_projects(actor_id, scope="accessible")``.
- Restricted rows, names, paths, snippets, and metadata from other
  organisations or private projects never leave the server.
"""

from __future__ import annotations

from typing import Any, Dict, List

from . import operation_catalogue
from .execution_lifecycle import list_executions
from .operations import names as operation_names

MAX_QUERY_LEN = 120
DEFAULT_LIMIT = 30
MAX_LIMIT = 60


def _clamp_limit(raw: Any) -> int:
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_LIMIT
    return max(1, min(MAX_LIMIT, n))


def _match(query: str, *parts: Any) -> bool:
    if not query:
        return True
    hay = " ".join(str(p or "") for p in parts).lower()
    return query in hay


def permission_aware_search(
    service: Any,
    actor_id: str,
    raw_query: str = "",
    limit: int = DEFAULT_LIMIT,
) -> Dict[str, Any]:
    """Search across accessible workspace entities strictly scoped to ``actor_id``."""
    query = str(raw_query or "").strip()[:MAX_QUERY_LEN].lower()
    cap = _clamp_limit(limit)

    groups: Dict[str, List[Dict[str, Any]]] = {
        "projects": [],
        "operations": [],
        "workflows": [],
        "reports": [],
        "investigations": [],
        "evidence": [],
        "recent_work": [],
    }

    # 1. Projects strictly authorised by service.list_projects(actor_id, "accessible")
    proj_payload = service.list_projects(actor_id, scope="accessible", limit=100) or {}
    if isinstance(proj_payload, dict):
        accessible_projects = proj_payload.get("projects") or []
    else:
        accessible_projects = list(proj_payload)
    proj_by_id: Dict[str, Dict[str, Any]] = {}
    for proj in accessible_projects:
        pid = proj.get("id")
        if pid:
            proj_by_id[pid] = proj
        if _match(query, proj.get("name"), proj.get("description"), proj.get("category"), proj.get("slug")):
            if len(groups["projects"]) < cap:
                groups["projects"].append({
                    "id": pid,
                    "slug": proj.get("slug"),
                    "name": proj.get("name"),
                    "description": (proj.get("description") or "")[:140],
                    "visibility": proj.get("visibility") or "private",
                    "type": "project",
                })

    # 2. Operations and Workflows from real registered catalogue
    cat = operation_catalogue.for_names(operation_names())
    op_labels = {entry["name"]: entry["label"] for entry in cat}
    for entry in cat:
        if not _match(query, entry.get("label"), entry.get("description"), entry.get("group"), entry.get("name")):
            continue
        bucket = "workflows" if entry.get("group") == "Workflows" else "operations"
        if len(groups[bucket]) < cap:
            groups[bucket].append({
                "name": entry.get("name"),
                "label": entry.get("label"),
                "description": entry.get("description"),
                "group": entry.get("group"),
                "type": "operation",
            })

    # 3. Executions / Recent work strictly inside accessible projects
    exec_rows: List[Dict[str, Any]] = []
    for pid, proj in list(proj_by_id.items())[:25]:
        try:
            res = list_executions(service.db, pid, limit=15) or {}
            rows = res.get("results") or []
        except Exception:  # noqa: BLE001
            rows = []
        for row in rows:
            if row.get("project_id") != pid:
                continue
            exec_rows.append((row, proj))
    exec_rows.sort(key=lambda pair: str(pair[0].get("created_at") or ""), reverse=True)
    for row, proj in exec_rows:
        op_name = str(row.get("operation") or "")
        op_label = op_labels.get(op_name, op_name.replace(".", " ").replace("_", " ").capitalize())
        if _match(query, op_label, op_name, proj.get("name"), row.get("status"), str(row.get("id") or "")[:8]):
            if len(groups["recent_work"]) < cap:
                groups["recent_work"].append({
                    "id": row.get("id"),
                    "operation": op_name,
                    "label": op_label,
                    "project_id": proj.get("id"),
                    "project_name": proj.get("name"),
                    "status": row.get("status"),
                    "created_at": row.get("created_at"),
                    "type": "result" if str(row.get("status") or "").lower() == "succeeded" else "execution",
                })

    # 4. Investigations, Reports, and Evidence strictly inside accessible projects
    for pid, proj in list(proj_by_id.items())[:25]:
        try:
            inv_data = service.list_autonomous_investigations(actor_id, project_reference=pid) or {}
            invs = inv_data.get("investigations") or inv_data.get("autonomous_investigations") or []
        except Exception:  # noqa: BLE001
            invs = []
        for inv in invs:
            title = str(inv.get("title") or "").strip() or (
                str(inv.get("domain") or "investigation").replace("_", " ").capitalize() + " investigation"
            )
            if _match(query, title, inv.get("domain"), proj.get("name"), inv.get("status")):
                if len(groups["investigations"]) < cap:
                    groups["investigations"].append({
                        "id": inv.get("id"),
                        "title": title,
                        "project_id": pid,
                        "project_name": proj.get("name"),
                        "status": inv.get("status"),
                        "type": "investigation",
                    })
                if len(groups["reports"]) < cap:
                    groups["reports"].append({
                        "id": inv.get("id"),
                        "title": f"Report: {title}",
                        "project_id": pid,
                        "project_name": proj.get("name"),
                        "type": "report",
                    })
            # Check manual evidence if present inside evidence_json / summary
            ev_summary = str(inv.get("summary") or "")
            if ev_summary and query and _match(query, ev_summary, title):
                if len(groups["evidence"]) < cap:
                    groups["evidence"].append({
                        "id": inv.get("id"),
                        "title": title,
                        "snippet": ev_summary[:140],
                        "project_id": pid,
                        "project_name": proj.get("name"),
                        "type": "evidence",
                    })

    total = sum(len(items) for items in groups.values())
    return {
        "query": raw_query.strip()[:MAX_QUERY_LEN],
        "groups": groups,
        "total": total,
    }
