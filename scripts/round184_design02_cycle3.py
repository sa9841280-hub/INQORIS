#!/usr/bin/env python3
"""Round 184 / INQORIS-CRISP-DESIGN-02 Cycle 3 screenshot capture & gallery builder.

Captures Cycle 3 surfaces under docs/evidence/design02/cycle3/ using a neutral
isolated directory (C:/inqoris-d02-c3-demo, cleaned up afterward) and rebuilds
docs/evidence/design02/gallery.html covering Cycles 1, 2, and 3.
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
C2_META = OUT_BASE / "cycle2" / "CAPTURE_META.json"
OUT_DIR = OUT_BASE / "cycle3"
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


def record(page, name: str, width: int, height: int, caption: str, wait_ms: int = 350) -> dict:
    page.set_viewport_size({"width": width, "height": height})
    page.mouse.move(0, 0)
    page.wait_for_timeout(wait_ms)
    out = OUT_DIR / f"{name}.png"
    page.screenshot(path=str(out), full_page=False)
    pw, ph = png_size(out)
    overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
    info = {
        "file": f"cycle3/{out.name}",
        "name": name,
        "viewport": f"{pw}x{ph}",
        "bytes": out.stat().st_size,
        "sha256": sha256_file(out),
        "horizontal_overflow_px": overflow,
        "caption": caption,
    }
    print(f"captured {out.name}: {pw}x{ph} overflow={overflow}px sha={info['sha256'][:12]}")
    return info


def build_gallery(c3_items: list[dict], c3_meta: dict) -> None:
    def load_items(p: Path) -> list[dict]:
        return json.loads(p.read_text(encoding="utf-8")).get("screenshots", []) if p.is_file() else []

    c2_items = load_items(C2_META)
    c1_items = load_items(C1_META)

    def section(title: str, items: list[dict]) -> str:
        cards = []
        for item in items:
            full = OUT_BASE / item["file"]
            if not full.is_file():
                continue
            cards.append(
                f'<figure><img src="{html.escape(item["file"])}" alt="{html.escape(item["caption"])}">'
                f'<figcaption><span>{html.escape(item["caption"])}</span>'
                f'<span class="vp">{html.escape(item["viewport"])}</span></figcaption></figure>'
            )
        return f'<section><h2>{html.escape(title)}</h2><div class="grid">{"".join(cards)}</div></section>'

    total = len(c3_items) + len(c2_items) + len(c1_items)
    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>INQORIS Design 02 Gallery (Cycles 1 to 3)</title>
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
  </style>
</head>
<body>
  <header>
    <h1>INQORIS Design 02 Gallery (Cycles 1 to 3)</h1>
    <p>Isolated local captures with zero external assets and zero JavaScript. Showing {total} captures (Cycle 3: {len(c3_items)}, console errors: {c3_meta['console_errors']}).</p>
  </header>
  <main>
    {section("Cycle 3 (Round 184): Native File Pickers, Split Workspace & Permission-Aware Search", c3_items)}
    {section("Cycle 2 (Round 183): Home fidelity, Projects, Operations, Execution and Results", c2_items)}
    {section("Cycle 1 (Round 182): Master tokens, Sidebar and Approved Home", c1_items)}
  </main>
</body>
</html>
"""
    GALLERY.write_text(doc, encoding="utf-8")
    print(f"wrote {GALLERY} ({total} total images)")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_DIR.glob("*.png"):
        if old.name == "native-dialog-desktop.png":
            continue
        old.unlink()

    neutral = Path("C:/inqoris-d02-c3-demo")
    try:
        if neutral.exists():
            shutil.rmtree(neutral, ignore_errors=True)
        neutral.mkdir(parents=True, exist_ok=True)
        tmp = neutral
    except OSError:
        tmp = Path(tempfile.mkdtemp(prefix="inqoris-d02-c3-"))
    workspace = tmp / "ws"
    proj_dir = workspace / "demo_repo"
    proj_dir.mkdir(parents=True, exist_ok=True)
    (proj_dir / "broken_parser.py").write_text("def parse(raw):\n    if raw is None\n        return {}\n", encoding="utf-8")
    (proj_dir / "README.md").write_text("# Demo Repo\n", encoding="utf-8")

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
            "username": DEMO_USER, "email": "demo@example.com", "display_name": "Jordan Lee", "password": DEMO_PASS,
        })
        tok = reg["token"]
        p1 = api(base, "POST", "/api/projects", {"name": "Checkout Service", "visibility": "private"}, token=tok)
        p2 = api(base, "POST", "/api/projects", {"name": "Payments API", "visibility": "private"}, token=tok)
        e_diag = api(base, "POST", f"/api/projects/{p1['id']}/executions", {
            "domain": "software_debugging", "operation": "project.diagnostics",
            "request": {"root": str(proj_dir)}, "idempotency_key": "d02-c3-diag",
        }, token=tok)
        api(base, "POST", f"/api/executions/{e_diag['id']}/run", {}, token=tok)
        e_queued = api(base, "POST", f"/api/projects/{p2['id']}/executions", {
            "domain": "software_debugging", "operation": "workflow.execution",
            "request": {}, "idempotency_key": "d02-c3-queued",
        }, token=tok)

        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1366, "height": 768}, color_scheme="dark")
            page = ctx.new_page()
            page.on("pageerror", lambda err: console_errors.append(f"pageerror: {err}"))
            page.on("console", lambda msg: console_errors.append(f"console.{msg.type}: {msg.text}") if msg.type == "error" else None)

            page.goto(base + "/", wait_until="networkidle")
            page.evaluate("() => { localStorage.setItem('inqoris-theme', 'dark'); localStorage.removeItem('inqoris_document_tabs'); localStorage.removeItem('inqoris_workspace_layout'); localStorage.removeItem('inqoris_recently_closed_tabs'); }")
            page.reload(wait_until="networkidle")
            page.fill('#login-form input[name="identifier"]', DEMO_USER)
            page.fill('#login-form input[name="password"]', DEMO_PASS)
            page.click("#login-submit")
            page.wait_for_selector("#home-workspace", timeout=15000)
            page.wait_for_selector(".recent-row", timeout=10000)

            # 1. Home with inline scope note inside launcher bottom row
            captures.append(record(page, "home-1366x768-dark", 1366, 768, "Home (inline scope note inside launcher bottom row)"))

            # 2. Folder selected chip state + recent folders
            page.evaluate(f"() => {{ localStorage.setItem('inqoris-recent-folders:' + window.InqorisApp.getCurrentUserId(), JSON.stringify([{json.dumps(str(proj_dir))}])); }}")
            page.evaluate("() => window.InqorisOps.openWorkspace('project.diagnostics')")
            page.wait_for_selector(".path-picker-field", timeout=10000)
            page.evaluate(f"() => {{ const inp = document.getElementById('op-field-root'); inp.value = {json.dumps(str(proj_dir))}; inp.dispatchEvent(new Event('input')); }}")
            page.wait_for_selector(".path-chip-row:not(.hidden)", timeout=5000)
            captures.append(record(page, "folder-selected-chip-1366x768-dark", 1366, 768, "Operation config with folder selected chip & recent folder"))

            # Open several tabs to show overflow + split + compare
            page.evaluate(f"() => window.InqorisOps.openResult('{e_diag['id']}')")
            page.wait_for_selector("#result-sec-summary", timeout=10000)
            page.evaluate(f"() => window.InqorisOps.openWorkspace('workflow.execution', '{p2['id']}', '{e_queued['id']}')")
            page.wait_for_selector("#operation-live .summary-grid", timeout=10000)
            page.evaluate(f"() => window.InqorisApp.openDocTab('project', {{id: '{p1['id']}', slug: '{p1['slug']}'}}, 'Checkout Service')")
            page.evaluate(f"() => window.InqorisApp.openDocTab('project', {{id: '{p2['id']}', slug: '{p2['slug']}'}}, 'Payments API')")
            page.evaluate(f"() => window.InqorisApp.openDocTab('operation', {{operation: 'code.review.static', projectId: '{p1['id']}', executionId: ''}}, 'Static code review')")
            page.evaluate(f"() => window.InqorisApp.setTabActivity('{e_queued['id']}', true)")

            # 3. Split workspace side-by-side (operation + diagnostics result)
            page.evaluate(f"() => {{ window.InqorisApp.activateDocTab('operation:workflow.execution:{p2['id']}:{e_queued['id']}'); window.InqorisApp.toggleSplit(); window.InqorisApp.setSplitPaneTab(2, 'result:{e_diag['id']}'); }}")
            page.wait_for_selector("#split-pane-2:not(.hidden) #result-sec-summary", timeout=10000)
            captures.append(record(page, "split-side-by-side-1366x768-dark", 1366, 768, "Split workspace side by side (operation + result)"))

            # 4. Split view stacked
            page.evaluate("() => window.InqorisApp.toggleSplitDirection()")
            captures.append(record(page, "split-stacked-1366x768-dark", 1366, 768, "Split workspace stacked"))

            # Close split and close one tab so Recently Closed appears in More menu
            page.evaluate("() => window.InqorisApp.toggleSplit()")
            page.evaluate("() => window.InqorisApp.closeDocTab('operation:code.review.static:" + p1["id"] + "')")

            # 5. Multiple tabs with overflow menu open (showing Recently closed)
            page.evaluate("() => { const m = document.getElementById('doc-tab-more'); if (m) { m.classList.remove('hidden'); m.open = true; } }")
            captures.append(record(page, "tabs-overflow-1366x768-dark", 1366, 768, "Multiple tabs with overflow menu & recently closed restore"))
            page.evaluate("() => { const m = document.getElementById('doc-tab-more'); if (m) m.open = false; }")

            # 6. Command palette with private project results
            page.keyboard.press("Control+k")
            page.wait_for_selector("#command-palette:not(.hidden)", timeout=5000)
            page.fill("#palette-input", "Checkout")
            page.wait_for_timeout(450)
            checks["palette_checkout_count"] = page.locator("#palette-results .palette-item").count()
            captures.append(record(page, "palette-private-results-1366x768-dark", 1366, 768, "Command palette permission-aware server search"))

            # 7. Command palette empty state
            page.fill("#palette-input", "zzz-no-match-999")
            page.wait_for_timeout(450)
            captures.append(record(page, "palette-empty-1366x768-dark", 1366, 768, "Command palette empty state"))
            page.keyboard.press("Escape")

            # 8. Restored workspace after reload with interrupted run marked
            page.reload(wait_until="networkidle")
            page.wait_for_selector("#operation-live-interrupted", timeout=10000)
            checks["restored_interrupted_visible"] = page.locator("#operation-live-interrupted").is_visible()
            captures.append(record(page, "restored-interrupted-1366x768-dark", 1366, 768, "Restored workspace after reload (run marked Interrupted, never auto-run)"))

            # 9. Four-pane wide layout at 1920x1080
            page.set_viewport_size({"width": 1920, "height": 1080})
            page.wait_for_timeout(200)
            page.evaluate(f"() => {{ window.InqorisApp.toggleQuad(); window.InqorisApp.setSplitPaneTab(2, 'result:{e_diag['id']}'); window.InqorisApp.setSplitPaneTab(3, 'project:{p1['id']}'); window.InqorisApp.setSplitPaneTab(4, 'project:{p2['id']}'); }}")
            page.wait_for_selector("#split-pane-4:not(.hidden)", timeout=5000)
            captures.append(record(page, "quad-layout-1920x1080-dark", 1920, 1080, "Four-pane workspace layout (wide 1920x1080)"))

            ctx.close()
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
        "round": 184,
        "cycle": 3,
        "mission": "INQORIS-CRISP-DESIGN-02",
        "console_errors": len(console_errors),
        "console_error_messages": console_errors,
        "checks": checks,
        "screenshots": captures,
    }
    (OUT_DIR / "CAPTURE_META.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    build_gallery(captures, meta)
    print(f"CHECKS={json.dumps(checks)}")
    print(f"CONSOLE_ERRORS={len(console_errors)}")
    for err in console_errors:
        print("ERR:", err)
    return 1 if console_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
