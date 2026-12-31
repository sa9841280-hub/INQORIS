#!/usr/bin/env python3
"""Round 183 / INQORIS-CRISP-DESIGN-02 Cycle 2 capture & combined gallery builder.

Captures all 9 Cycle 2 surfaces under docs/evidence/design02/cycle2/ from an
isolated temporary database outside %LOCALAPPDATA%\\INQORIS, records exact
Home layout fidelity metrics, checks 0 overflow and 0 console errors, and
rebuilds docs/evidence/design02/gallery.html covering both Cycle 1 and Cycle 2.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import shutil
import struct
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from playwright.sync_api import sync_playwright  # noqa: E402
from chaosmind.collab.server import create_server  # noqa: E402

OUT_BASE = ROOT / "docs" / "evidence" / "design02"
C1_META = OUT_BASE / "cycle1" / "CAPTURE_META.json"
OUT_DIR = OUT_BASE / "cycle2"
GALLERY = OUT_BASE / "gallery.html"

DEMO_USER = "demoowner"
DEMO_PASS = "DemoPassword123!"


def png_size(path: Path) -> tuple[int, int]:
    with path.open("rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24])


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def api(base: str, method: str, path: str, body=None, token: str | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def record(page, name: str, width: int, height: int, caption: str, wait_ms: int = 400, full_page: bool = False) -> dict:
    page.set_viewport_size({"width": width, "height": height})
    page.mouse.move(0, 0)
    page.wait_for_timeout(wait_ms)
    out = OUT_DIR / f"{name}.png"
    page.screenshot(path=str(out), full_page=full_page)
    pw, ph = png_size(out)
    if not full_page and (pw, ph) != (width, height):
        raise RuntimeError(f"Expected {width}x{height} for {out.name}, got {pw}x{ph}")
    overflow = page.evaluate(
        "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )
    info = {
        "file": f"cycle2/{out.name}",
        "name": name,
        "viewport": f"{pw}x{ph}",
        "bytes": out.stat().st_size,
        "sha256": sha256_file(out),
        "horizontal_overflow_px": overflow,
        "caption": caption,
    }
    print(f"captured {out.name}: {pw}x{ph} overflow={overflow}px sha={info['sha256'][:12]}")
    return info


def build_combined_gallery(c2_items: list[dict], c2_meta: dict) -> None:
    c1_items: list[dict] = []
    if C1_META.is_file():
        c1_data = json.loads(C1_META.read_text(encoding="utf-8"))
        c1_items = c1_data.get("screenshots", [])

    def section(title: str, items: list[dict]) -> str:
        cards = []
        for item in items:
            rel = item["file"]
            full = OUT_BASE / rel
            if not full.is_file():
                raise RuntimeError(f"Missing screenshot for gallery: {full}")
            cards.append(
                f'<figure><img src="{html.escape(rel)}" alt="{html.escape(item["caption"])}">'
                f'<figcaption><span>{html.escape(item["caption"])}</span>'
                f'<span class="vp">{html.escape(item["viewport"])}</span></figcaption></figure>'
            )
        return f'<section><h2>{html.escape(title)}</h2><div class="grid">{"".join(cards)}</div></section>'

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>INQORIS Design 02 Gallery (Cycles 1 and 2)</title>
  <style>
    :root {{ color-scheme: dark light; --bg: #0C0D0F; --surface: #14161B; --text: #F3F4F6; --muted: #A4A8B2; --border: #2A2D34; }}
    @media (prefers-color-scheme: light) {{
      :root {{ --bg: #F7F8FA; --surface: #FFFFFF; --text: #14161A; --muted: #4B5160; --border: #DFE2E8; }}
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; padding: 24px; font-family: "Inter", "Segoe UI", system-ui, sans-serif; background: var(--bg); color: var(--text); line-height: 1.5; }}
    header, main {{ max-width: 1440px; margin: 0 auto; }}
    header {{ margin-bottom: 24px; padding-bottom: 16px; border-bottom: 1px solid var(--border); }}
    h1 {{ margin: 0 0 6px; font-size: 24px; font-weight: 500; }}
    h2 {{ margin: 32px 0 12px; font-size: 19px; font-weight: 500; border-bottom: 1px solid var(--border); padding-bottom: 6px; }}
    p {{ margin: 0; color: var(--muted); font-size: 14px; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(460px, 1fr)); gap: 16px; }}
    figure {{ margin: 0; padding: 10px; background: var(--surface); border: 1px solid var(--border); border-radius: 10px; }}
    img {{ width: 100%; height: auto; display: block; border-radius: 6px; border: 1px solid var(--border); }}
    figcaption {{ margin-top: 8px; font-size: 13px; color: var(--muted); display: flex; justify-content: space-between; gap: 8px; }}
    .vp {{ font-family: "Cascadia Mono", Consolas, monospace; font-size: 12px; }}
    @media (max-width: 600px) {{ .grid {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>
  <header>
    <h1>INQORIS Design 02 Gallery (Cycles 1 and 2)</h1>
    <p>Isolated local captures with zero external assets and zero JavaScript. Cycle 2 ({len(c2_items)} shots, console errors: {c2_meta['console_errors']}) and Cycle 1 ({len(c1_items)} shots).</p>
  </header>
  <main>
    {section("Cycle 2 (Round 183): Home fidelity, Projects, Operations, Execution and Results", c2_items)}
    {section("Cycle 1 (Round 182): Master tokens, Sidebar and Approved Home", c1_items)}
  </main>
</body>
</html>
"""
    GALLERY.write_text(doc, encoding="utf-8")
    print(f"wrote {GALLERY} ({len(c2_items) + len(c1_items)} total images)")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_DIR.glob("*.png"):
        old.unlink()

    neutral_root = Path("C:/inqoris-d02-c2-demo")
    try:
        if neutral_root.exists():
            shutil.rmtree(neutral_root, ignore_errors=True)
        neutral_root.mkdir(parents=True, exist_ok=True)
        tmp = neutral_root
    except OSError:
        tmp = Path(tempfile.mkdtemp(prefix="inqoris-d02-c2-"))
    workspace = tmp / "ws"
    proj_dir = workspace / "demo_repo"
    proj_dir.mkdir(parents=True, exist_ok=True)
    # Create synthetic Python files with real findings for project.diagnostics
    (proj_dir / "checkout.py").write_text(
        "def total(items):\n"
        "    # TODO: handle discount coupons\n"
        "    s = 0\n"
        "    for x in items:\n"
        "        s += x['price']\n"
        "    return s\n",
        encoding="utf-8",
    )
    (proj_dir / "broken_parser.py").write_text(
        "def parse_payload(raw):\n"
        "    if raw is None\n"
        "        return {}\n",
        encoding="utf-8",
    )
    (proj_dir / "README.md").write_text("# Demo Repo\n\nSynthetic project for Cycle 2 review.\n", encoding="utf-8")

    os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
    os.environ["CHAOSMIND_ANALYSIS_ROOT"] = str(workspace)

    httpd, svc = create_server(
        db_path=str(tmp / "platform.db"),
        storage_dir=str(tmp / "uploads"),
        host="127.0.0.1",
        port=0,
    )
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    console_errors: list[str] = []
    captures: list[dict] = []
    checks: dict = {}

    try:
        reg = api(base, "POST", "/api/auth/register", {
            "username": DEMO_USER,
            "email": "demo@example.com",
            "display_name": "Jordan Lee",
            "password": DEMO_PASS,
        })
        tok = reg["token"]
        p1 = api(base, "POST", "/api/projects", {
            "name": "Checkout Service",
            "description": "Order calculation, tax rules, and validation service.",
            "visibility": "private",
        }, token=tok)
        p2 = api(base, "POST", "/api/projects", {
            "name": "Payments API",
            "description": "Webhook verification and settlement helpers.",
            "visibility": "private",
        }, token=tok)

        # Create a real task in Checkout Service
        api(base, "POST", f"/api/projects/{p1['id']}/tasks", {
            "title": "Review error handling in checkout parser",
            "description": "Check safe parsing alternatives.",
        }, token=tok)

        # Completed code review on Checkout Service (real findings!)
        e_review = api(base, "POST", f"/api/projects/{p1['id']}/executions", {
            "domain": "software_debugging",
            "operation": "code.review.static",
            "request": {"root": str(proj_dir)},
            "idempotency_key": "d02-c2-review",
        }, token=tok)
        api(base, "POST", f"/api/executions/{e_review['id']}/run", {}, token=tok)

        # Completed diagnostics on Payments API
        e_diag = api(base, "POST", f"/api/projects/{p2['id']}/executions", {
            "domain": "software_debugging",
            "operation": "project.diagnostics",
            "request": {"root": str(proj_dir)},
            "idempotency_key": "d02-c2-diag",
        }, token=tok)
        api(base, "POST", f"/api/executions/{e_diag['id']}/run", {}, token=tok)

        # Queued / pending execution to show active run workspace cleanly
        e_queued = api(base, "POST", f"/api/projects/{p1['id']}/executions", {
            "domain": "software_debugging",
            "operation": "workflow.execution",
            "request": {},
            "idempotency_key": "d02-c2-queued",
        }, token=tok)

        with sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(viewport={"width": 1366, "height": 768}, color_scheme="dark")
            page = context.new_page()
            page.on("pageerror", lambda err: console_errors.append(f"pageerror: {err}"))
            page.on("console", lambda msg: console_errors.append(f"console.{msg.type}: {msg.text}") if msg.type == "error" else None)

            page.goto(base + "/", wait_until="networkidle")
            page.evaluate("() => { localStorage.setItem('inqoris-theme', 'dark'); localStorage.removeItem('inqoris-sidebar-collapsed'); localStorage.removeItem('inqoris-pinned-projects'); localStorage.removeItem('inqoris_document_tabs'); }")
            page.reload(wait_until="networkidle")
            page.fill('#login-form input[name="identifier"]', DEMO_USER)
            page.fill('#login-form input[name="password"]', DEMO_PASS)
            page.click("#login-submit")
            page.wait_for_selector("#home-workspace", timeout=15000)
            page.wait_for_selector(".recent-row", timeout=10000)
            page.wait_for_timeout(600)

            # 1. Home 1366 dark fidelity metrics
            checks["home_metrics"] = page.evaluate("""() => {
              const main = document.getElementById('main-content').getBoundingClientRect();
              const content = main;
              const launcher = document.getElementById('home-launcher').getBoundingClientRect();
              const recent = document.getElementById('home-recent-section').getBoundingClientRect();
              const h1 = document.getElementById('home-heading');
              const hs = getComputedStyle(h1);
              return {
                main_width: Math.round(content.width),
                launcher_width: Math.round(launcher.width),
                launcher_pct_of_main: Number(((launcher.width / content.width) * 100).toFixed(1)),
                recent_width: Math.round(recent.width),
                recent_left_gutter: Math.round(recent.left - content.left),
                recent_right_gutter: Math.round(content.right - recent.right),
                heading_font_size: hs.fontSize,
                heading_font_weight: hs.fontWeight,
              };
            }""")
            captures.append(record(page, "home-1366x768-dark", 1366, 768, "Home after fidelity fixes (dark)"))

            # 2 & 3. Project workspace dark and light
            page.click('.sidebar .nav-item[data-view="projects"]')
            page.wait_for_selector('.project-list-name', timeout=10000)
            page.click(f'.project-list-name[data-project-slug="{p1["slug"]}"]')
            page.wait_for_selector(".project-overview-layout", timeout=10000)
            page.wait_for_timeout(400)
            checks["project_breadcrumb"] = page.text_content("#breadcrumb")
            captures.append(record(page, "project-workspace-1366x768-dark", 1366, 768, "Project workspace (GitHub-like, dark)"))
            page.evaluate("() => window.InqorisTheme.set('light', true)")
            captures.append(record(page, "project-workspace-1366x768-light", 1366, 768, "Project workspace (GitHub-like, light)"))
            page.evaluate("() => window.InqorisTheme.set('dark', true)")

            # 4. Operations catalogue
            page.click('.sidebar .nav-item[data-view="operations"]')
            page.wait_for_selector(".ops-row", timeout=10000)
            checks["catalogue_count"] = page.locator(".ops-row").count()
            captures.append(record(page, "operations-catalogue-1366x768-dark", 1366, 768, "Operations catalogue (compact list, filters & sort)"))

            # 5. Operation configuration (required inputs shown, advanced collapsed)
            page.evaluate("() => window.InqorisOps.openWorkspace('workflow.code.review')")
            page.wait_for_selector("#operation-fields input", timeout=10000)
            checks["advanced_collapsed"] = page.evaluate("() => !document.getElementById('operation-advanced').open")
            checks["advanced_summary"] = page.text_content("#operation-advanced-summary")
            captures.append(record(page, "operation-config-1366x768-dark", 1366, 768, "Operation configuration (required first, advanced collapsed)"))

            # 6. Running/queued operation workspace (real queued run from backend)
            page.evaluate(f"() => window.InqorisOps.openWorkspace('workflow.execution', '{p1['id']}', '{e_queued['id']}')")
            page.wait_for_selector("#operation-live .summary-grid", timeout=10000)
            captures.append(record(page, "operation-running-1366x768-dark", 1366, 768, "Execution workspace (active queued status)"))

            # 7. Completed operation workspace (project.diagnostics with real syntax finding!)
            page.evaluate(f"() => window.InqorisOps.openWorkspace('project.diagnostics', '{p2['id']}', '{e_diag['id']}')")
            page.wait_for_selector("#operation-open-result", timeout=10000)
            captures.append(record(page, "operation-completed-1366x768-dark", 1366, 768, "Execution workspace (completed with Open result)"))

            # 8. Structured 8-section result report (raw JSON collapsed)
            page.click("#operation-open-result")
            page.wait_for_selector("#result-sec-technical", timeout=10000)
            page.wait_for_timeout(400)
            checks["result_sections"] = page.evaluate("""() =>
              Array.from(document.querySelectorAll('#result-body > section.result-section')).map(s => s.id)
            """)
            checks["tech_collapsed_default"] = page.evaluate("() => !document.getElementById('result-technical-details').open")
            checks["result_findings_count"] = page.locator("#result-findings-list .finding-item").count()
            captures.append(record(page, "result-report-1366x768-dark", 1366, 768, "Diagnostics result (8 structured sections, technical collapsed)", full_page=True))

            # 9. Same result with Technical details expanded
            page.evaluate("() => { const d = document.getElementById('result-technical-details'); if (d) { d.open = true; d.scrollIntoView({block: 'start'}); } }")
            page.wait_for_timeout(250)
            captures.append(record(page, "result-report-technical-1366x768-dark", 1366, 768, "Diagnostics result (technical details expanded)", full_page=False))

            context.close()
            browser.close()
    finally:
        for fn in (httpd.shutdown, httpd.server_close, svc.close):
            try:
                fn()
            except Exception:
                pass
        thread.join(timeout=5)
        shutil.rmtree(tmp, ignore_errors=True)

    meta = {
        "round": 183,
        "cycle": 2,
        "mission": "INQORIS-CRISP-DESIGN-02",
        "console_errors": len(console_errors),
        "console_error_messages": console_errors,
        "checks": checks,
        "screenshots": captures,
    }
    (OUT_DIR / "CAPTURE_META.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    build_combined_gallery(captures, meta)
    print(f"CHECKS={json.dumps(checks)}")
    print(f"CONSOLE_ERRORS={len(console_errors)}")
    for err in console_errors:
        print("ERR:", err)
    return 1 if console_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
