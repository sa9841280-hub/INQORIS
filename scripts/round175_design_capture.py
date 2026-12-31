"""Round 175 / INQORIS-CRISP-DESIGN-01 Cycle 4: capture operations, results, reports and tabs evidence.

Starts the real local INQORIS server on an isolated database (scratchpad/design01_cycle4_data),
seeds a demo owner with projects, operations (queued, running, succeeded, failed), a result,
an autonomous investigation report and a new user for the empty home, then captures real pages
with Chromium (Playwright) at 1366x768 and 1920x1080 in dark and light for every Cycle 4 surface,
plus 2560x1440 and 1024x768 for the main screens. Also proves the four defect fixes in the UI:
only one two-factor panel is visible per state, the project overview shows no underscore tokens,
and settings form actions sit on their own full-width row at the panel left edge.

Writes PNGs to docs/evidence/design01/cycle4/ and CAPTURE_META.json.
"""

from __future__ import annotations

import hashlib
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

EVIDENCE = os.path.join(ROOT, "docs", "evidence", "design01", "cycle4")
SCRATCH = os.path.join(ROOT, "scratchpad")
ISOLATED = os.path.join(SCRATCH, "design01_cycle4_data")
WORKSPACE = os.path.join(ISOLATED, "workspace")
PROJECT_COPY = os.path.join(WORKSPACE, "sample_project")
REPORT_DIR = os.path.join(WORKSPACE, "reports")
USER = "demo"
PASSWORD = "Password123!"
SAMPLE_SRC = os.path.join(ROOT, "examples", "sample_project")

os.environ.setdefault("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", "1")
os.environ["CHAOSMIND_ANALYSIS_ROOT"] = WORKSPACE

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


def record_shot(page, name, width, theme, note, state=None, wait_ms=350):
    height = page.viewport_size["height"]
    path = os.path.join(EVIDENCE, "%s-%dx%d-%s.png" % (name, width, height, theme))
    page.wait_for_timeout(wait_ms)
    page.screenshot(path=path, full_page=False)
    w, h = png_size(path)
    if (w, h) != (width, height):
        raise RuntimeError("wrong pixel size for %s: %dx%d" % (path, w, h))
    overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
    entry = {
        "file": os.path.basename(path),
        "surface": name,
        "theme": theme,
        "viewport": "%dx%d" % (width, height),
        "pixels": "%dx%d" % (w, h),
        "bytes": os.path.getsize(path),
        "sha256": sha256_file(path),
        "horizontal_overflow_px": overflow,
        "state": state or {},
        "note": note,
    }
    META["screenshots"].append(entry)
    print("captured", os.path.basename(path), "%dx%d" % (w, h), "overflow", overflow)
    if width == 1024 and overflow > 0:
        raise RuntimeError("horizontal overflow at 1024 for %s: %s" % (name, overflow))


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


def register(base, username, display="Demo User"):
    st, reg = api(base, "POST", "/api/auth/register", {
        "username": username, "email": username + "@example.com",
        "password": PASSWORD, "display_name": display})
    if st not in (200, 201):
        raise RuntimeError("register %s failed: %s %s" % (username, st, reg))
    return reg["token"]


def seed(base):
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
    if "id" not in proj_b:
        raise RuntimeError("project b failed")

    def create_exec(pid, operation, request, key):
        st, created = api(base, "POST", "/api/projects/%s/executions" % pid, {
            "domain": "software_debugging", "request": request,
            "operation": operation, "idempotency_key": key}, token=token)
        if "id" not in created:
            raise RuntimeError("create execution failed: %s %s" % (st, created))
        return created["id"]

    def run_exec(eid):
        st, result = api(base, "POST", "/api/executions/%s/run" % eid, {}, token=token)
        return st, result

    ids = {}
    # Succeeded workflow run
    eid = create_exec(proj_a["id"], "workflow.execution", {}, "c4-workflow-1")
    ids["succeeded_workflow"] = eid
    st, res = run_exec(eid)
    print("workflow run:", st, str(res)[:160])

    # Add extra modules to the copied sample project so the review takes long enough
    # to observe the real running state through the live status polling.
    module_source = ("def run_%03d(items):\n    total = 0\n    for item in items:\n"
                     "        if item == None:\n            total += len(item)\n"
                     "        else:\n            total = total + item\n    return total\n")
    for i in range(650):
        with open(os.path.join(PROJECT_COPY, "module_%03d.py" % i), "w", encoding="utf-8") as f:
            f.write(module_source % i)

    # Succeeded code review workflow with a real report file (report_text from report_path)
    eid = create_exec(proj_a["id"], "workflow.code.review", {
        "root": PROJECT_COPY, "out_dir": REPORT_DIR, "title": "Checkout service code review"}, "c4-code-review-1")
    ids["succeeded_review"] = eid
    st, res = run_exec(eid)
    print("code review workflow:", st, str(res)[:200])
    META["checks"]["seed_code_review"] = {"status": st, "result_keys": list(res.keys()) if isinstance(res, dict) else str(res)[:120]}

    # Failed diagnostics run: non-existent log file inside the allowed analysis root
    missing_root = os.path.join(WORKSPACE, "no-such-folder")
    st, created = api(base, "POST", "/api/projects/%s/executions" % proj_a["id"], {
        "domain": "software_debugging", "request": {"root": missing_root},
        "operation": "project.diagnostics", "idempotency_key": "c4-diagnostics-failed"}, token=token)
    ids["failed"] = created["id"]
    st, res = run_exec(created["id"])
    print("failed diagnostics:", st, str(res)[:220])
    st, failed_row = api(base, "GET", "/api/executions/%s" % created["id"], token=token)
    print("failed row status:", failed_row.get("status"), "error:", str(failed_row.get("error"))[:160], "code:", failed_row.get("failure_code"))

    # Succeeded structure summary (result summary, no report text)
    eid = create_exec(proj_a["id"], "project.structure.summary", {"root": PROJECT_COPY}, "c4-structure-1")
    ids["succeeded_structure"] = eid
    st, res = run_exec(eid)
    print("structure summary:", st, str(res)[:160])

    # Queued execution (created, not run)
    ids["queued"] = create_exec(proj_a["id"], "workflow.execution", {}, "c4-queued-1")

    # An investigation and an autonomous investigation for the report page
    st, inv = api(base, "POST", "/api/projects/%s/investigations" % proj_a["id"], {
        "domain": "software_debugging", "seed": 1, "n_candidates": 20,
        "adaptive": False, "title": "Checkout failure triage"}, token=token)
    print("investigation:", st, str(inv)[:120])
    st, auto = api(base, "POST", "/api/projects/%s/autonomous-investigations" % proj_a["id"], {
        "title": "Checkout retry failures",
        "problem_statement": "Payment retries fail after checkout timeouts.",
        "domain": "software_debugging", "max_steps": 3, "budget": 5}, token=token)
    print("autonomous investigation:", st, str(auto)[:200])
    auto_id = auto.get("id") if isinstance(auto, dict) else None
    if auto_id:
        st, rep = api(base, "GET", "/api/autonomous-investigations/%s/report" % auto_id, token=token)
        print("auto report:", st, str(rep)[:220])
        META["checks"]["seed_report"] = {"status": st, "keys": list(rep.keys()) if isinstance(rep, dict) else str(rep)[:100]}
    st, task = api(base, "POST", "/api/projects/%s/tasks" % proj_a["id"], {
        "title": "Review payment retry handling", "description": "Check the retry limits in the checkout handler."}, token=token)
    print("task:", st)
    return {"base": base, "token": token, "project_a": proj_a, "project_b": proj_b,
            "ids": ids, "auto_id": auto_id}


