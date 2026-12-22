"""Shared setup for the Phase 15 tests.

All adapters used here are deterministic test adapters. Their output is not
language-model research and it is not independent scientific verification.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.service import PlatformService

# Four claim shapes: supported, contradicted, conflicting, no evidence.
CLAIMS = [
    {
        "id": "claim-1-support",
        "statement": "The cache reduces request latency.",
        "evidence": [
            {"id": "ev-1", "summary": "Benchmark shows lower latency",
             "direction": "supports"},
        ],
    },
    {
        "id": "claim-2-against",
        "statement": "The queue doubles throughput.",
        "evidence": [
            {"id": "ev-2", "summary": "Load test shows no throughput change",
             "direction": "contradicts"},
        ],
    },
    {
        "id": "claim-3-both",
        "statement": "The patch halves the error rate.",
        "evidence": [
            {"id": "ev-3", "summary": "Trial A shows fewer errors",
             "direction": "supports"},
            {"id": "ev-4", "summary": "Trial B shows more errors",
             "direction": "contradicts"},
        ],
    },
    {
        "id": "claim-4-none",
        "statement": "The scheduler improves fairness.",
        "evidence": [],
    },
]

SUPPORT_ONLY_CLAIMS = [CLAIMS[0]]

OBJECTIVE = "Decide which performance claims the recorded evidence supports."


def make_service(tmp_dir: str) -> PlatformService:
    return PlatformService(
        db_path=os.path.join(tmp_dir, "platform.db"),
        storage_dir=os.path.join(tmp_dir, "uploads"),
    )


def new_environment():
    """Create a temporary directory, a service, two users and one project."""
    tmp = tempfile.TemporaryDirectory(prefix="phase15")
    svc = make_service(tmp.name)
    owner = svc.register("owner", "owner@example.com", "password123")
    other = svc.register("other", "other@example.com", "password123")
    project = svc.create_project(
        owner["user"]["id"], "Phase 15 Project", "multi-agent test project",
        visibility="private",
    )
    env = {
        "tmp": tmp,
        "svc": svc,
        "actor_id": owner["user"]["id"],
        "token": owner["token"],
        "other_id": other["user"]["id"],
        "other_token": other["token"],
        "project": project,
        "api": PlatformAPI(svc),
    }
    return env


class Phase15Case(unittest.TestCase):
    def setUp(self):
        env = new_environment()
        self.tmp = env["tmp"]
        self.svc = env["svc"]
        self.actor_id = env["actor_id"]
        self.token = env["token"]
        self.other_id = env["other_id"]
        self.other_token = env["other_token"]
        self.project = env["project"]
        self.api = env["api"]

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def dispatch(self, method, path, token=None, body=None):
        headers = {}
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        data = (json.dumps(body).encode("utf-8")
                if body is not None else None)
        return self.api.dispatch(method, path, headers=headers, body=data)

    def create_run(self, svc=None, actor_id=None, project=None, claims=None,
                   seed=7, limits=None, objective=OBJECTIVE, **extra):
        svc = svc or self.svc
        actor_id = actor_id or self.actor_id
        project = project or self.project
        return svc.create_orchestration(
            actor_id, project["id"], objective,
            claims=CLAIMS if claims is None else claims,
            seed=seed, limits=limits, **extra,
        )

    def run_to_end(self, **kwargs):
        created = self.create_run(**kwargs)
        run_id = created["run"]["id"]
        done = self.svc.run_orchestration(self.actor_id, run_id)
        return run_id, done["run"]

    def count_evidence(self, run_id):
        with self.svc.db.transaction() as conn:
            return conn.execute(
                "SELECT COUNT(*) AS n FROM agent_run_evidence WHERE run_id = ?",
                (run_id,),
            ).fetchone()["n"]
