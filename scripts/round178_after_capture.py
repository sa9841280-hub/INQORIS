"""Round 178 / INQORIS-CRISP-DESIGN-01 Cycle 7: capture all 26 after surfaces plus
390px mobile site header proofs into docs/evidence/design01/after/.

Starts the real local INQORIS server on an isolated database (scratchpad/design01_after_data),
seeds a returning demo owner (with org, 2 projects, 3 workflow runs, a code review workflow
with Markdown report, a failed diagnostics run, a structure summary, an autonomous investigation,
and a task) plus a fresh new user with no projects. Also serves site/ locally to prove the
390px mobile header geometry fix on all 7 pages.
"""

from __future__ import annotations

import functools
import hashlib
import http.server
import json
import os
import shutil
import socketserver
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

SITE_DIR = os.path.join(ROOT, "site")
AFTER = os.path.join(ROOT, "docs", "evidence", "design01", "after")
SITE_390_DIR = os.path.join(AFTER, "site-390")
SCRATCH = os.path.join(ROOT, "scratchpad")
ISOLATED = os.path.join(SCRATCH, "design01_after_data")
WORKSPACE = os.path.join(ISOLATED, "workspace")
PROJECT_COPY = os.path.join(WORKSPACE, "sample_project")
REPORT_DIR = os.path.join(WORKSPACE, "reports")
SAMPLE_SRC = os.path.join(ROOT, "examples", "sample_project")
USER = "demo"
NEW_USER = "newuser"
PASSWORD = "Password123!"

os.environ.setdefault("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", "1")
os.environ["CHAOSMIND_ANALYSIS_ROOT"] = WORKSPACE

from playwright.sync_api import sync_playwright  # noqa: E402

from chaosmind.collab.server import create_server  # noqa: E402

SITE_PAGES = [
    "index.html",
    "download.html",
    "install.html",
    "docs.html",
    "security.html",
    "privacy.html",
    "feedback.html",
]

KEY_2560 = {
    "home-returning",
    "project-overview",
    "operations-catalogue",
    "operation-succeeded",
    "report-view",
    "settings-plan",
}

DENSE_1024 = {
    "projects-list",
    "operations-catalogue",
    "operation-running",
    "execution-history",
    "results-list",
    "reports-list",
    "knowledge",
    "settings-plan",
}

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


