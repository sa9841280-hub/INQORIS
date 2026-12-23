"""Typed response models for the INQORIS SDK.

Each model keeps the raw reply in ``raw`` so a caller can read fields that the
model does not name yet. Models never invent fields that the server did not
send.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class Project:
    id: str
    name: str
    slug: Optional[str] = None
    status: Optional[str] = None
    visibility: Optional[str] = None
    description: str = ""
    created_at: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Project":
        return cls(
            id=str(data.get("id") or ""),
            name=str(data.get("name") or ""),
            slug=data.get("slug"),
            status=data.get("status"),
            visibility=data.get("visibility"),
            description=data.get("description") or "",
            created_at=data.get("created_at"),
            raw=data,
        )


@dataclass
class Investigation:
    id: str
    project_id: str
    domain: Optional[str] = None
    status: Optional[str] = None
    validation_status: Optional[str] = None
    artifact_id: Optional[str] = None
    created_at: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Investigation":
        return cls(
            id=str(data.get("id") or ""),
            project_id=str(data.get("project_id") or ""),
            domain=data.get("domain"),
            status=data.get("status"),
            validation_status=data.get("validation_status"),
            artifact_id=data.get("artifact_id"),
            created_at=data.get("created_at"),
            raw=data,
        )


@dataclass
class EvidenceBundle:
    investigation_id: str
    evidence: Dict[str, Any] = field(default_factory=dict)
    final: Dict[str, Any] = field(default_factory=dict)
    provenance: Dict[str, Any] = field(default_factory=dict)
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EvidenceBundle":
        return cls(
            investigation_id=str(data.get("investigation_id") or ""),
            evidence=data.get("evidence") or {},
            final=data.get("final") or {},
            provenance=data.get("provenance") or {},
            raw=data,
        )


@dataclass
class Orchestration:
    id: str
    project_id: str
    objective: str = ""
    status: Optional[str] = None
    seed: int = 0
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Orchestration":
        return cls(
            id=str(data.get("id") or ""),
            project_id=str(data.get("project_id") or ""),
            objective=data.get("objective") or "",
            status=data.get("status"),
            seed=int(data.get("seed") or 0),
            raw=data,
        )


@dataclass
class Agent:
    id: str
    name: str
    role: Optional[str] = None
    version: Optional[str] = None
    adapter_id: Optional[str] = None
    provider: Optional[str] = None
    deterministic: bool = True
    status: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Agent":
        return cls(
            id=str(data.get("id") or ""),
            name=str(data.get("name") or ""),
            role=data.get("role"),
            version=data.get("version"),
            adapter_id=data.get("adapter_id"),
            provider=data.get("provider"),
            deterministic=bool(data.get("deterministic", True)),
            status=data.get("status"),
            raw=data,
        )


@dataclass
class Extension:
    id: str
    organization_id: str
    name: str
    version: str
    kind: Optional[str] = None
    status: Optional[str] = None
    capabilities: List[str] = field(default_factory=list)
    permissions: List[str] = field(default_factory=list)
    manifest_digest: Optional[str] = None
    execution: Dict[str, Any] = field(default_factory=dict)
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Extension":
        return cls(
            id=str(data.get("id") or ""),
            organization_id=str(data.get("organization_id") or ""),
            name=str(data.get("name") or ""),
            version=str(data.get("version") or ""),
            kind=data.get("kind"),
            status=data.get("status"),
            capabilities=list(data.get("capabilities") or []),
            permissions=list(data.get("permissions") or []),
            manifest_digest=data.get("manifest_digest"),
            execution=data.get("execution") or {},
            raw=data,
        )


@dataclass
class Page:
    """A bounded slice of a server-side collection.

    ``next_cursor`` is the value that the server reported. When it is None the
    collection has no more pages for this query.
    """

    items: List[Any]
    next_cursor: Optional[str] = None
    total: Optional[int] = None
