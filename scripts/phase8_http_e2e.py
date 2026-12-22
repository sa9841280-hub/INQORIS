"""Real HTTP end-to-end check for Phase 8 unified workspace (static + core workflows)."""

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
tmp_dir = tempfile.mkdtemp(prefix="cm_p8_http_")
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
    cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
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

    # static assets contain Phase 8 views
    status, _, html = call("GET", "/")
    check(status == 200, "index: %s" % status)
    html_text = html.decode("utf-8") if isinstance(html, (bytes, bytearray)) else str(html)
    for marker in ("Autonomous investigation control centre", "Knowledge exploration",
                   "Global search", "Report centre", "AI assistance"):
        check(marker in html_text, "missing view marker: " + marker)
    record("1. static index Phase 8 views", "markers present")

    status, headers, js = call("GET", "/static/app.js")
    check(status == 200, "app.js: %s" % status)
    js_text = js.decode("utf-8") if isinstance(js, (bytes, bytearray)) else str(js)
    for marker in ("loadAutonomous", "searchKnowledge", "globalSearch", "report-load-btn"):
        check(marker in js_text, "missing js marker: " + marker)
    record("2. app.js Phase 8 functions", "present")

    # register + create project + autonomous + report
    status, _, reg = call("POST", "/api/auth/register", body={
        "username": "p8user", "email": "p8user@example.com", "password": "StrongPass123!"})
    check(status == 201, "register: %s" % status)
    token = reg["token"]
    status, _, project = call("POST", "/api/projects", token=token, body={
        "name": "P8 Project", "visibility": "private"})
    check(status == 201, "project: %s" % status)
    pid = project["id"]
    status, _, inv = call("POST", "/api/projects/%s/autonomous-investigations" % pid, token=token, body={
        "title": "P8 investigation", "problem_statement": "diagnose throughput drop",
        "domain": "engineering", "objectives": ["restore"], "variables": [{"name": "x", "min": 0, "max": 1}],
        "max_steps": 3})
    check(status == 201, "autonomous create: %s" % status)
    iid = inv["id"]
    for ep in ("formalize", "hypotheses", "gaps", "plan"):
        call("POST", "/api/autonomous-investigations/%s/%s" % (iid, ep), token=token, body={})
    call("POST", "/api/autonomous-investigations/%s/start" % iid, token=token, body={})
    for _ in range(10):
        status, _, inv = call("POST", "/api/autonomous-investigations/%s/execute" % iid, token=token, body={})
        if inv["status"] in ("completed", "failed", "cancelled"):
            break
    check(inv["status"] == "completed", "final: %s" % inv["status"])
    status, _, report = call("GET", "/api/autonomous-investigations/%s/report" % iid, token=token)
    check(status == 200 and "report" in report, "report: %s" % status)
    record("3. autonomous workflow + report", "completed")

    # knowledge search (may be empty but must respond)
    status, _, ks = call("GET", "/api/knowledge/search?q=throughput", token=token)
    check(status == 200, "knowledge search: %s" % status)
    record("4. knowledge search", "ok")

    # global discovery search
    status, _, disc = call("GET", "/api/discover/projects?q=P8", token=token)
    check(status == 200, "discover: %s" % status)
    record("5. project discovery", "ok")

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
