"""Pinned trust anchors: public keys, revocation and baseline floors.

The store is the root of approval authenticity. It holds only public keys.
Private keys never belong in the repository, in a manifest or in a report.

If the store is missing, malformed, or holds no usable key, every approval is
rejected. There is no built-in key and no default anchor: the tool must not
invent a trust anchor for the operator.

Store format (JSON)::

    {
      "schema_version": 1,
      "keys": [
        {"key_id": "<sha256 of the 32 public bytes, hex>",
         "public_key": "<64 hex chars>",
         "status": "active" | "revoked",
         "not_before": "2026-01-01T00:00:00Z",
         "not_after":  "2027-01-01T00:00:00Z" | null}
      ],
      "min_baseline_version": {"<baseline_id>": 3}
    }

The file itself must be protected by host controls. This module checks key
status and validity windows; it cannot prove that the file was not replaced.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional

from . import ed25519
from chaosmind.analysis.safety import (
    MAX_FILE_BYTES, MAX_JSON_DEPTH, json_depth, load_source,
)

SCHEMA_VERSION = 1
STATUSES = ("active", "revoked")


class TrustStoreError(ValueError):
    """Raised when the pinned key store is missing or malformed."""


def _parse_time(value: Any, name: str) -> Optional[datetime]:
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise TrustStoreError(f"{name} must be an ISO-8601 string or null")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise TrustStoreError(f"{name} is not ISO-8601") from exc
    if parsed.tzinfo is None:
        raise TrustStoreError(f"{name} must include a timezone") from None
    return parsed


@dataclass(frozen=True)
class PinnedKey:
    key_id: str
    public_key: bytes
    status: str
    not_before: Optional[datetime]
    not_after: Optional[datetime]

    def usable_at(self, when: datetime) -> bool:
        if self.status != "active":
            return False
        if self.not_before is not None and when < self.not_before:
            return False
        if self.not_after is not None and when >= self.not_after:
            return False
        return True


class TrustStore:
    """Pinned approval keys plus per-baseline minimum versions."""

    def __init__(self, keys: Mapping[str, PinnedKey],
                 min_baseline_version: Optional[Mapping[str, int]] = None):
        self._keys: Dict[str, PinnedKey] = dict(keys)
        self._minimums: Dict[str, int] = dict(min_baseline_version or {})

    @property
    def key_ids(self) -> List[str]:
        return sorted(self._keys)

    def key(self, key_id: str) -> Optional[PinnedKey]:
        if type(key_id) is not str:
            return None
        try:
            return self._keys.get(key_id)
        except TypeError:
            return None

    def min_version(self, baseline_id: str) -> int:
        if type(baseline_id) is not str:
            return 1
        try:
            return int(self._minimums.get(baseline_id, 1))
        except (TypeError, ValueError):
            return 1

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "TrustStore":
        if not isinstance(data, Mapping):
            raise TrustStoreError("trust store must be an object")
        allowed = {"schema_version", "keys", "min_baseline_version"}
        extra = set(data) - allowed
        if extra:
            raise TrustStoreError(f"trust store has unknown keys: {sorted(extra)}")
        if data.get("schema_version") != SCHEMA_VERSION:
            raise TrustStoreError("unsupported trust store schema_version")
        raw_keys = data.get("keys")
        if not isinstance(raw_keys, list) or not raw_keys:
            raise TrustStoreError("trust store must pin at least one key")
        keys: Dict[str, PinnedKey] = {}
        for index, item in enumerate(raw_keys):
            label = f"keys[{index}]"
            if not isinstance(item, Mapping):
                raise TrustStoreError(f"{label} must be an object")
            if set(item) != {"key_id", "public_key", "status",
                             "not_before", "not_after"}:
                raise TrustStoreError(f"{label} has missing or unknown fields")
            public_hex = item["public_key"]
            if not isinstance(public_hex, str) or len(public_hex) != 64:
                raise TrustStoreError(f"{label}.public_key must be 64 hex chars")
            try:
                public = bytes.fromhex(public_hex)
            except ValueError as exc:
                raise TrustStoreError(f"{label}.public_key is not hex") from exc
            derived = ed25519.key_id(public)
            if item["key_id"] != derived:
                raise TrustStoreError(f"{label}.key_id does not match the key")
            status = item["status"]
            if status not in STATUSES:
                raise TrustStoreError(f"{label}.status is invalid")
            key = PinnedKey(
                key_id=derived,
                public_key=public,
                status=status,
                not_before=_parse_time(item["not_before"], f"{label}.not_before"),
                not_after=_parse_time(item["not_after"], f"{label}.not_after"),
            )
            if key.key_id in keys:
                raise TrustStoreError(f"duplicate key id: {key.key_id}")
            keys[key.key_id] = key
        raw_min = data.get("min_baseline_version")
        minimums: Dict[str, int] = {}
        if raw_min is not None:
            if not isinstance(raw_min, Mapping):
                raise TrustStoreError("min_baseline_version must be an object")
            for baseline_id, version in raw_min.items():
                if not isinstance(baseline_id, str) or not baseline_id:
                    raise TrustStoreError("min_baseline_version key is invalid")
                if not isinstance(version, int) or isinstance(version, bool) \
                        or version < 1:
                    raise TrustStoreError(
                        "min_baseline_version values must be integers >= 1")
                minimums[baseline_id] = version
        return cls(keys, minimums)


def _reject_duplicate_keys(pairs):
    seen = set()
    for key, _ in pairs:
        if key in seen:
            raise TrustStoreError(f"duplicate JSON key: {key}")
        seen.add(key)
    return dict(pairs)


def load_trust_store(path: str) -> TrustStore:
    """Load and validate a pinned key store. Read-only; fails closed."""
    try:
        read = load_source(
            os.path.dirname(path) or ".", os.path.basename(path),
            max_bytes=MAX_FILE_BYTES,
        )
    except (OSError, ValueError, TypeError) as exc:
        raise TrustStoreError(f"cannot read trust store: {exc}") from exc
    if read.status != "ok":
        raise TrustStoreError(
            f"cannot read trust store: {read.status}: {read.message}")
    if read.text is None:
        raise TrustStoreError("trust store is empty")
    try:
        data = json.loads(read.text, object_pairs_hook=_reject_duplicate_keys)
    except json.JSONDecodeError as exc:
        raise TrustStoreError(f"invalid trust store JSON: {exc}") from exc
    except TrustStoreError:
        raise
    except (TypeError, ValueError) as exc:
        raise TrustStoreError(f"invalid trust store JSON: {exc}") from exc
    if json_depth(data) > MAX_JSON_DEPTH:
        raise TrustStoreError(
            f"trust store JSON exceeds maximum depth {MAX_JSON_DEPTH}")
    return TrustStore.from_mapping(data)
