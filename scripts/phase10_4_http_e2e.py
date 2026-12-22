"""Phase 10.4 knowledge governance HTTP checks."""

import json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp_dir = tempfile.mkdtemp(prefix="cm_p10_4_http_")
db_path = os.path.join(tmp_dir, "platform.db")
storage_dir = os.path.join(tmp_dir, "storage")
sock = socket.socket(); sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]; sock.close()
base = "http://127.0.0.1:%d" % port
env = os.environ.copy(); env["PYTHONPATH"] = os.path.join(ROOT, "src"); env["PYTHONDONTWRITEBYTECODE"] = "1"
server = subprocess.Popen([sys.executable, "-m", "chaosmind", "serve", "--db", db_path, "--storage", storage_dir, "--host", "127.0.0.1", "--port", str(port)], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
def call(method, path, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    if body is not None: req.add_header("Content-Type", "application/json")
    if token: req.add_header("Authorization", "Bearer " + token)
    try:
        with opener.open(req, timeout=60) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        try: return exc.code, json.loads(exc.read().decode())
        except Exception: return exc.code, {}
steps = []
try:
    ready = False
    for _ in range(120):
        if server.poll() is not None: break
        try:
            st, data = call("GET", "/api/health")
            if st == 200: ready = True; break
        except Exception: pass
        time.sleep(0.5)
    if not ready: raise RuntimeError("server not ready")
    st, data = call("POST", "/api/auth/register", body={"username": "govuser", "email": "gov@example.com", "password": "StrongPass123!"}); assert st == 201, data
    token = data["token"]
    st, data = call("POST", "/api/projects", token=token, body={"name": "P1", "visibility": "public"}); assert st == 201, data
    p1 = data["id"]
    st, data = call("POST", "/api/projects/" + p1 + "/knowledge", token=token, body={"asset_type": "domain_knowledge", "title": "Know", "visibility": "public"}); assert st == 201, data
    kid = data["id"]
    st, data = call("POST", "/api/knowledge/" + kid + "/reviews", token=token, body={"review_type": "challenge", "summary": "needs evidence"}); assert st == 201, data
    rid = data["id"]
    steps.append(("submit_review", "ok"))
    st, data = call("POST", "/api/knowledge-reviews/" + rid + "/evidence", token=token, body={"evidence_type": "contradictory", "entity_type": "project", "entity_id": p1, "note": "counter"}); assert st == 201, data
    steps.append(("evidence", "ok"))
    st, data = call("POST", "/api/knowledge-reviews/" + rid + "/respond", token=token, body={"message": "addressed", "status": "responded"}); assert st == 200, data
    steps.append(("respond", "ok"))
    st, data = call("POST", "/api/knowledge-reviews/" + rid + "/escalate", token=token, body={"note": "escalate"}); assert st == 200, data
    steps.append(("escalate", "ok"))
    st, data = call("POST", "/api/knowledge-reviews/" + rid + "/resolve", token=token, body={"resolution": "resolved"}); assert st == 200, data
    steps.append(("resolve", "ok"))
    st, data = call("POST", "/api/knowledge-governance-decisions", token=token, body={"knowledge": kid, "decision_type": "confirm", "rationale": "ok"}); assert st == 201, data
    steps.append(("governance", "ok"))
    st, data = call("GET", "/api/knowledge-reviews/" + rid + "/events", token=token); assert st == 200, data
    steps.append(("events", len(data["events"])))
    st, data = call("GET", "/api/knowledge-governance-decisions?knowledge=" + kid, token=token); assert st == 200, data
    steps.append(("decisions", len(data["decisions"])))
    print("SUMMARY: %d checks passed" % len(steps))
    for s in steps: print("PASS", s)
finally:
    server.terminate()
    try: server.wait(timeout=10)
    except Exception: server.kill()
    shutil.rmtree(tmp_dir, ignore_errors=True)
