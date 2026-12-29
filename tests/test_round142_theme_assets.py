"""Round 142 theme and static-asset checks."""

from __future__ import annotations

import os
import re
import tempfile
import threading
import unittest
import urllib.request

from chaosmind.collab.server import create_server


class TestRound142ThemeAssets(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="r142-")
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

    def test_all_static_assets_in_index_resolve(self):
        with open("src/chaosmind/collab/static/index.html", encoding="utf-8") as fh:
            html = fh.read()
        refs = set(re.findall(r"/static/[A-Za-z0-9._-]+", html))
        self.assertTrue(refs, "no static references found")
        for ref in sorted(refs):
            with urllib.request.urlopen(self.base + ref, timeout=5) as resp:
                self.assertEqual(resp.status, 200, ref)

    def test_theme_js_toggles_and_persists_theme(self):
        with urllib.request.urlopen(self.base + "/static/theme.js", timeout=5) as resp:
            body = resp.read().decode("utf-8")
        self.assertIn('setAttribute("data-theme"', body)
        self.assertIn("localStorage.setItem", body)
        self.assertIn('getElementById("theme-toggle")', body)


if __name__ == "__main__":
    unittest.main()
