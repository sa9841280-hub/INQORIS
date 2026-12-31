from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "chaosmind" / "collab" / "static"
EVIDENCE = ROOT / "docs" / "evidence" / "design01" / "cycle8"


class TestRound179Cycle8(unittest.TestCase):
    def test_defect1_execution_history_prefers_active_project_context(self):
        app = (STATIC / "app.js").read_text(encoding="utf-8")
        self.assertIn("(state.project && state.project.id) ? state.project.id", app)
        self.assertIn("loadProjectSelects().then(function () { loadExecutions(); });", app)

    def test_defect2_tab_strip_left_fade(self):
        index = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="doc-tab-fade-left"', index)
        css = (STATIC / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".doc-tab-fade-left", css)
        app = (STATIC / "app.js").read_text(encoding="utf-8")
        self.assertIn("hasMoreLeft = overflows && scroll.scrollLeft > 2;", app)
        self.assertIn('fadeLeft.classList.toggle("hidden", !hasMoreLeft);', app)

    def test_defect3_single_visible_project_tab(self):
        index = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="project-tab-strip" role="tablist" class="tab-strip hidden"', index)

    def test_defect4_title_case_execution_headers_and_status_labels(self):
        index = (STATIC / "index.html").read_text(encoding="utf-8")
        for col in ("ID", "Operation", "Status", "Attempt", "Created", "Failure code", "Action"):
            self.assertIn(f"<th>{col}</th>", index)
        for val, label in (
            ("", "All"), ("queued", "Queued"), ("running", "Running"),
            ("succeeded", "Succeeded"), ("failed", "Failed"),
            ("unknown", "Unknown"), ("cancelled", "Cancelled"),
        ):
            self.assertIn(f'<option value="{val}">{label}</option>', index)

    def test_defect5_run_tabs_include_short_real_id(self):
        app = (STATIC / "app.js").read_text(encoding="utf-8")
        self.assertIn('(ref.executionId ? ":" + ref.executionId : "")', app)
        self.assertIn('openWorkspace(ref.operation, ref.projectId || "", ref.executionId || "")', app)
        ops = (STATIC / "opsView.js").read_text(encoding="utf-8")
        self.assertIn("String(executionId).slice(0, 6)", ops)
        self.assertIn("String(created.id).slice(0, 6)", ops)

    def test_cycle8_evidence_meta(self):
        meta_path = EVIDENCE / "CAPTURE_META.json"
        if not meta_path.is_file():
            self.skipTest("cycle8 CAPTURE_META.json not yet generated")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        c = meta["checks"]
        self.assertTrue(c["defect1_project_sync"]["matches_context"])
        self.assertTrue(c["defect2_left_fade"]["fade_left_visible"])
        self.assertTrue(c["defect3_single_project_tab"]["legacy_strip_hidden"])
        self.assertEqual(c["defect3_single_project_tab"]["visible_project_tabs"], 1)
        self.assertEqual(
            c["defect4_headers"],
            ["ID", "Operation", "Status", "Attempt", "Created", "Failure code", "Action"],
        )
        self.assertEqual(len(c["defect5_run_tabs"]["unique_labels"]), 2)


if __name__ == "__main__":
    unittest.main()
