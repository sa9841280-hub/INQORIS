"""Append-only evidence records with a deterministic hash chain.

A record carries its provenance. Host-observed, guest-reported, derived and
missing evidence are distinct categories, and the source string must match the
category. A guest cannot label a record as host evidence.

Authentication labels are only created by the verifier through a private
capability.  Historical serialized labels are preserved for audit but are not
trusted by ``decide`` without a verifier-issued in-process log marker.

Nested observed/expected payloads are copied on write and copied on read, and
are JSON-validated.  A SHA-256 chain detects accidental edits, truncation,
reordering and duplication.  It is not proof of who created the evidence:
an attacker who can rewrite all local bytes can rebuild a consistent chain.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from .manifest import CHECK_RESULTS, canonical_json
from chaosmind.analysis.safety import MAX_FILE_BYTES, MAX_JSON_DEPTH, json_depth

EVIDENCE_CATEGORIES = ("host", "guest", "derived", "missing")
SOURCE_PREFIX = {
    "host": "host:",
    "guest": "guest:",
    "derived": "derived:",
    "missing": "missing:",
}
_NONCE_RE = re.compile(r"^[0-9a-f]{32,128}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_VERIFIER_CAPABILITY = object()


MAX_EVIDENCE_JSONL_BYTES = MAX_FILE_BYTES
MAX_EVIDENCE_JSONL_LINE_BYTES = 65536
MAX_EVIDENCE_JSONL_RECORDS = 10000


class EvidenceError(ValueError):
    """Raised for malformed, truncated or ambiguous evidence."""


def _plain_nonempty_str(value: Any) -> bool:
    return type(value) is str and bool(value.strip())


def _valid_timestamp(value: Any) -> bool:
    if type(value) is not str or not value:
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def _json_copy(value: Any, name: str) -> Any:
    try:
        text = json.dumps(value, sort_keys=True, ensure_ascii=False,
                          allow_nan=False)
        return json.loads(text)
    except (TypeError, ValueError) as exc:
        raise EvidenceError(f"{name} must be finite JSON data") from exc


@dataclass(frozen=True)
class EvidenceRecord:
    record_id: int
    check_id: str
    category: str
    mandatory: bool
    result: str
    observed: Any
    expected: Any
    source: str
    collected_at: str
    baseline_id: str
    baseline_sha256: str
    approval_id: Optional[str]
    prev_hash: str
    record_hash: str
    run_nonce: Optional[str] = None
    producer: Optional[str] = None
    channel_authenticated: bool = False

    def __getattribute__(self, name: str):
        # Return a defensive copy of nested payloads.  Ordinary nested
        # mutation of ``record.observed[...]`` cannot alter stored evidence.
        if name in ("observed", "expected"):
            value = object.__getattribute__(self, name)
            try:
                return json.loads(json.dumps(value))
            except (TypeError, ValueError):
                return value
        return object.__getattribute__(self, name)

    def body(self) -> Dict[str, Any]:
        """Canonical hash body: the record without its own hash."""
        return {
            "record_id": self.record_id,
            "check_id": self.check_id,
            "category": self.category,
            "mandatory": self.mandatory,
            "result": self.result,
            "observed": self.observed,
            "expected": self.expected,
            "source": self.source,
            "collected_at": self.collected_at,
            "baseline_id": self.baseline_id,
            "baseline_sha256": self.baseline_sha256,
            "approval_id": self.approval_id,
            "prev_hash": self.prev_hash,
            "run_nonce": self.run_nonce,
            "producer": self.producer,
            "channel_authenticated": self.channel_authenticated,
        }

    def to_mapping(self) -> Dict[str, Any]:
        out = self.body()
        out["record_hash"] = self.record_hash
        return out

    def compute_hash(self) -> str:
        return hashlib.sha256(
            canonical_json(self.body()).encode("utf-8")).hexdigest()

    def validate(self) -> List[str]:
        problems: List[str] = []
        category = self.category
        if type(category) is not str or category not in EVIDENCE_CATEGORIES:
            problems.append(f"unknown category: {category!r}")
            return problems
        if type(self.result) is not str or self.result not in CHECK_RESULTS:
            problems.append(f"unknown result: {self.result!r}")
        if type(self.source) is not str:
            problems.append("source must be a string")
        elif not self.source.startswith(SOURCE_PREFIX[category]):
            problems.append(
                f"source {self.source!r} does not match category "
                f"{category!r}")
        if self.mandatory is not True and self.mandatory is not False:
            problems.append("mandatory must be a boolean")
        if type(self.record_id) is not int or self.record_id < 1:
            problems.append("record_id must be a positive integer")
        if not _plain_nonempty_str(self.check_id):
            problems.append("check_id must be a non-empty plain string")
        if not _plain_nonempty_str(self.baseline_id):
            problems.append("baseline_id must be a non-empty plain string")
        if type(self.baseline_sha256) is not str or not _HEX64_RE.match(
                self.baseline_sha256):
            problems.append("baseline_sha256 must be 64 lowercase hex characters")
        if self.approval_id is not None and not _plain_nonempty_str(
                self.approval_id):
            problems.append("approval_id must be null or a non-empty plain string")
        if not _valid_timestamp(self.collected_at):
            problems.append("collected_at must be a timezone-aware ISO timestamp")
        if not isinstance(self.prev_hash, str) or len(self.prev_hash) != 64:
            problems.append("prev_hash must be a 64-character hex string")
        if self.run_nonce is not None and not (
                type(self.run_nonce) is str
                and _NONCE_RE.match(self.run_nonce)):
            problems.append("run_nonce must be 32-128 lowercase hex characters")
        if self.producer is not None and self.producer not in (
                "host", "guest", "derived", "missing"):
            problems.append(f"unknown producer: {self.producer}")
        if self.channel_authenticated is not True \
                and self.channel_authenticated is not False:
            problems.append("channel_authenticated must be a boolean")
        if self.category in ("missing", "derived") and self.channel_authenticated:
            problems.append(
                f"{self.category} evidence cannot be channel-authenticated")
        try:
            _json_copy(self.observed, "observed")
            _json_copy(self.expected, "expected")
        except EvidenceError as exc:
            problems.append(str(exc))
            return problems
        try:
            if self.compute_hash() != self.record_hash:
                problems.append(f"record {self.record_id} hash mismatch")
        except (TypeError, ValueError) as exc:
            problems.append(f"record {self.record_id} cannot be hashed: {exc}")
        return problems


def _record_hash(body: Mapping[str, Any]) -> str:
    return hashlib.sha256(
        canonical_json(body).encode("utf-8")).hexdigest()


class EvidenceLog:
    """In-memory append-only evidence log with chain verification.

    The log does not write to disk. Callers may persist ``to_jsonl()``.
    """

    GENESIS = "0" * 64

    def __init__(self) -> None:
        self._records: List[EvidenceRecord] = []
        self._sealed = False
        self._labels_trusted = False

    @property
    def sealed(self) -> bool:
        return self._sealed

    @property
    def labels_trusted(self) -> bool:
        """True only for a log populated by the verifier capability."""
        return self._labels_trusted

    @property
    def records(self) -> Tuple[EvidenceRecord, ...]:
        return tuple(self._records)

    def seal(self) -> "EvidenceLog":
        """Make this log immutable for normal callers."""
        self._records = tuple(self._records)  # type: ignore[assignment]
        self._sealed = True
        return self

    def digest(self) -> str:
        """Canonical SHA-256 digest of the current evidence snapshot."""
        return hashlib.sha256(self.to_jsonl().encode("utf-8")).hexdigest()

    def _append_record(self, check_id: str, category: str, mandatory: bool,
                       result: str, observed: Any, expected: Any, source: str,
                       collected_at: str, baseline_id: str, baseline_sha256: str,
                       approval_id: Optional[str] = None,
                       run_nonce: Optional[str] = None,
                       producer: Optional[str] = None,
                       channel_authenticated: bool = False,
                       _verifier_capability: Any = None) -> EvidenceRecord:
        if self._sealed:
            raise EvidenceError("evidence log is sealed and cannot be modified")
        if channel_authenticated is not True and channel_authenticated is not False:
            raise EvidenceError("channel_authenticated must be a boolean")
        if channel_authenticated and _verifier_capability is not _VERIFIER_CAPABILITY:
            raise EvidenceError(
                "channel-authenticated evidence can only be appended by the verifier")
        if type(category) is not str or category not in EVIDENCE_CATEGORIES:
            raise EvidenceError(f"unknown category: {category!r}")
        if type(result) is not str or result not in CHECK_RESULTS:
            raise EvidenceError(f"unknown result: {result!r}")
        if not _plain_nonempty_str(check_id):
            raise EvidenceError("check_id must be a non-empty plain string")
        if not _plain_nonempty_str(source):
            raise EvidenceError("source must be a non-empty plain string")
        if not source.startswith(SOURCE_PREFIX[category]):
            raise EvidenceError(
                f"source {source!r} does not match category {category!r}")
        if mandatory is not True and mandatory is not False:
            raise EvidenceError("mandatory must be a boolean")
        if not _valid_timestamp(collected_at):
            raise EvidenceError(
                "collected_at must be a timezone-aware ISO timestamp")
        if not _plain_nonempty_str(baseline_id):
            raise EvidenceError("baseline_id must be a non-empty plain string")
        if type(baseline_sha256) is not str or not _HEX64_RE.match(
                baseline_sha256):
            raise EvidenceError(
                "baseline_sha256 must be 64 lowercase hex characters")
        if approval_id is not None and not _plain_nonempty_str(approval_id):
            raise EvidenceError(
                "approval_id must be null or a non-empty plain string")
        if run_nonce is not None and not (
                type(run_nonce) is str and _NONCE_RE.match(run_nonce)):
            raise EvidenceError(
                "run_nonce must be 32-128 lowercase hex characters")
        if producer is not None and producer not in (
                "host", "guest", "derived", "missing"):
            raise EvidenceError(f"unknown producer: {producer!r}")
        if category in ("missing", "derived") and channel_authenticated:
            raise EvidenceError(
                f"{category} evidence cannot be channel-authenticated")

        observed_copy = _json_copy(observed, "observed")
        expected_copy = _json_copy(expected, "expected")
        prev = self._records[-1].record_hash if self._records else self.GENESIS
        body = {
            "record_id": len(self._records) + 1,
            "check_id": check_id,
            "category": category,
            "mandatory": mandatory,
            "result": result,
            "observed": observed_copy,
            "expected": expected_copy,
            "source": source,
            "collected_at": collected_at,
            "baseline_id": baseline_id,
            "baseline_sha256": baseline_sha256,
            "approval_id": approval_id,
            "prev_hash": prev,
            "run_nonce": run_nonce,
            "producer": producer,
            "channel_authenticated": channel_authenticated,
        }
        record = EvidenceRecord(record_hash=_record_hash(body), **body)
        self._records.append(record)
        if channel_authenticated:
            self._labels_trusted = True
        return record

    def append(self, check_id: str, category: str, mandatory: bool,
               result: str, observed: Any, expected: Any, source: str,
               collected_at: str, baseline_id: str, baseline_sha256: str,
               approval_id: Optional[str] = None,
               run_nonce: Optional[str] = None,
               producer: Optional[str] = None,
               channel_authenticated: bool = False) -> EvidenceRecord:
        """Append caller evidence.  Callers cannot assert authentication."""
        if channel_authenticated:
            raise EvidenceError(
                "callers cannot assert channel authentication; "
                "use the verifier")
        return self._append_record(
            check_id, category, mandatory, result, observed, expected, source,
            collected_at, baseline_id, baseline_sha256, approval_id,
            run_nonce, producer, channel_authenticated=False)

    def _append_observed(self, check_id: str, category: str, mandatory: bool,
                         result: str, observed: Any, expected: Any,
                         source: str, collected_at: str, baseline_id: str,
                         baseline_sha256: str,
                         approval_id: Optional[str] = None,
                         run_nonce: Optional[str] = None,
                         producer: Optional[str] = None,
                         channel_authenticated: bool = False) -> EvidenceRecord:
        """Legacy internal name.  It can never mark a record authenticated."""
        if channel_authenticated:
            raise EvidenceError(
                "channel-authenticated evidence requires verifier capability")
        return self._append_record(
            check_id, category, mandatory, result, observed, expected, source,
            collected_at, baseline_id, baseline_sha256, approval_id,
            run_nonce, producer, channel_authenticated=False)

    def _append_verified(self, capability: Any, check_id: str, category: str,
                         mandatory: bool, result: str, observed: Any,
                         expected: Any, source: str, collected_at: str,
                         baseline_id: str, baseline_sha256: str,
                         approval_id: Optional[str] = None,
                         run_nonce: Optional[str] = None,
                         producer: Optional[str] = None,
                         channel_authenticated: bool = False) -> EvidenceRecord:
        """Verifier-only entry point protected by a module capability."""
        if capability is not _VERIFIER_CAPABILITY:
            raise EvidenceError(
                "channel-authenticated evidence requires verifier capability")
        return self._append_record(
            check_id, category, mandatory, result, observed, expected, source,
            collected_at, baseline_id, baseline_sha256, approval_id,
            run_nonce, producer, channel_authenticated=channel_authenticated,
            _verifier_capability=capability)

    def verify(self) -> List[str]:
        """Return a list of integrity problems. Empty list means intact."""
        problems: List[str] = []
        seen_ids = set()
        seen_checks: Dict[str, int] = {}
        prev = self.GENESIS
        for expected_id, record in enumerate(self._records, start=1):
            if not isinstance(record, EvidenceRecord):
                problems.append(
                    f"record at position {expected_id} is not an EvidenceRecord")
                continue
            rid = record.record_id
            if type(rid) is not int or isinstance(rid, bool):
                problems.append(
                    f"record at position {expected_id} has invalid record_id")
            else:
                if rid != expected_id:
                    problems.append(
                        f"record order error: expected id {expected_id}, "
                        f"found {rid}")
                if rid in seen_ids:
                    problems.append(f"duplicate record id: {rid}")
                seen_ids.add(rid)
            check_id = record.check_id
            if not _plain_nonempty_str(check_id):
                problems.append(
                    f"record {expected_id} has invalid check_id")
            else:
                if check_id in seen_checks:
                    problems.append(f"duplicate evidence for check: {check_id}")
                seen_checks[check_id] = expected_id
            if record.prev_hash != prev:
                problems.append(
                    f"chain break at record {expected_id}")
            problems.extend(record.validate())
            if isinstance(record.record_hash, str):
                prev = record.record_hash
        return problems

    def to_jsonl(self) -> str:
        return "".join(canonical_json(record.to_mapping()) + "\n"
                       for record in self._records)

    @classmethod
    def from_jsonl(cls, text: str) -> "EvidenceLog":
        if not isinstance(text, str):
            raise EvidenceError("evidence log text must be a string")
        try:
            encoded = text.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise EvidenceError("evidence log contains invalid UTF-8") from exc
        if b"\x00" in encoded:
            raise EvidenceError("evidence log contains a null byte")
        if not text.strip():
            raise EvidenceError("evidence log is empty")
        if len(encoded) > MAX_EVIDENCE_JSONL_BYTES:
            raise EvidenceError(
                f"evidence log exceeds {MAX_EVIDENCE_JSONL_BYTES} bytes")
        lines = text.splitlines()
        if len(lines) > MAX_EVIDENCE_JSONL_RECORDS:
            raise EvidenceError(
                f"evidence log exceeds {MAX_EVIDENCE_JSONL_RECORDS} records")

        def _no_duplicates(pairs):
            seen = set()
            for key, _value in pairs:
                if key in seen:
                    raise EvidenceError(f"duplicate JSON key: {key}")
                seen.add(key)
            return dict(pairs)

        log = cls()
        for index, line in enumerate(lines, start=1):
            if not line.strip():
                raise EvidenceError(
                    f"malformed or truncated evidence at line {index}")
            try:
                line_encoded = line.encode("utf-8")
            except UnicodeEncodeError as exc:
                raise EvidenceError(
                    f"invalid UTF-8 at line {index}") from exc
            if b"\x00" in line_encoded:
                raise EvidenceError(
                    f"null byte at line {index}")
            if len(line_encoded) > MAX_EVIDENCE_JSONL_LINE_BYTES:
                raise EvidenceError(
                    f"evidence record at line {index} exceeds "
                    f"{MAX_EVIDENCE_JSONL_LINE_BYTES} bytes")
            try:
                data = json.loads(line, object_pairs_hook=_no_duplicates)
            except EvidenceError:
                raise
            except json.JSONDecodeError as exc:
                raise EvidenceError(
                    f"malformed or truncated evidence at line {index}") from exc
            if not isinstance(data, Mapping):
                raise EvidenceError(f"line {index} is not an object")
            required = set(EvidenceRecord.__dataclass_fields__)
            if set(data) != required:
                raise EvidenceError(
                    f"line {index} has missing or unknown fields")
            if json_depth(data) > MAX_JSON_DEPTH:
                raise EvidenceError(
                    f"evidence record at line {index} exceeds maximum depth "
                    f"{MAX_JSON_DEPTH}")
            try:
                record = EvidenceRecord(**data)
            except (TypeError, ValueError) as exc:
                raise EvidenceError(f"line {index} is invalid") from exc
            log._records.append(record)
        problems = log.verify()
        if problems:
            raise EvidenceError("; ".join(problems))
        # Integrity is checked, but historical authentication labels are not
        # trusted as independent provenance.  decide() enforces this marker.
        log._labels_trusted = False
        return log.seal()


def summarize(records: Iterable[EvidenceRecord]) -> Dict[str, int]:
    """Small deterministic summary used by tests and reports."""
    counts = {"PASS": 0, "FAIL": 0, "UNKNOWN": 0}
    for record in records:
        counts[record.result] += 1
    return counts
