"""Round 177 / INQORIS-CRISP-DESIGN-01 Cycle 6: capture public website and defect proofs.

Serves site/ locally on an ephemeral loopback port (no external requests) and captures:
- All 7 site pages at 1366x768 in light and dark
- Home (index.html) at 1920x1080 and 2560x1440 in light and dark
- All 7 site pages at 390x844 (mobile) in light, asserting zero horizontal overflow
- Keyboard focus state on the site navigation at 1366x768 light
- WCAG AA contrast, heading order, image alt, em-dash and external-script checks

Also starts the real local INQORIS server on an isolated database (scratchpad/design01_cycle6_data)
to capture fresh proof screenshots of the four Round 176 defect fixes:
- settings-plan (deduplicated limits, $0 per month, plain billing wording)
- command-palette-open (scroll area with bottom fade and padding)
- operation-diagnostics-report (plain placeholder with monospace textarea)

Writes PNGs to docs/evidence/design01/cycle6/ and CAPTURE_META.json.
"""

from __future__ import annotations

import functools
import http.server
import hashlib
import json
import os
import re
import shutil
import socketserver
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

SITE_DIR = os.path.join(ROOT, "site")
EVIDENCE = os.path.join(ROOT, "docs", "evidence", "design01", "cycle6")
SCRATCH = os.path.join(ROOT, "scratchpad")
ISOLATED = os.path.join(SCRATCH, "design01_cycle6_data")
USER = "demo"
PASSWORD = "Password123!"

os.environ.setdefault("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", "1")

from playwright.sync_api import sync_playwright  # noqa: E402

from chaosmind.collab.server import create_server  # noqa: E402

SITE_PAGES = [
    "index.html",
    "download.html",
    "install.html",
    "docs.html",
    "security.html",
    "privacy.html",
    "feedback.html",
]

META: dict = {"screenshots": [], "checks": {}}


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


def record_shot(page, name: str, width: int, theme: str, note: str, state=None, wait_ms: int = 250):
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
    if width in (390, 1024) and overflow > 0:
        raise RuntimeError(f"horizontal overflow at {width} for {name}: {overflow}px")
    return overflow


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):  # noqa: A002
        return


class _ReuseServer(socketserver.TCPServer):
    allow_reuse_address = True


def start_site_server():
    handler = functools.partial(_QuietHandler, directory=SITE_DIR)
    httpd = _ReuseServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def parse_rgb(css_color: str) -> tuple[float, float, float]:
    nums = re.findall(r"[\d.]+", css_color)
    return float(nums[0]), float(nums[1]), float(nums[2])


def rel_lum(rgb: tuple[float, float, float]) -> float:
    def ch(v: float) -> float:
        s = v / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast_ratio(c1: str, c2: str) -> float:
    l1 = rel_lum(parse_rgb(c1))
    l2 = rel_lum(parse_rgb(c2))
    hi, lo = max(l1, l2), min(l1, l2)
    return round((hi + 0.05) / (lo + 0.05), 2)


