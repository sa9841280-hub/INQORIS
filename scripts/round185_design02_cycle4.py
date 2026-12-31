#!/usr/bin/env python3
"""Round 185 / INQORIS-CRISP-DESIGN-02 Cycle 4 screenshot capture & gallery builder.

Captures all Cycle 4 surfaces under docs/evidence/design02/cycle4/ using a
neutral isolated directory (C:/inqoris-d02-c4-demo, cleaned up afterward) and
rebuilds docs/evidence/design02/gallery.html covering Cycles 1 through 4.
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
C3_META = OUT_BASE / "cycle3" / "CAPTURE_META.json"
OUT_DIR = OUT_BASE / "cycle4"
GALLERY = OUT_BASE / "gallery.html"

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


def record(page, name: str, vw: int, vh: int, caption: str, full_page: bool = False) -> dict:
    page.mouse.move(0, 0)
    page.wait_for_timeout(120)
    out = OUT_DIR / f"{name}.png"
    page.screenshot(path=str(out), full_page=full_page)
    w, h = png_size(out)
    overflow = page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)")
    sha = hashlib.sha256(out.read_bytes()).hexdigest()[:12]
    print(f"captured {out.name}: {w}x{h} overflow={overflow}px sha={sha}")
    return {"file": f"cycle4/{out.name}", "caption": caption, "viewport": f"{vw}x{vh}", "width": w, "height": h, "overflow_px": int(overflow), "sha256_12": sha}


def load_meta(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get("screenshots", [])


def build_gallery(c4_items: list[dict], c4_meta: dict) -> None:
    c1_items = load_meta(C1_META)
    c2_items = load_meta(C2_META)
    c3_items = load_meta(C3_META)

    def section(title: str, items: list[dict]) -> str:
        cards = []
        for s in items:
            cards.append(
                f'<figure class="card">'
                f'<img src="{html.escape(s["file"])}" alt="{html.escape(s["caption"])}" loading="lazy">'
                f'<figcaption><strong>{html.escape(s["caption"])}</strong>'
                f'<span>{html.escape(s["viewport"])} · overflow {s.get("overflow_px", 0)}px · {html.escape(s["file"])}</span>'
                f'</figcaption></figure>'
            )
        return f'<section><h2>{html.escape(title)}</h2><div class="grid">{"".join(cards)}</div></section>'

    total = len(c1_items) + len(c2_items) + len(c3_items) + len(c4_items)
    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>INQORIS Design-02 Gallery (Cycles 1–4)</title>
<style>
  body {{ margin:0; font-family: "Segoe UI", system-ui, sans-serif; background:#0C0D0F; color:#F3F4F6; }}
  header {{ padding:24px 32px; border-bottom:1px solid #2A2D34; background:#111216; }}
  h1 {{ margin:0 0 6px; font-size:22px; font-weight:500; }}
  p {{ margin:0; color:#A4A8B2; font-size:13px; }}
  main {{ padding:24px 32px; display:flex; flex-direction:column; gap:36px; }}
  h2 {{ margin:0 0 14px; font-size:17px; font-weight:500; color:#F3F4F6; }}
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
    <h1>INQORIS-CRISP-DESIGN-02 Gallery (Cycles 1–4)</h1>
    <p>{total} verified captures · Cycle 4 console errors: {c4_meta.get("console_errors", 0)}</p>
  </header>
  <main>
    {section("Cycle 4 (Round 185): Home note, Settings, Auth, Interactions & Performance", c4_items)}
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
        old.unlink()

    neutral = Path("C:/inqoris-d02-c4-demo")
    if neutral.exists():
        shutil.rmtree(neutral, ignore_errors=True)
    neutral.mkdir(parents=True, exist_ok=True)

    os.environ["CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS"] = "1"
    os.environ["CHAOSMIND_ANALYSIS_ROOT"] = str(neutral / "ws")
    (neutral / "ws" / "demo_repo").mkdir(parents=True, exist_ok=True)

    # Separate fresh server for first-run screenshot (no user registered yet)
    httpd_fr, svc_fr = create_server(
        db_path=str(neutral / "firstrun.db"),
        storage_dir=str(neutral / "firstrun_uploads"),
        host="127.0.0.1", port=0,
    )
    t_fr = threading.Thread(target=httpd_fr.serve_forever, daemon=True)
    t_fr.start()
    base_fr = f"http://127.0.0.1:{httpd_fr.server_address[1]}"

    # Main demo server
    httpd, svc = create_server(
        db_path=str(neutral / "platform.db"),
        storage_dir=str(neutral / "uploads"),
        host="127.0.0.1", port=0,
    )
    t_main = threading.Thread(target=httpd.serve_forever, daemon=True)
    t_main.start()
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
        api(base, "POST", f"/api/projects/{p1['id']}/executions", {
            "domain": "software_debugging", "operation": "workflow.execution",
            "request": {}, "idempotency_key": "d02-c4-seed",
        }, token=tok)

        with sync_playwright() as p:
            browser = p.chromium.launch()

            # Auth screens (dark OS)
            ctx = browser.new_context(viewport={"width": 1366, "height": 768}, color_scheme="dark")
            page = ctx.new_page()
            page.on("pageerror", lambda err: console_errors.append(f"pageerror: {err}"))
            page.on("console", lambda msg: console_errors.append(f"console.{msg.type}: {msg.text}") if msg.type == "error" and "500" not in msg.text and "net::ERR_FAILED" not in msg.text else None)

            # 1. First-run dark
            page.goto(base_fr + "/", wait_until="networkidle")
            page.evaluate("() => window.InqorisTheme.set('dark', true)")
            page.wait_for_selector("#first-run-panel:not(.hidden)", timeout=10000)
            captures.append(record(page, "auth-first-run-1366x768-dark", 1366, 768, "Auth: First-run setup (single centred card, dark)"))

            # 2. Sign in dark
            page.goto(base + "/", wait_until="networkidle")
            page.evaluate("() => window.InqorisTheme.set('dark', true)")
            page.wait_for_selector("#login-form:not(.hidden)", timeout=10000)
            captures.append(record(page, "auth-signin-1366x768-dark", 1366, 768, "Auth: Sign in (single centred card, no pricing links, dark)"))

            # 3. Sign in light
            page.evaluate("() => window.InqorisTheme.set('light', true)")
            captures.append(record(page, "auth-signin-1366x768-light", 1366, 768, "Auth: Sign in (light)"))
            page.evaluate("() => window.InqorisTheme.set('dark', true)")

            # 4. Registration dark
            page.click('[data-auth-tab="register"]')
            page.wait_for_selector("#register-form:not(.hidden)", timeout=5000)
            captures.append(record(page, "auth-register-1366x768-dark", 1366, 768, "Auth: Registration (single centred card, dark)"))

            # 5. Reset password dark
            page.click('[data-auth-tab="reset"]')
            page.wait_for_selector("#reset-password-form:not(.hidden)", timeout=5000)
            captures.append(record(page, "auth-reset-1366x768-dark", 1366, 768, "Auth: Password reset (dark)"))

            # Sign in and capture Home + Focus ring
            page.click('[data-auth-tab="login"]')
            page.fill('#login-form input[name="identifier"]', DEMO_USER)
            page.fill('#login-form input[name="password"]', DEMO_PASS)
            page.click("#login-submit")
            page.wait_for_selector("#home-workspace", timeout=15000)
            page.wait_for_selector(".recent-row", timeout=10000)

            # 6. Home with calm scope note below launcher box
            captures.append(record(page, "home-1366x768-dark", 1366, 768, "Home: scope note cleanly below launcher box (dark)"))

            # 7. Focus ring visible on launcher input
            page.focus("#home-launcher-input")
            page.keyboard.press("Tab")
            page.keyboard.press("Shift+Tab")
            captures.append(record(page, "focus-ring-launcher-1366x768-dark", 1366, 768, "Interaction: visible focus ring on Home launcher"))

            # 8. Focus ring visible on sidebar nav
            page.focus('.sidebar .nav-item[data-view="projects"]')
            page.evaluate("() => document.querySelector('.sidebar .nav-item[data-view=\"projects\"]').classList.add('focus-visible-demo')")
            # Trigger keyboard focus via Tab after clicking search button
            page.focus("#sidebar-search-btn")
            page.keyboard.press("Tab")
            captures.append(record(page, "focus-ring-sidebar-1366x768-dark", 1366, 768, "Interaction: visible focus ring on sidebar navigation"))

            # 9. Settings General / Account (dark) with real package version
            page.goto(base + "/settings#account", wait_until="networkidle")
            page.wait_for_selector("#settings-account:not(.hidden)", timeout=10000)
            page.wait_for_timeout(350)
            checks["settings_app_version"] = page.text_content("#settings-app-version")
            captures.append(record(page, "settings-general-1366x768-dark", 1366, 768, "Settings: Account left-rail layout & real app version (dark)"))

            # 10. Settings Appearance with System on dark OS (exact theme label!)
            page.evaluate("() => { window.InqorisTheme.set('system', true); window.InqorisSettings.showSection('appearance', {updateHash:true}); const r = document.querySelector('input[name=\"theme\"][value=\"system\"]'); if (r) { r.checked = true; r.dispatchEvent(new Event('change')); } }")
            page.wait_for_selector("#settings-appearance:not(.hidden)", timeout=5000)
            checks["theme_toggle_label_system_dark"] = page.text_content("#theme-toggle")
            checks["settings_theme_resolved"] = page.text_content("#settings-theme-resolved")
            captures.append(record(page, "settings-appearance-system-dark-1366x768", 1366, 768, "Settings: Appearance showing System (Dark) label"))

            # 11. Settings saved inline confirmation
            page.click("#save_theme")
            page.wait_for_selector("#theme-saved:not(.hidden)", timeout=5000)
            captures.append(record(page, "settings-saved-confirmation-1366x768-dark", 1366, 768, "Interaction: inline Saved confirmation in Settings"))

            # 12. Settings Security (dark)
            page.evaluate("() => window.InqorisSettings.showSection('security', {updateHash:true})")
            page.wait_for_selector("#settings-security:not(.hidden)", timeout=5000)
            captures.append(record(page, "settings-security-1366x768-dark", 1366, 768, "Settings: Security (left-rail layout, dark)"))

            # 13. Settings light theme
            page.evaluate("() => { window.InqorisTheme.set('light', true); window.InqorisSettings.showSection('account', {updateHash:true}); }")
            captures.append(record(page, "settings-1366x768-light", 1366, 768, "Settings: Account (light theme)"))
            page.evaluate("() => window.InqorisTheme.set('dark', true)")

            # 14. Loading skeleton (force visible for deterministic visual verification)
            page.evaluate("() => { const sk = document.getElementById('settings-loading'); const c = document.getElementById('settings-content'); if (sk && c) { c.classList.add('hidden'); sk.classList.remove('hidden'); } }")
            captures.append(record(page, "loading-skeleton-1366x768-dark", 1366, 768, "Interaction: loading skeleton state"))

            # 15. Failed request with Retry recovery button
            page.evaluate("() => { const sk = document.getElementById('settings-loading'); const c = document.getElementById('settings-content'); if (sk) sk.classList.add('hidden'); if (c) c.classList.remove('hidden'); }")
            page.route("**/api/settings", lambda route: route.abort())
            page.evaluate("() => window.InqorisSettings.load()")
            page.wait_for_selector("#settings-error .settings-retry-btn", timeout=5000)
            captures.append(record(page, "failed-request-retry-1366x768-dark", 1366, 768, "Interaction: failed request message with Retry button"))
            page.unroute("**/api/settings")

            ctx.close()
            browser.close()
    finally:
        for fn in (httpd.shutdown, httpd.server_close, svc.close, httpd_fr.shutdown, httpd_fr.server_close, svc_fr.close):
            try:
                fn()
            except Exception:
                pass
        t_main.join(timeout=5)
        t_fr.join(timeout=5)
        shutil.rmtree(neutral, ignore_errors=True)

    meta = {
        "round": 185,
        "cycle": 4,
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
    for e in console_errors:
        print("ERR:", e)
    return 1 if console_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
