"""Round 190 / INQORIS DESIGN-03 Cycle 5: split view (reference 05) and no workspace strip."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "chaosmind" / "collab" / "static"


def _read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


class SplitViewCycle5Tests(unittest.TestCase):
    def test_workspace_tab_strip_lives_only_in_split_route_markup(self) -> None:
        html = _read("index.html")
        split_start = html.index('<section id="view-split"')
        split_end = html.index('<section id="view-settings"')
        before_split = html[:split_start]
        inside_split = html[split_start:split_end]
        for ident in ("doc-tab-strip", "doc-tab-scroll", "doc-tab-fade-left", "doc-tab-fade",
                      "doc-tab-more", "doc-tab-menu", "split-toggle-btn", "split-layout-btn",
                      "quad-toggle-btn", "focus-mode-btn", "split-divider", "split-pane-2"):
            self.assertNotIn(f'id="{ident}"', before_split, f"{ident} must not live in the app shell")
            self.assertIn(f'id="{ident}"', inside_split, f"{ident} must live in the split view section")
        self.assertIn('id="split-legacy" class="split-legacy hidden" aria-hidden="true" hidden', inside_split)
        # Single-pane operation/result views own no workspace tab strip.
        for view_id, next_id, prefix in (("view-operation", "view-results", "operation"), ("view-result", "view-split", "result")):
            start = html.index(f'id="{view_id}"')
            end = html.index(f'id="{next_id}"', start)
            self.assertNotIn("doc-tab-strip", html[start:end])
            for control in ("-split-btn", "-focus-btn", "-close-btn"):
                self.assertIn(f'id="{prefix}{control}"', html[start:end])

    def test_single_pane_close_split_focus_controls_and_strip_retired(self) -> None:
        app = _read("app.js")
        self.assertIn('"split", "settings"]', app)  # APP_VIEWS includes split
        for token in (
            "function applyWorkspaceLayout",
            "var useQuad = false;",
            "var useSplit = false;",
            "function closeSinglePaneDoc",
            "function openSplitFromDocView",
            "operation-close-btn", "result-close-btn",
            "operation-split-btn", "result-split-btn",
            "operation-focus-btn", "result-focus-btn",
            "toggleFocusMode",
            "function wireSinglePaneDocControls",
            "closeSinglePaneDoc();",
            "popstate",
            "inqorisDocReturn",
            "function dropActiveDocTab",
            "dropActiveDocTab();",
        ):
            self.assertIn(token, app)
        # Project menu "Open in split view" opens the split route through openSplitView.
        menu_block = app[app.index("function renderProjectHeader") : app.index("function overviewSection")]
        self.assertIn("openSplitView({slug: project.slug, projectId: project.id})", menu_block)
        # Files tab can open a real artifact in the split view left pane.
        artifacts_block = app[app.index("function loadArtifacts") : app.index("function loadVersions")]
        self.assertIn("Open in split view", artifacts_block)
        self.assertIn("artifactId: a.id", artifacts_block)

    def test_split_route_breadcrumb_and_real_data_sources(self) -> None:
        app = _read("app.js")
        for token in (
            "split: \"Split view\"",
            "function parseSplitRoute",
            "/^#\\/projects\\/([^\\/]+)\\/split",
            "function maybeOpenSplitRoute",
            "function openSplitView",
            "inqorisView: \"split\"",
            "function loadSplitData",
            "function splitFindLatestFinding",
            "/api/projects/\" + encodeURIComponent(projectId) + \"/executions?limit=50\"",
            "\"/api/executions/\" + encodeURIComponent(executionId)",
            "/api/artifacts/\" + encodeURIComponent(artifact.id)",
            "/api/files/\" + encodeURIComponent(fileId) + \"/download\"",
            "function splitExtractFindings",
            "function splitFindingTitle",
            "finding.evidence",
            "finding.remediation",
            "addCurrent(\"Split view\")",
            "openSplitView: openSplitView",
        ):
            self.assertIn(token, app)
        crumb = app[app.index('if (name === "split")') : app.index('if (name === "operations")')]
        self.assertIn('addLink("Projects", "/", "projects")', crumb)
        self.assertIn('addCurrent("Split view")', crumb)
        # No hardcoded sample content from the reference.
        for fake in ("checkout.py", "Payments API", "SyntaxError in", "Amount must be positive"):
            self.assertNotIn(fake, app)
        ops = _read("opsView.js")
        self.assertIn("getResultContext: function", ops)
        self.assertIn("Open in split view", ops)
        self.assertIn("window.InqorisApp.openSplitView", ops)
        self.assertNotIn("innerHTML", ops)

    def test_split_panes_tabs_source_viewer_and_finding_detail(self) -> None:
        html = _read("index.html")
        split = html[html.index('<section id="view-split"') : html.index('<section id="view-settings"')]
        for token in (
            'id="split-workspace"',
            'id="split-left-pane"',
            'id="split-left-tabs"',
            'id="split-left-body"',
            'id="split-v5-divider"',
            'role="separator"',
            'aria-orientation="vertical"',
            'aria-valuenow="50"',
            'tabindex="0"',
            'id="split-v5-grip"',
            'id="split-right-pane"',
            'id="split-right-tabs"',
            'id="split-right-body"',
            'id="split-pane-3"',
            'id="split-pane-4"',
        ):
            if token == 'id="split-v5-grip"':
                self.assertIn('class="split-v5-grip"', split)
            else:
                self.assertIn(token, split)
        app = _read("app.js")
        for token in (
            "function renderSplitTabs",
            "split-pane-tab active",
            "aria-selected",
            "split-pane-tab-icon",
            "split-pane-tab-close",
            "function closeSplitPaneTab",
            "function renderSplitLeft",
            "function renderSplitRight",
            "function renderSourceView",
            "src-row",
            "src-gutter",
            "src-code",
            "is-error",
            "function splitTokenize",
            "tok-kw",
            "diag-detail",
            "diag-badge",
            "diag-title",
            "diag-message-box",
            "diag-explain",
            "diag-sep",
            "diag-fix-label",
            "diag-fix-box",
            "diag-fix-gutter",
            "Suggested fix",
            "function splitEmptyState",
            "No diagnostics finding is recorded for this project.",
            "This artifact has no readable text content in the workspace.",
            "No file is open in the source pane.",
            "This project has no source files in the workspace.",
        ):
            self.assertIn(token, app)

    def test_split_resize_drag_keyboard_min_width_and_session_persistence(self) -> None:
        app = _read("app.js")
        for token in (
            "SPLIT_RATIO_KEY = \"inqoris_split_ratio\"",
            "sessionStorage.setItem(SPLIT_RATIO_KEY",
            "sessionStorage.getItem(SPLIT_RATIO_KEY",
            "function splitWorkspaceBounds",
            "Math.min(0.45, 320 / avail)",
            "Math.min(b.max, Math.max(b.min, ratio))",
            "function applySplitRatio",
            "aria-valuenow",
            "function setSplitRatio",
            "function wireSplitV5",
            "divider.addEventListener(\"mousedown\"",
            "document.addEventListener(\"mousemove\", onMove)",
            "document.addEventListener(\"mouseup\", onUp)",
            "evt.key === \"ArrowLeft\"",
            "evt.key === \"ArrowRight\"",
            "evt.key === \"Home\"",
            "setSplitRatio(0.5, true)",
            "is-dragging",
        ):
            self.assertIn(token, app)

    def test_split_light_visual_contract(self) -> None:
        css = _read("styles.css")
        tokens = _read("tokens.css")
        self.assertIn("--color-text-faint: #A0A0A0;", tokens)
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b|rgb\(|hsl\(", re.sub(r"#[a-zA-Z][\w-]*", "", css)))
        block = css[css.index("DESIGN-03 Cycle 5: split view") :]
        for token in (
            ".split-legacy { display: none !important; }",
            ".split-workspace",
            "grid-template-columns: 1fr 16px 1fr;",
            "height: calc(100vh - var(--topbar-height) - 92px);",
            ".split-pane-v5",
            "border: 1px solid var(--color-border);",
            "border-radius: 10px;",
            ".split-pane-tabs",
            "background: var(--color-surface-muted);",
            ".split-pane-tab",
            "font-size: 15px;",
            "border-radius: 8px 8px 0 0;",
            ".split-pane-tab.active",
            "background: var(--color-surface);",
            ".split-pane-tab-close",
            "font-size: 16px;",
            ".split-v5-divider",
            "cursor: col-resize;",
            "width: 1px;",
            ".split-v5-grip",
            ".src-row",
            "height: 24px;",
            ".src-gutter",
            "color: var(--color-text-faint);",
            "font-size: 13px;",
            "border-right: 1px solid var(--color-border);",
            ".src-row.is-error { background: var(--color-error-soft); }",
            ".diag-detail { padding: 20px; }",
            ".diag-title { margin: 0; font-size: 19px; font-weight: 600;",
            ".diag-message-box",
            ".diag-explain",
            "font-size: 15px;",
            "color: var(--color-text-secondary);",
            ".diag-sep",
            ".diag-fix-label",
            "font-weight: 600;",
            ".diag-fix-box",
            ".diag-fix-gutter",
        ):
            self.assertIn(token, block)
        self.assertNotIn("gradient", block)
        self.assertNotIn("box-shadow", block)


if __name__ == "__main__":
    unittest.main()
