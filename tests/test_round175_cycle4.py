from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import unittest

from chaosmind.collab import operations as operation_registry
from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.service import PlatformService

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(ROOT, "src", "chaosmind", "collab", "static")
EVIDENCE = os.path.join(ROOT, "docs", "evidence", "design01", "cycle4")


def _read(name):
    with open(os.path.join(STATIC, name), encoding="utf-8") as handle:
        return handle.read()


class TestRound175Cycle4(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="r175-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.svc = PlatformService(
            db_path=os.path.join(self.tmp.name, "platform.db"),
            storage_dir=os.path.join(self.tmp.name, "uploads"),
        )
        self.owner = self.svc.register("owner", "owner@example.com", "password123")
        self.owner_id = self.owner["user"]["id"]
        self.api = PlatformAPI(self.svc)

    def _ctx(self, actor_id=None, body=None, params=None):
        return {"actor_id": actor_id or self.owner_id, "query": {}, "params": params or {},
                "body": body or {}, "data": {}}

    def _activity_count(self):
        with self.svc.db.transaction() as conn:
            return conn.execute("SELECT COUNT(*) AS n FROM activity_events WHERE actor_id = ?",
                                (self.owner_id,)).fetchone()["n"]

    # ---------- Defect A2: profile password verification ----------
    def test_a2_profile_wrong_password_is_403_with_no_change_and_no_activity(self):
        before_rows = self._activity_count()
        status, body = self.api._h_settings_profile(self._ctx(body={
            "display_name": "Changed Name", "current_password": "wrong-password"}))
        self.assertEqual(status, 403)
        self.assertEqual(body["error"]["code"], "unauthorized")
        _, settings = self.api._h_settings_get(self._ctx())
        self.assertNotEqual(settings["user"]["display_name"], "Changed Name")
        self.assertEqual(self._activity_count(), before_rows)

    def test_a2_profile_correct_password_returns_200_and_updates(self):
        status, body = self.api._h_settings_profile(self._ctx(body={
            "display_name": "Changed Name", "current_password": "password123"}))
        self.assertEqual(status, 200)
        _, settings = self.api._h_settings_get(self._ctx())
        self.assertEqual(settings["user"]["display_name"], "Changed Name")

    def test_a2_profile_missing_password_stays_400(self):
        status, body = self.api._h_settings_profile(self._ctx(body={"display_name": "No Password"}))
        self.assertEqual(status, 400)
        _, settings = self.api._h_settings_get(self._ctx())
        self.assertNotEqual(settings["user"]["display_name"], "No Password")

    def test_a2_profile_email_wrong_password_is_403(self):
        status, body = self.api._h_settings_profile(self._ctx(body={
            "email": "new@example.com", "current_password": "wrong-password"}))
        self.assertEqual(status, 403)

    # ---------- Defect A1: two-factor panel state ----------
    def test_a1_two_factor_flag_from_real_settings_state(self):
        _, initial = self.api._h_settings_get(self._ctx())
        self.assertIn("two_factor_enabled", initial)
        self.assertFalse(initial["two_factor_enabled"])
        status, body = self.api._h_settings_two_factor(self._ctx(body={
            "enable": True, "current_password": "password123"}))
        self.assertEqual(status, 200)
        self.assertTrue(body["two_factor_enabled"])
        _, enabled = self.api._h_settings_get(self._ctx())
        self.assertTrue(enabled["two_factor_enabled"])
        status, _ = self.api._h_settings_two_factor(self._ctx(body={
            "enable": False, "current_password": "password123"}))
        self.assertEqual(status, 200)
        _, disabled = self.api._h_settings_get(self._ctx())
        self.assertFalse(disabled["two_factor_enabled"])

    def test_a1_only_one_two_factor_panel_visible_for_each_state(self):
        index = _read("index.html")
        self.assertIn('id="mfa-security-panel" class="card inline-form hidden"', index)
        self.assertIn('id="mfa-disable-form" class="card inline-form hidden"', index)
        settings_view = _read("settingsView.js")
        self.assertIn("InqorisApp.setTwoFactorEnabled(!!body.two_factor_enabled)", settings_view)
        app = _read("app.js")
        self.assertIn("function renderTwoFactorState(enabled)", app)
        self.assertIn("enablePanel.classList.toggle(\"hidden\", on)", app)
        self.assertIn("disableForm.classList.toggle(\"hidden\", !on)", app)
        self.assertIn("renderTwoFactorState(true);", app)
        self.assertIn("renderTwoFactorState(false);", app)
        self.assertIn("setTwoFactorEnabled: renderTwoFactorState", app)
        # Run the real renderTwoFactorState function against DOM stubs in Node.
        start = app.index("  function renderTwoFactorState(enabled) {")
        end = app.index("\n  }\n", start) + len("\n  }\n")
        fn = app[start:end]
        script = """
const nodes = {};
function node(id) { return nodes[id] || (nodes[id] = {classList: {classes: new Set(), toggle(name, force) { if (force) this.classes.add(name); else this.classes.delete(name); }}, checked: false}); }
const document = { getElementById(id) { return node(id); } };
const $ = (id) => document.getElementById(id);
%s
function check(enabled) {
  renderTwoFactorState(enabled);
  return {
    enableVisible: !nodes['mfa-security-panel'].classList.classes.has('hidden'),
    disableVisible: !nodes['mfa-disable-form'].classList.classes.has('hidden'),
    checked: nodes['two_factor'].checked
  };
}
const off = check(false);
const on = check(true);
console.log(JSON.stringify({off, on}));
""" % fn
        out = subprocess.check_output(["node", "-e", script], text=True)
        result = json.loads(out)
        self.assertEqual(result["off"], {"enableVisible": True, "disableVisible": False, "checked": False})
        self.assertEqual(result["on"], {"enableVisible": False, "disableVisible": True, "checked": True})

    # ---------- Defect A3: plain names, no underscore tokens ----------
    def test_a3_plain_names_helpers_and_no_raw_operation_tokens(self):
        app = _read("app.js")
        self.assertIn('"workflow.execution": "Workflow run"', app)
        self.assertIn('software_debugging: "Software debugging"', app)
        self.assertIn("function humanizeText(value)", app)
        self.assertIn("function plainInvestigationTitle(inv)", app)
        self.assertIn('return eventActor(ev) + " " + humanizeText(summary);', app)
        self.assertNotIn('replace(/\\./g, " / ")', app)
        self.assertNotIn('capitalizeLabel(inv.domain) + " investigation"', app)
        self.assertIn("plainInvestigationTitle(inv)", app)
        # Run the real humanizeText / plainInvestigationTitle helpers in Node against sample tokens.
        for name, end_marker in (("function humanizeText(value) {", "  }\n"),
                                 ("function plainInvestigationTitle(inv) {", "  }\n")):
            self.assertIn(name, app)
        start = app.index("  var PLAIN_TOKEN_LABELS = {")
        end = app.index("  function operationLabel(name) {", start)
        helpers = app[start:end]
        script = """
var window = {};
%s
const text = humanizeText("workflow / execution software_debugging software_debugging evaluation");
const title = plainInvestigationTitle({domain: "software_debugging"});
const named = plainInvestigationTitle({domain: "software_debugging", title: "Checkout failure triage"});
console.log(JSON.stringify({text, title, named}));
""" % helpers
        out = subprocess.check_output(["node", "-e", script], text=True)
        result = json.loads(out)
        self.assertNotRegex(result["text"], r"\b[a-z]+_[a-z_]+\b")
        self.assertIn("Software debugging", result["text"])
        self.assertEqual(result["title"], "Software debugging investigation")
        self.assertEqual(result["named"], "Checkout failure triage")
        self.assertNotRegex(result["title"], r"\b[a-z]+_[a-z_]+\b")

    def test_a3_evidence_meta_proves_rendered_overview_has_no_underscore_token(self):
        meta_path = os.path.join(EVIDENCE, "CAPTURE_META.json")
        with open(meta_path, encoding="utf-8") as handle:
            meta = json.load(handle)
        overview = meta["checks"]["project_overview_plain"]
        self.assertEqual(overview["underscoreTokens"], [])
        self.assertFalse(overview["hasWorkflowPlain"] is False)
        self.assertFalse(overview["hasLegacyWorkflowToken"])
        self.assertFalse(overview["hasLegacyUnderscoreTitle"])

    # ---------- Defect A4: settings form actions on their own full-width row ----------
    def test_a4_settings_action_rows_are_full_width_below_fields(self):
        index = _read("index.html")
        self.assertIn('<div class="row form-actions"><button id="save_profile"', index)
        self.assertIn('<div class="row form-actions"><button id="change_password"', index)
        self.assertIn('<div class="row form-actions"><button id="save_theme"', index)
        self.assertIn('<div class="row form-actions"><button id="change_storage"', index)
        self.assertIn('<div class="row form-actions"><button id="save_concurrency"', index)
        css = _read("styles.css")
        self.assertIn("grid-column: 1 / -1;", css)
        self.assertIn(".settings-layout .form-actions,", css)
        with open(os.path.join(EVIDENCE, "CAPTURE_META.json"), encoding="utf-8") as handle:
            meta = json.load(handle)
        actions = meta["checks"]["settings_actions"]
        self.assertTrue(actions["rowBelowGrid"])
        self.assertLessEqual(abs(actions["buttonLeft"] - actions["panelLeft"]), 40)
        self.assertGreaterEqual(actions["rowWidth"], actions["panelWidth"] - 90)

    # ---------- Cycle 4: operations catalogue, workspace, results, reports, tabs ----------
    def test_operations_catalogue_endpoint_returns_plain_metadata_with_real_fields(self):
        status, body = self.api._h_list_operations(self._ctx())
        self.assertEqual(status, 200)
        self.assertEqual(body["operations"], list(operation_registry.names()))
        catalogue = {item["name"]: item for item in body["catalogue"]}
        self.assertEqual(set(catalogue), set(body["operations"]))
        for name, item in catalogue.items():
            self.assertTrue(item["label"])
            self.assertTrue(item["description"])
            self.assertTrue(item["group"])
            self.assertNotIn("_", item["label"])
            self.assertNotIn(".", item["label"])
            operation = operation_registry._REGISTRY[name]
            for field in item["fields"]:
                errors = operation.validate({field["key"]: None})
                self.assertNotIn("unknown request key: %s" % field["key"], errors,
                                 "%s.%s is not a real request key" % (name, field["key"]))

    def test_operations_catalogue_and_workspace_ui(self):
        index = _read("index.html")
        for element_id in ("view-operations", "view-operation", "view-results", "view-result",
                           "ops-search", "ops-catalogue", "operation-fields", "operation-run",
                           "operation-live", "doc-tab-strip", "results-list", "reports-list",
                           "report-output"):
            self.assertIn('id="%s"' % element_id, index)
        ops = _read("opsView.js")
        for snippet in ('api("/api/operations")', "renderCatalogue", "ops-catalogue",
                        "/api/projects/", "/executions", "/run", "/steps",
                        "operation-live-error", "elapsedFor", "supports_cancel",
                        "/autonomous-investigations/", "/report", "renderMarkdown",
                        "code-block mono", "loadResults", "openResult"):
            self.assertIn(snippet, ops)
        self.assertNotIn("innerHTML", ops)
        self.assertNotIn("insertAdjacentHTML", ops)
        self.assertNotIn("console.log", ops)

    def test_multitasking_document_tabs_ui(self):
        app = _read("app.js")
        for snippet in ("inqoris_document_tabs", "function openDocTab", "function closeDocTab",
                        "function activateDocTab", "function restoreActiveDocTab",
                        "function renderDocTabs", "restoreDocTab(tab)",                         "openDocTab(\"project\"", "ref.type === \"result\"",
                        "ref.type === \"report\"", "doc-tab-strip",
                        "localStorage.setItem(DOC_TAB_KEY", "localStorage.getItem(DOC_TAB_KEY"):
            self.assertIn(snippet, app)
        ops = _read("opsView.js")
        self.assertIn('openDocTab("operation"', ops)
        self.assertIn('openDocTab("result"', ops)
        self.assertIn('openDocTab("report"', ops)

    def test_cycle4_evidence_meta(self):
        with open(os.path.join(EVIDENCE, "CAPTURE_META.json"), encoding="utf-8") as handle:
            meta = json.load(handle)
        self.assertGreaterEqual(len(meta["screenshots"]), 40)
        self.assertTrue(meta["checks"]["unique_screenshots"])
        self.assertEqual(meta["checks"]["screenshot_count"], len(meta["screenshots"]))
        surfaces = {s["surface"] for s in meta["screenshots"]}
        for required in ("operations-catalogue", "operation-workspace-before-run",
                         "operation-running", "operation-succeeded", "operation-failed",
                         "result", "report", "multitasking-tabs"):
            self.assertIn(required, surfaces)
        for shot in meta["screenshots"]:
            if shot["viewport"] == "1024x768":
                self.assertEqual(shot["horizontal_overflow_px"], 0)
        self.assertTrue(meta["checks"]["two_factor_off"]["enableVisible"])
        self.assertFalse(meta["checks"]["two_factor_off"]["disableVisible"])
        self.assertFalse(meta["checks"]["two_factor_on"]["enableVisible"])
        self.assertTrue(meta["checks"]["two_factor_on"]["disableVisible"])
        self.assertFalse(meta["states"]["catalogue_1366x768_dark"]["rawToken"])

    def test_existing_frontend_hygiene(self):
        app = _read("app.js")
        for forbidden in ("innerHTML", "insertAdjacentHTML", "outerHTML", "console.log"):
            self.assertNotIn(forbidden, app)
        index = _read("index.html")
        self.assertNotIn("http://", index)
        self.assertNotIn("https://", index)
        for line in index.splitlines():
            if "<input" in line:
                self.assertTrue("aria-label=" in line or "<label" in line, line)
        css = _read("styles.css")
        self.assertNotIn("=======", css)


if __name__ == "__main__":
    unittest.main()
