from __future__ import annotations

import os
import tempfile
import threading
import unittest
import urllib.request

from chaosmind.collab.server import create_server


class Round164ExecutionsRerenderTests(unittest.TestCase):
    def test_app_js_rerenders_executions_after_start_response(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        httpd, svc = create_server(
            db_path=os.path.join(tmp.name, "platform.db"),
            storage_dir=os.path.join(tmp.name, "uploads"),
            host="127.0.0.1", port=0)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (httpd.shutdown(), httpd.server_close(), svc.close(), thread.join(5)))
        base = "http://127.0.0.1:%d" % httpd.server_address[1]
        with urllib.request.urlopen(base + "/static/app.js") as resp:
            js = resp.read().decode("utf-8")
        self.assertIn('box.textContent = "Started run " + created.id + ".";', js)
        self.assertIn("loadExecutions();", js)
        self.assertIn("openExecutionDetail(created.id);", js)


if __name__ == "__main__":
    unittest.main()
