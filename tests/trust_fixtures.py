"""Shared synthetic fixtures for the trust tests.

All values are invented for offline testing. They do not describe the real
machine and no collector touches WSL, Windows or the network.

The signing seed below is a public test constant. It is not a secret and must
never be used outside tests.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Mapping, Optional

from chaosmind.trust import ed25519
from chaosmind.trust.approval import PAYLOAD_KEYS, SignedApproval
from chaosmind.trust.authorization import AuthorizationGate
from chaosmind.trust.decision import decide
from chaosmind.trust.manifest import (
    compute_manifest_sha256,
    canonical_json,
    parse_manifest,
)
from chaosmind.trust.provenance import ProvenanceIssuer
from chaosmind.trust.truststore import TrustStore
from chaosmind.trust.verifier import Observation

TEST_SEED = bytes(range(32))
TEST_PUBLIC = ed25519.public_key(TEST_SEED)
TEST_KEY_ID = ed25519.key_id(TEST_PUBLIC)
RUN_NONCE = "ab" * 16

# Approval times are relative to the clock at import, so the fixture cannot
# expire as the calendar advances.
_FIXTURE_NOW = datetime.now(timezone.utc)
APPROVAL_APPROVED_AT = (_FIXTURE_NOW - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
APPROVAL_EXPIRES_AT = (_FIXTURE_NOW + timedelta(days=6)).strftime("%Y-%m-%dT%H:%M:%SZ")

CHECK_SPECS = [
    ("host.wsl_version", "host", True),
    ("host.distribution", "host", True),
    ("host.base_path", "host", True),
    ("host.vhdx_present", "host", True),
    ("host.vhdx_acl", "host", True),
    ("host.staging_leftovers", "host", False),
    ("guest.identity", "guest", True),
    ("guest.groups", "guest", True),
    ("guest.sudo", "guest", True),
    ("guest.wsl_config", "guest", True),
    ("guest.interop", "guest", True),
    ("guest.mounts", "guest", True),
    ("guest.devices", "guest", True),
    ("guest.network", "guest", True),
    ("guest.resolver", "guest", False),
    ("guest.processes", "guest", True),
    ("guest.writables", "guest", True),
    ("cross.manifest_integrity", "cross", True),
]


def trust_store_mapping(min_versions: Optional[Dict[str, int]] = None) -> dict:
    return {
        "schema_version": 1,
        "keys": [{
            "key_id": TEST_KEY_ID,
            "public_key": TEST_PUBLIC.hex(),
            "status": "active",
            "not_before": "2020-01-01T00:00:00Z",
            "not_after": None,
        }],
        "min_baseline_version": min_versions or {},
    }


def test_trust_store(min_versions: Optional[Dict[str, int]] = None) -> TrustStore:
    return TrustStore.from_mapping(trust_store_mapping(min_versions))


TEST_STORE = test_trust_store()


def manifest_dict() -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "baseline_id": "wsl-exec-test-1",
        "baseline_version": 1,
        "created_at": "2026-12-14T00:00:00Z",
        "platform": {
            "wsl_version": "3.0.5.0",
            "distro": "Ubuntu 24.04.3 LTS",
            "kernel": "6.18.58.1-microsoft-standard-WSL2",
            "version_2_only": True,
        },
        "identity": {
            "user": "chaosmind-exec",
            "uid": 1000,
            "gid": 1000,
            "groups": [1000],
            "password_locked": True,
            "sudo_absent": True,
        },
        "distribution": {
            "name": "chaosmind-exec",
            "base_path": "C:\\WSL\\chaosmind-exec",
            "wsl_version": 2,
        },
        "wsl_config": {
            "interop_enabled": False,
            "automount_enabled": False,
            "generate_resolv_conf": False,
            "default_user": "chaosmind-exec",
            "boot_command_sha256": None,
        },
        "devices": {
            "/dev/fuse": {"mode": "600", "owner": "root:root"},
            "/dev/dxg": {"mode": "600", "owner": "root:root"},
            "/dev/dri/card0": {"mode": "600", "owner": "root:root"},
            "/dev/kvm": {"must_be_absent": True},
        },
        "mounts": {
            "forbidden_paths": ["/mnt/c", "/var/run/docker.sock"],
            "allowed_paths": [],
            "writable_paths": ["/tmp", "/var/tmp", "/dev/shm", "/run/lock",
                               "/home/chaosmind-exec"],
        },
        "network": {"mode": "none", "max_default_routes": 0,
                    "resolver_present": False},
        "process_policy": {"max_processes": 8, "max_listeners": 0},
        "checks": [{"id": check_id, "category": category,
                    "mandatory": mandatory, "description": check_id}
                   for check_id, category, mandatory in CHECK_SPECS],
        "accepted_risks": [],
        "bootstrap": {
            "script_path": "security/baseline/v1/bootstrap.sh",
            "script_sha256": "a" * 64,
        },
        "approval": None,
    }


def make_manifest(**overrides):
    body = manifest_dict()
    body.update(overrides)
    body.pop("manifest_sha256", None)
    body["manifest_sha256"] = compute_manifest_sha256(body)
    return parse_manifest(body)


def _signed(payload: dict) -> SignedApproval:
    signed = {name: payload[name] for name in PAYLOAD_KEYS}
    signature = ed25519.sign(TEST_SEED,
                             canonical_json(signed).encode("utf-8"))
    return SignedApproval.from_mapping({**payload, "signature": signature.hex()})


def make_approval(manifest, **overrides) -> SignedApproval:
    payload = {
        "approval_id": "approval-test-1",
        "baseline_id": manifest.baseline_id,
        "baseline_version": manifest.baseline_version,
        "manifest_sha256": manifest.computed_sha256,
        "approved_by": "human:test",
        "approved_at": APPROVAL_APPROVED_AT,
        "expires_at": APPROVAL_EXPIRES_AT,
        "run_nonce": RUN_NONCE,
        "key_id": TEST_KEY_ID,
    }
    payload.update(overrides)
    return _signed(payload)


def decide_with_store(log, manifest, approval=None, now=None):
    """Decision with the pinned test store, for the legacy test call shape."""
    return decide(log, manifest, approval, now, trust_store=TEST_STORE)


def gate() -> AuthorizationGate:
    return AuthorizationGate(TEST_STORE)


def issuer() -> ProvenanceIssuer:
    return ProvenanceIssuer()


def bind(observations: Mapping[str, Observation],
         channel_issuer: ProvenanceIssuer, kind: str) -> Dict[str, Observation]:
    """Attach the issuer's channel to every observation for that side."""
    channel = channel_issuer.channel_for(kind)
    bound = {}
    for check_id, observation in observations.items():
        if isinstance(observation, Observation):
            bound[check_id] = Observation(observation.value,
                                          observation.source,
                                          observation.collected_at,
                                          channel)
        else:
            bound[check_id] = observation
    return bound


