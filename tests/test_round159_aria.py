"""Round 159 aria-label checks."""

from __future__ import annotations

import os
import tempfile
import threading
import unittest
import urllib.request

from chaosmind.collab.server import create_server


class TestRound159Aria(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="r159-")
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

    def test_index_served(self):
        with urllib.request.urlopen(self.base + "/static/index.html", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            html = resp.read().decode("utf-8")
        self.assertIn("aria-label", html)

    def test_settings_concurrency_aria(self):
        with urllib.request.urlopen(self.base + "/static/settings.html", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            html = resp.read().decode("utf-8")
        self.assertIn('aria-label="Operations at once"', html)

    def test_state_views_served(self):
        with urllib.request.urlopen(self.base + "/static/stateViews.js", timeout=5) as resp:
            self.assertEqual(resp.status, 200)


if __name__ == "__main__":
    unittest.main()
