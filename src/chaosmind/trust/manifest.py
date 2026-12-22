"""Versioned security manifest: validation, canonical form and hashing.

Design rules enforced here:

- A manifest is schema-validated before use. Unknown keys are rejected so a
  typo cannot silently disable a control.
- Canonical JSON is defined before hashing (sorted keys, no spaces, UTF-8).
- The self-hash excludes its own field, so there is no circular calculation.
- Integrity (the bytes match the declared hash) is separate from approval
  (a named human accepted this exact hash). A self-consistent manifest is not
  an approved manifest.
- A guest copy is never more authoritative than the repository or host copy,
  even when the bytes are identical.

This module does not read or write the guest, the host, or the network.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Tuple

from chaosmind.analysis.safety import (
    MAX_FILE_BYTES, MAX_JSON_DEPTH, json_depth, load_source,
)

SCHEMA_VERSION = 1
HASH_ALGORITHM = "sha256"
HEX64 = re.compile(r"^[0-9a-f]{64}$")
BASELINE_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")
CHECK_CATEGORIES = ("host", "guest", "cross")
CHECK_RESULTS = ("PASS", "FAIL", "UNKNOWN")

_TOP_KEYS = {
    "schema_version", "baseline_id", "baseline_version", "created_at",
    "platform", "identity",
    "distribution", "wsl_config", "devices", "mounts", "network",
    "process_policy", "checks", "accepted_risks", "bootstrap", "approval",
    "manifest_sha256",
}
_PLATFORM_KEYS = {"wsl_version", "distro", "kernel", "version_2_only"}
_IDENTITY_KEYS = {"user", "uid", "gid", "groups", "password_locked",
                  "sudo_absent"}
_WSLCONFIG_KEYS = {"interop_enabled", "automount_enabled",
                   "generate_resolv_conf", "default_user",
                   "boot_command_sha256"}
_MOUNT_KEYS = {"forbidden_paths", "allowed_paths", "writable_paths"}
_DISTRIBUTION_KEYS = {"name", "base_path", "wsl_version"}
_NETWORK_KEYS = {"mode", "max_default_routes", "resolver_present"}
_PROCESS_KEYS = {"max_processes", "max_listeners"}
_CHECK_KEYS = {"id", "category", "mandatory", "description"}
_RISK_KEYS = {"id", "description"}
_BOOTSTRAP_KEYS = {"script_path", "script_sha256"}
_APPROVAL_KEYS = {"approval_id", "baseline_id", "manifest_sha256",
                  "approved_by", "approved_at", "expires_at"}


class ManifestError(ValueError):
    """Raised when a manifest is malformed, ambiguous or self-inconsistent."""


def canonical_json(obj: Any) -> str:
    """Return the single canonical JSON form used for hashing and storage."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute_manifest_sha256(data: Mapping[str, Any]) -> str:
    """Hash a manifest without its own hash field (no circular dependency)."""
    body = {k: v for k, v in data.items() if k != "manifest_sha256"}
    return _sha256(canonical_json(body))


def _err(errors: List[str], message: str) -> None:
    errors.append(message)


def _require_mapping(value: Any, name: str, keys: set,
                     errors: List[str]) -> Optional[Mapping[str, Any]]:
    if not isinstance(value, Mapping):
        _err(errors, f"{name} must be an object")
        return None
    extra = set(value) - keys
    if extra:
        _err(errors, f"{name} has unknown keys: {sorted(extra)}")
    missing = keys - set(value)
    if missing:
        _err(errors, f"{name} is missing keys: {sorted(missing)}")
    return value


def _valid_iso_timestamp(value: Any) -> bool:
    if type(value) is not str or not value:
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def _require_str(value: Any, name: str, errors: List[str],
                 pattern: Optional[re.Pattern] = None) -> None:
    if type(value) is not str or not value.strip():
        _err(errors, f"{name} must be a non-empty plain string")
    elif pattern is not None and not pattern.match(value):
        _err(errors, f"{name} has an invalid format")


def _require_bool(value: Any, name: str, errors: List[str]) -> None:
    if not isinstance(value, bool):
        _err(errors, f"{name} must be a boolean")


def _require_int(value: Any, name: str, errors: List[str],
                 minimum: int = 0) -> None:
    if not isinstance(value, int) or isinstance(value, bool):
        _err(errors, f"{name} must be an integer")
    elif value < minimum:
        _err(errors, f"{name} must be >= {minimum}")


def _require_str_list(value: Any, name: str, errors: List[str]) -> None:
    if not isinstance(value, list) or not all(type(v) is str for v in value):
        _err(errors, f"{name} must be a list of strings")