def make_context(browser, width, height, theme, token):
    context = browser.new_context(viewport={"width": width, "height": height})
    context.add_init_script(
        "localStorage.setItem('inqoris-theme', %s); sessionStorage.setItem('chaosmind_platform_token', %s);"
        % (json.dumps(theme), json.dumps(token)))
    return context


def capture_pass(browser, width, height, theme, seeded):
    tag = "%dx%d_%s" % (width, height, theme)
    main_screen = width in (1024, 1366, 1920, 2560)
    base = seeded["base"]
    context = make_context(browser, width, height, theme, seeded["token"])
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(base + "/")
    page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
    page.wait_for_timeout(900)

    # ---------- Operations catalogue ----------
    page.click(".sidebar .nav-item[data-view='operations']")
    page.wait_for_selector("#view-operations:not(.hidden)", timeout=15000)
    page.wait_for_function("() => document.querySelectorAll('#ops-catalogue .op-card').length > 0", timeout=15000)
    page.wait_for_timeout(400)
    cat = page.evaluate("""() => ({
        groups: Array.from(document.querySelectorAll('#ops-catalogue .ops-group-title')).map(n => n.textContent.trim()),
        cards: Array.from(document.querySelectorAll('#ops-catalogue .op-card')).map(n => n.textContent.trim()),
        names: Array.from(document.querySelectorAll('#ops-catalogue .op-card')).map(n => n.getAttribute('data-operation')),
        apiOperations: null,
        rawToken: /(^|[^a-zA-Z0-9])[a-z]+\\.[a-z.]+/.test(Array.from(document.querySelectorAll('#ops-catalogue .op-card')).map(n => n.textContent).join(' ')),
        underscoreToken: /\\b[a-z]+_[a-z_]+\\b/.test(Array.from(document.querySelectorAll('#ops-catalogue .op-card')).map(n => n.textContent).join(' ')),
        hasSearch: !!document.getElementById('ops-search')
    })""")
    META["states"]["catalogue_" + tag] = cat
    if len(cat["cards"]) < 6 or not cat["hasSearch"]:
        raise RuntimeError("catalogue incomplete: %r" % cat)
    if cat["rawToken"] or cat["underscoreToken"]:
        raise RuntimeError("catalogue shows raw identifiers: %r" % cat)
    record_shot(page, "operations-catalogue", width, theme,
                "Operations catalogue grouped by purpose with plain name, one-sentence description and search box; groups %s" % ", ".join(cat["groups"]),
                state={"groups": cat["groups"], "operation_count": len(cat["cards"])})

    # Search filter check (restore afterwards)
    page.fill("#ops-search", "diagnostic")
    page.wait_for_timeout(200)
    filtered = page.evaluate("() => Array.from(document.querySelectorAll('#ops-catalogue .op-card')).map(n => n.textContent.trim())")
    META["checks"]["catalogue_search_" + tag] = {"count": len(filtered), "cards": filtered[:4]}
    if not filtered or not all("diagnos" in f.lower() for f in filtered):
        raise RuntimeError("catalogue search wrong: %r" % filtered)
    page.fill("#ops-search", "")
    page.wait_for_timeout(200)

    # ---------- Operation workspace before a run ----------
    page.locator("#ops-catalogue .op-card[data-operation='project.diagnostics']").click()
    page.wait_for_selector("#view-operation:not(.hidden)", timeout=15000)
    page.wait_for_function("() => document.querySelectorAll('#operation-project option').length > 1", timeout=15000)
    page.wait_for_timeout(300)
    before = page.evaluate("""() => ({
        title: document.getElementById('operation-title').textContent.trim(),
        description: document.getElementById('operation-description').textContent.trim(),
        fields: Array.from(document.querySelectorAll('#operation-fields input, #operation-fields textarea')).map(i => i.id.replace('op-field-', '')),
        fieldLabels: Array.from(document.querySelectorAll('#operation-fields .field-label')).map(n => n.textContent.trim()),
        liveText: document.getElementById('operation-live').textContent.trim(),
        cancelHidden: document.getElementById('operation-cancel').classList.contains('hidden'),
        cancelNote: document.getElementById('operation-cancel-note').textContent.trim(),
        tabs: Array.from(document.querySelectorAll('#doc-tab-strip .doc-tab-label')).map(n => n.textContent.trim())
    })""")
    META["states"]["workspace_before_" + tag] = before
    if before["fields"] != ["root", "files", "max_findings", "log_file"]:
        raise RuntimeError("workspace fields do not match the API catalogue: %r" % before["fields"])
    if not before["cancelHidden"]:
        raise RuntimeError("Cancel must not be shown when the backend has no cancel action")
    record_shot(page, "operation-workspace-before-run", width, theme,
                "Focused operation workspace for Project diagnostics before any run: real catalogue fields %s, project picker, Run operation, Cancel hidden because the backend has no cancel action" % ", ".join(before["fields"]),
                state={"operation": "project.diagnostics", "fields": before["fields"], "tabs": before["tabs"]})

    # Draft submission is validated on the client only when required fields are missing
    page.click("#operation-run")
    page.wait_for_timeout(200)
    validation = page.evaluate("() => document.getElementById('operation-form-message').textContent.trim()")
    META["checks"]["workspace_validation_" + tag] = validation
    if "choose a project" not in validation.lower() and "required" not in validation.lower():
        raise RuntimeError("empty required field did not show a validation message: %r" % validation)

    # ---------- Running execution ----------
    # Start a real code review workflow from the page on the copied sample project, in a set of files
    # big enough to observe the live running state through polling.
    page.locator("#operation-back-btn").click()
    page.wait_for_selector("#view-operations:not(.hidden)", timeout=15000)
    page.wait_for_function("() => document.querySelectorAll('#ops-catalogue .op-card').length > 0", timeout=15000)
    page.locator("#ops-catalogue .op-card[data-operation='workflow.code.review']").click()
    page.wait_for_selector("#view-operation:not(.hidden)", timeout=15000)
    page.wait_for_function("() => document.querySelectorAll('#operation-project option').length > 1", timeout=15000)
    page.wait_for_timeout(250)
    project_value = page.evaluate("() => { const o = Array.from(document.querySelectorAll('#operation-project option')).find(o => o.textContent === 'Checkout Service Audit'); return o ? o.value : ''; }")
    if not project_value:
        raise RuntimeError("seeded project missing from operation project select")
    page.select_option("#operation-project", project_value)
    page.fill("#op-field-root", PROJECT_COPY)
    review_out = os.path.join(WORKSPACE, "reports-ui")
    page.fill("#op-field-out_dir", review_out)
    page.fill("#op-field-title", "Checkout service review")
    page.click("#operation-run")

    # Catch the running state: poll the live region until the badge reads Running.
    running_state = None
    deadline = time.time() + 25
    while time.time() < deadline:
        state = page.evaluate("""() => {
            const box = document.getElementById('operation-live');
            const badge = box ? box.querySelector('.live-status-row .badge') : null;
            const elapsed = box ? box.querySelector('.live-elapsed') : null;
            return {status: badge ? badge.textContent.trim() : '', elapsed: elapsed ? elapsed.textContent.trim() : '', text: box ? box.textContent.trim().slice(0, 200) : ''};
        }""")
        if state["status"].lower() == "running":
            running_state = state
            break
        if state["status"].lower() in ("succeeded", "failed"):
            break
        page.wait_for_timeout(120)
    if running_state is None:
        # Fallback: queued run workspace (state exists in the UI with real status)
        dbg = page.evaluate("""() => ({live: document.getElementById('operation-live').textContent.trim().slice(0,300), formMsg: document.getElementById('operation-form-message').textContent.trim(), rootVal: (document.getElementById('op-field-root')||{}).value, outVal: (document.getElementById('op-field-out_dir')||{}).value, projVal: (document.getElementById('operation-project')||{}).value, runDisabled: (document.getElementById('operation-run')||{}).disabled})""")
        print("RUNDEBUG", dbg, "errors", errors[:3])
        META["checks"]["running_state_" + tag] = {"captured": False, "note": "run finished before the running state could be sampled", "debug": dbg}
        raise RuntimeError("could not observe the running state in the operation workspace")
    META["states"]["workspace_running_" + tag] = running_state
    record_shot(page, "operation-running", width, theme,
                "Operation workspace while a real code review workflow is running: status Running and live elapsed %s" % running_state["elapsed"],
                state=running_state, wait_ms=30)
    # Confirm the screenshot really caught the running state before the run finished
    still = page.evaluate("() => { const b = document.querySelector('#operation-live .live-status-row .badge'); return b ? b.textContent.trim() : ''; }")
    META["checks"]["running_state_" + tag] = {"sampled": running_state, "status_after_shot": still}
    if still.lower() != "running":
        raise RuntimeError("running screenshot missed the running window: %r" % still)

    # Wait for success and capture the succeeded execution workspace
    page.wait_for_function("""() => {
        const b = document.querySelector('#operation-live .live-status-row .badge');
        return b && b.textContent.trim().toLowerCase() === 'succeeded';
    }""", timeout=60000)
    page.wait_for_timeout(400)
    succeeded = page.evaluate("""() => {
        const box = document.getElementById('operation-live');
        const badge = box.querySelector('.live-status-row .badge');
        const elapsed = box.querySelector('.live-elapsed');
        return {status: badge.textContent.trim(), elapsed: elapsed ? elapsed.textContent.trim() : '',
                hasOpenResult: !!document.getElementById('operation-open-result'),
                steps: document.querySelectorAll('#operation-live-steps tbody tr').length,
                text: box.textContent.trim().slice(0, 260)};
    }""")
    META["states"]["workspace_succeeded_" + tag] = succeeded
    if not succeeded["hasOpenResult"]:
        raise RuntimeError("succeeded workspace has no Open result button")
    record_shot(page, "operation-succeeded", width, theme,
                "Operation workspace after the real code review workflow succeeded: status Succeeded, final elapsed %s, steps %d, Open result" % (succeeded["elapsed"], succeeded["steps"]),
                state=succeeded)

    # ---------- Failed execution ----------
    page.locator("#operation-back-btn").click()
    page.wait_for_selector("#view-operations:not(.hidden)", timeout=15000)
    page.wait_for_function("() => document.querySelectorAll('#ops-catalogue .op-card').length > 0", timeout=15000)
    page.locator("#ops-catalogue .op-card[data-operation='project.diagnostics']").click()
    page.wait_for_selector("#view-operation:not(.hidden)", timeout=15000)
    page.wait_for_function("() => document.querySelectorAll('#operation-project option').length > 1", timeout=15000)
    page.wait_for_timeout(250)
    page.select_option("#operation-project", project_value)
    page.fill("#op-field-root", os.path.join(WORKSPACE, "no-such-folder"))
    page.click("#operation-run")
    page.wait_for_function("""() => {
        const b = document.querySelector('#operation-live .live-status-row .badge');
        return b && b.textContent.trim().toLowerCase() === 'failed';
    }""", timeout=60000)
    page.wait_for_timeout(400)
    failed = page.evaluate("""() => {
        const box = document.getElementById('operation-live');
        const badge = box.querySelector('.live-status-row .badge');
        const elapsed = box.querySelector('.live-elapsed');
        const err = document.getElementById('operation-live-error');
        return {status: badge.textContent.trim(), elapsed: elapsed ? elapsed.textContent.trim() : '',
                error: err ? err.textContent.trim() : '', hasErrorBox: !!err};
    }""")
    META["states"]["workspace_failed_" + tag] = failed
    if not failed["hasErrorBox"]:
        raise RuntimeError("failed run shows no real error box")
    record_shot(page, "operation-failed", width, theme,
                "Operation workspace after a real failed diagnostics run: status Failed, elapsed %s, real error message %s" % (failed["elapsed"], failed["error"][:160]),
                state=failed)

    # ---------- A result ----------
    page.click(".sidebar .nav-item[data-view='results']")
    page.wait_for_selector("#view-results:not(.hidden)", timeout=15000)
    page.wait_for_function("() => document.querySelectorAll('#results-list .result-card').length > 0", timeout=20000)
    page.wait_for_timeout(400)
    results = page.evaluate("""() => ({
        cards: Array.from(document.querySelectorAll('#results-list .result-card')).map(c => c.textContent.trim()),
        titles: Array.from(document.querySelectorAll('#results-list .result-title')).map(n => n.textContent.trim()),
        badges: Array.from(document.querySelectorAll('#results-list .result-card .badge')).map(n => n.textContent.trim()),
        rawToken: /\\b[a-z]+_[a-z_]+\\b/.test(Array.from(document.querySelectorAll('#results-list .result-card')).map(c => c.textContent).join(' '))
    })""")
    META["states"]["results_" + tag] = results
    if not results["titles"] or results["rawToken"]:
        raise RuntimeError("results list missing titles or shows underscore tokens: %r" % results)
    record_shot(page, "results-list", width, theme,
                "Results list: real succeeded runs with title, operation, status badge and time",
                state={"count": len(results["titles"]), "titles": results["titles"][:4]})
    # Open the code review result that has a real Markdown report body
    opened = page.evaluate("""() => {
        const cards = Array.from(document.querySelectorAll('#results-list .result-card'));
        const card = cards.find(c => /code review/i.test(c.textContent)) || cards[0];
        const btn = card ? card.querySelector('button') : null;
        if (btn) btn.click();
        return !!btn;
    }""")
    if not opened:
        raise RuntimeError("could not open a result")
    page.wait_for_selector("#view-result:not(.hidden)", timeout=15000)
    page.wait_for_function("() => document.querySelectorAll('#result-body h2, #result-body h3, #result-body pre').length > 0", timeout=20000)
    page.wait_for_timeout(500)
    result_state = page.evaluate("""() => ({
        title: document.getElementById('result-title').textContent.trim(),
        headings: Array.from(document.querySelectorAll('#result-body h2, #result-body h3, #result-body h4')).map(n => n.textContent.trim()).slice(0, 8),
        codeBlocks: document.querySelectorAll('#result-body pre.code-block').length,
        visibleCodeBlocks: Array.from(document.querySelectorAll('#result-body pre.code-block')).filter(p => p.offsetParent !== null).length,
        monoFont: (() => { const p = document.querySelector('#result-body pre.code-block'); return p ? window.getComputedStyle(p).fontFamily : ''; })(),
        bodyChars: document.getElementById('result-body').textContent.trim().length
    })""")
    META["states"]["result_open_" + tag] = result_state
    if not result_state["headings"] or result_state["visibleCodeBlocks"] < 1:
        raise RuntimeError("result body lacks headings or code blocks: %r" % result_state)
    record_shot(page, "result", width, theme,
                "Result page for a succeeded code review: title, meta, report body with %d headings and %d code blocks in the monospace stack" % (len(result_state["headings"]), result_state["codeBlocks"]),
                state=result_state)

    # ---------- A report ----------
    page.click(".sidebar .nav-item[data-view='reports']")
    page.wait_for_selector("#view-reports:not(.hidden)", timeout=15000)
    page.wait_for_timeout(1200)
    reports_state = page.evaluate("""() => ({
        cards: Array.from(document.querySelectorAll('#reports-list .result-card')).map(c => c.textContent.trim()),
        empty: !!document.querySelector('#reports-list .empty-state'),
        hasRawInput: !!document.getElementById('report-investigation-id')
    })""")
    if reports_state["hasRawInput"]:
        raise RuntimeError("reports view still shows the raw investigation id input")
    if not reports_state["cards"]:
        raise RuntimeError("reports view shows no reports; seed report missing: %r" % reports_state)
    page.locator("#reports-list .result-card button").first.click()
    page.wait_for_function("() => !document.getElementById('report-output').classList.contains('hidden') && document.getElementById('report-output').textContent.indexOf('Loading report') < 0", timeout=20000)
    page.wait_for_timeout(500)
    report_state = page.evaluate("""() => {
        const out = document.getElementById('report-output');
        return {title: (out.querySelector('.result-title') || {}).textContent || '',
                headings: Array.from(out.querySelectorAll('h2, h3, h4')).map(n => n.textContent.trim()).slice(0, 8),
                codeBlocks: out.querySelectorAll('pre.code-block').length,
                chars: out.textContent.trim().length,
                cards: Array.from(document.querySelectorAll('#reports-list .result-card')).map(c => c.textContent.trim())};
    }""")
    META["states"]["report_open_" + tag] = report_state
    record_shot(page, "report", width, theme,
                "Reports view with the real investigation report opened: card list and report body rendered from the API with headings and monospace blocks",
                state={"title": report_state["title"], "headings": report_state["headings"], "chars": report_state["chars"]})

    # ---------- Multitasking document tabs ----------
    # Open project, operation, result and report tabs, then reload and check restore.
    page.click(".sidebar .nav-item[data-view='projects']")
    page.wait_for_selector("#view-projects:not(.hidden)", timeout=15000)
    page.wait_for_timeout(700)
    page.evaluate("""() => {
        const btns = Array.from(document.querySelectorAll('#projects-list button, #discover-list button, .project-card button'));
        const b = btns.find(x => /Checkout Service Audit/.test(x.closest('article, .item, .card') ? x.closest('article, .item, .card').textContent : x.textContent));
        if (b) b.click();
    }""")
    page.wait_for_selector("#view-project:not(.hidden)", timeout=15000)
    page.wait_for_timeout(900)
    # Open operation tab from the catalogue
    page.click(".sidebar .nav-item[data-view='operations']")
    page.wait_for_function("() => document.querySelectorAll('#ops-catalogue .op-card').length > 0", timeout=15000)
    page.locator("#ops-catalogue .op-card[data-operation='workflow.execution']").click()
    page.wait_for_selector("#view-operation:not(.hidden)", timeout=15000)
    page.wait_for_timeout(400)
    # Open result tab
    page.click(".sidebar .nav-item[data-view='results']")
    page.wait_for_function("() => document.querySelectorAll('#results-list .result-card').length > 0", timeout=20000)
    page.wait_for_timeout(300)
    page.locator("#results-list .result-card button").first.click()
    page.wait_for_selector("#view-result:not(.hidden)", timeout=15000)
    page.wait_for_timeout(700)
    # Open report tab via Reports view
    page.click(".sidebar .nav-item[data-view='reports']")
    page.wait_for_function("() => document.querySelectorAll('#reports-list .result-card').length > 0", timeout=20000)
    page.locator("#reports-list .result-card button").first.click()
    page.wait_for_function("() => !document.getElementById('report-output').classList.contains('hidden')", timeout=20000)
    page.wait_for_function("() => { const t = document.querySelector('#doc-tab-strip .doc-tab.active .doc-tab-label'); return t && /^Report/.test(t.textContent); }", timeout=15000)
    # Switch to the project workspace tab so the multitasking screenshot shows tab switching
    page.locator("#doc-tab-strip .doc-tab", has_text="Checkout Service Audit").locator(".doc-tab-btn").click()
    page.wait_for_selector("#view-project:not(.hidden)", timeout=15000)
    page.wait_for_timeout(900)
    tabs_before = page.evaluate("""() => ({
        labels: Array.from(document.querySelectorAll('#doc-tab-strip .doc-tab-label')).map(n => n.textContent.trim()),
        active: (document.querySelector('#doc-tab-strip .doc-tab.active .doc-tab-label') || {}).textContent || '',
        closeButtons: document.querySelectorAll('#doc-tab-strip .doc-tab-close').length,
        stored: JSON.parse(localStorage.getItem('inqoris_document_tabs') || '{}')
    })""")
    META["states"]["tabs_" + tag] = {"beforeReload": tabs_before}
    if len(tabs_before["labels"]) < 5:
        raise RuntimeError("document tabs missing: %r" % tabs_before)
    record_shot(page, "multitasking-tabs", width, theme,
                "Multitasking document tabs: Home, project workspace, operation, result and report open together; closable tabs and the project workspace tab active; state %s" % ", ".join(tabs_before["labels"]),
                state={"labels": tabs_before["labels"], "active": tabs_before["active"]})

    # Switch to the report tab, then reload: the last active tab (report) must be restored
    page.locator("#doc-tab-strip .doc-tab", has_text="Report").locator(".doc-tab-btn").click()
    page.wait_for_selector("#view-reports:not(.hidden)", timeout=15000)
    page.wait_for_function("() => { const t = document.querySelector('#doc-tab-strip .doc-tab.active .doc-tab-label'); return t && /^Report/.test(t.textContent); }", timeout=15000)
    page.wait_for_timeout(400)
    tabs_before["active"] = page.evaluate("() => (document.querySelector('#doc-tab-strip .doc-tab.active .doc-tab-label') || {}).textContent || ''")
    tabs_before["labels"] = page.evaluate("() => Array.from(document.querySelectorAll('#doc-tab-strip .doc-tab-label')).map(n => n.textContent.trim())")
    page.reload()
    page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
    page.wait_for_timeout(2500)
    tabs_after = page.evaluate("""() => ({
        labels: Array.from(document.querySelectorAll('#doc-tab-strip .doc-tab-label')).map(n => n.textContent.trim()),
        active: (document.querySelector('#doc-tab-strip .doc-tab.active .doc-tab-label') || {}).textContent || '',
        view: Array.from(document.querySelectorAll('.view')).filter(v => !v.classList.contains('hidden')).map(v => v.id)
    })""")
    META["states"]["tabs_" + tag]["afterReload"] = tabs_after
    if "view-reports" not in tabs_after["view"]:
        print("RELOADDEBUG url", page.url, "stored", page.evaluate("() => localStorage.getItem('inqoris_document_tabs')"), "errors", errors[:5])
        raise RuntimeError("reports view not restored after reload: %r (before %r)" % (tabs_after, tabs_before))
    if tabs_after["labels"] != tabs_before["labels"]:
        raise RuntimeError("tabs did not survive reload: %r vs %r" % (tabs_after["labels"], tabs_before["labels"]))
    if "report" not in " ".join(tabs_after["view"]) or tabs_after["active"] != tabs_before["active"]:
        raise RuntimeError("last active tab was not restored: %r" % tabs_after)
    # Close the operation tab and confirm it is removed and stored
    page.locator("#doc-tab-strip .doc-tab", has_text="Workflow run").locator(".doc-tab-close").click()
    page.wait_for_timeout(400)
    closed = page.evaluate("""() => ({
        labels: Array.from(document.querySelectorAll('#doc-tab-strip .doc-tab-label')).map(n => n.textContent.trim()),
        storedLabels: (JSON.parse(localStorage.getItem('inqoris_document_tabs') || '{}').tabs || []).map(t => t.label)
    })""")
    META["checks"]["tab_close_" + tag] = closed
    if any("Workflow run" in l for l in closed["storedLabels"]):
        raise RuntimeError("closed tab still stored: %r" % closed)
    # Reset document tabs for the next pass
    page.evaluate("() => localStorage.removeItem('inqoris_document_tabs')")

    if errors:
        raise RuntimeError("page errors during capture %s: %r" % (tag, errors[:5]))
    page.close()
    context.close()


