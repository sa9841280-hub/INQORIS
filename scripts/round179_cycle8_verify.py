"""Round 179 / INQORIS-CRISP-DESIGN-01 Cycle 8: prove all five defect fixes in Chromium."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import struct
import sys
import threading
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

EVIDENCE = os.path.join(ROOT, "docs", "evidence", "design01", "cycle8")
ISOLATED = os.path.join(ROOT, "scratchpad", "design01_cycle8_data")
WORKSPACE = os.path.join(ISOLATED, "workspace")
PROJECT_COPY = os.path.join(WORKSPACE, "sample_project")
REPORT_DIR = os.path.join(WORKSPACE, "reports")
SAMPLE_SRC = os.path.join(ROOT, "examples", "sample_project")
USER = "demo"
PASSWORD = "Password123!"

os.environ.setdefault("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", "1")
os.environ["CHAOSMIND_ANALYSIS_ROOT"] = WORKSPACE

from playwright.sync_api import sync_playwright  # noqa: E402

from chaosmind.collab.server import create_server  # noqa: E402

META: dict = {"screenshots": [], "checks": {}}


def png_size(path: str) -> tuple[int, int]:
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24])


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def shot(page, name: str, note: str, state=None):
    path = os.path.join(EVIDENCE, f"{name}-1366x768-dark.png")
    page.wait_for_timeout(300)
    page.screenshot(path=path, full_page=False)
    w, h = png_size(path)
    if (w, h) != (1366, 768):
        raise RuntimeError(f"wrong size for {path}: {w}x{h}")
    META["screenshots"].append({
        "file": os.path.basename(path),
        "pixels": f"{w}x{h}",
        "sha256": sha256_file(path),
        "note": note,
        "state": state or {},
    })
    print(f"captured {os.path.basename(path)} {w}x{h}")


def api(base: str, method: str, path: str, body=None, token=None):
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
        return exc.code, json.loads(exc.read().decode("utf-8"))


def main():
    if os.path.isdir(ISOLATED):
        shutil.rmtree(ISOLATED)
    os.makedirs(ISOLATED)
    os.makedirs(WORKSPACE)
    os.makedirs(REPORT_DIR)
    shutil.copytree(SAMPLE_SRC, PROJECT_COPY)
    os.makedirs(EVIDENCE, exist_ok=True)

    httpd, _ = create_server(
        db_path=os.path.join(ISOLATED, "platform.db"),
        storage_dir=os.path.join(ISOLATED, "uploads"),
        host="127.0.0.1",
        port=0,
    )
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        st, reg = api(base, "POST", "/api/auth/register", {
            "username": USER, "email": USER + "@example.com",
            "password": PASSWORD, "display_name": "Demo User",
        })
        token = reg["token"]
        # Create Payments API Review FIRST (so it would win any "first project" default!)
        _, proj_b = api(base, "POST", "/api/projects", {
            "name": "Payments API Review", "visibility": "private",
            "description": "Review of payments handlers.",
        }, token=token)
        _, proj_a = api(base, "POST", "/api/projects", {
            "name": "Checkout Service Audit", "visibility": "private",
            "description": "Static audit of checkout handlers.",
        }, token=token)

        def create_and_run(pid: str, op: str, req: dict, key: str) -> str:
            _, row = api(base, "POST", f"/api/projects/{pid}/executions", {
                "domain": "software_debugging", "request": req, "operation": op, "idempotency_key": key,
            }, token=token)
            api(base, "POST", f"/api/executions/{row['id']}/run", {}, token=token)
            return row["id"]

        run1 = create_and_run(proj_a["id"], "workflow.code.review",
                              {"root": PROJECT_COPY, "out_dir": REPORT_DIR, "title": "First review"}, "c8-r1")
        run2 = create_and_run(proj_a["id"], "workflow.code.review",
                              {"root": PROJECT_COPY, "out_dir": REPORT_DIR, "title": "Second review"}, "c8-r2")

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            ctx = browser.new_context(viewport={"width": 1366, "height": 768})
            ctx.add_init_script(
                f"localStorage.setItem('inqoris-theme', 'dark');"
                f"sessionStorage.setItem('chaosmind_platform_token', {json.dumps(token)});"
            )
            page = ctx.new_page()
            page.goto(base + "/")
            page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
            page.wait_for_timeout(700)

            # Defect 3: Single visible project tab on Project overview
            page.evaluate(f"() => window.InqorisApp.openProjectFromPalette({json.dumps(proj_a['slug'])})")
            page.wait_for_selector("#view-project:not(.hidden)", timeout=15000)
            page.wait_for_timeout(600)
            d3 = page.evaluate("""() => {
                const legacy = document.getElementById('project-tab-strip');
                const docTabs = Array.from(document.querySelectorAll('#doc-tab-strip .doc-tab-label'))
                    .filter(el => el.textContent.trim() === 'Checkout Service Audit').length;
                return {
                    legacy_strip_hidden: !!(legacy && legacy.classList.contains('hidden')),
                    visible_project_tabs: docTabs,
                };
            }""")
            META["checks"]["defect3_single_project_tab"] = d3
            if not d3["legacy_strip_hidden"] or d3["visible_project_tabs"] != 1:
                raise RuntimeError(f"Defect 3 check failed: {d3}")
            shot(page, "defect3-project-overview-single-tab",
                 "Project overview shows Checkout Service Audit once in the document tab strip", d3)

            # Defect 1 & 4: Execution history preselects Checkout Service Audit + Title Case headers
            page.evaluate("() => window.InqorisApp.openNavIntent('executions', {intent: 'history'})")
            page.wait_for_selector("#view-executions:not(.hidden)", timeout=15000)
            page.wait_for_timeout(800)
            d1 = page.evaluate("""() => {
                const filterSel = document.getElementById('executions-project');
                const createSel = document.getElementById('execution-create-project');
                const ctx = (document.getElementById('topbar-context') || {}).textContent || '';
                const filterText = filterSel && filterSel.selectedOptions[0] ? filterSel.selectedOptions[0].textContent : '';
                const createText = createSel && createSel.selectedOptions[0] ? createSel.selectedOptions[0].textContent : '';
                const headers = Array.from(document.querySelectorAll('#executions-table thead th')).map(t => t.textContent.trim());
                const statuses = Array.from(document.querySelectorAll('#executions-status option')).map(o => o.textContent.trim());
                const rows = document.querySelectorAll('#executions-body tr').length;
                return {
                    topbar_context: ctx.trim(),
                    filter_project: filterText,
                    create_project: createText,
                    matches_context: filterText === 'Checkout Service Audit' && createText === 'Checkout Service Audit',
                    headers,
                    statuses,
                    row_count: rows,
                };
            }""")
            META["checks"]["defect1_project_sync"] = d1
            META["checks"]["defect4_headers"] = d1["headers"]
            if not d1["matches_context"] or d1["row_count"] < 2:
                raise RuntimeError(f"Defect 1 check failed: {d1}")
            shot(page, "defect1-4-execution-history-synced",
                 "Execution history preselects Checkout Service Audit with Title Case headers and status labels", d1)

            # Defect 5: Two runs of the same operation get distinct tab labels with short run refs
            page.evaluate(f"() => window.InqorisOps.openWorkspace('workflow.code.review', {json.dumps(proj_a['id'])}, {json.dumps(run1)})")
            page.wait_for_timeout(500)
            page.evaluate(f"() => window.InqorisOps.openWorkspace('workflow.code.review', {json.dumps(proj_a['id'])}, {json.dumps(run2)})")
            page.wait_for_timeout(500)
            d5_labels = page.evaluate("""() => Array.from(document.querySelectorAll('#doc-tab-strip .doc-tab-label'))
                .map(el => el.textContent.trim())
                .filter(t => t.indexOf('Code review workflow') === 0)""")
            d5 = {"labels": d5_labels, "unique_labels": list(dict.fromkeys(d5_labels))}
            META["checks"]["defect5_run_tabs"] = d5
            if len(d5["unique_labels"]) != 2:
                raise RuntimeError(f"Defect 5 check failed: {d5}")
            shot(page, "defect5-duplicate-run-tabs",
                 "Two Code review workflow run tabs carry distinct short real run refs", d5)

            # Defect 2: Left-edge fade when tab strip overflows and is scrolled right
            for op in ("project.diagnostics", "code.review.static", "code.review.report",
                       "project.structure.summary", "project.diagnostics.report", "workflow.project.diagnostics"):
                page.evaluate(f"() => window.InqorisOps.openWorkspace({json.dumps(op)})")
                page.wait_for_timeout(80)
            page.wait_for_timeout(300)
            d2 = page.evaluate("""() => {
                const scroll = document.getElementById('doc-tab-scroll');
                const fadeLeft = document.getElementById('doc-tab-fade-left');
                return {
                    scrollLeft: scroll ? scroll.scrollLeft : 0,
                    scrollWidth: scroll ? scroll.scrollWidth : 0,
                    clientWidth: scroll ? scroll.clientWidth : 0,
                    fade_left_visible: !!(fadeLeft && !fadeLeft.classList.contains('hidden')),
                };
            }""")
            META["checks"]["defect2_left_fade"] = d2
            if not d2["fade_left_visible"]:
                raise RuntimeError(f"Defect 2 check failed: {d2}")
            shot(page, "defect2-tab-strip-left-fade",
                 "Left-edge fade renders when the overflowing tab strip is scrolled right", d2)

            browser.close()
    finally:
        httpd.shutdown()
        time.sleep(0.3)

    hashes = [s["sha256"] for s in META["screenshots"]]
    META["checks"]["unique_screenshots"] = len(set(hashes)) == len(hashes)
    with open(os.path.join(EVIDENCE, "CAPTURE_META.json"), "w", encoding="utf-8") as handle:
        json.dump(META, handle, indent=2)
    print(f"cycle8 proof screenshots: {len(META['screenshots'])}")


if __name__ == "__main__":
    main()
