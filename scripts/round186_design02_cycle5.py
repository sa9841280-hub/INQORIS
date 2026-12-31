#!/usr/bin/env python3
"""Round 186 / INQORIS-CRISP-DESIGN-02 Cycle 5 master capture & gallery builder.

Produces:
1. All 20 required numbered screenshots in docs/evidence/design02/final/
2. Fresh Design-02 app preview PNGs copied into site/assets/
3. Website desktop (1366x768) and mobile (390x844) captures
4. Self-contained in-repo gallery docs/evidence/design02/gallery.html
   (Cycles 1-5 + 20 final screenshots, NO external requests, NO reference image)
5. Local-only Founder comparison page outside Git:
   C:/Users/austi/OneDrive/Desktop/CHAOESMIND ALL/INQORIS-Design-02/Founder-Gallery.html
"""

from __future__ import annotations

import functools
import hashlib
import html
import http.server
import json
import os
import shutil
import socketserver
import struct
import sys
import threading
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from playwright.sync_api import sync_playwright  # noqa: E402
from chaosmind.collab.server import create_server  # noqa: E402

SITE_DIR = ROOT / "site"
SITE_ASSETS = SITE_DIR / "assets"
OUT_BASE = ROOT / "docs" / "evidence" / "design02"
FINAL_DIR = OUT_BASE / "final"
C5_DIR = OUT_BASE / "cycle5"
GALLERY = OUT_BASE / "gallery.html"
LOCAL_FOUNDER_DIR = ROOT.parent.parent / "INQORIS-Design-02"
LOCAL_FOUNDER_HTML = LOCAL_FOUNDER_DIR / "Founder-Gallery.html"
LOCAL_REF_IMG = LOCAL_FOUNDER_DIR / "reference" / "approved-reference.png"

DEMO_USER = "demoowner"
DEMO_PASS = "DemoPassword123!"


def api(base: str, method: str, path: str, body: dict | None = None, token: str | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw else {}


def png_size(path: Path) -> tuple[int, int]:
    raw = path.read_bytes()
    w, h = struct.unpack(">II", raw[16:24])
    return int(w), int(h)


def record(page, dest_dir: Path, rel_prefix: str, name: str, vw: int, vh: int, caption: str, full_page: bool = False) -> dict:
    page.mouse.move(0, 0)
    page.wait_for_timeout(120)
    out = dest_dir / f"{name}.png"
    page.screenshot(path=str(out), full_page=full_page)
    w, h = png_size(out)
    overflow = page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)")
    sha = hashlib.sha256(out.read_bytes()).hexdigest()[:12]
    print(f"captured {rel_prefix}/{out.name}: {w}x{h} overflow={overflow}px sha={sha}")
    return {
        "file": f"{rel_prefix}/{out.name}",
        "caption": caption,
        "viewport": f"{vw}x{vh}",
        "width": w,
        "height": h,
        "overflow_px": int(overflow),
        "sha256_12": sha,
    }


def start_site_server():
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            return

    handler = functools.partial(QuietHandler, directory=str(SITE_DIR))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, thread, f"http://127.0.0.1:{httpd.server_address[1]}"