def _validate_manifest(body: Mapping[str, Any]) -> List[str]:
    errors: List[str] = []
    _require_mapping(body, "manifest", _TOP_KEYS, errors)

    _require_int(body.get("schema_version"), "schema_version", errors, 1)
    if body.get("schema_version") != SCHEMA_VERSION:
        _err(errors, "unsupported schema_version")
    _require_str(body.get("baseline_id"), "baseline_id", errors, BASELINE_ID)
    _require_int(body.get("baseline_version"), "baseline_version", errors, 1)

    created = body.get("created_at")
    _require_str(created, "created_at", errors)
    if isinstance(created, str) and not _valid_iso_timestamp(created):
        _err(errors, "created_at must be a timezone-aware ISO-8601 timestamp")

    platform = _require_mapping(body.get("platform"), "platform",
                                _PLATFORM_KEYS, errors)
    if platform is not None:
        _require_str(platform.get("wsl_version"), "platform.wsl_version",
                     errors)
        _require_str(platform.get("distro"), "platform.distro", errors)
        _require_str(platform.get("kernel"), "platform.kernel", errors)
        _require_bool(platform.get("version_2_only"),
                      "platform.version_2_only", errors)

    identity = _require_mapping(body.get("identity"), "identity",
                                _IDENTITY_KEYS, errors)
    if identity is not None:
        _require_str(identity.get("user"), "identity.user", errors)
        _require_int(identity.get("uid"), "identity.uid", errors, 1)
        _require_int(identity.get("gid"), "identity.gid", errors, 1)
        groups = identity.get("groups")
        if not isinstance(groups, list) or not groups:
            _err(errors, "identity.groups must be a non-empty list")
        elif not all(isinstance(g, int) and not isinstance(g, bool) for g in groups):
            _err(errors, "identity.groups must contain integers")
        elif 0 in groups:
            _err(errors, "identity.groups must not contain root (0)")
        elif identity.get("gid") not in groups:
            _err(errors, "identity.gid must be one of identity.groups")
        _require_bool(identity.get("password_locked"),
                      "identity.password_locked", errors)
        _require_bool(identity.get("sudo_absent"), "identity.sudo_absent",
                      errors)

    distribution = _require_mapping(body.get("distribution"),
                                    "distribution", _DISTRIBUTION_KEYS, errors)
    if distribution is not None:
        _require_str(distribution.get("name"), "distribution.name", errors)
        base_path = distribution.get("base_path")
        _require_str(base_path, "distribution.base_path", errors)
        if isinstance(base_path, str) and not re.match(r"^[A-Za-z]:\\",
                                                       base_path):
            _err(errors, "distribution.base_path must be an absolute Windows path")
        wsl_version = distribution.get("wsl_version")
        _require_int(wsl_version, "distribution.wsl_version", errors, 1)
        if wsl_version != 2:
            _err(errors, "distribution.wsl_version must be 2")

    wsl_config = _require_mapping(body.get("wsl_config"), "wsl_config",
                                  _WSLCONFIG_KEYS, errors)
    if wsl_config is not None:
        for key in ("interop_enabled", "automount_enabled",
                    "generate_resolv_conf"):
            _require_bool(wsl_config.get(key), f"wsl_config.{key}", errors)
        if wsl_config.get("interop_enabled") is not False:
            _err(errors, "wsl_config.interop_enabled must be false")
        if wsl_config.get("automount_enabled") is not False:
            _err(errors, "wsl_config.automount_enabled must be false")
        _require_str(wsl_config.get("default_user"),
                     "wsl_config.default_user", errors)
        boot = wsl_config.get("boot_command_sha256")
        if not isinstance(boot, (str, type(None))):
            _err(errors, "wsl_config.boot_command_sha256 must be a string or null")

    devices = body.get("devices")
    if not isinstance(devices, Mapping) or not devices:
        _err(errors, "devices must be a non-empty object")
    else:
        for path, spec in devices.items():
            if not isinstance(path, str) or not path.startswith("/dev/"):
                _err(errors, f"devices key is not an absolute /dev path: {path!r}")
            if not isinstance(spec, Mapping):
                _err(errors, f"devices[{path}] must be an object")
                continue
            extra = set(spec) - {"mode", "owner", "must_be_absent"}
            if extra:
                _err(errors, f"devices[{path}] has unknown keys: {sorted(extra)}")
            if spec.get("must_be_absent") is True:
                continue
            mode = spec.get("mode")
            if not isinstance(mode, str) or not re.match(r"^0?[0-7]{3,4}$", mode):
                _err(errors, f"devices[{path}].mode must be an octal string")
            _require_str(spec.get("owner"), f"devices[{path}].owner", errors)

    mounts = _require_mapping(body.get("mounts"), "mounts", _MOUNT_KEYS, errors)
    if mounts is not None:
        _require_str_list(mounts.get("forbidden_paths"),
                          "mounts.forbidden_paths", errors)
        _require_str_list(mounts.get("allowed_paths"),
                          "mounts.allowed_paths", errors)
        _require_str_list(mounts.get("writable_paths"),
                          "mounts.writable_paths", errors)

    network = _require_mapping(body.get("network"), "network",
                               _NETWORK_KEYS, errors)
    if network is not None:
        if network.get("mode") not in ("none", "nat"):
            _err(errors, "network.mode must be 'none' or 'nat'")
        _require_int(network.get("max_default_routes"),
                     "network.max_default_routes", errors)
        _require_bool(network.get("resolver_present"),
                      "network.resolver_present", errors)

    processes = _require_mapping(body.get("process_policy"), "process_policy",
                                 _PROCESS_KEYS, errors)
    if processes is not None:
        _require_int(processes.get("max_processes"),
                     "process_policy.max_processes", errors, 1)
        _require_int(processes.get("max_listeners"),
                     "process_policy.max_listeners", errors)

    checks = body.get("checks")
    if not isinstance(checks, list) or not checks:
        _err(errors, "checks must be a non-empty list")
    else:
        seen = set()
        host_seen = guest_seen = False
        for index, check in enumerate(checks):
            label = f"checks[{index}]"
            if not isinstance(check, Mapping):
                _err(errors, f"{label} must be an object")
                continue
            _require_mapping(check, label, _CHECK_KEYS, errors)
            check_id = check.get("id")
            _require_str(check_id, f"{label}.id", errors)
            if isinstance(check_id, str):
                if check_id in seen:
                    _err(errors, f"duplicate check id: {check_id}")
                seen.add(check_id)
            category = check.get("category")
            if category not in CHECK_CATEGORIES:
                _err(errors, f"{label}.category must be one of {CHECK_CATEGORIES}")
            else:
                host_seen = host_seen or category == "host"
                guest_seen = guest_seen or category == "guest"
            _require_bool(check.get("mandatory"), f"{label}.mandatory", errors)
            _require_str(check.get("description"), f"{label}.description",
                         errors)
        if not host_seen:
            _err(errors, "checks must include at least one host check")
        if not guest_seen:
            _err(errors, "checks must include at least one guest check")

    risks = body.get("accepted_risks")
    if not isinstance(risks, list):
        _err(errors, "accepted_risks must be a list")
    else:
        for index, risk in enumerate(risks):
            label = f"accepted_risks[{index}]"
            if not isinstance(risk, Mapping):
                _err(errors, f"{label} must be an object")
                continue
            _require_mapping(risk, label, _RISK_KEYS, errors)
            _require_str(risk.get("id"), f"{label}.id", errors)
            _require_str(risk.get("description"), f"{label}.description",
                         errors)

    bootstrap = _require_mapping(body.get("bootstrap"), "bootstrap",
                                 _BOOTSTRAP_KEYS, errors)
    if bootstrap is not None:
        _require_str(bootstrap.get("script_path"), "bootstrap.script_path",
                     errors)
        _require_str(bootstrap.get("script_sha256"),
                     "bootstrap.script_sha256", errors, HEX64)

    approval = body.get("approval")
    if approval is not None:
        # Approvals are signed envelopes kept outside the manifest. An
        # embedded object would be unsigned and must never be accepted.
        _err(errors, "manifest.approval must be null; use a signed approval")

    declared = body.get("manifest_sha256")
    _require_str(declared, "manifest_sha256", errors, HEX64)

    return errors


