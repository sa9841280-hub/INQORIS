"""Round 172 / INQORIS-CRISP-DESIGN-01 Cycle 1: capture BEFORE design baseline.

Starts the real local INQORIS server on an isolated database (scratchpad/design01_data),
captures the first-run onboarding screen on an empty database, seeds a demo account
with real projects/executions/diagnostics/investigation through the public HTTP API,
then captures every existing workspace surface at 1366x768 and 1920x1080 with Chromium
(Playwright). The public website (site/) is served locally and captured at both sizes.
Also verifies the desktop launcher (headless, no window) serves the same app.

Writes PNGs to docs/evidence/design01/before/ and a machine-readable CAPTURE_META.json.
"""

from __future__ import annotations

import functools
import hashlib
import http.server
import json
import os
import re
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

EVIDENCE = os.path.join(ROOT, "docs", "evidence", "design01", "before")
SCRATCH = os.path.join(ROOT, "scratchpad")
ISOLATED = os.path.join(SCRATCH, "design01_data")
LAUNCHER_DATA = os.path.join(SCRATCH, "design01_launcher")
SAMPLE = os.path.join(ROOT, "examples", "sample_project")

USER = "demo"
PASSWORD = "Password123!"

os.environ.setdefault("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", "1")
os.environ["CHAOSMIND_ANALYSIS_ROOT"] = SAMPLE

from playwright.sync_api import sync_playwright  # noqa: E402

from chaosmind.collab.server import create_server  # noqa: E402

META = {"screenshots": [], "states": {}, "operations": [], "missing_surfaces": []}


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    width, height = struct.unpack(">II", head[16:24])
    return width, height


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def record_shot(page, name, width, note):
    path = os.path.join(EVIDENCE, "%s-%dx%d.png" % (name, width, page.viewport_size["height"]))
    page.wait_for_timeout(350)
    page.screenshot(path=path, full_page=False)
    w, h = png_size(path)
    META["screenshots"].append({
        "file": os.path.basename(path),
        "surface": name,
        "viewport": "%dx%d" % (page.viewport_size["width"], page.viewport_size["height"]),
        "pixels": "%dx%d" % (w, h),
        "bytes": os.path.getsize(path),
        "sha256": sha256_file(path),
        "note": note,
    })
    print("captured", os.path.basename(path), "%dx%d" % (w, h))


