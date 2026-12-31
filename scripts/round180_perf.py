"""Round 180 Part 3: Measure real performance before (ad8ed35) vs after (branch HEAD).

Uses the exact same fresh database schema, 55 seeded executions on one project,
same local machine, and 3 trials per measurement, reporting medians.
"""

from __future__ import annotations

import json
import os
import shutil
import statistics
import subprocess
import sys
import time
import urllib.request

os.environ.setdefault("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", "1")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_JSON = os.path.join(ROOT, "scratchpad", "r180_perf_results.json")
TEMP_BASE = os.path.join(os.environ["TEMP"], "inqoris-perf-r180")
TRIALS = 3

SERVER_SNIPPET = r"""
import json, os, sqlite3, sys, threading, time, urllib.error, urllib.request
sys.path.insert(0, sys.argv[1])
from chaosmind.collab.server import create_server

db_path, storage_dir = sys.argv[2], sys.argv[3]
httpd, _ = create_server(db_path=db_path, storage_dir=storage_dir, host="127.0.0.1", port=0)
# Allow seeding 55 runs in this isolated benchmark DB identically on both commits.
conn = sqlite3.connect(db_path)
conn.execute(
    "UPDATE plans SET limits_json = ?",
    (json.dumps({"max_api_keys": 5, "api_keys": 5, "max_seats": 5, "seats": 5, "max_operations_per_month": 200, "operations_per_month": 200}),),
)
conn.commit()
conn.close()
base = f"http://127.0.0.1:{httpd.server_address[1]}"
threading.Thread(target=httpd.serve_forever, daemon=True).start()

def api(method, path, body=None, token=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body_txt = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"{method} {path} -> HTTP {exc.code}: {body_txt}") from exc

_, reg = api("POST", "/api/auth/register", {
    "username": "perfuser", "email": "perf@example.com", "password": "Password123!", "display_name": "Perf User"
})
token = reg["token"]
_, proj = api("POST", "/api/projects", {"name": "Perf Project", "visibility": "private"}, token=token)
for i in range(55):
    api("POST", f"/api/projects/{proj['id']}/executions", {
        "domain": "software_debugging", "request": {}, "operation": "workflow.execution", "idempotency_key": f"perf-{i}"
    }, token=token)

print(json.dumps({"base": base, "token": token, "project_id": proj["id"]}), flush=True)
sys.stdin.readline()
httpd.shutdown()
"""


def measure_target(label: str, repo_dir: str, is_after: bool) -> dict:
    from playwright.sync_api import sync_playwright

    data_dir = os.path.join(TEMP_BASE, f"data_{label}")
    if os.path.isdir(data_dir):
        shutil.rmtree(data_dir)
    os.makedirs(data_dir)

    proc = subprocess.Popen(
        [sys.executable, "-c", SERVER_SNIPPET, os.path.join(repo_dir, "src"),
         os.path.join(data_dir, "platform.db"), os.path.join(data_dir, "uploads")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError(f"perf server ({label}) failed: {proc.stderr.read()}")
        info = json.loads(line)
        base, token, proj_id = info["base"], info["token"], info["project_id"]

        def timed_get(path: str) -> float:
            req = urllib.request.Request(base + path, headers={"Authorization": "Bearer " + token})
            t0 = time.perf_counter()
            with urllib.request.urlopen(req, timeout=30) as resp:
                resp.read()
            return (time.perf_counter() - t0) * 1000.0

        # Warm one call then measure TRIALS
        timed_get("/api/operations")
        ops_ms = [timed_get("/api/operations") for _ in range(TRIALS)]
        exec_ms = [timed_get(f"/api/projects/{proj_id}/executions?limit=50") for _ in range(TRIALS)]

        shell_load_ms = []
        home_fmp_ms = []
        start_to_live_ms = []

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            for trial in range(TRIALS):
                ctx = browser.new_context(viewport={"width": 1366, "height": 768})
                ctx.add_init_script(f"sessionStorage.setItem('chaosmind_platform_token', {json.dumps(token)});")
                page = ctx.new_page()

                t0 = time.perf_counter()
                page.goto(base + "/", wait_until="load")
                shell_load_ms.append((time.perf_counter() - t0) * 1000.0)

                # Wait for meaningful Home content on both before (ad8ed35) and after (HEAD)
                if is_after:
                    page.wait_for_selector("#home-returning:not(.hidden) .home-card", timeout=15000)
                else:
                    page.wait_for_selector("#app-panel:not(.hidden), #view-discover:not(.hidden), #discover-results", timeout=15000)
                home_fmp_ms.append((time.perf_counter() - t0) * 1000.0)

                # Measure pressing Start a run -> first live state rendered
                if is_after:
                    page.evaluate(f"() => window.InqorisOps.openWorkspace('workflow.execution', {json.dumps(proj_id)})")
                    page.wait_for_selector("#view-operation:not(.hidden)", timeout=15000)
                    page.wait_for_function("() => document.getElementById('operation-project').value !== ''", timeout=15000)
                    t_run = time.perf_counter()
                    page.click("#operation-run")
                    page.wait_for_selector("#operation-live .live-status-row .badge", timeout=15000)
                    start_to_live_ms.append((time.perf_counter() - t_run) * 1000.0)
                else:
                    # Before redesign: open Executions tab and submit Start a run form
                    page.evaluate("""() => {
                        const btn = document.querySelector('[data-view="executions"], .tab[data-view="executions"]');
                        if (btn) btn.click();
                    }""")
                    page.wait_for_selector("#execution-create-form", timeout=15000)
                    page.wait_for_timeout(400)
                    t_run = time.perf_counter()
                    page.locator("#execution-create-form button[type='submit']").click()
                    page.wait_for_function("""() => {
                        const m = document.getElementById('execution-create-message');
                        return m && m.textContent.trim().length > 0;
                    }""", timeout=15000)
                    start_to_live_ms.append((time.perf_counter() - t_run) * 1000.0)

                page.close()
                ctx.close()
            browser.close()

        return {
            "label": label,
            "shell_load_ms": {"samples": [round(x, 1) for x in shell_load_ms], "median": round(statistics.median(shell_load_ms), 1)},
            "home_fmp_ms": {"samples": [round(x, 1) for x in home_fmp_ms], "median": round(statistics.median(home_fmp_ms), 1)},
            "get_operations_ms": {"samples": [round(x, 1) for x in ops_ms], "median": round(statistics.median(ops_ms), 1)},
            "get_executions_50_ms": {"samples": [round(x, 1) for x in exec_ms], "median": round(statistics.median(exec_ms), 1)},
            "start_to_live_ms": {"samples": [round(x, 1) for x in start_to_live_ms], "median": round(statistics.median(start_to_live_ms), 1)},
        }
    finally:
        try:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.write("\n")
                proc.stdin.flush()
        except OSError:
            pass
        proc.wait(timeout=10)


def main():
    os.makedirs(TEMP_BASE, exist_ok=True)
    before_dir = os.path.join(TEMP_BASE, "before_ad8ed35")
    if not os.path.isdir(before_dir):
        subprocess.check_call(["git", "-C", ROOT, "clone", "--no-checkout", ROOT, before_dir])
        subprocess.check_call(["git", "-C", before_dir, "checkout", "--detach", "ad8ed35"])

    before = measure_target("before_ad8ed35", before_dir, False)
    after = measure_target("after_head", ROOT, True)

    result = {"trials": TRIALS, "before": before, "after": after}
    with open(OUT_JSON, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
