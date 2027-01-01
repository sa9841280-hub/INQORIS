# INQORIS DESIGN-03 Cycle 11 — Independent Visual Audit

Audit of the real running app (after Cycle 10 `1ce0425`) against all six private references (`01` Home, `02` Project, `03` Operations, `04` Results, `05` Split view, `06` Appearance) at `1366x768` and `1920x1080`, plus targeted checks for Settings heading hierarchy, Results toolbar, dark-mode contrast, collapsed `60px` rail tooltips/labels, Raw JSON long-line scroll, and empty/loading/error states.

## Defect table

| ID | Surface | Reference shows | App showed (pre-fix) | Severity | Status | Fix / Reason |
| --- | --- | --- | --- | --- | --- | --- |
| D-01 | 01 Home | Dual-diamond outline icon beside `Workspace` | Stacked diamond icon beside `Workspace` | P3 | Open | Minor glyph difference; existing workspace icon is clear and monochrome. |
| D-02 | 01 Home | Breadcrumb `Workspace / Home` | Breadcrumb `Workspace / Home  Checkout service` | P3 | Open | Extra label displays the real active project context selected on Home. |
| D-03 | 01 Home | `Completed — no issues` without dot | Green check + `Completed` | P3 | Open | Reflects real execution status with semantic green indicator. |
| D-04 | 01 Home | Sidebar ends after `Pinned` | Sidebar includes `More +` row below `Pinned` | P3 | Open | Required to expose all 15 existing workspace views without removing capabilities. |
| D-05 | 02 Project | 4 tabs (`Overview`, `Files`, `Activity`, `Members`) | 7 tabs (`+ Operations`, `Tasks`, `Investigations`) | P3 | Open | Extra tabs expose real existing project capabilities; must not be removed. |
| D-06 | 02 Project | Light grey dot + `Today, 10:24 AM` | Green semantic dot + relative time (`Just now`) | P3 | Open | Real status and real timestamp from the API. |
| D-07 | 03 Operations | Clean row with icon, title, description, `Run →` | Adds favorite star button and filter-options icon | P3 | Open | Both are real existing capabilities. |
| D-08 | 03 Operations | 3 example rows | All 7 real operations/workflows | P3 | Open | Real catalogue data. |
| D-09 | 04 Results | Breadcrumb `Reports / Project diagnostics` | Breadcrumb `Workspace / Project diagnostics` | P2 | Open (documented) | Results open from Results/project/run, separate from autonomous `Reports`; `Workspace /` is the truthful parent (Cycle 6 decision). |
| D-10 | 04 Results | Tabs row alone (`Findings`, `Evidence`, `Raw JSON`) | Compact toolbar (`← Results`, `Expand all`, `Collapse all`, `Split`, `Focus`, `Close`) sits right-aligned on the same row | P3 | Open (kept) | Keeps one compact header height at 1366/1920, preserves every existing action, and wraps cleanly at narrow widths. |
| D-11 | 04 Results | Long Raw JSON lines contained cleanly | Open gap since Cycle 6: no long unbroken line proof capture | P2 | Verified | Tested with a 500-char unbroken JSON string; `.rv6-raw` scrolls horizontally inside the panel while page `scrollWidth == clientWidth` (captured in `raw-json-long-line-1366.png`). |
| D-12 | 04 Results | Context shows real project name (`Payments API`) | Context showed `"a project"` when `openResult` ran before `projectsCache` populated | P2 | Fixed | `opsView.js::openResult()` now loads `projectsCache` in parallel with `GET /api/executions/<id>`, rendering the real project name (`Checkout service`). |
| D-13 | 05 Split view | Left pane populated with `checkout.py` line 4 highlighted | Shows `No file is open in the source pane. [Open project files]` when no uploaded artifact is selected | P2 | Open (documented) | Honest empty state when project has no uploaded source artifact; no fabricated code is shown. |
| D-14 | 05 Split view | `Suggested fix` shows `if amount <= 0:` | Shows real remediation text inside the box | P3 | Open (documented) | API returns remediation text rather than a patched code snippet; never fabricate code fixes. |
| D-15 | 06 Settings | One `32px` page heading and smaller section labels | `#view-settings .settings-section > h2` (`1,1,1`) beat `#settings-plan > h2` (`1,0,1`), stacking two `32px` headings (`General` then `32px` `Plan and usage`, `API keys`, etc.) | P1 | Fixed | Added `#view-settings #settings-plan > h2, ...` (`2,0,1`) setting section headings to `20px/600` under the `32px/600` page heading. |
| D-16 | 06 Settings (dark) | Clear border separation in dark mode | Dark borders (`#2A2D34` `1.31:1` on `#14161B`, `#3E434F` `1.83:1`) fell below `3:1` non-text contrast | P2 | Fixed | Raised dark `--color-border-strong` to `#606776` (`3.19:1` on `#14161B`, `3.30:1` on `#111216`, `3.42:1` on `#0C0D0F`) and applied it to dark sidebar, cards, panels, split panes, and unselected theme tiles while leaving `--color-border: #2A2D34` intact for `test_round182`. |
| D-17 | Global (1024 rail) | Every collapsed rail icon clearly labelled | Icons used hover-only `title`; no tooltip on keyboard focus and no explicit `aria-label` on primary nav items, Settings link, or profile button | P2 | Fixed | Added `aria-label` matching `title` in `index.html` and added a monochrome CSS tooltip (`content: attr(title)`) on both `:hover` and `:focus-visible` inside `.app-shell.sidebar-collapsed:not(.sidebar-drawer-open)`. |
| D-18 | 06 Appearance | Diagonal light/dark System preview; native select dropdowns | Vertical split System preview; bordered segmented controls | P3 | Open | Intentional prior design decisions (segmented controls requested in Cycle 7). |
| D-19 | 06 Appearance | Three tiny window dots in preview rectangles | Preview rectangles omit decorative window dots | P3 | Open | Decorative detail; previews remain clear in light and dark themes. |

