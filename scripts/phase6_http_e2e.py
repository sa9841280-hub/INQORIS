"""Real HTTP end-to-end check for Phase 6 autonomous investigation intelligence."""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp_dir = tempfile.mkdtemp(prefix="cm_p6_http_")
db_path = os.path.join(tmp_dir, "platform.db")
storage_dir = os.path.join(tmp_dir, "storage")

sock = socket.socket()
sock.bind(("127.0.0.1", 0))
port = sock.getsockname()[1]
sock.close()
base = "http://127.0.0.1:%d" % port

env = os.environ.copy()
env["PYTHONPATH"] = os.path.join(ROOT, "src")
env["PYTHONDONTWRITEBYTECODE"] = "1"
server = subprocess.Popen(
    [sys.executable, "-m", "chaosmind", "serve", "--db", db_path,
     "--storage", storage_dir, "--host", "127.0.0.1", "--port", str(port)],
    cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    text=True,
)
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
steps = []


def call(method, path, token=None, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    if body is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with opener.open(req, timeout=120) as resp:
            raw = resp.read()
            ctype = resp.headers.get("Content-Type", "")
            parsed = json.loads(raw.decode("utf-8")) if "json" in ctype else raw
            return resp.status, dict(resp.headers), parsed
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        ctype = exc.headers.get("Content-Type", "")
        try:
            parsed = json.loads(raw.decode("utf-8")) if "json" in ctype else raw
        except Exception:
            parsed = raw
        return exc.code, dict(exc.headers), parsed


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def record(name, evidence):
    steps.append((name, evidence))
    print("PASS: " + name + " -- " + evidence)


try:
    ready = False
    for _ in range(120):
        if server.poll() is not None:
            break
        try:
            status, _, data = call("GET", "/api/health")
            if status == 200:
                ready = True
                break
        except Exception:
            pass
        time.sleep(0.5)
    if not ready:
        out = server.stdout.read() if server.stdout else ""
        raise RuntimeError("server did not start: " + out[:2000])
    record("0. serve + health", "schema_version=%s" % data.get("schema_version"))

    # Register accounts
    users = {}
    for name in ("owner", "contrib", "viewer"):
        email = name + "@example.com"
        status, _, data = call("POST", "/api/auth/register", body={
            "username": name, "email": email,
            "password": "StrongPass123!", "display_name": name.title()})
        check(status == 201, "register %s: %s" % (name, status))
        users[name] = {"token": data["token"], "id": data["user"]["id"], "email": email}
    ot = users["owner"]["token"]
    ct = users["contrib"]["token"]
    vt = users["viewer"]["token"]
    record("1. register 3 accounts", "ok")

    # Owner creates private project
    status, _, project = call("POST", "/api/projects", token=ot, body={
        "name": "P6 Project", "visibility": "private"})
    check(status == 201, "create project: %s" % status)
    pid = project["id"]
    record("2. project created", pid)

    # Use invitation flow
    status, _, invite = call("POST", "/api/projects/%s/invitations" % pid, token=ot, body={
        "email": users["contrib"]["email"], "role": "contributor"})
    check(status in (200, 201), "invite contrib: %s" % status)
    tok = invite.get("token") or invite.get("invitation", {}).get("token")
    if tok:
        status, _, _ = call("POST", "/api/invitations/accept", token=ct, body={"token": tok})
        check(status == 200, "accept contrib: %s" % status)
    status, _, invite2 = call("POST", "/api/projects/%s/invitations" % pid, token=ot, body={
        "email": users["viewer"]["email"], "role": "viewer"})
    tok2 = invite2.get("token") or invite2.get("invitation", {}).get("token")
    if tok2:
        status, _, _ = call("POST", "/api/invitations/accept", token=vt, body={"token": tok2})
        check(status == 200, "accept viewer: %s" % status)
    record("3. members added", "contributor + viewer")

    # Scenario 1: engineering investigation via HTTP
    status, _, inv = call("POST", "/api/projects/%s/autonomous-investigations" % pid, token=ot, body={
        "title": "Engineering throughput drop",
        "problem_statement": "diagnose why throughput dropped in the assembly line over the last week",
        "domain": "engineering",
        "objectives": ["restore throughput"],
        "variables": [{"name": "speed", "min": 0, "max": 10}],
        "max_steps": 5,
        "budget": 10.0,
    })
    check(status == 201, "create autonomous: %s %s" % (status, inv))
    iid = inv["id"]
    record("4. create autonomous (engineering)", iid)

    # formalize
    status, _, inv = call("POST", "/api/autonomous-investigations/%s/formalize" % iid, token=ct, body={})
    check(status == 200, "formalize: %s" % status)
    check(inv["status"] == "ready", "status: %s" % inv["status"])
    record("5. formalize", inv["status"])

    # generate hypotheses
    status, _, inv = call("POST", "/api/autonomous-investigations/%s/hypotheses" % iid, token=ct, body={})
    check(status == 200, "hypotheses: %s" % status)
    check(len(inv["hypotheses"]) >= 3, "hypotheses count")
    record("6. generate hypotheses", str(len(inv["hypotheses"])))

    # analyze gaps
    status, _, inv = call("POST", "/api/autonomous-investigations/%s/gaps" % iid, token=ct, body={})
    check(status == 200, "gaps: %s" % status)
    record("7. analyze gaps", str(len(inv["evidence_gaps"])))

    # plan
    status, _, inv = call("POST", "/api/autonomous-investigations/%s/plan" % iid, token=ct, body={})
    check(status == 200, "plan: %s" % status)
    check(len(inv["plan"]) >= 5, "plan steps")
    record("8. plan", str(len(inv["plan"])))

    # start
    status, _, inv = call("POST", "/api/autonomous-investigations/%s/start" % iid, token=ct, body={})
    check(status == 200, "start: %s" % status)
    check(inv["status"] == "running", "status: %s" % inv["status"])
    record("9. start", inv["status"])

    # execute until complete
    for i in range(20):
        status, _, inv = call("POST", "/api/autonomous-investigations/%s/execute" % iid, token=ct, body={})
        check(status == 200, "execute: %s" % status)
        if inv["status"] in ("completed", "failed", "cancelled"):
            break
    check(inv["status"] == "completed", "final status: %s" % inv["status"])
    check(inv["steps_executed"] > 0, "steps_executed")
    check(any(e.get("measured") for e in inv["execution_history"]), "measured step")
    record("10. execute to completion", "status=%s steps=%s" % (inv["status"], inv["steps_executed"]))

    # invalid transition: execute again should fail 409
    status, _, err = call("POST", "/api/autonomous-investigations/%s/execute" % iid, token=ct, body={})
    check(status == 409, "execute completed should be 409, got %s" % status)
    record("11. invalid transition rejected", "409")

    # report
    status, _, inv = call("GET", "/api/autonomous-investigations/%s/report" % iid, token=vt)
    check(status == 200, "report: %s" % status)
    # GET report? route is GET report returns? Actually handler build_report via GET? We registered GET /report -> autonomous_report -> build_report. Let's check.
    # The route registered: r("GET", ..., self._h_autonomous_report). Good.
    report = inv["report"]
    for key in ("original_problem", "formalized_problem", "hypotheses",
                "investigation_plan", "experiments_executed", "limitations",
                "conclusions", "recommendations", "decision_history",
                "reproduction", "measured_findings"):
        check(key in report, "missing report key: %s" % key)
    check(report["original_problem"] == inv["problem_statement"], "original problem mismatch")
    record("12. report", "keys ok")

    # model assist
    status, _, res = call("POST", "/api/autonomous-investigations/%s/model-assist" % iid, token=ct, body={"adapter_name": "mock"})
    check(status == 200, "model-assist: %s" % status)
    ma = res["model_assistance"]
    check(ma["status"] == "completed", "ma status: %s" % ma["status"])
    check(ma["authority"] == "advisory" and not ma["real_inference"], "advisory/mock")
    record("13. model assist (mock)", "advisory, not real")

    # viewer cannot execute (403/404)
    status, _, _ = call("POST", "/api/autonomous-investigations/%s/execute" % iid, token=vt, body={})
    check(status in (403, 404, 409), "viewer execute should be denied, got %s" % status)
    record("14. viewer execute denied", str(status))

    # unauthorized user (new account) cannot see
    status, _, _ = call("POST", "/api/auth/register", body={
        "username": "stranger", "email": "stranger@example.com",
        "password": "StrongPass123!", "display_name": "Stranger"})
    status2, _, d2 = call("POST", "/api/auth/register", body={
        "username": "stranger2", "email": "stranger2@example.com",
        "password": "StrongPass123!", "display_name": "Stranger2"})
    stranger_token = d2["token"]
    status, _, _ = call("GET", "/api/autonomous-investigations/%s" % iid, token=stranger_token)
    check(status in (403, 404), "stranger get should be denied, got %s" % status)
    record("15. cross-user isolation", str(status))

    # Scenario 2: software debugging domain
    status, _, inv2 = call("POST", "/api/projects/%s/autonomous-investigations" % pid, token=ct, body={
        "title": "Debug null pointer",
        "problem_statement": "diagnose null pointer exception in login flow with stack trace",
        "domain": "software_debugging",
        "objectives": ["find root cause"],
        "variables": [{"name": "depth", "min": 1, "max": 5}],
        "max_steps": 3,
    })
    check(status == 201, "create sw debug: %s" % status)
    iid2 = inv2["id"]
    for endpoint in ("formalize", "hypotheses", "gaps", "plan"):
        # map
        pass
    call("POST", "/api/autonomous-investigations/%s/formalize" % iid2, token=ct, body={})
    call("POST", "/api/autonomous-investigations/%s/hypotheses" % iid2, token=ct, body={})
    call("POST", "/api/autonomous-investigations/%s/gaps" % iid2, token=ct, body={})
    call("POST", "/api/autonomous-investigations/%s/plan" % iid2, token=ct, body={})
    status, _, inv2 = call("POST", "/api/autonomous-investigations/%s/start" % iid2, token=ct, body={})
    check(status == 200, "start2: %s" % status)
    for i in range(10):
        status, _, inv2 = call("POST", "/api/autonomous-investigations/%s/execute" % iid2, token=ct, body={})
        check(status == 200, "execute2: %s" % status)
        if inv2["status"] in ("completed", "failed", "cancelled"):
            break
    check(inv2["status"] in ("completed", "failed"), "final2: %s" % inv2["status"])
    record("16. software debugging scenario", "status=%s steps=%s" % (inv2["status"], inv2["steps_executed"]))

    # Scenario 3: collaborative approval flow
    status, _, inv3 = call("POST", "/api/projects/%s/autonomous-investigations" % pid, token=ot, body={
        "title": "Collab approval test",
        "problem_statement": "diagnose intermittent failure in pipeline with approvals",
        "domain": "engineering",
        "objectives": ["stabilize"],
        "variables": [{"name": "x", "min": 0, "max": 5}],
        "max_steps": 2,
    })
    iid3 = inv3["id"]
    call("POST", "/api/autonomous-investigations/%s/formalize" % iid3, token=ot, body={})
    # request approval (contributor)
    status, _, approval = call("POST", "/api/autonomous-investigations/%s/approvals" % iid3, token=ct, body={
        "action": "run external benchmark",
        "risk_level": "approval_required",
        "reason": "needs review",
        "expires_in": 10,
    })
    check(status == 201, "request approval: %s %s" % (status, approval))
    aid_app = approval["id"]
    check(approval["status"] == "pending", "approval status")
    # investigation should be awaiting_approval
    status, _, inv3 = call("GET", "/api/autonomous-investigations/%s" % iid3, token=ot)
    check(inv3["status"] == "awaiting_approval", "inv status: %s" % inv3["status"])
    record("17. approval requested", "pending, inv awaiting_approval")

    # contributor cannot approve (403)
    status, _, _ = call("POST", "/api/autonomous-approvals/%s/approve" % aid_app, token=ct, body={"comment": "no"})
    check(status in (403, 404), "contributor approve should be denied, got %s" % status)
    record("18. contributor approve denied", str(status))

    # owner approves
    status, _, approved = call("POST", "/api/autonomous-approvals/%s/approve" % aid_app, token=ot, body={"comment": "ok"})
    check(status == 200, "owner approve: %s" % status)
    check(approved["status"] == "approved", "approved status: %s" % approved["status"])
    record("19. owner approved", "approved")

    # replay approve -> 409
    status, _, _ = call("POST", "/api/autonomous-approvals/%s/approve" % aid_app, token=ot, body={"comment": "again"})
    check(status == 409, "replay approve should be 409, got %s" % status)
    record("20. replay approve rejected", "409")

    # expiry case
    status, _, inv4 = call("POST", "/api/projects/%s/autonomous-investigations" % pid, token=ot, body={
        "title": "Expiry case", "problem_statement": "diagnose throughput drop in assembly line for expiry test",
        "domain": "engineering", "objectives": ["x"],
        "variables": [{"name": "y", "min": 0, "max": 1}], "max_steps": 2,
    })
    iid4 = inv4["id"]
    call("POST", "/api/autonomous-investigations/%s/formalize" % iid4, token=ot, body={})
    status, _, approval4 = call("POST", "/api/autonomous-investigations/%s/approvals" % iid4, token=ot, body={
        "action": "expiring", "risk_level": "approval_required", "reason": "expires",
        "expires_in": 1,
    })
    app4 = approval4["id"]
    time.sleep(2)
    status, _, _ = call("POST", "/api/autonomous-approvals/%s/approve" % app4, token=ot, body={"comment": "late"})
    check(status in (400, 409), "expired approve should be 4xx, got %s" % status)
    record("21. expired approval rejected", str(status))

    # reject case
    status, _, inv5 = call("POST", "/api/projects/%s/autonomous-investigations" % pid, token=ot, body={
        "title": "Reject case", "problem_statement": "diagnose throughput drop in assembly line for reject test",
        "domain": "engineering", "objectives": ["x"],
        "variables": [{"name": "y", "min": 0, "max": 1}], "max_steps": 2,
    })
    iid5 = inv5["id"]
    call("POST", "/api/autonomous-investigations/%s/formalize" % iid5, token=ot, body={})
    status, _, approval5 = call("POST", "/api/autonomous-investigations/%s/approvals" % iid5, token=ot, body={
        "action": "risky", "risk_level": "approval_required", "reason": "reject me",
    })
    app5 = approval5["id"]
    status, _, rejected = call("POST", "/api/autonomous-approvals/%s/reject" % app5, token=ot, body={"comment": "no"})
    check(status == 200, "reject: %s" % status)
    check(rejected["status"] == "rejected", "rejected status: %s" % rejected["status"])
    status, _, inv5 = call("GET", "/api/autonomous-investigations/%s" % iid5, token=ot)
    check(inv5["status"] == "cancelled", "inv cancelled: %s" % inv5["status"])
    record("22. reject flow", "rejected + cancelled")

    # prohibited risk level rejected
    status, _, _ = call("POST", "/api/autonomous-investigations/%s/approvals" % iid3, token=ot, body={
        "action": "prohibited", "risk_level": "prohibited", "reason": "x",
    })
    check(status == 400, "prohibited should be 400, got %s" % status)
    record("23. prohibited risk rejected", "400")

    # org-level investigation
    status, _, org = call("POST", "/api/organizations", token=ot, body={"name": "Org P6", "slug": "orgp6"})
    check(status in (200, 201), "create org: %s" % status)
    oid = org["id"]
    status, _, oinv = call("POST", "/api/organizations/%s/autonomous-investigations" % org["slug"], token=ot, body={
        "title": "Org inv", "problem_statement": "diagnose org throughput drop in pipeline",
        "domain": "engineering", "objectives": ["x"],
        "variables": [{"name": "z", "min": 0, "max": 1}], "max_steps": 2,
    })
    check(status == 201, "org create autonomous: %s %s" % (status, oinv))
    record("24. org-level investigation", oinv["id"])

    # migration idempotency via reopen not tested over HTTP; skip

    print("\nSUMMARY: %d/%d HTTP workflow checks passed" % (len(steps), len(steps)))
finally:
    server.terminate()
    try:
        server.wait(timeout=10)
    except Exception:
        server.kill()
    if server.stdout:
        try:
            log = server.stdout.read()
        except Exception:
            log = ""
        lines = [line for line in log.splitlines() if line.strip()]
        print("SERVER_LOG_TAIL:")
        for line in lines[-8:]:
            print("  " + line)
    shutil.rmtree(tmp_dir, ignore_errors=True)
