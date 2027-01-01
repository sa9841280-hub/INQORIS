"""Round 191 / INQORIS DESIGN-03 Cycle 6: result and diagnostics view (reference 04)."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "chaosmind" / "collab" / "static"
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from chaosmind.collab.server import create_server  # noqa: E402

EVIDENCE = ROOT / "docs" / "evidence" / "design03" / "cycle6"


def _read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


class ResultViewCycle6Tests(unittest.TestCase):
    def test_result_view_markup_has_no_workspace_strip_and_keeps_controls(self) -> None:
        html = _read("index.html")
        start = html.index('id="view-result"')
        end = html.index('id="view-split"', start)
        view = html[start:end]
        self.assertNotIn("doc-tab-strip", view)
        for ident in (
            'id="result-title"', 'id="result-meta"', 'id="result-export-btn"',
            'id="result-tab-findings"', 'id="result-tab-evidence"', 'id="result-tab-raw"',
            'id="result-panel-findings"', 'id="result-panel-evidence"', 'id="result-panel-raw"',
            'id="result-back-btn"', 'id="result-expand-all"', 'id="result-collapse-all"',
            'id="result-split-btn"', 'id="result-focus-btn"', 'id="result-close-btn"',
        ):
            self.assertIn(ident, view)
        for token in (
            'role="tablist"', 'role="tab"', 'role="tabpanel"',
            'aria-selected="true"', 'aria-controls="result-panel-findings"',
            'class="rv6-export"', '<span>Export</span>', "<svg",
        ):
            self.assertIn(token, view)

    def test_breadcrumb_and_title_use_real_result_name(self) -> None:
        app = _read("app.js")
        self.assertIn('resultName: ""', app)
        self.assertIn("function setResultName(text)", app)
        branch = app[app.index('if (name === "result")') : app.index('if (name === "result")') + 220]
        self.assertIn('addLink("Workspace", "/", "discover")', branch)
        self.assertIn('addCurrent(state.resultName || "Result")', branch)
        self.assertIn("setResultName: setResultName", app)
        ops = _read("opsView.js")
        self.assertIn('var titleText = operationLabel(row.operation);', ops)
        self.assertIn("window.InqorisApp.setResultName(titleText)", ops)

    def test_tabs_switch_state_and_panels(self) -> None:
        ops = _read("opsView.js")
        for token in (
            'var RESULT_TAB_KEY = "inqoris_result_tab";',
            "function savedResultTab()",
            'window.sessionStorage.getItem(RESULT_TAB_KEY)',
            'window.sessionStorage.setItem(RESULT_TAB_KEY, tab)',
            "function setResultTab(tab, persist)",
            'document.querySelectorAll("[data-result-tab]")',
            "setResultTab(resultTabState, false);",
            "btn.setAttribute(\"aria-selected\", active ? \"true\" : \"false\");",
            'panel.setAttribute("hidden", "")',
            'panel.removeAttribute("hidden")',
        ):
            self.assertIn(token, ops)
        html = _read("index.html")
        for label in ("Findings", "Evidence", "Raw JSON"):
            self.assertIn(label, html)
        self.assertIn("renderResultFindingsPanel", ops)
        self.assertIn("renderResultEvidencePanel", ops)
        self.assertIn("renderResultRawPanel", ops)

    def test_findings_cards_expand_collapse_and_chevron_contract(self) -> None:
        ops = _read("opsView.js")
        for token in (
            'el("details", { class: "rv6-card finding-item", open: idx === 0 ? true : null })',
            'el("summary", { class: "rv6-card-head finding-summary" }',
            "rv6-card-chev",
            "rv6-card-title",
            "rv6-warn",
            "rv6-card-body",
            "No findings were recorded for this run.",
            "Zero recorded findings does not mean the code is defect free or secure.",
            'document.querySelectorAll("#result-body details").forEach(function (d) { d.open = true; })',
            'document.querySelectorAll("#result-body details").forEach(function (d) { d.open = false; })',
        ):
            self.assertIn(token, ops)
        html = _read("index.html")
        self.assertIn('title="Expand all findings"', html)
        self.assertIn('title="Collapse all findings"', html)
        css = _read("styles.css")
        block = css[css.index("DESIGN-03 Cycle 6: result and diagnostics view") :]
        for token in (
            ".rv6-card-head",
            "height: 64px;",
            "transition: background var(--duration-fast) var(--ease-standard);",
            ".rv6-card-head:hover { background: var(--color-surface-muted); }",
            ".rv6-card-chev",
            "transform: rotate(-45deg);",
            "transition: transform var(--duration-fast) var(--ease-standard);",
            ".rv6-card[open] > .rv6-card-head .rv6-card-chev { transform: rotate(45deg); }",
            "html.reduce-motion .rv6-card-chev { transition: none; }",
        ):
            self.assertIn(token, block)

    def test_findings_map_real_fields_with_honest_dash(self) -> None:
        ops = _read("opsView.js")
        model_fn = ops[ops.index("function resultFindingModel(f, idx)") : ops.index("function resultSlug(text)")]
        for token in (
            "f.message || f.title",
            "f.file || f.path",
            "f.evidence",
            "f.remediation || f.recommendation",
            "path: file ? (line ? String(file) + \":\" + line : String(file)) : \"\"",
        ):
            self.assertIn(token, model_fn)
        render_fn = ops[ops.index("function renderResultFindingsPanel(container, model)") : ops.index("function renderResultEvidencePanel(container, model)")]
        for token in (
            '"Path"', '"Evidence"', '"Suggested correction"',
            'f.path || "\\u2014"',
            'f.evidence || "\\u2014"',
            'f.remediation || "\\u2014"',
            "Copy finding",
            "Open in split view",
            "finding-split-btn",
            "window.InqorisApp.openSplitView",
        ):
            self.assertIn(token, render_fn)
        # No hardcoded sample finding content from the reference.
        for forbidden in ("checkout.py", "SyntaxError", "payments/", "Missing dependency manifest", "requirements.txt"):
            self.assertNotIn(forbidden, ops)
        self.assertNotIn("checkout.py", _read("app.js"))

    def test_real_status_context_and_counts(self) -> None:
        ops = _read("opsView.js")
        status_fn = ops[ops.index("function resultStatusLabel(status)") : ops.index("function resultStatusTone(status)")]
        for token in ('return "Completed";', 'return "Failed";', 'return "Running";', 'return "Queued";', 'return "Cancelled";'):
            self.assertIn(token, status_fn)
        render_fn = ops[ops.index("function renderResultV6(row)") : ops.index("function openResult(executionId)")]
        for token in (
            'var countText = findings.length ? (findings.length + " finding" + (findings.length === 1 ? "" : "s")) : "No findings";',
            'var contextText = terminal ? (statusWord + " \\u00b7 " + countText) : statusWord;',
            'opsSvg("folder", 18)',
            "rv6-context-project",
            "rv6-context-sep",
            "rv6-status-dot",
            "var titleText = operationLabel(row.operation);",
            "currentResultModel = model;",
        ):
            self.assertIn(token, render_fn)
        self.assertIn('opsSvg("folder", 18)', ops)

    def test_evidence_and_raw_json_use_real_result(self) -> None:
        ops = _read("opsView.js")
        ev_fn = ops[ops.index("function renderResultEvidencePanel(container, model)") : ops.index("function renderResultRawPanel(container, model)")]
        for token in (
            "var rows = model.findings.filter(function (f) { return !!f.evidence; });",
            "This result carries no evidence items.",
            "rv6-evidence-title",
            "rv6-evidence-text",
            "rv6-evidence-source",
            "Open project history",
        ):
            self.assertIn(token, ev_fn)
        raw_fn = ops[ops.index("function renderResultRawPanel(container, model)") : ops.index("function renderResultV6(row)")]
        for token in (
            "model.json",
            'id: "result-raw-json"',
            "Copy summary",
            "Download Markdown",
            "Download JSON",
            "Copy JSON",
            "downloadFile(model.slug + \".json\", model.json",
            "rv6-run-meta",
            'text: "Run " + String(model.executionId || "")',
        ):
            self.assertIn(token, raw_fn)
        render_fn = ops[ops.index("function renderResultV6(row)") : ops.index("function openResult(executionId)")]
        self.assertIn("json: JSON.stringify(payload, null, 2)", render_fn)
        self.assertIn('api("/api/executions/" + encodeURIComponent(executionId))', ops)
        css = _read("styles.css")
        block = css[css.index("DESIGN-03 Cycle 6: result and diagnostics view") :]
        for token in (
            ".rv6-raw",
            "font-family: var(--font-mono);",
            "font-size: 13px;",
            "white-space: pre;",
            "overflow-x: auto;",
            "max-width: 100%;",
        ):
            self.assertIn(token, block)

    def test_export_button_downloads_real_result_json(self) -> None:
        ops = _read("opsView.js")
        self.assertIn('var resultExport = $("result-export-btn");', ops)
        export_block = ops[ops.index('var resultExport = $("result-export-btn");') : ops.index('document.querySelectorAll("[data-result-tab]")')]
        self.assertIn("if (currentResultModel) downloadFile(currentResultModel.slug + \".json\", currentResultModel.json, \"application/json;charset=utf-8\");", export_block)
        html = _read("index.html")
        self.assertIn('id="result-export-btn" class="rv6-export"', html)
        self.assertIn('title="Download the result JSON"', html)
        css = _read("styles.css")
        block = css[css.index("DESIGN-03 Cycle 6: result and diagnostics view") :]
        for token in (
            ".rv6-export",
            "height: 40px;",
            "background: var(--color-surface);",
            "border: 1px solid var(--color-border);",
            "border-radius: 8px;",
            "font-size: 15px;",
            "font-weight: 500;",
        ):
            self.assertIn(token, block)

    def test_result_view_light_visual_contract(self) -> None:
        css = _read("styles.css")
        tokens = _read("tokens.css")
        self.assertIn("--color-border-subtle: #EAEAEA;", tokens)
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b|rgb\(|hsl\(", re.sub(r"#[a-zA-Z][\w-]*", "", css)))
        block = css[css.index("DESIGN-03 Cycle 6: result and diagnostics view") :]
        for token in (
            ".rv6-title",
            "font-size: 32px;",
            "font-weight: var(--weight-semibold);",
            ".rv6-context-sep",
            "width: 1px;",
            ".rv6-tabs .rv6-tab",
            "color: var(--color-text-secondary);",
            ".rv6-tabs .rv6-tab.active",
            "font-weight: var(--weight-semibold);",
            "border-bottom-color: var(--color-text);",
            "border-bottom: 1px solid var(--color-border);",
            ".rv6-cards",
            "gap: 8px;",
            ".rv6-card",
            "border: 1px solid var(--color-border);",
            "border-radius: 10px;",
            ".rv6-card-title",
            "font-size: 17px;",
            "font-weight: 500;",
            ".rv6-card-body { padding: 0 20px 4px; }",
            ".rv6-row",
            "grid-template-columns: 210px minmax(0, 1fr);",
            "border-top: 1px solid var(--color-border-subtle);",
            ".rv6-row-label",
            "font-size: 15px;",
            ".rv6-row-value",
            "font-size: 17px;",
            "width: 22px;",
            "border-radius: 50%;",
            ".rv6-evidence-row",
            ".rv6-empty",
        ):
            self.assertIn(token, block)
        self.assertNotIn("gradient", block)
        self.assertNotIn("box-shadow", block)

    def test_cycle6_capture_meta(self) -> None:
        meta_path = EVIDENCE / "CAPTURE_META.json"
        self.assertTrue(meta_path.is_file(), "missing cycle6/CAPTURE_META.json")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        self.assertEqual(meta.get("console_errors"), 0)
        shots = {Path(s["file"]).name: s for s in meta.get("screenshots", [])}
        for name in (
            "results-findings-expanded-1366.png", "results-findings-collapsed-1366.png",
            "results-evidence-1366.png", "results-raw-json-1366.png",
            "results-findings-expanded-1920.png", "results-findings-collapsed-1920.png",
            "results-evidence-1920.png", "results-raw-json-1920.png",
        ):
            self.assertIn(name, shots)
            self.assertTrue((EVIDENCE / name).is_file(), f"missing {name}")
            self.assertEqual(shots[name]["overflow_px"], 0, name)
        checks = meta["checks"]
        self.assertEqual(checks["results_1366_default"]["titleFont"], "32px / 600")
        self.assertEqual(checks["results_1366_default"]["cards"]["openCount"], 1)
        self.assertEqual(checks["results_1366_collapsed"]["cards"]["openCount"], 0)
        self.assertEqual(checks["results_1366_default"]["row"]["labels"], ["Path", "Evidence", "Suggested correction"])
        self.assertEqual(checks["results_1366_default"]["row"]["labelWidth"], 210)
        self.assertEqual(checks["results_1366_default"]["row"]["borderTop"], "1px rgb(234, 234, 234)")
        self.assertEqual(checks["results_1366_default"]["exportBtn"]["rect"]["h"], 40)
        self.assertEqual(checks["results_1366_default"]["exportBtn"]["radius"], "8px")
        self.assertEqual(checks["export"]["findings_count"], checks["real_run"]["findings_count"])
        self.assertTrue(checks["export"]["matches_api_output"])
        self.assertEqual(checks["tab_restored_on_return"], "Evidence")
        self.assertEqual(checks["card_state_after_tab_switch"]["openCount"], 1)
        self.assertEqual(checks["expand_collapse_all"]["expanded"], checks["real_run"]["findings_count"])
        self.assertEqual(checks["expand_collapse_all"]["collapsed"], 0)
        self.assertFalse(checks["results_1366_default"]["stripVisible"])
        self.assertEqual(len(checks["results_1366_evidence"]["evidence"]["rows"]), 3)
        self.assertEqual(checks["results_1366_evidence"]["evidence"]["rows"][0]["text"], "if amount <= 0")
        self.assertTrue(checks["results_1366_raw"]["raw"]["startsWithBrace"])
        self.assertEqual(checks["results_1366_raw"]["raw"]["overflowX"], "auto")
        self.assertEqual(checks["results_1366_raw"]["raw"]["font"], '13px "Cascadia Mono"')


class ResultPermissionCycle6Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="r191-c6-")
        self._old_root = os.environ.get("CHAOSMIND_ANALYSIS_ROOT")
        os.environ["CHAOSMIND_ANALYSIS_ROOT"] = self.tmp
        self.httpd, self.svc = create_server(
            db_path=os.path.join(self.tmp, "platform.db"),
            storage_dir=os.path.join(self.tmp, "uploads"),
            host="127.0.0.1",
            port=0,
        )
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self) -> None:
        for fn in (self.httpd.shutdown, self.httpd.server_close, self.svc.close):
            try:
                fn()
            except Exception:
                pass
        self.thread.join(timeout=5)
        if self._old_root is None:
            os.environ.pop("CHAOSMIND_ANALYSIS_ROOT", None)
        else:
            os.environ["CHAOSMIND_ANALYSIS_ROOT"] = self._old_root
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _req(self, method: str, path: str, body=None, token=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Accept", "application/json")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw.decode("utf-8")) if raw else None)

    def test_private_result_stays_hidden_from_other_user(self) -> None:
        _, owner = self._req("POST", "/api/auth/register", {
            "username": "owner1", "email": "owner1@example.com",
            "display_name": "Owner One", "password": "DemoPassword123!",
        })
        _, other = self._req("POST", "/api/auth/register", {
            "username": "other1", "email": "other1@example.com",
            "display_name": "Other One", "password": "DemoPassword123!",
        })
        _, project = self._req("POST", "/api/projects", {
            "name": "Private project", "visibility": "private",
        }, token=owner["token"])
        _, ex = self._req("POST", f"/api/projects/{project['id']}/executions", {
            "domain": "software_debugging",
            "operation": "project.diagnostics",
            "request": {"root": self.tmp},
            "idempotency_key": "r191-perm",
        }, token=owner["token"])
        status, detail = self._req("GET", f"/api/executions/{ex['id']}", token=owner["token"])
        self.assertEqual(status, 200)
        self.assertEqual(detail["id"], ex["id"])
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self._req("GET", f"/api/executions/{ex['id']}", token=other["token"])
        self.assertIn(caught.exception.code, (403, 404))
        caught.exception.close()


if __name__ == "__main__":
    unittest.main()
