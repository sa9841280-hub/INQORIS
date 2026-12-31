"""Round 173 / INQORIS-CRISP-DESIGN-01 Cycle 2: capture the product shell evidence.

Starts the real local INQORIS server on an isolated database (scratchpad/design01_cycle2_data),
seeds a demo org owner with real projects/executions through the public HTTP API, then
captures with Chromium (Playwright) at 1366x768 and 1920x1080, in dark and light:
home, project workspace, settings (as org owner, real values), settings plan/usage,
sidebar expanded (Operations) and sidebar collapsed (Operations).

Writes PNGs to docs/evidence/design01/cycle2/ and CAPTURE_META.json.
Fails if any shot is not the exact viewport, duplicated, or if Settings shows an error.
"""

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

EVIDENCE = os.path.join(ROOT, "docs", "evidence", "design01", "cycle2")
SCRATCH = os.path.join(ROOT, "scratchpad")
ISOLATED = os.path.join(SCRATCH, "design01_cycle2_data")
USER = "demo"
PASSWORD = "Password123!"

os.environ.setdefault("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", "1")
os.environ["CHAOSMIND_ANALYSIS_ROOT"] = os.path.join(ROOT, "examples", "sample_project")

from playwright.sync_api import sync_playwright  # noqa: E402

from chaosmind.collab.server import create_server  # noqa: E402

META = {"screenshots": [], "states": {}, "checks": {}}


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24])


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def record_shot(page, name, width, theme, note):
    height = page.viewport_size["height"]
    path = os.path.join(EVIDENCE, "%s-%dx%d-%s.png" % (name, width, height, theme))
    page.wait_for_timeout(350)
    page.screenshot(path=path, full_page=False)
    w, h = png_size(path)
    if (w, h) != (width, height):
        raise RuntimeError("wrong pixel size for %s: %dx%d" % (path, w, h))
    overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    META["screenshots"].append({
        "file": os.path.basename(path),
        "surface": name,
        "theme": theme,
        "viewport": "%dx%d" % (width, height),
        "pixels": "%dx%d" % (w, h),
        "bytes": os.path.getsize(path),
        "sha256": sha256_file(path),
        "horizontal_overflow_px": overflow,
        "note": note,
    })
    print("captured", os.path.basename(path), "%dx%d" % (w, h), "overflow", overflow)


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


