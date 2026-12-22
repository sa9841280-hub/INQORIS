"""Phase 10.3 cross-project knowledge HTTP checks."""

import json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp_dir = tempfile.mkdtemp(prefix="cm_p10_3_http_")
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
    st, data = call("POST", "/api/auth/register", body={"username": "cpuser", "email": "cp@example.com", "password": "StrongPass123!"}); assert st == 201, data
    token = data["token"]
    st, data = call("POST", "/api/projects", token=token, body={"name": "P1", "visibility": "public"}); assert st == 201, data
    p1 = data["id"]
    st, data = call("POST", "/api/projects", token=token, body={"name": "P2", "visibility": "public"}); assert st == 201, data
    p2 = data["id"]
    st, data = call("POST", "/api/projects/" + p1 + "/knowledge", token=token, body={"asset_type": "domain_knowledge", "title": "Know", "visibility": "public"}); assert st == 201, data
    kid = data["id"]
    st, data = call("POST", "/api/knowledge/" + kid + "/reuse", token=token, body={"project": p2, "note": "reuse"}); assert st == 201, data
    steps.append(("reuse", "ok"))
    st, data = call("GET", "/api/knowledge/" + kid + "/provenance", token=token); assert st == 200, data
    steps.append(("provenance", "ok"))
    st, data = call("POST", "/api/entity-relationships", token=token, body={"source_type": "project", "source_id": p1, "target_type": "project", "target_id": p2, "relation_type": "related"}); assert st == 201, data
    rid = data["id"]
    steps.append(("relationship", "ok"))
    st, data = call("GET", "/api/graph?entity_type=project&entity_id=" + p1 + "&depth=1", token=token); assert st == 200, data
    steps.append(("graph", len(data["edges"])))
    st, data = call("GET", "/api/knowledge/discover?q=Know", token=token); assert st == 200, data
    steps.append(("discover", len(data["assets"])))
    st, data = call("DELETE", "/api/entity-relationships/" + rid, token=token); assert st == 200, data
    steps.append(("remove_rel", "ok"))
    print("SUMMARY: %d checks passed" % len(steps))
    for s in steps: print("PASS", s)
finally:
    server.terminate()
    try: server.wait(timeout=10)
    except Exception: server.kill()
    shutil.rmtree(tmp_dir, ignore_errors=True)
