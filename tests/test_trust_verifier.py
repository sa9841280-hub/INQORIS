"""Offline verifier tests with synthetic, channel-bound collectors only."""

import pathlib
import unittest

from chaosmind.trust.decision import TrustState
from chaosmind.trust.provenance import ProvenanceIssuer
from chaosmind.trust.verifier import (
    EnvironmentVerifier,
    FixtureCollector,
    HostCollector,
    Observation,
    network_is_isolated,
)
from tests.trust_fixtures import (
    TEST_STORE,
    bind,
    guest_observations,
    host_observations,
    make_approval,
    make_manifest,
)


def verify(manifest, approval=None, host=None, guest=None, store=TEST_STORE):
    channel_issuer = ProvenanceIssuer()
    host_obs = host if host is not None else host_observations()
    guest_obs = guest if guest is not None else guest_observations()
    if isinstance(host_obs, dict):
        host_obs = FixtureCollector(bind(host_obs, channel_issuer, "host"))
    if isinstance(guest_obs, dict):
        guest_obs = FixtureCollector(bind(guest_obs, channel_issuer, "guest"))
    return EnvironmentVerifier(
        manifest, host_obs, guest_obs, approval,
        trust_store=store, issuer=channel_issuer).verify()


class TestVerifier(unittest.TestCase):
    def setUp(self):
        self.manifest = make_manifest()
        self.approval = make_approval(self.manifest)

    def test_valid_fixtures_are_trusted(self):
        result = verify(self.manifest, self.approval)
        self.assertIs(result.state, TrustState.TRUSTED)
        self.assertEqual(result.log.verify(), [])

    def test_acl_weakness_rejects(self):
        host = host_observations(**{
            "host.vhdx_acl": [
                {"identity": "BUILTIN\\Administrators"},
                {"identity": "NT AUTHORITY\\SYSTEM"},
                {"identity": "NT AUTHORITY\\Authenticated Users"},
            ]})
        result = verify(self.manifest, self.approval, host=host)
        self.assertIs(result.state, TrustState.REJECTED)
        record = [r for r in result.log.records
                  if r.check_id == "host.vhdx_acl"][0]
        self.assertEqual(record.result, "FAIL")
        self.assertIn("Authenticated Users", str(record.observed))

    def test_inherited_acl_entry_rejects(self):
        host = host_observations(**{
            "host.vhdx_acl": {
                "owner": "BUILTIN\\Administrators",
                "entries": [
                    {"identity": "BUILTIN\\Administrators",
                     "inherited": False},
                    {"identity": "NT AUTHORITY\\Authenticated Users",
                     "inherited": True},
                ]}})
        self.assertIs(verify(self.manifest, self.approval, host=host).state,
                      TrustState.REJECTED)

    def test_device_mismatch_rejects(self):
        guest = guest_observations(**{
            "guest.devices": {
                "/dev/fuse": {"mode": "666", "owner": "root:root"},
                "/dev/dxg": {"mode": "600", "owner": "root:root"},
                "/dev/dri/card0": {"mode": "600", "owner": "root:root"},
            }})
        self.assertIs(verify(self.manifest, self.approval, guest=guest).state,
                      TrustState.REJECTED)

    def test_undeclared_device_rejects(self):
        devices = {
            "/dev/fuse": {"mode": "600", "owner": "root:root"},
            "/dev/dxg": {"mode": "600", "owner": "root:root"},
            "/dev/dri/card0": {"mode": "600", "owner": "root:root"},
            "/dev/mem": {"mode": "600", "owner": "root:root"},
        }
        guest = guest_observations(**{"guest.devices": devices})
        self.assertIs(verify(self.manifest, self.approval, guest=guest).state,
                      TrustState.REJECTED)

    def test_nat_is_not_offline(self):
        guest = guest_observations(**{
            "guest.network": {"mode": "nat", "default_routes": 1}})
        self.assertIs(verify(self.manifest, self.approval, guest=guest).state,
                      TrustState.REJECTED)

    def test_boolean_route_count_rejects(self):
        guest = guest_observations(**{
            "guest.network": {"mode": "none", "default_routes": True}})
        self.assertIs(verify(self.manifest, self.approval, guest=guest).state,
                      TrustState.REJECTED)

    def test_missing_resolver_alone_is_not_isolation(self):
        self.assertFalse(network_is_isolated(
            {"mode": "nat", "default_routes": 1, "resolver_present": False}))
        self.assertFalse(network_is_isolated(
            {"mode": "none", "default_routes": 1}))
        self.assertTrue(network_is_isolated(
            {"mode": "none", "default_routes": 0}))
        self.assertFalse(network_is_isolated(
            {"mode": "none", "default_routes": True}))

    def test_interop_registration_is_reported_and_still_trusted(self):
        guest = guest_observations(**{
            "guest.interop": {"config_enabled": False,
                              "registration": "enabled"}})
        result = verify(self.manifest, self.approval, guest=guest)
        self.assertIs(result.state, TrustState.TRUSTED)
        record = [r for r in result.log.records
                  if r.check_id == "guest.interop"][0]
        self.assertEqual(record.observed["registration"], "enabled")

    def test_interop_enabled_config_rejects(self):
        guest = guest_observations(**{
            "guest.interop": {"config_enabled": True,
                              "registration": "enabled"}})
        self.assertIs(verify(self.manifest, self.approval, guest=guest).state,
                      TrustState.REJECTED)

    def test_host_check_with_guest_channel_rejects(self):
        channel_issuer = ProvenanceIssuer()
        relayed = bind(host_observations(), channel_issuer, "guest")
        result = EnvironmentVerifier(
            self.manifest,
            FixtureCollector(relayed),
            FixtureCollector(bind(guest_observations(), channel_issuer, "guest")),
            self.approval, trust_store=TEST_STORE,
            issuer=channel_issuer).verify()
        self.assertIs(result.state, TrustState.REJECTED)

    def test_unauthenticated_observation_rejects(self):
        result = EnvironmentVerifier(
            self.manifest,
            FixtureCollector(host_observations()),
            FixtureCollector(guest_observations()),
            self.approval, trust_store=TEST_STORE).verify()
        self.assertIs(result.state, TrustState.REJECTED)

    def test_collector_failure_is_unknown(self):
        class Broken(HostCollector):
            def collect(self):
                raise RuntimeError("collector unavailable")

        result = verify(self.manifest, self.approval, host=Broken())
        self.assertIs(result.state, TrustState.UNKNOWN)

    def test_missing_observation_is_unknown(self):
        host = host_observations()
        del host["host.base_path"]
        self.assertIs(verify(self.manifest, self.approval,
                             host=host).state, TrustState.UNKNOWN)

    def test_unserialisable_observation_is_unknown(self):
        host = host_observations(**{"host.base_path": object()})
        result = verify(self.manifest, self.approval, host=host)
        record = [r for r in result.log.records
                  if r.check_id == "host.base_path"][0]
        self.assertEqual(record.result, "UNKNOWN")
        self.assertIs(result.state, TrustState.UNKNOWN)

    def test_missing_approval_blocks_even_when_checks_pass(self):
        self.assertIs(verify(self.manifest, None).state, TrustState.REJECTED)

    def test_wsl_config_drift_rejects(self):
        guest = guest_observations(**{
            "guest.wsl_config": {
                "interop_enabled": False,
                "automount_enabled": True,
                "generate_resolv_conf": False,
                "default_user": "chaosmind-exec",
                "boot_command_sha256": None,
            }})
        self.assertIs(verify(self.manifest, self.approval, guest=guest).state,
                      TrustState.REJECTED)

    def test_undeclared_processes_reject(self):
        guest = guest_observations(**{
            "guest.processes": {"processes": 12, "listeners": 1}})
        self.assertIs(verify(self.manifest, self.approval, guest=guest).state,
                      TrustState.REJECTED)

    def test_unexpected_mount_rejects(self):
        guest = guest_observations(**{"guest.mounts": ["/mnt/c"]})
        self.assertIs(verify(self.manifest, self.approval, guest=guest).state,
                      TrustState.REJECTED)

    def test_unexpected_writable_rejects(self):
        guest = guest_observations(**{
            "guest.writables": ["/tmp", "/usr/lib"]})
        self.assertIs(verify(self.manifest, self.approval, guest=guest).state,
                      TrustState.REJECTED)

    def test_verifier_source_contains_no_execution_primitive(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        source = "".join(
            path.read_text(encoding="utf-8")
            for path in (root / "src" / "chaosmind" / "trust").glob("*.py"))
        for token in ("import subprocess", "os.system", "Popen",
                      "shutil.", "wsl.exe", "os.remove", "os.unlink",
                      "eval(", "exec("):
            self.assertNotIn(token, source)

    def test_evidence_records_are_bound_to_baseline_and_approval(self):
        result = verify(self.manifest, self.approval)
        for record in result.log.records:
            self.assertEqual(record.baseline_id, self.manifest.baseline_id)
            self.assertEqual(record.baseline_sha256,
                             self.manifest.computed_sha256)
            self.assertEqual(record.approval_id,
                             self.approval.approval_id)
            self.assertEqual(record.run_nonce, self.approval.run_nonce)
            if record.category in ("host", "guest"):
                self.assertTrue(record.channel_authenticated)
            else:
                self.assertFalse(record.channel_authenticated)


if __name__ == "__main__":
    unittest.main()