def record_shot(page, name: str, width: int, theme: str, note: str, state=None,
                wait_ms: int = 300, out_dir: str = AFTER, rel_prefix: str = ""):
    height = page.viewport_size["height"]
    fname = f"{name}-{width}x{height}-{theme}.png"
    path = os.path.join(out_dir, fname)
    page.wait_for_timeout(wait_ms)
    page.screenshot(path=path, full_page=False)
    w, h = png_size(path)
    if (w, h) != (width, height):
        raise RuntimeError(f"wrong pixel size for {path}: {w}x{h}")
    overflow = page.evaluate(
        "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )
    entry = {
        "file": (rel_prefix + fname),
        "surface": name,
        "theme": theme,
        "viewport": f"{width}x{height}",
        "pixels": f"{w}x{h}",
        "bytes": os.path.getsize(path),
        "sha256": sha256_file(path),
        "horizontal_overflow_px": overflow,
        "state": state or {},
        "note": note,
    }
    META["screenshots"].append(entry)
    print(f"captured {entry['file']} {w}x{h} overflow={overflow}", flush=True)
    if width in (390, 1024) and overflow > 0:
        raise RuntimeError(f"horizontal overflow at {width} for {name}: {overflow}px")
    return entry


def api(base: str, method: str, path: str, body=None, token=None):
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


def register(base: str, username: str, display: str) -> str:
    st, reg = api(base, "POST", "/api/auth/register", {
        "username": username,
        "email": username + "@example.com",
        "password": PASSWORD,
        "display_name": display,
    })
    if st not in (200, 201):
        raise RuntimeError(f"register {username} failed: {st} {reg}")
    return reg["token"]


def seed(base: str) -> dict:
    new_token = register(base, NEW_USER, "New User")
    token = register(base, USER, "Demo User")

    st, org = api(base, "POST", "/api/organizations",
                  {"name": "Acme Engineering", "slug": "acme-engineering"}, token=token)
    if st not in (200, 201):
        raise RuntimeError(f"org failed: {st} {org}")

    st, proj_a = api(base, "POST", "/api/projects", {
        "name": "Checkout Service Audit",
        "visibility": "private",
        "org_id": org["id"],
        "category": "backend",
        "tags": "python,payments",
        "description": "Static audit of checkout handlers and payment retries.",
    }, token=token)
    if "id" not in proj_a:
        raise RuntimeError(f"project a failed: {st} {proj_a}")

    st, proj_b = api(base, "POST", "/api/projects", {
        "name": "Payments API Review",
        "visibility": "private",
        "category": "backend",
        "tags": "api,review",
        "description": "Review of the payments API request handlers.",
    }, token=token)
    if "id" not in proj_b:
        raise RuntimeError(f"project b failed: {st} {proj_b}")

    # Expand copied sample project so workflow.code.review stays in Running long enough to capture.
    module_source = (
        "def run_%03d(items):\n    total = 0\n    for item in items:\n"
        "        if item == None:\n            total += len(item)\n"
        "        else:\n            total = total + item\n    return total\n"
    )
    for i in range(650):
        with open(os.path.join(PROJECT_COPY, f"module_{i:03d}.py"), "w", encoding="utf-8") as f:
            f.write(module_source % i)

    def create_exec(pid: str, operation: str, request: dict, key: str) -> str:
        st1, created = api(base, "POST", f"/api/projects/{pid}/executions", {
            "domain": "software_debugging",
            "request": request,
            "operation": operation,
            "idempotency_key": key,
        }, token=token)
        if "id" not in created:
            raise RuntimeError(f"create execution failed: {st1} {created}")
        return created["id"]

    # Seed succeeded workflow runs spaced by 1.1s for distinguishable times
    wf_id = create_exec(proj_a["id"], "workflow.execution", {}, "c7-wf-1")
    api(base, "POST", f"/api/executions/{wf_id}/run", {}, token=token)
    time.sleep(1.1)

    review_id = create_exec(proj_a["id"], "workflow.code.review", {
        "root": PROJECT_COPY, "out_dir": REPORT_DIR, "title": "Checkout service code review",
    }, "c7-review-1")
    api(base, "POST", f"/api/executions/{review_id}/run", {}, token=token)

    missing_root = os.path.join(WORKSPACE, "no-such-folder")
    failed_id = create_exec(proj_a["id"], "project.diagnostics", {"root": missing_root}, "c7-fail-1")
    api(base, "POST", f"/api/executions/{failed_id}/run", {}, token=token)

    struct_id = create_exec(proj_a["id"], "project.structure.summary", {"root": PROJECT_COPY}, "c7-struct-1")
    api(base, "POST", f"/api/executions/{struct_id}/run", {}, token=token)

    # Seed an autonomous investigation
    st, auto = api(base, "POST", f"/api/projects/{proj_a['id']}/autonomous-investigations", {
        "title": "Checkout retry failures",
        "problem_statement": "Payment retries fail after checkout timeouts.",
        "domain": "software_debugging",
        "max_steps": 3,
        "budget": 5,
    }, token=token)
    auto_id = auto.get("id") if isinstance(auto, dict) else None

    # Seed a task on project A
    api(base, "POST", f"/api/projects/{proj_a['id']}/tasks", {
        "title": "Review payment retry handling",
        "description": "Check the retry limits in the checkout handler.",
    }, token=token)

    return {
        "base": base,
        "token": token,
        "new_token": new_token,
        "project_a": proj_a,
        "project_b": proj_b,
        "review_id": review_id,
        "failed_id": failed_id,
        "wf_id": wf_id,
        "auto_id": auto_id,
    }


def make_ctx(browser, width: int, height: int, theme: str, token: str):
    ctx = browser.new_context(viewport={"width": width, "height": height})
    ctx.add_init_script(
        f"localStorage.setItem('inqoris-theme', {json.dumps(theme)});"
        f"sessionStorage.setItem('chaosmind_platform_token', {json.dumps(token)});"
    )
    return ctx


def want(surface: str, width: int, theme: str) -> bool:
    if width == 1366:
        return True
    if width == 1920:
        return theme == "dark"
    if width == 2560:
        return theme == "dark" and surface in KEY_2560
    if width == 1024:
        return theme == "dark" and surface in DENSE_1024
    return False


def capture_combo(browser, width: int, height: int, theme: str, seeded: dict, pass_idx: int):
    base = seeded["base"]
    proj_id = seeded["project_a"]["id"]

    # 1. Home for a new user (no projects)
    if want("home-new", width, theme):
        ctx = make_ctx(browser, width, height, theme, seeded["new_token"])
        page = ctx.new_page()
        page.goto(base + "/")
        page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
        page.wait_for_selector("#home-empty:not(.hidden)", timeout=15000)
        record_shot(page, "home-new", width, theme, "Home launcher for a new user with no projects")
        page.close()
        ctx.close()

    ctx = make_ctx(browser, width, height, theme, seeded["token"])
    page = ctx.new_page()
    page.goto(base + "/")
    page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
    page.wait_for_timeout(700)

    # 2. Home for a returning user
    if want("home-returning", width, theme):
        page.wait_for_selector("#home-returning:not(.hidden)", timeout=15000)
        page.wait_for_timeout(400)
        record_shot(page, "home-returning", width, theme, "Home dashboard for a returning user")

    # 3. Projects list
    if want("projects-list", width, theme):
        page.evaluate("() => window.InqorisApp.openNavIntent('projects')")
        page.wait_for_selector("#view-projects:not(.hidden)", timeout=15000)
        page.wait_for_timeout(500)
        record_shot(page, "projects-list", width, theme, "Projects list with public discovery")

    # 4. Project overview + 5. Project activity
    if want("project-overview", width, theme) or want("project-activity", width, theme):
        page.evaluate(f"() => window.InqorisApp.openProjectFromPalette({json.dumps(seeded['project_a']['slug'])})")
        page.wait_for_selector("#view-project:not(.hidden)", timeout=15000)
        page.wait_for_timeout(800)
        if want("project-overview", width, theme):
            record_shot(page, "project-overview", width, theme, "Project overview with plain labels and activity")
        if want("project-activity", width, theme):
            page.evaluate("() => window.InqorisApp.showProjectTab('activity', true)")
            page.wait_for_timeout(500)
            record_shot(page, "project-activity", width, theme, "Project activity feed with technical disclosures")

    # 6. Operations catalogue
    if want("operations-catalogue", width, theme):
        page.evaluate("() => window.InqorisApp.openNavIntent('operations')")
        page.wait_for_selector("#view-operations:not(.hidden)", timeout=15000)
        page.wait_for_function("() => document.querySelectorAll('#ops-catalogue .op-card').length > 0", timeout=15000)
        record_shot(page, "operations-catalogue", width, theme, "Operations catalogue grouped by purpose")

    # 7. Operation before run
    if want("operation-before-run", width, theme):
        page.evaluate("() => window.InqorisOps.openWorkspace('project.diagnostics')")
        page.wait_for_selector("#view-operation:not(.hidden)", timeout=15000)
        page.wait_for_timeout(350)
        record_shot(page, "operation-before-run", width, theme, "Operation workspace before a run")

    # 8. Operation running (live real code review workflow)
    if want("operation-running", width, theme):
        page.evaluate("() => window.InqorisOps.openWorkspace('workflow.code.review')")
        page.wait_for_selector("#view-operation:not(.hidden)", timeout=15000)
        page.wait_for_function("() => document.querySelectorAll('#operation-project option').length > 1", timeout=15000)
        page.select_option("#operation-project", proj_id)
        page.fill("#op-field-root", PROJECT_COPY)
        page.fill("#op-field-out_dir", os.path.join(WORKSPACE, f"reports-ui-{pass_idx}"))
        page.fill("#op-field-title", "Checkout service review")
        page.click("#operation-run")
        deadline = time.time() + 25
        caught = False
        while time.time() < deadline:
            status = page.evaluate("""() => {
                const b = document.querySelector('#operation-live .live-status-row .badge');
                return b ? b.textContent.trim().toLowerCase() : '';
            }""")
            if status == "running":
                caught = True
                break
            if status in ("succeeded", "failed"):
                break
            page.wait_for_timeout(100)
        if not caught:
            raise RuntimeError(f"could not catch Running state for {width}x{height} {theme}")
        record_shot(page, "operation-running", width, theme, "Operation workspace while code review workflow is running", wait_ms=20)
        # Wait for it to finish so later views are stable
        page.wait_for_function("""() => {
            const b = document.querySelector('#operation-live .live-status-row .badge');
            return b && ['succeeded', 'failed'].includes(b.textContent.trim().toLowerCase());
        }""", timeout=60000)

    # 9. Operation succeeded (load seeded succeeded review run directly)
    if want("operation-succeeded", width, theme):
        page.evaluate(f"() => window.InqorisOps.openWorkspace('workflow.code.review', {json.dumps(proj_id)}, {json.dumps(seeded['review_id'])})")
        page.wait_for_selector("#view-operation:not(.hidden)", timeout=15000)
        page.wait_for_function("() => !!document.getElementById('operation-open-result')", timeout=15000)
        record_shot(page, "operation-succeeded", width, theme, "Operation workspace after a succeeded run")

    # 10. Operation failed
    if want("operation-failed", width, theme):
        page.evaluate(f"() => window.InqorisOps.openWorkspace('project.diagnostics', {json.dumps(proj_id)}, {json.dumps(seeded['failed_id'])})")
        page.wait_for_selector("#view-operation:not(.hidden)", timeout=15000)
        page.wait_for_selector("#operation-live-error", timeout=15000)
        record_shot(page, "operation-failed", width, theme, "Operation workspace showing real failure error")

    # 11. Execution history
    if want("execution-history", width, theme):
        page.evaluate("() => window.InqorisApp.openNavIntent('executions', {intent: 'history'})")
        page.wait_for_selector("#view-executions:not(.hidden)", timeout=15000)
        page.wait_for_timeout(700)
        record_shot(page, "execution-history", width, theme, "Execution history table and create form")

    # 12. Results list
    if want("results-list", width, theme):
        page.evaluate("() => window.InqorisApp.openNavIntent('results')")
        page.wait_for_selector("#view-results:not(.hidden)", timeout=15000)
        page.wait_for_function("() => document.querySelectorAll('#results-list .result-card').length > 0", timeout=15000)
        record_shot(page, "results-list", width, theme, "Results list with short run references and seconds")

    # 13. Result detail
    if want("result-detail", width, theme):
        page.evaluate(f"() => window.InqorisOps.openResult({json.dumps(seeded['review_id'])})")
        page.wait_for_selector("#view-result:not(.hidden)", timeout=15000)
        page.wait_for_function("() => document.querySelectorAll('#result-body h2, #result-body h3, #result-body pre').length > 0", timeout=15000)
        record_shot(page, "result-detail", width, theme, "Result detail with headings and monospace code blocks")

    # 14. Reports list
    if want("reports-list", width, theme):
        page.evaluate("() => window.InqorisApp.openNavIntent('reports')")
        page.wait_for_selector("#view-reports:not(.hidden)", timeout=15000)
        page.wait_for_function("() => document.querySelectorAll('#reports-list .result-card').length > 0", timeout=15000)
        record_shot(page, "reports-list", width, theme, "Reports list of autonomous investigations")

    # 15. Report view
    if want("report-view", width, theme):
        page.evaluate("() => window.InqorisApp.openNavIntent('reports')")
        page.wait_for_function("() => document.querySelectorAll('#reports-list .result-card button').length > 0", timeout=15000)
        page.locator("#reports-list .result-card button").first.click()
        page.wait_for_function("() => !document.getElementById('report-output').classList.contains('hidden') && document.getElementById('report-output').textContent.indexOf('Loading report') < 0", timeout=15000)
        record_shot(page, "report-view", width, theme, "Opened investigation report body")

    # 16. Investigations list + 17. Investigation detail
    if want("investigations-list", width, theme) or want("investigation-detail", width, theme):
        page.evaluate("() => window.InqorisApp.openNavIntent('autonomous')")
        page.wait_for_selector("#view-autonomous:not(.hidden)", timeout=15000)
        page.wait_for_timeout(700)
        if want("investigations-list", width, theme):
            record_shot(page, "investigations-list", width, theme, "Autonomous investigations list and create form")
        if want("investigation-detail", width, theme):
            clicked = page.evaluate("""() => {
                const btn = document.querySelector('#auto-list button');
                if (btn) btn.click();
                return !!btn;
            }""")
            if clicked:
                page.wait_for_selector("#auto-detail:not(.hidden)", timeout=15000)
                page.wait_for_timeout(500)
            record_shot(page, "investigation-detail", width, theme, "Autonomous investigation detail panel")

    # 18. Knowledge
    if want("knowledge", width, theme):
        page.evaluate("() => window.InqorisApp.openNavIntent('knowledge')")
        page.wait_for_selector("#view-knowledge:not(.hidden)", timeout=15000)
        page.wait_for_timeout(350)
        record_shot(page, "knowledge", width, theme, "Knowledge exploration view")

    # 19. Search results
    if want("search-results", width, theme):
        page.evaluate("() => window.InqorisApp.openNavIntent('search')")
        page.wait_for_selector("#view-search:not(.hidden)", timeout=15000)
        page.fill("#global-search-q", "Checkout")
        page.click("#global-search-btn")
        page.wait_for_timeout(700)
        record_shot(page, "search-results", width, theme, "Global search results for Checkout")

    # 26. Notifications
    if want("notifications", width, theme):
        page.evaluate("() => window.InqorisApp.openNavIntent('notifications')")
        page.wait_for_selector("#view-notifications:not(.hidden)", timeout=15000)
        page.wait_for_timeout(400)
        record_shot(page, "notifications", width, theme, "Notifications view")

    # 25. Tab strip with overflow
    if want("tab-overflow", width, theme):
        for op in (
            "workflow.execution", "workflow.code.review", "workflow.project.diagnostics",
            "code.review.static", "code.review.report", "project.structure.summary",
            "project.diagnostics", "project.diagnostics.report",
        ):
            page.evaluate(f"() => window.InqorisOps.openWorkspace({json.dumps(op)})")
            page.wait_for_timeout(60)
        page.wait_for_timeout(250)
        record_shot(page, "tab-overflow", width, theme, "Document tab strip with overflow and More menu")

    # 23. Command palette open
    if want("command-palette", width, theme):
        page.evaluate("() => window.InqorisApp.openNavIntent('discover')")
        page.wait_for_timeout(300)
        page.keyboard.press("Control+k")
        page.wait_for_selector("#command-palette:not(.hidden)", timeout=10000)
        page.wait_for_timeout(600)
        record_shot(page, "command-palette", width, theme, "Command palette open with scroll area and bottom fade")
        page.keyboard.press("Escape")

    # 24. Shortcuts sheet
    if want("shortcuts-sheet", width, theme):
        page.evaluate("() => window.InqorisPalette && window.InqorisPalette.showShortcuts()")
        page.wait_for_selector("#shortcuts-dialog:not(.hidden)", timeout=10000)
        page.wait_for_timeout(250)
        record_shot(page, "shortcuts-sheet", width, theme, "Keyboard shortcuts sheet")
        page.keyboard.press("Escape")

    # 20, 21, 22. Settings account, security, plan
    if want("settings-account", width, theme) or want("settings-security", width, theme) or want("settings-plan", width, theme):
        page.goto(base + "/settings#account")
        page.wait_for_selector("#view-settings:not(.hidden)", timeout=15000)
        page.wait_for_timeout(800)
        if want("settings-account", width, theme):
            record_shot(page, "settings-account", width, theme, "Settings account section")
        if want("settings-security", width, theme):
            page.click(".settings-nav a[href='#security']")
            page.wait_for_selector("#settings-security:not(.hidden)", timeout=10000)
            record_shot(page, "settings-security", width, theme, "Settings security section")
        if want("settings-plan", width, theme):
            page.click(".settings-nav a[href='#plan']")
            page.wait_for_selector("#settings-plan:not(.hidden)", timeout=10000)
            page.wait_for_timeout(350)
            record_shot(page, "settings-plan", width, theme, "Settings plan and usage section")

    page.close()
    ctx.close()


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):  # noqa: A002
        return