def capture_pass(browser, width, theme, seeded):
    height = 768 if width == 1366 else 1080
    st, _ = api(seeded["base"], "POST", "/api/settings/appearance", {"theme": theme}, token=seeded["demo_token"])
    if st != 200:
        raise RuntimeError("could not set account theme: %s" % st)
    context = browser.new_context(viewport={"width": width, "height": height})
    context.add_init_script("localStorage.setItem('inqoris-theme', %s);" % json.dumps(theme))
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    # Sign in through the real form
    page.goto(seeded["base"] + "/")
    page.wait_for_selector("#auth-panel:not(.hidden)", timeout=15000)
    page.fill("#login-form input[name='identifier']", USER)
    page.fill("#login-form input[name='password']", PASSWORD)
    page.click("#login-form button[type='submit']")
    page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
    page.wait_for_selector("#discover-results .item", timeout=15000)
    page.wait_for_timeout(700)

    # 1. Home
    theme_class = page.evaluate("() => document.documentElement.className")
    if "theme-" + theme not in theme_class:
        raise RuntimeError("theme class not applied: %r" % theme_class)
    record_shot(page, "home", width, theme,
                "Home view in the shell: grouped sidebar, workspace switcher, New operation button, top bar with breadcrumb and search, no global Next step/Plan/Usage cards")
    META["checks"]["theme_class_%d_%s" % (width, theme)] = theme_class

    # 2. Project workspace
    page.click(".sidebar .nav-item[data-view='projects']")
    page.wait_for_selector("#projects-list .item", timeout=15000)
    card = page.locator("#projects-list .item", has_text="Checkout Service Audit").first
    card.locator("button", has_text="Open project").click()
    page.wait_for_selector("#view-project:not(.hidden)", timeout=15000)
    page.wait_for_function("() => (document.querySelector('#project-header h2') || {}).textContent === 'Checkout Service Audit'", timeout=15000)
    page.wait_for_selector("#ptab-profile .meta", state="attached", timeout=15000)
    page.wait_for_timeout(700)
    page.evaluate("window.scrollTo(0, 0)")
    record_shot(page, "project-workspace", width, theme,
                "Project workspace for Checkout Service Audit inside the shell: sidebar, top bar breadcrumb and context, project tab strip and nested project tabs")

    # 3. Settings as the demo org owner (/settings real route, loaded with real values)
    page.goto(seeded["base"] + "/settings")
    page.wait_for_selector("#view-settings:not(.hidden)", timeout=15000)
    page.wait_for_function("() => (document.getElementById('plan-name') || {}).textContent && document.getElementById('plan-name').textContent.trim().length > 0", timeout=15000)
    page.wait_for_function("() => (document.getElementById('display_name') || {}).value && document.getElementById('display_name').value.length > 0", timeout=15000)
    page.wait_for_timeout(800)
    settings_state = page.evaluate("""() => ({
        errorHidden: document.getElementById('settings-error').classList.contains('hidden'),
        errorText: document.getElementById('settings-error').textContent.trim(),
        loadingText: document.getElementById('settings-loading').textContent.trim(),
        displayName: (document.getElementById('display_name') || {}).value || '',
        email: (document.getElementById('email') || {}).value || '',
        planName: (document.getElementById('plan-name') || {}).textContent || '',
        planPrice: (document.getElementById('plan-price') || {}).textContent || '',
        planLimits: (document.getElementById('plan-limits') || {}).textContent || '',
        usageSeats: (document.getElementById('usage-seats') || {}).textContent || '',
        usageOperations: (document.getElementById('usage-operations') || {}).textContent || '',
        subscriptionState: (document.getElementById('subscription-state') || {}).textContent || '',
        nextStep: (document.getElementById('next-step-text') || {}).textContent || '',
        memberRows: document.querySelectorAll('#member_list li').length,
        sidebarVisible: !!document.getElementById('sidebar') && document.getElementById('sidebar').getBoundingClientRect().width > 200
    })""")
    META["states"]["settings_%dx%d_%s" % (width, height, theme)] = settings_state
    if not settings_state["errorHidden"]:
        raise RuntimeError("settings error shown: %s" % settings_state["errorText"])
    if not settings_state["displayName"] or not settings_state["planName"]:
        raise RuntimeError("settings not filled with real values: %r" % settings_state)
    page.evaluate("window.scrollTo(0, 0)")
    record_shot(page, "settings", width, theme,
                "Settings route /settings inside the shell as the org owner: sidebar stays visible, Account profile with real values, settings section nav; state %s" % json.dumps(settings_state))

    # 3b. Settings plan and usage section (moved global cards)
    page.evaluate("() => { const el = document.getElementById('settings-plan'); if (el) window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 70); }")
    page.wait_for_timeout(400)
    record_shot(page, "settings-plan", width, theme,
                "Settings Plan and usage section: the former global Next step, Plan and Usage cards now live only inside Settings")

    # 4/5. Sidebar expanded and collapsed on the Operations view (project tab strip + nested strip)
    page.goto(seeded["base"] + "/")
    page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
    page.wait_for_selector("#view-executions:not(.hidden)", timeout=15000)
    page.wait_for_selector("#executions-tab-strip .tab", timeout=15000)
    page.click("#executions-tab-strip button.tab[data-tab-id='%s']" % seeded["project_a"]["id"])
    page.wait_for_selector("#executions-body tr", timeout=15000)
    page.wait_for_timeout(800)
    page.evaluate("window.scrollTo(0, 0)")
    expanded_width = page.evaluate("() => document.getElementById('sidebar').getBoundingClientRect().width")
    if round(expanded_width) != 260:
        raise RuntimeError("expanded sidebar width is %s, expected 260" % expanded_width)
    record_shot(page, "sidebar-expanded", width, theme,
                "Operations view with the sidebar expanded (260 px): project tab strip with tabs, top bar, executions table")

    page.click("#topbar-sidebar-toggle")
    page.wait_for_timeout(500)
    collapsed_width = page.evaluate("() => document.getElementById('sidebar').getBoundingClientRect().width")
    if round(collapsed_width) != 56:
        raise RuntimeError("collapsed sidebar width is %s, expected 56" % collapsed_width)
    record_shot(page, "sidebar-collapsed", width, theme,
                "Operations view with the sidebar collapsed to 56 px (icons and tooltips only), state kept in localStorage")

    # Sanity: right details panel opens from an execution row and closes
    page.locator("#executions-body tr").first.click()
    page.wait_for_selector("#details-panel:not([hidden])", timeout=15000)
    page.wait_for_selector("#execution-detail .detail-grid", timeout=15000)
    panel_open = page.evaluate("() => !document.getElementById('details-panel').hidden")
    page.click("#details-close")
    page.wait_for_timeout(300)
    panel_closed = page.evaluate("() => document.getElementById('details-panel').hidden")
    META["checks"]["details_panel_%d_%s" % (width, theme)] = {"opened": panel_open, "closed": panel_closed,
                                                              "expanded_sidebar_px": expanded_width,
                                                              "collapsed_sidebar_px": collapsed_width}
    if errors:
        META["checks"]["page_errors_%d_%s" % (width, theme)] = errors
    context.close()


