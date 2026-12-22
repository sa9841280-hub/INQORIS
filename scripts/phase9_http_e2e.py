"""Phase 9 production foundation HTTP checks."""

import json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp_dir = tempfile.mkdtemp(prefix="cm_p9_http_")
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
    steps.append(("health", "ok"))
    st, data = call("GET", "/api/ready"); assert st == 200, data; steps.append(("ready", data))
    st, data = call("GET", "/api/metrics"); assert st == 200, data; steps.append(("metrics", "ok"))
    st, data = call("POST", "/api/auth/register", body={"username": "p9user", "email": "p9@example.com", "password": "StrongPass123!"}); assert st == 201, data
    token = data["token"]
    st, data = call("POST", "/api/jobs", token=token, body={"job_type": "noop", "payload": {}}); assert st == 201, data
    job_id = data["id"]
    # process synchronously not via HTTP; poll
    for _ in range(20):
        st, data = call("GET", "/api/jobs/" + job_id, token=token)
        if data["status"] in ("completed", "failed"): break
        time.sleep(0.3)
    assert data["status"] == "completed", data
    steps.append(("job", data["status"]))
    print("SUMMARY: %d checks passed" % len(steps))
    for s in steps: print("PASS", s)
finally:
    server.terminate()
    try: server.wait(timeout=10)
    except Exception: server.kill()
    shutil.rmtree(tmp_dir, ignore_errors=True)