def _validate_approval(approval: Any, errors: List[str]) -> None:
    if not isinstance(approval, Mapping):
        _err(errors, "approval must be an object or null")
        return
    _require_mapping(approval, "approval", _APPROVAL_KEYS, errors)
    for key in ("approval_id", "baseline_id", "approved_by", "approved_at"):
        _require_str(approval.get(key), f"approval.{key}", errors)
    _require_str(approval.get("manifest_sha256"), "approval.manifest_sha256",
                 errors, HEX64)
    expires = approval.get("expires_at")
    if expires is not None:
        _require_str(expires, "approval.expires_at", errors)
        if isinstance(expires, str) and not _valid_iso_timestamp(expires):
            _err(errors, "approval.expires_at must be a timezone-aware ISO-8601 timestamp")


class Manifest:
    """A validated manifest and its declared-versus-computed hash."""

    def __init__(self, data: Mapping[str, Any]):
        errors = _validate_manifest(data)
        if errors:
            raise ManifestError("; ".join(errors))
        self._data: Dict[str, Any] = json.loads(canonical_json(dict(data)))
        self.declared_sha256: str = self._data["manifest_sha256"]

    @property
    def data(self) -> Dict[str, Any]:
        return json.loads(canonical_json(self._data))

    @property
    def baseline_id(self) -> str:
        return self._data["baseline_id"]

    @property
    def baseline_version(self) -> int:
        return self._data["baseline_version"]

    @property
    def computed_sha256(self) -> str:
        # Always recompute from the current canonical content.
        return compute_manifest_sha256(self._data)

    @property
    def checks(self) -> Tuple[Mapping[str, Any], ...]:
        # Defensive copies: callers cannot mutate internal manifest state.
        return tuple(json.loads(canonical_json(check))
                     for check in self._data["checks"])

    @property
    def requires_approval(self) -> bool:
        return self._data["approval"] is None

    def hash_matches(self) -> bool:
        return self.declared_sha256 == compute_manifest_sha256(self._data)

    def to_canonical(self) -> str:
        return canonical_json(self._data)

    def __repr__(self) -> str:
        return (f"Manifest({self.baseline_id!r}, "
                f"hash_matches={self.hash_matches()})")