class _ReuseServer(socketserver.TCPServer):
    allow_reuse_address = True


def capture_site_390(browser):
    handler = functools.partial(_QuietHandler, directory=SITE_DIR)
    httpd = _ReuseServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    site_base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        page = ctx.new_page()
        header_checks = {}
        for filename in SITE_PAGES:
            slug = filename.replace(".html", "")
            page.goto(f"{site_base}/{filename}?theme=light")
            page.wait_for_load_state("networkidle")
            geom = page.evaluate("""() => {
                const header = document.querySelector('header.site-header');
                const nav = document.querySelector('.site-nav');
                const brand = document.querySelector('.brand');
                const actions = Array.from(document.querySelectorAll('.header-actions > *'));
                const topRow = [brand, ...actions].filter(Boolean).map(el => ({
                    text: el.textContent.trim(),
                    left: el.getBoundingClientRect().left,
                    right: el.getBoundingClientRect().right,
                    top: el.getBoundingClientRect().top,
                    bottom: el.getBoundingClientRect().bottom,
                })).sort((a, b) => a.left - b.left);
                let minTopRowGap = 999;
                for (let i = 1; i < topRow.length; i++) {
                    minTopRowGap = Math.min(minTopRowGap, Math.round(topRow[i].left - topRow[i - 1].right));
                }
                const links = Array.from(nav.querySelectorAll('a')).map(a => {
                    const r = a.getBoundingClientRect();
                    return { text: a.textContent.trim(), left: r.left, right: r.right, top: r.top, bottom: r.bottom };
                });
                const uniqueRows = new Set(links.map(l => Math.round(l.top / 10))).size;
                let minLinkGap = 999;
                for (let i = 1; i < links.length; i++) {
                    minLinkGap = Math.min(minLinkGap, Math.round(links[i].left - links[i - 1].right));
                }
                const navRect = nav.getBoundingClientRect();
                const linksInsideVertically = links.every(l => l.top >= navRect.top - 1 && l.bottom <= navRect.bottom + 1);
                return {
                    minTopRowGap,
                    minLinkGap,
                    uniqueLinkRows: uniqueRows,
                    linksInsideVertically,
                    navScrollWidth: nav.scrollWidth,
                    navClientWidth: nav.clientWidth,
                    headerHeight: header ? Math.round(header.getBoundingClientRect().height) : 0,
                };
            }""")
            if geom["minTopRowGap"] < 8:
                raise RuntimeError(f"top header controls closer than 8px on {filename}: {geom}")
            if geom["minLinkGap"] < 8:
                raise RuntimeError(f"nav links closer than 8px on {filename}: {geom}")
            if geom["uniqueLinkRows"] != 1 or not geom["linksInsideVertically"]:
                raise RuntimeError(f"nav links wrapped or escaped on {filename}: {geom}")
            header_checks[filename] = geom
            record_shot(
                page,
                f"site-{slug}",
                390,
                "light",
                f"Fixed 390px mobile header on {filename}: top-row gap {geom['minTopRowGap']}px, link gap {geom['minLinkGap']}px, single scrollable row",
                state=geom,
                out_dir=SITE_390_DIR,
                rel_prefix="site-390/",
            )
        META["checks"]["site_390_header_geometry"] = header_checks
        page.close()
        ctx.close()
    finally:
        httpd.shutdown()
        httpd.server_close()


