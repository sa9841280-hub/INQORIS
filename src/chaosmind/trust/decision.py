"""Four-state, fail-closed trust decision.

The decision is deterministic and uses only the manifest, a signed approval,
the pinned trust store and the evidence log. Model text has no input path.

State order of precedence:

1. Structural problems (hash mismatch, unverifiable approval, revoked key,
   broken chain, evidence bound to another baseline or run) are REJECTED.
2. Any mandatory FAIL is REJECTED.
3. Any mandatory UNKNOWN is UNKNOWN.
4. Any advisory FAIL or UNKNOWN is DEGRADED.
5. Only then TRUSTED.

TRUSTED needs all of the following, and any gap caps the result at DEGRADED:

- a signed approval whose key is pinned, active, unexpired and not revoked;
- the approval binds this exact manifest hash, baseline id and version;
- every record is channel-authenticated by the verifier, not by a label;
- every record carries the approval's run nonce and approval id;
- the manifest requires network mode ``none``.

An unsigned approval can no longer produce TRUSTED. Callers that still pass
the legacy ``Approval`` dataclass receive REJECTED.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import List, Optional, Tuple

from .approval import SignedApproval, verify_approval
from .evidence import EvidenceLog
from .manifest import Manifest


class TrustState(str, Enum):
    TRUSTED = "TRUSTED"
    DEGRADED = "DEGRADED"
    REJECTED = "REJECTED"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class TrustDecision:
    state: TrustState
    reasons: Tuple[str, ...]
    evidence_ids: Tuple[int, ...]
    baseline_id: str
    baseline_sha256: str
    approval_id: Optional[str]
    baseline_version: int = 0
    run_nonce: Optional[str] = None
    # Always true. There is no production trust anchor, so every decision is
    # synthetic and can never authorize a workload.
    synthetic: bool = True
    # Canonical digest of the exact evidence log this decision evaluated.
    evidence_sha256: Optional[str] = None

    def __post_init__(self):
        if self.synthetic is not True:
            raise ValueError(
                "non-synthetic trust decisions are disabled: no independent "
                "trust anchor exists")

    def authorizes_workload(self) -> bool:
        """Production authorization is disabled."""
        return False

    # Backwards-compatible name used by earlier code and reports.
    def approves_untrusted_workload(self) -> bool:
        return self.authorizes_workload()

    def __bool__(self) -> bool:
        raise TypeError(
            "TrustDecision is not truthy; call authorizes_workload()")


def decide(log: EvidenceLog, manifest: Manifest,
           approval: Optional[object] = None,
           now: Optional[datetime] = None, *,
           trust_store=None, synthetic: bool = True) -> TrustDecision:
    # ``synthetic`` is accepted for old call sites but cannot be set false.
    # No independent production authentication exists yet.
    if not isinstance(log, EvidenceLog) or not isinstance(manifest, Manifest):
        return TrustDecision(
            state=TrustState.REJECTED,
            reasons=("invalid evidence log or manifest object",),
            evidence_ids=(), baseline_id="", baseline_sha256="",
            approval_id=None, synthetic=True, evidence_sha256=None)
    if now is not None and (not isinstance(now, datetime)
                            or now.tzinfo is None):
        return TrustDecision(
            state=TrustState.REJECTED,
            reasons=("verification time is malformed",),
            evidence_ids=tuple(getattr(r, "record_id", 0)
                               for r in log.records),
            baseline_id=manifest.baseline_id,
            baseline_sha256=manifest.computed_sha256,
            approval_id=None, baseline_version=manifest.baseline_version,
            synthetic=True, evidence_sha256=None)
    records = log.records
    ids = tuple(getattr(record, "record_id", 0) for record in records)
    if isinstance(approval, SignedApproval):
        approval_id = (approval.approval_id
                       if type(approval.approval_id) is str else None)
        run_nonce = (approval.run_nonce
                     if type(approval.run_nonce) is str else None)
    else:
        approval_id = None
        run_nonce = None
    try:
        evidence_digest = log.digest()
    except (TypeError, ValueError, KeyError, AttributeError):
        return TrustDecision(
            state=TrustState.REJECTED,
            reasons=("evidence log cannot be serialised",),
            evidence_ids=ids, baseline_id=manifest.baseline_id,
            baseline_sha256=manifest.computed_sha256,
            approval_id=approval_id,
            baseline_version=manifest.baseline_version,
            run_nonce=run_nonce, synthetic=True, evidence_sha256=None)
    base_kwargs = dict(
        evidence_ids=ids,
        baseline_id=manifest.baseline_id,
        baseline_sha256=manifest.computed_sha256,
        approval_id=approval_id,
        baseline_version=manifest.baseline_version,
        run_nonce=run_nonce,
        synthetic=True,
        evidence_sha256=evidence_digest,
    )

    def result(state: TrustState, reasons) -> TrustDecision:
        return TrustDecision(state=state, reasons=tuple(reasons), **base_kwargs)

    rejected = []
    unknown = []
    degraded = []

    if not manifest.hash_matches():
        rejected.append("manifest bytes do not match the declared hash")

    approval_ok = False
    if not isinstance(approval, SignedApproval):
        rejected.append("approval is missing or not cryptographically signed")
    else:
        check = verify_approval(approval, manifest, trust_store, now)
        if check.ok:
            approval_ok = True
        else:
            rejected.extend(f"approval: {reason}" for reason in check.reasons)

    chain_problems = log.verify()
    if chain_problems:
        rejected.extend(f"evidence: {problem}" for problem in chain_problems)

    if (not log.labels_trusted
            and any(getattr(record, "channel_authenticated", False) is True
                    for record in records)):
        rejected.append(
            "historical authentication labels are not verifier-authenticated")

    if not records:
        unknown.append("no evidence was collected")

    if rejected:
        return result(TrustState.REJECTED, rejected)

    by_check = {check["id"]: check for check in manifest.checks}
    seen = set()

    for record in records:
        check = by_check.get(record.check_id)
        if check is None:
            degraded.append(f"undeclared evidence for check {record.check_id}")
            continue
        seen.add(record.check_id)
        if record.baseline_id != manifest.baseline_id or \
                record.baseline_sha256 != manifest.computed_sha256:
            rejected.append(
                f"evidence for {record.check_id} is bound to another baseline")
        expected_category = ("derived" if check["category"] == "cross"
                             else check["category"])
        is_placeholder = record.category == "missing"
        if not is_placeholder and record.category != expected_category:
            rejected.append(
                f"evidence for {record.check_id} claims category "
                f"{record.category}, expected {expected_category}")
        if bool(record.mandatory) != bool(check["mandatory"]):
            rejected.append(
                f"evidence for {record.check_id} has a mandatory flag that "
                f"does not match the manifest")
        if is_placeholder and record.result != "UNKNOWN":
            rejected.append(
                f"missing evidence for {record.check_id} cannot be "
                f"{record.result}")
        if record.category == "guest" and check["category"] == "host":
            rejected.append(
                f"guest evidence cannot satisfy host check {record.check_id}")
        if record.category == "host" and check["category"] == "guest":
            rejected.append(
                f"host evidence cannot satisfy guest check {record.check_id}")
        if record.category in ("host", "guest") and \
                record.channel_authenticated is not True:
            rejected.append(
                f"evidence for {record.check_id} is not channel-authenticated")
        expected_producer = "missing" if is_placeholder else expected_category
        if record.producer != expected_producer:
            rejected.append(
                f"evidence for {record.check_id} has producer "
                f"{record.producer!r}, expected {expected_producer!r}")
        if approval_ok and record.run_nonce != run_nonce:
            rejected.append(
                f"evidence for {record.check_id} belongs to another run")
        if approval_ok and record.approval_id != approval_id:
            rejected.append(
                f"evidence for {record.check_id} belongs to another approval")

    if rejected:
        return result(TrustState.REJECTED, rejected)

    for check in manifest.checks:
        if check["id"] not in seen:
            if check["mandatory"]:
                unknown.append(f"missing mandatory evidence: {check['id']}")
            else:
                degraded.append(f"missing advisory evidence: {check['id']}")

    mandatory = [r for r in records if r.mandatory]
    if not mandatory:
        unknown.append("no mandatory evidence")

    failed = [r.check_id for r in mandatory if r.result == "FAIL"]
    if failed:
        rejected.append("mandatory check failed: " + ", ".join(sorted(failed)))
        return result(TrustState.REJECTED, rejected)

    unknown_mandatory = [r.check_id for r in mandatory
                         if r.result == "UNKNOWN"]
    if unknown_mandatory:
        unknown.append("mandatory check unknown: "
                       + ", ".join(sorted(unknown_mandatory)))

    advisory_problems = [r.check_id for r in records
                         if not r.mandatory and r.result in ("FAIL", "UNKNOWN")]
    if advisory_problems:
        degraded.append("advisory check not passing: "
                        + ", ".join(sorted(advisory_problems)))

    if unknown:
        return result(TrustState.UNKNOWN, unknown + degraded)
    if degraded:
        return result(TrustState.DEGRADED, degraded)
    if manifest.data["network"]["mode"] != "none":
        return result(TrustState.DEGRADED,
                      ["baseline does not require network isolation"])
    if not approval_ok:  # defensive: unreachable after the structural check
        return result(TrustState.REJECTED, ["approval was not verified"])
    return result(TrustState.TRUSTED, [])


def validate_decision_evidence(decision: TrustDecision, log: EvidenceLog,
                               manifest: Optional[Manifest] = None,
                               approval: Optional[SignedApproval] = None,
                               now: Optional[datetime] = None, *,
                               trust_store=None) -> List[str]:
    """Explicitly revalidate a decision against the current evidence log.

    Recomputes the chain and digest and checks record ids, baseline binding,
    and (when a manifest is supplied) the exact decision state again.  Returns
    a list of problems; an empty list means the decision still matches.
    """
    problems: List[str] = []
    if not isinstance(decision, TrustDecision):
        return ["decision is not a TrustDecision"]
    if not isinstance(log, EvidenceLog):
        return ["evidence log is not an EvidenceLog"]
    problems.extend(f"evidence: {item}" for item in log.verify())
    try:
        current_digest = log.digest()
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        problems.append(f"evidence digest recomputation failed: {exc}")
        current_digest = None
    if decision.evidence_sha256 is None:
        problems.append("decision has no evidence digest")
    elif current_digest is not None and decision.evidence_sha256 != current_digest:
        problems.append("decision evidence digest does not match the log")
    current_ids = tuple(getattr(record, "record_id", 0)
                        for record in log.records)
    if decision.evidence_ids != current_ids:
        problems.append("decision evidence ids do not match the log")
    if manifest is not None:
        if not isinstance(manifest, Manifest):
            problems.append("manifest is not a Manifest")
        else:
            if decision.baseline_id != manifest.baseline_id:
                problems.append("decision baseline id does not match the manifest")
            if decision.baseline_sha256 != manifest.computed_sha256:
                problems.append("decision baseline hash does not match the manifest")
            recomputed = decide(log, manifest, approval, now,
                                trust_store=trust_store, synthetic=True)
            if recomputed.state is not decision.state:
                problems.append("decision state does not match recomputation")
            if recomputed.evidence_sha256 != decision.evidence_sha256:
                problems.append("recomputed decision digest mismatch")
    return problems


def approval_from_manifest(manifest: Manifest):
    """Deprecated: approvals are signed envelopes kept outside the manifest."""
    return None
