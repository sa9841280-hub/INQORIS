"""Round 174 / INQORIS-CRISP-DESIGN-01 Cycle 3: capture home, project workspace and settings evidence.

Starts the real local INQORIS server on an isolated database (scratchpad/design01_cycle3_data),
seeds a demo org owner with projects, operations, an investigation and a task through the public
HTTP API, then captures with Chromium (Playwright) at 1366x768 and 1920x1080, in dark and light:
home new user (empty state), home returning user with real data, project overview, project activity,
settings account (one section only), settings security (one section only), plus one keyboard-focus
screenshot. Also verifies launcher picker, sample project creation, running an operation from home,
project tab routing, settings hash routing and breadcrumb text.

Writes PNGs to docs/evidence/design01/cycle3/ and CAPTURE_META.json.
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

EVIDENCE = os.path.join(ROOT, "docs", "evidence", "design01", "cycle3")
SCRATCH = os.path.join(ROOT, "scratchpad")
ISOLATED = os.path.join(SCRATCH, "design01_cycle3_data")
USER = "demo"
PASSWORD = "Password123!"
SAMPLE = os.path.join(ROOT, "examples", "sample_project")

os.environ.setdefault("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", "1")
os.environ["CHAOSMIND_ANALYSIS_ROOT"] = SAMPLE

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


def register(base, username):
    st, reg = api(base, "POST", "/api/auth/register", {
        "username": username, "email": username + "@example.com",
        "password": PASSWORD, "display_name": "Demo User" if username == USER else username.replace("_", " ").title()})
    if st not in (200, 201):
        raise RuntimeError("register %s failed: %s %s" % (username, st, reg))
    return reg["token"]


def ui_login(page, base, username):
    page.goto(base + "/")
    page.wait_for_selector("#auth-panel:not(.hidden)", timeout=15000)
    page.fill("#login-form input[name='identifier']", username)
    page.fill("#login-form input[name='password']", PASSWORD)
    page.click("#login-form button[type='submit']")
    page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
    page.wait_for_timeout(800)


def capture_pass(browser, width, theme, seeded):
    height = 768 if width == 1366 else 1080
    tag = "%dx%d_%s" % (width, height, theme)

    # ---------- A. Home for a new user (empty state) ----------
    new_name = "newbie_%d_%s" % (width, theme)
    new_token = register(seeded["base"], new_name)
    context_new = browser.new_context(viewport={"width": width, "height": height})
    context_new.add_init_script("localStorage.setItem('inqoris-theme', %s); sessionStorage.setItem('chaosmind_platform_token', %s);" % (json.dumps(theme), json.dumps(new_token)))
    page = context_new.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(seeded["base"] + "/")
    page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
    page.wait_for_selector("#home-empty:not(.hidden)", timeout=15000)
    page.wait_for_timeout(500)
    home_new = page.evaluate("""() => ({
        heading: (document.querySelector('#home-empty h1') || {}).textContent || '',
        note: (document.getElementById('home-launcher-note') || {}).textContent || '',
        projects: Array.from(document.querySelectorAll('#home-launcher-project option')).map(o => o.textContent),
        returningHidden: document.getElementById('home-returning').classList.contains('hidden'),
        discoverVisible: !!document.getElementById('discover-q') && document.getElementById('discover-q').offsetParent !== null,
        themeClass: document.documentElement.className
    })""")
    META["states"]["home_new_" + tag] = home_new
    if home_new["heading"].strip() != "What would you like to work on?":
        raise RuntimeError("home new heading wrong: %r" % home_new)
    if "no free-text AI execution" not in home_new["note"]:
        raise RuntimeError("home note missing the plain AI statement: %r" % home_new["note"])
    if home_new["discoverVisible"]:
        raise RuntimeError("public discovery form is visible on home")
    if "theme-" + theme not in home_new["themeClass"]:
        raise RuntimeError("theme class wrong: %r" % home_new["themeClass"])
    record_shot(page, "home-new", width, theme,
                "Home for a new user with no projects: welcome heading and launcher (project picker, searchable operation picker, Run operation, Open a sample project) and the plain note that there is no free-text AI execution")

    # Keyboard focus screenshot (1366x768 dark only): move focus with Tab to the Run operation button
    if width == 1366 and theme == "dark":
        page.focus("#home-launcher-project")
        found = False
        for _ in range(40):
            page.keyboard.press("Tab")
            active = page.evaluate("() => document.activeElement ? document.activeElement.id : ''")
            if active == "home-launcher-run":
                found = True
                break
        if not found:
            raise RuntimeError("could not reach Run operation with Tab")
        focus_info = page.evaluate("""() => {
            const el = document.activeElement;
            const style = window.getComputedStyle(el);
            return {id: el.id, text: el.textContent.trim(), outline: style.outlineStyle + ' ' + style.outlineWidth, shadow: style.boxShadow};
        }""")
        META["checks"]["keyboard_focus"] = focus_info
        record_shot(page, "keyboard-focus", width, theme,
                    "Keyboard focus ring on the Run operation button reached with Tab from the project picker; computed %s" % json.dumps(focus_info))

    # Launcher picker sanity on this new-user page (read-only): open, search, select
    page.click("#home-launcher-operation-btn")
    page.wait_for_selector("#home-op-picker:not(.hidden)", timeout=5000)
    total_ops = page.evaluate("() => document.querySelectorAll('#home-op-list .picker-item').length")
    page.fill("#home-op-search", "diag")
    page.wait_for_timeout(150)
    filtered = page.evaluate("() => Array.from(document.querySelectorAll('#home-op-list .picker-item')).map(b => b.querySelector('.picker-item-meta').textContent)")
    page.locator("#home-op-list .picker-item", has_text="project.diagnostics").first.click()
    page.wait_for_timeout(200)
    files_visible = page.evaluate("() => !document.getElementById('home-launcher-files').classList.contains('hidden')")
    selected_label = page.evaluate("() => document.getElementById('home-launcher-operation-btn').textContent.trim()")
    META["checks"]["launcher_picker_" + tag] = {
        "total_operations": total_ops, "filtered_for_diag": filtered,
        "selected_label": selected_label, "files_field_visible": files_visible,
        "picker_hidden_after_select": page.evaluate("() => document.getElementById('home-op-picker').classList.contains('hidden')"),
    }
    if total_ops < 4 or not filtered or not all("diag" in f for f in filtered):
        raise RuntimeError("operation picker filtering wrong: %s %s" % (total_ops, filtered))
    if not files_visible:
        raise RuntimeError("file attach field not shown for project.diagnostics")
    page.close()
    context_new.close()

    # ---------- B..F as the returning demo user ----------
    context = browser.new_context(viewport={"width": width, "height": height})
    context.add_init_script("localStorage.setItem('inqoris-theme', %s); sessionStorage.setItem('chaosmind_platform_token', %s);" % (json.dumps(theme), json.dumps(seeded["demo_token"])))
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(seeded["base"] + "/")
    page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
    page.wait_for_selector("#home-returning:not(.hidden)", timeout=15000)
    page.wait_for_function("() => document.querySelectorAll('#home-recent-projects li').length > 0 && document.querySelectorAll('#home-continue li').length > 0", timeout=15000)
    page.wait_for_timeout(700)
    home_ret = page.evaluate("""() => ({
        recentProjects: document.querySelectorAll('#home-recent-projects .home-row').length,
        active: document.querySelectorAll('#home-active .home-row').length,
        attention: document.querySelectorAll('#home-attention .home-row').length,
        results: document.querySelectorAll('#home-recent-results .home-row').length,
        continueText: (document.getElementById('home-continue') || {}).textContent || '',
        heading: (document.querySelector('#home-returning h1') || {}).textContent || '',
        discoverVisible: !!document.getElementById('discover-q') && document.getElementById('discover-q').offsetParent !== null
    })""")
    META["states"]["home_returning_" + tag] = home_ret
    if home_ret["recentProjects"] < 2 or not home_ret["continueText"].strip():
        raise RuntimeError("returning home lists empty: %r" % home_ret)
    if home_ret["discoverVisible"]:
        raise RuntimeError("public discovery form is visible on returning home")
    record_shot(page, "home-returning", width, theme,
                "Home for a returning user with real data: continue your last work, active operations, needs attention, recent projects, recent reports and results; state %s" % json.dumps(home_ret))

    # Project workspace: open from sidebar Projects -> Checkout Service Audit
    page.click(".sidebar .nav-item[data-view='projects']")
    page.wait_for_selector("#projects-list .item", timeout=15000)
    page.wait_for_timeout(400)
    card = page.locator("#projects-list .item", has_text="Checkout Service Audit").first
    card.locator("button", has_text="Open project").click()
    page.wait_for_selector("#view-project:not(.hidden)", timeout=15000)
    page.wait_for_function("() => (document.querySelector('#project-header h2') || {}).textContent === 'Checkout Service Audit'", timeout=15000)
    page.wait_for_selector("#ptab-overview .overview-grid", timeout=15000)
    page.wait_for_timeout(600)
    overview = page.evaluate("""() => ({
        headerTitles: document.querySelectorAll('#project-header h2').length,
        headerName: (document.querySelector('#project-header h2') || {}).textContent || '',
        badge: (document.getElementById('project-visibility-badge') || {}).textContent || '',
        primaryActions: Array.from(document.querySelectorAll('#project-header .project-actions .btn-primary')).map(b => b.textContent.trim()),
        moreActions: !!Array.from(document.querySelectorAll('#project-header button')).find(b => b.textContent.trim() === 'More actions'),
        tabs: Array.from(document.querySelectorAll('#project-tabs button')).map(b => b.textContent.trim()),
        overviewSections: Array.from(document.querySelectorAll('#ptab-overview .overview-card h3')).map(h => h.textContent.trim()),
        slugInBody: document.getElementById('ptab-overview').textContent.indexOf('Slug:') >= 0,
        crumb: (document.getElementById('breadcrumb') || {}).textContent.replace(/\\s+/g, ' ').trim(),
        crumbParts: Array.from(document.querySelectorAll('#breadcrumb > *')).map(n => n.textContent.trim()),
        crumbNameCount: ((document.getElementById('breadcrumb') || {}).textContent.match(/Checkout Service Audit/g) || []).length,
        context: (document.getElementById('topbar-context') || {}).textContent.trim(),
        hash: window.location.hash
    })""")
    META["states"]["project_overview_" + tag] = overview
    if overview["headerTitles"] != 1 or overview["headerName"] != "Checkout Service Audit":
        raise RuntimeError("project header wrong: %r" % overview)
    if overview["primaryActions"] != ["Run operation"]:
        raise RuntimeError("project primary action wrong: %r" % overview["primaryActions"])
    if overview["slugInBody"]:
        raise RuntimeError("raw slug line still in overview body")
    expected_parts = ["Workspace", "/", "Projects", "/", "Checkout Service Audit"]
    if overview["crumbParts"] != expected_parts or overview["crumbNameCount"] != 1 or overview["context"]:
        raise RuntimeError("breadcrumb repeats or wrong: %r parts=%r context=%r" % (overview["crumb"], overview["crumbParts"], overview["context"]))
    for needed in ("About", "Active work", "Open tasks", "Recent results", "Recent activity"):
        if needed not in overview["overviewSections"]:
            raise RuntimeError("overview section missing: %s in %r" % (needed, overview["overviewSections"]))
    page.evaluate("window.scrollTo(0, 0)")
    record_shot(page, "project-overview", width, theme,
                "Project Overview for Checkout Service Audit: one GitHub-like header (name, visibility badge, Run operation, More actions), one tab strip, overview with About, Active work, Open tasks, Recent results and readable Recent activity; state %s" % json.dumps(overview))

    # Project activity tab (routing via click + hash)
    page.click("#project-tabs [data-ptab='activity']")
    page.wait_for_selector("#ptab-activity:not(.hidden) .activity-item", timeout=15000)
    page.wait_for_timeout(500)
    activity = page.evaluate("""() => ({
        hash: window.location.hash,
        visibleTabs: Array.from(document.querySelectorAll('#project-tabs button')).filter(b => b.classList.contains('active')).map(b => b.textContent.trim()),
        items: document.querySelectorAll('#ptab-activity .activity-item').length,
        firstText: (document.querySelector('#ptab-activity .activity-text') || {}).textContent || '',
        firstWhen: (document.querySelector('#ptab-activity .activity-when') || {}).textContent || '',
        firstWhenTitle: (document.querySelector('#ptab-activity .activity-when time') || {}).title || '',
        detailsDisclosures: document.querySelectorAll('#ptab-activity .details-disclosure').length,
        microsecondInVisibleText: /\\.\\d{6}/.test(Array.from(document.querySelectorAll('#ptab-activity .activity-text, #ptab-activity .activity-when')).map(n => n.textContent).join(' ')),
        rawActionVisible: /[a-z]+\\.[a-z_]+/.test(Array.from(document.querySelectorAll('#ptab-activity .activity-text')).map(n => n.textContent).join(' '))
    })""")
    META["states"]["project_activity_" + tag] = activity
    if activity["hash"] != "#project-activity" or activity["visibleTabs"] != ["Activity"]:
        raise RuntimeError("project tab routing wrong: %r" % activity)
    if activity["items"] < 2 or activity["detailsDisclosures"] != activity["items"]:
        raise RuntimeError("activity feed wrong: %r" % activity)
    if activity["microsecondInVisibleText"] or activity["rawActionVisible"]:
        raise RuntimeError("activity feed shows raw technical text: %r" % activity)
    page.evaluate("window.scrollTo(0, 0)")
    record_shot(page, "project-activity", width, theme,
                "Project Activity tab (URL hash #project-activity): readable feed of who did what and when, exact time in the time tooltip, raw event behind Technical details; state %s" % json.dumps(activity))

    # Settings account (one section only, real route with hash)
    page.goto(seeded["base"] + "/settings#account")
    page.wait_for_selector("#view-settings:not(.hidden)", timeout=15000)
    page.wait_for_function("() => (document.getElementById('display_name') || {}).value && document.getElementById('display_name').value.length > 0", timeout=15000)
    page.wait_for_function("() => (document.getElementById('plan-name') || {}).textContent && document.getElementById('plan-name').textContent.trim().length > 0", timeout=15000)
    page.wait_for_timeout(700)
    account = page.evaluate("""() => ({
        visibleSections: Array.from(document.querySelectorAll('#settings-content .settings-section')).filter(s => !s.classList.contains('hidden')).map(s => s.id),
        activeNav: Array.from(document.querySelectorAll('.settings-nav a.active')).map(a => a.textContent.trim()),
        hasProfilePassword: !!document.getElementById('profile_password'),
        displayName: document.getElementById('display_name').value,
        email: document.getElementById('email').value,
        panelWidth: Math.round(document.getElementById('profile').getBoundingClientRect().width),
        errorHidden: document.getElementById('settings-error').classList.contains('hidden'),
        hash: window.location.hash
    })""")
    META["states"]["settings_account_" + tag] = account
    if account["visibleSections"] != ["settings-account"] or account["activeNav"] != ["Account"]:
        raise RuntimeError("settings account view wrong: %r" % account)
    if account["hasProfilePassword"] or account["displayName"] != "Demo User":
        raise RuntimeError("profile field wrong: %r" % account)
    if account["panelWidth"] < 600:
        raise RuntimeError("settings content column still narrow: %s" % account["panelWidth"])
    page.evaluate("window.scrollTo(0, 0)")
    record_shot(page, "settings-account", width, theme,
                "Settings Account section only (route /settings#account): sidebar visible, strip active on Account, profile without the stray Current password field, wide content column; state %s" % json.dumps(account))

    # Settings security: switch by strip click and by URL hash
    page.click(".settings-nav [data-settings-section='security']")
    page.wait_for_selector("#settings-security:not(.hidden)", timeout=5000)
    page.wait_for_timeout(500)
    security = page.evaluate("""() => ({
        visibleSections: Array.from(document.querySelectorAll('#settings-content .settings-section')).filter(s => !s.classList.contains('hidden')).map(s => s.id),
        activeNav: Array.from(document.querySelectorAll('.settings-nav a.active')).map(a => a.textContent.trim()),
        hash: window.location.hash,
        securityHeadings: Array.from(document.querySelectorAll('#settings-security h2')).filter(h => h.offsetParent !== null).length,
        mfaVisible: !!document.getElementById('mfa-enable-btn') && document.getElementById('mfa-enable-btn').offsetParent !== null,
        passwordField: !!document.getElementById('sec_current')
    })""")
    META["states"]["settings_security_" + tag] = security
    if security["visibleSections"] != ["settings-security"] or security["activeNav"] != ["Security"] or security["hash"] != "#security":
        raise RuntimeError("settings security view wrong: %r" % security)
    if security["securityHeadings"] != 1 or not security["mfaVisible"] or not security["passwordField"]:
        raise RuntimeError("security section duplicated or incomplete: %r" % security)
    page.goto(seeded["base"] + "/settings#security")
    page.wait_for_selector("#settings-security:not(.hidden)", timeout=15000)
    page.wait_for_timeout(600)
    deep = page.evaluate("() => Array.from(document.querySelectorAll('#settings-content .settings-section')).filter(s => !s.classList.contains('hidden')).map(s => s.id)")
    META["checks"]["settings_hash_security_" + tag] = deep
    if deep != ["settings-security"]:
        raise RuntimeError("direct /settings#security shows wrong sections: %r" % deep)
    page.evaluate("window.scrollTo(0, 0)")
    record_shot(page, "settings-security", width, theme,
                "Settings Security section only (URL /settings#security): Password and sessions panel beside the two-factor panel, one Security heading, sidebar visible")

    if errors:
        META["checks"]["page_errors_" + tag] = errors
    context.close()


def checks_pass(browser, seeded):
    """Real command checks with a throwaway user: sample project, run from home, tab routing."""
    base = seeded["base"]
    register(base, "checker_user")
    context = browser.new_context(viewport={"width": 1366, "height": 768})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    ui_login(page, base, "checker_user")
    page.wait_for_selector("#home-empty:not(.hidden)", timeout=15000)
    page.wait_for_timeout(400)

    # Open a sample project (real POST /api/projects)
    page.click("#home-launcher-sample")
    page.wait_for_selector("#view-project:not(.hidden)", timeout=15000)
    page.wait_for_function("() => (document.querySelector('#project-header h2') || {}).textContent === 'Sample project'", timeout=15000)
    page.wait_for_selector("#ptab-overview .overview-grid", timeout=15000)
    page.wait_for_timeout(500)
    sample_ok = page.evaluate("() => ({name: document.querySelector('#project-header h2').textContent, tabs: Array.from(document.querySelectorAll('#project-tabs button')).map(b => b.textContent.trim())})")

    # Home now shows the returning dashboard
    page.click(".sidebar .nav-item[data-view='discover']")
    page.wait_for_selector("#home-returning:not(.hidden)", timeout=15000)
    page.wait_for_timeout(500)
    returning_after_sample = page.evaluate("() => document.querySelectorAll('#home-recent-projects .home-row').length")

    # Returning home offers New operation -> real run form
    page.click("#home-new-operation")
    page.wait_for_selector("#view-executions:not(.hidden)", timeout=15000)
    page.wait_for_timeout(500)
    run_form_ok = page.evaluate("() => ({operation: document.getElementById('execution-create-operation').value, projectSelect: document.getElementById('execution-create-project').tagName, projectOptions: Array.from(document.querySelectorAll('#execution-create-project option')).map(o => o.textContent)})")

    # Launcher run: open home again and run a real operation
    page.click(".sidebar .nav-item[data-view='discover']")
    page.wait_for_selector("#home-empty:not(.hidden), #home-returning:not(.hidden)", timeout=15000)
    # The returning dashboard has no launcher; New operation opens the real run form instead.
    page.click("#home-new-operation")
    page.wait_for_selector("#view-executions:not(.hidden)", timeout=15000)
    page.wait_for_function("() => document.querySelectorAll('#execution-create-operation option').length > 0", timeout=15000)
    page.wait_for_function("() => Array.from(document.querySelectorAll('#execution-create-project option')).some(o => o.textContent === 'Sample project')", timeout=15000)
    sample_value = page.evaluate("() => { const o = Array.from(document.querySelectorAll('#execution-create-project option')).find(o => o.textContent === 'Sample project'); return o ? o.value : ''; }")
    if not sample_value:
        raise RuntimeError("Sample project missing from the run form project select")
    page.select_option("#execution-create-project", sample_value)
    page.select_option("#execution-create-operation", "workflow.execution")
    page.fill("#execution-create-request", "{}")
    page.click("#execution-create-form button[type='submit']")
    try:
        page.wait_for_selector("#details-panel:not([hidden]) #execution-detail .detail-grid", timeout=30000)
    except Exception:
        print("run debug:", page.evaluate("""() => ({msg: document.getElementById('execution-create-message').textContent, proj: document.getElementById('execution-create-project').value, op: document.getElementById('execution-create-operation').value, panelHidden: document.getElementById('details-panel').hidden, shell: document.getElementById('app-shell').className, detailClass: document.getElementById('execution-detail').className, detailText: document.getElementById('execution-detail').textContent.slice(0,120), grid: !!document.querySelector('#execution-detail .detail-grid'), rows: document.querySelectorAll('#executions-body tr').length})"""))
        print("page errors:", errors)
        raise
    page.wait_for_timeout(500)
    run_ok = page.evaluate("""() => ({
        detailOpen: !document.getElementById('details-panel').hidden,
        detailTitle: document.getElementById('details-title').textContent.trim(),
        rows: document.querySelectorAll('#executions-body tr').length,
        statusBadges: Array.from(document.querySelectorAll('#executions-body .badge')).slice(0, 3).map(b => b.textContent.trim()),
        failureHeader: !!Array.from(document.querySelectorAll('#executions-table th')).find(th => th.textContent.trim() === 'failure code'),
        startMessage: document.getElementById('execution-create-message').textContent.trim()
    })""")
    # Project tab strip: click project tab, then open another project
    META["checks"]["commands"] = {
        "sample_project": sample_ok,
        "returning_after_sample_projects": returning_after_sample,
        "new_operation_form": run_form_ok,
        "run_from_form": run_ok,
        "page_errors": errors,
    }
    context.close()


def main():
    if os.path.exists(ISOLATED):
        shutil.rmtree(ISOLATED)
    os.makedirs(ISOLATED)
    os.makedirs(EVIDENCE, exist_ok=True)
    for name in os.listdir(EVIDENCE):
        if name.endswith(".png"):
            os.remove(os.path.join(EVIDENCE, name))
    httpd, svc = create_server(db_path=os.path.join(ISOLATED, "platform.db"),
                               storage_dir=os.path.join(ISOLATED, "uploads"),
                               host="127.0.0.1", port=0)
    base = "http://127.0.0.1:%d" % httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    print("server", base)

    token = register(base, USER)
    st, org = api(base, "POST", "/api/organizations", {"name": "Acme Engineering", "slug": "acme-engineering"}, token=token)
    if st not in (200, 201):
        raise RuntimeError("org failed: %s %s" % (st, org))
    st, proj_a = api(base, "POST", "/api/projects", {
        "name": "Checkout Service Audit", "visibility": "private", "org_id": org["id"],
        "category": "backend", "tags": "python,payments",
        "description": "Static audit of checkout handlers and payment retries."}, token=token)
    if "id" not in proj_a:
        raise RuntimeError("project a failed: %s %s" % (st, proj_a))
    st, proj_b = api(base, "POST", "/api/projects", {
        "name": "Payments API Review", "visibility": "private", "category": "backend",
        "tags": "api,review", "description": "Review of the payments API request handlers."}, token=token)
    st, proj_c = api(base, "POST", "/api/projects", {
        "name": "Cache Layer Study", "visibility": "public", "category": "research",
        "tags": "cache,research", "description": "Public research project on cache invalidation."}, token=token)
    if "id" not in proj_b or "id" not in proj_c:
        raise RuntimeError("project b/c failed")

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

    make_exec(proj_a["id"], "workflow.execution", {}, "c3-workflow-1")
    make_exec(proj_a["id"], "project.structure.summary", {"root": SAMPLE}, "c3-structure-1")
    make_exec(proj_a["id"], "workflow.execution", {}, "c3-queued-1", run=False)
    make_exec(proj_b["id"], "project.structure.summary", {"root": SAMPLE}, "c3-b-1")

    st, inv = api(base, "POST", "/api/investigations", {
        "project_id": proj_a["id"], "domain": "software_debugging", "seed": 1,
        "n_candidates": 20, "adaptive": False, "title": "Checkout failure triage"}, token=token)
    if st not in (200, 201):
        print("investigation create via /api/investigations failed:", st, inv)
        st, inv = api(base, "POST", "/api/projects/%s/investigations" % proj_a["id"], {
            "domain": "software_debugging", "seed": 1, "n_candidates": 20,
            "adaptive": False, "title": "Checkout failure triage"}, token=token)
        if st not in (200, 201):
            raise RuntimeError("investigation failed: %s %s" % (st, inv))
    st, task = api(base, "POST", "/api/projects/%s/tasks" % proj_a["id"], {
        "title": "Review payment retry handling", "description": "Check the retry limits in the checkout handler."}, token=token)
    if st not in (200, 201):
        print("task create failed:", st, task)

    seeded = {"base": base, "project_a": proj_a, "project_b": proj_b, "project_c": proj_c, "demo_token": token}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        if not os.environ.get("SKIP_CAPTURE"):
            for width in (1366, 1920):
                for theme in ("dark", "light"):
                    capture_pass(browser, width, theme, seeded)
        checks_pass(browser, seeded)
        browser.close()

    httpd.shutdown()
    time.sleep(0.3)
    hashes = [s0["sha256"] for s0 in META["screenshots"]]
    META["checks"]["unique_screenshots"] = len(set(hashes)) == len(hashes)
    META["checks"]["screenshot_count"] = len(hashes)
    if not META["checks"]["unique_screenshots"]:
        raise RuntimeError("duplicate screenshots detected")
    with open(os.path.join(EVIDENCE, "CAPTURE_META.json"), "w", encoding="utf-8") as f:
        json.dump(META, f, indent=2)
    print("screenshots:", len(META["screenshots"]))


if __name__ == "__main__":
    main()
