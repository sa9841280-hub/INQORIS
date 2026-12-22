"""Read-only verification orchestration.

The verifier never runs a command, never opens a shell, never writes a file and
never changes WSL, Windows or network state. Collectors are injected by the
caller; this module only evaluates the observations they return.

Provenance is a capability, not a string. Each verifier instance issues one
host channel and one guest channel. An observation counts as authenticated
only when it carries the exact channel object that belongs to its side. A
string prefix is recorded for the report but grants nothing.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Tuple

from .decision import TrustDecision, decide
from .evidence import EvidenceLog, _VERIFIER_CAPABILITY
from .manifest import Manifest
from .provenance import Channel, ProvenanceIssuer

EXPECTED_PREFIX = {
    "host": "host:",
    "guest": "guest:",
    "cross": "derived:",
}
ACL_ALLOWED = {"BUILTIN\\Administrators", "NT AUTHORITY\\SYSTEM"}
MAX_OBSERVED_BYTES = 65536


@dataclass(frozen=True)
class Observation:
    value: Any
    source: str
    collected_at: str
    channel: Optional[Channel] = None


class HostCollector:
    """Read-only host observations. Implementations live outside this package."""

    def collect(self) -> Mapping[str, Observation]:
        raise NotImplementedError


class GuestCollector:
    """Read-only guest observations. Guest output is not proof of integrity."""

    def collect(self) -> Mapping[str, Observation]:
        raise NotImplementedError


class FixtureCollector:
    """Deterministic collector used by offline tests."""

    def __init__(self, observations: Mapping[str, Observation]):
        self._observations = dict(observations)

    def collect(self) -> Mapping[str, Observation]:
        return dict(self._observations)


@dataclass(frozen=True)
class VerificationResult:
    decision: TrustDecision
    log: EvidenceLog
    manifest: Manifest

    @property
    def state(self):
        return self.decision.state


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _valid_observation_timestamp(value: Any) -> bool:
    if type(value) is not str or not value:
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def _same(left: Any, right: Any) -> bool:
    return type(left) is type(right) and left == right


def _norm_mode(mode: Any) -> Optional[int]:
    if not isinstance(mode, str):
        return None
    try:
        return int(mode, 8)
    except ValueError:
        return None


def _serialisable(value: Any) -> bool:
    try:
        text = json.dumps(value, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError):
        return False
    return len(text.encode("utf-8")) <= MAX_OBSERVED_BYTES


def _eval_host_wsl_version(value: Any, manifest: Manifest):
    expected = manifest.data["platform"]["wsl_version"]
    return ("PASS" if _same(value, expected) else "FAIL"), expected


def _eval_distribution(value: Any, manifest: Manifest):
    expected = manifest.data["distribution"]
    ok = (isinstance(value, Mapping)
          and value.get("name") == expected["name"]
          and value.get("base_path") == expected["base_path"]
          and value.get("wsl_version") == expected["wsl_version"]
          and _is_int(value.get("wsl_version")))
    return ("PASS" if ok else "FAIL"), expected


def _eval_base_path(value: Any, manifest: Manifest):
    expected = manifest.data["distribution"]["base_path"]
    return ("PASS" if _same(value, expected) else "FAIL"), expected


def _eval_vhdx_present(value: Any, manifest: Manifest):
    expected = True
    return ("PASS" if value is True else "FAIL"), expected


def acl_is_restricted(entries: Any) -> bool:
    """True only for an effective ACL of Administrators and SYSTEM.

    Accepts either a list of entries (legacy) or a mapping::

        {"owner": "...", "entries": [{"identity": ..., "inherited": bool}, ...]}

    Every entry must name an allowed principal and must not be inherited. When
    an owner is declared it must be an allowed principal. A missing owner in
    the mapping form fails.
    """
    owner = None
    if isinstance(entries, Mapping):
        if "entries" not in entries:
            return False
        owner = entries.get("owner")
        if not isinstance(owner, str) or owner not in ACL_ALLOWED:
            return False
        entries = entries["entries"]
    if not isinstance(entries, list) or not entries:
        return False
    for entry in entries:
        if not isinstance(entry, Mapping):
            return False
        if entry.get("identity") not in ACL_ALLOWED:
            return False
        if entry.get("inherited") is True:
            return False
        if "deny" in entry and entry.get("deny") not in (False, None):
            return False
    return True


def _eval_vhdx_acl(value: Any, manifest: Manifest):
    expected = "effective ACL restricted to Administrators and SYSTEM"
    return ("PASS" if acl_is_restricted(value) else "FAIL"), expected


def _eval_staging(value: Any, manifest: Manifest):
    expected: List[str] = []
    ok = isinstance(value, list) and not value
    return ("PASS" if ok else "FAIL"), expected


def _eval_identity(value: Any, manifest: Manifest):
    expected = manifest.data["identity"]
    ok = (isinstance(value, Mapping)
          and value.get("user") == expected["user"]
          and _is_int(value.get("uid")) and value.get("uid") == expected["uid"]
          and _is_int(value.get("gid")) and value.get("gid") == expected["gid"])
    return ("PASS" if ok else "FAIL"), {"user": expected["user"],
                                        "uid": expected["uid"],
                                        "gid": expected["gid"]}


def _eval_groups(value: Any, manifest: Manifest):
    expected = sorted(manifest.data["identity"]["groups"])
    ok = (isinstance(value, list)
          and all(_is_int(item) for item in value)
          and sorted(value) == expected)
    return ("PASS" if ok else "FAIL"), expected


def _eval_sudo(value: Any, manifest: Manifest):
    expected = {"binary": False, "sudoers": False, "group_members": []}
    ok = (isinstance(value, Mapping)
          and value.get("binary") is False
          and value.get("sudoers") is False
          and isinstance(value.get("group_members"), list)
          and value.get("group_members") == [])
    return ("PASS" if ok else "FAIL"), expected


def _eval_wsl_config(value: Any, manifest: Manifest):
    cfg = manifest.data["wsl_config"]
    expected = {
        "interop_enabled": cfg["interop_enabled"],
        "automount_enabled": cfg["automount_enabled"],
        "generate_resolv_conf": cfg["generate_resolv_conf"],
        "default_user": cfg["default_user"],
    }
    if not isinstance(value, Mapping):
        return "FAIL", expected
    ok = all(value.get(key) == expected[key] for key in expected)
    if not all(isinstance(value.get(key), bool) for key in (
            "interop_enabled", "automount_enabled", "generate_resolv_conf")):
        ok = False
    boot_expected = cfg.get("boot_command_sha256")
    boot_observed = value.get("boot_command_sha256")
    if boot_expected is None:
        ok = ok and boot_observed in (None, "")
    else:
        ok = ok and boot_observed == boot_expected
    return ("PASS" if ok else "FAIL"), expected


def _eval_interop(value: Any, manifest: Manifest):
    """Configuration and registration are separate facts.

    A disabled configuration passes even while the VM-level registration is
    still present. The observed mapping keeps both facts for the report.
    """
    expected = {"config_enabled": False,
                "registration_note": "presence is reported, not removed"}
    ok = (isinstance(value, Mapping)
          and value.get("config_enabled") is False
          and value.get("registration") in ("enabled", "absent"))
    return ("PASS" if ok else "FAIL"), expected


def _eval_mounts(value: Any, manifest: Manifest):
    forbidden = manifest.data["mounts"]["forbidden_paths"]
    allowed = manifest.data["mounts"]["allowed_paths"]
    expected = {"forbidden_present": [], "not_allowed": []}
    if not isinstance(value, list) or not all(isinstance(p, str) for p in value):
        return "FAIL", expected
    present = [path for path in forbidden if path in value]
    # Deny by default: an empty allowlist permits no observed mount.
    not_allowed = [path for path in value if path not in allowed]
    ok = not present and not not_allowed
    return ("PASS" if ok else "FAIL"), expected


def _eval_devices(value: Any, manifest: Manifest):
    expected = manifest.data["devices"]
    if not isinstance(value, Mapping):
        return "FAIL", expected
    extra = set(value) - set(expected)
    if extra:
        return "FAIL", expected
    for path, spec in expected.items():
        if spec.get("must_be_absent"):
            if path in value:
                return "FAIL", expected
            continue
        observed = value.get(path)
        if not isinstance(observed, Mapping):
            return "FAIL", expected
        if set(observed) - {"mode", "owner"}:
            return "FAIL", expected
        if _norm_mode(observed.get("mode")) != _norm_mode(spec.get("mode")):
            return "FAIL", expected
        if observed.get("owner") != spec.get("owner"):
            return "FAIL", expected
    return "PASS", expected


def network_is_isolated(value: Any) -> bool:
    """True only for mode none with zero default routes."""
    return (isinstance(value, Mapping)
            and value.get("mode") == "none"
            and _is_int(value.get("default_routes"))
            and value.get("default_routes") == 0)


def _eval_network(value: Any, manifest: Manifest):
    net = manifest.data["network"]
    expected = {"mode": net["mode"],
                "max_default_routes": net["max_default_routes"]}
    if not isinstance(value, Mapping):
        return "FAIL", expected
    routes = value.get("default_routes")
    ok = (value.get("mode") == net["mode"]
          and _is_int(routes)
          and 0 <= routes <= net["max_default_routes"])
    if net["mode"] == "none":
        ok = ok and network_is_isolated(value)
    return ("PASS" if ok else "FAIL"), expected


def _eval_resolver(value: Any, manifest: Manifest):
    expected = {"present": manifest.data["network"]["resolver_present"]}
    if not isinstance(value, Mapping):
        return "FAIL", expected
    ok = value.get("present") is expected["present"]
    return ("PASS" if ok else "FAIL"), expected


def _eval_processes(value: Any, manifest: Manifest):
    policy = manifest.data["process_policy"]
    expected = {"max_processes": policy["max_processes"],
                "max_listeners": policy["max_listeners"]}
    if not isinstance(value, Mapping):
        return "FAIL", expected
    processes = value.get("processes")
    listeners = value.get("listeners")
    ok = (_is_int(processes) and _is_int(listeners)
          and 0 <= processes <= expected["max_processes"]
          and 0 <= listeners <= expected["max_listeners"])
    return ("PASS" if ok else "FAIL"), expected


def _eval_writables(value: Any, manifest: Manifest):
    allowed = set(manifest.data["mounts"]["writable_paths"])
    expected = sorted(allowed)
    ok = (isinstance(value, list)
          and all(isinstance(p, str) for p in value)
          and set(value) <= allowed)
    return ("PASS" if ok else "FAIL"), expected


EVALUATORS = {
    "host.wsl_version": _eval_host_wsl_version,
    "host.distribution": _eval_distribution,
    "host.base_path": _eval_base_path,
    "host.vhdx_present": _eval_vhdx_present,
    "host.vhdx_acl": _eval_vhdx_acl,
    "host.staging_leftovers": _eval_staging,
    "guest.identity": _eval_identity,
    "guest.groups": _eval_groups,
    "guest.sudo": _eval_sudo,
    "guest.wsl_config": _eval_wsl_config,
    "guest.interop": _eval_interop,
    "guest.mounts": _eval_mounts,
    "guest.devices": _eval_devices,
    "guest.network": _eval_network,
    "guest.resolver": _eval_resolver,
    "guest.processes": _eval_processes,
    "guest.writables": _eval_writables,
}

EPOCH = "1970-01-01T00:00:00Z"


def _derived_integrity(manifest: Manifest) -> Tuple[str, Any]:
    return ("PASS" if manifest.hash_matches() else "FAIL",
            manifest.computed_sha256)


class EnvironmentVerifier:
    """Evaluate a manifest against injected, read-only collectors."""

    def __init__(self, manifest: Manifest,
                 host: HostCollector, guest: GuestCollector,
                 approval: Optional[object] = None,
                 now: Optional[datetime] = None, *,
                 trust_store=None,
                 issuer: Optional[ProvenanceIssuer] = None,
                 allow_unauthenticated: bool = False,
                 synthetic: bool = True):
        if synthetic is not True:
            raise ValueError(
                "non-synthetic verification is disabled: no independent "
                "collector or trust anchor exists")
        if allow_unauthenticated:
            raise ValueError(
                "unauthenticated observations are never accepted")
        if not isinstance(manifest, Manifest):
            raise TypeError("manifest must be a Manifest")
        self.manifest = manifest
        self.host = host
        self.guest = guest
        self.approval = approval
        self.now = now
        self.trust_store = trust_store
        self.issuer = issuer if issuer is not None else ProvenanceIssuer(
            synthetic=True)
        # Exact concrete type: reject duck-typed or subclassed issuers whose
        # authentic() method could manufacture authenticated-looking channels.
        if type(self.issuer) is not ProvenanceIssuer:
            raise TypeError(
                "issuer must be a concrete ProvenanceIssuer")
        if self.issuer.synthetic is not True:
            raise ValueError("only synthetic provenance issuers are supported")
        self.allow_unauthenticated = False
        self.synthetic = True

    def _collect(self, collector) -> Tuple[Dict[str, Observation], Optional[str]]:
        try:
            observations = collector.collect()
        except Exception as exc:  # collector failure is UNKNOWN, never PASS
            return {}, f"missing:collector-error:{type(exc).__name__}"
        if not isinstance(observations, Mapping):
            return {}, "missing:collector-returned-non-mapping"
        try:
            return dict(observations), None
        except Exception as exc:
            return {}, f"missing:collector-mapping-error:{type(exc).__name__}"

    def _channels(self, category: str) -> Tuple[str, Channel]:
        kind = "host" if category == "host" else "guest"
        return kind, self.issuer.channel_for(kind)

    def verify(self) -> VerificationResult:
        host_obs, host_error = self._collect(self.host)
        guest_obs, guest_error = self._collect(self.guest)
        log = EvidenceLog()
        baseline_id = self.manifest.baseline_id
        baseline_sha = self.manifest.computed_sha256
        approval_id = getattr(self.approval, "approval_id", None)
        run_nonce = getattr(self.approval, "run_nonce", None)

        for check in self.manifest.checks:
            check_id = check["id"]
            category = check["category"]
            mandatory = check["mandatory"]

            if category == "cross":
                result, expected = _derived_integrity(self.manifest)
                log._append_verified(_VERIFIER_CAPABILITY, 
                    check_id, "derived", mandatory, result,
                    self.manifest.computed_sha256, expected,
                    "derived:manifest-self-check", EPOCH,
                    baseline_id, baseline_sha, approval_id,
                    run_nonce=run_nonce, producer="derived",
                    channel_authenticated=False)
                continue

            observations = host_obs if category == "host" else guest_obs
            side_error = host_error if category == "host" else guest_error
            observation = observations.get(check_id)
            kind, channel = self._channels(category)

            if side_error is not None:
                log._append_verified(_VERIFIER_CAPABILITY, 
                    check_id, "missing", mandatory, "UNKNOWN", None,
                    "observation", side_error, EPOCH,
                    baseline_id, baseline_sha, approval_id,
                    run_nonce=run_nonce, producer="missing",
                    channel_authenticated=False)
                continue
            if observation is None:
                log._append_verified(_VERIFIER_CAPABILITY, 
                    check_id, "missing", mandatory, "UNKNOWN", None,
                    "observation", "missing:no-observation", EPOCH,
                    baseline_id, baseline_sha, approval_id,
                    run_nonce=run_nonce, producer="missing",
                    channel_authenticated=False)
                continue
            if type(observation) is not Observation:
                log._append_verified(_VERIFIER_CAPABILITY, 
                    check_id, "missing", mandatory, "UNKNOWN", None,
                    "Observation object", "missing:invalid-observation-object",
                    EPOCH, baseline_id, baseline_sha, approval_id,
                    run_nonce=run_nonce, producer="missing",
                    channel_authenticated=False)
                continue
            if not _valid_observation_timestamp(observation.collected_at):
                log._append_verified(_VERIFIER_CAPABILITY, 
                    check_id, "missing", mandatory, "UNKNOWN", None,
                    "timezone-aware ISO timestamp",
                    "missing:invalid-observation-timestamp", EPOCH,
                    baseline_id, baseline_sha, approval_id,
                    run_nonce=run_nonce, producer="missing",
                    channel_authenticated=False)
                continue

            collected_at = observation.collected_at
            authenticated = self.issuer.authentic(kind, observation.channel)

            if not authenticated:
                log._append_verified(_VERIFIER_CAPABILITY, 
                    check_id, "derived", mandatory, "FAIL",
                    {"reason": "observation is not channel-authenticated"},
                    "channel-authenticated observation",
                    "derived:provenance-unauthenticated", collected_at,
                    baseline_id, baseline_sha, approval_id,
                    run_nonce=run_nonce, producer=kind,
                    channel_authenticated=False)
                continue
            if observation.channel is not channel:
                log._append_verified(_VERIFIER_CAPABILITY, 
                    check_id, "derived", mandatory, "FAIL",
                    {"reason": "observation used the wrong channel"},
                    "channel-authenticated observation",
                    "derived:provenance-mismatch", collected_at,
                    baseline_id, baseline_sha, approval_id,
                    run_nonce=run_nonce, producer=kind,
                    channel_authenticated=False)
                continue

            value = observation.value
            if not _serialisable(value):
                log._append_verified(_VERIFIER_CAPABILITY, 
                    check_id, "missing", mandatory, "UNKNOWN",
                    None, "serialisable observation",
                    "missing:unserialisable-observation", collected_at,
                    baseline_id, baseline_sha, approval_id,
                    run_nonce=run_nonce, producer="missing",
                    channel_authenticated=False)
                continue

            evaluator = EVALUATORS.get(check_id)
            if evaluator is None:
                log._append_verified(_VERIFIER_CAPABILITY, 
                    check_id, "missing", mandatory, "UNKNOWN",
                    value, "known evaluator",
                    "missing:no-evaluator", collected_at,
                    baseline_id, baseline_sha, approval_id,
                    run_nonce=run_nonce, producer="missing",
                    channel_authenticated=False)
                continue
            try:
                result, expected = evaluator(value, self.manifest)
            except Exception:
                result, expected = "UNKNOWN", "evaluator error"
            log._append_verified(_VERIFIER_CAPABILITY, 
                check_id, category, mandatory, result, value, expected,
                observation.source if isinstance(observation.source, str)
                else f"{kind}:unspecified",
                collected_at, baseline_id, baseline_sha, approval_id,
                run_nonce=run_nonce, producer=kind,
                channel_authenticated=True)

        decision = decide(log, self.manifest, self.approval, self.now,
                          trust_store=self.trust_store, synthetic=True)
        log.seal()
        return VerificationResult(decision=decision, log=log,
                                  manifest=self.manifest)
