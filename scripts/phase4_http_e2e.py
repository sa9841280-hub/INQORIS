"""Real HTTP end-to-end check for Phase 4 through the CLI `serve` command."""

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
tmp_dir = tempfile.mkdtemp(prefix="cm_p4_http_")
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

    # Register three accounts.
    users = {}
    for name in ("owner", "contributor", "observer"):
        email = name + "@example.com"
        status, _, data = call("POST", "/api/auth/register", body={
            "username": name, "email": email,
            "password": "StrongPass123!", "display_name": name.title()})
        check(status == 201, "register %s: %s" % (name, status))
        users[name] = {"token": data["token"], "user": data["user"], "email": email, "id": data["user"]["id"]}
    ot = users["owner"]["token"]
    ct = users["contributor"]["token"]
    vt = users["observer"]["token"]
    oid = users["owner"]["id"]
    cid = users["contributor"]["id"]
    record("1. Register 3 accounts", "owner/contributor/observer registered 201")

    # Owner creates public project + artifact.
    status, _, project = call("POST", "/api/projects", token=ot, body={
        "name": "Phase4 Project", "description": "Public research", "visibility": "public",
        "category": "Science", "tags": ["phase4", "demo"]})
    check(status == 201, "create project: %s" % status)
    pid = project["id"]
    status, _, art = call("POST", "/api/projects/%s/artifacts" % pid, token=ot, body={
        "artifact_type": "document", "title": "Spec", "content_text": "original text",
        "metadata": {"v": 1}})
    check(status == 201, "create artifact: %s" % status)
    aid = art["id"]
    record("2. Owner project + artifact", "public project 201, artifact v1 201")

    # Contributor discovers project.
    status, _, disc = call("GET", "/api/discover/projects?q=Phase4")
    check(status == 200 and [p["name"] for p in disc["projects"]] == ["Phase4 Project"],
          "discover failed: %s" % status)
    record("3. Contributor discovers project", "discover returns Phase4 Project")

    # Contributor submits contribution.
    status, _, contrib = call("POST", "/api/projects/%s/contributions" % pid, token=ct, body={
        "target_type": "artifact", "target_id": aid, "title": "Improve spec",
        "description": "add detail", "evidence": "lab note",
        "proposed_title": "Spec v2", "proposed_content_text": "original text\nmore",
        "proposed_metadata": {"v": 2}, "base_version": 1})
    check(status == 201 and contrib["status"] == "open", "submit contribution: %s" % status)
    contrib_id = contrib["id"]
    record("4. Contributor submits contribution", "contribution 201 status=open")

    # Owner receives notification.
    status, _, notifs = call("GET", "/api/notifications", token=ot)
    check(status == 200 and any("contribution" in (n["kind"] + n["message"]).lower() for n in notifs["notifications"]),
          "owner notification missing")
    record("5. Owner notification", "notification present")

    # Owner requests changes.
    status, _, dec = call("POST", "/api/contributions/%s/decision" % contrib_id, token=ot, body={
        "decision": "request_changes", "comment": "please clarify"})
    check(status == 200 and dec["status"] == "changes_requested", "request changes: %s" % status)
    record("6. Owner requests changes", "status=changes_requested")

    # Contributor submits new revision.
    status, _, rev = call("PATCH", "/api/contributions/%s" % contrib_id, token=ct, body={
        "evidence": "clarified", "change_message": "rev2"})
    check(status == 200 and rev["current_revision"] == 2 and rev["status"] == "open",
          "revise: %s" % status)
    record("7. Contributor revises", "revision 2, status=open")

    # Owner accepts.
    status, _, appr = call("POST", "/api/contributions/%s/decision" % contrib_id, token=ot, body={
        "decision": "approve", "comment": "ok"})
    check(status == 200 and appr["status"] == "approved", "approve: %s" % status)
    accepted_version = appr["accepted_version"]
    check(accepted_version is not None, "accepted_version missing")
    record("8. Owner accepts", "status=approved accepted_version=%s" % accepted_version)

    # Verify new artifact version created and original versions intact.
    status, _, versions = call("GET", "/api/artifacts/%s/versions" % aid, token=ot)
    check(status == 200, "versions: %s" % status)
    vnums = [v["version"] for v in versions["versions"]]
    check(accepted_version in vnums and 1 in vnums, "versions missing: %s" % vnums)
    v1 = [v for v in versions["versions"] if v["version"] == 1][0]
    check(v1["content_text"] == "original text", "v1 content changed")
    check(v1["author"]["id"] == oid, "v1 author changed")
    # current version authored by contributor
    status, _, art_now = call("GET", "/api/artifacts/%s" % aid, token=ot)
    check(art_now["current"]["author"]["id"] == cid, "contributor attribution missing")
    check(art_now["current"]["content_text"] == "original text\nmore", "applied content mismatch")
    record("9. Version + attribution", "v1 intact; new v authored by contributor")

    # Contributor notified.
    status, _, cnotifs = call("GET", "/api/notifications", token=ct)
    check(status == 200 and any("accepted" in n["message"].lower() for n in cnotifs["notifications"]),
          "contributor accept notification missing")
    record("10. Contributor notification", "accepted notification present")

    # Observer can see public info but cannot decide.
    status, _, _ = call("GET", "/api/projects/%s" % pid, token=vt)
    check(status == 200, "observer project view: %s" % status)
    status, _, _ = call("GET", "/api/artifacts/%s" % aid, token=vt)
    check(status == 200, "observer artifact view: %s" % status)
    status, _, _ = call("POST", "/api/contributions/%s/decision" % contrib_id, token=vt, body={
        "decision": "approve"})
    check(status in (403, 404), "observer decision should be denied, got %s" % status)
    # duplicate decision
    status, _, _ = call("POST", "/api/contributions/%s/decision" % contrib_id, token=ot, body={
        "decision": "reject"})
    check(status == 409, "duplicate decision should be 409, got %s" % status)
    record("11. Observer + duplicate decision", "observer view ok, decision denied, duplicate 409")

    # Rejection flow + withdraw + stale revision.
    status, _, art2 = call("POST", "/api/projects/%s/artifacts" % pid, token=ot, body={
        "artifact_type": "document", "title": "Spec2", "content_text": "t2"})
    aid2 = art2["id"]
    status, _, c_rej = call("POST", "/api/projects/%s/contributions" % pid, token=ct, body={
        "target_type": "artifact", "target_id": aid2, "title": "Bad", "proposed_content_text": "x",
        "base_version": 1})
    cid_rej = c_rej["id"]
    status, _, _ = call("POST", "/api/contributions/%s/decision" % cid_rej, token=ot, body={
        "decision": "reject", "comment": "no"})
    check(status == 200, "reject: %s" % status)
    # cannot revise rejected
    status, _, _ = call("PATCH", "/api/contributions/%s" % cid_rej, token=ct, body={"title": "x"})
    check(status == 409, "revise rejected should be 409, got %s" % status)
    # withdraw flow
    status, _, c_wd = call("POST", "/api/projects/%s/contributions" % pid, token=ct, body={
        "target_type": "artifact", "target_id": aid2, "title": "Wd", "proposed_content_text": "y",
        "base_version": 1})
    cid_wd = c_wd["id"]
    status, _, _ = call("POST", "/api/contributions/%s/withdraw" % cid_wd, token=ct, body={})
    check(status == 200, "withdraw: %s" % status)
    # stale revision: submit contribution then owner updates artifact, approval conflicts
    status, _, c_stale = call("POST", "/api/projects/%s/contributions" % pid, token=ct, body={
        "target_type": "artifact", "target_id": aid, "title": "Stale", "proposed_content_text": "z",
        "base_version": accepted_version})
    cid_stale = c_stale["id"]
    # owner updates artifact to create new version
    call("PATCH", "/api/artifacts/%s" % aid, token=ot, body={"base_version": accepted_version,
                                                              "content_text": "owner update"})
    status, _, _ = call("POST", "/api/contributions/%s/decision" % cid_stale, token=ot, body={
        "decision": "approve"})
    check(status == 409, "stale approval should be 409, got %s" % status)
    record("12. Reject/withdraw/stale", "reject 200, revise rejected 409, withdraw 200, stale approve 409")

    # Unauthorized contribution to private project.
    status, _, priv = call("POST", "/api/projects", token=ot, body={
        "name": "Private Proj", "visibility": "private"})
    ppid = priv["id"]
    status, _, priv_art = call("POST", "/api/projects/%s/artifacts" % ppid, token=ot, body={
        "artifact_type": "document", "title": "Secret", "content_text": "secret"})
    status, _, _ = call("POST", "/api/projects/%s/contributions" % ppid, token=ct, body={
        "target_type": "artifact", "target_id": priv_art["id"], "title": "x",
        "proposed_content_text": "y"})
    check(status in (403, 404), "private contribution should be denied, got %s" % status)
    record("13. Private contribution denied", "status=%s" % status)

    # Fork workflow.
    status, _, src = call("POST", "/api/projects", token=ot, body={
        "name": "Source Proj", "visibility": "public", "category": "Eng"})
    sid = src["id"]
    status, _, a1 = call("POST", "/api/projects/%s/artifacts" % sid, token=ot, body={
        "artifact_type": "document", "title": "Doc1", "content_text": "hello",
        "metadata": {"k": 1}})
    status, _, f_art = call("POST", "/api/projects/%s/artifacts" % sid, token=ot, body={
        "artifact_type": "file", "title": "File1", "filename": "a.txt",
        "content_base64": base64.b64encode(b"filedata").decode("ascii")})
    # fork
    status, _, forked = call("POST", "/api/projects/%s/fork" % sid, token=ct, body={
        "name": "Forked Proj", "visibility": "private"})
    check(status == 201, "fork: %s" % status)
    fid = forked["id"]
    check(forked["forked_from_project_id"] == sid, "fork source missing")
    # lineage
    status, _, lin = call("GET", "/api/projects/%s/lineage" % fid, token=ct)
    check(status == 200 and lin["source"]["id"] == sid, "lineage source: %s" % status)
    check(lin["forked_by"]["id"] == cid, "fork creator missing")
    record("14. Fork + lineage", "fork 201, lineage source ok, creator ok")

    # Compare artifact contents and file bytes.
    status, _, f_arts = call("GET", "/api/projects/%s/artifacts" % fid, token=ct)
    check(status == 200 and len(f_arts["artifacts"]) == 2, "fork artifacts: %s" % len(f_arts["artifacts"]))
    f_doc = [a for a in f_arts["artifacts"] if a["title"] == "Doc1"][0]
    status, _, f_doc_detail = call("GET", "/api/artifacts/%s" % f_doc["id"], token=ct)
    check(f_doc_detail["current"]["content_text"] == "hello", "fork doc content mismatch")
    f_file = [a for a in f_arts["artifacts"] if a["title"] == "File1"][0]
    status, _, f_file_detail = call("GET", "/api/artifacts/%s" % f_file["id"], token=ct)
    ffid = f_file_detail["current"]["file"]["id"]
    status, _, fb = call("GET", "/api/files/%s/download" % ffid, token=ct)
    check(status == 200 and fb == b"filedata", "fork file bytes mismatch")
    record("15. Fork content/bytes", "doc text + file bytes match source")

    # Original contributors attribution in lineage.
    status, _, lin2 = call("GET", "/api/projects/%s/lineage" % sid, token=ot)
    check(status == 200 and len(lin2["derived"]) == 1, "derived list: %s" % len(lin2["derived"]))
    check(any(c["id"] == oid for c in lin2["original_contributors"]), "original contributor missing")
    record("16. Original contributors", "derived project listed, contributor attributed")

    # Modify original, verify fork unchanged.
    call("PATCH", "/api/artifacts/%s" % a1["id"], token=ot, body={"base_version": 1, "content_text": "changed original"})
    status, _, f_doc_detail2 = call("GET", "/api/artifacts/%s" % f_doc["id"], token=ct)
    check(f_doc_detail2["current"]["content_text"] == "hello", "fork changed with original")
    # Modify fork, verify original unchanged.
    call("PATCH", "/api/artifacts/%s" % f_doc["id"], token=ct, body={"base_version": 1, "content_text": "changed fork"})
    status, _, orig_doc = call("GET", "/api/artifacts/%s" % a1["id"], token=ot)
    check(orig_doc["current"]["content_text"] == "changed original", "original changed with fork")
    record("17. Fork independence", "original and fork independent")

    # Unauthorized fork attempts.
    status, _, priv = call("POST", "/api/projects", token=ot, body={"name": "Priv", "visibility": "private"})
    status, _, _ = call("POST", "/api/projects/%s/fork" % priv["id"], token=ct, body={"name": "X"})
    check(status in (403, 404), "private fork should be denied, got %s" % status)
    # archived
    call("POST", "/api/projects/%s/archive" % src["id"], token=ot, body={})
    status, _, _ = call("POST", "/api/projects/%s/fork" % src["id"], token=ct, body={"name": "Y"})
    check(status in (403, 404), "archived fork should be denied, got %s" % status)
    record("18. Unauthorized forks", "private/archived fork denied")

    # Reusable knowledge.
    status, _, k = call("POST", "/api/projects/%s/knowledge" % pid, token=ot, body={
        "asset_type": "research_finding", "title": "Knowledge 1", "content_text": "fact",
        "validation_status": "human_authored", "ai_generated": False,
        "source_artifact_id": aid, "source_version": accepted_version})
    check(status == 201, "publish knowledge: %s" % status)
    kid = k["id"]
    check(k["source_project"]["id"] == pid, "knowledge source project missing")
    check(k["source_artifact_id"] == aid, "knowledge source artifact missing")
    check(k["source_version"] == accepted_version, "knowledge source version missing")
    # AI-generated cannot be elevated.
    status, _, kai = call("POST", "/api/projects/%s/knowledge" % pid, token=ot, body={
        "asset_type": "research_finding", "title": "AI", "content_text": "x",
        "validation_status": "ai_generated", "ai_generated": True})
    check(status == 201, "ai knowledge: %s" % status)
    ka_id = kai["id"]
    status, _, _ = call("PATCH", "/api/knowledge/%s" % ka_id, token=ot, body={
        "validation_status": "experimentally_evaluated"})
    check(status == 400, "AI elevation via PATCH should be 400, got %s" % status)
    # discovery
    status, _, klist = call("GET", "/api/knowledge?q=Knowledge")
    check(status == 200 and any(a["id"] == kid for a in klist["assets"]), "knowledge discovery missing")
    # private source knowledge not public
    status, _, pk = call("POST", "/api/projects/%s/knowledge" % ppid, token=ot, body={
        "asset_type": "other", "title": "Secret K", "content_text": "x",
        "visibility": "project"})
    check(status == 201, "private knowledge: %s" % status)
    status, _, klist2 = call("GET", "/api/knowledge")
    check(not any(a["id"] == pk["id"] for a in klist2["assets"]), "private knowledge leaked")
    record("19. Reusable knowledge", "publish 201, provenance ok, AI elevation 400, discovery ok, private hidden")

    # Investigation references knowledge.
    status, _, invk = call("POST", "/api/projects/%s/investigations" % pid, token=ot, body={
        "domain": "engineering", "seed": 1, "n_candidates": 5,
        "knowledge_asset_ids": [kid]})
    check(status == 201, "investigation with knowledge: %s" % status)
    check(kid in (invk.get("config") or {}).get("knowledge_asset_ids", []),
          "knowledge_asset_ids not preserved")
    record("20. Investigation knowledge refs", "knowledge_asset_ids preserved in config")

    # Invalid knowledge asset rejected.
    status, _, _ = call("POST", "/api/projects/%s/investigations" % pid, token=ot, body={
        "domain": "engineering", "seed": 1, "knowledge_asset_ids": ["nope"]})
    check(status in (400, 404), "invalid knowledge ref should be denied, got %s" % status)
    record("21. Invalid knowledge ref", "status=%s" % status)

    # Archive source project does not corrupt knowledge provenance.
    # (knowledge remains viewable with source project archived)
    call("POST", "/api/projects/%s/restore" % src["id"], token=ot, body={})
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
        for line in lines[-6:]:
            print("  " + line)
    shutil.rmtree(tmp_dir, ignore_errors=True)
