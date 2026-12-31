#!/usr/bin/env python3
"""Round 182 / INQORIS-CRISP-DESIGN-02 Cycle 1 screenshot capture & gallery builder.

Starts the real local INQORIS server on a temporary isolated database outside
%LOCALAPPDATA%\\INQORIS, seeds a demo workspace with real projects and real
executions (no personal paths or credentials shown), captures all Cycle 1
surfaces into docs/evidence/design02/cycle1/, checks pixel dimensions, hashes,
horizontal overflow, console errors, and builds docs/evidence/design02/gallery.html.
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
OUT_DIR = OUT_BASE / "cycle1"
GALLERY = OUT_BASE / "gallery.html"
SAMPLE_SRC = ROOT / "examples" / "sample_project"

DEMO_USER = "demoowner"
DEMO_PASS = "DemoPassword123!"
NEW_USER = "freshuser"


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
    page.wait_for_timeout(wait_ms)
    out = OUT_DIR / f"{name}.png"
    page.screenshot(path=str(out), full_page=False)
    pw, ph = png_size(out)
    if (pw, ph) != (width, height):
        raise RuntimeError(f"Expected {width}x{height} for {out.name}, got {pw}x{ph}")
    overflow = page.evaluate(
        "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )
    info = {
        "file": f"cycle1/{out.name}",
        "name": name,
        "viewport": f"{width}x{height}",
        "bytes": out.stat().st_size,
        "sha256": sha256_file(out),
        "horizontal_overflow_px": overflow,
        "caption": caption,
    }
    print(f"captured {out.name}: {pw}x{ph} overflow={overflow}px sha={info['sha256'][:12]}")
    return info


def build_gallery(items: list[dict], meta: dict) -> None:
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
    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>INQORIS Design 02 Gallery (Cycle 1, Round 182)</title>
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
    <h1>INQORIS Design 02 Gallery (Cycle 1, Round 182)</h1>
    <p>Master design system, calm sidebar, and approved Home workspace captured from an isolated local server. Zero external assets, zero JavaScript. Showing {len(items)} verified captures. Console errors: {meta['console_errors']}.</p>
  </header>
  <main class="grid">{"".join(cards)}</main>
</body>
</html>
"""
    GALLERY.write_text(doc, encoding="utf-8")
    print(f"wrote {GALLERY}")


