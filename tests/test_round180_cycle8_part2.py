from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "chaosmind" / "collab" / "static"


class TestRound180Cycle8Part2(unittest.TestCase):
    def test_defect1_doc_tab_width_fits_short_run_ref(self):
        css = (STATIC / "styles.css").read_text(encoding="utf-8")
        m = re.search(r"\.doc-tab\s*\{[^}]*max-width:\s*(\d+)px;", css, re.S)
        self.assertIsNotNone(m, ".doc-tab max-width rule missing")
        self.assertGreaterEqual(int(m.group(1)), 280)

    def test_defect2_execution_table_and_detail_use_plain_labels(self):
        app = (STATIC / "app.js").read_text(encoding="utf-8")
        render_exec = app[app.index("function renderExecutions(rows)"):app.index("var executionDetailId = null;")]
        self.assertIn("operationLabel(row.operation)", render_exec)
        self.assertNotIn("text: row.operation ||", render_exec)

        render_det = app[app.index("function renderExecutionDetail(row, steps)"):app.index("function openExecutionDetail(executionId)")]
        self.assertIn("operationLabel(row.operation)", render_det)
        self.assertIn("operationLabel(child.operation)", render_det)
        self.assertIn("humanizeText(step.step_name)", render_det)
        self.assertIn("failureLabel(row.failure_code)", render_det)
        self.assertNotIn('detailField("operation", row.operation)', render_det)
        self.assertNotIn('text: child.operation || "-"', render_det)

    def test_defect3_open_nav_intent_executions_fetches_once(self):
        app = (STATIC / "app.js").read_text(encoding="utf-8")
        start = app.index('if (view === "executions") {')
        end = app.index('if (view === "operations") {', start)
        block = app[start:end]
        calls = re.findall(r"\bloadExecutions\s*\(\s*\)\s*;", block)
        self.assertEqual(len(calls), 1, f"expected single loadExecutions() call, found {len(calls)}:\n{block}")
        self.assertIn("loadProjectSelects().then(function () { loadExecutions(); });", block)

    def test_journey_ux_fixes_present(self):
        index = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="verify-email-continue"', index)
        app = (STATIC / "app.js").read_text(encoding="utf-8")
        self.assertIn("getActiveProjectId:", app)
        self.assertIn("verify-email-continue", app)
        ops = (STATIC / "opsView.js").read_text(encoding="utf-8")
        self.assertIn("getActiveProjectId", ops)

    def test_round180_reports_exist(self):
        self.assertTrue((ROOT / "docs" / "DESIGN_PERFORMANCE_0.1.0.md").is_file())
        self.assertTrue((ROOT / "docs" / "USABILITY_JOURNEY_0.1.0.md").is_file())


if __name__ == "__main__":
    unittest.main()
