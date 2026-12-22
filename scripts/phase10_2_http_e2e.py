"""Phase 10.2 investigation template HTTP checks."""

import json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp_dir = tempfile.mkdtemp(prefix="cm_p10_2_http_")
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
    st, data = call("POST", "/api/auth/register", body={"username": "tpluser", "email": "tpl@example.com", "password": "StrongPass123!"}); assert st == 201, data
    token = data["token"]
    st, data = call("POST", "/api/templates", token=token, body={"name": "HTTP Tpl", "domain": "engineering", "visibility": "public"}); assert st == 201, data
    slug = data["slug"]
    steps.append(("create", "ok"))
    st, data = call("POST", "/api/templates/" + slug + "/publish", token=token, body={}); assert st == 200, data
    steps.append(("publish", "ok"))
    st, data = call("GET", "/api/templates?scope=public"); assert st == 200, data
    assert any(t["slug"] == slug for t in data["templates"])
    steps.append(("list", "ok"))
    st, data = call("POST", "/api/projects", token=token, body={"name": "HTTP Proj", "visibility": "public"}); assert st == 201, data
    project_id = data["id"]
    st, data = call("POST", "/api/templates/" + slug + "/instantiate", token=token, body={"project": project_id, "overrides": {"seed": 3}}); assert st == 201, data
    assert data.get("template_id") is not None
    steps.append(("instantiate", data["status"]))
    st, data = call("GET", "/api/templates/" + slug + "/versions", token=token); assert st == 200, data
    steps.append(("versions", len(data["versions"])))
    print("SUMMARY: %d checks passed" % len(steps))
    for s in steps: print("PASS", s)
finally:
    server.terminate()
    try: server.wait(timeout=10)
    except Exception: server.kill()
    shutil.rmtree(tmp_dir, ignore_errors=True)
