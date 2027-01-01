"""Cycle 10: performance re-measurement, security/XSS regression, monochrome proof, and clean captures.

Writes:
- docs/evidence/design03/cycle10/perf_design03.json
- docs/evidence/design03/cycle10/CAPTURE_META.json
- Clean screenshots (no transient toasts) at 1366x768 and 1920x1080.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import re
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

os.environ.setdefault("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", "1")
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from chaosmind.collab.server import create_server  # noqa: E402

OUT_DIR = ROOT / "docs" / "evidence" / "design03" / "cycle10"
BASELINE_PATH = ROOT / "docs" / "evidence" / "design02" / "final" / "perf_final.json"
XSS_IMG = "<img src=x onerror=alert(1)>"
XSS_SVG = '"><svg onload=alert(1)>'


def api(base: str, method: str, path: str, body: dict | None = None, token: str | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else {}), dict(resp.headers)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        return exc.code, (json.loads(raw) if raw else {}), dict(exc.headers)


def pct(samples: list[float], p: float) -> float:
    ordered = sorted(samples)
    idx = max(0, min(len(ordered) - 1, math.ceil((p / 100.0) * len(ordered)) - 1))
    return ordered[idx]


def summarize(samples: list[float]) -> dict:
    return {
        "n": len(samples),
        "min": round(min(samples), 1),
        "median": round(statistics.median(samples), 1),
        "p95": round(pct(samples, 95), 1),
        "max": round(max(samples), 1),
        "samples": [round(x, 1) for x in samples],
    }


def sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def is_neutral_rgb(color: str, max_chroma: int = 12) -> bool:
    m = re.match(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", color or "")
    if not m:
        return True
    r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return (max(r, g, b) - min(r, g, b)) <= max_chroma


def clear_toasts(page) -> None:
    page.evaluate("() => { const r = document.getElementById('toast-region'); if (r) while (r.firstChild) r.removeChild(r.firstChild); }")
    page.wait_for_timeout(120)


def overflow_px(page) -> int:
    return int(page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)"))


def record(page, name: str, caption: str, vp: tuple[int, int]) -> dict:
    clear_toasts(page)
    page.wait_for_timeout(120)
    out = OUT_DIR / f"{name}.png"
    page.screenshot(path=str(out), full_page=False)
    ov = overflow_px(page)
    print(f"captured {out.name}: {vp[0]}x{vp[1]} overflow={ov}px sha={sha12(out)}")
    return {
        "file": f"docs/evidence/design03/cycle10/{out.name}",
        "caption": caption,
        "width": vp[0],
        "height": vp[1],
        "overflow_px": ov,
        "sha256_12": sha12(out),
    }


def byte_sizes() -> dict:
    files = ["styles.css", "tokens.css", "app.js", "settingsView.js", "shell.js", "palette.js", "opsView.js"]
    rows = {}
    tot_old = tot_new = 0
    for f in files:
        p = f"src/chaosmind/collab/static/{f}"
        old = len(subprocess.check_output(["git", "show", f"51f3e87:{p}"], cwd=str(ROOT)))
        new = (ROOT / p).stat().st_size
        tot_old += old
        tot_new += new
        rows[f] = {"cycle6_bytes": old, "cycle10_bytes": new, "diff_bytes": new - old, "pct": round((new - old) / old * 100, 1) if old else 0.0}
    rows["_total"] = {"cycle6_bytes": tot_old, "cycle10_bytes": tot_new, "diff_bytes": tot_new - tot_old, "pct": round((tot_new - tot_old) / tot_old * 100, 1)}
    return rows


def run_perf_mode_fresh_server(browser, theme: str, trials: int = 20) -> tuple[dict, dict, dict]:
    tmp = Path(tempfile.mkdtemp(prefix=f"d03-c10-perf-{theme}-"))
    db_path = tmp / "platform.db"
    httpd, svc = create_server(db_path=str(db_path), storage_dir=str(tmp / "uploads"), host="127.0.0.1", port=0)
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "UPDATE plans SET limits_json = ?",
        (json.dumps({"max_api_keys": 5, "api_keys": 5, "max_seats": 5, "seats": 5, "max_operations_per_month": 500, "operations_per_month": 500}),),
    )
    conn.commit()
    conn.close()
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        _, reg, _ = api(base, "POST", "/api/auth/register", {
            "username": "perfuser", "email": "perf@example.com", "display_name": "Perf User", "password": "Password123!",
        })
        tok = reg["token"]
        _, proj, _ = api(base, "POST", "/api/projects", {"name": "Perf Project", "visibility": "private"}, token=tok)
        for i in range(55):
            api(base, "POST", f"/api/projects/{proj['id']}/executions", {
                "domain": "software_debugging", "request": {}, "operation": "workflow.execution", "idempotency_key": f"c10-{theme}-{i}",
            }, token=tok)

        def timed_get(path: str) -> float:
            req = urllib.request.Request(base + path, headers={"Authorization": "Bearer " + tok})
            t0 = time.perf_counter()
            with urllib.request.urlopen(req, timeout=30) as resp:
                resp.read()
            return (time.perf_counter() - t0) * 1000.0

        timed_get("/api/operations")
        timed_get(f"/api/projects/{proj['id']}/executions?limit=50")
        ops_ms = [timed_get("/api/operations") for _ in range(trials)]
        exec_ms = [timed_get(f"/api/projects/{proj['id']}/executions?limit=50") for _ in range(trials)]
        metrics = run_perf_mode(browser, base, tok, proj["id"], theme, trials=trials)
        return metrics, summarize(ops_ms), summarize(exec_ms)
    finally:
        for fn in (httpd.shutdown, httpd.server_close, svc.close):
            try:
                fn()
            except Exception:
                pass
        thread.join(timeout=5)


def run_perf_mode(browser, base: str, token: str, proj_id: str, theme: str, trials: int = 20) -> dict:
    shell_load_ms: list[float] = []
    home_fmp_ms: list[float] = []
    start_to_live_ms: list[float] = []
    click_to_dom_ms: list[float] = []

    warm_ctx = browser.new_context(viewport={"width": 1366, "height": 768})
    warm_ctx.add_init_script(f"sessionStorage.setItem('chaosmind_platform_token', {json.dumps(token)}); localStorage.setItem('inqoris-theme', {json.dumps(theme)});")
    wp = warm_ctx.new_page()
    wp.goto(base + "/", wait_until="load")
    wp.wait_for_selector("#home-workspace:not(.hidden) .recent-row", timeout=15000)
    wp.wait_for_timeout(200)
    wp.close()
    warm_ctx.close()

    for trial in range(trials):
        ctx = browser.new_context(viewport={"width": 1366, "height": 768})
        ctx.add_init_script(f"sessionStorage.setItem('chaosmind_platform_token', {json.dumps(token)}); localStorage.setItem('inqoris-theme', {json.dumps(theme)});")
        page = ctx.new_page()
        page_errs: list[str] = []
        page.on("pageerror", lambda err: page_errs.append(f"pageerror: {err}"))
        page.on("console", lambda m: page_errs.append(f"console: {m.text}") if m.type == "error" else None)
        try:
            t0 = time.perf_counter()
            page.goto(base + "/", wait_until="load")
            shell_load_ms.append((time.perf_counter() - t0) * 1000.0)
            page.wait_for_selector("#home-workspace:not(.hidden) .recent-row", timeout=15000)
            home_fmp_ms.append((time.perf_counter() - t0) * 1000.0)

            t_click = time.perf_counter()
            page.click('.sidebar .nav-item[data-view="operations"]:not([data-preset-operation])')
            page.wait_for_selector("#view-operations:not(.hidden)", timeout=15000)
            click_to_dom_ms.append((time.perf_counter() - t_click) * 1000.0)
            page.wait_for_selector(".ops-row-v3", timeout=15000)

            page.evaluate(f"() => window.InqorisOps.openWorkspace('workflow.execution', {json.dumps(proj_id)})")
            page.wait_for_selector("#view-operation:not(.hidden)", timeout=15000)
            page.wait_for_function("() => document.getElementById('operation-project').value !== ''", timeout=15000)
            t_run = time.perf_counter()
            page.click("#operation-run")
            page.wait_for_selector("#operation-live .live-status-row .badge", timeout=15000)
            start_to_live_ms.append((time.perf_counter() - t_run) * 1000.0)
        except Exception as exc:
            print(f"PERF_FAIL theme={theme} trial={trial} url={page.url} errs={page_errs} exc={exc}", flush=True)
            raise
        finally:
            page.close()
            ctx.close()

    return {
        "shell_load_ms": summarize(shell_load_ms),
        "home_first_paint_ms": summarize(home_fmp_ms),
        "start_a_run_ms": summarize(start_to_live_ms),
        "click_to_dom_ms": summarize(click_to_dom_ms),
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="d03-c10-"))
    workspace = tmp / "workspace"
    proj_dir = workspace / "xssproj"
    proj_dir.mkdir(parents=True)
    # Real Python file whose syntax error line contains XSS payload
    (proj_dir / "xss_check.py").write_text(f'msg = "{XSS_SVG}"\nif True\n    pass\n', encoding="utf-8")

    os.environ["CHAOSMIND_ANALYSIS_ROOT"] = str(workspace)
    db_path = tmp / "platform.db"
    httpd, svc = create_server(db_path=str(db_path), storage_dir=str(tmp / "uploads"), host="127.0.0.1", port=0)
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "UPDATE plans SET limits_json = ?",
        (json.dumps({"max_api_keys": 5, "api_keys": 5, "max_seats": 5, "seats": 5, "max_operations_per_month": 500, "operations_per_month": 500}),),
    )
    conn.commit()
    conn.close()
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    console_errors: list[str] = []
    captures: list[dict] = []
    baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))

    try:
        # ---------- Security: unauthenticated 401, cross-user isolation, sentinel preservation, CSP ----------
        sec: dict = {}
        s_get_unauth, _, h_root = api(base, "GET", "/api/settings")
        s_post_unauth, _, _ = api(base, "POST", "/api/settings/appearance", {"theme": "dark"})
        req_html = urllib.request.urlopen(base + "/", timeout=15)
        html_body = req_html.read().decode("utf-8")
        html_headers = dict(req_html.headers)
        sec["csp"] = html_headers.get("Content-Security-Policy") or html_headers.get("content-security-policy") or ""
        sec["x_content_type_options"] = html_headers.get("X-Content-Type-Options") or html_headers.get("x-content-type-options") or ""
        sec["unauth_get_settings"] = s_get_unauth
        sec["unauth_post_appearance"] = s_post_unauth

        _, reg_a, _ = api(base, "POST", "/api/auth/register", {
            "username": "usera10", "email": "usera10@example.com", "display_name": "Jordan Lee", "password": "Password123!",
        })
        tok_a = reg_a["token"]
        uid_a = reg_a["user"]["id"]
        _, reg_b, _ = api(base, "POST", "/api/auth/register", {
            "username": "userb10", "email": "userb10@example.com", "display_name": "Alex Kim", "password": "Password123!",
        })
        tok_b = reg_b["token"]

        # Ensure user_preferences table exists via /api/settings, then seed a non-appearance sentinel for User A
        api(base, "GET", "/api/settings", token=tok_a)
        conn = sqlite3.connect(str(db_path))
        conn.execute("INSERT OR REPLACE INTO user_preferences (user_id, key, value, updated_at) VALUES (?, 'sentinel_key', 'keep-me', '2027-01-01T00:00:00Z')", (uid_a,))
        conn.commit()
        conn.close()

        # Malformed mixed write rejected with 400 and no partial write
        s_bad, _, _ = api(base, "POST", "/api/settings/appearance", {"theme": "dark", "density": "huge"}, token=tok_a)
        _, set_a_after_bad, _ = api(base, "GET", "/api/settings", token=tok_a)
        # Valid write by A updates only the 4 appearance keys and preserves sentinel
        s_ok_a, _, _ = api(base, "POST", "/api/settings/appearance", {"theme": "dark", "text_size": "large", "density": "compact", "reduce_motion": True}, token=tok_a)
        _, set_a, _ = api(base, "GET", "/api/settings", token=tok_a)
        # User B reads only own prefs and cannot overwrite A's prefs (even sending user_id=uid_a)
        _, set_b_before, _ = api(base, "GET", "/api/settings", token=tok_b)
        api(base, "POST", "/api/settings/appearance", {"theme": "light", "user_id": uid_a}, token=tok_b)
        _, set_a_after_b, _ = api(base, "GET", "/api/settings", token=tok_a)
        # Reset A back to light/standard/comfortable/off for captures & perf
        api(base, "POST", "/api/settings/appearance", {"theme": "light", "text_size": "standard", "density": "comfortable", "reduce_motion": False}, token=tok_a)

        sec["malformed_status"] = s_bad
        sec["malformed_no_partial_write"] = ("theme" not in set_a_after_bad.get("preferences", {}))
        sec["appearance_write_status"] = s_ok_a
        sec["sentinel_preserved"] = (set_a.get("preferences", {}).get("sentinel_key") == "keep-me")
        sec["user_b_isolated_read"] = ("theme" not in set_b_before.get("preferences", {}))
        sec["user_b_cannot_modify_a"] = (set_a_after_b.get("preferences", {}).get("theme") == "dark")
        sec["no_secret_in_html"] = all(tok not in html_body for tok in (tok_a, tok_b, "Password123!"))

        # Seed project with XSS name + real diagnostics execution + 55 workflow executions (matching DESIGN-02 perf baseline!)
        _, proj_xss, _ = api(base, "POST", "/api/projects", {
            "name": f"{XSS_IMG} Checkout",
            "description": f"XSS check {XSS_SVG}",
            "visibility": "private",
        }, token=tok_a)
        _, ex_diag, _ = api(base, "POST", f"/api/projects/{proj_xss['id']}/executions", {
            "domain": "software_debugging",
            "operation": "project.diagnostics",
            "request": {"root": str(proj_dir)},
            "idempotency_key": "d03-c10-xss-diag",
        }, token=tok_a)
        api(base, "POST", f"/api/executions/{ex_diag['id']}/run", {}, token=tok_a)

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)

            # ---------- Performance (20 trials light + 20 trials dark, each on a fresh server) ----------
            perf_light, ops_summary, exec_summary = run_perf_mode_fresh_server(browser, "light", trials=20)
            perf_dark, _, _ = run_perf_mode_fresh_server(browser, "dark", trials=20)

            # ---------- Extra 10-trial medians ----------
            ctx_e = browser.new_context(viewport={"width": 1366, "height": 768})
            ctx_e.add_init_script(f"sessionStorage.setItem('chaosmind_platform_token', {json.dumps(tok_a)});")
            pe = ctx_e.new_page()
            pe.goto(base + "/", wait_until="load")
            pe.wait_for_selector("#home-workspace:not(.hidden)", timeout=15000)

            settings_paint, ops_paint, result_paint = [], [], []
            theme_ms, text_ms, dens_ms, motion_ms = [], [], [], []
            for i in range(10):
                t0 = time.perf_counter()
                pe.goto(base + "/settings#appearance", wait_until="load")
                pe.wait_for_selector("#settings-appearance:not(.hidden) [data-theme-tile='light']", timeout=15000)
                settings_paint.append((time.perf_counter() - t0) * 1000.0)

                t0 = time.perf_counter()
                pe.click('.sidebar .nav-item[data-view="operations"]:not([data-preset-operation])')
                pe.wait_for_selector("#view-operations:not(.hidden) .ops-row-v3", timeout=15000)
                ops_paint.append((time.perf_counter() - t0) * 1000.0)

                t0 = time.perf_counter()
                pe.evaluate("(id) => window.InqorisOps.openResult(id)", ex_diag["id"])
                pe.wait_for_selector("#view-result:not(.hidden) .rv6-card-head", timeout=15000)
                result_paint.append((time.perf_counter() - t0) * 1000.0)

                t0 = time.perf_counter()
                pe.evaluate("(t) => window.InqorisTheme.set(t, false)", "dark" if i % 2 == 0 else "light")
                theme_ms.append((time.perf_counter() - t0) * 1000.0)

                t0 = time.perf_counter()
                pe.evaluate("(v) => window.InqorisTheme.setTextSize(v, false)", "large" if i % 2 == 0 else "standard")
                text_ms.append((time.perf_counter() - t0) * 1000.0)

                t0 = time.perf_counter()
                pe.evaluate("(v) => window.InqorisTheme.setDensity(v, false)", "compact" if i % 2 == 0 else "comfortable")
                dens_ms.append((time.perf_counter() - t0) * 1000.0)

                t0 = time.perf_counter()
                pe.evaluate("(v) => window.InqorisTheme.setReduceMotion(v, false)", (i % 2 == 0))
                motion_ms.append((time.perf_counter() - t0) * 1000.0)

            pe.close()
            ctx_e.close()

            # ---------- XSS, Monochrome Correction 3, and Clean Captures ----------
            ctx = browser.new_context(viewport={"width": 1366, "height": 768}, color_scheme="light")
            page = ctx.new_page()
            alerts: list[str] = []
            page.on("dialog", lambda d: (alerts.append(d.message), d.dismiss()))
            page.on("pageerror", lambda err: console_errors.append(f"pageerror: {err}"))
            page.on("console", lambda m: console_errors.append(f"console: {m.text}") if m.type == "error" else None)

            page.goto(base + "/", wait_until="networkidle")
            page.fill('#login-form input[name="identifier"]', "usera10")
            page.fill('#login-form input[name="password"]', "Password123!")
            page.click("#login-submit")
            page.wait_for_selector("#home-workspace", timeout=15000)
            page.wait_for_timeout(200)

            # XSS check across Home, Projects, Operations, Result (all 3 tabs), Split view
            xss_evidence: dict = {}
            for label, action in (
                ("home", lambda: None),
                ("projects", lambda: (page.click('.sidebar .nav-item[data-view="projects"]'), page.wait_for_selector("#view-projects:not(.hidden)", timeout=10000))),
                ("operations", lambda: (page.click('.sidebar .nav-item[data-view="operations"]:not([data-preset-operation])'), page.wait_for_selector("#view-operations:not(.hidden)", timeout=10000))),
                ("result_findings", lambda: (page.evaluate("(id) => window.InqorisOps.openResult(id)", ex_diag["id"]), page.wait_for_selector("#view-result:not(.hidden) .rv6-card-head", timeout=10000))),
                ("result_evidence", lambda: page.click('[data-result-tab="evidence"]')),
                ("result_raw_json", lambda: page.click('[data-result-tab="raw"]')),
                ("split_view", lambda: (page.evaluate("(a) => window.InqorisApp.openSplitView({projectId: a.p, executionId: a.e})", {"p": proj_xss["id"], "e": ex_diag["id"]}), page.wait_for_selector("#view-split:not(.hidden)", timeout=10000))),
            ):
                action()
                page.wait_for_timeout(160)
                dom_check = page.evaluate("""() => ({
                  imgOnerror: document.querySelectorAll('img[onerror]').length,
                  svgOnload: document.querySelectorAll('svg[onload]').length,
                  rawTextHasPayload: (document.querySelector('.rv6-raw') ? document.querySelector('.rv6-raw').textContent.includes('onload=alert') : null),
                  rawChildElements: (document.querySelector('.rv6-raw') ? document.querySelector('.rv6-raw').children.length : null)
                })""")
                xss_evidence[label] = dom_check

            sec["xss_alerts_fired"] = len(alerts)
            sec["xss_dom"] = xss_evidence
            sec["xss_all_inert"] = (len(alerts) == 0 and all(v["imgOnerror"] == 0 and v["svgOnload"] == 0 for v in xss_evidence.values()) and xss_evidence["result_raw_json"]["rawChildElements"] == 0)

            # Capture Result view with XSS payload rendered inert (back on Findings tab)
            page.evaluate("(id) => window.InqorisOps.openResult(id)", ex_diag["id"])
            page.wait_for_selector("#view-result:not(.hidden)", timeout=10000)
            page.click('[data-result-tab="findings"]')
            page.wait_for_selector("#view-result:not(.hidden) .rv6-card-head", timeout=10000)
            page.wait_for_timeout(180)
            captures.append(record(page, "result-xss-inert-1366",
                                   "Result view rendering XSS payloads as inert text, 1366x768", (1366, 768)))

            # Account tab showing new monochrome primary button (Save profile)
            page.click('.sidebar a.nav-item[href="/settings"]')
            page.wait_for_selector("#view-settings:not(.hidden)", timeout=15000)
            page.evaluate("() => window.InqorisSettings.showSection('account', {updateHash: true})")
            page.wait_for_selector('[data-settings-tab="account"].active', timeout=10000)
            page.wait_for_timeout(180)
            btn_light = page.evaluate("""() => {
              const b = document.getElementById('save_profile');
              const cs = getComputedStyle(b);
              return {bg: cs.backgroundColor, color: cs.color, border: cs.borderColor};
            }""")
            captures.append(record(page, "account-primary-button-1366",
                                   "Settings / Account with monochrome #252525 primary Save profile button, 1366x768", (1366, 768)))

            # Focused primary button showing 2px monochrome ring on dark fill
            page.focus("#save_profile")
            page.keyboard.press("Tab")
            page.keyboard.press("Shift+Tab")
            page.wait_for_timeout(120)
            btn_focus = page.evaluate("""() => {
              const b = document.getElementById('save_profile');
              const cs = getComputedStyle(b);
              return {outlineWidth: cs.outlineWidth, outlineStyle: cs.outlineStyle, outlineColor: cs.outlineColor, outlineOffset: cs.outlineOffset, boxShadow: cs.boxShadow};
            }""")
            captures.append(record(page, "focused-primary-button-1366",
                                   "Focused monochrome primary button showing 2px #252525 ring with box-shadow none, 1366x768", (1366, 768)))

            # General tab showing monochrome buttons
            page.evaluate("() => window.InqorisSettings.showSection('general', {updateHash: true})")
            page.wait_for_selector('[data-settings-tab="general"].active', timeout=10000)
            page.wait_for_timeout(180)
            captures.append(record(page, "general-buttons-1366",
                                   "Settings / General showing monochrome primary and secondary buttons, 1366x768", (1366, 768)))

            # 1920x1080 Account tab verification
            page.set_viewport_size({"width": 1920, "height": 1080})
            page.evaluate("() => window.InqorisSettings.showSection('account', {updateHash: true})")
            page.wait_for_timeout(180)
            captures.append(record(page, "account-primary-button-1920",
                                   "Settings / Account with monochrome primary button, 1920x1080", (1920, 1080)))
            page.set_viewport_size({"width": 1366, "height": 768})

            # Audit all visible buttons, tabs, badges and rows for hue tint
            page.evaluate("() => window.InqorisSettings.showSection('account', {updateHash: true})")
            page.wait_for_timeout(120)
            hue_audit = page.evaluate("""() => {
              const skip = (el) => el.closest('.btn-danger, .badge-success, .badge-warning, .badge-error, .rv6-status-dot, .status-dot, .health-dot');
              const els = document.querySelectorAll('button, .btn, [role="tab"], .badge, .recent-row, .ops-row-v3, .project-list-row');
              const tinted = [];
              for (const el of els) {
                if (el.offsetParent === null || skip(el)) continue;
                const bg = getComputedStyle(el).backgroundColor;
                const m = bg.match(/rgba?\\(\\s*(\\d+)\\s*,\\s*(\\d+)\\s*,\\s*(\\d+)/);
                if (!m) continue;
                const [r, g, b] = [Number(m[1]), Number(m[2]), Number(m[3])];
                if (Math.max(r, g, b) - Math.min(r, g, b) > 12) {
                  tinted.push({tag: el.tagName, id: el.id || '', cls: el.className || '', bg});
                }
              }
              return tinted;
            }""")

            # Dark mode: Settings & Home captures + dark primary button colors
            page.evaluate("() => window.InqorisSettings.showSection('account', {updateHash: true})")
            page.evaluate("() => window.InqorisTheme.set('dark', false)")
            page.wait_for_timeout(180)
            btn_dark = page.evaluate("""() => {
              const b = document.getElementById('save_profile');
              const cs = getComputedStyle(b);
              return {bg: cs.backgroundColor, color: cs.color};
            }""")
            page.evaluate("() => window.InqorisSettings.showSection('appearance', {updateHash: true})")
            page.wait_for_timeout(180)
            captures.append(record(page, "settings-dark-1366",
                                   "Settings / Appearance in dark theme, 1366x768", (1366, 768)))

            page.click('.sidebar .nav-item[data-view="discover"]')
            page.wait_for_selector("#home-workspace", timeout=15000)
            page.wait_for_timeout(200)
            captures.append(record(page, "home-dark-1366",
                                   "Home workspace in dark theme, 1366x768", (1366, 768)))

            ctx.close()
            browser.close()

        sizes = byte_sizes()
        deltas = {
            "shell_load_ms_pct": round((perf_light["shell_load_ms"]["median"] - baseline["shell_load_ms"]["median"]) / baseline["shell_load_ms"]["median"] * 100, 1),
            "home_first_paint_ms_pct": round((perf_light["home_first_paint_ms"]["median"] - baseline["home_first_paint_ms"]["median"]) / baseline["home_first_paint_ms"]["median"] * 100, 1),
            "start_a_run_ms_pct": round((perf_light["start_a_run_ms"]["median"] - baseline["start_a_run_ms"]["median"]) / baseline["start_a_run_ms"]["median"] * 100, 1),
            "click_to_dom_ms_pct": round((perf_light["click_to_dom_ms"]["median"] - 13.4) / 13.4 * 100, 1),
        }
        perf_out = {
            "label": "design03-cycle10-light",
            "trials": 20,
            "env": {
                "os": platform.platform(),
                "python": platform.python_version(),
                "cpu": platform.processor(),
                "cpus": os.cpu_count(),
                "viewport": "1366x768",
                "seeded_executions": 55,
            },
            "shell_load_ms": perf_light["shell_load_ms"],
            "home_first_paint_ms": perf_light["home_first_paint_ms"],
            "start_a_run_ms": perf_light["start_a_run_ms"],
            "click_to_dom_ms": perf_light["click_to_dom_ms"],
            "api_operations_ms": ops_summary,
            "api_executions_ms": exec_summary,
            "dark_mode_20_trials": perf_dark,
            "extra_10_trials": {
                "settings_appearance_paint_ms": summarize(settings_paint),
                "operations_catalogue_paint_ms": summarize(ops_paint),
                "result_view_paint_ms": summarize(result_paint),
                "pref_theme_switch_ms": summarize(theme_ms),
                "pref_text_size_ms": summarize(text_ms),
                "pref_density_ms": summarize(dens_ms),
                "pref_reduce_motion_ms": summarize(motion_ms),
            },
            "baseline_design02_medians": {
                "shell_load_ms": baseline["shell_load_ms"]["median"],
                "home_first_paint_ms": baseline["home_first_paint_ms"]["median"],
                "start_a_run_ms": baseline["start_a_run_ms"]["median"],
                "start_a_run_p95_ms": baseline["start_a_run_ms"]["p95"],
                "click_to_dom_ms": 13.4,
            },
            "deltas_vs_baseline_pct": deltas,
            "byte_sizes_vs_cycle6": sizes,
        }
        (OUT_DIR / "perf_design03.json").write_text(json.dumps(perf_out, indent=2), encoding="utf-8")

        meta = {
            "round": 195,
            "cycle": "DESIGN-03 Cycle 10",
            "mission": "INQORIS DESIGN-03",
            "console_errors": len(console_errors),
            "console_error_messages": console_errors,
            "checks": {
                "correction3": {
                    "btn_primary_light": btn_light,
                    "btn_primary_dark": btn_dark,
                    "btn_primary_focus": btn_focus,
                    "hue_tinted_elements": hue_audit,
                    "all_monochrome": (len(hue_audit) == 0 and is_neutral_rgb(btn_light["bg"]) and is_neutral_rgb(btn_dark["bg"])),
                    "box_shadow_none": (btn_focus["boxShadow"] == "none"),
                },
                "security": sec,
                "perf_deltas_pct": deltas,
                "byte_sizes_total_pct": sizes["_total"]["pct"],
            },
            "screenshots": captures,
        }
        (OUT_DIR / "CAPTURE_META.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        print(f"CONSOLE_ERRORS={len(console_errors)}")
        print("CORR3_MONOCHROME=", meta["checks"]["correction3"]["all_monochrome"], "TINTED=", hue_audit)
        print("XSS_ALL_INERT=", sec["xss_all_inert"], "ALERTS=", sec["xss_alerts_fired"])
        print("DELTAS_PCT=", deltas)
        print("PERF_LIGHT=", {k: (v["median"], v["p95"]) for k, v in perf_light.items()})
        print("PERF_DARK=", {k: (v["median"], v["p95"]) for k, v in perf_dark.items()})
        return 1 if console_errors else 0
    finally:
        for fn in (httpd.shutdown, httpd.server_close, svc.close):
            try:
                fn()
            except Exception:
                pass
        thread.join(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
