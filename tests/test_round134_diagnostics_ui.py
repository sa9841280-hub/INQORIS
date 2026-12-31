"""Round 134 diagnostics UI tests."""

import os
import tempfile
import unittest

from chaosmind.collab.server import STATIC_DIR, STATIC_FILES


def _read_static(url_path):
    filename = STATIC_FILES[url_path][0]
    with open(STATIC_DIR / filename, "r", encoding="utf-8") as fh:
        return fh.read()


class Round134DiagnosticsUiTests(unittest.TestCase):
    def test_01_index_html_contains_diagnostics_view(self):
        html = _read_static("/")
        self.assertIn('id="view-diagnostics"', html)
        self.assertIn('id="diag-project"', html)
        self.assertIn('id="diag-root"', html)
        self.assertIn('id="diag-run"', html)
        self.assertIn('id="diag-loading"', html)
        self.assertIn('id="diag-status"', html)
        self.assertIn('id="diag-findings"', html)
        self.assertIn('id="diag-report"', html)
        self.assertIn('id="diag-unsupported"', html)

    def test_02_index_html_lists_supported_categories_and_operations(self):
        html = _read_static("/")
        # Cycle 5 (Round 176) replaced raw snake_case and dotted operation identifiers
        # in customer-facing Diagnostics copy with plain-language descriptions.
        self.assertIn("syntax issues", html)
        self.assertIn("missing files", html)
        js = _read_static("/static/app.js")
        self.assertIn("project.diagnostics", js)
        self.assertIn("project.diagnostics.report", js)

    def test_03_app_js_wires_diagnostics_api(self):
        js = _read_static("/static/app.js")
        self.assertIn("/api/projects/", js)
        self.assertIn('operation: "project.diagnostics"', js)
        self.assertIn('operation: "project.diagnostics.report"', js)
        self.assertIn("runDiagnostics", js)
        self.assertIn("saveDiagnosticsReport", js)

    def test_04_first_run_has_data_folder_and_theme_choice(self):
        html = _read_static("/")
        self.assertIn('id="first-run-data-folder"', html)
        self.assertIn('id="first-run-theme"', html)


if __name__ == "__main__":
    unittest.main()
