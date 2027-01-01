"""Round 183 / INQORIS-CRISP-DESIGN-02 Cycle 2 focused tests.

Covers Home fidelity and no-AI-claim guard, Project workspace header and tabs,
Operations catalogue filtering/sorting/availability, Execution workspace
collapsed advanced section and multi-tab independence, and 8-section structured
safe Results rendering with raw JSON disclosure.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "chaosmind" / "collab" / "static"


def _read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


class TestRound183Design02Cycle2(unittest.TestCase):
    def test_home_fidelity_no_ai_claim_and_more_sidebar(self) -> None:
        html = _read("index.html")
        css = _read("styles.css")
        home = html[html.index('id="view-discover"') : html.index('id="view-projects"')]
        # Home layout fidelity: 67.4% of padded content == ~61.5% of main area at 1366
        self.assertIn("width: 67.4%;", css)
        self.assertIn("font-size: 34px;", css)
        self.assertIn("Find an operation...", home)
        # Guard against implying free-text AI or natural-language execution on Home
        lower_home = home.lower()
        for forbidden in ("ask anything", "natural language", "ai assistant", "ai chat", "free-text ai"):
            self.assertNotIn(forbidden, lower_home)
        self.assertIsNone(re.search(r"\bai\b", lower_home), "Home markup must not imply AI execution")
        # Sidebar More preserves Investigations, Knowledge, Organizations (teams), Notifications, Security
        more = html[html.index('id="sidebar-more"') : html.index("</details>", html.index('id="sidebar-more"'))]
        for target in (
            'data-view="autonomous"',
            'data-view="knowledge"',
            'data-view="organizations"',
            'data-view="notifications"',
            'href="/settings#security"',
        ):
            self.assertIn(target, more)

    def test_project_workspace_header_tabs_and_close_menu(self) -> None:
        html = _read("index.html")
        app_js = _read("app.js")
        self.assertIn('id="projects-filter-input"', html)
        self.assertIn('id="projects-new-toggle"', html)
        self.assertIn('id="create-project-details"', html)
        self.assertIn('id="projects-pinned-strip"', html)
        header_fn = app_js[app_js.index("function renderProjectHeader") : app_js.index("function overviewSection")]
        self.assertIn("Run an operation", header_fn)
        self.assertIn("function closeMenu()", header_fn)
        self.assertIn("Pin project", header_fn)
        self.assertIn("Unpin project", header_fn)
        self.assertIn("Recent runs", app_js)
        self.assertIn("Project files", app_js)

    def test_operations_catalogue_filters_sort_favourites_and_availability(self) -> None:
        html = _read("index.html")
        ops_js = _read("opsView.js")
        for ident in ("ops-search", "ops-category-filters", "ops-sort", "ops-view-toggle", "ops-catalogue"):
            self.assertIn(f'id="{ident}"', html)
        for token in (
            "inqoris-op-favourites",
            "inqoris-op-recent",
            "function opRequirementsText",
            "function opOutputText",
            "function opAvailability",
            "Needs settings",
            "Unavailable",
            "Available",
        ):
            self.assertIn(token, ops_js)

    def test_execution_workspace_advanced_section_and_tab_guard(self) -> None:
        html = _read("index.html")
        ops_js = _read("opsView.js")
        for ident in (
            "operation-history-btn",
            "operation-fields",
            "operation-advanced",
            "operation-advanced-summary",
            "operation-advanced-fields",
        ):
            self.assertIn(f'id="{ident}"', html)
        self.assertIn("if (liveExecutionId !== executionId) return;", ops_js)
        self.assertIn("Advanced options (", ops_js)
        self.assertIn("advDetails.open = false;", ops_js)
        self.assertIn("Current step: ", ops_js)

    def test_results_eight_ordered_sections_safe_rendering_and_caveat(self) -> None:
        ops_js = _read("opsView.js")
        section_ids = [
            "result-sec-summary",
            "result-sec-findings",
            "result-sec-files",
            "result-sec-evidence",
            "result-sec-recommendations",
            "result-sec-limitations",
            "result-sec-export",
            "result-sec-technical",
        ]
        positions = [ops_js.index(f'"{sid}"') for sid in section_ids]
        self.assertEqual(positions, sorted(positions), "Result sections must appear in exact 1..8 order")
        self.assertIn("result-technical-details", ops_js)
        self.assertIn("Show raw JSON output (developer details)", ops_js)
        self.assertIn("Zero recorded findings does not mean the code is defect free or secure.", ops_js)
        self.assertIn("Download Markdown", ops_js)
        self.assertIn("Download JSON", ops_js)
        self.assertIn("Copy JSON", ops_js)
        self.assertIn("Search findings...", ops_js)
        self.assertNotIn("innerHTML", ops_js)
        self.assertNotIn("insertAdjacentHTML", ops_js)


if __name__ == "__main__":
    unittest.main()
