"""Round 176 / INQORIS-CRISP-DESIGN-01 Cycle 5: capture settings, palette, shortcuts,
tab overflow, fixed sidebar, results distinction and restyled secondary views.

Starts the real local INQORIS server on an isolated database (scratchpad/design01_cycle5_data),
seeds a demo owner with an org, two projects, three identical workflow runs (to prove Results rows
are distinguishable by short run id and time with seconds), a diagnostics run, an investigation
with a report, an API key, and a template. Captures real pages in Chromium (Playwright) into
docs/evidence/design01/cycle5/ and writes CAPTURE_META.json with geometry and state checks.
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

EVIDENCE = os.path.join(ROOT, "docs", "evidence", "design01", "cycle5")
SCRATCH = os.path.join(ROOT, "scratchpad")
ISOLATED = os.path.join(SCRATCH, "design01_cycle5_data")
WORKSPACE = os.path.join(ISOLATED, "workspace")
PROJECT_COPY = os.path.join(WORKSPACE, "sample_project")
SAMPLE_SRC = os.path.join(ROOT, "examples", "sample_project")
USER = "demo"
PASSWORD = "Password123!"

os.environ.setdefault("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", "1")
os.environ["CHAOSMIND_ANALYSIS_ROOT"] = WORKSPACE

from playwright.sync_api import sync_playwright  # noqa: E402

from chaosmind.collab.server import create_server  # noqa: E402

META: dict = {"screenshots": [], "states": {}, "checks": {}}

SETTINGS_SECTIONS = [
    ("account", "settings-account"),
    ("security", "settings-security"),
    ("plan", "settings-plan"),
    ("appearance", "settings-appearance"),
    ("api-keys", "settings-apikeys"),
    ("members", "settings-members"),
    ("data", "settings-data"),
    ("concurrency", "settings-concurrency"),
]

SECONDARY_VIEWS = [
    "organizations",
    "knowledge",
    "ai",
    "diagnostics",
    "federation",
    "reviews",
    "network",
    "templates",
    "search",
    "notifications",
    "invitations",
    "relationships",
]

DENSE_1024_VIEWS = [
    "organizations",
    "knowledge",
    "diagnostics",
    "federation",
    "templates",
]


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


def record_shot(page, name: str, width: int, theme: str, note: str, state=None, wait_ms: int = 300):
    height = page.viewport_size["height"]
    path = os.path.join(EVIDENCE, f"{name}-{width}x{height}-{theme}.png")
    page.wait_for_timeout(wait_ms)
    page.screenshot(path=path, full_page=False)
    w, h = png_size(path)
    if (w, h) != (width, height):
        raise RuntimeError(f"wrong pixel size for {path}: {w}x{h}")
    overflow = page.evaluate(
        "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )
    entry = {
        "file": os.path.basename(path),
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
    print(f"captured {os.path.basename(path)} {w}x{h} overflow={overflow}")
    if width == 1024 and overflow > 0:
        raise RuntimeError(f"horizontal overflow at 1024 for {name}: {overflow}px")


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


def register(base: str, username: str, display: str = "Demo User") -> str:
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
    token = register(base, USER)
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

    def create_and_run(pid: str, operation: str, request: dict, key: str):
        st1, created = api(base, "POST", f"/api/projects/{pid}/executions", {
            "domain": "software_debugging",
            "request": request,
            "operation": operation,
            "idempotency_key": key,
        }, token=token)
        if "id" not in created:
            raise RuntimeError(f"create execution failed: {st1} {created}")
        api(base, "POST", f"/api/executions/{created['id']}/run", {}, token=token)
        return created["id"]

    # Three identical workflow runs spaced by 1.1s so timestamps differ in seconds too.
    exec_ids = []
    for idx in range(3):
        exec_ids.append(create_and_run(proj_a["id"], "workflow.execution", {}, f"c5-wf-{idx}"))
        if idx < 2:
            time.sleep(1.1)

    diag_id = create_and_run(proj_a["id"], "project.structure.summary", {"root": PROJECT_COPY}, "c5-struct-1")
    exec_ids.append(diag_id)

    # Autonomous investigation for report tab.
    st, auto = api(base, "POST", f"/api/projects/{proj_a['id']}/autonomous-investigations", {
        "title": "Checkout retry failures",
        "problem_statement": "Payment retries fail after checkout timeouts.",
        "domain": "software_debugging",
        "max_steps": 2,
        "budget": 5,
    }, token=token)
    auto_id = auto.get("id") if isinstance(auto, dict) else None

    # Create a real API key so the API keys table/list is non-empty.
    api(base, "POST", "/api/auth/api-keys", {"name": "CI audit script", "scope": "read"}, token=token)

    # Create a template so Templates view shows real data.
    api(base, "POST", "/api/templates", {
        "name": "Payment timeout triage",
        "description": "Repeatable checklist for checkout timeout investigations.",
        "domain": "software_debugging",
        "visibility": "private",
        "problem_definition": "Investigate checkout timeouts under retry load.",
    }, token=token)

    return {
        "base": base,
        "token": token,
        "org": org,
        "project_a": proj_a,
        "project_b": proj_b,
        "exec_ids": exec_ids,
        "auto_id": auto_id,
    }


def make_context(browser, width: int, height: int, theme: str, token: str):
    ctx = browser.new_context(viewport={"width": width, "height": height})
    ctx.add_init_script(
        f"localStorage.setItem('inqoris-theme', {json.dumps(theme)});"
        f"sessionStorage.setItem('chaosmind_platform_token', {json.dumps(token)});"
    )
    return ctx


def check_sidebar_geometry(page, tag: str) -> dict:
    geom = page.evaluate("""() => {
        const nav = document.querySelector('#sidebar nav');
        if (!nav) return { error: 'no #sidebar nav' };
        const svgs = Array.from(nav.querySelectorAll('svg')).map(s => {
            const r = s.getBoundingClientRect();
            const inControl = !!s.closest('button, a');
            return { w: Math.round(r.width), h: Math.round(r.height), inControl };
        });
        const items = Array.from(nav.querySelectorAll('.nav-item')).map(b => {
            const r = b.getBoundingClientRect();
            return { label: b.textContent.trim(), w: Math.round(r.width), h: Math.round(r.height) };
        });
        const directChildren = Array.from(nav.children).map(c => {
            const r = c.getBoundingClientRect();
            return { tag: c.tagName, cls: c.className, w: Math.round(r.width), h: Math.round(r.height) };
        });
        const reportsLabels = Array.from(nav.querySelectorAll('.nav-label'))
            .filter(n => n.textContent.trim() === 'Reports').length;
        const orphanSvgs = svgs.filter(s => !s.inControl).length;
        const maxSvgW = svgs.reduce((m, s) => Math.max(m, s.w), 0);
        const maxSvgH = svgs.reduce((m, s) => Math.max(m, s.h), 0);
        const maxItemH = items.reduce((m, b) => Math.max(m, b.h), 0);
        return {
            svgCount: svgs.length,
            orphanSvgs,
            maxSvgW,
            maxSvgH,
            navItemCount: items.length,
            maxItemH,
            reportsLabels,
            directChildren,
        };
    }""")
    META["checks"]["sidebar_" + tag] = geom
    if geom.get("orphanSvgs", 1) != 0:
        raise RuntimeError(f"orphan SVG in sidebar ({tag}): {geom}")
    if geom.get("reportsLabels") != 1:
        raise RuntimeError(f"expected 1 Reports nav label ({tag}): {geom}")
    if geom.get("maxSvgW", 999) > 64 or geom.get("maxSvgH", 999) > 48:
        raise RuntimeError(f"sidebar SVG oversized ({tag}): {geom}")
    if geom.get("maxItemH", 999) > 48:
        raise RuntimeError(f"sidebar nav-item too tall ({tag}): {geom}")
    return geom


def capture_sidebar_viewports(browser, seeded: dict):
    base = seeded["base"]
    for width, height in ((1366, 768), (1920, 1080), (1024, 768)):
        ctx = make_context(browser, width, height, "dark", seeded["token"])
        page = ctx.new_page()
        page.goto(base + "/")
        page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
        page.wait_for_timeout(700)
        geom = check_sidebar_geometry(page, f"{width}x{height}_dark")
        record_shot(
            page,
            "sidebar-fixed",
            width,
            "dark",
            f"Fixed sidebar at {width}x{height}: {geom['navItemCount']} nav items, 0 orphan SVGs, max SVG {geom['maxSvgW']}x{geom['maxSvgH']}px, max item height {geom['maxItemH']}px",
            state=geom,
        )
        page.close()
        ctx.close()


def capture_settings_all(browser, seeded: dict):
    base = seeded["base"]
    # All 8 sections at 1366x768 dark and light
    for theme in ("dark", "light"):
        ctx = make_context(browser, 1366, 768, theme, seeded["token"])
        page = ctx.new_page()
        page.goto(base + "/settings#account")
        page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
        page.wait_for_selector("#view-settings:not(.hidden)", timeout=15000)
        page.wait_for_timeout(900)

        # Verify defect 4: lone Home tab strip is hidden on Settings!
        strip_hidden = page.evaluate("""() => {
            const s = document.getElementById('doc-tab-strip');
            return !!s && s.classList.contains('hidden');
        }""")
        META["checks"][f"settings_lone_home_hidden_{theme}"] = strip_hidden
        if not strip_hidden:
            raise RuntimeError(f"lone Home tab strip visible on Settings ({theme})")

        for hash_key, section_id in SETTINGS_SECTIONS:
            page.click(f".settings-nav a[href='#{hash_key}']")
            page.wait_for_selector(f"#{section_id}:not(.hidden)", timeout=10000)
            page.wait_for_timeout(350)
            extra = {}
            if hash_key == "security":
                gap = page.evaluate("""() => {
                    const btn = document.getElementById('change_password');
                    const h3 = Array.from(document.querySelectorAll('#security h3')).find(el => el.textContent.trim() === 'Active sessions');
                    if (!btn || !h3) return null;
                    return {
                        gapPx: Math.round(h3.getBoundingClientRect().top - btn.getBoundingClientRect().bottom),
                        marginTop: getComputedStyle(h3).marginTop,
                    };
                }""")
                META["checks"][f"security_sessions_gap_{theme}"] = gap
                if not gap or gap["gapPx"] < 20:
                    raise RuntimeError(f"Active sessions heading lacks gap ({theme}): {gap}")
                extra["sessions_gap"] = gap
            record_shot(
                page,
                f"settings-{hash_key}",
                1366,
                theme,
                f"Settings section {hash_key} at 1366x768 {theme}",
                state=extra,
            )
        page.close()
        ctx.close()

    # Account & Security at 1920x1080 and 2560x1440 (dark and light)
    for width, height in ((1920, 1080), (2560, 1440)):
        for theme in ("dark", "light"):
            ctx = make_context(browser, width, height, theme, seeded["token"])
            page = ctx.new_page()
            page.goto(base + "/settings#account")
            page.wait_for_selector("#view-settings:not(.hidden)", timeout=15000)
            page.wait_for_timeout(800)
            record_shot(page, "settings-account", width, theme,
                        f"Account settings at {width}x{height} {theme}")
            page.click(".settings-nav a[href='#security']")
            page.wait_for_selector("#settings-security:not(.hidden)", timeout=10000)
            page.wait_for_timeout(350)
            record_shot(page, "settings-security", width, theme,
                        f"Security settings at {width}x{height} {theme}")
            page.close()
            ctx.close()


def capture_results_and_tabs_and_palette(browser, seeded: dict):
    base = seeded["base"]
    # Results list at 1366x768 dark & light proving short run ref & time with seconds
    for theme in ("dark", "light"):
        ctx = make_context(browser, 1366, 768, theme, seeded["token"])
        page = ctx.new_page()
        page.goto(base + "/")
        page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
        page.wait_for_timeout(600)
        page.click(".sidebar .nav-item[data-view='results']")
        page.wait_for_selector("#view-results:not(.hidden)", timeout=15000)
        page.wait_for_function("() => document.querySelectorAll('#results-list .result-card').length >= 3", timeout=20000)
        page.wait_for_timeout(350)
        rows = page.evaluate("""() => {
            const cards = Array.from(document.querySelectorAll('#results-list .result-card'));
            return cards.map(c => ({
                title: (c.querySelector('.result-title') || {}).textContent || '',
                ref: (c.querySelector('.result-run-ref') || {}).textContent || '',
                time: (c.querySelector('time') || {}).textContent || '',
                full: c.textContent.trim(),
            }));
        }""")
        refs = [r["ref"] for r in rows if r["ref"]]
        times = [r["time"] for r in rows if r["time"]]
        META["checks"][f"results_distinguishable_{theme}"] = {
            "row_count": len(rows),
            "refs": refs,
            "unique_refs": len(set(refs)),
            "times": times,
            "has_seconds": all(bool(re.search(r":\d{2}:\d{2}", t)) for t in times),
        }
        if len(set(refs)) < 3:
            raise RuntimeError(f"results rows not distinguishable by run ref ({theme}): {rows}")
        if not META["checks"][f"results_distinguishable_{theme}"]["has_seconds"]:
            raise RuntimeError(f"results row times missing seconds ({theme}): {times}")
        record_shot(page, "results-list", 1366, theme,
                    f"Results list with real short run references and timestamps including seconds ({len(set(refs))} unique refs)",
                    state={"refs": refs[:4]})
        page.close()
        ctx.close()

    # Tab overflow, command palette, filtered palette, and shortcuts sheet at 1366x768 dark
    ctx = make_context(browser, 1366, 768, "dark", seeded["token"])
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(base + "/")
    page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
    page.wait_for_timeout(700)

    # Open enough real document tabs to overflow at 1366x768
    op_names = [
        "workflow.execution",
        "workflow.code.review",
        "workflow.project.diagnostics",
        "code.review.static",
        "code.review.report",
        "project.structure.summary",
        "project.diagnostics",
        "project.diagnostics.report",
    ]
    for op in op_names:
        page.evaluate(f"() => window.InqorisOps && window.InqorisOps.openWorkspace({json.dumps(op)})")
        page.wait_for_selector("#view-operation:not(.hidden)", timeout=15000)
        page.wait_for_timeout(120)

    # Also confirm cancel note uses plain wording without mentioning backend
    cancel_note = page.evaluate("() => (document.getElementById('operation-cancel-note') || {}).textContent || ''")
    META["checks"]["cancel_note_plain"] = cancel_note
    if "backend" in cancel_note.lower():
        raise RuntimeError(f"cancel note mentions backend: {cancel_note}")

    page.wait_for_timeout(300)
    tab_geom = page.evaluate("""() => {
        const scroll = document.getElementById('doc-tab-scroll');
        const active = scroll ? scroll.querySelector('.doc-tab.active') : null;
        const fade = document.getElementById('doc-tab-fade');
        const more = document.getElementById('doc-tab-more');
        const sRect = scroll ? scroll.getBoundingClientRect() : null;
        const aRect = active ? active.getBoundingClientRect() : null;
        return {
            tabCount: scroll ? scroll.querySelectorAll('.doc-tab').length : 0,
            scrollWidth: scroll ? scroll.scrollWidth : 0,
            clientWidth: scroll ? scroll.clientWidth : 0,
            overflows: scroll ? scroll.scrollWidth > scroll.clientWidth : false,
            activeLabel: active ? active.textContent.trim() : '',
            activeLeft: aRect ? Math.round(aRect.left) : 0,
            activeRight: aRect ? Math.round(aRect.right) : 0,
            stripLeft: sRect ? Math.round(sRect.left) : 0,
            stripRight: sRect ? Math.round(sRect.right) : 0,
            activeFullyInside: !!(aRect && sRect && aRect.left >= sRect.left - 2 && aRect.right <= sRect.right + 2),
            moreVisible: !!(more && !more.classList.contains('hidden')),
            fadeHidden: fade ? fade.classList.contains('hidden') : null,
        };
    }""")
    META["checks"]["tab_overflow"] = tab_geom
    if not tab_geom["overflows"] or not tab_geom["moreVisible"]:
        raise RuntimeError(f"tab strip did not overflow or More button missing: {tab_geom}")
    if not tab_geom["activeFullyInside"]:
        raise RuntimeError(f"active tab is clipped outside strip: {tab_geom}")
    record_shot(
        page,
        "tab-overflow",
        1366,
        "dark",
        f"Tab strip overflowing with {tab_geom['tabCount']} tabs, active tab '{tab_geom['activeLabel']}' fully inside strip ({tab_geom['activeRight']} <= {tab_geom['stripRight']}), More menu visible",
        state=tab_geom,
    )

    # Also capture right-edge fade by jumping to the first tab (Home) while keeping tabs open
    page.evaluate("() => window.InqorisApp.activateDocTab('home')")
    page.wait_for_timeout(300)
    fade_check = page.evaluate("""() => {
        const fade = document.getElementById('doc-tab-fade');
        return { fadeVisible: !!(fade && !fade.classList.contains('hidden')) };
    }""")
    META["checks"]["tab_fade_on_left_scroll"] = fade_check

    # Command palette open with results (Ctrl+K)
    page.keyboard.press("Control+k")
    page.wait_for_selector("#command-palette:not(.hidden)", timeout=10000)
    page.wait_for_timeout(800)
    pal_open = page.evaluate("""() => {
        const items = document.querySelectorAll('#palette-results .palette-item');
        const groups = Array.from(document.querySelectorAll('#palette-results .palette-group-title')).map(g => g.textContent.trim());
        const active = document.getElementById('palette-input') === document.activeElement;
        return { count: items.length, groups, inputFocused: active };
    }""")
    META["checks"]["palette_open"] = pal_open
    if pal_open["count"] < 5 or not pal_open["inputFocused"]:
        raise RuntimeError(f"palette open check failed: {pal_open}")
    record_shot(page, "command-palette-open", 1366, "dark",
                f"Command palette opened via Ctrl+K: {pal_open['count']} grouped results across {', '.join(pal_open['groups'])}",
                state=pal_open)

    # Filter palette by typing + ArrowDown moves active selection
    page.keyboard.type("diag")
    page.wait_for_timeout(200)
    page.keyboard.press("ArrowDown")
    page.wait_for_timeout(150)
    pal_filtered = page.evaluate("""() => {
        const items = Array.from(document.querySelectorAll('#palette-results .palette-item')).map(b => ({
            text: b.textContent.trim(),
            active: b.classList.contains('active'),
        }));
        return { count: items.length, items: items.slice(0, 5) };
    }""")
    META["checks"]["palette_filtered"] = pal_filtered
    if not pal_filtered["count"]:
        raise RuntimeError(f"palette filter returned nothing: {pal_filtered}")
    record_shot(page, "command-palette-filtered", 1366, "dark",
                f"Command palette filtered by 'diag' with ArrowDown selection: {pal_filtered['count']} matches",
                state=pal_filtered)

    # Esc closes palette
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)
    pal_closed = page.evaluate("() => document.getElementById('command-palette').classList.contains('hidden')")
    META["checks"]["palette_escape_closes"] = pal_closed
    if not pal_closed:
        raise RuntimeError("Escape did not close command palette")

    # Open Shortcuts sheet from profile menu
    page.click("#profile-menu-btn")
    page.wait_for_selector("#profile-menu:not(.hidden)", timeout=5000)
    page.click("#profile-shortcuts-btn")
    page.wait_for_selector("#shortcuts-dialog:not(.hidden)", timeout=5000)
    page.wait_for_timeout(250)
    shortcuts = page.evaluate("""() => Array.from(document.querySelectorAll('#shortcut-list li')).map(li => li.textContent.trim())""")
    META["checks"]["shortcuts_sheet"] = shortcuts
    record_shot(page, "shortcuts-sheet", 1366, "dark",
                f"Keyboard shortcuts sheet opened from profile menu ({len(shortcuts)} wired shortcuts)",
                state={"shortcuts": shortcuts})

    if errors:
        raise RuntimeError(f"page errors during palette/tabs pass: {errors[:5]}")
    page.close()
    ctx.close()


def capture_secondary_views(browser, seeded: dict):
    base = seeded["base"]
    for theme in ("dark", "light"):
        ctx = make_context(browser, 1366, 768, theme, seeded["token"])
        page = ctx.new_page()
        page.goto(base + "/")
        page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
        page.wait_for_timeout(700)
        for view in SECONDARY_VIEWS:
            page.evaluate(f"() => window.InqorisApp.openNavIntent({json.dumps(view)})")
            page.wait_for_selector(f"#view-{view}:not(.hidden)", timeout=10000)
            page.wait_for_timeout(450)
            text = page.evaluate(f"() => (document.getElementById('view-{view}') || {{}}).innerText || ''")
            underscores = re.findall(r"\b[a-z][a-z0-9]*_[a-z0-9_]+\b", text)
            if theme == "dark":
                META["checks"][f"view_{view}_underscores"] = underscores
            if underscores:
                raise RuntimeError(f"underscore token in view-{view} ({theme}): {underscores}")
            record_shot(page, f"view-{view}", 1366, theme,
                        f"Restyled {view} view at 1366x768 {theme}")
        page.close()
        ctx.close()

    # Dense views at 1024x768 dark (must have 0 horizontal overflow)
    ctx = make_context(browser, 1024, 768, "dark", seeded["token"])
    page = ctx.new_page()
    page.goto(base + "/")
    page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
    page.wait_for_timeout(700)
    for view in DENSE_1024_VIEWS:
        page.evaluate(f"() => window.InqorisApp.openNavIntent({json.dumps(view)})")
        page.wait_for_selector(f"#view-{view}:not(.hidden)", timeout=10000)
        page.wait_for_timeout(400)
        record_shot(page, f"view-{view}", 1024, "dark",
                    f"Dense {view} view at 1024x768 dark (zero overflow check)")
    page.close()
    ctx.close()


def main():
    if os.path.isdir(ISOLATED):
        shutil.rmtree(ISOLATED)
    os.makedirs(ISOLATED)
    os.makedirs(WORKSPACE)
    shutil.copytree(SAMPLE_SRC, PROJECT_COPY)
    os.makedirs(EVIDENCE, exist_ok=True)
    for name in os.listdir(EVIDENCE):
        if name.endswith(".png"):
            os.remove(os.path.join(EVIDENCE, name))

    httpd, _ = create_server(
        db_path=os.path.join(ISOLATED, "platform.db"),
        storage_dir=os.path.join(ISOLATED, "uploads"),
        host="127.0.0.1",
        port=0,
    )
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    print("server", base)
    try:
        seeded = seed(base)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            capture_sidebar_viewports(browser, seeded)
            capture_settings_all(browser, seeded)
            capture_results_and_tabs_and_palette(browser, seeded)
            capture_secondary_views(browser, seeded)
            browser.close()
    finally:
        httpd.shutdown()
        time.sleep(0.3)

    hashes = [s["sha256"] for s in META["screenshots"]]
    META["checks"]["unique_screenshots"] = len(set(hashes)) == len(hashes)
    META["checks"]["screenshot_count"] = len(hashes)
    if not META["checks"]["unique_screenshots"]:
        raise RuntimeError("duplicate screenshots detected")

    meta_path = os.path.join(EVIDENCE, "CAPTURE_META.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(META, f, indent=2)
    print(f"screenshots: {len(META['screenshots'])}")


if __name__ == "__main__":
    main()
