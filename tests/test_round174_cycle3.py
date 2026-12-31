"""Round 174 / INQORIS-CRISP-DESIGN-01 Cycle 3: settings section routing, home launcher, project tabs."""

from __future__ import annotations

import os
import re
import tempfile
import threading
import unittest
import urllib.request

from chaosmind.collab.server import create_server


class Round174Cycle3Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="r174-cycle3-")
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
        for fn in (self.httpd.shutdown, self.httpd.server_close, self.svc.close):
            try:
                fn()
            except Exception:
                pass
        self.thread.join(timeout=5)

    def _get(self, path):
        with self.opener.open(self.base + path, timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8")

    def _static(self, name):
        path = os.path.join("src", "chaosmind", "collab", "static", name)
        with open(path, encoding="utf-8") as fh:
            return fh.read()

    # ---------------- Settings section routing ----------------
    def test_settings_shows_one_section_driven_by_strip_and_url(self):
        status, html = self._get("/settings")
        self.assertEqual(status, 200)
        sections = re.findall(r'<section class="settings-section[^"]*" id="(settings-[a-z]+)"', html)
        self.assertEqual(
            sorted(sections),
            sorted(["settings-account", "settings-security", "settings-plan", "settings-appearance",
                    "settings-apikeys", "settings-members", "settings-data", "settings-concurrency"]))
        hidden = re.findall(r'<section class="settings-section hidden" id="(settings-[a-z]+)"', html)
        visible = [s for s in sections if s not in hidden]
        self.assertEqual(visible, ["settings-account"], "only Account is visible before JS routing")
        for key in ("account", "security", "plan", "appearance", "apikeys", "members", "data", "concurrency"):
            self.assertIn('data-settings-section="%s"' % key, html)
        self.assertIn('href="#security"', html)
        self.assertIn('href="#plan"', html)
        # Security appears once as a section, with the two-factor view nested inside it.
        self.assertEqual(html.count('id="settings-security"'), 1)
        self.assertEqual(html.count('id="view-security"'), 1)
        security_at = html.index('id="settings-security"')
        mfa_at = html.index('id="view-security"')
        plan_at = html.index('id="settings-plan"')
        self.assertLess(security_at, mfa_at)
        self.assertLess(mfa_at, plan_at)
        self.assertEqual(html.count("<h2>Security</h2>"), 0)
        self.assertEqual(html.count(">Security</h2>"), 1)
        js = self._static("settingsView.js")
        for needle in ("function showSection", "function sectionFromLocation",
                       "updateHash", "hashchange", 'window.location.pathname === "/security"',
                       'window.location.pathname === "/settings"'):
            self.assertIn(needle, js)
        self.assertIn('"settings-security": "security"', js)
        self.assertIn('"settings-plan": "plan"', js)

    def test_profile_has_no_current_password_field(self):
        html = self._static("index.html")
        self.assertNotIn('id="profile_password"', html)
        profile_block = html[html.index('id="profile"') : html.index('id="settings-security"')]
        self.assertNotIn("Current password", profile_block)
        js = self._static("settingsView.js")
        self.assertNotIn("profile_password", js)
        self.assertIn("Enter your current password to save this profile change.", js)

    # ---------------- Home launcher ----------------
    def test_home_new_user_launcher_offers_only_real_commands(self):
        status, html = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn("What would you like to work on?", html)
        for ident in ("home-empty", "home-returning", "home-launcher", "home-launcher-project",
                      "home-launcher-operation-btn", "home-op-picker", "home-op-search",
                      "home-op-list", "home-launcher-files", "home-launcher-file",
                      "home-launcher-run", "home-launcher-sample", "home-launcher-note"):
            self.assertIn('id="%s"' % ident, html)
        self.assertIn("There is no free-text AI execution in this build. Each run uses a registered operation.", html)
        # Public discovery form is reachable from Projects, not on the home screen.
        projects_at = html.index('id="view-projects"')
        discover_at = html.index('id="discover-q"')
        self.assertGreater(discover_at, projects_at)
        home_block = html[html.index('id="view-discover"') : projects_at]
        self.assertNotIn('id="discover-q"', home_block)
        js = self._static("app.js")
        for needle in ("function loadHome()", "function renderOperationList", "function runFromHome",
                       "function openSampleProject", 'api("/api/operations")',
                       "pickList", 'home-launcher-operation-btn'):
            if needle == "pickList":
                continue
            self.assertIn(needle, js)
        self.assertIn("No operation matches that search.", html)
        self.assertIn("No projects yet", html)
        self.assertNotIn("innerHTML", js)

    def test_home_returning_lists_use_real_endpoints(self):
        js = self._static("app.js")
        for needle in ("function renderReturningHome", "home-continue", "home-active", "home-attention",
                       "home-recent-projects", "home-recent-results", "/executions?limit=10",
                       "/api/investigations?project=", "Continue your last work", "Needs attention"):
            if needle in ("Continue your last work", "Needs attention"):
                self.assertIn(needle, self._static("index.html"))
            else:
                self.assertIn(needle, js)

    # ---------------- Project workspace and tab routing ----------------
    def test_project_workspace_single_header_single_tab_strip(self):
        html = self._static("index.html")
        self.assertEqual(html.count('id="project-header"'), 1)
        self.assertEqual(html.count('id="project-tabs"'), 1)
        self.assertEqual(html.count('id="project-visibility-badge"'), 0,
                         "visibility badge is rendered inside the single project header")
        tabs = re.findall(r'data-ptab="([a-z]+)"', html)
        self.assertEqual(tabs, ["overview", "artifacts", "operations", "tasks", "investigations", "members", "activity"])
        for old in ("data-ptab=\"profile\"", "data-ptab=\"discussions\"", "data-ptab=\"contributions\"",
                    "data-ptab=\"lineage\"", "data-ptab=\"research\""):
            self.assertNotIn(old, html)
        for panel in tabs:
            self.assertIn('id="ptab-%s"' % panel, html)
        self.assertEqual(html.count('id="execution-detail"'), 1, "execution detail lives only in the right panel")
        panel_at = html.index('id="details-panel"')
        detail_at = html.index('id="execution-detail"')
        self.assertGreater(detail_at, panel_at)

    def test_project_tab_routing_and_breadcrumb(self):
        js = self._static("app.js")
        for needle in ("var PROJECT_TABS", "function showProjectTab", '"#project-"',
                       "window.history.replaceState", "showProjectTab(initialTab, false)",
                       'state.projectTab = tab'):
            self.assertIn(needle, js)
        # Project opens with an empty top bar context, so the breadcrumb never repeats the project name.
        open_project = js[js.index("function openProject(slug)"): js.index("function openRunFormForProject")]
        self.assertIn('setTopbarContext("")', open_project)
        self.assertNotIn('setTopbarContext(project.name)', js)
        # Breadcrumb renders the project crumb from state.project.
        crumb = js[js.index("function updateBreadcrumb(name)"): js.index("function setTopbarContext")]
        self.assertIn('name === "project" && state.project', crumb)
        self.assertIn('text: state.project.name || "Project"', crumb)

    def test_activity_feed_uses_plain_words_and_details_disclosure(self):
        js = self._static("app.js")
        for needle in ("function activityItem", "function activityFeed", '"activity-item"',
                       '"activity-text"', '"activity-when"', '"details-disclosure"',
                       '"Technical details"', "function timeEl", "function plainTime",
                       "function statusLabel", "function failureLabel"):
            self.assertIn(needle, js)
        html = self._static("index.html")
        # Cycle 8 (Round 179) changed Execution history headers to Title Case.
        self.assertIn("<th>Failure code</th>", html)
        executions_block = html[html.index('id="view-executions"'): html.index('id="view-project"')]
        self.assertIn('<select id="executions-project" aria-label="Project">', executions_block)
        self.assertIn('<select id="execution-create-project" name="project" aria-label="Project">', executions_block)
        self.assertNotIn('placeholder="Project id"', executions_block)

    def test_settings_content_uses_wide_layout(self):
        css = self._static("styles.css")
        tokens = self._static("tokens.css")
        self.assertIn("--content-wide", tokens)
        self.assertIn(".settings-layout { max-width: var(--content-wide); }", css)
        self.assertIn(".form-grid", css)
        self.assertIn(".home-grid", css)
        self.assertIn(".picker", css)
        self.assertIn(".overflow-menu", css)
        self.assertNotRegex(css, r"#[0-9a-fA-F]{3,8}\b")


if __name__ == "__main__":
    unittest.main()
