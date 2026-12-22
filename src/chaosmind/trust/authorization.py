"""Authorization gate (production issuance disabled).

No independent production trust anchor exists.  ``authorize`` therefore always
refuses with ``TrustUnavailable``.  This is deliberate: a synthetic or
caller-built fixture must never become a production execution grant.

``consume`` keeps strict validation for any future grant implementation:
exact issued object identity, immutable field snapshot, trusted gate clock,
expiry, and single use.  All state is in memory and gate-local.  It does not
protect against malicious code in the same process and makes no cross-process
replay-protection claim.
"""

from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, Mapping, Optional, Tuple

from .manifest import canonical_json


class TrustDenied(Exception):
    """Raised when authorization is refused. Never caught into an allow."""


class TrustUnavailable(TrustDenied):
    """Raised when required trust infrastructure is not configured/disabled."""


@dataclass(frozen=True)
class AuthorizationGrant:
    grant_id: str
    manifest_sha256: str
    baseline_id: str
    baseline_version: int
    approval_id: str
    run_nonce: str
    workload_fingerprint: str
    issued_at: datetime
    expires_at: datetime

    def __bool__(self) -> bool:
        raise TypeError(
            "AuthorizationGrant is not truthy; the gate must consume it")


def workload_fingerprint(command: Iterable[str], project_path: str,
                         working_dir: str = "/project",
                         env: Optional[Mapping[str, str]] = None) -> str:
    """Stable hash of the exact workload. Secrets stay out of the grant."""
    env_map = env or {}
    body = {
        "command": list(command),
        "project_path": project_path,
        "working_dir": working_dir,
        "env_keys": sorted(env_map),
        "env_digest": hashlib.sha256(
            canonical_json({k: env_map[k] for k in sorted(env_map)})
            .encode("utf-8")).hexdigest(),
    }
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AuthorizationGate:
    """Validate grants.  Production grant issuance is explicitly disabled."""

    def __init__(self, trust_store, *, clock=_utcnow,
                 max_evidence_age: timedelta = timedelta(minutes=5),
                 max_future_skew: timedelta = timedelta(minutes=2),
                 grant_ttl: timedelta = timedelta(seconds=60)):
        self.trust_store = trust_store
        self._clock = clock
        self.max_evidence_age = max_evidence_age
        self.max_future_skew = max_future_skew
        self.grant_ttl = grant_ttl
        self._lock = threading.Lock()
        # Grant id -> (exact issued object, immutable field snapshot).
        self._issued: Dict[str, Tuple[AuthorizationGrant, Tuple[Any, ...]]] = {}

    def available(self) -> bool:
        """Production authorization issuance is disabled.

        ``trust_store_configured`` reports configuration presence separately.
        """
        return False

    def trust_store_configured(self) -> bool:
        """True when a trust store object is present (not readiness)."""
        return self.trust_store is not None

    @staticmethod
    def _grant_snapshot(grant: AuthorizationGrant) -> Tuple[Any, ...]:
        return (
            grant.grant_id,
            grant.manifest_sha256,
            grant.baseline_id,
            grant.baseline_version,
            grant.approval_id,
            grant.run_nonce,
            grant.workload_fingerprint,
            grant.issued_at,
            grant.expires_at,
        )

    @staticmethod
    def _validate_grant(grant: Any) -> Tuple[Any, ...]:
        if not isinstance(grant, AuthorizationGrant):
            raise TrustDenied("execution requires an authorization grant")
        try:
            fields = AuthorizationGate._grant_snapshot(grant)
        except Exception as exc:
            raise TrustDenied(
                "malformed authorization grant: unreadable fields") from exc
        # Exact str checks reject str subclasses, including unhashable ones,
        # before any dict/set operation can raise TypeError.
        if type(grant.grant_id) is not str or not grant.grant_id.strip():
            raise TrustDenied("malformed authorization grant: bad grant_id")
        for name in ("manifest_sha256", "baseline_id", "approval_id",
                     "run_nonce", "workload_fingerprint"):
            value = getattr(grant, name)
            if type(value) is not str or not value.strip():
                raise TrustDenied(
                    f"malformed authorization grant: bad {name}")
        if not isinstance(grant.baseline_version, int) or \
                isinstance(grant.baseline_version, bool):
            raise TrustDenied("malformed authorization grant: bad baseline_version")
        if not isinstance(grant.issued_at, datetime) or \
                not isinstance(grant.expires_at, datetime):
            raise TrustDenied("malformed authorization grant: bad timestamp")
        if grant.issued_at.tzinfo is None or grant.expires_at.tzinfo is None:
            raise TrustDenied("malformed authorization grant: naive timestamp")
        if grant.expires_at <= grant.issued_at:
            raise TrustDenied("malformed authorization grant: bad lifetime")
        return fields

    def _cleanup_locked(self, current: datetime) -> None:
        stale = []
        for grant_id, (issued, _snapshot) in self._issued.items():
            try:
                if issued.expires_at < current:
                    stale.append(grant_id)
            except Exception:
                stale.append(grant_id)
        for grant_id in stale:
            self._issued.pop(grant_id, None)

    def authorize(self, manifest: Any, approval: Any, log: Any,
                  command: Iterable[str], project_path: str,
                  working_dir: str = "/project",
                  env: Optional[Mapping[str, str]] = None) -> AuthorizationGrant:
        """Production authorization is disabled until a real anchor exists."""
        if self.trust_store is None:
            raise TrustUnavailable("no pinned trust store is configured")
        raise TrustUnavailable(
            "production authorization is disabled: no independent "
            "provenance anchor exists")

    def consume(self, grant: Any, fingerprint: str) -> None:
        """Use a grant exactly once.  Uses only the gate's trusted clock."""
        try:
            fields = self._validate_grant(grant)
        except TrustDenied:
            raise
        except Exception as exc:
            raise TrustDenied(
                f"malformed authorization grant: {type(exc).__name__}") from exc
        try:
            current = self._clock()
        except Exception as exc:
            raise TrustDenied(
                f"authorization clock unavailable: {type(exc).__name__}") from exc
        if not isinstance(current, datetime) or current.tzinfo is None:
            raise TrustDenied("malformed authorization clock value")
        if type(fingerprint) is not str or not fingerprint.strip():
            raise TrustDenied("malformed workload fingerprint")
        with self._lock:
            try:
                entry = self._issued.get(grant.grant_id)
            except TypeError as exc:
                raise TrustDenied(
                    "malformed authorization grant: unhashable identifier") from exc
            if entry is None:
                self._cleanup_locked(current)
                raise TrustDenied(
                    "authorization grant was not issued by this gate")
            issued, snapshot = entry
            if issued is not grant:
                raise TrustDenied(
                    "authorization grant does not match the issued grant")
            if snapshot != fields:
                self._issued.pop(grant.grant_id, None)
                raise TrustDenied(
                    "authorization grant was modified after issuance")
            try:
                expired = current >= grant.expires_at
            except Exception as exc:
                self._issued.pop(grant.grant_id, None)
                raise TrustDenied(
                    "malformed authorization grant: timestamp compare failed") from exc
            if expired:
                self._issued.pop(grant.grant_id, None)
                raise TrustDenied("authorization grant has expired")
            if grant.workload_fingerprint != fingerprint:
                raise TrustDenied(
                    "authorization grant is bound to another workload")
            self._issued.pop(grant.grant_id, None)
            self._cleanup_locked(current)