def capture_defect_proofs(browser, seeded):
    base = seeded["base"]
    width, height, theme = 1366, 768, "dark"
    context = make_context(browser, width, height, theme, seeded["token"])
    page = context.new_page()
    page.goto(base + "/settings#settings-security")
    page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
    page.wait_for_selector("#view-security:not(.hidden)", timeout=15000)
    page.wait_for_timeout(1200)
    off = page.evaluate("""() => ({
        enableVisible: !document.getElementById('mfa-security-panel').classList.contains('hidden') && document.getElementById('mfa-security-panel').offsetParent !== null,
        disableVisible: !document.getElementById('mfa-disable-form').classList.contains('hidden') && document.getElementById('mfa-disable-form').offsetParent !== null,
        twoFactorFlag: document.getElementById('two_factor') ? document.getElementById('two_factor').checked : null
    })""")
    META["checks"]["two_factor_off"] = off
    if not off["enableVisible"] or off["disableVisible"]:
        raise RuntimeError("two-factor off state wrong: %r" % off)
    record_shot(page, "settings-security-2fa-off", width, theme,
                "Security settings with two-factor off: only the enable panel is shown, the disable form is hidden by JS state",
                state=off)

    # Enable the preference through the real settings endpoint and reload the page
    st, body = api(base, "POST", "/api/settings/two_factor", {"enable": True, "current_password": PASSWORD}, token=seeded["token"])
    print("enable two_factor preference:", st, body)
    page.reload()
    page.wait_for_selector("#view-security:not(.hidden)", timeout=15000)
    page.wait_for_timeout(1200)
    on = page.evaluate("""() => ({
        enableVisible: !document.getElementById('mfa-security-panel').classList.contains('hidden') && document.getElementById('mfa-security-panel').offsetParent !== null,
        disableVisible: !document.getElementById('mfa-disable-form').classList.contains('hidden') && document.getElementById('mfa-disable-form').offsetParent !== null,
        twoFactorFlag: document.getElementById('two_factor') ? document.getElementById('two_factor').checked : null
    })""")
    META["checks"]["two_factor_on"] = on
    if on["enableVisible"] or not on["disableVisible"]:
        raise RuntimeError("two-factor on state wrong: %r" % on)
    record_shot(page, "settings-security-2fa-on", width, theme,
                "Security settings with two-factor on (real GET /api/settings two_factor_enabled true): only the disable form is shown",
                state=on)
    api(base, "POST", "/api/settings/two_factor", {"enable": False, "current_password": PASSWORD}, token=seeded["token"])

    # Account section: form actions on their own full-width row at the panel left edge
    page.goto(base + "/settings#settings-account")
    page.wait_for_selector("#view-settings:not(.hidden)", timeout=15000)
    page.wait_for_timeout(1200)
    actions = page.evaluate("""() => {
        const btn = document.getElementById('save_profile');
        const btnRect = btn.getBoundingClientRect();
        const panel = btn.closest('.panel, .card, section');
        const panelRect = panel.getBoundingClientRect();
        const grid = document.querySelector('#settings-account .form-grid');
        const gridRect = grid ? grid.getBoundingClientRect() : null;
        const row = btn.closest('.row');
        const rowRect = row.getBoundingClientRect();
        const style = window.getComputedStyle(row);
        return {
            buttonLeft: Math.round(btnRect.left),
            panelLeft: Math.round(panelRect.left),
            panelInnerLeft: Math.round(panelRect.left + parseFloat(window.getComputedStyle(panel).paddingLeft || '0')),
            rowLeft: Math.round(rowRect.left),
            rowWidth: Math.round(rowRect.width),
            panelWidth: Math.round(panelRect.width),
            gridBottom: gridRect ? Math.round(gridRect.bottom) : null,
            rowTop: Math.round(rowRect.top),
            rowBelowGrid: gridRect ? rowRect.top >= gridRect.bottom : null,
            borderTop: style.borderTopWidth
        };
    }""")
    META["checks"]["settings_actions"] = actions
    if not actions["rowBelowGrid"] or abs(actions["buttonLeft"] - actions["panelLeft"]) > 40:
        raise RuntimeError("settings actions not on their own row at the panel left edge: %r" % actions)
    if actions["rowWidth"] < actions["panelWidth"] - 90:
        raise RuntimeError("settings action row is not full width: %r" % actions)
    record_shot(page, "settings-account-actions", width, theme,
                "Account settings: Save profile sits on its own full-width row below the two-column fields, aligned to the panel left edge; measured %s" % json.dumps(actions),
                state=actions)
    page.close()
    context.close()


