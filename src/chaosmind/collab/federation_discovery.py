"""Federated discovery support for the federation transport."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .federation_transport import TransportError

MAX_DISCOVERY_PAGE_SIZE = 50
DEFAULT_DISCOVERY_LIMIT = 20
MAX_CURSOR_LENGTH = 128
MAX_QUERY_LENGTH = 500


def validate_discovery_payload(payload: Any) -> Tuple[str, Optional[str], int]:
    if not isinstance(payload, dict):
        raise TransportError("discover payload must be an object", 400)
    query = payload.get("query")
    if not isinstance(query, str) or len(query) > MAX_QUERY_LENGTH:
        raise TransportError("query must be a string of at most 500 characters", 400)
    cursor = payload.get("cursor")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > MAX_CURSOR_LENGTH):
        raise TransportError("cursor must be a string of at most 128 characters", 400)
    limit = payload.get("limit", DEFAULT_DISCOVERY_LIMIT)
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1 or limit > MAX_DISCOVERY_PAGE_SIZE:
        raise TransportError(f"limit must be an integer from 1 to {MAX_DISCOVERY_PAGE_SIZE}", 400)
    return query, cursor, limit


def _matches_query(item: Dict[str, Any], query: str) -> bool:
    if not query:
        return True
    haystack = " ".join([str(item.get("title", "")), str(item.get("summary", "")), " ".join(str(t) for t in item.get("tags", []))])
    return query.lower() in haystack.lower()


def _summary_card(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": item["id"],
        "title": item["title"],
        "summary": item["summary"],
        "tags": item["tags"],
        "origin_installation": item["origin_installation"],
        "version": item["version"],
    }


def populate_discovery_items(service: Any) -> List[Dict[str, Any]]:
    """Build discovery items from real data only.

    Projects must be public and active. Knowledge must be public only
    (list_knowledge with actor_id=None). Private projects, unpublished
    knowledge and internal users are never included.
    """
    identity = service.get_federation_identity(None)
    origin_installation = identity["installation_id"]
    items: List[Dict[str, Any]] = []
    projects_result = service.discover_projects(limit=100)
    for project in projects_result["projects"]:
        items.append({
            "id": project["id"],
            "title": project["name"],
            "summary": project["description"],
            "tags": list(project.get("tags") or []),
            "version": None,
            "origin_installation": origin_installation,
            "discoverable": True,
        })
    knowledge_result = service.list_knowledge(actor_id=None, limit=100)
    for asset in knowledge_result["assets"]:
        metadata = asset.get("metadata") or {}
        tags = metadata.get("tags") if isinstance(metadata, dict) else None
        if not isinstance(tags, list):
            tags = []
        items.append({
            "id": asset["id"],
            "title": asset["title"],
            "summary": asset["description"],
            "tags": list(tags),
            "version": asset.get("version"),
            "origin_installation": origin_installation,
            "discoverable": True,
        })
    return items


def discover_items(service: Any, payload: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    query, cursor, limit = validate_discovery_payload(payload)
    if not getattr(service, "discovery_enabled", True):
        return [], None
    if not hasattr(service, "_discovery_items"):
        service._discovery_items = populate_discovery_items(service)
    items = [item for item in service._discovery_items if item.get("discoverable") is True]
    items = [item for item in items if _matches_query(item, query)]
    items.sort(key=lambda item: item["id"])
    if cursor is not None:
        for index, item in enumerate(items):
            if item["id"] == cursor:
                items = items[index + 1:]
                break
    page = items[:limit]
    has_more = len(items) > len(page)
    next_cursor = page[-1]["id"] if has_more and page else None
    return [_summary_card(item) for item in page], next_cursor