def sign_in(page, base: str, username: str, password: str, theme: str = "dark") -> None:
    page.goto(base + "/", wait_until="networkidle")
    page.evaluate(f"() => {{ localStorage.setItem('inqoris-theme', '{theme}'); localStorage.removeItem('inqoris-sidebar-collapsed'); localStorage.removeItem('inqoris-pinned-projects'); localStorage.removeItem('inqoris_document_tabs'); }}")
    page.reload(wait_until="networkidle")
    page.fill('#login-form input[name="identifier"]', username)
    page.fill('#login-form input[name="password"]', password)
    page.click("#login-submit")
    page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
    page.wait_for_selector("#home-workspace", timeout=15000)
    page.wait_for_timeout(1200)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_DIR.glob("*.png"):
        old.unlink()

    tmp = Path(tempfile.mkdtemp(prefix="inqoris-design02-c1-"))
    workspace = tmp / "workspace"
    project_copy = workspace / "sample_project"
    workspace.mkdir(parents=True, exist_ok=True)
    if SAMPLE_SRC.is_dir():
        shutil.copytree(SAMPLE_SRC, project_copy)
    else:
        project_copy.mkdir(parents=True, exist_ok=True)
        (project_copy / "app.py").write_text("def ok():\n    return 1\n", encoding="utf-8")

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
        # Seed returning owner with 2 projects + real executions (no fabricated DB rows)
        reg = api(base, "POST", "/api/auth/register", {
            "username": DEMO_USER,
            "email": "demo@example.com",
            "display_name": "Jordan Lee",
            "password": DEMO_PASS,
        })
        tok = reg["token"]
        p1 = api(base, "POST", "/api/projects", {"name": "Checkout Service", "visibility": "private"}, token=tok)
        p2 = api(base, "POST", "/api/projects", {"name": "Payments API", "visibility": "private"}, token=tok)

        # Real completed code review on Payments API
        e_review = api(base, "POST", f"/api/projects/{p2['id']}/executions", {
            "domain": "software_debugging",
            "operation": "code.review.static",
            "request": {"root": str(project_copy)},
            "idempotency_key": "d02-c1-review",
        }, token=tok)
        api(base, "POST", f"/api/executions/{e_review['id']}/run", {}, token=tok)

        # Real completed project diagnostics on Checkout Service
        e_diag = api(base, "POST", f"/api/projects/{p1['id']}/executions", {
            "domain": "software_debugging",
            "operation": "project.diagnostics",
            "request": {"root": str(project_copy)},
            "idempotency_key": "d02-c1-diag",
        }, token=tok)
        api(base, "POST", f"/api/executions/{e_diag['id']}/run", {}, token=tok)

        # Real queued workflow run on Checkout Service (not started, shows real Queued status)
        api(base, "POST", f"/api/projects/{p1['id']}/executions", {
            "domain": "software_debugging",
            "operation": "workflow.execution",
            "request": {},
            "idempotency_key": "d02-c1-wf",
        }, token=tok)

        # Seed fresh new user with zero projects for empty state
        api(base, "POST", "/api/auth/register", {
            "username": NEW_USER,
            "email": "fresh@example.com",
            "display_name": "New Member",
            "password": DEMO_PASS,
        })

        with sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(viewport={"width": 1366, "height": 768}, color_scheme="dark")
            page = context.new_page()
            page.on("pageerror", lambda err: console_errors.append(f"pageerror: {err}"))
            page.on("console", lambda msg: console_errors.append(f"console.{msg.type}: {msg.text}") if msg.type == "error" else None)

            # Returning user Home (dark)
            sign_in(page, base, DEMO_USER, DEMO_PASS, theme="dark")
            page.wait_for_selector(".recent-row", timeout=10000)
            page.mouse.move(0, 0)
            page.wait_for_timeout(600)

            checks["workspace_status_text"] = page.text_content("#workspace-status-label")
            checks["heading_text"] = page.text_content("#home-heading")
            checks["sidebar_width_px"] = page.evaluate("() => Math.round(document.getElementById('sidebar').getBoundingClientRect().width)")
            checks["topbar_height_px"] = page.evaluate("() => Math.round(document.querySelector('.topbar').getBoundingClientRect().height)")
            checks["avatar_initials"] = page.text_content("#profile-avatar")
            checks["recent_row_count"] = page.locator(".recent-row").count()
            checks["theme_system_dark_label"] = page.evaluate("() => window.InqorisTheme.labelFor('system')")

            captures.append(record(page, "home-1366x768-dark", 1366, 768, "Home (returning workspace, dark)"))
            captures.append(record(page, "home-1920x1080-dark", 1920, 1080, "Home (desktop widescreen, dark)"))
            captures.append(record(page, "home-2560x1440-dark", 2560, 1440, "Home (ultrawide, dark)"))

            # Back to 1366 and switch to light theme
            page.set_viewport_size({"width": 1366, "height": 768})
            page.evaluate("() => window.InqorisTheme.set('light', true)")
            captures.append(record(page, "home-1366x768-light", 1366, 768, "Home (returning workspace, light)"))

            # Back to dark, collapse sidebar
            page.evaluate("() => window.InqorisTheme.set('dark', true)")
            page.click("#sidebar-toggle")
            checks["sidebar_collapsed_width_px"] = page.evaluate("() => Math.round(document.getElementById('sidebar').getBoundingClientRect().width)")
            captures.append(record(page, "sidebar-collapsed-1366x768-dark", 1366, 768, "Sidebar collapsed (60px, dark)"))

            # Expand sidebar again and capture launcher dropdown + selection
            page.click("#topbar-sidebar-toggle")
            page.wait_for_timeout(200)
            page.fill("#home-launcher-input", "diag")
            page.focus("#home-launcher-input")
            page.wait_for_selector("#home-op-picker:not(.hidden)", timeout=5000)
            captures.append(record(page, "home-launcher-selected-1366x768-dark", 1366, 768, "Launcher search & live registry suggestions"))
            page.keyboard.press("Escape")
            page.wait_for_timeout(150)
            page.evaluate("() => { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); }")
            page.mouse.move(0, 0)

            # Narrow 390x844 mobile view (closed & drawer open)
            captures.append(record(page, "home-390x844-dark", 390, 844, "Mobile narrow layout (390px, dark)"))
            page.click("#topbar-sidebar-toggle")
            page.wait_for_timeout(300)
            captures.append(record(page, "home-390x844-drawer-dark", 390, 844, "Mobile navigation drawer open (390px)"))
            page.keyboard.press("Escape")
            page.wait_for_timeout(200)

            # Fresh user empty state (new isolated browser context)
            ctx2 = browser.new_context(viewport={"width": 1366, "height": 768}, color_scheme="dark")
            page2 = ctx2.new_page()
            page2.on("pageerror", lambda err: console_errors.append(f"pageerror2: {err}"))
            page2.on("console", lambda msg: console_errors.append(f"console2.{msg.type}: {msg.text}") if msg.type == "error" else None)
            sign_in(page2, base, NEW_USER, DEMO_PASS, theme="dark")
            page2.wait_for_selector("#home-recent-empty:not(.hidden)", timeout=10000)
            captures.append(record(page2, "home-first-run-1366x768-dark", 1366, 768, "First-run empty state (no projects yet)"))

            ctx2.close()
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
        "round": 182,
        "cycle": 1,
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