def capture_project_overview_proof(browser, seeded):
    base = seeded["base"]
    width, height, theme = 1366, 768, "dark"
    context = make_context(browser, width, height, theme, seeded["token"])
    page = context.new_page()
    page.goto(base + "/")
    page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
    page.wait_for_timeout(700)
    page.click(".sidebar .nav-item[data-view='projects']")
    page.wait_for_selector("#view-projects:not(.hidden)", timeout=15000)
    page.wait_for_timeout(700)
    page.evaluate("""() => {
        const cards = Array.from(document.querySelectorAll('#projects-list .item, #projects-list .card, #projects-list article, .item'));
        const card = cards.find(c => /Checkout Service Audit/.test(c.textContent));
        const btn = card ? card.querySelector('button') : null;
        if (btn) btn.click();
    }""")
    page.wait_for_selector("#view-project:not(.hidden)", timeout=15000)
    page.wait_for_function("() => document.getElementById('ptab-overview') && !document.querySelector('#ptab-overview .state-loading')", timeout=20000)
    page.wait_for_timeout(1400)
    overview = page.evaluate("""() => {
        const box = document.getElementById('ptab-overview');
        const text = box ? box.innerText : '';
        return {
            text: text.slice(0, 1200),
            underscoreTokens: text.match(/\\b[a-z][a-z0-9]*_[a-z0-9_]+\\b/g) || [],
            hasWorkflowPlain: /Workflow run/.test(text),
            hasLegacyWorkflowToken: /workflow \\/ execution/.test(text),
            hasLegacyUnderscoreTitle: /software_debugging/i.test(text)
        };
    }""")
    META["checks"]["project_overview_plain"] = overview
    if overview["underscoreTokens"] or overview["hasLegacyWorkflowToken"] or overview["hasLegacyUnderscoreTitle"]:
        raise RuntimeError("project overview still shows a raw identifier or underscore token: %r" % overview)
    if not overview["hasWorkflowPlain"]:
        raise RuntimeError("project overview does not show the plain workflow label: %r" % overview)
    # Make the overview surface visible with real data
    page.evaluate("() => { const el = document.getElementById('project-content'); if (el) el.scrollIntoView(); }")
    record_shot(page, "project-overview-plain", width, theme,
                "Project overview with plain names: Workflow run and plain investigation titles, no underscore token in the rendered text; visible text sample %s" % overview["text"][:300],
                state={"underscoreTokens": overview["underscoreTokens"], "hasWorkflowPlain": overview["hasWorkflowPlain"]})
    page.evaluate("() => localStorage.removeItem('inqoris_document_tabs')")
    page.close()
    context.close()


