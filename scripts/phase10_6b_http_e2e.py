"""Phase 10.6B federation HTTP checks."""

import json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp_dir = tempfile.mkdtemp(prefix="cm_p10_6b_http_")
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
    st, data = call("POST", "/api/auth/register", body={"username": "netuser", "email": "net@example.com", "password": "StrongPass123!"}); assert st == 201, data
    token = data["token"]
    st, data = call("GET", "/api/federation/identity", token=token); assert st == 200, data
    fp = data["key_fingerprint"]
    steps.append(("identity", data["installation_id"]))
    # register a dummy peer (not approved)
    st, data = call("POST", "/api/federation/peers", token=token, body={"installation_id": "a" * 32, "public_key": "0" * 64}); assert st == 201, data
    peer_id = data["id"]
    steps.append(("peer_pending", data["approval_state"]))
    # approve with wrong fingerprint should fail
    st, data = call("POST", "/api/federation/peers/" + peer_id + "/approve", token=token, body={"verified_fingerprint": fp})
    assert st in (400, 403, 409), (st, data)
    steps.append(("bad_approval_rejected", st))
    # key rotation
    st, data = call("POST", "/api/federation/keys/rotate", token=token, body={"reason": "http test"}); assert st == 200, data
    steps.append(("rotate", data["key_version"]))
    # trust events
    st, data = call("GET", "/api/federation/trust-events", token=token); assert st == 200, data
    steps.append(("trust_events", len(data["events"])))
    print("SUMMARY: %d checks passed" % len(steps))
    for s in steps: print("PASS", s)
finally:
    server.terminate()
    try: server.wait(timeout=10)
    except Exception: server.kill()
    shutil.rmtree(tmp_dir, ignore_errors=True)