def host_observations(**overrides) -> Dict[str, Observation]:
    values = {
        "host.wsl_version": "3.0.5.0",
        "host.distribution": {"name": "chaosmind-exec",
                              "base_path": "C:\\WSL\\chaosmind-exec",
                              "wsl_version": 2},
        "host.base_path": "C:\\WSL\\chaosmind-exec",
        "host.vhdx_present": True,
        "host.vhdx_acl": [{"identity": "BUILTIN\\Administrators"},
                          {"identity": "NT AUTHORITY\\SYSTEM"}],
        "host.staging_leftovers": [],
    }
    return _observations(values, "host:fixture", overrides)


def guest_observations(**overrides) -> Dict[str, Observation]:
    values = {
        "guest.identity": {"user": "chaosmind-exec", "uid": 1000,
                           "gid": 1000},
        "guest.groups": [1000],
        "guest.sudo": {"binary": False, "sudoers": False,
                       "group_members": []},
        "guest.wsl_config": {
            "interop_enabled": False,
            "automount_enabled": False,
            "generate_resolv_conf": False,
            "default_user": "chaosmind-exec",
            "boot_command_sha256": None,
        },
        "guest.interop": {"config_enabled": False,
                          "registration": "enabled"},
        "guest.mounts": [],
        "guest.devices": {
            "/dev/fuse": {"mode": "600", "owner": "root:root"},
            "/dev/dxg": {"mode": "600", "owner": "root:root"},
            "/dev/dri/card0": {"mode": "600", "owner": "root:root"},
        },
        "guest.network": {"mode": "none", "default_routes": 0},
        "guest.resolver": {"present": False},
        "guest.processes": {"processes": 4, "listeners": 0},
        "guest.writables": ["/tmp", "/var/tmp", "/dev/shm", "/run/lock",
                            "/home/chaosmind-exec"],
    }
    return _observations(values, "guest:fixture", overrides)


def _observations(values, source, overrides):
    out = {}
    for check_id, value in values.items():
        if check_id in overrides:
            value = overrides[check_id]
        if isinstance(value, Observation):
            out[check_id] = value
        else:
            item_source = overrides.get(check_id + ".source", source)
            out[check_id] = Observation(value, item_source,
                                        "2026-12-14T00:00:00Z")
    return out
