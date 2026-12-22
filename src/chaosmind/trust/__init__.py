"""Deterministic, fail-closed environment trust primitives.

The package is deliberately read-only: it imports no subprocess module, starts
no process, writes no file, and changes no configuration. Collectors are
injected; this package only validates and decides.
"""

from .manifest import (
    Approval,
    Manifest,
    ManifestError,
    approval_state,
    canonical_json,
    compute_manifest_sha256,
    load_manifest,
    parse_manifest,
)
from .evidence import EvidenceError, EvidenceLog, EvidenceRecord
from .decision import TrustDecision, TrustState, decide
from .approval import (ApprovalCheck, ApprovalError, SignedApproval,
                       load_signed_approval, sign_approval,
                       verify_approval)
from .truststore import (PinnedKey, TrustStore, TrustStoreError,
                         load_trust_store)
from .provenance import Channel, ProvenanceError, ProvenanceIssuer
from .authorization import (AuthorizationGate, AuthorizationGrant,
                            TrustDenied, TrustUnavailable,
                            workload_fingerprint)

__all__ = [
    "Approval",
    "ApprovalCheck",
    "ApprovalError",
    "AuthorizationGate",
    "AuthorizationGrant",
    "Channel",
    "PinnedKey",
    "ProvenanceError",
    "ProvenanceIssuer",
    "SignedApproval",
    "TrustDenied",
    "TrustStore",
    "TrustStoreError",
    "TrustUnavailable",
    "EvidenceError",
    "EvidenceLog",
    "EvidenceRecord",
    "Manifest",
    "ManifestError",
    "TrustDecision",
    "TrustState",
    "approval_state",
    "canonical_json",
    "compute_manifest_sha256",
    "decide",
    "load_manifest",
    "load_signed_approval",
    "load_trust_store",
    "parse_manifest",
    "sign_approval",
    "verify_approval",
    "workload_fingerprint",
]
