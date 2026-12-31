#!/usr/bin/env python3
"""Round 185 / INQORIS-CRISP-DESIGN-02 Cycle 4 reproducible performance benchmark.

Same fresh SQLite schema and 55 seeded workflow.execution rows as
scripts/round180_perf.py, expanded to 20 trials per metric reporting median
and p95 (nearest-rank), plus environment metadata and request counts.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

os.environ.setdefault("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", "1")
ROOT = Path(__file__).resolve().parents[1]
TRIALS = 20

SERVER_SNIPPET = r"""
import json, os, sqlite3, sys, threading, urllib.error, urllib.request
sys.path.insert(0, sys.argv[1])
from chaosmind.collab.server import create_server

db_path, storage_dir = sys.argv[2], sys.argv[3]
httpd, _ = create_server(db_path=db_path, storage_dir=storage_dir, host="127.0.0.1", port=0)
conn = sqlite3.connect(db_path)
conn.execute(
    "UPDATE plans SET limits_json = ?",
    (json.dumps({"max_api_keys": 5, "api_keys": 5, "max_seats": 5, "seats": 5, "max_operations_per_month": 500, "operations_per_month": 500}),),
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
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))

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


def pct(samples: list[float], p: float) -> float:
    ordered = sorted(samples)
    idx = max(0, min(len(ordered) - 1, math.ceil((p / 100.0) * len(ordered)) - 1))
    return ordered[idx]


def summarize(samples: list[float]) -> dict:
    return {
        "n": len(samples),
        "min": round(min(samples), 1),
        "median": round(statistics.median(samples), 1),
        "p95": round(pct(samples, 95), 1),
        "max": round(max(samples), 1),
        "samples": [round(x, 1) for x in samples],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default="current")
    parser.add_argument("--trials", type=int, default=TRIALS)
    parser.add_argument("--out", default=str(ROOT / "docs" / "evidence" / "design02" / "cycle4" / "perf_results.json"))
    args = parser.parse_args()

    from playwright.sync_api import sync_playwright

    tmp_dir = Path(tempfile.mkdtemp(prefix="inqoris-perf-r185-"))
    proc = subprocess.Popen(
        [sys.executable, "-c", SERVER_SNIPPET, str(ROOT / "src"),
         str(tmp_dir / "platform.db"), str(tmp_dir / "uploads")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError(f"perf server failed: {proc.stderr.read()}")
        info = json.loads(line)
        base, token, proj_id = info["base"], info["token"], info["project_id"]

        def timed_get(path: str) -> float:
            req = urllib.request.Request(base + path, headers={"Authorization": "Bearer " + token})
            t0 = time.perf_counter()
            with urllib.request.urlopen(req, timeout=30) as resp:
                resp.read()
            return (time.perf_counter() - t0) * 1000.0

        # Warm up once
        timed_get("/api/operations")
        timed_get(f"/api/projects/{proj_id}/executions?limit=50")
        ops_ms = [timed_get("/api/operations") for _ in range(args.trials)]
        exec_ms = [timed_get(f"/api/projects/{proj_id}/executions?limit=50") for _ in range(args.trials)]

        shell_load_ms: list[float] = []
        home_fmp_ms: list[float] = []
        start_to_live_ms: list[float] = []
        boot_api_counts: list[int] = []
        boot_api_paths: list[str] = []

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            # Warm one browser context so Chromium cold-start is excluded consistently
            warm_ctx = browser.new_context(viewport={"width": 1366, "height": 768})
            warm_ctx.add_init_script(f"sessionStorage.setItem('chaosmind_platform_token', {json.dumps(token)});")
            wp = warm_ctx.new_page()
            wp.goto(base + "/", wait_until="load")
            wp.wait_for_selector("#home-workspace:not(.hidden) .recent-row", timeout=15000)
            wp.wait_for_timeout(300)
            wp.close()
            warm_ctx.close()

            for trial in range(args.trials):
                ctx = browser.new_context(viewport={"width": 1366, "height": 768})
                ctx.add_init_script(f"sessionStorage.setItem('chaosmind_platform_token', {json.dumps(token)});")
                page = ctx.new_page()
                req_paths: list[str] = []
                page.on("request", lambda r: req_paths.append(r.url.replace(base, "")) if "/api/" in r.url else None)

                t0 = time.perf_counter()
                page.goto(base + "/", wait_until="load")
                shell_load_ms.append((time.perf_counter() - t0) * 1000.0)

                page.wait_for_selector("#home-workspace:not(.hidden) .recent-row", timeout=15000)
                home_fmp_ms.append((time.perf_counter() - t0) * 1000.0)
                page.wait_for_timeout(150)
                boot_api_counts.append(len(req_paths))
                if trial == 0:
                    boot_api_paths = list(req_paths)

                # Start a run -> first live UI state rendered
                page.evaluate(f"() => window.InqorisOps.openWorkspace('workflow.execution', {json.dumps(proj_id)})")
                page.wait_for_selector("#view-operation:not(.hidden)", timeout=15000)
                page.wait_for_function("() => document.getElementById('operation-project').value !== ''", timeout=15000)
                t_run = time.perf_counter()
                page.click("#operation-run")
                page.wait_for_selector("#operation-live .live-status-row .badge", timeout=15000)
                start_to_live_ms.append((time.perf_counter() - t_run) * 1000.0)

                page.close()
                ctx.close()
            browser.close()

        result = {
            "label": args.label,
            "trials": args.trials,
            "env": {
                "os": platform.platform(),
                "python": platform.python_version(),
                "cpu": platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER", "unknown"),
                "cpus": os.cpu_count(),
                "viewport": "1366x768",
                "seeded_executions": 55,
            },
            "boot_api_requests_median": round(statistics.median(boot_api_counts), 1),
            "boot_api_paths_sample": boot_api_paths,
            "shell_load_ms": summarize(shell_load_ms),
            "home_first_paint_ms": summarize(home_fmp_ms),
            "start_a_run_ms": summarize(start_to_live_ms),
            "api_operations_ms": summarize(ops_ms),
            "api_executions_ms": summarize(exec_ms),
            "targets": {"shell_load_ms": 100.0, "home_first_paint_ms": 200.0, "start_a_run_ms": 60.0},
        }
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps({
            "label": result["label"],
            "boot_api_requests_median": result["boot_api_requests_median"],
            "boot_api_paths_sample": result["boot_api_paths_sample"],
            "shell_load_ms": {"median": result["shell_load_ms"]["median"], "p95": result["shell_load_ms"]["p95"]},
            "home_first_paint_ms": {"median": result["home_first_paint_ms"]["median"], "p95": result["home_first_paint_ms"]["p95"]},
            "start_a_run_ms": {"median": result["start_a_run_ms"]["median"], "p95": result["start_a_run_ms"]["p95"]},
            "api_operations_ms": {"median": result["api_operations_ms"]["median"], "p95": result["api_operations_ms"]["p95"]},
            "api_executions_ms": {"median": result["api_executions_ms"]["median"], "p95": result["api_executions_ms"]["p95"]},
        }, indent=2))
        return 0
    finally:
        try:
            proc.stdin.write("\n")
            proc.stdin.flush()
        except Exception:
            pass
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
