"""Round 181 Part 1: Capture redesigned auth surfaces in dark/light/desktop/mobile.

Saves PNGs and CAPTURE_META.json under docs/evidence/design01/cycle9/auth/.
Verifies exact viewport dimensions, unique image hashes, and zero horizontal overflow.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

OUT_DIR = ROOT / "docs" / "evidence" / "design01" / "cycle9" / "auth"
DATA_DIR = ROOT / "scratchpad" / "design01_cycle9_auth_data"

VIEWPORTS = [
    ("1366x768", 1366, 768, "dark"),
    ("1366x768", 1366, 768, "light"),
    ("1920x1080", 1920, 1080, "dark"),
    ("390x844", 390, 844, "dark"),
]


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _png_size(path: Path) -> tuple[int, int]:
    raw = path.read_bytes()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n", f"Not a PNG: {path}"
    return int.from_bytes(raw[16:20], "big"), int.from_bytes(raw[20:24], "big")


def main() -> None:
    from chaosmind.collab.server import create_server
    from playwright.sync_api import sync_playwright

    if DATA_DIR.exists():
        shutil.rmtree(DATA_DIR)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_DIR.glob("*.png"):
        old.unlink()

    httpd, svc = create_server(
        db_path=str(DATA_DIR / "platform.db"),
        storage_dir=str(DATA_DIR / "uploads"),
        host="127.0.0.1",
        port=0,
    )
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    records = []
    seen_hashes: dict[str, str] = {}

    def record(page, name: str, vp_label: str, w: int, h: int, theme: str, state_desc: str, checks: dict) -> None:
        page.wait_for_timeout(120)
        overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        if overflow > 0:
            raise RuntimeError(f"Horizontal overflow on {name}: {overflow}px")
        filename = f"{name}-{vp_label}-{theme}.png"
        path = OUT_DIR / filename
        page.screenshot(path=str(path), full_page=False)
        pw, ph = _png_size(path)
        if (pw, ph) != (w, h):
            raise RuntimeError(f"Wrong PNG size for {filename}: {(pw, ph)} != {(w, h)}")
        digest = _file_sha256(path)
        if digest in seen_hashes:
            raise RuntimeError(f"Duplicate PNG hash: {filename} matches {seen_hashes[digest]}")
        seen_hashes[digest] = filename
        records.append({
            "file": filename,
            "surface": name,
            "viewport": vp_label,
            "width": pw,
            "height": ph,
            "theme": theme,
            "state": state_desc,
            "horizontal_overflow_px": overflow,
            "sha256": digest,
            "checks": checks,
        })

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            # Capture compact first-run setup state on the empty DB first.
            fr_ctx = browser.new_context(viewport={"width": 1366, "height": 768})
            fr_ctx.add_init_script("localStorage.setItem('inqoris-theme', 'dark');")
            fr_page = fr_ctx.new_page()
            fr_page.goto(base + "/", wait_until="networkidle")
            fr_page.wait_for_selector("#first-run-panel:not(.hidden)", timeout=10000)
            record(fr_page, "auth-first-run", "1366x768", 1366, 768, "dark", "First-run owner setup banner above redesigned Sign in card", {"firstRunVisible": True})
            # Register one baseline account via UI so all 4 theme/viewport passes compare identical auth screens.
            fr_page.click('[data-auth-tab="register"]')
            fr_page.fill('#register-form input[name="username"]', "previewowner")
            fr_page.fill('#register-form input[name="email"]', "previewowner@example.com")
            fr_page.fill('#register-form input[name="display_name"]', "Preview Owner")
            fr_page.fill('#register-form input[name="password"]', "Password123!")
            fr_page.click("#register-submit")
            fr_page.wait_for_selector("#verify-email-continue:not(.hidden)", timeout=10000)
            fr_ctx.close()

            reg_counter = 0
            for vp_label, w, h, theme in VIEWPORTS:
                ctx = browser.new_context(viewport={"width": w, "height": h})
                ctx.add_init_script(f"localStorage.setItem('inqoris-theme', {json.dumps(theme)});")
                page = ctx.new_page()
                page.goto(base + "/", wait_until="networkidle")
                page.wait_for_selector("#auth-panel:not(.hidden)", timeout=10000)

                # 1. Sign in
                visible = page.evaluate("""() => ({
                    login: !document.getElementById('login-form').classList.contains('hidden'),
                    register: !document.getElementById('register-form').classList.contains('hidden'),
                    reset: !document.getElementById('reset-password-form').classList.contains('hidden'),
                    verify: !document.getElementById('verify-email-form').classList.contains('hidden'),
                    mfa: !document.getElementById('mfa-login-form').classList.contains('hidden'),
                    tabs: !document.getElementById('auth-mode-tabs').classList.contains('hidden'),
                    theme: document.documentElement.getAttribute('data-theme')
                })""")
                assert visible["login"] and not visible["register"] and not visible["reset"] and not visible["verify"], visible
                record(page, "auth-signin", vp_label, w, h, theme, "Default Sign in tab", visible)

                # 2. Create account
                page.click('[data-auth-tab="register"]')
                page.wait_for_selector("#register-form:not(.hidden)")
                reg_checks = page.evaluate("""() => ({
                    register: !document.getElementById('register-form').classList.contains('hidden'),
                    loginHidden: document.getElementById('login-form').classList.contains('hidden')
                })""")
                assert reg_checks["register"] and reg_checks["loginHidden"], reg_checks
                record(page, "auth-register", vp_label, w, h, theme, "Create account tab", reg_checks)

                # 3. Reset password
                page.click('[data-auth-tab="reset"]')
                page.wait_for_selector("#reset-password-form:not(.hidden)")
                reset_checks = page.evaluate("""() => ({
                    reset: !document.getElementById('reset-password-form').classList.contains('hidden'),
                    registerHidden: document.getElementById('register-form').classList.contains('hidden')
                })""")
                assert reset_checks["reset"] and reset_checks["registerHidden"], reset_checks
                record(page, "auth-reset", vp_label, w, h, theme, "Reset password tab", reset_checks)

                # 4. Verify your email with a code (opened from Sign in link)
                page.click('[data-auth-tab="login"]')
                page.click("#open-verify-email-link")
                page.wait_for_selector("#verify-email-form:not(.hidden)")
                vcode_checks = page.evaluate("""() => ({
                    verify: !document.getElementById('verify-email-form').classList.contains('hidden'),
                    tabsHidden: document.getElementById('auth-mode-tabs').classList.contains('hidden'),
                    continueHidden: document.getElementById('verify-email-continue').classList.contains('hidden')
                })""")
                assert vcode_checks["verify"] and vcode_checks["tabsHidden"] and vcode_checks["continueHidden"], vcode_checks
                record(page, "auth-verify-code", vp_label, w, h, theme, "Verify email with a code (no pending session)", vcode_checks)

                # 5. Verify email right after real account creation (pending session -> Continue button visible)
                reg_counter += 1
                page.click("#verify-email-cancel")
                page.click('[data-auth-tab="register"]')
                page.fill('#register-form input[name="username"]', f"authuser{reg_counter}")
                page.fill('#register-form input[name="email"]', f"authuser{reg_counter}@example.com")
                page.fill('#register-form input[name="display_name"]', f"Auth User {reg_counter}")
                page.fill('#register-form input[name="password"]', "Password123!")
                page.click("#register-submit")
                page.wait_for_selector("#verify-email-continue:not(.hidden)", timeout=10000)
                vafter_checks = page.evaluate("""() => ({
                    verify: !document.getElementById('verify-email-form').classList.contains('hidden'),
                    continueVisible: !document.getElementById('verify-email-continue').classList.contains('hidden'),
                    tabsHidden: document.getElementById('auth-mode-tabs').classList.contains('hidden')
                })""")
                assert vafter_checks["verify"] and vafter_checks["continueVisible"], vafter_checks
                record(page, "auth-verify-after-register", vp_label, w, h, theme, "Verify email after real signup with Continue to workspace", vafter_checks)

                # 6. Extra error state proof at 1366x768 dark
                if vp_label == "1366x768" and theme == "dark":
                    page.click("#verify-email-cancel")
                    page.fill('#login-form input[name="identifier"]', f"authuser{reg_counter}")
                    page.fill('#login-form input[name="password"]', "WrongPassword99!")
                    page.click("#login-submit")
                    page.wait_for_function("() => document.getElementById('login-error').textContent.trim().length > 0", timeout=10000)
                    err_text = page.evaluate("() => document.getElementById('login-error').textContent.trim()")
                    record(page, "auth-signin-error", vp_label, w, h, theme, "Sign in inline error state", {"error_text": err_text})

                ctx.close()
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)
        svc.close()

    meta = {
        "round": 181,
        "cycle": 9,
        "surface_group": "auth",
        "count": len(records),
        "unique_hashes": len(seen_hashes),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "captures": records,
    }
    (OUT_DIR / "CAPTURE_META.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"auth captures: {len(records)} unique PNGs in {OUT_DIR}")


if __name__ == "__main__":
    main()
