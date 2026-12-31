from __future__ import annotations

import os
import tempfile
import threading
import unittest
import urllib.request

from chaosmind.collab.server import create_server


class Round164SettingsEntryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="r164-settings-")
        self.addCleanup(self.tmp.cleanup)
        self.httpd, self.svc = create_server(
            db_path=os.path.join(self.tmp.name, "platform.db"),
            storage_dir=os.path.join(self.tmp.name, "uploads"),
            host="127.0.0.1", port=0)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _stop(self):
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

    def _get(self, path):
        with self.opener.open(self.base + path) as resp:
            return resp.status, resp.read().decode("utf-8")

    def test_workspace_has_settings_entry_point(self):
        # Round 173: Settings is a real route inside the shell sidebar (not a top tab button).
        status, html = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn('href="/settings" data-route="settings"', html)
        self.assertIn('id="view-settings"', html)
        self.assertNotIn('id="main-tabs"', html)

    def test_settings_button_loads_settings_page(self):
        # Round 173: the shell routes /settings to the in-shell Settings view instead of a JS redirect.
        status, js = self._get("/static/app.js")
        self.assertEqual(status, 200)
        self.assertIn("function isSettingsRoute()", js)
        self.assertIn('path === "/settings"', js)
        self.assertIn('if (view === "settings") loadSettingsView();', js)

    def test_settings_page_works_directly(self):
        status, html = self._get("/settings")
        self.assertEqual(status, 200)
        self.assertIn('id="concurrency_value"', html)
        self.assertIn('id="save_concurrency"', html)


if __name__ == "__main__":
    unittest.main()
