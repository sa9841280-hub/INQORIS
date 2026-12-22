"""Phase 10.6B tests: federation identity and trust."""

from __future__ import annotations

import json
import os
import tempfile
import unittest

from chaosmind.collab.service import PlatformService


class Phase106BFederationTrust(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.svc = PlatformService(db_path=self.db_path, storage_dir=self.storage_dir)
        reg = self.svc.register("admin", "admin@example.com", "password123")
        self.actor_id = reg["user"]["id"]

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def test_identity_persists(self):
        first = self.svc.get_federation_identity(self.actor_id)
        self.svc.close()
        svc2 = PlatformService(db_path=self.db_path, storage_dir=self.storage_dir)
        reg2 = svc2.login("admin", "password123")
        second = svc2.get_federation_identity(reg2["user"]["id"])
        self.assertEqual(first["installation_id"], second["installation_id"])
        self.assertEqual(first["key_fingerprint"], second["key_fingerprint"])
        svc2.close()

    def test_identity_not_exposed_private(self):
        data = self.svc.get_federation_identity(self.actor_id)
        self.assertNotIn("private_key", data)
        self.assertNotIn("seed", data)

    def test_peer_registration_requires_approval(self):
        other_tmp = tempfile.TemporaryDirectory()
        other = PlatformService(db_path=os.path.join(other_tmp.name, "o.db"),
                               storage_dir=os.path.join(other_tmp.name, "os"))
        other_reg = other.register("other", "other@example.com", "password123")
        other_identity = other.get_federation_identity(other_reg["user"]["id"])
        peer = self.svc.register_federation_peer(self.actor_id, other_identity["installation_id"],
                                                other_identity["public_key"])
        self.assertEqual(peer["approval_state"], "pending")
        with self.assertRaises(Exception):
            self.svc.create_federation_challenge(self.actor_id, peer["id"])
        other.close()
        other_tmp.cleanup()

    def test_challenge_response_success(self):
        other_tmp = tempfile.TemporaryDirectory()
        other = PlatformService(db_path=os.path.join(other_tmp.name, "o.db"),
                               storage_dir=os.path.join(other_tmp.name, "os"))
        other_reg = other.register("other", "other@example.com", "password123")
        other_actor = other_reg["user"]["id"]
        other_identity = other.get_federation_identity(other_actor)
        local_identity = self.svc.get_federation_identity(self.actor_id)
        peer_on_local = self.svc.register_federation_peer(self.actor_id, other_identity["installation_id"],
                                                        other_identity["public_key"])
        peer_on_other = other.register_federation_peer(other_actor, local_identity["installation_id"],
                                                      local_identity["public_key"])
        self.svc.approve_federation_peer(self.actor_id, peer_on_local["id"],
                                         verified_fingerprint=other_identity["key_fingerprint"])
        other.approve_federation_peer(other_actor, peer_on_other["id"],
                                     verified_fingerprint=local_identity["key_fingerprint"])
        challenge = self.svc.create_federation_challenge(self.actor_id, peer_on_local["id"])
        response = other.respond_federation_challenge(challenge)
        result = self.svc.verify_federation_challenge(self.actor_id, challenge["challenge_id"], response)
        self.assertTrue(result["verified"])
        other.close()
        other_tmp.cleanup()

    def test_replayed_nonce_rejected(self):
        other_tmp = tempfile.TemporaryDirectory()
        other = PlatformService(db_path=os.path.join(other_tmp.name, "o.db"),
                               storage_dir=os.path.join(other_tmp.name, "os"))
        other_reg = other.register("other", "other@example.com", "password123")
        other_actor = other_reg["user"]["id"]
        other_identity = other.get_federation_identity(other_actor)
        local_identity = self.svc.get_federation_identity(self.actor_id)
        peer_on_local = self.svc.register_federation_peer(self.actor_id, other_identity["installation_id"],
                                                        other_identity["public_key"])
        peer_on_other = other.register_federation_peer(other_actor, local_identity["installation_id"],
                                                      local_identity["public_key"])
        self.svc.approve_federation_peer(self.actor_id, peer_on_local["id"],
                                         verified_fingerprint=other_identity["key_fingerprint"])
        other.approve_federation_peer(other_actor, peer_on_other["id"],
                                     verified_fingerprint=local_identity["key_fingerprint"])
        challenge = self.svc.create_federation_challenge(self.actor_id, peer_on_local["id"])
        response = other.respond_federation_challenge(challenge)
        self.svc.verify_federation_challenge(self.actor_id, challenge["challenge_id"], response)
        with self.assertRaises(Exception):
            self.svc.verify_federation_challenge(self.actor_id, challenge["challenge_id"], response)
        other.close()
        other_tmp.cleanup()

    def test_revoked_peer_cannot_verify(self):
        other_tmp = tempfile.TemporaryDirectory()
        other = PlatformService(db_path=os.path.join(other_tmp.name, "o.db"),
                               storage_dir=os.path.join(other_tmp.name, "os"))
        other_reg = other.register("other", "other@example.com", "password123")
        other_actor = other_reg["user"]["id"]
        other_identity = other.get_federation_identity(other_actor)
        peer_on_local = self.svc.register_federation_peer(self.actor_id, other_identity["installation_id"],
                                                        other_identity["public_key"])
        self.svc.approve_federation_peer(self.actor_id, peer_on_local["id"],
                                         verified_fingerprint=other_identity["key_fingerprint"])
        self.svc.revoke_federation_peer(self.actor_id, peer_on_local["id"], reason="compromised")
        with self.assertRaises(Exception):
            self.svc.create_federation_challenge(self.actor_id, peer_on_local["id"])
        other.close()
        other_tmp.cleanup()

    def test_key_rotation(self):
        before = self.svc.get_federation_identity(self.actor_id)
        result = self.svc.rotate_federation_key(self.actor_id, "test rotation")
        after = self.svc.get_federation_identity(self.actor_id)
        self.assertNotEqual(before["key_fingerprint"], after["key_fingerprint"])
        self.assertEqual(result["key_version"], after["key_version"])
        self.assertGreaterEqual(self.svc.list_federation_key_history(self.actor_id)["total"], 2)

    def test_unapproved_peer_rejected(self):
        other_tmp = tempfile.TemporaryDirectory()
        other = PlatformService(db_path=os.path.join(other_tmp.name, "o.db"),
                               storage_dir=os.path.join(other_tmp.name, "os"))
        other_reg = other.register("other", "other@example.com", "password123")
        other_identity = other.get_federation_identity(other_reg["user"]["id"])
        peer = self.svc.register_federation_peer(self.actor_id, other_identity["installation_id"],
                                                other_identity["public_key"])
        with self.assertRaises(Exception):
            self.svc.approve_federation_peer(self.actor_id, peer["id"],
                                            verified_fingerprint="0" * 64)
        other.close()
        other_tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