def main():
    if os.path.isdir(ISOLATED):
        shutil.rmtree(ISOLATED)
    os.makedirs(ISOLATED)
    os.makedirs(WORKSPACE)
    os.makedirs(REPORT_DIR)
    shutil.copytree(SAMPLE_SRC, PROJECT_COPY)
    if os.path.isdir(AFTER):
        shutil.rmtree(AFTER)
    os.makedirs(SITE_390_DIR, exist_ok=True)

    httpd, _ = create_server(
        db_path=os.path.join(ISOLATED, "platform.db"),
        storage_dir=os.path.join(ISOLATED, "uploads"),
        host="127.0.0.1",
        port=0,
    )
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    print("server", base, flush=True)
    try:
        seeded = seed(base)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            combos = [
                (1366, 768, "dark"),
                (1366, 768, "light"),
                (1920, 1080, "dark"),
                (2560, 1440, "dark"),
                (1024, 768, "dark"),
            ]
            for idx, (w, h, theme) in enumerate(combos):
                capture_combo(browser, w, h, theme, seeded, idx)
            capture_site_390(browser)
            browser.close()
    finally:
        httpd.shutdown()
        time.sleep(0.3)

    hashes = [s["sha256"] for s in META["screenshots"]]
    META["checks"]["unique_screenshots"] = len(set(hashes)) == len(hashes)
    META["checks"]["screenshot_count"] = len(hashes)
    META["checks"]["surface_count"] = len({s["surface"] for s in META["screenshots"] if not s["file"].startswith("site-390/")})
    if not META["checks"]["unique_screenshots"]:
        raise RuntimeError("duplicate screenshots detected")

    with open(os.path.join(AFTER, "CAPTURE_META.json"), "w", encoding="utf-8") as handle:
        json.dump(META, handle, indent=2)
    print(f"screenshots: {len(META['screenshots'])} surfaces: {META['checks']['surface_count']}", flush=True)


if __name__ == "__main__":
    main()
