from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from chaosmind.collab.server import create_server


class Round166TabViewIsolationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="r166-tabs-")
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
        status, _, reg = self._json("POST", "/api/auth/register", {
            "username": "tabuser", "email": "tabuser@example.com",
            "password": "password123"})
        self.assertEqual(status, 201, reg)
        self.token = reg["token"]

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

    def _get_text(self, path):
        with self.opener.open(self.base + path) as resp:
            return resp.status, resp.read().decode("utf-8")

    def _json(self, method, path, body=None, token=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with self.opener.open(req) as resp:
                return resp.status, dict(resp.headers), json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), json.loads(exc.read().decode("utf-8"))

    def test_workspace_has_tab_strip_in_executions_view(self):
        status, html = self._get_text("/")
        self.assertEqual(status, 200)
        self.assertIn('id="executions-tab-strip"', html)
        self.assertLess(html.index('/static/tabs.js'), html.index('/static/app.js'))

    def test_app_js_wires_tabs_store_and_per_tab_project_view(self):
        status, js = self._get_text("/static/app.js")
        self.assertEqual(status, 200)
        for text in (
                "ChaosmindTabs.load()",
                "ChaosmindTabs.openTab",
                "ChaosmindTabs.setActive",
                "ChaosmindTabs.closeTab",
                "ChaosmindTabs.render",
                "function activateProjectTab(projectId)",
                "function renderProjectTabs()",
                "$(\"executions-project\").value = project.id;",
                "$(\"execution-create-project\").value = project.id;",
                "showView(\"executions\");",
                "loadExecutions();",
                "tabDetails",
                "clearExecutionDetailView()",
                "executionsLoadSeq",
                "seq !== executionsLoadSeq",
                "function viewStillMatches()",
                "if (tabsState.active) activateProjectTab(tabsState.active);"):
            self.assertIn(text, js)
        status, tabs_js = self._get_text("/static/tabs.js")
        self.assertEqual(status, 200)
        self.assertIn('setAttribute("data-tab-id", t.id)', tabs_js)
        self.assertIn('setAttribute("data-tab-close", t.id)', tabs_js)

    def test_launcher_persists_tabs_across_window_restart(self):
        launcher = Path(__file__).resolve().parents[1] / "src" / "chaosmind" / "desktop" / "launcher.py"
        text = launcher.read_text(encoding="utf-8")
        self.assertIn("private_mode=False", text)
        self.assertIn('storage_path=str(storage)', text)
        self.assertIn('app_data_dir() / "desktop.port"', text)

    def test_project_execution_lists_keep_rows_isolated(self):
        projects = []
        for name in ("Round166 A", "Round166 B"):
            status, _, project = self._json(
                "POST", "/api/projects", {"name": name, "visibility": "private"},
                token=self.token)
            self.assertEqual(status, 201, project)
            projects.append(project)
        ids = []
        for index, project in enumerate(projects):
            status, _, created = self._json(
                "POST", "/api/projects/%s/executions" % project["id"],
                {"domain": "software_debugging", "request": {},
                 "operation": "workflow.execution",
                 "idempotency_key": "r166-isolate-%d" % index},
                token=self.token)
            self.assertEqual(status, 201, created)
            ids.append(created["id"])
        self.assertNotEqual(ids[0], ids[1])
        for index, project in enumerate(projects):
            status, _, listed = self._json(
                "GET", "/api/projects/%s/executions?limit=50" % project["id"],
                token=self.token)
            self.assertEqual(status, 200, listed)
            present = [row["id"] for row in listed["results"]]
            self.assertEqual(present, [ids[index]])
            self.assertNotIn(ids[1 - index], present)


if __name__ == "__main__":
    unittest.main()