def capture_site(browser, site_base: str):
    external_requests: list[str] = []

    def track_requests(page):
        def on_req(req):
            if req.url.startswith(("http://", "https://")) and not req.url.startswith(site_base):
                external_requests.append(req.url)
        page.on("request", on_req)

    # All 7 pages at 1366x768 light and dark + DOM quality checks
    for theme in ("light", "dark"):
        ctx = browser.new_context(viewport={"width": 1366, "height": 768})
        page = ctx.new_page()
        track_requests(page)
        for filename in SITE_PAGES:
            slug = filename.replace(".html", "")
            page.goto(f"{site_base}/{filename}?theme={theme}")
            page.wait_for_load_state("networkidle")
            audit = page.evaluate("""() => {
                const body = document.body;
                const card = document.querySelector('.card');
                const lead = document.querySelector('.lead') || document.querySelector('.meta');
                const btn = document.querySelector('.btn-primary');
                const link = document.querySelector('main a:not(.btn)');
                const headings = Array.from(document.querySelectorAll('h1, h2, h3, h4, h5, h6')).map(h => parseInt(h.tagName[1], 10));
                let headingOrderOk = true;
                for (let i = 1; i < headings.length; i++) {
                    if (headings[i] > headings[i - 1] + 1) headingOrderOk = false;
                }
                const imgs = Array.from(document.querySelectorAll('img')).map(i => (i.getAttribute('alt') || '').trim());
                const emDash = document.body.innerText.includes('\\u2014');
                return {
                    h1Count: document.querySelectorAll('h1').length,
                    headingOrderOk,
                    imgCount: imgs.length,
                    allImgsHaveAlt: imgs.every(a => a.length > 0),
                    emDash,
                    hasHeader: !!document.querySelector('header.site-header'),
                    hasFooter: !!document.querySelector('footer.site-footer'),
                    bodyFg: getComputedStyle(body).color,
                    bodyBg: getComputedStyle(body).backgroundColor,
                    cardBg: card ? getComputedStyle(card).backgroundColor : getComputedStyle(body).backgroundColor,
                    mutedFg: lead ? getComputedStyle(lead).color : getComputedStyle(body).color,
                    btnFg: btn ? getComputedStyle(btn).color : null,
                    btnBg: btn ? getComputedStyle(btn).backgroundColor : null,
                    linkFg: link ? getComputedStyle(link).color : null,
                };
            }""")
            if audit["h1Count"] != 1 or not audit["headingOrderOk"]:
                raise RuntimeError(f"heading order issue on {filename}: {audit}")
            if not audit["allImgsHaveAlt"]:
                raise RuntimeError(f"missing alt text on {filename}")
            if audit["emDash"]:
                raise RuntimeError(f"em dash found on {filename}")
            c_body = contrast_ratio(audit["bodyFg"], audit["bodyBg"])
            c_muted = contrast_ratio(audit["mutedFg"], audit["cardBg"])
            c_btn = contrast_ratio(audit["btnFg"], audit["btnBg"]) if audit["btnFg"] else None
            c_link = contrast_ratio(audit["linkFg"], audit["cardBg"]) if audit["linkFg"] else None
            if c_body < 4.5 or c_muted < 4.5 or (c_btn and c_btn < 4.5) or (c_link and c_link < 4.5):
                raise RuntimeError(f"contrast below WCAG AA on {filename} ({theme}): body={c_body}, muted={c_muted}, btn={c_btn}, link={c_link}")
            if filename == "index.html":
                META["checks"][f"site_contrast_{theme}"] = {
                    "body_on_bg": c_body,
                    "muted_on_card": c_muted,
                    "primary_btn": c_btn,
                    "link_on_card": c_link,
                }
            record_shot(
                page,
                f"site-{slug}",
                1366,
                theme,
                f"Public site {filename} at 1366x768 {theme}",
                state={"contrast_body": c_body, "contrast_muted": c_muted, "heading_order_ok": True},
            )
        page.close()
        ctx.close()

    # Home at 1920x1080 and 2560x1440 in light and dark
    for width, height in ((1920, 1080), (2560, 1440)):
        for theme in ("light", "dark"):
            ctx = browser.new_context(viewport={"width": width, "height": height})
            page = ctx.new_page()
            track_requests(page)
            page.goto(f"{site_base}/index.html?theme={theme}")
            page.wait_for_load_state("networkidle")
            record_shot(page, "site-index", width, theme,
                        f"Public site home at {width}x{height} {theme}")
            page.close()
            ctx.close()

    # All 7 pages at 390x844 mobile (must have 0 horizontal overflow)
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    page = ctx.new_page()
    track_requests(page)
    overflow_390 = {}
    for filename in SITE_PAGES:
        slug = filename.replace(".html", "")
        page.goto(f"{site_base}/{filename}?theme=light")
        page.wait_for_load_state("networkidle")
        ov = record_shot(page, f"site-{slug}", 390, "light",
                         f"Public site {filename} at 390x844 mobile (zero overflow check)")
        overflow_390[filename] = ov
    META["checks"]["site_mobile_390_overflow"] = overflow_390
    page.close()
    ctx.close()

    # Keyboard focus on site navigation at 1366x768 light
    ctx = browser.new_context(viewport={"width": 1366, "height": 768})
    page = ctx.new_page()
    track_requests(page)
    page.goto(f"{site_base}/index.html?theme=light")
    page.wait_for_load_state("networkidle")
    page.keyboard.press("Tab")  # skip link
    page.keyboard.press("Tab")  # brand
    page.keyboard.press("Tab")  # Home nav link
    page.keyboard.press("Tab")  # Download nav link
    focus_info = page.evaluate("""() => {
        const el = document.activeElement;
        const st = el ? getComputedStyle(el) : null;
        return {
            tag: el ? el.tagName : null,
            text: el ? el.textContent.trim() : null,
            outline: st ? st.outline : null,
            boxShadow: st ? st.boxShadow : null,
        };
    }""")
    META["checks"]["site_keyboard_focus"] = focus_info
    record_shot(page, "site-keyboard-focus", 1366, "light",
                f"Keyboard focus ring on site navigation ({focus_info.get('text')})",
                state=focus_info)
    page.close()
    ctx.close()

    META["checks"]["site_external_requests"] = external_requests
    if external_requests:
        raise RuntimeError(f"site made external requests: {external_requests}")


