"""Round 189 / INQORIS DESIGN-03 Cycle 4: operations catalogue (reference 03)."""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "chaosmind" / "collab" / "static"


def _read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


class OperationsCatalogueCycle4Tests(unittest.TestCase):
    def test_operations_page_structure(self) -> None:
        html = _read("index.html")
        view = html[html.index('id="view-operations"') : html.index('id="view-operation"')]
        for token in (
            'class="ops-page"',
            'class="ops-heading"',
            "<h1 class=\"ops-heading\">Operations</h1>",
            'class="ops-search-field"',
            'id="ops-search"',
            'placeholder="Find an operation..."',
            'aria-label="Find an operation"',
            'id="ops-search-clear"',
            'id="ops-category-filters"',
            'role="tablist"',
            'id="ops-catalogue"',
            'id="ops-empty"',
            'id="ops-options"',
            'id="ops-sort"',
            'id="ops-view-toggle"',
        ):
            self.assertIn(token, view)
        # The old subtitle and card toolbar are gone from the page header.
        self.assertNotIn("Registered operations loaded from the workspace catalogue", view)
        self.assertNotIn("ops-toolbar", view)

    def test_operations_tabs_and_category_mapping_from_real_group_metadata(self) -> None:
        ops_js = _read("opsView.js")
        for token in (
            "OP_FILTERS",
            'key: "all", label: "All"',
            'key: "diagnostics", label: "Diagnostics"',
            'key: "code", label: "Code"',
            'key: "logs", label: "Logs"',
            "function opCategoryOf",
            'group === "project analysis"',
            'group === "code review"',
            'group === "logs"',
            "renderCategoryChips",
            'role: "tab"',
            '"aria-selected"',
            '"data-category"',
            'class: "ops-tab"',
            "inqoris-op-filter",
            "sessionStorage",
        ):
            self.assertIn(token, ops_js)
        # Category comes from real metadata only, never from name guessing for the tabs.
        cat_fn = ops_js[ops_js.index("function opCategoryOf") : ops_js.index("function opRunBlocked")]
        self.assertNotIn("op.name", cat_fn)

    def test_catalogue_rows_search_and_empty_states(self) -> None:
        ops_js = _read("opsView.js")
        for token in (
            "function renderCatalogue",
            "function renderCatalogueEmpty",
            "function syncSearchClear",
            "function clearOpsSearch",
            "function reloadCatalogue",
            'class: "ops-row-v3 ops-item"',
            '"data-operation": op.name',
            "ops-row-icon",
            "ops-row-name",
            "ops-row-desc",
            "ops-run-btn",
            '"data-run-operation": op.name',
            'el("span", { text: "Run" })',
            'opsSvg("arrow", 16)',
            "evt.key === \"Escape\"",
            "No operation matches",
            "The workspace catalogue returned no operations.",
            "Reload catalogue",
            "Clear search",
            "Show all operations",
        ):
            self.assertIn(token, ops_js)
        # Search runs against real operation label/name and description only.
        render_fn = ops_js[ops_js.index("function renderCatalogue(filterText)") : ops_js.index("function showCatalogue")]
        self.assertIn("op.label + \" \" + op.description + \" \" + op.name", render_fn)
        # Whole row is a click target that opens the real operation configuration.
        self.assertIn("row.addEventListener(\"click\"", render_fn)
        self.assertIn("openWorkspace(op.name)", render_fn)

    def test_run_permission_behaviour_uses_availability_with_disabled_run(self) -> None:
        ops_js = _read("opsView.js")
        blocked_fn = ops_js[ops_js.index("function opRunBlocked") : ops_js.index("var OPS_ICONS")]
        self.assertIn("op.available === false", blocked_fn)
        self.assertIn("op.needs_settings", blocked_fn)
        self.assertIn("cannot run now", blocked_fn)
        self.assertIn("needs settings before it can run", blocked_fn)
        render_fn = ops_js[ops_js.index("function renderCatalogue(filterText)") : ops_js.index("function showCatalogue")]
        self.assertIn("var blocked = opRunBlocked(op);", render_fn)
        self.assertIn('"aria-disabled": blocked ? "true" : "false"', render_fn)
        self.assertIn("disabled: blocked ? true : null", render_fn)
        self.assertIn("if (blocked) return;", render_fn)
        self.assertIn("title: blocked ||", render_fn)
        # Catalogue comes only from the authorised /api/operations endpoint.
        ensure_fn = ops_js[ops_js.index("function ensureCatalogue") : ops_js.index("function projectName")]
        self.assertIn('api("/api/operations")', ensure_fn)
        # Existing availability helpers and tokens are preserved.
        for token in ("function opAvailability", "Needs settings", "Unavailable", "Available",
                      "inqoris-op-favourites", "function opRequirementsText", "function opOutputText"):
            self.assertIn(token, ops_js)

    def test_operations_breadcrumb_workspace_operations(self) -> None:
        app_js = _read("app.js")
        branch = app_js[app_js.index('if (name === "operations")') : app_js.index('if (name === "operations")') + 220]
        self.assertIn('addLink("Workspace", "/", "discover")', branch)
        self.assertIn('addCurrent("Operations")', branch)

    def test_operations_catalogue_light_visual_contract(self) -> None:
        css = _read("styles.css")
        block = css[css.index("DESIGN-03 Cycle 4: operations catalogue") :]
        for token in (
            ".ops-heading",
            "font-size: 32px",
            "font-weight: 600",
            ".ops-search-field",
            "height: 54px",
            "border-radius: 8px",
            "left: 16px",
            "width: 18px",
            ".ops-tab.active::after",
            "height: 2px",
            "min-height: 72px",
            ".ops-row-v3:hover { background: var(--color-surface-muted); }",
            "font-size: 17px",
            "font-weight: 500",
            ".ops-row-desc",
            "font-size: 15px",
            "color: var(--color-text-secondary)",
            ".ops-row-v3 button:focus-visible",
            "outline: 2px solid var(--color-accent)",
        ):
            self.assertIn(token, block)
        self.assertNotIn("gradient", block)
        row_block = block[block.index(".ops-row-v3 {") : block.index(".ops-grid-v3")]
        self.assertNotIn("box-shadow", row_block)


if __name__ == "__main__":
    unittest.main()
