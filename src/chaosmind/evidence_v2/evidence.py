"""Evidence representation. Raw evidence is kept separate from derived scores."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple


class EvidenceState(Enum):
    KNOWN_CORRECT = "known_correct"
    KNOWN_INCORRECT = "known_incorrect"
    INCOMPLETE = "incomplete"
    UNKNOWN = "unknown"


@dataclass
class Provenance:
    origin: str
    collection_method: str
    reproducibility: str
    direct: bool
    known_limitations: List[str] = field(default_factory=list)


@dataclass
class EvidenceRecord:
    source_type: str          # "static" | "dynamic" | "sbfl"
    origin: str
    subject: str              # test id
    target: Optional[str]     # component id (None if unresolved)
    collection_method: str
    direct: bool
    known_limitations: List[str] = field(default_factory=list)
    reproducibility: str = ""
    weight: float = 1.0
    suspiciousness: float = 0.0
    correlated_with: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict)
    unresolved: bool = False
    conflict: bool = False
    # Optional location evidence.  Static and SBFL records leave these empty;
    # traceback-derived evidence can carry one location.
    file_path: Optional[str] = None
    line_number: Optional[int] = None
    line_range: Optional[Tuple[int, int]] = None

    def provenance(self) -> Provenance:
        return Provenance(
            origin=self.origin,
            collection_method=self.collection_method,
            reproducibility=self.reproducibility,
            direct=self.direct,
            known_limitations=list(self.known_limitations),
        )
