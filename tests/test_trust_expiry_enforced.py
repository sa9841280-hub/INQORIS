"""Prove that the time-relative fixtures stay valid and expiry is enforced."""

import unittest
from datetime import datetime, timedelta, timezone

from chaosmind.trust.approval import verify_approval
from chaosmind.trust.decision import TrustState, decide
from chaosmind.trust.manifest import approval_state
from tests.test_trust_decision import build_log
from tests.trust_fixtures import TEST_STORE, make_approval, make_manifest


class TestTrustExpiryEnforced(unittest.TestCase):
    def test_fixture_approval_is_valid_now(self):
        manifest = make_manifest()
        approval = make_approval(manifest)
        self.assertEqual(approval_state(approval, manifest), "valid")
        log = build_log(manifest, approval)
        decision = decide(log, manifest, approval, trust_store=TEST_STORE)
        self.assertIs(decision.state, TrustState.TRUSTED)
        self.assertEqual(decision.reasons, ())

    def test_past_expiry_is_rejected(self):
        manifest = make_manifest()
        past = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
        approval = make_approval(manifest, expires_at=past)
        self.assertEqual(approval_state(approval, manifest), "expired")
        self.assertFalse(verify_approval(
            approval, manifest, TEST_STORE).ok)
        log = build_log(manifest, approval)
        decision = decide(log, manifest, approval, trust_store=TEST_STORE)
        self.assertIs(decision.state, TrustState.REJECTED)
        self.assertTrue(any(
            "approval is expired" in reason or
            "approval was not verified" in reason
            for reason in decision.reasons))


if __name__ == "__main__":
    unittest.main()