def main():
    if os.path.isdir(ISOLATED):
        shutil.rmtree(ISOLATED)
    os.makedirs(ISOLATED)
    os.makedirs(WORKSPACE)
    os.makedirs(REPORT_DIR)
    shutil.copytree(SAMPLE_SRC, PROJECT_COPY)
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
    seeded = seed(base)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for width, height in ((1366, 768), (1920, 1080)):
            for theme in ("dark", "light"):
                capture_pass(browser, width, height, theme, seeded)
        for width, height in ((2560, 1440), (1024, 768)):
            for theme in ("dark", "light"):
                capture_main_only(browser, width, height, theme, seeded)
        capture_defect_proofs(browser, seeded)
        capture_project_overview_proof(browser, seeded)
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


def capture_main_only(browser, width, height, theme, seeded):
    """Capture the main screens (catalogue, workspace before run, succeeded, tabs) at extra viewports."""
    tag = "%dx%d_%s" % (width, height, theme)
    base = seeded["base"]
    context = make_context(browser, width, height, theme, seeded["token"])
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(base + "/")
    page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
    page.wait_for_timeout(900)
    page.click(".sidebar .nav-item[data-view='operations']")
    page.wait_for_selector("#view-operations:not(.hidden)", timeout=15000)
    page.wait_for_function("() => document.querySelectorAll('#ops-catalogue .op-card').length > 0", timeout=15000)
    page.wait_for_timeout(400)
    cat = page.evaluate("() => ({cards: document.querySelectorAll('#ops-catalogue .op-card').length, groups: document.querySelectorAll('#ops-catalogue .ops-group-title').length})")
    record_shot(page, "operations-catalogue", width, theme,
                "Operations catalogue grouped by purpose (main screen at %dx%d)" % (width, height), state=cat)

    page.locator("#ops-catalogue .op-card[data-operation='project.diagnostics']").click()
    page.wait_for_selector("#view-operation:not(.hidden)", timeout=15000)
    page.wait_for_function("() => document.querySelectorAll('#operation-project option').length > 1", timeout=15000)
    page.wait_for_timeout(350)
    before = page.evaluate("() => ({title: document.getElementById('operation-title').textContent.trim(), fields: document.querySelectorAll('#operation-fields .field-block').length})")
    record_shot(page, "operation-workspace-before-run", width, theme,
                "Operation workspace before a run (main screen at %dx%d)" % (width, height), state=before)

    # Succeeded execution workspace using the seeded finished code review run
    page.locator("#operation-back-btn").click()
    page.wait_for_selector("#view-operations:not(.hidden)", timeout=15000)
    page.wait_for_function("() => document.querySelectorAll('#ops-catalogue .op-card').length > 0", timeout=15000)
    page.locator("#ops-catalogue .op-card[data-operation='code.review.static']").click()
    page.wait_for_selector("#view-operation:not(.hidden)", timeout=15000)
    page.wait_for_function("() => document.querySelectorAll('#operation-project option').length > 1", timeout=15000)
    page.wait_for_timeout(300)
    pv = page.evaluate("() => { const o = Array.from(document.querySelectorAll('#operation-project option')).find(o => o.textContent === 'Checkout Service Audit'); return o ? o.value : ''; }")
    page.select_option("#operation-project", pv)
    page.fill("#op-field-root", PROJECT_COPY)
    page.click("#operation-run")
    page.wait_for_function("""() => {
        const b = document.querySelector('#operation-live .live-status-row .badge');
        return b && b.textContent.trim().toLowerCase() === 'succeeded';
    }""", timeout=60000)
    page.wait_for_timeout(400)
    succeeded = page.evaluate("""() => ({
        status: (document.querySelector('#operation-live .live-status-row .badge') || {}).textContent || '',
        elapsed: (document.querySelector('#operation-live .live-elapsed') || {}).textContent || '',
        hasOpenResult: !!document.getElementById('operation-open-result')
    })""")
    record_shot(page, "operation-succeeded", width, theme,
                "Operation workspace after a succeeded static code review (main screen at %dx%d)" % (width, height), state=succeeded)

    # Multitasking tabs via real navigation
    page.evaluate("() => localStorage.removeItem('inqoris_document_tabs')")
    page.reload()
    page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
    page.wait_for_timeout(700)
    page.click(".sidebar .nav-item[data-view='projects']")
    page.wait_for_selector("#view-projects:not(.hidden)", timeout=15000)
    page.wait_for_timeout(600)
    page.evaluate("""() => {
        const cards = Array.from(document.querySelectorAll('#projects-list .item, #projects-list .card, #projects-list article, .item'));
        const card = cards.find(c => /Checkout Service Audit/.test(c.textContent));
        const btn = card ? card.querySelector('button') : null;
        if (btn) btn.click();
    }""")
    page.wait_for_selector("#view-project:not(.hidden)", timeout=15000)
    page.wait_for_timeout(800)
    page.click(".sidebar .nav-item[data-view='operations']")
    page.wait_for_function("() => document.querySelectorAll('#ops-catalogue .op-card').length > 0", timeout=15000)
    page.locator("#ops-catalogue .op-card[data-operation='workflow.execution']").click()
    page.wait_for_selector("#view-operation:not(.hidden)", timeout=15000)
    page.wait_for_timeout(350)
    page.click(".sidebar .nav-item[data-view='results']")
    page.wait_for_function("() => document.querySelectorAll('#results-list .result-card').length > 0", timeout=20000)
    page.wait_for_timeout(300)
    page.locator("#results-list .result-card button").first.click()
    page.wait_for_selector("#view-result:not(.hidden)", timeout=15000)
    page.wait_for_timeout(650)
    tabs = page.evaluate("() => Array.from(document.querySelectorAll('#doc-tab-strip .doc-tab-label')).map(n => n.textContent.trim())")
    if len(tabs) < 4:
        raise RuntimeError("tabs missing at %s: %r" % (tag, tabs))
    record_shot(page, "multitasking-tabs", width, theme,
                "Multitasking document tabs with Home, project, operation and result open (main screen at %dx%d)" % (width, height), state={"labels": tabs})
    page.evaluate("() => localStorage.removeItem('inqoris_document_tabs')")
    if errors:
        raise RuntimeError("page errors %s: %r" % (tag, errors[:3]))
    page.close()
    context.close()


if __name__ == "__main__":
    main()