@dataclass(frozen=True)
class Approval:
    approval_id: str
    baseline_id: str
    manifest_sha256: str
    approved_by: str
    approved_at: str
    expires_at: Optional[str] = None

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any]) -> "Approval":
        errors: List[str] = []
        _validate_approval(mapping, errors)
        if errors:
            raise ManifestError("; ".join(errors))
        return cls(
            approval_id=mapping["approval_id"],
            baseline_id=mapping["baseline_id"],
            manifest_sha256=mapping["manifest_sha256"],
            approved_by=mapping["approved_by"],
            approved_at=mapping["approved_at"],
            expires_at=mapping.get("expires_at"),
        )

    def to_mapping(self) -> Dict[str, Any]:
        out = {
            "approval_id": self.approval_id,
            "baseline_id": self.baseline_id,
            "manifest_sha256": self.manifest_sha256,
            "approved_by": self.approved_by,
            "approved_at": self.approved_at,
        }
        if self.expires_at is not None:
            out["expires_at"] = self.expires_at
        return out


def approval_state(approval: Optional[Approval], manifest: Manifest,
                   now: Optional[datetime] = None) -> str:
    """Return valid, missing, mismatch or expired.

    Integrity and authenticity are deliberately separate: a manifest can be
    perfectly self-consistent and still have no valid human approval.
    """
    if approval is None:
        return "missing"
    if (approval.baseline_id != manifest.baseline_id
            or approval.manifest_sha256 != manifest.computed_sha256
            or approval.manifest_sha256 != manifest.declared_sha256):
        return "mismatch"
    if approval.expires_at is not None:
        if now is not None and (not isinstance(now, datetime)
                                or now.tzinfo is None):
            return "invalid"
        current = now if now is not None else datetime.now(timezone.utc)
        try:
            expiry = datetime.fromisoformat(
                approval.expires_at.replace("Z", "+00:00"))
        except ValueError:
            return "expired"
        if expiry.tzinfo is None:
            return "expired"
        if current >= expiry:
            return "expired"
    return "valid"


def _reject_duplicate_keys(pairs):
    seen = set()
    for key, _ in pairs:
        if key in seen:
            raise ManifestError(f"duplicate JSON key: {key}")
        seen.add(key)
    return dict(pairs)


def parse_manifest(raw: Mapping[str, Any]) -> Manifest:
    """Validate a mapping and return a Manifest (hash mismatch is reported)."""
    if not isinstance(raw, Mapping):
        raise ManifestError("manifest must be an object")
    return Manifest(raw)


def load_manifest(path: str) -> Manifest:
    """Read a manifest file. Read-only; rejects duplicate keys and bad JSON."""
    try:
        read = load_source(
            os.path.dirname(path) or ".", os.path.basename(path),
            max_bytes=MAX_FILE_BYTES,
        )
    except (OSError, ValueError, TypeError) as exc:
        raise ManifestError(f"cannot read manifest: {exc}") from exc
    if read.status != "ok":
        raise ManifestError(
            f"cannot read manifest: {read.status}: {read.message}")
    if read.text is None:
        raise ManifestError("manifest is empty")
    try:
        raw = json.loads(read.text, object_pairs_hook=_reject_duplicate_keys)
    except ManifestError:
        raise
    except json.JSONDecodeError as exc:
        raise ManifestError(f"invalid JSON: {exc}") from exc
    except (TypeError, ValueError) as exc:
        raise ManifestError(f"invalid manifest JSON: {exc}") from exc
    if json_depth(raw) > MAX_JSON_DEPTH:
        raise ManifestError(
            f"manifest JSON exceeds maximum depth {MAX_JSON_DEPTH}")
    return parse_manifest(raw)