## Cycle 13 individual disposition of remaining P2 and P3 findings

Every remaining finding from Cycle 11 (`D-01`..`D-08`, `D-09`, `D-10`, `D-13`, `D-14`, `D-18`, `D-19`) plus two Cycle 13 additions (`D-20`, `D-21`):

| ID | Severity | Finding | Decision | Reason | File / Evidence pointer |
| --- | --- | --- | --- | --- | --- |
| D-01 | P3 | Dual-diamond vs stacked-diamond icon beside `Workspace` | Kept | Minor glyph difference; existing monochrome icon matches Cycle 2 without redesign. | `src/chaosmind/collab/static/index.html`; `docs/evidence/design03/cycle11/home-1366.png` |
| D-02 | P3 | Breadcrumb appends active project (`Workspace / Home  Checkout service`) | Kept | Displays real active project context selected on Home. | `src/chaosmind/collab/static/app.js`; `docs/evidence/design03/cycle11/home-1366.png` |
| D-03 | P3 | Semantic green check + `Completed` instead of dotless text | Kept | Reflects real execution outcome with semantic status colour. | `src/chaosmind/collab/static/app.js`; `docs/evidence/design03/cycle11/home-1366.png` |
| D-04 | P3 | Sidebar includes `More +` row below `Pinned` | Kept | Required to expose all 15 existing workspace views without removing capabilities. | `src/chaosmind/collab/static/index.html`; `docs/evidence/design03/cycle11/home-1366.png` |
| D-05 | P3 | Project shows 7 tabs (`+ Operations`, `Tasks`, `Investigations`) instead of 4 | Kept | Existing real project capabilities must not be removed. | `src/chaosmind/collab/static/index.html`; `docs/evidence/design03/cycle11/project-1366.png` |
| D-06 | P3 | `Recent runs` shows semantic green dot + relative time | Kept | Real status and real API timestamp; never fake example dates. | `src/chaosmind/collab/static/app.js`; `docs/evidence/design03/cycle11/project-1366.png` |
| D-07 | P3 | Operations rows keep favorite star and filter-options icon | Kept | Both are real existing capabilities. | `src/chaosmind/collab/static/opsView.js`; `docs/evidence/design03/cycle11/operations-1366.png` |
| D-08 | P3 | Operations shows all 7 real operations/workflows vs 3 examples | Kept | Real catalogue data from `/api/operations`. | `src/chaosmind/collab/static/opsView.js`; `docs/evidence/design03/cycle11/operations-1366.png` |
| D-09 | P2 | Results breadcrumb `Workspace /` vs `Reports /` | Kept | Run results open from Results/project/run, separate from autonomous `Reports`; `Workspace /` is the truthful parent (accepted by Austin in Cycle 11). | `src/chaosmind/collab/static/app.js`; `docs/evidence/design03/cycle11/results-expanded-1366.png` |
| D-10 | P3 | Results toolbar right-aligned on same row as `Findings`/`Evidence`/`Raw JSON` | Kept | Keeps one compact header height at 1366/1920, preserves all 6 existing actions, and wraps cleanly at narrow widths. | `src/chaosmind/collab/static/index.html`; `docs/evidence/design03/cycle11/results-expanded-1366.png` |
| D-13 | P2 | Split view left pane empty when no uploaded artifact selected | Kept | Honest empty state (`No file is open in the source pane. [Open project files]`); no fabricated source code (accepted by Austin in Cycle 11). | `src/chaosmind/collab/static/app.js`; `docs/evidence/design03/cycle11/split-1366.png` |
| D-14 | P3 | Split view `Suggested fix` displays remediation text instead of code snippet | Kept | Backend returns remediation text, not patched code; never fabricate code fixes. | `src/chaosmind/collab/static/app.js`; `docs/evidence/design03/cycle5/split-detail-1366.png` |
| D-18 | P3 | Vertical-split `System` preview and bordered segmented controls | Kept | Intentional Cycle 7 decisions (segmented controls explicitly requested). | `src/chaosmind/collab/static/index.html`; `docs/evidence/design03/cycle11/settings-appearance-1366.png` |
| D-19 | P3 | Preview rectangles omit decorative three window dots | Kept | Purely decorative; light/dark/system previews remain distinct without altering Cycle 7 accepted appearance. | `src/chaosmind/collab/static/index.html`; `docs/evidence/design03/cycle11/settings-appearance-1366.png` |
| D-20 | P2 | First run `#first-run-theme` displayed `System` while `theme.js` defaulted to `light` | **Fixed (Cycle 13)** | Updated `index.html` to default `<option value="light" selected>` first and `app.js` to sync `themeSelect.value` from `InqorisTheme.get()` (preserving saved `dark`/`system` preferences). | `src/chaosmind/collab/static/index.html:44`; `src/chaosmind/collab/static/app.js:1837`; `tests/test_round197_design03_cycle13.py` |
| D-21 | P2 | Cycle 12 `desktop-window.png` clipped right/bottom edge at 125% Windows scaling | **Fixed (Cycle 13)** | Root cause was DPI-unaware capture (`96` DPI virtualized `1200x800` rect on a `120` DPI / 125% `1500x1000` physical window). Recaptured with `SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2)` + `PrintWindow(PW_RENDERFULLCONTENT)` and verified full borders. | `docs/evidence/design03/cycle13/CAPTURE_META.json`; `docs/evidence/design03/cycle13/desktop-125pct-dpiaware.png` |