def api(base: str, method: str, path: str, body=None, token=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def capture_app_defect_proofs(browser):
    if os.path.isdir(ISOLATED):
        shutil.rmtree(ISOLATED)
    os.makedirs(ISOLATED)
    httpd, _ = create_server(
        db_path=os.path.join(ISOLATED, "platform.db"),
        storage_dir=os.path.join(ISOLATED, "uploads"),
        host="127.0.0.1",
        port=0,
    )
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        st, reg = api(base, "POST", "/api/auth/register", {
            "username": USER, "email": USER + "@example.com",
            "password": PASSWORD, "display_name": "Demo User",
        })
        if st not in (200, 201):
            raise RuntimeError(f"register failed: {st} {reg}")
        token = reg["token"]
        api(base, "POST", "/api/organizations", {"name": "Acme Engineering", "slug": "acme-engineering"}, token=token)
        st, proj = api(base, "POST", "/api/projects", {
            "name": "Checkout Service Audit", "visibility": "private",
            "description": "Static audit of checkout handlers.",
        }, token=token)
        st, created = api(base, "POST", f"/api/projects/{proj['id']}/executions", {
            "domain": "software_debugging", "request": {},
            "operation": "workflow.execution", "idempotency_key": "c6-wf-1",
        }, token=token)
        api(base, "POST", f"/api/executions/{created['id']}/run", {}, token=token)

        ctx = browser.new_context(viewport={"width": 1366, "height": 768})
        ctx.add_init_script(
            f"localStorage.setItem('inqoris-theme', 'dark');"
            f"sessionStorage.setItem('chaosmind_platform_token', {json.dumps(token)});"
        )
        page = ctx.new_page()

        # Defect 1 & 2: Plan section
        page.goto(base + "/settings#plan")
        page.wait_for_selector("#settings-plan:not(.hidden)", timeout=15000)
        page.wait_for_timeout(1200)
        plan = page.evaluate("""() => ({
            price: (document.getElementById('plan-price') || {}).textContent || '',
            limits: (document.getElementById('plan-limits') || {}).textContent || '',
            nextStep: (document.getElementById('next-step-text') || {}).textContent || '',
        })""")
        META["checks"]["defect_plan"] = plan
        if plan["price"].strip() != "$0 per month":
            raise RuntimeError(f"unexpected plan price: {plan}")
        if "Max Api Keys" in plan["limits"] or "5 API keys, 5 seats, 50 operations per month" not in plan["limits"]:
            raise RuntimeError(f"plan limits not deduplicated: {plan}")
        if "test mode is active" in plan["nextStep"].lower():
            raise RuntimeError(f"developer wording still on plan: {plan}")
        record_shot(page, "app-settings-plan", 1366, "dark",
                    "Fixed Plan section: deduplicated limits, $0 per month, plain billing wording", state=plan)

        # Defect 3: Command palette scroll area + fade
        page.goto(base + "/")
        page.wait_for_selector("#app-shell:not([hidden])", timeout=15000)
        page.wait_for_timeout(700)
        page.keyboard.press("Control+k")
        page.wait_for_selector("#command-palette:not(.hidden)", timeout=10000)
        page.wait_for_timeout(700)
        pal_info = page.evaluate("""() => {
            const list = document.getElementById('palette-results');
            const fade = document.querySelector('.palette-results-fade');
            return {
                scrollHeight: list ? list.scrollHeight : 0,
                clientHeight: list ? list.clientHeight : 0,
                paddingBottom: list ? getComputedStyle(list).paddingBottom : '',
                hasFade: !!fade,
                count: document.querySelectorAll('#palette-results .palette-item').length,
            };
        }""")
        META["checks"]["defect_palette"] = pal_info
        if not pal_info["hasFade"]:
            raise RuntimeError(f"palette fade missing: {pal_info}")
        record_shot(page, "app-command-palette", 1366, "dark",
                    "Fixed command palette: dedicated scroll area with bottom padding and fade above results count",
                    state=pal_info)
        page.keyboard.press("Escape")

        # Defect 4: Diagnostics report plain placeholder + mono font
        page.evaluate("() => window.InqorisOps && window.InqorisOps.openWorkspace('project.diagnostics.report')")
        page.wait_for_selector("#view-operation:not(.hidden)", timeout=15000)
        page.wait_for_timeout(400)
        json_field = page.evaluate("""() => {
            const el = document.getElementById('op-field-diagnostics');
            return el ? {
                placeholder: el.getAttribute('placeholder') || '',
                hasMonoClass: el.classList.contains('mono'),
                fontFamily: getComputedStyle(el).fontFamily,
            } : null;
        }""")
        META["checks"]["defect_json_placeholder"] = json_field
        if not json_field or "{" in json_field["placeholder"] or not json_field["hasMonoClass"]:
            raise RuntimeError(f"JSON field placeholder/font wrong: {json_field}")
        record_shot(page, "app-operation-json-field", 1366, "dark",
                    "Fixed Diagnostics report field: plain placeholder with monospace font stack for pasted JSON",
                    state=json_field)

        page.close()
        ctx.close()
    finally:
        httpd.shutdown()
        time.sleep(0.3)


def main():
    os.makedirs(EVIDENCE, exist_ok=True)
    for name in os.listdir(EVIDENCE):
        if name.endswith(".png"):
            os.remove(os.path.join(EVIDENCE, name))

    site_httpd, site_base = start_site_server()
    print("site server", site_base)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            capture_site(browser, site_base)
            capture_app_defect_proofs(browser)
            browser.close()
    finally:
        site_httpd.shutdown()
        site_httpd.server_close()

    hashes = [s["sha256"] for s in META["screenshots"]]
    META["checks"]["unique_screenshots"] = len(set(hashes)) == len(hashes)
    META["checks"]["screenshot_count"] = len(hashes)
    if not META["checks"]["unique_screenshots"]:
        raise RuntimeError("duplicate screenshots detected")

    with open(os.path.join(EVIDENCE, "CAPTURE_META.json"), "w", encoding="utf-8") as handle:
        json.dump(META, handle, indent=2)
    print(f"screenshots: {len(META['screenshots'])}")


if __name__ == "__main__":
    main()
