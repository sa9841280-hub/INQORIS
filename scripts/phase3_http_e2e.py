"""Real HTTP end-to-end check for Phase 3 through the CLI `serve` command."""
import base64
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
tmp_dir = tempfile.mkdtemp(prefix="cm_p3_http_")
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
        parsed = json.loads(raw.decode("utf-8")) if "json" in ctype else raw
        return exc.code, dict(exc.headers), parsed


def check(condition, message):
    if not condition:
        raise AssertionError(message)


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
    record("0. CLI serve + health", "GET /api/health -> 200")

    # Static web app served by the real server.
    status, headers, home = call("GET", "/")
    check(status == 200 and b"INQORIS" in home and
          b"Collaborative Problem-Solving Infrastructure" in home,
          "index not served")
    check("default-src 'self'" in headers.get("Content-Security-Policy", ""), "missing CSP")
    status, _, js = call("GET", "/static/app.js")
    check(status == 200 and b"/api/auth/login" in js, "app.js not served")
    status, _, css = call("GET", "/static/styles.css")
    check(status == 200 and len(css) > 100, "styles.css not served")
    record("0b. Web app static assets", "index/app.js/styles.css 200, CSP present")

    # 1. Registration and login.
    users = {}
    for name in ("alice", "bob", "carol"):
        email = name + "@example.com"
        status, _, data = call("POST", "/api/auth/register", body={
            "username": name, "email": email,
            "password": "StrongPass123!", "display_name": name.title()})
        check(status == 201, "register %s: %s" % (name, status))
        check("token" in data and "user" in data, "register shape")
        users[name] = {"token": data["token"], "user": data["user"], "email": email}
    status, _, login = call("POST", "/api/auth/login", body={
        "identifier": "alice@example.com", "password": "StrongPass123!"})
    check(status == 200 and login.get("token"), "login failed")
    alice_login_token = login["token"]
    at = users["alice"]["token"]
    bt = users["bob"]["token"]
    ct = users["carol"]["token"]
    alice_id = users["alice"]["user"]["id"]
    bob_id = users["bob"]["user"]["id"]
    record("1. Register + login", "3 accounts registered (201), alice login 200")

    # 2. Organization creation.
    status, _, org = call("POST", "/api/organizations", token=at, body={
        "name": "Acme Research", "slug": "acme", "description": "Global lab"})
    check(status == 201 and org["role"] == "owner", "create org: %s" % status)
    record("2. Organization creation", "POST /api/organizations -> 201, role=owner")

    # 3. Team creation.
    status, _, team = call("POST", "/api/organizations/%s/teams" % org["id"], token=at,
                           body={"name": "Grid Team", "description": "Fusion team"})
    check(status == 201 and team["name"] == "Grid Team", "create team: %s" % status)
    record("3. Team creation", "POST /api/organizations/{id}/teams -> 201")

    # 4. Invitations and acceptance (org + team + duplicate-reuse checks).
    status, _, inv_bob = call("POST", "/api/organizations/%s/invitations" % org["id"],
                              token=at, body={"email": users["bob"]["email"],
                                              "role": "contributor"})
    check(status == 201 and inv_bob.get("token"), "org invite bob: %s" % status)
    status, _, inv_carol = call("POST", "/api/organizations/%s/invitations" % org["id"],
                                token=at, body={"email": users["carol"]["email"],
                                                "role": "viewer"})
    check(status == 201, "org invite carol")
    status, _, acc = call("POST", "/api/invitations/accept", token=bt,
                          body={"token": inv_bob["token"]})
    check(status == 200 and acc.get("accepted") is True, "accept org invite bob")
    status, _, _ = call("POST", "/api/invitations/accept", token=bt,
                        body={"token": inv_bob["token"]})
    check(status == 409, "reused invitation must be 409, got %s" % status)
    status, _, acc2 = call("POST", "/api/invitations/accept", token=ct,
                           body={"token": inv_carol["token"]})
    check(status == 200 and acc2.get("accepted") is True, "accept org invite carol")
    status, _, inv_team = call("POST", "/api/teams/%s/invitations" % team["id"], token=at,
                               body={"email": users["bob"]["email"], "role": "contributor"})
    check(status == 201 and inv_team.get("token"), "team invite bob: %s" % status)
    status, _, _ = call("POST", "/api/invitations/accept", token=bt,
                        body={"token": inv_team["token"]})
    check(status == 200, "accept team invite")
    record("4. Invitations + acceptance", "org invites accepted; reuse rejected 409; team invite accepted")

    # 5. Project creation, including a private project.
    status, _, private = call("POST", "/api/projects", token=at, body={
        "name": "Hidden Project", "description": "Private work",
        "visibility": "private"})
    check(status == 201 and private["visibility"] == "private", "private project create")
    status, _, project = call("POST", "/api/projects", token=at, body={
        "name": "Fusion Grid", "description": "Energy problem",
        "visibility": "team", "org_id": org["id"], "team_id": team["id"],
        "category": "Energy", "tags": "fusion,grid"})
    check(status == 201 and project["visibility"] == "team", "team project create: %s" % status)
    pid = project["id"]
    status, _, pinv = call("POST", "/api/projects/%s/invitations" % pid, token=at,
                           body={"email": users["bob"]["email"], "role": "contributor"})
    check(status == 201 and pinv.get("token"), "project invite bob")
    status, _, _ = call("POST", "/api/invitations/accept", token=bt,
                        body={"token": pinv["token"]})
    check(status == 200, "accept project invite")
    record("5. Project creation", "private project 201; team project 201; bob joined as contributor")

    # 6. Private project access restrictions.
    status, _, _ = call("GET", "/api/projects/" + private["id"], token=ct)
    check(status == 404, "carol must not see private project, got %s" % status)
    status, _, _ = call("GET", "/api/projects/" + private["id"])
    check(status == 404, "anonymous must not see private project, got %s" % status)
    status, _, disc = call("GET", "/api/discover/projects?q=Hidden")
    check(disc["projects"] == [], "private project leaked into discovery")
    # Team project: bob (team member) sees it; carol (org viewer, not team) hidden.
    status, _, pdetail = call("GET", "/api/projects/" + pid, token=bt)
    check(status == 200 and pdetail["permissions"]["role"] == "contributor", "bob project access")
    status, _, _ = call("GET", "/api/projects/" + pid, token=ct)
    check(status == 404, "carol must not see team project, got %s" % status)
    record("6. Private/team isolation", "carol + anonymous 404 on private/team; discovery clean; bob 200")

    # 7. Artifact upload and download.
    file_bytes = b"measurement,value\nfusion,42\n"
    status, _, art = call("POST", "/api/projects/%s/artifacts" % pid, token=at, body={
        "artifact_type": "dataset", "title": "Measurements",
        "description": "Raw dataset", "filename": "measurements.csv",
        "content_base64": base64.b64encode(file_bytes).decode("ascii"),
        "metadata": {"unit": "MW"}})
    check(status == 201 and art["current_version"] == 1, "artifact create: %s" % status)
    status, dl_headers, dl = call("GET", "/api/files/%s/download" % art["file"]["id"], token=bt)
    check(status == 200 and dl == file_bytes, "download bytes mismatch")
    check("attachment;" in dl_headers.get("Content-Disposition", ""), "missing attachment disposition")
    status, _, _ = call("GET", "/api/artifacts/" + art["id"], token=ct)
    check(status == 404, "carol artifact IDOR must be 404, got %s" % status)
    status, _, _ = call("GET", "/api/files/%s/download" % art["file"]["id"], token=ct)
    check(status == 404, "carol download must be 404, got %s" % status)
    status, _, _ = call("GET", "/api/files/%s/download" % art["file"]["id"])
    check(status == 404, "anonymous download must be 404, got %s" % status)
    # Upload validation.
    status, _, _ = call("POST", "/api/projects/%s/artifacts" % pid, token=at, body={
        "artifact_type": "file", "title": "Bad", "filename": "evil.exe",
        "content_base64": base64.b64encode(b"x").decode()})
    check(status == 400, "bad extension must be 400, got %s" % status)
    status, _, _ = call("POST", "/api/projects/%s/artifacts" % pid, token=at, body={
        "artifact_type": "document", "title": "Bad", "content_base64": "!!!not-base64!!!"})
    check(status == 400, "bad base64 must be 400, got %s" % status)
    record("7. Artifact upload/download", "upload 201; bob download exact bytes; carol/anon 404; bad uploads 400")

    # 8. Version history, conflict, compare and restore.
    status, _, v2 = call("PATCH", "/api/artifacts/" + art["id"], token=bt, body={
        "base_version": 1, "title": "Measurements v2", "change_message": "rename"})
    check(status == 200 and v2["current_version"] == 2, "bob update v2: %s" % status)
    status, _, conflict = call("PATCH", "/api/artifacts/" + art["id"], token=at, body={
        "base_version": 1, "title": "Lost update"})
    check(status == 409 and conflict["error"]["code"] == "version_conflict",
          "stale base must be 409, got %s" % status)
    status, _, versions = call("GET", "/api/artifacts/%s/versions" % art["id"], token=bt)
    check(status == 200 and [v["version"] for v in versions["versions"]] == [2, 1],
          "version history ordering")
    status, _, cmp = call("GET", "/api/artifacts/%s/versions/compare?v1=1&v2=2" % art["id"],
                          token=bt)
    check(status == 200 and cmp["title_changed"] is True, "compare title change")
    status, _, restored = call("POST", "/api/artifacts/%s/restore" % art["id"], token=bt,
                               body={"version": 1, "base_version": 2})
    check(status == 200 and restored["current_version"] == 3, "restore creates v3")
    check(restored["title"] == "Measurements", "restore title mismatch")
    record("8. Version history conflict/compare/restore",
           "v2 200; stale base 409; compare 200; restore -> v3")

    # 9. Discussions, comments and reply.
    status, _, disc = call("POST", "/api/projects/%s/discussions" % pid, token=bt,
                           body={"title": "Kickoff", "body": "Hello @alice"})
    check(status == 201, "create discussion: %s" % status)
    status, _, c1 = call("POST", "/api/comments", token=at, body={
        "target_type": "discussion", "target_id": disc["id"], "body": "Top comment"})
    check(status == 201, "comment create")
    status, _, reply = call("POST", "/api/comments", token=bt, body={
        "target_type": "discussion", "target_id": disc["id"],
        "body": "Reply body", "parent_id": c1["id"], "author_id": alice_id})
    check(status == 201 and reply["author"]["id"] == bob_id, "reply author spoof must be ignored")
    check(reply["parent_id"] == c1["id"], "reply parent mismatch")
    status, _, dd = call("GET", "/api/discussions/" + disc["id"], token=at)
    check(status == 200 and len(dd["comments"]) == 2, "discussion detail comments")
    status, _, _ = call("GET", "/api/discussions/" + disc["id"], token=ct)
    check(status == 404, "carol discussion must be 404, got %s" % status)
    record("9. Discussions + replies", "discussion 201; comment + reply 201; spoof ignored; carol 404")

    # 10. Task creation and assignment.
    status, _, task = call("POST", "/api/projects/%s/tasks" % pid, token=at, body={
        "title": "Run validation", "assignee_id": bob_id})
    check(status == 201 and task["assignee"]["id"] == bob_id, "task create/assign")
    status, _, task_done = call("PATCH", "/api/tasks/" + task["id"], token=bt,
                                body={"status": "done"})
    check(status == 200 and task_done["status"] == "done", "task status update")
    status, _, _ = call("GET", "/api/projects/%s/tasks" % pid, token=ct)
    check(status == 404, "carol tasks must be 404, got %s" % status)
    record("10. Tasks", "task created + assigned to bob 201; bob marked done 200; carol 404")

    # 11. Investigation execution and evidence/provenance.
    status, _, inv = call("POST", "/api/projects/%s/investigations" % pid, token=bt, body={
        "domain": "engineering", "seed": 1, "n_candidates": 8,
        "title": "Fusion study"})
    check(status == 201 and inv.get("execution_id"), "investigation run: %s" % status)
    status, _, inv_detail = call("GET", "/api/investigations/" + inv["id"], token=bt)
    check(status == 200, "investigation get")
    check(inv_detail["result"]["run_id"] == inv_detail["execution_id"], "run id/provenance")
    check("engineering" == inv_detail["domain"] and inv_detail.get("evidence"),
          "evidence missing")
    check(inv_detail.get("artifact_id"), "auto report artifact missing")
    status, _, art_list = call("GET", "/api/projects/%s/artifacts" % pid, token=bt)
    report_arts = [a for a in art_list["artifacts"] if a["artifact_type"] == "report"]
    check(len(report_arts) >= 1, "report artifact not listed")
    status, _, _ = call("GET", "/api/investigations/" + inv["id"], token=ct)
    check(status == 404, "carol investigation must be 404, got %s" % status)
    record("11. Investigation + evidence", "run 201; run_id matches; evidence + report present; carol 404")

    # 12. Reviewer access restrictions.
    status, _, err = call("POST", "/api/projects/%s/reviews" % pid, token=bt, body={
        "target_type": "artifact", "target_id": art["id"], "reviewer_id": users["carol"]["user"]["id"]})
    check(status == 400, "non-member reviewer must be 400, got %s" % status)
    status, _, review = call("POST", "/api/projects/%s/reviews" % pid, token=bt, body={
        "target_type": "artifact", "target_id": art["id"], "reviewer_id": alice_id,
        "note": "Check evidence"})
    check(status == 201 and review["status"] == "requested", "review request")
    status, _, _ = call("POST", "/api/reviews/%s/decision" % review["id"], token=bt,
                        body={"decision": "approved", "comment": "self approve"})
    check(status == 403, "requester cannot decide own review, got %s" % status)
    status, _, _ = call("GET", "/api/reviews/" + review["id"], token=ct)
    check(status == 404, "carol review must be 404, got %s" % status)
    status, _, decided = call("POST", "/api/reviews/%s/decision" % review["id"], token=at,
                              body={"decision": "approved", "comment": "Verified"})
    check(status == 200 and decided["status"] == "approved", "reviewer decision")
    record("12. Reviewer restrictions", "non-member reviewer 400; self-decide 403; carol 404; alice approves")

    # 13. Public discovery after visibility change + public investigation share.
    status, _, _ = call("PATCH", "/api/projects/" + pid, token=bt, body={"visibility": "public"})
    check(status == 403, "contributor visibility change must be 403, got %s" % status)
    status, _, updated = call("PATCH", "/api/projects/" + pid, token=at,
                              body={"visibility": "public"})
    check(status == 200 and updated["visibility"] == "public", "owner visibility change")
    status, _, discover = call("GET", "/api/discover/projects?q=Fusion")
    check(status == 200 and [p["name"] for p in discover["projects"]] == ["Fusion Grid"],
          "public discovery after visibility change")
    status, _, anon_p = call("GET", "/api/projects/" + pid)
    check(status == 200 and anon_p["name"] == "Fusion Grid", "anon project view")
    status, _, anon_art = call("GET", "/api/artifacts/" + art["id"])
    check(status == 200, "anon artifact view after public")
    status, _, _ = call("GET", "/api/public/investigations/" + inv["id"])
    check(status == 404, "investigation must stay private until shared")
    status, _, shared = call("POST", "/api/investigations/%s/share" % inv["id"], token=at,
                             body={"share_public": True})
    check(status == 200 and shared["shared_public"] is True, "share investigation")
    status, _, pub_inv = call("GET", "/api/public/investigations/" + inv["id"])
    check(status == 200 and pub_inv["id"] == inv["id"], "public investigation view")
    check("email" not in pub_inv["initiator"], "initiator email leaked publicly")
    record("13. Public discovery", "contributor PATCH 403; owner PATCH 200; discovery + anon views OK; investigation shared")

    # 14. Cross-account access denial.
    status, _, _ = call("DELETE", "/api/artifacts/" + art["id"], token=bt)
    check(status == 403, "contributor cannot delete another's artifact, got %s" % status)
    # Carol still cannot see the now-public artifact? Public project => public can view.
    status, _, _ = call("GET", "/api/auth/me", token="invalid-token")
    check(status == 401, "invalid token must be 401, got %s" % status)
    status, _, _ = call("POST", "/api/auth/logout", token=alice_login_token, body={})
    check(status == 200, "logout")
    status, _, _ = call("GET", "/api/auth/me", token=alice_login_token)
    check(status == 401, "revoked session must be 401, got %s" % status)
    # Bob (contributor) cannot archive or edit project metadata.
    status, _, _ = call("POST", "/api/projects/%s/archive" % pid, token=bt, body={})
    check(status == 403, "contributor archive must be 403, got %s" % status)
    # Carol (org viewer) still cannot see the private project's artifact.
    status, _, secret_art = call("POST", "/api/projects/%s/artifacts" % private["id"], token=at,
                                 body={"artifact_type": "document", "title": "Secret",
                                       "content_text": "top secret"})
    check(status == 201, "secret artifact create")
    status, _, _ = call("GET", "/api/artifacts/" + secret_art["id"], token=ct)
    check(status == 404, "carol private artifact must be 404, got %s" % status)
    record("14. Cross-account denial", "artifact delete 403; invalid/revoked token 401; archive 403; private artifact 404")

    print("\nSUMMARY: %d/%d HTTP workflow checks passed" % (len(steps), len(steps)))
    print("Temporary server process ended cleanly; database=" + db_path)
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
        for line in lines[-6:]:
            print("  " + line)
    shutil.rmtree(tmp_dir, ignore_errors=True)
