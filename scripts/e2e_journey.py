#!/usr/bin/env python3
"""Self-contained end-to-end user journey check against a fresh server.

Starts a real HTTP server on an ephemeral port using a brand-new temporary
directory and SQLite database (never touches ``.inqoris/`` or existing data),
walks one complete user journey over HTTP, prints every request/status/key
response summary, cleans up, and exits non-zero on any failure or timeout.

Run:
    PYTHONPATH=src python scripts/e2e_journey.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from chaosmind.collab.server import create_server  # noqa: E402

TERMINAL_STATES = {"succeeded", "failed", "unknown", "cancelled"}


def _http_json(
    opener: urllib.request.OpenerDirector,
    base: str,
    method: str,
    path: str,
    *,
    token: Optional[str] = None,
    payload: Optional[Dict[str, Any]] = None,
    timeout: float = 30.0,
) -> Tuple[int, Any]:
    headers: Dict[str, str] = {"Accept": "application/json"}
    body: Optional[bytes] = None
    if token:
        headers["Authorization"] = "Bearer " + token
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        base + path, data=body, headers=headers, method=method
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            data = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            data = raw
        return exc.code, data


def _log(method: str, path: str, status: int, summary: Any) -> None:
    print(f"{method} {path} -> {status} | {json.dumps(summary, sort_keys=True)}")


def _assert(cond: bool, message: str) -> None:
    if not cond:
        raise RuntimeError(message)


def run_journey(poll_timeout: float = 30.0) -> int:
    prev_roots = os.environ.get("CHAOSMIND_ANALYSIS_ROOTS")
    with tempfile.TemporaryDirectory(
        prefix="inqoris-e2e-journey-", ignore_cleanup_errors=True
    ) as tmp:
        tmp_path = Path(tmp)
        sample_dir = tmp_path / "sample_pkg"
        sample_dir.mkdir()
        (sample_dir / "__init__.py").write_text("", encoding="utf-8")
        (sample_dir / "lib.py").write_text(
            "def add(left, right):\n    return left + right\n",
            encoding="utf-8",
        )
        (sample_dir / "app.py").write_text(
            "from lib import add\n\ndef main():\n    return add(1)\n",
            encoding="utf-8",
        )
        out_dir = tmp_path / "reports"
        os.environ["CHAOSMIND_ANALYSIS_ROOTS"] = str(tmp_path)

        db_path = tmp_path / "platform.db"
        storage_dir = tmp_path / "uploads"
        httpd, svc = create_server(
            db_path=str(db_path),
            storage_dir=str(storage_dir),
            host="127.0.0.1",
            port=0,
            access_log=False,
        )
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        try:
            # 1. Register user and sign in.
            username = "e2e_user"
            email = "e2e_user@example.com"
            password = "e2e-password-123"
            st, reg = _http_json(
                opener,
                base,
                "POST",
                "/api/v1/auth/register",
                payload={
                    "username": username,
                    "email": email,
                    "password": password,
                },
            )
            _log("POST", "/api/v1/auth/register", st, {
                "user_id": (reg or {}).get("user", {}).get("id"),
                "username": (reg or {}).get("user", {}).get("username"),
            })
            _assert(st == 201, f"register failed: {st} {reg}")

            st, login = _http_json(
                opener,
                base,
                "POST",
                "/api/v1/auth/login",
                payload={"identifier": username, "password": password},
            )
            _log("POST", "/api/v1/auth/login", st, {
                "user_id": (login or {}).get("user", {}).get("id"),
                "has_token": bool((login or {}).get("token")),
            })
            _assert(st == 200 and login.get("token"), f"login failed: {st} {login}")
            token = login["token"]

            # 2. Create project.
            st, proj = _http_json(
                opener,
                base,
                "POST",
                "/api/v1/projects",
                token=token,
                payload={"name": "E2E Journey Project", "visibility": "private"},
            )
            _log("POST", "/api/v1/projects", st, {
                "id": (proj or {}).get("id"),
                "slug": (proj or {}).get("slug"),
                "visibility": (proj or {}).get("visibility"),
            })
            _assert(st == 201 and proj.get("id"), f"create project failed: {st} {proj}")
            project_id = proj["id"]

            # 3. List operations registry and pick a real operation.
            st, ops = _http_json(
                opener, base, "GET", "/api/v1/operations", token=token
            )
            op_names = (ops or {}).get("operations") or []
            _log("GET", "/api/v1/operations", st, {"operations": op_names})
            _assert(st == 200 and len(op_names) > 0, f"operations list failed: {st} {ops}")
            chosen_op = (
                "workflow.code.review"
                if "workflow.code.review" in op_names
                else op_names[0]
            )

            # 4. Create execution.
            req_body: Dict[str, Any] = {
                "operation": chosen_op,
                "domain": "software_debugging",
                "idempotency_key": "e2e-journey-1",
            }
            if chosen_op == "workflow.code.review":
                req_body["request"] = {
                    "root": str(sample_dir),
                    "out_dir": str(out_dir),
                    "title": "E2E Journey Code Review",
                }
            else:
                req_body["request"] = {}
            create_path = f"/api/v1/projects/{project_id}/executions"
            st, created = _http_json(
                opener, base, "POST", create_path, token=token, payload=req_body
            )
            _log("POST", create_path, st, {
                "id": (created or {}).get("id"),
                "operation": (created or {}).get("operation"),
                "status": (created or {}).get("status"),
            })
            _assert(st == 201 and created.get("id"), f"create execution failed: {st} {created}")
            execution_id = created["id"]

            # 5. Run execution and poll until terminal state.
            run_path = f"/api/v1/executions/{execution_id}/run"
            st, run_res = _http_json(opener, base, "POST", run_path, token=token)
            _log("POST", run_path, st, {
                "id": (run_res or {}).get("id"),
                "status": (run_res or {}).get("status"),
                "attempt_count": (run_res or {}).get("attempt_count"),
            })
            _assert(st == 200, f"run execution failed: {st} {run_res}")

            get_path = f"/api/v1/executions/{execution_id}"
            deadline = time.monotonic() + poll_timeout
            detail: Dict[str, Any] = {}
            while True:
                st, detail = _http_json(opener, base, "GET", get_path, token=token)
                _assert(st == 200, f"get execution failed: {st} {detail}")
                if detail.get("status") in TERMINAL_STATES:
                    break
                if time.monotonic() >= deadline:
                    raise RuntimeError(
                        f"execution {execution_id} timed out in status {detail.get('status')}"
                    )
                time.sleep(0.05)

            _log("GET", get_path, st, {
                "id": detail.get("id"),
                "operation": detail.get("operation"),
                "status": detail.get("status"),
                "attempt_count": detail.get("attempt_count"),
                "failure_code": detail.get("failure_code"),
                "parent_execution_id": detail.get("parent_execution_id"),
                "error": detail.get("error"),
            })
            _assert(
                detail.get("status") == "succeeded",
                f"execution ended in {detail.get('status')}: {detail.get('error')}",
            )

            # 6. Fetch steps and children.
            steps_path = f"/api/v1/executions/{execution_id}/steps"
            st, steps_doc = _http_json(opener, base, "GET", steps_path, token=token)
            _log("GET", steps_path, st, {
                "count": (steps_doc or {}).get("count"),
                "steps": [
                    {
                        "step_name": s.get("step_name"),
                        "operation": s.get("operation"),
                        "status": s.get("status"),
                        "attempt": s.get("attempt"),
                    }
                    for s in ((steps_doc or {}).get("steps") or [])
                ],
            })
            _assert(st == 200, f"get steps failed: {st} {steps_doc}")

            children_path = f"/api/v1/executions/{execution_id}/children"
            st, children_doc = _http_json(
                opener, base, "GET", children_path, token=token
            )
            _log("GET", children_path, st, {
                "count": len((children_doc or {}).get("children") or []),
                "children": (children_doc or {}).get("children") or [],
            })
            _assert(st == 200, f"get children failed: {st} {children_doc}")

            # Check stored result_json and generated report file (if any).
            row = svc.db.conn.execute(
                "SELECT result_json FROM workflow_executions WHERE id = ?",
                (execution_id,),
            ).fetchone()
            result_obj = json.loads(row["result_json"]) if row and row["result_json"] else None
            report_exists = False
            report_preview = ""
            if isinstance(result_obj, dict) and result_obj.get("report_path"):
                rp = Path(result_obj["report_path"])
                report_exists = rp.is_file()
                if report_exists:
                    report_preview = rp.read_text(encoding="utf-8")[:500]
            print("STORED_RESULT | " + json.dumps({
                "workflow": (result_obj or {}).get("workflow"),
                "summary": (result_obj or {}).get("summary"),
                "findings": (result_obj or {}).get("findings"),
                "report_path_exists": report_exists,
                "report_sha256": (result_obj or {}).get("report_sha256"),
            }, sort_keys=True))
            if report_preview:
                print("REPORT_PREVIEW:\n" + report_preview)
            return 0
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)
            svc.close()
            if prev_roots is None:
                os.environ.pop("CHAOSMIND_ANALYSIS_ROOTS", None)
            else:
                os.environ["CHAOSMIND_ANALYSIS_ROOTS"] = prev_roots


def main() -> int:
    try:
        return run_journey()
    except Exception as exc:  # noqa: BLE001
        print(f"E2E_JOURNEY_FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
