"""Seed a fresh INQORIS database with demo data for UI screenshots."""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.request

BASE = os.environ.get("INQORIS_BASE_URL", "http://127.0.0.1:8134")
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SAMPLE = os.path.join(ROOT, "examples", "sample_project")


def _request(method, path, body=None, token=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def main():
    status, reg = _request("POST", "/api/auth/register", {
        "username": "demo", "email": "demo@example.com",
        "password": "Password123!", "display_name": "Demo User"})
    token = reg["token"]
    # Verify the email using the outbox transport (default in dev).
    data_dir = os.environ.get("CHAOSMIND_DATA_DIR", os.path.join(ROOT, "data"))
    outbox = os.path.join(data_dir, "mail_outbox.jsonl")
    verification_token = None
    for _ in range(50):
        if os.path.exists(outbox):
            with open(outbox, "r", encoding="utf-8") as stream:
                lines = stream.readlines()
            for line in reversed(lines):
                if "Verify your INQORIS email address" in line:
                    match = re.search(r"Verification token: (\S+)", line)
                    if match:
                        verification_token = match.group(1)
                        break
        if verification_token:
            break
        time.sleep(0.1)
    if verification_token:
        _request("POST", "/api/auth/verify-email", {"token": verification_token})
    status, org = _request("POST", "/api/organizations", {
        "name": "Demo Org", "slug": "demo-org"}, token=token)
    status, project = _request("POST", "/api/projects", {
        "name": "Demo Project", "visibility": "private",
        "org_id": org["id"]}, token=token)
    pid = project["id"]
    # ordinary operation
    status, created = _request("POST", "/api/projects/%s/executions" % pid, {
        "domain": "software_debugging", "request": {},
        "operation": "workflow.execution",
        "idempotency_key": "demo-op-1"}, token=token)
    _request("POST", "/api/executions/%s/run" % created["id"], {}, token=token)
    # diagnostics operation
    status, created = _request("POST", "/api/projects/%s/executions" % pid, {
        "domain": "software_debugging",
        "request": {"root": SAMPLE},
        "operation": "project.diagnostics",
        "idempotency_key": "demo-diag-1"}, token=token)
    status, result = _request("POST", "/api/executions/%s/run" % created["id"], {}, token=token)
    print("project_id:", pid)
    print("diagnostics findings:", len((result.get("result") or {}).get("findings", [])))
    print("token:", token)


if __name__ == "__main__":
    main()