def main():
    if os.path.exists(ISOLATED):
        shutil.rmtree(ISOLATED)
    os.makedirs(ISOLATED)
    os.makedirs(EVIDENCE, exist_ok=True)
    # clean old PNGs in the evidence folder
    for name in os.listdir(EVIDENCE):
        if name.endswith(".png"):
            os.remove(os.path.join(EVIDENCE, name))
    httpd, svc = create_server(db_path=os.path.join(ISOLATED, "platform.db"),
                               storage_dir=os.path.join(ISOLATED, "uploads"),
                               host="127.0.0.1", port=0)
    base = "http://127.0.0.1:%d" % httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    print("server", base)

    st, reg = api(base, "POST", "/api/auth/register", {
        "username": USER, "email": "demo@example.com", "password": PASSWORD, "display_name": "Demo User"})
    if st not in (200, 201):
        raise RuntimeError("register failed: %s %s" % (st, reg))
    token = reg["token"]
    st, org = api(base, "POST", "/api/organizations", {"name": "Acme Engineering", "slug": "acme-engineering"}, token=token)
    if st not in (200, 201):
        raise RuntimeError("org failed: %s %s" % (st, org))
    st, proj_a = api(base, "POST", "/api/projects", {
        "name": "Checkout Service Audit", "visibility": "private", "org_id": org["id"],
        "category": "backend", "tags": "python,payments",
        "description": "Static audit of checkout handlers and payment retries."}, token=token)
    if "id" not in proj_a:
        raise RuntimeError("project failed: %s %s" % (st, proj_a))
    st, proj_b = api(base, "POST", "/api/projects", {
        "name": "Payments API Review", "visibility": "private", "category": "backend",
        "tags": "api,review", "description": "Review of the payments API request handlers."}, token=token)
    if "id" not in proj_b:
        raise RuntimeError("project b failed: %s %s" % (st, proj_b))

    def make_exec(pid, operation, request, key, run=True):
        st, created = api(base, "POST", "/api/projects/%s/executions" % pid, {
            "domain": "software_debugging", "request": request,
            "operation": operation, "idempotency_key": key}, token=token)
        if "id" not in created:
            raise RuntimeError("create execution failed: %s %s" % (st, created))
        if run:
            st2, result = api(base, "POST", "/api/executions/%s/run" % created["id"], {}, token=token)
            if st2 not in (200, 201):
                raise RuntimeError("run %s failed: %s %s" % (operation, st2, result))
        return created["id"]

    sample = os.path.join(ROOT, "examples", "sample_project")
    make_exec(proj_a["id"], "workflow.execution", {}, "c2-workflow-1")
    make_exec(proj_a["id"], "project.structure.summary", {"root": sample}, "c2-structure-1")
    make_exec(proj_b["id"], "project.structure.summary", {"root": sample}, "c2-b-1")

    st, proj_c = api(base, "POST", "/api/projects", {
        "name": "Cache Layer Study", "visibility": "public", "category": "research",
        "tags": "cache,research", "description": "Public research project on cache invalidation."}, token=token)
    if "id" not in proj_c:
        raise RuntimeError("project c failed: %s %s" % (st, proj_c))

    seeded = {"base": base, "project_a": proj_a, "project_b": proj_b, "project_c": proj_c, "demo_token": token}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for width in (1366, 1920):
            for theme in ("dark", "light"):
                capture_pass(browser, width, theme, seeded)
        browser.close()

    httpd.shutdown()
    time.sleep(0.3)
    hashes = [s["sha256"] for s in META["screenshots"]]
    META["checks"]["unique_screenshots"] = len(set(hashes)) == len(hashes)
    META["checks"]["screenshot_count"] = len(hashes)
    if not META["checks"]["unique_screenshots"]:
        raise RuntimeError("duplicate screenshots detected")
    for shot in META["screenshots"]:
        if shot["horizontal_overflow_px"] > 0:
            print("WARNING horizontal overflow:", shot["file"], shot["horizontal_overflow_px"])
    with open(os.path.join(EVIDENCE, "CAPTURE_META.json"), "w", encoding="utf-8") as f:
        json.dump(META, f, indent=2)
    print("screenshots:", len(META["screenshots"]))


if __name__ == "__main__":
    main()