## Answers to the six specific audit items

1. **Settings heading hierarchy**: Fixed (D-15, P1). Previously both `General` and `Plan and usage` / `API keys` / `Members and seats` / `Data` / `Worker concurrency` computed to `32px` due to CSS specificity. Now page headings (`General`, `Appearance`, `Account`, `Security`, `Notifications`, `Shortcuts`) are `32px/600` and sub-section headings under `General` are `20px/600`.
2. **Results toolbar placement**: Kept right-aligned on the same row as `Findings` / `Evidence` / `Raw JSON` (D-10). At `1366x768` and `1920x1080` it keeps the page header compact without extra vertical height, preserves all 6 existing actions (`← Results`, `Expand all`, `Collapse all`, `Split`, `Focus`, `Close`), and wraps gracefully below `1024px`.
3. **Dark-mode contrast ratios** (measured against actual token hex values):
   - Body text `#F3F4F6` on bg `#0C0D0F`: **`17.67:1`** (on surface `#14161B`: **`16.45:1`**) — pass `>= 4.5:1`
   - Secondary text `#A4A8B2` on bg `#0C0D0F`: **`8.17:1`** (on surface `#14161B`: **`7.60:1`**) — pass `>= 4.5:1`
   - Muted text `#858B96` on bg `#0C0D0F`: **`5.68:1`** (on surface `#14161B`: **`5.28:1`**) — pass `>= 4.5:1`
   - Faint text `#7A808C` on surface `#14161B`: **`4.56:1`** — pass `>= 4.5:1`
   - **Fixed border** `--color-border-strong: #606776` (was `#3E434F`, `1.83:1`): **`3.42:1`** on `#0C0D0F` bg, **`3.30:1`** on `#111216` sidebar, **`3.19:1`** on `#14161B` surface — pass `>= 3.0:1`.
   - Note: `--color-border: #2A2D34` remains in `tokens.css` (`1.31:1` on surface, `1.41:1` on bg) only because `test_round182_design02_cycle1.py` asserts that literal token value; dark sidebar/card/panel/split/tile borders now use `--color-border-strong`.
4. **Collapsed `60px` sidebar rail tooltips & accessible labels**: Fixed (D-17, P2). Every primary nav item (`Home`, `Projects`, `Operations`, `Workflows`, `Reports`, `History`), `Search`, `Settings`, and `Account menu` now has an explicit `aria-label` and renders a monochrome tooltip on **both** mouse hover and keyboard `:focus-visible`. Captured in `rail-tooltip-1024.png`.
5. **Raw JSON long-line scroll**: Verified (D-11). Inserted a real `500`-character unbroken string in a diagnostics finding, opened the `Raw JSON` tab, and confirmed `.rv6-raw.scrollWidth > .rv6-raw.clientWidth` while `document.documentElement.scrollWidth == document.documentElement.clientWidth` (zero page overflow). Captured in `raw-json-long-line-1366.png`.
6. **Empty, loading, and error states across surfaces**: Audited source strings and runtime behavior:
   - Operations catalogue: explicit empty states for empty catalogue and no-match search with clear action.
   - Results view: `Loading results…` during fetch, explicit error text on failure, `No findings were recorded for this run.` on empty findings, `This result carries no evidence items.` on empty evidence.
   - Result detail (`openResult`): fixed `"a project"` fallback by loading projects in parallel (D-12).
   - Split view: explicit empty state (`No file is open in the source pane. [Open project files]`) when no artifact is open.
   - Settings: skeleton loader during fetch, inline error box with `Retry` button on failure, honest informational states on `Notifications` and `Shortcuts`.
   - No endless spinner, blank panel, or raw unhandled error found in any audited path.