def api(base, method, path, body=None, token=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def scroll_to(page, selector, offset=76):
    page.evaluate(
        """(sel) => {
            const el = document.querySelector(sel);
            if (!el) return;
            const y = el.getBoundingClientRect().top + window.scrollY - 76;
            window.scrollTo(0, Math.max(0, y));
        }""",
        selector,
    )
    page.wait_for_timeout(250)


def login_ui(page):
    page.fill("#login-form input[name='identifier']", USER)
    page.fill("#login-form input[name='password']", PASSWORD)
    page.click("#login-form button[type='submit']")
    page.wait_for_selector("#app-panel:not(.hidden)", timeout=15000)
    page.wait_for_timeout(800)


def click_nav(page, view):
    page.click("#main-tabs button[data-view='%s']" % view)
    page.wait_for_timeout(700)


def capture_pass(page, width, seeded):
    pid_a = seeded["project_a"]["id"]
    pid_b = seeded["project_b"]["id"]

    # 1. Login page (signed out, seeded DB so first-run panel is hidden)
    page.goto(seeded["base"] + "/")
    page.wait_for_selector("#auth-panel:not(.hidden)", timeout=15000)
    page.wait_for_timeout(600)
    record_shot(page, "login", width,
                "Signed-out auth page: Sign in, Create account and Reset password cards side by side")

    # 2. Registration (same auth page; Create account card filled with real input, not submitted)
    page.fill("#register-form input[name='username']", "new.analyst")
    page.fill("#register-form input[name='email']", "analyst@example.com")
    page.fill("#register-form input[name='display_name']", "New Analyst")
    page.fill("#register-form input[name='password']", "Password123!")
    page.focus("#register-form input[name='username']")
    page.evaluate("document.getElementById('register-form').scrollIntoView({block: 'center'})")
    page.wait_for_timeout(200)
    record_shot(page, "registration", width,
                "Registration form on the same signed-out auth page, filled with real test input and not submitted")

    # 3. Home (default view after sign-in = Public project discovery + Next step/Plan/Usage cards)
    page.reload()
    page.wait_for_selector("#auth-panel:not(.hidden)", timeout=15000)
    login_ui(page)
    page.wait_for_selector("#discover-results .item", timeout=15000)
    page.wait_for_timeout(600)
    record_shot(page, "home", width,
                "Default view after sign-in: Public project discovery results plus Next step, Plan and Usage cards")

    # 4. Project workspace (Projects -> Open project -> Profile tab)
    click_nav(page, "projects")
    page.wait_for_selector("#projects-list .item", timeout=15000)
    card = page.locator("#projects-list .item", has_text="Checkout Service Audit").first
    card.locator("button", has_text="Open project").click()
    page.wait_for_selector("#view-project:not(.hidden)", timeout=15000)
    page.wait_for_function("() => (document.querySelector('#project-header h2') || {}).textContent === 'Checkout Service Audit'", timeout=15000)
    page.wait_for_selector("#ptab-profile .meta", state="attached", timeout=15000)
    page.wait_for_timeout(700)
    scroll_to(page, "#project-tab-strip", 70)
    record_shot(page, "project-workspace", width,
                "Project workspace for Checkout Service Audit with project tab strip and the Profile tab")

    # 5. Investigation (project Investigations tab -> View result)
    page.click("#project-tabs button[data-ptab='investigations']")
    page.wait_for_selector("#ptab-investigations .item", timeout=15000)
    page.wait_for_timeout(400)
    page.locator("#ptab-investigations .item button", has_text="View result").first.click()
    page.wait_for_selector("#investigation-detail h3", timeout=15000)
    page.wait_for_timeout(700)
    scroll_to(page, "#investigation-detail")
    record_shot(page, "investigation", width,
                "Investigation result detail for the seeded Checkout failure triage investigation")

    # Open project B to get two project tabs
    click_nav(page, "projects")
    page.wait_for_selector("#projects-list .item", timeout=15000)
    card_b = page.locator("#projects-list .item", has_text="Payments API Review").first
    card_b.locator("button", has_text="Open project").click()
    page.wait_for_selector("#view-project:not(.hidden)", timeout=15000)
    page.wait_for_function("() => (document.querySelector('#project-header h2') || {}).textContent === 'Payments API Review'", timeout=15000)
    page.wait_for_timeout(600)

    # 6. Multiple tabs (Executions view with tab strip holding two project tabs)
    click_nav(page, "executions")
    page.wait_for_selector("#executions-tab-strip .tab", timeout=15000)
    page.click("#executions-tab-strip button.tab[data-tab-id='%s']" % pid_a)
    page.wait_for_selector("#executions-body tr", timeout=15000)
    page.wait_for_timeout(900)
    scroll_to(page, "#executions-tab-strip", 70)
    record_shot(page, "multiple-tabs", width,
                "Executions view with two project tabs (Checkout Service Audit active, Payments API Review inactive)")

    # 7. Operations catalogue = Executions page where operations are listed in the Operation selector
    page.click("#executions-refresh-btn")
    page.wait_for_timeout(900)
    scroll_to(page, "#execution-create-form", 60)
    record_shot(page, "operations-catalogue", width,
                "Executions page scrolled to the Start a run card: Operation selector lists the registered operations; executions table below")

    # 8. Completed execution (row with status succeeded, operation workflow.execution)
    rows = page.evaluate("""() => Array.from(document.querySelectorAll('#executions-body tr')).map((tr, i) => ({
        i: i, id: tr.children[0] ? tr.children[0].textContent.trim() : '',
        op: tr.children[1] ? tr.children[1].textContent.trim() : '',
        status: tr.children[2] ? tr.children[2].textContent.trim() : ''
    }))""")
    succeeded = next((r for r in rows if r["status"] == "succeeded" and r["op"] == "workflow.execution"), None)
    queued = next((r for r in rows if r["status"] == "queued"), None)
    if succeeded is None:
        raise RuntimeError("no succeeded workflow.execution row found: %r" % rows)
    page.locator("#executions-body tr").nth(succeeded["i"]).click()
    page.wait_for_selector("#execution-detail h3", timeout=15000)
    page.wait_for_selector("#execution-detail .detail-grid", timeout=15000)
    page.wait_for_timeout(700)
    scroll_to(page, "#execution-detail")
    record_shot(page, "completed-execution", width,
                "Execution detail panel for succeeded workflow.execution %s" % succeeded["id"])

    # 9. Active execution (queued row in the same project)
    if queued is None:
        raise RuntimeError("no queued row found: %r" % rows)
    page.locator("#executions-body tr").nth(queued["i"]).click()
    page.wait_for_selector("#execution-detail .detail-grid", timeout=15000)
    page.wait_for_timeout(700)
    detail_status = page.evaluate("""() => Array.from(document.querySelectorAll('#execution-detail .detail-field'))
        .map(d => d.textContent.trim()).filter(t => t.indexOf('status') === 0)""")
    scroll_to(page, "#execution-detail")
    record_shot(page, "active-execution", width,
                "Execution detail panel for queued (active, not finished) workflow.execution %s; detail fields: %s"
                % (queued["id"], detail_status))

    # 10. Operation input (Start a run form filled with a real project.diagnostics request)
    # close the detail panel first so the form is the focus
    close = page.locator("#execution-detail button", has_text="Close")
    if close.count():
        close.first.click()
        page.wait_for_timeout(300)
    page.select_option("#execution-create-operation", "project.diagnostics")
    page.fill("#execution-create-request", json.dumps({"root": SAMPLE.replace("\\", "/")}))
    page.focus("#execution-create-request")
    page.wait_for_timeout(250)
    scroll_to(page, "#execution-create-form", 60)
    record_shot(page, "operation-input", width,
                "Start a run form filled with Operation project.diagnostics and a real Request JSON root path")

    # 11. Diagnostics report (Diagnostics view, real Run diagnostics click)
    click_nav(page, "diagnostics")
    page.fill("#diag-project", pid_a)
    page.fill("#diag-root", SAMPLE)
    page.click("#diag-run")
    page.wait_for_function(
        "() => document.getElementById('diag-status').textContent.trim() === 'Completed.'",
        timeout=60000)
    page.wait_for_timeout(800)
    scroll_to(page, "#diag-result", 90)
    record_shot(page, "diagnostics-report", width,
                "Diagnostics view after a real Run diagnostics click: Files analyzed and findings for examples/sample_project")

    # 12. Settings page (/settings) as the demo org owner sees it
    page.goto(seeded["base"] + "/settings")
    page.wait_for_function(
        "() => !document.getElementById('content').hidden || !document.getElementById('error').hidden",
        timeout=15000)
    page.wait_for_timeout(700)
    page.evaluate("window.scrollTo(0, 0)")
    settings_state = page.evaluate("""() => ({
        contentHidden: document.getElementById('content').hidden,
        errorHidden: document.getElementById('error').hidden,
        errorText: document.getElementById('error').textContent.trim(),
        loadingHidden: document.getElementById('loading').hidden,
        loadingText: document.getElementById('loading').textContent.trim()
    })""")
    META["states"]["settings_as_demo_org_owner_%d" % width] = settings_state
    record_shot(page, "settings", width,
                "Settings page /settings as signed-in demo org owner: state %s" % json.dumps(settings_state))

    # 12b. Settings panels rendered for a real account that owns no organization
    page.evaluate("sessionStorage.setItem('chaosmind_platform_token', %s)" % json.dumps(seeded["reviewer_token"]))
    page.reload()
    page.wait_for_selector("#content:not([hidden])", timeout=15000)
    page.wait_for_timeout(700)
    page.evaluate("window.scrollTo(0, 0)")
    record_shot(page, "settings-panels", width,
                "Settings page /settings rendered for the signed-in reviewer account (owns no organization): Profile, Security, Plan and usage, API keys, Members, Data, Worker concurrency, Appearance panels")

    # 13. Security settings (main workspace nav Security view), back as demo user
    page.evaluate("sessionStorage.setItem('chaosmind_platform_token', %s)" % json.dumps(seeded["demo_token"]))
    page.goto(seeded["base"] + "/")
    page.wait_for_selector("#app-panel:not(.hidden)", timeout=15000)
    page.wait_for_timeout(900)
    click_nav(page, "security")
    page.wait_for_selector("#view-security:not(.hidden)", timeout=15000)
    page.wait_for_timeout(500)
    scroll_to(page, "#view-security", 70)
    record_shot(page, "security-settings", width,
                "Security view in the workspace: two-factor enable/disable forms")

    # 14. Light theme (Executions view with tabs, explicit light theme)
    page.evaluate("localStorage.setItem('inqoris-theme', 'light')")
    page.reload()
    page.wait_for_selector("#app-panel:not(.hidden)", timeout=15000)
    page.wait_for_selector("#executions-tab-strip .tab", timeout=15000)
    page.click("#executions-tab-strip button.tab[data-tab-id='%s']" % pid_a)
    page.wait_for_selector("#executions-body tr", timeout=15000)
    page.wait_for_timeout(700)
    scroll_to(page, "#executions-tab-strip", 70)
    record_shot(page, "light-theme", width,
                "Light theme on the Executions view with project tabs")

    # 15. Dark theme
    page.evaluate("localStorage.setItem('inqoris-theme', 'dark')")
    page.reload()
    page.wait_for_selector("#app-panel:not(.hidden)", timeout=15000)
    page.wait_for_selector("#executions-body tr", timeout=15000)
    page.wait_for_timeout(700)
    scroll_to(page, "#executions-tab-strip", 70)
    record_shot(page, "dark-theme", width,
                "Dark theme on the Executions view with project tabs")


def main():
    if os.path.exists(ISOLATED):
        shutil.rmtree(ISOLATED)
    os.makedirs(ISOLATED)
    os.makedirs(EVIDENCE, exist_ok=True)
    db_path = os.path.join(ISOLATED, "platform.db")
    httpd, svc = create_server(db_path=db_path, storage_dir=os.path.join(ISOLATED, "uploads"),
                               host="127.0.0.1", port=0)
    port = httpd.server_address[1]
    base = "http://127.0.0.1:%d" % port
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    print("server", base)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)

        # First-run onboarding: empty database, no account
        for width in (1366, 1920):
            height = 768 if width == 1366 else 1080
            context = browser.new_context(viewport={"width": width, "height": height})
            page = context.new_page()
            page.goto(base + "/")
            page.wait_for_selector("#auth-panel:not(.hidden)", timeout=15000)
            page.wait_for_selector("#first-run-panel:not(.hidden)", timeout=15000)
            page.wait_for_timeout(700)
            record_shot(page, "first-run-onboarding", width,
                        "First run setup panel on an empty database (no owner account yet)")
            context.close()

        # Seed demo account + real data through the public HTTP API
        st, reg = api(base, "POST", "/api/auth/register", {
            "username": USER, "email": "demo@example.com",
            "password": PASSWORD, "display_name": "Demo User"})
        if st not in (200, 201):
            raise RuntimeError("register failed: %s %s" % (st, reg))
        token = reg["token"]
        st, reg2 = api(base, "POST", "/api/auth/register", {
            "username": "reviewer", "email": "reviewer@example.com",
            "password": PASSWORD, "display_name": "Design Reviewer"})
        if st not in (200, 201):
            raise RuntimeError("reviewer register failed: %s %s" % (st, reg2))
        reviewer_token = reg2["token"]
        st, org = api(base, "POST", "/api/organizations", {
            "name": "Acme Engineering", "slug": "acme-engineering"}, token=token)
        if st not in (200, 201):
            raise RuntimeError("org failed: %s %s" % (st, org))
        st, proj_a = api(base, "POST", "/api/projects", {
            "name": "Checkout Service Audit", "visibility": "private",
            "org_id": org["id"], "category": "backend",
            "tags": "python,payments",
            "description": "Static audit of checkout handlers and payment retries."}, token=token)
        st, proj_b = api(base, "POST", "/api/projects", {
            "name": "Payments API Review", "visibility": "private",
            "category": "backend", "tags": "api,review",
            "description": "Review of the payments API request handlers."}, token=token)
        st, proj_c = api(base, "POST", "/api/projects", {
            "name": "Cache Layer Study", "visibility": "public",
            "category": "research", "tags": "cache,research",
            "description": "Public research project on cache invalidation."}, token=token)
        for label, proj in (("a", proj_a), ("b", proj_b), ("c", proj_c)):
            if "id" not in proj:
                raise RuntimeError("project %s failed: %s" % (label, proj))

        st, ops = api(base, "GET", "/api/operations", token=token)
        META["operations"] = ops.get("operations", [])

        def make_exec(pid, operation, request, key, run=True):
            st, created = api(base, "POST", "/api/projects/%s/executions" % pid, {
                "domain": "software_debugging", "request": request,
                "operation": operation, "idempotency_key": key}, token=token)
            if "id" not in created:
                raise RuntimeError("create execution failed: %s %s" % (st, created))
            result = None
            if run:
                st2, result = api(base, "POST", "/api/executions/%s/run" % created["id"], {}, token=token)
                if st2 not in (200, 201):
                    raise RuntimeError("run %s failed: %s %s" % (operation, st2, result))
            return created["id"], result

        ex_workflow, _ = make_exec(proj_a["id"], "workflow.execution", {}, "design01-workflow-1")
        ex_structure, _ = make_exec(proj_a["id"], "project.structure.summary", {"root": SAMPLE}, "design01-structure-1")
        ex_diag, diag_res = make_exec(proj_a["id"], "project.diagnostics", {"root": SAMPLE}, "design01-diag-1")
        ex_queued, _ = make_exec(proj_a["id"], "workflow.execution", {}, "design01-queued-1", run=False)
        ex_b, _ = make_exec(proj_b["id"], "project.structure.summary", {"root": SAMPLE}, "design01-b-1")

        st, inv = api(base, "POST", "/api/projects/%s/investigations" % proj_a["id"], {
            "domain": "software_debugging", "seed": 1, "n_candidates": 40,
            "adaptive": False, "title": "Checkout failure triage"}, token=token)
        if "id" not in inv:
            raise RuntimeError("investigation failed: %s %s" % (st, inv))

        META["states"] = {
            "base": base,
            "project_a": {"id": proj_a["id"], "slug": proj_a.get("slug"), "name": proj_a["name"]},
            "project_b": {"id": proj_b["id"], "slug": proj_b.get("slug"), "name": proj_b["name"]},
            "project_c_public": {"id": proj_c["id"], "slug": proj_c.get("slug"), "name": proj_c["name"]},
            "executions": {
                "workflow_execution_succeeded": ex_workflow,
                "structure_summary_succeeded": ex_structure,
                "diagnostics_succeeded": ex_diag,
                "workflow_execution_queued": ex_queued,
                "project_b_structure_succeeded": ex_b,
            },
            "diagnostics_findings": len((diag_res.get("result") or {}).get("findings", [])) if isinstance(diag_res, dict) else None,
            "investigation": {"id": inv["id"], "validation_status": inv.get("validation_status"), "status": inv.get("status")},
            "sample_root": SAMPLE,
        }

        seeded = {"base": base, "project_a": proj_a, "project_b": proj_b, "project_c": proj_c,
                  "demo_token": token, "reviewer_token": reviewer_token}

        for width in (1366, 1920):
            height = 768 if width == 1366 else 1080
            context = browser.new_context(viewport={"width": width, "height": height})
            page = context.new_page()
            capture_pass(page, width, seeded)
            context.close()

        # Public website (site/) served locally
        site_dir = os.path.join(ROOT, "site")
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=site_dir)
        site_server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        site_port = site_server.server_address[1]
        threading.Thread(target=site_server.serve_forever, daemon=True).start()
        site_base = "http://127.0.0.1:%d" % site_port
        for width in (1366, 1920):
            height = 768 if width == 1366 else 1080
            context = browser.new_context(viewport={"width": width, "height": height})
            page = context.new_page()
            page.goto(site_base + "/index.html")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(500)
            record_shot(page, "website-home", width, "Public website home page site/index.html served locally")
            page.goto(site_base + "/download.html")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(500)
            record_shot(page, "website-download", width, "Public website download page site/download.html served locally")
            context.close()
        site_server.shutdown()

        browser.close()

    httpd.shutdown()
    time.sleep(0.5)

    # Desktop launcher check (headless, no window; isolated LOCALAPPDATA)
    if os.path.exists(LAUNCHER_DATA):
        shutil.rmtree(LAUNCHER_DATA)
    os.makedirs(LAUNCHER_DATA)
    old_local = os.environ.get("LOCALAPPDATA")
    os.environ["LOCALAPPDATA"] = LAUNCHER_DATA
    desktop_check = {}
    try:
        from chaosmind.desktop.launcher import Launcher
        launcher = Launcher(no_window=True, health_timeout=30.0)
        lt = threading.Thread(target=launcher.run, daemon=True)
        lt.start()
        deadline = time.time() + 40
        while time.time() < deadline and launcher.port is None:
            time.sleep(0.25)
        if launcher.port is None:
            desktop_check = {"ok": False, "error": "desktop launcher did not start"}
        else:
            lurl = "http://127.0.0.1:%d" % launcher.port
            with urllib.request.urlopen(lurl + "/api/health", timeout=5) as r:
                health = r.status
            with urllib.request.urlopen(lurl + "/", timeout=5) as r:
                index_status = r.status
                index_len = len(r.read())
            desktop_check = {"ok": health == 200 and index_status == 200,
                             "port": launcher.port, "health_status": health,
                             "index_status": index_status, "index_bytes": index_len}
            launcher.stop()
            lt.join(timeout=5)
    except Exception as exc:  # noqa: BLE001
        desktop_check = {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}
    finally:
        if old_local is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = old_local
    META["desktop_launcher_check"] = desktop_check
    print("desktop launcher check:", desktop_check)

    META["missing_surfaces"] = [
        "sidebar-expanded", "sidebar-collapsed", "split-workspace", "command-palette",
    ]

    with open(os.path.join(EVIDENCE, "CAPTURE_META.json"), "w", encoding="utf-8") as f:
        json.dump(META, f, indent=2)
    print("screenshots:", len(META["screenshots"]))


if __name__ == "__main__":
    main()