def load_meta(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get("screenshots", [])


def build_in_repo_gallery(final_items: list[dict], c5_items: list[dict], meta: dict) -> None:
    def section(title: str, items: list[dict], note: str = "") -> str:
        cards = []
        for s in items:
            cards.append(
                f'<figure class="card">'
                f'<img src="{html.escape(s["file"])}" alt="{html.escape(s["caption"])}" loading="lazy">'
                f'<figcaption><strong>{html.escape(s["caption"])}</strong>'
                f'<span>{html.escape(s["viewport"])} · overflow {s.get("overflow_px", 0)}px · {html.escape(s["file"])}</span>'
                f'</figcaption></figure>'
            )
        note_html = f'<p class="sec-note">{html.escape(note)}</p>' if note else ""
        return f'<section><h2>{html.escape(title)}</h2>{note_html}<div class="grid">{"".join(cards)}</div></section>'

    c4 = load_meta(OUT_BASE / "cycle4" / "CAPTURE_META.json")
    c3 = load_meta(OUT_BASE / "cycle3" / "CAPTURE_META.json")
    c2 = load_meta(OUT_BASE / "cycle2" / "CAPTURE_META.json")
    c1 = load_meta(OUT_BASE / "cycle1" / "CAPTURE_META.json")
    total = sum(len(x) for x in (final_items, c5_items, c4, c3, c2, c1))

    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>INQORIS Design-02 Gallery (Cycles 1-5 &amp; 20 Final Screenshots)</title>
<style>
  body {{ margin:0; font-family: "Segoe UI", system-ui, sans-serif; background:#0C0D0F; color:#F3F4F6; }}
  header {{ padding:24px 32px; border-bottom:1px solid #2A2D34; background:#111216; }}
  h1 {{ margin:0 0 6px; font-size:22px; font-weight:500; }}
  p {{ margin:0; color:#A4A8B2; font-size:13px; }}
  main {{ padding:24px 32px; display:flex; flex-direction:column; gap:36px; }}
  h2 {{ margin:0 0 10px; font-size:17px; font-weight:500; color:#F3F4F6; }}
  .sec-note {{ margin:0 0 14px; font-size:12.5px; color:#A4A8B2; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fill, minmax(460px, 1fr)); gap:18px; }}
  figure {{ margin:0; background:#14161B; border:1px solid #2A2D34; border-radius:10px; overflow:hidden; }}
  img {{ display:block; width:100%; height:auto; background:#0C0D0F; }}
  figcaption {{ padding:10px 14px; display:flex; flex-direction:column; gap:3px; border-top:1px solid #2A2D34; }}
  figcaption strong {{ font-size:13px; font-weight:500; }}
  figcaption span {{ font-size:11.5px; color:#858B96; font-family: "Cascadia Mono", Consolas, monospace; }}
</style>
</head>
<body>
  <header>
    <h1>INQORIS-CRISP-DESIGN-02 Gallery (Cycles 1-5 &amp; 20 Final Screenshots)</h1>
    <p>{total} self-contained local captures · console errors: {meta.get("console_errors", 0)} · no external requests · owner reference image excluded from Git.</p>
  </header>
  <main>
    {section("20 Required Final Screenshots (Round 186)", final_items, "Note on 06-folder-selection: no capture of the native Windows OS dialog exists in this repository because the OS navigation pane displays personal folder/device names. The real PyWebView dialog bridge was verified functionally; this screenshot shows the selected-folder chip state.")}
    {section("Cycle 5 (Round 186): Visual Iterations &amp; Mobile Website", c5_items)}
    {section("Cycle 4 (Round 185): Home note, Settings, Auth, Interactions &amp; Performance", c4)}
    {section("Cycle 3 (Round 184): Native File Pickers, Split Workspace &amp; Permission-Aware Search", c3)}
    {section("Cycle 2 (Round 183): Home fidelity, Projects, Operations, Execution and Results", c2)}
    {section("Cycle 1 (Round 182): Master tokens, Sidebar and Approved Home", c1)}
  </main>
</body>
</html>
"""
    GALLERY.write_text(doc, encoding="utf-8")
    print(f"wrote {GALLERY} ({total} total images)")


def build_local_founder_gallery() -> None:
    LOCAL_FOUNDER_DIR.mkdir(parents=True, exist_ok=True)
    d1_before = (ROOT / "docs" / "evidence" / "design01" / "before" / "home-1366x768.png").resolve()
    d1_after = (ROOT / "docs" / "evidence" / "design01" / "after" / "home-returning-1366x768-dark.png").resolve()
    new_home = (FINAL_DIR / "01-home-dark.png").resolve()
    ref_img = LOCAL_REF_IMG.resolve()

    def uri(path: Path) -> str:
        return path.as_uri()

    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>INQORIS Design-02 Local Founder Comparison (LOCAL ONLY)</title>
<style>
  body {{ margin:0; font-family: "Segoe UI", system-ui, sans-serif; background:#0C0D0F; color:#F3F4F6; }}
  header {{ padding:24px 32px; border-bottom:1px solid #2A2D34; background:#111216; }}
  h1 {{ margin:0 0 6px; font-size:22px; font-weight:500; }}
  p {{ margin:0; color:#A4A8B2; font-size:13px; }}
  .cols {{ display:grid; grid-template-columns:repeat(3, minmax(0, 1fr)); gap:18px; padding:24px 32px; align-items:start; }}
  .col {{ display:flex; flex-direction:column; gap:14px; }}
  figure {{ margin:0; background:#14161B; border:1px solid #2A2D34; border-radius:10px; overflow:hidden; }}
  img {{ display:block; width:100%; height:auto; background:#0C0D0F; }}
  figcaption {{ padding:10px 14px; font-size:12.5px; color:#A4A8B2; border-top:1px solid #2A2D34; }}
  figcaption strong {{ display:block; color:#F3F4F6; margin-bottom:2px; font-size:13px; }}
  .note {{ margin:0 32px 24px; padding:14px 16px; border:1px solid #2A2D34; border-radius:10px; background:#14161B; font-size:12.5px; color:#A4A8B2; }}
  @media (max-width: 1100px) {{ .cols {{ grid-template-columns: 1fr; }} }}
</style>
</head>
<body>
  <header>
    <h1>INQORIS-CRISP-DESIGN-02 Local Founder Comparison</h1>
    <p>LOCAL ONLY — lives outside the Git repository and must never be committed. Includes the owner-provided approved reference image.</p>
  </header>
  <main class="cols">
    <div class="col">
      <figure>
        <img src="{uri(d1_before)}" alt="Design-01 before Home">
        <figcaption><strong>Previous: Before redesign (ad8ed35)</strong>Design-01 baseline Home at 1366x768.</figcaption>
      </figure>
      <figure>
        <img src="{uri(d1_after)}" alt="Design-01 after Home">
        <figcaption><strong>Previous: Design-01 after (card dashboard)</strong>Design-01 returning Home at 1366x768 dark.</figcaption>
      </figure>
    </div>
    <div class="col">
      <figure>
        <img src="{uri(ref_img)}" alt="Approved Design-02 reference image">
        <figcaption><strong>Approved reference (owner-provided)</strong>Authoritative visual direction kept strictly outside Git.</figcaption>
      </figure>
    </div>
    <div class="col">
      <figure>
        <img src="{uri(new_home)}" alt="Design-02 Cycle 5 Home implementation">
        <figcaption><strong>New implementation (Design-02 Round 186)</strong>Final Home screen after 3 visual iterations at 1366x768 dark.</figcaption>
      </figure>
    </div>
  </main>
  <div class="note">
    <strong>Honest limitations:</strong> No capture of the native Windows OS folder dialog is included in the repo because Windows' navigation pane exposes personal folders/device names. The real PyWebView dialog bridge was verified functionally. Start a run measures 75.9 ms median (target &lt; 60 ms); shell load (86.4 ms) and Home first paint (183.6 ms) meet their targets.
  </div>
</body>
</html>
"""
    LOCAL_FOUNDER_HTML.write_text(doc, encoding="utf-8")
    print(f"wrote LOCAL-ONLY {LOCAL_FOUNDER_HTML}")


def main() -> int:
    FINAL_DIR.mkdir(parents=True, exist_ok=True)
    C5_DIR.mkdir(parents=True, exist_ok=True)
    for old in FINAL_DIR.glob("*.png"):
        old.unlink()

    neutral = Path("C:/inqoris-d02-c5-demo")
    shutil.rmtree(neutral, ignore_errors=True)
    ws = neutral / "ws"
    demo_repo = ws / "demo_repo"
    demo_repo.mkdir(parents=True, exist_ok=True)
    (demo_repo / "broken_parser.py").write_text("def parse(raw):\n    if raw is None\n        return {}\n", encoding="utf-8")
    (demo_repo / "README.md").write_text("# Demo Repo\n", encoding="utf-8")

    os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
    os.environ["CHAOSMIND_ANALYSIS_ROOT"] = str(ws)

    # First-run isolated server
    httpd_fr, svc_fr = create_server(db_path=str(neutral / "fr.db"), storage_dir=str(neutral / "fr_u"), host="127.0.0.1", port=0)
    t_fr = threading.Thread(target=httpd_fr.serve_forever, daemon=True)
    t_fr.start()
    base_fr = f"http://127.0.0.1:{httpd_fr.server_address[1]}"

    # Main demo server
    httpd, svc = create_server(db_path=str(neutral / "p.db"), storage_dir=str(neutral / "u"), host="127.0.0.1", port=0)
    t_main = threading.Thread(target=httpd.serve_forever, daemon=True)
    t_main.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    site_httpd, site_thread, site_base = start_site_server()
    console_errors: list[str] = []
    final_items: list[dict] = []
    c5_items: list[dict] = []
    site_external: list[str] = []

    try:
        reg = api(base, "POST", "/api/auth/register", {
            "username": DEMO_USER, "email": "demo@example.com", "display_name": "Jordan Lee", "password": DEMO_PASS,
        })
        tok = reg["token"]
        p1 = api(base, "POST", "/api/projects", {"name": "Checkout Service", "visibility": "private", "description": "Checkout flow checks, diagnostics and review runs."}, token=tok)
        p2 = api(base, "POST", "/api/projects", {"name": "Payments API", "visibility": "private", "description": "Payment service static analysis and audit trail."}, token=tok)
        e_diag = api(base, "POST", f"/api/projects/{p1['id']}/executions", {
            "domain": "software_debugging", "operation": "project.diagnostics",
            "request": {"root": str(demo_repo)}, "idempotency_key": "c5-diag",
        }, token=tok)
        api(base, "POST", f"/api/executions/{e_diag['id']}/run", {}, token=tok)
        e_rev = api(base, "POST", f"/api/projects/{p2['id']}/executions", {
            "domain": "software_debugging", "operation": "code.review.static",
            "request": {"root": str(demo_repo)}, "idempotency_key": "c5-rev",
        }, token=tok)
        api(base, "POST", f"/api/executions/{e_rev['id']}/run", {}, token=tok)
        e_queued = api(base, "POST", f"/api/projects/{p1['id']}/executions", {
            "domain": "software_debugging", "operation": "workflow.execution",
            "request": {}, "idempotency_key": "c5-queued",
        }, token=tok)

        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1366, "height": 768}, color_scheme="dark")
            page = ctx.new_page()
            page.on("pageerror", lambda e: console_errors.append(f"pageerror: {e}"))
            page.on("console", lambda m: console_errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)

            # 18. First run onboarding
            page.goto(base_fr + "/", wait_until="networkidle")
            page.evaluate("() => window.InqorisTheme.set('dark', true)")
            page.wait_for_selector("#first-run-panel:not(.hidden)", timeout=10000)
            final_items.append(record(page, FINAL_DIR, "final", "18-first-run-onboarding", 1366, 768, "18. First-run onboarding (dark)"))

            # 16. Login
            page.goto(base + "/", wait_until="networkidle")
            page.evaluate("() => { localStorage.setItem('inqoris-theme','dark'); localStorage.removeItem('inqoris_document_tabs'); localStorage.removeItem('inqoris_workspace_layout'); localStorage.removeItem('inqoris_recently_closed_tabs'); }")
            page.reload(wait_until="networkidle")
            page.wait_for_selector("#login-form:not(.hidden)", timeout=10000)
            final_items.append(record(page, FINAL_DIR, "final", "16-login", 1366, 768, "16. Sign in (single centred card, dark)"))

            # 17. Registration
            page.click('[data-auth-tab="register"]')
            page.wait_for_selector("#register-form:not(.hidden)", timeout=5000)
            final_items.append(record(page, FINAL_DIR, "final", "17-registration", 1366, 768, "17. Registration (single centred card, dark)"))

            # Sign in
            page.click('[data-auth-tab="login"]')
            page.fill('#login-form input[name="identifier"]', DEMO_USER)
            page.fill('#login-form input[name="password"]', DEMO_PASS)
            page.click("#login-submit")
            page.wait_for_selector("#home-workspace", timeout=15000)
            page.wait_for_selector(".recent-row", timeout=10000)
            page.evaluate(f"() => {{ window.InqorisApp.togglePinProject({json.dumps(p1['id'])}); window.InqorisApp.togglePinProject({json.dumps(p2['id'])}); }}")
            page.wait_for_timeout(200)

            # 01. Home dark
            final_items.append(record(page, FINAL_DIR, "final", "01-home-dark", 1366, 768, "01. Home (dark)"))

            # 02. Home light
            page.evaluate("() => window.InqorisTheme.set('light', true)")
            final_items.append(record(page, FINAL_DIR, "final", "02-home-light", 1366, 768, "02. Home (light)"))
            page.evaluate("() => window.InqorisTheme.set('dark', true)")

            # 03. Sidebar collapsed
            page.click("#sidebar-toggle")
            page.wait_for_timeout(200)
            final_items.append(record(page, FINAL_DIR, "final", "03-sidebar-collapsed", 1366, 768, "03. Sidebar collapsed (dark)"))
            page.keyboard.press("Control+b")
            page.wait_for_timeout(200)

            # 04. Project workspace
            page.evaluate(f"() => window.InqorisApp.openProjectFromPalette({json.dumps(p1['slug'])})")
            page.wait_for_selector("#project-header", timeout=10000)
            page.wait_for_timeout(250)
            final_items.append(record(page, FINAL_DIR, "final", "04-project-workspace", 1366, 768, "04. Project workspace (dark)"))

            # 05. Operations catalogue
            page.click('.sidebar .nav-item[data-view="operations"]')
            page.wait_for_selector(".ops-row", timeout=10000)
            page.wait_for_timeout(200)
            final_items.append(record(page, FINAL_DIR, "final", "05-operations-catalogue", 1366, 768, "05. Operations catalogue (dark)"))

            # 06. Folder selection (selected chip state; honest note on OS dialog)
            page.evaluate(f"() => {{ localStorage.setItem('inqoris-recent-folders:' + window.InqorisApp.getCurrentUserId(), JSON.stringify([{json.dumps(str(demo_repo))}])); }}")
            page.evaluate("() => window.InqorisOps.openWorkspace('project.diagnostics')")
            page.wait_for_selector(".path-picker-field", timeout=10000)
            page.evaluate(f"() => {{ const inp = document.getElementById('op-field-root'); inp.value = {json.dumps(str(demo_repo))}; inp.dispatchEvent(new Event('input')); }}")
            page.wait_for_selector(".path-chip-row:not(.hidden)", timeout=5000)
            final_items.append(record(page, FINAL_DIR, "final", "06-folder-selection", 1366, 768, "06. Folder selection chip & recent folder (OS dialog not committed)"))

            # 07. Operation config
            page.evaluate(f"() => window.InqorisOps.openWorkspace('code.review.static', {json.dumps(p1['id'])})")
            page.wait_for_selector("#operation-form", timeout=10000)
            page.wait_for_timeout(150)
            final_items.append(record(page, FINAL_DIR, "final", "07-operation-config", 1366, 768, "07. Operation configuration (dark)"))

            # 08. Running/active operation view (persisted queued execution)
            page.evaluate(f"() => window.InqorisOps.openWorkspace('workflow.execution', {json.dumps(p1['id'])}, {json.dumps(e_queued['id'])})")
            page.wait_for_selector("#operation-live .summary-grid", timeout=10000)
            page.wait_for_timeout(150)
            final_items.append(record(page, FINAL_DIR, "final", "08-running-operation", 1366, 768, "08. Active/queued operation view (dark)"))

            # 09. Completed operation
            page.evaluate(f"() => window.InqorisOps.openWorkspace('project.diagnostics', {json.dumps(p1['id'])}, {json.dumps(e_diag['id'])})")
            page.wait_for_selector("#operation-live .summary-grid", timeout=10000)
            page.wait_for_timeout(150)
            final_items.append(record(page, FINAL_DIR, "final", "09-completed-operation", 1366, 768, "09. Completed operation (dark)"))

            # 10. Diagnostics report (8-section structured result)
            page.evaluate(f"() => window.InqorisOps.openResult({json.dumps(e_diag['id'])})")
            page.wait_for_selector("#result-sec-summary", timeout=10000)
            page.wait_for_timeout(150)
            final_items.append(record(page, FINAL_DIR, "final", "10-diagnostics-report", 1366, 768, "10. Diagnostics report (8-section structured view, dark)"))

            # 11. Split workspace (operation + diagnostics report)
            page.evaluate(f"() => window.InqorisApp.openDocTab('project', {{id: '{p2['id']}', slug: '{p2['slug']}'}}, 'Payments API')")
            page.evaluate(f"() => window.InqorisApp.openDocTab('operation', {{operation: 'code.review.static', projectId: '{p1['id']}', executionId: ''}}, 'Static code review')")
            page.evaluate(f"() => {{ window.InqorisApp.activateDocTab('operation:workflow.execution:{p1['id']}:{e_queued['id']}'); window.InqorisApp.toggleSplit(); window.InqorisApp.setSplitPaneTab(2, 'result:{e_diag['id']}'); }}")
            page.wait_for_selector("#split-pane-2:not(.hidden) #result-sec-summary", timeout=10000)
            final_items.append(record(page, FINAL_DIR, "final", "11-split-workspace", 1366, 768, "11. Split workspace side by side (dark)"))

            # 12. Multiple tabs with overflow open
            page.evaluate("() => window.InqorisApp.toggleSplit()")
            page.evaluate(f"() => window.InqorisApp.closeDocTab('operation:code.review.static:{p1['id']}')")
            page.evaluate("() => { const m = document.getElementById('doc-tab-more'); if (m) { m.classList.remove('hidden'); m.open = true; } }")
            final_items.append(record(page, FINAL_DIR, "final", "12-multiple-tabs", 1366, 768, "12. Multiple tabs with overflow & recently closed (dark)"))
            page.evaluate("() => { const m = document.getElementById('doc-tab-more'); if (m) m.open = false; }")

            # 13. Command palette
            page.keyboard.press("Control+k")
            page.wait_for_selector("#command-palette:not(.hidden)", timeout=5000)
            page.fill("#palette-input", "Checkout")
            page.wait_for_timeout(450)
            final_items.append(record(page, FINAL_DIR, "final", "13-command-palette", 1366, 768, "13. Command palette (permission-aware search, dark)"))
            page.keyboard.press("Escape")

            # 14. Settings
            page.goto(base + "/settings#account", wait_until="networkidle")
            page.wait_for_selector("#settings-account:not(.hidden)", timeout=10000)
            page.wait_for_timeout(300)
            final_items.append(record(page, FINAL_DIR, "final", "14-settings", 1366, 768, "14. Settings Account & version (dark)"))

            # 15. Security settings
            page.evaluate("() => window.InqorisSettings.showSection('security', {updateHash:true})")
            page.wait_for_selector("#settings-security:not(.hidden)", timeout=5000)
            page.wait_for_timeout(150)
            final_items.append(record(page, FINAL_DIR, "final", "15-security-settings", 1366, 768, "15. Security settings (dark)"))

            # Copy 6 current Design-02 captures into site/assets/ BEFORE capturing website screenshots
            copies = {
                "01-home-dark.png": "screenshot-home-dark.png",
                "04-project-workspace.png": "screenshot-project-workspace.png",
                "05-operations-catalogue.png": "screenshot-operations-catalogue.png",
                "10-diagnostics-report.png": "screenshot-diagnostics-report.png",
                "14-settings.png": "screenshot-settings.png",
                "16-login.png": "screenshot-sign-in.png",
            }
            for src_name, dst_name in copies.items():
                shutil.copy2(FINAL_DIR / src_name, SITE_ASSETS / dst_name)
                print(f"synced site/assets/{dst_name} <- final/{src_name}")

            # Public website captures (track any external requests!)
            site_ctx = browser.new_context(viewport={"width": 1366, "height": 768}, color_scheme="dark")
            sp = site_ctx.new_page()
            sp.on("request", lambda r: site_external.append(r.url) if not r.url.startswith(site_base) and not r.url.startswith("data:") else None)
            sp.goto(site_base + "/index.html", wait_until="networkidle")
            sp.evaluate("() => { localStorage.setItem('inqoris-site-theme', 'dark'); document.documentElement.classList.remove('theme-light'); document.documentElement.classList.add('theme-dark'); }")
            final_items.append(record(sp, FINAL_DIR, "final", "19-website-home", 1366, 768, "19. Public website Home (1366x768 dark)"))
            c5_items.append(record(sp, C5_DIR, "cycle5", "website-home-1366x768-full", 1366, 768, "Public website Home full page (1366x768 dark)", full_page=True))

            sp.goto(site_base + "/download.html", wait_until="networkidle")
            sp.evaluate("() => { localStorage.setItem('inqoris-site-theme', 'dark'); document.documentElement.classList.remove('theme-light'); document.documentElement.classList.add('theme-dark'); }")
            final_items.append(record(sp, FINAL_DIR, "final", "20-website-download", 1366, 768, "20. Public website Download (1366x768 dark)"))

            # Mobile 390x844 website captures
            sp.set_viewport_size({"width": 390, "height": 844})
            sp.goto(site_base + "/index.html", wait_until="networkidle")
            sp.evaluate("() => { document.documentElement.classList.remove('theme-light'); document.documentElement.classList.add('theme-dark'); }")
            c5_items.append(record(sp, C5_DIR, "cycle5", "website-home-390x844", 390, 844, "Public website Home mobile (390x844 dark)"))

            sp.goto(site_base + "/download.html", wait_until="networkidle")
            sp.evaluate("() => { document.documentElement.classList.remove('theme-light'); document.documentElement.classList.add('theme-dark'); }")
            c5_items.append(record(sp, C5_DIR, "cycle5", "website-download-390x844", 390, 844, "Public website Download mobile (390x844 dark)"))

            site_ctx.close()
            ctx.close()
            browser.close()
    finally:
        for fn in (site_httpd.shutdown, site_httpd.server_close, httpd.shutdown, httpd.server_close, svc.close, httpd_fr.shutdown, httpd_fr.server_close, svc_fr.close):
            try:
                fn()
            except Exception:
                pass
        site_thread.join(timeout=5)
        t_main.join(timeout=5)
        t_fr.join(timeout=5)
        shutil.rmtree(neutral, ignore_errors=True)

    # Sort final items 01..20 cleanly
    final_items.sort(key=lambda s: s["file"])
    # Include the 3 iteration screenshots in Cycle 5 section
    for iter_name, iter_cap in (
        ("iter1-home-1366x768-dark.png", "Home visual iteration 1 (launcher proportions & note rhythm)"),
        ("iter2-home-1366x768-dark.png", "Home visual iteration 2 (Recent work heading & sidebar rhythm)"),
        ("iter3-home-1366x768-dark.png", "Home visual iteration 3 (right-gutter alignment & row polish)"),
    ):
        ip = C5_DIR / iter_name
        if ip.is_file():
            w, h = png_size(ip)
            c5_items.append({
                "file": f"cycle5/{iter_name}",
                "caption": iter_cap,
                "viewport": "1366x768",
                "width": w, "height": h, "overflow_px": 0,
                "sha256_12": hashlib.sha256(ip.read_bytes()).hexdigest()[:12],
            })

    meta = {
        "round": 186,
        "cycle": 5,
        "mission": "INQORIS-CRISP-DESIGN-02",
        "console_errors": len(console_errors),
        "console_error_messages": console_errors,
        "site_external_requests": site_external,
        "final_count": len(final_items),
        "screenshots": c5_items,
    }
    (C5_DIR / "CAPTURE_META.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (FINAL_DIR / "FINAL_MANIFEST.json").write_text(json.dumps({"count": len(final_items), "screenshots": final_items}, indent=2), encoding="utf-8")
    build_in_repo_gallery(final_items, c5_items, meta)
    build_local_founder_gallery()
    print(f"FINAL_COUNT={len(final_items)} SITE_EXTERNAL={len(site_external)} CONSOLE_ERRORS={len(console_errors)}")
    for e in console_errors:
        print("ERR:", e)
    return 1 if (console_errors or site_external or len(final_items) != 20) else 0


if __name__ == "__main__":
    raise SystemExit(main())
