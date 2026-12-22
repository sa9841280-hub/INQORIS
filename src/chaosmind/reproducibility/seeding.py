"""Deterministic seed derivation and environment fingerprints.

Seeds are derived by hashing their parts, not by adding offsets. Two runs that
differ in the policy name but share the task and replicate get unrelated
streams, so a lucky draw cannot systematically favour one policy.
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
from typing import Any


def derive_seed(*parts: Any) -> int:
    """Stable 31-bit seed from any tuple of printable parts."""
    payload = "|".join(str(part) for part in parts).encode("utf-8")
    digest = hashlib.sha256(payload).digest()
    return int.from_bytes(digest[:4], "big") % (2**31)


def config_fingerprint(payload: dict[str, Any]) -> str:
    """Short hash of a configuration, so two runs can be compared by content.

    Serialization is canonical: keys are sorted and non-finite numeric values
    are rejected.  Unsupported objects are not silently converted.
    """
    text = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(text).hexdigest()[:16]


def environment_fingerprint() -> dict[str, str]:
    """The minimum needed to judge whether a result is reproducible elsewhere."""
    return {
        "python": sys.version.split()[0],
        "implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "machine": platform.machine(),
    }
