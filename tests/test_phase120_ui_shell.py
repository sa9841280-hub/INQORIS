"""Round 120 UI shell tests (no browser)."""

from __future__ import annotations

import os
import tempfile
import threading
import unittest
import urllib.request

from chaosmind.collab.server import create_server


class TestPhase120UiShell(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="p120-")
        self.httpd, self.svc = create_server(
            db_path=os.path.join(self.tmp, "platform.db"),
            storage_dir=os.path.join(self.tmp, "uploads"),
            host="127.0.0.1", port=0)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]

    def tearDown(self):
        try:
            self.httpd.shutdown()
        except Exception:
            pass
        try:
            self.httpd.server_close()
        except Exception:
            pass
        self.thread.join(timeout=5)
        try:
            self.svc.close()
        except Exception:
            pass
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _read(self, path):
        full = os.path.join("src", "chaosmind", "collab", "static", path)
        with open(full, encoding="utf-8") as fh:
            return fh.read()

    def test_design_system_css_served(self):
        # Round 173: literal token values live in tokens.css; styles.css is the component layer.
        with urllib.request.urlopen(self.base + "/static/styles.css", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            body = resp.read().decode("utf-8")
        self.assertIn("/static/tokens.css", body)
        with urllib.request.urlopen(self.base + "/static/tokens.css", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            tokens = resp.read().decode("utf-8")
        self.assertIn("--color-bg:", tokens)
        self.assertIn("--space-1:", tokens)

    def test_index_includes_stylesheet(self):
        html = self._read("index.html")
        self.assertIn("/static/styles.css", html)

    def test_status_includes_stylesheet(self):
        html = self._read("status.html")
        self.assertIn("/static/styles.css", html)

    def test_pricing_includes_stylesheet(self):
        html = self._read("pricing.html")
        self.assertIn("/static/styles.css", html)

    def test_theme_toggle_script_present(self):
        for name in ("index.html", "status.html", "pricing.html"):
            html = self._read(name)
            self.assertIn("/static/theme.js", html)
        js = self._read("theme.js")
        self.assertIn("localStorage", js)
        self.assertIn("matchMedia", js)

    def test_no_external_font_or_cdn(self):
        for name in ("index.html", "status.html", "pricing.html"):
            html = self._read(name)
            self.assertNotIn("fonts.googleapis", html)
            self.assertNotIn("cdn.", html)
            self.assertNotIn("http://", html)
            self.assertNotIn("https://", html)

    def test_form_inputs_have_labels(self):
        for name in ("index.html", "status.html", "pricing.html"):
            lines = self._read(name).splitlines()
            for line in lines:
                if "<input" in line:
                    self.assertTrue(
                        ("aria-label=" in line) or ("<label" in line),
                        "%s: %s" % (name, line.strip()))

    def test_design_system_tokens_present(self):
        # Round 173: tokens are defined in tokens.css and consumed by styles.css.
        css = self._read("tokens.css") + self._read("styles.css")
        for token in ("--text-xs", "--radius", "--shadow", "prefers-reduced-motion"):
            self.assertIn(token, css)


    def test_first_run_setup_loaded_on_auth_screen(self):
        # Design-02 Cycle 4 (Round 185) removed the redundant loadFirstRunSetup() call inside showApp();
        # signed-out auth screen still calls it in showAuth().
        js = self._read("app.js")
        self.assertIn("loadFirstRunSetup();", js)
        auth_block = js[js.index("function showAuth()"):js.index("function showApp()")]
        self.assertIn("loadFirstRunSetup();", auth_block)


if __name__ == "__main__":
    unittest.main()
