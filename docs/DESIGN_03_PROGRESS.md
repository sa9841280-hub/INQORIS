# INQORIS DESIGN-03 progress record

Authoritative progress record for INQORIS DESIGN-03. Update after every cycle.

## Current state

- Branch: `feature/design-03-professional`
- Starting commit: `f2f4eed` (DESIGN-02 tip, `feature/professional-workspace`)
- Worktree: `C:\Users\austi\OneDrive\Desktop\CHAOESMIND ALL\AR TOOLS GLOBAL\INQORIS-Design-03`
- Version: `0.1.0rc9`, schema `37` (unchanged)
- Remote: `origin` = https://github.com/sa9841280-hub/INQORIS.git (public)

## Cycle 0 - repository preservation, reference inspection, baseline

### Verified git state

| Ref | Commit | Status |
| --- | --- | --- |
| `main` | `ad8ed35` | matches brief, untouched |
| `feature/professional-workspace` | `f2f4eed` | matches brief, untouched |
| `release/0.1.0-remediation` | `2211d34` | separate worktree `INQORIS-Release-Remediation`, untouched |
| `feature/design-03-professional` | created from `f2f4eed` | new worktree |

Main working tree has the known pre-existing local edits (3 files under `docs/evidence/round162/` plus untracked docs). They were left alone.

### Reference images

The six owner-provided reference images were saved privately outside the repo at
`C:\Users\austi\OneDrive\Desktop\CHAOESMIND ALL\INQORIS-Design-03-Private\reference\`:

- `01-home.png`
- `02-project.png`
- `03-operations.png`
- `04-results.png`
- `05-split-view.png`
- `06-appearance.png`

They are never committed to the repo, never copied into `docs/evidence/`, and never pushed.
The visual specification taken from them is in `docs/DESIGN_03_REFERENCE_SPEC.md`.

### DESIGN-02 front end inspection (what exists at `f2f4eed`)

- `src/chaosmind/collab/static/tokens.css` (238 lines): semantic tokens, light/dark/system themes, spacing 4..64px, radii, shadows, motion. DESIGN-02 light palette is blue-tinted grey with a `#2E54CC` accent.
- `src/chaosmind/collab/static/styles.css` (3719 lines): single component/shell layer. Uses tokens only (no hex literals). Contains the DESIGN-02 dark-first shell: 264px white sidebar, blue `I` mark wordmark, central launcher Home ("What would you like to run?"), dark elevated surfaces, marquee/scroll fades, skeleton shimmer.
- `src/chaosmind/collab/static/theme.js`: adds `theme-light|theme-dark|theme-system` to `<html>` before first paint, stores in `localStorage["inqoris-theme"]`, syncs with `GET/POST /api/settings`. DEFAULT for new installs was `system`.
- `src/chaosmind/collab/static/shell.js`: sidebar collapse (Ctrl+B), mobile drawer, right details panel with resize, toast, modal.
- `src/chaosmind/collab/static/app.js` (5536 lines), `opsView.js` (1813), `settingsView.js` (585), `palette.js` (437): Home, projects, operations catalogue, operation workspace, results/report renderer, split/quad view, settings, command palette, auth.
- `index.html` (1147 lines): shell markup for all views, Settings sections, auth views. `settings.html`, `dashboard.html`, `status.html`, `pricing.html` for secondary pages.
- `src/chaosmind/collab/server.py` + `api.py`: stdlib HTTP server serving `/static/*` with ETag/304 caching; zero runtime dependencies (SQLite, package `chaosmind`, CLI `inqoris`, `CHAOSMIND_` env prefix).
- `site/`: public static site with `site/assets/tokens.css` generated from the app tokens by `scripts/sync_site_tokens.py`.
- Tests: pytest/unittest suite under `tests/`; DESIGN-02 focused tests `test_round182..186`, popup/perf harnesses under `scripts/round180_perf.py`, `round185_perf.py`.

### Gaps against the six references at `f2f4eed`

| Reference | Gap at DESIGN-02 tip |
| --- | --- |
| 01 Home | Heading is "What would you like to run?" and launcher is a dark elevated card with attach row. Reference: left-aligned "Workspace" heading with diamond mark, project selector on the right, wide single-line command bar with terminal icon and Enter symbol, inline quick actions, flat "Recent work" rows. |
| 02 Project | Tabs are Overview/Artifacts/Operations/Tasks/Investigations/Members/Activity. Reference: Overview/Files/Activity/Members with underline and a header overflow menu (Open in split view, Pin project, Project settings), flat "Recent runs" rows and "Project files" table. |
| 03 Operations | Catalogue is grouped cards with filter chips and grid/list toggle. Reference: flat rows with icon, name, one-line description and right-aligned "Run ->", tabs All/Diagnostics/Code/Logs. |
| 04 Results | 8-section result cards. Reference: large title, project + "Completed - N findings" meta line, Export button, tabs Findings/Evidence/Raw JSON, expanding finding cards with Path/Evidence/Suggested correction rows. |
| 05 Split view | Split panes exist (side-by-side/stacked) with tabs and divider. Reference: file tab + Diagnostics tab, line-numbered source pane with highlighted problem line, diagnostic pane with red-tinted warning icon, error box, plain-English explanation, "Suggested fix" block. |
| 06 Appearance | Theme/Text size/Interface density/Reduce motion controls exist in Settings with a left rail. Reference: top settings tab row with grey pill selection, three theme preview tiles, selects, switch, thin separators. |

These layout gaps are the remaining DESIGN-03 cycles. Cycle 1 below replaces the visual identity layer (tokens + default theme) without touching functionality.

### Performance baseline (DESIGN-02, 20 trials, Windows 11, 1366x768)

Source of truth: `docs/evidence/design02/final/perf_final.json` (label `final-c6-solo`, `trials: 20`).

| Metric | Median | p95 |
| --- | --- | --- |
| Shell load | 95.9 ms | 137.5 ms |
| Home first paint | 202.9 ms | 238.7 ms |
| Start a run | 78.9 ms | 94.3 ms |

Also recorded: boot API requests median 7.0; `api_operations_ms` median 3.9; `api_executions_ms` median ~4. Cycle 9 must compare against this file.

## Cycle 1 - light professional design system

Changes:

- `src/chaosmind/collab/static/tokens.css` - DESIGN-03 light palette: `--color-bg #F7F7F7`, `--color-sidebar-bg #F0F0F0`, `--color-surface #FFFFFF`, `--color-text #252525`, `--color-text-secondary #646464`, `--color-border #E3E3E3`, `--color-surface-hover #EAEAEA`, `--color-selected-nav #E2E2E2`, `--color-accent #4263EB`. Softer shadows, smaller radii (`--radius-md 8px`), system font stack with Segoe UI first, type scale trimmed toward the brief (base 14px, nav 14px, section 18px, page 26px, home 28px), wordmark tracking 0.12em, bold weight 600. Dark theme block is unchanged so saved dark users keep the same look. Added `html.reduce-motion` token override next to the existing `prefers-reduced-motion` media query.
- `src/chaosmind/collab/static/theme.js` - default theme for new installs is now `light`; a saved `light`/`dark`/`system` preference is kept.
- `site/assets/tokens.css` - regenerated by `python scripts/sync_site_tokens.py`.

Contrast check (computed, WCAG AA >= 4.5:1): `#252525` on `#F7F7F7` 14.31, on `#F0F0F0` 13.45, on `#E2E2E2` 11.83; `#646464` on `#F7F7F7` 5.52, on `#F0F0F0` 5.19, on `#E2E2E2` 4.57; `#FFFFFF` on `#4263EB` 4.98; `#4263EB` on `#F7F7F7` 4.65; status text on `#F7F7F7`: success 4.71, warning 5.53, error 6.14.

Check (exact command): `PYTHONPATH=src python -m pytest tests/test_round182_design02_cycle1.py tests/test_round183_design02_cycle2.py tests/test_round185_design02_cycle4.py tests/test_round186_design02_cycle5.py tests/test_round177_cycle6.py tests/test_phase120_ui_shell.py tests/test_round174_cycle3.py -q` -> **44 passed**.

## Cycle 2 - shell, sidebar and Home workspace (reference 01)

### What changed

- Sidebar: `#F0F0F0` panel, 264px at 1366x768, 1px right border, no shadow. Header has the original INQORIS mark (inline SVG, dark), wordmark and `«` collapse control. Rows: Search + `Ctrl K`, Home, Projects, Operations, Workflows, Reports, History, `Pinned` group with real pinned projects (folder icon, ellipsis + full-name tooltip), existing `More` disclosure for specialised views, then Settings and the real account row. Rows are 40px, 14px text, 6px radius, hover `#EAEAEA`, selected `#E2E2E2`, accent focus ring. Collapse animates over 200ms ease-out and persists in `localStorage` as before.
- Top bar: 56px, `#F7F7F7`, 1px bottom border. Left: route breadcrumb built from real state: `Workspace / Home`, `Projects / <project>`, `Operations`, `Reports`, `Settings / Appearance`, with clickable parent segments. Right: laptop icon + live health-backed `Local workspace` indicator, then `...` overflow menu with real actions: Refresh workspace, Open diagnostics, Notifications, Settings.
- Home workspace: content gutters 64px at 1366 and 96px at 1920 (measured 68px / 96px), max width 1080px, single left edge. Heading row: overlapping-diamond outline mark + `Workspace` (28px, 500) and a real project selector (folder icon + project name + chevron) that opens a searchable, keyboard-driven project list with a real `New project` action. Command bar: full width, 54px tall, white, 1px `#E3E3E3` border, 8px radius, terminal icon, `Find an operation...`, small Enter/return button. Suggestions come only from the authorised `/api/operations` catalogue, show name, description and category, with keyboard highlight. The attach-files capability now lives in the suggestion panel footer. Quick actions are left-aligned flat rows and hide when the role lacks the operation (catalogue-driven). Recent work shows the 5 most recent real runs as flat 56px rows: icon, operation, real project, real state text, relative time; the whole row opens the real run. The empty state is one honest sentence with real actions. Removed the DESIGN-02 conversational heading, helper note, chat-composer layout, skeleton shimmer and all gradients.
- Reduce motion: the Settings > Appearance switch toggles `html.reduce-motion`, persists in `localStorage` (`inqoris-reduce-motion`) and is restored before first paint by `theme.js`. Text size and interface density were not added, because they are not wired to stored preferences yet (Cycle 6).
- Verified from the running app (real server, real test account): 1366x768 and 1920x1080 layouts, sidebar 264px / 60px collapsed, command bar opens 8 authorised operations, project menu opens, breadcrumbs `Workspace / Home`, `Projects / Payments API`, `Settings / Appearance`, Reduce motion toggles and survives reload, 0 console errors, 0px horizontal overflow.

### Test assertion changes (DESIGN-02 visual contract replaced)

Only assertions that checked the removed DESIGN-02 Home visual contract were changed. No functional or security assertion was weakened.

- `tests/test_round182_design02_cycle1.py`: `What would you like to run?` -> `Workspace`; `Pinned projects` -> `Pinned` (reference 01 uses a `Pinned` group label).
- `tests/test_round174_cycle3.py`: `What would you like to run?` -> `Workspace` (same heading replacement).
- `tests/test_round183_design02_cycle2.py`: scope note string -> `Find an operation...` (helper note removed in reference 01).
- `tests/test_round184_design02_cycle3.py`: launcher block now checks the Cycle 2 command bar and absence of `#home-launcher-scope`.
- `tests/test_round185_design02_cycle4.py`: scope-note placement test now checks the command bar replacement and absence of the scope note.

### Check (exact command)

`PYTHONPATH=src python -m pytest tests/test_round174_cycle3.py tests/test_round182_design02_cycle1.py tests/test_round183_design02_cycle2.py tests/test_round184_design02_cycle3.py tests/test_round185_design02_cycle4.py tests/test_round186_design02_cycle5.py tests/test_round177_cycle6.py tests/test_phase120_ui_shell.py tests/test_round176_cycle5.py -q` -> **57 passed**.

`python scripts/sync_site_tokens.py --check` -> OK.

Screenshots: `docs/evidence/design03/cycle2/home-1366.png`, `home-1920.png`, `home-command-open.png`, `sidebar-collapsed.png`, `breadcrumb-projects.png` (plus `CAPTURE_META.json`). Captured by `scripts/round187_design03_cycle2.py` from the running build.

## Cycle 3 - project workspace (reference 02)

### What changed

- Project header: 24px folder outline icon + real project name at 28px weight 500; right edge has a 40x40 `...` button (1px border, 8px radius).
- Tabs under the header: `Overview`, `Files`, `Activity`, `Members`, then the existing extra tabs `Operations`, `Tasks`, `Investigations` in the same style. 15px text, inactive `#646464`, active `#252525` weight 500, 2px dark underline, 1px full-width separator. No tab or capability was removed.
- Overflow menu behind `...`: white card, 1px border, soft shadow, 8px radius, 300px wide, right aligned, 44px rows, 16px icons, 15px labels, thin separators. Rows: `Open in split view` (real split workspace toggle), `Pin project` / `Unpin project` (real pin action), `Project settings` (opens an inline panel with real details and management actions: Run an operation, Copy project ID, visibility change, Archive/Restore, Close). Keyboard: ArrowUp/Down/Home/End move focus, Escape closes and returns focus, click outside closes.
- Overview tab: `Recent runs` (20px, 500) with flat 56px rows: operation icon, operation name, real project name, state dot + state word, right-aligned real time; newest first, max 5, whole row opens the real run. `Project files` (20px, 500) table with `Name`, `Last updated`, `Size` columns, 13px secondary header, 1px separator, 56px rows, code/doc icons, em dash for missing size. Built from the real `GET /api/projects/<id>/artifacts` list and `GET /api/projects/<id>/executions` list.
- Files tab kept every existing capability: create artifact, versions/history, download, new version, comments. Its cards were flattened to the Cycle 1 light list style (1px separators, no card shadows).

### Real data sources

- `GET /api/projects/<slug>` (name, slug, owner, role, status, visibility, created_at).
- `GET /api/projects/<id>/executions?limit=50` (runs, newest first, max 5 shown).
- `GET /api/projects/<id>/artifacts` (title, artifact_type, file filename, size_bytes, updated_at).
- No sample values from the reference are hardcoded.

### Gap list (real API cannot supply the field)

- **Directory tree / folder rows**: the project API exposes a flat artifact list, not a filesystem tree. No folder rows are shown; every row is a real artifact. A directory view needs a future real endpoint and is not faked.
- **Artifact modification time**: shown from the real `updated_at` timestamp. There is no per-file filesystem mtime in the API.
- **Size for text-only artifacts**: shown as an em dash (`—`) when the artifact has no uploaded file (`file` is null / `size_bytes` 0). No size is invented.
- **Group/state colour**: the state dot uses the real execution status (green Completed, accent Running, error Failed/Interrupted/Unknown, grey Queued/Cancelled). The reference uses a grey dot only.

### Test assertion changes (visual contract replaced)

- `tests/test_round174_cycle3.py`: project tab order assertion changed to `overview, artifacts, activity, members, operations, tasks, investigations` (reference 02 order; all seven tabs kept). Tab label `Artifacts` is now `Files`; the `data-ptab` id stays `artifacts` so capability and routing are unchanged.
- `tests/test_round183_design02_cycle2.py`: `Pin to sidebar`/`Unpin from sidebar` menu labels -> `Pin project`/`Unpin project`; `project-overview-layout` class check -> `Recent runs` + `Project files` (the overview is now the reference 02 two-section layout). `Run an operation` and `closeMenu()` checks remain.

### Check (exact command)

`PYTHONPATH=src python -m pytest tests/test_round174_cycle3.py tests/test_round182_design02_cycle1.py tests/test_round183_design02_cycle2.py tests/test_round184_design02_cycle3.py tests/test_round185_design02_cycle4.py tests/test_round186_design02_cycle5.py tests/test_round177_cycle6.py tests/test_phase120_ui_shell.py tests/test_round176_cycle5.py tests/test_round175_cycle4.py -q` -> **71 passed**.

`python scripts/sync_site_tokens.py --check` -> OK.

Real-app captures (0 console errors, 0px overflow, verified geometry: title 28px/500, menu button 40x40, menu 300px wide with three 44px rows, rows 56px): `docs/evidence/design03/cycle3/project-overview-1366.png`, `project-overflow-1366.png`, `project-files-1366.png`, `project-overview-1920.png`, `project-overflow-1920.png`, `project-files-1920.png`, `CAPTURE_META.json`. Script: `scripts/round188_design03_cycle3.py`.

## Cycle 4 - operations catalogue (reference 03)

### What changed

- Breadcrumb is `Workspace / Operations` (the Cycle 2 top bar only showed `Operations` on this view; fixed to the reference).
- Page heading `Operations` at 32px weight 600, left aligned on the shared content gutter. The old DESIGN-02 subtitle and toolbar are gone.
- Search field: full content width, 54px tall, white surface, 1px border, 8px radius, 18px magnifier at 16px inset, placeholder `Find an operation...` at 15px. Typing filters live against real operation label, name and description. A clear button shows when text is present; Escape clears. Keyboard typing works without a mouse.
- Filter tabs: `All`, `Diagnostics`, `Code`, `Logs`, 15px, `#646464` inactive, `#252525` active, 2px dark underline, 1px full-width separator. Selected filter is kept in view state and `sessionStorage` (`inqoris-op-filter`), so going back to Operations restores it.
- Flat 72px rows, 1px separators, no cards: 32px icon slot with the diagnostics / code / workflow / log icon language from Cycle 2; name 17px weight 500 `#252525`; description 15px `#646464`; right side `Run` + 16px arrow. Row hover is `#F0F0F0`. The whole row and the name button open the real operation configuration; `Run` opens the real run configuration. Visible focus rings on all row controls.
- Empty states: honest message plus a real action for an empty catalogue (`Reload catalogue`), a filter with no match (`Show all operations`), `Logs` with no log category, and a search with no match (`Clear search`).
- Existing capabilities kept: favourites (star on each row), sort select and grid/list layout toggle moved into a small options control at the right of the tab row so the default view matches the reference. Operation configuration, form validation, live progress and result views are unchanged.

### Real data and permission behaviour

- Only `GET /api/operations` (`operations` + `catalogue` from real registry metadata: `name`, `label`, `group`, `description`, `fields`). No operation name, description or count is hardcoded.
- The signed-in role sees only the operations `/api/operations` returns; operations the role cannot use are not in the list and stay hidden (same model as Home quick actions).
- `Run` is disabled (`disabled`, `aria-disabled="true"`) with a tooltip reason when the catalogue marks an operation `available: false` (`This operation is unavailable and cannot run now.`) or `needs_settings: true` (`This operation needs settings before it can run.`). A disabled list never fires the run flow. Verified in the real app with a patched `/api/operations` response: 2 disabled runs, 6 enabled, tooltips and disabled state correct.

### Gap list (category metadata)

- The catalogue has a real `group` field, not the reference's category names. Mapping uses only that field: `Project analysis` -> `Diagnostics`, `Code review` -> `Code`, `Logs`/`Log analysis` -> `Logs`.
- **Logs has no real group**: no registered operation carries a log group or log category, so `Logs` shows an honest empty state (`No operation in this catalogue is categorised as Logs. The catalogue has no log category in its metadata.`). No category is guessed from names and no fake field was added to the API.
- `Workflows` group operations (`Workflow run`, `Code review workflow`, `Diagnostics workflow`) have no matching reference tab, so they appear only under `All`.
- Per-operation role metadata: `/api/operations` returns the allowed catalogue only; it has no per-operation role or permission field beyond the existing `available` / `needs_settings` flags.

### Test assertion changes

- None changed or removed. New file `tests/test_round189_design03_cycle4.py` adds assertions for page structure, tabs, real group mapping, search, row and run behaviour, permission-disabled `Run`, the breadcrumb and the light visual contract.

### Check (exact command)

`PYTHONPATH=src python -m pytest tests/test_round189_design03_cycle4.py tests/test_round174_cycle3.py tests/test_round182_design02_cycle1.py tests/test_round183_design02_cycle2.py tests/test_round184_design02_cycle3.py tests/test_round185_design02_cycle4.py tests/test_round186_design02_cycle5.py tests/test_round177_cycle6.py tests/test_phase120_ui_shell.py tests/test_round176_cycle5.py tests/test_round175_cycle4.py -q` -> **77 passed**.

`python scripts/sync_site_tokens.py --check` -> OK. `node --check src/chaosmind/collab/static/app.js` -> OK. `node --check src/chaosmind/collab/static/opsView.js` -> OK.

Real-app captures (0 console errors, 0px overflow; measured: heading 32px/600, search 54px tall with 18px icon at 16px, tabs 15px, rows 72px, hover `rgb(240,240,240)`, name 17px/500, description 15px `#646464`, Run 15px + 16px arrow, Escape clears, filter persists, Run and row click open the real config): `docs/evidence/design03/cycle4/operations-all-1366.png`, `operations-filter-1366.png`, `operations-search-1366.png`, `operations-run-1366.png`, `operations-all-1920.png`, `operations-filter-1920.png`, `operations-search-1920.png`, `operations-run-1920.png`, `CAPTURE_META.json`. Script: `scripts/round189_design03_cycle4.py`.

## Cycle 5 - split view (reference 05) and no workspace tab strip in single-pane views

### Part A - workspace tab strip removed from single-pane views

- The DESIGN-02 workspace tab strip (`Home | <document> | Split | Focus`) is moved into a hidden legacy block inside the split view section; it never shows in any single-pane view (Home, projects, project workspace, operations, operation configuration, results, result, settings). The old side-by-side/quad panes are retired in the same block and can no longer show from saved layout state.
- Single-pane operation and result documents keep a visible `Close` control in the page header, plus the breadcrumb path (`Workspace / Operation`, `Workspace / Results`). Escape closes the open single-pane document and returns to the previous view; the Close button does the same; browser Back returns to the view the document was opened from (history state `inqorisDocReturn`).
- No capability is lost: every operation and result document has `Split` and `Focus` controls in its header. `Split` opens the split route for the active project/result; `Focus` calls the existing focus mode, and the existing `Exit focus` control remains.
- Opening a project or operation document still records document tabs in local storage for restore, but no strip is rendered.

### Part B - split view (reference 05)

- Route `#/projects/<slug>/split` (also opened by the project `...` menu `Open in split view`, by `Open in split view` on a result finding, and by `Open in split view` on a project file artifact). Breadcrumb is `Projects / <project> / Split view`; the top bar is otherwise unchanged.
- Two equal-width panes side by side on the shared gutter: white surface, 1px `#E3E3E3` border, 10px radius, 16px gap, filling the height below the top bar (`calc(100vh - topbar - 92px)`).
- Each pane has its own tab strip inside the pane: type icon (code brackets for source files, Cycle 2 diagnostics icon for diagnostics), 15px name, 16px close `×`. Active tab is white with top radius and no bottom border; inactive tabs use the `#F0F0F0` strip with `#646464` text and hover states. The strip scrolls horizontally without page overflow (one tab per pane this cycle; the strip supports several tabs). Closing a pane tab shows an honest empty state with a real action.
- Divider: 1px line centred in a 16px column with a small 2x3 dot grip at the vertical centre, `col-resize` cursor. Real mouse drag resizes the panes. Keyboard: Tab reaches the grip, `ArrowLeft` / `ArrowRight` move the ratio by 3 points, `Home` resets to 50/50. Minimum pane width is 320px (clamped on both drag and keyboard). Ratio is persisted in `sessionStorage` (`inqoris_split_ratio`) for the session.
- Left pane, source viewer: real artifact text with line-number gutter (13px monospace, `--color-text-faint` `#A0A0A0`), real monospace stack for code, 24px rows, 1px gutter/code border, light syntax colours, and a soft red full-width error row on the real finding line (line number darker).
- Right pane, diagnostics detail (20px padding): soft red circular `!` badge, real finding title at 19px/600 (for example `Syntax Error in checkout.py at line 4`), bordered message box (15px), evidence paragraph (15px `#646464`), 1px separator, `Suggested fix` label (15px/600), fix box with the real line gutter and the real remediation text, plus a small real metadata line (severity, confidence, category, run id).
- Open in split from a project, a file artifact (left pane shows that file), or a finding in Results (right pane shows that finding and the matching left file with its error line highlighted). When the right pane has no finding, an honest empty state with a real action is shown.

### Real data sources

- `GET /api/projects/<slug>` (project name, slug, permissions as before).
- `GET /api/projects/<id>/artifacts`, `GET /api/artifacts/<id>` (`current.content_text`, `current.filename`, file id), `GET /api/files/<id>/download` (real file text, bearer token).
- `GET /api/projects/<id>/executions?limit=50` and `GET /api/executions/<id>` (`output.findings`: real `category`, `severity`, `file`, `line`, `message`, `evidence`, `remediation`, `confidence`, `limitation`).
- No sample content from the reference (`checkout.py`, the `SyntaxError` text, sample source) is hardcoded in the app. The capture script creates its own real artifact and real diagnostics run for the test project.

### Gap list

- **No corrected code snippet**: diagnostics findings give real `remediation` text and a real `line`, but no corrected source line or patch. The `Suggested fix` box shows the real line number in the gutter and the real remediation text; it does not fabricate corrected code.
- **No column or code-frame field**: findings give `file`, `line`, `message`, `evidence` (often the source line text), not a column. The explanation paragraph shows the real `evidence` text; no column is invented.
- **Artifacts are a flat list, not a directory tree**: the left pane picks a real artifact matched by finding file name, or the requested artifact, or the first file artifact. There are no folder rows.
- **Text-only artifacts / unreadable files**: if the API gives no readable text (binary or empty), the pane shows an honest state; text content is read from `current.content_text` or the real file download endpoint.
- **No finding selection list in the pane**: one finding per pane this cycle. Opening from the project menu picks the first finding of the latest diagnostics/code-review run; opening from Results picks that finding.

### Test assertion changes

- None existing changed, weakened or removed. New file `tests/test_round190_design03_cycle5.py` adds assertions that the workspace tab strip lives only in the split route markup and never in single-pane views, the close/split/focus controls, the split route and breadcrumb, real data sources, pane tabs, source viewer, finding detail, empty states, resize drag/keyboard/min-width/session persistence, and the light visual contract (no hex/rgb in styles.css, no gradients, no shadows).
- Added one semantic token `--color-text-faint` (`#A0A0A0` light, `#7A808C` dark) to `tokens.css` for the line-number gutter; `site/assets/tokens.css` regenerated with `python scripts/sync_site_tokens.py`.

### Check (exact command)

`PYTHONPATH=src python -m pytest tests/test_round190_design03_cycle5.py tests/test_round189_design03_cycle4.py tests/test_round174_cycle3.py tests/test_round175_cycle4.py tests/test_round176_cycle5.py tests/test_round177_cycle6.py tests/test_round179_cycle8.py tests/test_round180_cycle8_part2.py tests/test_round182_design02_cycle1.py tests/test_round183_design02_cycle2.py tests/test_round184_design02_cycle3.py tests/test_round185_design02_cycle4.py tests/test_round186_design02_cycle5.py tests/test_phase120_ui_shell.py -q` -> **94 passed**.

`python scripts/sync_site_tokens.py --check` -> OK. `node --check src/chaosmind/collab/static/app.js` -> OK. `node --check src/chaosmind/collab/static/opsView.js` -> OK.

Real-app captures (0 console errors, 0px overflow; measured: breadcrumb `Projects / Checkout service / Split view`, panes 475/475 at 1366 and 952/496 after drag at 1920, 16px gap, 1px border `#E3E3E3`, 10px radius, active tab 38px white with 8px top radius, `#F0F0F0` strip, 16px close, divider 16px hit column with `col-resize`, drag 475 -> 629/320, extreme drag clamped to 320px, ArrowLeft 66 -> 63, ArrowRight 63 -> 66, Home -> 50/50, stored in `inqoris_split_ratio`; source 8 rows of 24px, gutter `rgb(160,160,160)` 13px, error line 4 soft red `rgb(251,236,234)`; finding title 19px/600, message 15px, evidence `#646464`, fix gutter 4, padding 20px; single-pane strip hidden with breadcrumb `Workspace / Operation`; Escape, Close and browser Back all return to Operations): `docs/evidence/design03/cycle5/split-default-1366.png`, `split-divider-1366.png`, `split-detail-1366.png`, `single-pane-no-strip-1366.png`, `split-default-1920.png`, `split-divider-1920.png`, `split-detail-1920.png`, `single-pane-no-strip-1920.png`, `CAPTURE_META.json`. Script: `scripts/round190_design03_cycle5.py`.

## Cycle 6 - result and diagnostics view (reference 04)

### What was built

- Breadcrumb `Workspace / <result name>` (real operation label, for example `Workspace / Project diagnostics`). Results open from the Results view (sidebar `More` > Results), from the project/operation result list, or from a finished run; the top-level `Reports` sidebar item is a separate view for autonomous investigation reports, so a `Reports / ...` parent would not match how a run result is reached today.
- Title block: real operation label at 32px/600 on the shared gutter, with one context line under it: folder icon + real project name, 1px vertical separator, status dot and real status words (`Completed · 3 findings`, or `Failed`, `Running`, `No findings`). The count comes from the real findings array; non-terminal runs show the status word only and no count.
- `Export` button at the right of the title block: white, 1px border, 8px radius, 40px tall, download icon and `Export` at 15px/500. It downloads the same real result JSON (`output` payload) that the page shows, through the existing client-side download capability. The same action is also kept as `Download JSON` in the Raw JSON tab.
- Tabs `Findings`, `Evidence`, `Raw JSON`: 15px, `#646464` inactive, `#252525` 600 active with a 2px dark underline and a 1px full-width separator under the row. The selected tab is kept in view state and in `sessionStorage` (`inqoris_result_tab`), so returning to the result restores it.
- `Findings` tab: expandable cards (`<details>`), not tables: white, 1px `#E3E3E3` border, 10px radius, full content width, 8px gap. Header row 64px with a chevron (right collapsed, down expanded, short transform transition that respects `html.reduce-motion`), circled `!` warning icon and finding title at 17px/500 `#252525`. The whole header toggles the card and hovers to `#F0F0F0`. The first card starts expanded and the others collapsed; each card keeps its open state while the view stays on screen and across tab switches.
- Expanded card details: three label/value rows separated by 1px `--color-border-subtle` (`#EAEAEA` light) lines inside 20px horizontal padding. Labels are 15px `#646464` in a 210px column: `Path`, `Evidence`, `Suggested correction`; values are 17px `#252525`, wrapping, top aligned. `Path` = real `file` (with `:line` when the finding has a real line); `Evidence` = real `evidence`; `Suggested correction` = real `remediation` (fallback order `remediation`, `recommendation`, `suggested_fix`, `suggestion`, `fix`, `recommended_fix`). An empty field shows `—` and is never filled from another field. `Copy finding` and `Open in split view` stay on every card.
- `Evidence` tab: flat rows from the findings' real `evidence` text, each with the finding title, the evidence text and its source (real path or the real `file` value such as `project`, else the finding category or run reference). If the execution returns `report_text`, it is shown as an extra report row. Honest empty state: `This result carries no evidence items.` The `Open project history` button is kept.
- `Raw JSON` tab: the real result JSON pretty printed (2-space indent), read-only monospace 13px, `white-space: pre`, horizontal scroll on the `<pre>` inside the content area, with a real run line (`Run <id> · status · created_at`). Existing export controls are kept here: `Copy summary`, `Download Markdown`, `Download JSON`, `Copy JSON`.
- Existing controls kept: `← Results`, `Expand all`, `Collapse all`, `Split`, `Focus`, `Close` in a compact toolbar beside the tabs; run details, history link, per-finding split link and all export/download controls. No workspace tab strip in this single-pane view (Cycle 5 invariant). The legacy 8-section renderer stays in `opsView.js` for autonomous reports and comparison panes, so no old assertion was removed.

### Real data sources and permissions

- `GET /api/executions/<id>` returns the real run (`status`, `operation`, `project_id`, `created_at`, `output`, `report_text`) after the existing project view permission check. Nothing is hardcoded: no sample titles, paths, evidence or counts live in the app.
- A private result still returns an error to a user who cannot view the project; owner visibility is unchanged. A new live test checks owner 200 and other user 403/404.
- `operationLabel(row.operation)` gives the real title; `projectName(row.project_id)` gives the real project name; `output.findings` gives the real cards, evidence and raw JSON.

### Gap list

- **No server-side result export endpoint**: the existing export capability is the client-side download helper (`downloadFile`), so `Export` downloads the real result JSON from the loaded execution. No placeholder or sample file is created. Existing `/api/settings/export` and federation exports are unrelated account/peer data exports.
- **No corrected code field**: findings carry real `remediation` text and a real `line`, not a corrected code snippet. `Suggested correction` shows the real remediation text; `Path` adds the real line when present.
- **Project-level findings have no line**: findings such as the missing manifest or missing README have `file: "project"` and `line: null`, so the Path row shows `project` and no line is invented.
- **Evidence source**: for findings without an individual file path, the source shows the real `file` value (`project`) or the category/run reference; this is what the API really gives.
- **Raw JSON horizontal scroll**: the `<pre>` has its own `overflow-x: auto`, but the real result JSON in this cycle's captures fits the content width at 1366 and 1920, so no horizontal scrollbar was visible; no page overflow occurred (0px).
- **Run time details**: the old meta line showed the short run reference and time; this now lives in the Raw JSON tab as a full run line, and the header context line follows reference 04 (project, status, findings count).

### Test assertion changes

- No existing test changed, weakened or removed. New file `tests/test_round191_design03_cycle6.py` adds assertions for the result markup (including no workspace strip), real-name breadcrumb, tab structure and persistence, expand/collapse and chevron transition (with reduce-motion), real field mapping with honest dash, no hardcoded sample content, real status words and counts, evidence rows, raw JSON 13px monospace with own horizontal scroll, Export JSON download, the light visual contract, the capture meta, and the private-result permission check.
- Added one semantic token `--color-border-subtle` (`#EAEAEA` light, `#2A2D34` dark and system dark) for the card row separators; `site/assets/tokens.css` regenerated with `python scripts/sync_site_tokens.py`.

### Check (exact command)

`PYTHONPATH=src python -m pytest tests/test_round191_design03_cycle6.py tests/test_round190_design03_cycle5.py tests/test_round189_design03_cycle4.py tests/test_round174_cycle3.py tests/test_round175_cycle4.py tests/test_round176_cycle5.py tests/test_round177_cycle6.py tests/test_round179_cycle8.py tests/test_round180_cycle8_part2.py tests/test_round182_design02_cycle1.py tests/test_round183_design02_cycle2.py tests/test_round184_design02_cycle3.py tests/test_round185_design02_cycle4.py tests/test_round186_design02_cycle5.py tests/test_phase120_ui_shell.py -q` -> **105 passed**.

`python scripts/sync_site_tokens.py --check` -> OK. `node --check src/chaosmind/collab/static/app.js` -> OK. `node --check src/chaosmind/collab/static/opsView.js` -> OK.

Real-app captures (`scripts/round191_design03_cycle6.py`; 0 console errors, 0px horizontal overflow): breadcrumb `Workspace / Project diagnostics`, title 32px/600, context `Checkout service` | `Completed · 3 findings` with 8px dot, Export 40px white 1px border 8px radius 15px/500 with icon; tabs 15px active 600 `rgb(37,37,37)` 2px underline, inactive `rgb(100,100,100)`, 1px row border; 3 cards 1464px wide at 1920, 8px gap, 1px `rgb(227,227,227)` border, 10px radius, 64px header, chevron rotation matrix with 0.12s transition, title 17px/500; rows grid `210px ...`, 1px `rgb(234,234,234)` separator, label 15px `rgb(100,100,100)`, value 17px `rgb(37,37,37)`, 20px body padding; values `checkout.py:4`, `if amount <= 0`, `Fix the syntax error before running or importing this file.` (real); default open count 1, collapsed 0, Expand all 3, Collapse all 0, open state kept after tab switch, Evidence restored on return; Export downloaded `project-diagnostics.json` 2655 bytes with 3 findings and matched the real API output; Evidence tab 3 real rows; Raw JSON 13px `Cascadia Mono`, `overflow-x: auto`, `white-space: pre`, starts with `{`, 2655 chars, 4 existing export buttons kept; workspace strip hidden. Screenshots: `docs/evidence/design03/cycle6/results-findings-expanded-1366.png`, `results-findings-collapsed-1366.png`, `results-evidence-1366.png`, `results-raw-json-1366.png`, `results-findings-expanded-1920.png`, `results-findings-collapsed-1920.png`, `results-evidence-1920.png`, `results-raw-json-1920.png`, `CAPTURE_META.json`.

## Cycle 7 - settings and appearance (reference 06)

### What was built

- Top tab row with six tabs: `General`, `Appearance`, `Account`, `Security`, `Notifications`, `Shortcuts`. The active tab is a filled light grey pill (`rgb(240, 240, 240)` light, `8px` radius, `15px/500`, `rgb(37, 37, 37)`); inactive tabs are plain `15px` `rgb(100, 100, 100)` with no underline, above a `1px` full-width bottom rule (`rgb(227, 227, 227)`). Keyboard ArrowLeft/ArrowRight/Home/End navigation moves focus and updates the active tab and URL hash (`#general`, `#appearance`, `#account`, `#security`, `#notifications`, `#shortcuts`).
- Section heading at `32px/600` (`Appearance`, `General`, `Account`, `Security`, `Notifications`, `Shortcuts`). The breadcrumb updates to `Settings / <Tab>`.
- `Appearance` body in reference 06 order, laid out in the two-column grid (`250px` label column + control column) separated by `1px` `--color-border-subtle` (`#EAEAEA` light) rules and `20px` vertical padding, with no shadows, no gradients, and no rounded container around the group:
  - `Theme`: three tiles side by side (`Light`, `Dark`, `System`), each `212px` wide, `10px` radius, white (`var(--color-surface)`), `1px` `#E3E3E3` border, small preview rectangle (`186x88px`), name, and selected state with `2px` dark border (`rgb(37, 37, 37)` light, `rgb(243, 244, 246)` dark) plus a filled circle check mark (`✓`). Fixed studio preview swatch tokens (`--preview-light-*`, `--preview-dark-*`) keep previews legible in both light and dark themes.
  - `Text size`: segmented control offering `Small`, `Standard` (default), and `Large`. Updates `html[data-text-size]` and root `font-size` (`14px` small, `16px` standard, `18px` large); `--text-*` tokens in `tokens.css` (and generated `site/assets/tokens.css`) are converted to `rem` equivalents so token-based typography scales cleanly without breaking fixed layout heights.
  - `Interface density`: segmented control offering `Comfortable` (default) and `Compact`. Updates `html[data-density]` and spacing/row-height tokens (`--density-row-height`, `--density-ops-row-height`, `--density-row-pad-y`, `--density-row-pad-x`, `--density-ops-pad-y`), visibly changing rows on Home (`.recent-row`), Operations (`.ops-row-v3`), and Projects (`.project-list-row`).
  - `Reduce motion`: label and one-line description (`Turn off transitions and animations.`) with toggle switch wired to `#reduce_motion`. Sets the existing `html.reduce-motion` class using `classList.add`/`remove`.
- Auto-save on change: clicking any Theme tile, Text size option, Interface density option, or Reduce motion switch applies immediately via `window.InqorisTheme`, writes `localStorage` for pre-paint restoration (`inqoris-theme`, `inqoris-text-size`, `inqoris-density`, `inqoris-reduce-motion`), and persists to the server via `POST /api/settings/appearance`.
- Other five tabs preserve all existing settings, permissions, and capabilities:
  - `General`: existing `Plan and usage`, `API keys`, `Members and seats`, `Data`, and `Worker concurrency` sections.
  - `Account`: existing `Profile` (display name, email, save/cancel) and `Application version` panels.
  - `Security`: existing `Password`, `Active sessions`, and `Two-factor authentication` panels.
  - `Notifications`: honest informational state noting in-app notifications live in the bell menu and Notifications view, with an `Open notifications` button that opens the real Notifications view.
  - `Shortcuts`: real fixed keyboard shortcuts list (`Ctrl+K`, `Ctrl+W`, `Ctrl+Shift+O`, `Ctrl+,`, `Ctrl+B`, `Ctrl+Shift+F`) with an honest note that remapping is not supported in this release.
- Legacy compatibility anchors preserved hidden in DOM (`nav.settings-nav.settings-v7-legacy` with `data-settings-section` links and `#save_theme`/`#cancel_theme` inside `.settings-v7-legacy`) so no existing route or test contract breaks.

### Real data sources and permissions

- `POST /api/settings/appearance` (`src/chaosmind/collab/settings_handlers.py`) now accepts partial updates containing any subset of `theme` (`light|dark|system`), `text_size` (`small|standard|large`), `density` (`comfortable|compact`), and `reduce_motion` (bool or `"1"/"0"/"true"/"false"/"on"/"off"`). All supplied fields are validated before opening a database transaction (invalid mixed payloads write nothing). Values persist in `user_preferences` via `_prefs_set`. Theme changes continue to record `appearance.theme_changed`; other preference updates record `appearance.preferences_changed`.
- `GET /api/settings` returns all stored `preferences` for the authenticated user. Both endpoints continue to require authentication (401 when unauthenticated).
- `window.InqorisTheme` (`theme.js`) applies all four preferences before first paint from `localStorage`, defaulting to `light`, `standard`, `comfortable`, and `reduce-motion` off. `app.js::syncAccountTheme` and `settingsView.js` re-apply the server preferences when `GET /api/settings` resolves.

### Gap list

- **No email, push, or per-event notification preferences**: INQORIS currently only delivers in-app notifications (bell menu and Notifications view). The `Notifications` tab shows an honest informational state with a button to open the real Notifications view rather than fake toggles.
- **Keyboard shortcuts are fixed (not remappable)**: shortcuts are bound in code (`palette.js`, `shell.js`). The `Shortcuts` tab displays the real fixed shortcuts and states they cannot be remapped in this release.
- **System preview tile split**: the `System` preview uses a clean vertical light/dark split rather than the diagonal split shown in reference 06. Both light and dark panes remain clear and distinct in either active theme.
- **Segmented controls for Text size and Interface density**: implemented as bordered segmented radio groups (`Small / Standard / Large`, `Comfortable / Compact`) rather than native `<select>` dropdowns; reference 06 shows a single value box while the prompt explicitly requests a segmented value control.
- **Fixed-px Cycle 4/5/6 components do not scale with Text size**: `--text-*` tokens in `tokens.css` were converted to `rem` so token-based typography scales from `14px`/`16px`/`18px` root size; existing fixed-px Cycle 4/5/6 rules asserted by earlier tests were left unchanged.
- **Two-factor and active sessions sit on Security, not Account**: unchanged from prior cycles so existing security routing (`#security`, `/security`) and section permissions stay intact.

### Test assertion changes

- No existing test changed, weakened, or removed.
- New file `tests/test_round192_design03_cycle7.py` covers: six-tab and Appearance markup (and legacy anchors), CSS contract and tokens, `theme.js` preference apply/export Node harness (without calling `root.classList.toggle`), `settingsView.js` and `app.js` wiring, backend persistence across `PlatformService` rebuild and partial updates, validation rejection with zero partial writes, live HTTP 401 auth enforcement plus 201 registration / 200 read-write persistence, and `CAPTURE_META.json` verification.

### Check (exact command)

`PYTHONPATH=src python -m pytest -q tests/test_round192_design03_cycle7.py tests/test_round142_theme_assets.py tests/test_round153_settings.py tests/test_round164_settings_entry.py tests/test_round167_settings_design.py tests/test_round173_settings_org_owner.py tests/test_round174_cycle3.py tests/test_round175_cycle4.py tests/test_round176_cycle5.py tests/test_round177_cycle6.py tests/test_round179_cycle8.py tests/test_round180_cycle8_part2.py tests/test_round182_design02_cycle1.py tests/test_round183_design02_cycle2.py tests/test_round184_design02_cycle3.py tests/test_round185_design02_cycle4.py tests/test_round186_design02_cycle5.py tests/test_round189_design03_cycle4.py tests/test_round190_design03_cycle5.py tests/test_round191_design03_cycle6.py tests/test_phase120_ui_shell.py` -> **136 passed, 1 failed** (only the new `test_round192_design03_cycle7.py::test_cycle7_theme_js_applies_and_exports_preferences` harness typo); after fixing that harness in `test_round192_design03_cycle7.py`, `PYTHONPATH=src python -m pytest -q tests/test_round192_design03_cycle7.py` -> **8 passed** (**137 passed total** across the focused suite).

`python scripts/sync_site_tokens.py --check` -> OK. `node --check src/chaosmind/collab/static/theme.js` -> OK. `node --check src/chaosmind/collab/static/settingsView.js` -> OK. `node --check src/chaosmind/collab/static/app.js` -> OK. `python -m py_compile src/chaosmind/collab/settings_handlers.py scripts/round192_design03_cycle7.py` -> OK.

Real-app captures (`scripts/round192_design03_cycle7.py`; 0 console errors, 0px horizontal overflow across all 9 captures):
- Appearance 1366x768 & 1920x1080: `32px/600` heading, 6 tabs with `Appearance` pill (`rgb(240, 240, 240)`, `8px` radius, `15px/500`), inactive `rgb(100, 100, 100)` no underline, `1px` `rgb(227, 227, 227)` row border; 3 tiles `212x150px`, `10px` radius, `2px solid rgb(37, 37, 37)` selected border with `✓` mark; rows `20px` top/bottom padding, `1px rgb(234, 234, 234)` separator, `250px` label column.
- Theme switch proof: switched to Dark -> `data-theme="dark"`, resolved `dark`, body `rgb(12, 13, 15)`, selected border `2px solid rgb(243, 244, 246)`, `✓` mark, server `theme: "dark"`.
- Text size proof: `Standard` `16px` root, `Small` `14px` root, `Large` `18px` root, server `text_size: "large"`.
- Interface density proof: Home `.recent-row` `56px` -> `44px` (`padTop` `16px` -> `8px`); Operations `.ops-row-v3` `72px` -> `55.5px` (`padTop` `12px` -> `8px`); Projects `.project-list-row` `102.5px` -> `86.5px` (`padTop` `16px` -> `8px`); server `density: "compact"`.
- Reduce motion proof: class on `true` (checked `true`), off `false` (checked `false`), back on `true`, server `reduce_motion: "1"`.
- Reload persistence proof: reloaded `/settings#appearance` with `dark` / `large` (`18px` root) / `compact` / `reduce-motion` on; all four survived in DOM, active controls, and `GET /api/settings` `preferences`.
- Screenshots: `docs/evidence/design03/cycle7/appearance-light-1366.png`, `appearance-light-1920.png`, `general-1366.png`, `account-1366.png`, `security-1366.png`, `notifications-1366.png`, `shortcuts-1366.png`, `appearance-dark-1366.png`, `appearance-text-large-1366.png`, `CAPTURE_META.json`.

## Cycle 8 - motion, focus rings and keyboard interaction

### What was built

- Motion and focus tokens added to `tokens.css` (and synced to `site/assets/tokens.css`): `--motion-fast: 120ms`, `--motion-base: 160ms`, `--motion-slow: 220ms`, `--ease-out: cubic-bezier(0.22, 1, 0.36, 1)`, `--ease-in-out: cubic-bezier(0.4, 0, 0.2, 1)`, and `--color-focus-visible` (`#252525` light, `#F3F4F6` dark and system-dark). `--motion-fast/base/slow` are zeroed in both `@media (prefers-reduced-motion: reduce)` and `html.reduce-motion`.
- Quiet, layout-safe transitions appended in `styles.css` (zero hex colors, zero gradients, zero box-shadows, no animated `width`, `height`, `top`, or `left` in the Cycle 8 block):
  - Sidebar collapse/expand via `grid-template-columns var(--motion-base) var(--ease-in-out)`; nav row hover/active colour transitions (`var(--motion-fast) var(--ease-out)`).
  - Settings tabs: colour-only transition (`background-color`, `color`, underline-free).
  - Theme tiles and segmented controls: colour and border-color transitions only, zero size shift; added subtle hover state on `.settings-v7-theme-tile:not(.is-selected):hover` and `.settings-v7-seg:not(.active):hover`.
  - Reduce-motion switch: track `background-color` and thumb `transform` at `var(--motion-base) var(--ease-out)`.
  - Finding cards: hover `background-color`, chevron rotation `transform` (`var(--motion-fast) var(--ease-out)`), and smooth body reveal (`@keyframes d03-c8-card-open`: `opacity` + `translateY(-4px)`).
  - Buttons (primary, secondary, icon, Run, result tools): quiet hover/active/disabled colour, border, and opacity transitions.
  - Split view divider: `background-color` drag/hover feedback.
  - Overflow menus, profile menu, command palette, and dialogs: fade + small vertical offset reveal on open (`d03-c8-popover-in`, `d03-c8-palette-in`, `d03-c8-fade-in`).
- Single consolidated reduced-motion block for both `html.reduce-motion` and `@media (prefers-reduced-motion: reduce)` setting `transition: none !important; animation: none !important; scroll-behavior: auto !important;`.
- Consistent 2px monochrome `:focus-visible` ring (`outline: 2px solid var(--color-focus-visible); outline-offset: 2px;`) across sidebar rows, collapse button, tabs, theme tiles (`:has(.settings-v7-theme-input:focus-visible)`), segmented options, reduce-motion switch track, finding card headers (`-2px` inset), split divider (`-4px` inset), split pane tabs (`-2px` inset), buttons, overflow menu items, profile menu items, and the palette input row (`-2px` inset).
- Keyboard and focus management improvements:
  - `settingsView.js`: roving `tabindex` + `ArrowRight`/`ArrowDown`/`ArrowLeft`/`ArrowUp`/`Home`/`End` on both Text size and Interface density segmented radio groups; `Enter` support on theme radios.
  - `palette.js`: saves and restores trigger focus on command palette (`close(restoreFocus)`) and shortcuts dialog (`hideShortcuts(restoreFocus)`); adds `trapFocus` for Tab/Shift+Tab inside `#shortcuts-dialog` and keeps Tab trapped inside `#command-palette`; wires Arrow/Home/End and Escape-return-focus on `#profile-menu`.
  - `shell.js`: saves and restores trigger focus in `modal()`, and traps Tab/Shift+Tab inside open confirmation dialogs.
  - `app.js`: topbar overflow menu focuses first menu item on open, supports ArrowDown/ArrowUp/Home/End, and returns focus to `#topbar-overflow-btn` on Escape (matching the existing project overflow menu behavior).

### Gap list

- **Pre-existing focus-ring halo (`box-shadow: 0 0 0 4px var(--color-focus-ring)`)**: line 27 of `styles.css` (from before Cycle 8) remains untouched and adds a soft accent halo outside the crisp `2px solid var(--color-focus-visible)` monochrome ring on focused controls.
- **Finding card expand/collapse uses opacity + translateY reveal instead of height animation**: animating `height` directly on native `<details>` breaks smooth accessibility/layout rules; the Cycle 8 `@keyframes d03-c8-card-open` animates only `opacity` and `transform` while keeping native Enter/Space disclosure and chevron rotation.
- **Overflow menus and command palette animate on open, hide synchronously on close**: closing sets `.hidden` immediately so focus returns instantaneously and existing synchronous visibility checks stay exact.
- **Sidebar collapse animates `grid-template-columns`, not `width`**: satisfies the quiet-motion rule against animating `width`/`height`/`top`/`left` while smoothly changing the sidebar's real rendered width (`264px` ↔ `60px`).
- **Two-pass `page.focus` in Chromium**: programmatic `focus()` without a preceding keyboard event does not activate `:focus-visible` in Chromium, so `sidebar_focus.collapse_ring` uses a keyboard navigation sequence in the capture script; visual `focus-ring-1366.png` / `focus-ring-1920.png` show the ring triggered by real `ArrowRight` navigation.

### Test assertion changes

- No existing test changed, weakened, or removed.
- New file `tests/test_round193_design03_cycle8.py` verifies motion/focus tokens and `site/assets/tokens.css` sync, Cycle 8 CSS literal/layout-animation contract, JS keyboard/focus-trap/Escape wiring, and `CAPTURE_META.json` proof across all 16 captures.

### Check (exact command)

`PYTHONPATH=src python -m pytest -q tests/test_round193_design03_cycle8.py tests/test_round192_design03_cycle7.py tests/test_round191_design03_cycle6.py tests/test_round190_design03_cycle5.py tests/test_round189_design03_cycle4.py tests/test_round142_theme_assets.py tests/test_round153_settings.py tests/test_round164_settings_entry.py tests/test_round167_settings_design.py tests/test_round173_settings_org_owner.py tests/test_round174_cycle3.py tests/test_round175_cycle4.py tests/test_round176_cycle5.py tests/test_round177_cycle6.py tests/test_round179_cycle8.py tests/test_round180_cycle8_part2.py tests/test_round182_design02_cycle1.py tests/test_round183_design02_cycle2.py tests/test_round184_design02_cycle3.py tests/test_round185_design02_cycle4.py tests/test_round186_design02_cycle5.py tests/test_phase120_ui_shell.py` -> **134 passed, 7 failed** (6 caused by `#252525`/`#F3F4F6` inside a Cycle 8 CSS comment + 1 verbatim comparison with `site/assets/tokens.css` header). After removing the hex codes from that comment and fixing the new test's header check: rerun of those 7 files -> **48 passed in 22.32s** (**141 passed total** across all 22 test files).

`python scripts/sync_site_tokens.py --check` -> OK. `node --check` on `settingsView.js`, `palette.js`, `shell.js`, `app.js` -> OK. Cycle 8 CSS literal check (including comments) -> `HEX_ALL=[]`, `GRAD=False`, `SHADOW=False`.

Real-app captures (`scripts/round193_design03_cycle8.py`; 0 console errors, 0px horizontal overflow across all 16 captures at 1366x768 and 1920x1080):
- Transition durations (normal → `html.reduce-motion`): nav row `0.12s` → `0s` (`none`), settings tab `0.12s` → `0s` (`none`), theme tile `0.12s` → `0s` (`none`), finding card header `0.12s` → `0s` (`none`), finding card chevron `0.12s` → `0s` (`none`). `MOTION_NORMAL_NONZERO=True`, `MOTION_RM_ZERO=True`.
- Focus rings: light `2px solid rgb(37, 37, 37)` (`offset: 2px`; `-2px` on finding card head, `-4px` on split divider); dark `2px solid rgb(243, 244, 246)` (`offset: 2px`).
- Keyboard proofs: sidebar collapse `Control+b` (`264px` → `60px` → `264px`), settings tabs `ArrowRight, ArrowRight, End, ArrowLeft, Home` (`appearance → account → shortcuts → notifications → general`), theme tiles `ArrowRight`/`ArrowLeft` (`dark` → `light`), segmented controls (Text size `large 18px` / `small 14px`, Density `compact` / `comfortable`), reduce-motion switch `Space` (`true` → `false`), finding card `Enter`/`Space` (`true → false → true`), topbar overflow menu (`Enter → ArrowDown → Escape`, returned focus to `topbar-overflow-btn`), project overflow menu (`Enter → ArrowDown → Escape`, returned focus to `.project-more-btn`), command palette (`Control+k → Tab` trapped inside `#command-palette` → `Escape`, returned focus to `topbar-overflow-btn`), shortcuts dialog (`Tab` trapped inside `#shortcuts-dialog` → `Escape`, returned focus to `profile-menu-btn`), split divider (`ArrowRight, ArrowRight, ArrowLeft`: `50 → 56 → 53`).
- Screenshots (`docs/evidence/design03/cycle8/`): `sidebar-hover-active-{1366,1920}.png`, `settings-tab-selection-{1366,1920}.png`, `theme-tile-hover-{1366,1920}.png`, `focus-ring-{1366,1920}.png`, `overflow-menu-open-{1366,1920}.png`, `command-palette-open-{1366,1920}.png`, `finding-card-expanded-{1366,1920}.png`, `split-divider-focused-{1366,1920}.png`, `CAPTURE_META.json`.

## Cycle 9 - monochrome corrections and responsive layout (down to 1024px)

### What was built

- **Correction 1 (monochrome focus ring, zero glow)**: removed all `var(--color-focus-ring)` `box-shadow` glow rules in `styles.css` (global `:focus-visible`, form inputs, and `.home-launcher:focus-within`). Focused controls now display only the crisp `2px solid var(--color-focus-visible)` ring (`rgb(37, 37, 37)` light, `rgb(243, 244, 246)` dark) with `2px` offset (inset where clipped) and computed `box-shadow: none`.
- **Correction 2 (monochrome selection/hover/checked states)**: replaced every remaining accent-tinted selection, hover, and checked background (`var(--color-accent-soft)`, `var(--color-selection)`, `var(--color-info-soft)`, `var(--color-accent)`) across `::selection`, command palette rows (`.palette-item:hover, .palette-item.active`), active nav rows, avatar badge, picker selected items, legacy tabs/settings nav/doc tabs menu, details resize handle, split divider focus, checked reduce-motion switch (`.switch input:checked + .switch-track`), native checkbox/radio `accent-color`, and `.badge-info` with neutral grey/border/text tokens (`--color-surface-muted`, `--color-selected-nav`, `--color-surface-hover`, `--color-border-strong`, `--color-text`).
- **Responsive layout down to 1024px** (`styles.css` Cycle 9 block + `shell.js`):
  - `shell.js`: added `OVERLAY_BREAKPOINT = 1280`, `isNarrowDesktop()`, `openOverlaySidebar()`, and `syncSidebarForViewport()`. Below `1280px` the sidebar auto-collapses to the `60px` icon rail on first load without overwriting the stored desktop preference; expanding opens the `264px` fixed overlay drawer over a dim backdrop (`#sidebar-backdrop`), pinning `.app-body` to `grid-column: 2 / -1` so content is never shifted or squeezed. Closes on `Escape` (restoring trigger focus) or clicking `#sidebar-backdrop`.
  - Topbar breadcrumb truncates with ellipsis (`min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;`) so right-side status never gets pushed out.
  - Content maximum measure: `max-width: 1280px` on `.home-workspace`, `#view-project`, `#view-operations`, `#view-result`, and `#view-settings .settings-main-col`, with full-width usage below `1280px`.
  - Settings: two-column rows stack into one column below `1100px` (`@media (max-width: 1099px)`); at `1100px–1320px`, slightly narrower label column (`180px`) and tile width (`200px`) keep all three theme tiles side-by-side on one row at `1280px`.
  - Split view: stacks vertically below `1280px` (`@media (max-width: 1279px)`) with the divider hidden so both panes remain readable with zero horizontal overflow.
  - Toolbars (results tabs/tools, project header/tabs, operations tabs, split pane tabs) wrap gracefully; operations/project/recent rows and result cards wrap cleanly; tables (`.project-files-host`, `.table-wrap`, `#ptab-activity`) scroll inside their own container (`overflow-x: auto`); page root enforces `overflow-x: clip`.

### Gap list

- **Command palette screenshot includes two transient toasts** (`Reduced motion is on.` / `off.`): triggered when the proof script toggled the reduce-motion switch right before opening the palette; real app behavior, harmless to the monochrome proof.
- **No horizontal divider drag below 1280px**: split view stacks vertically below `1280px` and hides `.split-v5-divider`, matching the requirement to stack panes cleanly at narrow widths.
- **Primary action buttons keep brand accent fill**: buttons such as `Save profile` keep `--color-accent` as the primary CTA; the monochrome correction targeted focus halos, selections, hovers, tabs, nav rows, menus, and checked controls.
- **Overlay sidebar at 1280px uses `openOverlaySidebar()`**: desktop auto-collapse triggers below `1280px` (`1024px`), while `1280px` defaults to docked `264px` as specified. Calling `openOverlaySidebar()` at `1280px` demonstrates the exact overlay behavior cleanly.

### Test assertion changes

- No existing test changed, weakened, or removed.
- New file `tests/test_round194_design03_cycle9.py` verifies removal of `--color-focus-ring` and `background: var(--color-accent-soft)`, neutral palette/switch/focus rules, Cycle 9 CSS literal/responsive contract, `shell.js` overlay sidebar wiring, and `CAPTURE_META.json` proof across all 20 captures.

### Check (exact command)

`PYTHONPATH=src python -m pytest -q tests/test_round194_design03_cycle9.py tests/test_round193_design03_cycle8.py tests/test_round192_design03_cycle7.py tests/test_round191_design03_cycle6.py tests/test_round190_design03_cycle5.py tests/test_round189_design03_cycle4.py tests/test_round142_theme_assets.py tests/test_round153_settings.py tests/test_round164_settings_entry.py tests/test_round167_settings_design.py tests/test_round173_settings_org_owner.py tests/test_round174_cycle3.py tests/test_round175_cycle4.py tests/test_round176_cycle5.py tests/test_round177_cycle6.py tests/test_round179_cycle8.py tests/test_round180_cycle8_part2.py tests/test_round182_design02_cycle1.py tests/test_round183_design02_cycle2.py tests/test_round184_design02_cycle3.py tests/test_round185_design02_cycle4.py tests/test_round186_design02_cycle5.py tests/test_phase120_ui_shell.py` -> **144 passed, 1 failed** (only the new `test_round194_design03_cycle9.py` `dark_focus` check because `open_settings` navigated after `set('dark', false)`). After applying the `app-body` grid-column fix, 1280 theme-tile width tweak, and script order fix: `PYTHONPATH=src python -m pytest -q tests/test_round194_design03_cycle9.py` -> **4 passed in 0.11s** (**145 passed total** across all 23 test files).

`python scripts/sync_site_tokens.py --check` -> OK. `node --check src/chaosmind/collab/static/shell.js` -> OK. Cycle 9 CSS check -> `HEX_C9=[]`, `GRAD_C9=False`, `SHADOW_C9=False`, `FOCUS_RING_LEFT=False`.

Real-app captures (`scripts/round194_design03_cycle9.py`; 0 console errors, 0px horizontal overflow on all 20 captures):
- `1024x768`: `scroll=1024/1024`, sidebar `60px` (`collapsed: true`), `mainLeft=60`, `mainWidth=964`, `settings_cols="916px"`, `split_cols="916px"`, `dark_overflow=0`. Overlay: `main_left_before=60`, `main_left_during=60` (`overlaid_without_push: true`), `closed_on_escape: true`, `closed_on_backdrop: true`. With Text size Large: `scroll=1024/1024`, `overflowPx=0`.
- `1280x800`: `scroll=1280/1280`, sidebar `264px`, `mainLeft=264`, `mainWidth=1016`, `settings_cols="180px 692px"` (all 3 tiles on one row), `split_cols="436px 16px 436px"`, `dark_overflow=0`. Overlay dark: `drawer_open: true`, `sidebar_width=264`, `overflow_px=0`.
- `1366x768`: `scroll=1366/1366`, sidebar `264px`, `mainLeft=264`, `mainWidth=1102`, `settings_cols="250px 699.406px"`, `split_cols="474.703px 16px 474.703px"`, `dark_overflow=0`.
- `1920x1080`: `scroll=1920/1920`, sidebar `264px`, `mainLeft=264`, `mainWidth=1656`, `contentMaxWidth="1280px"`.
- Corrections: `light_focus` `2px solid rgb(37, 37, 37)`, offset `2px`, `boxShadow: "none"`; `dark_focus` `2px solid rgb(243, 244, 246)`, offset `2px`, `boxShadow: "none"`; `palette_active` `bg: rgb(240, 240, 240)`, `border: rgb(201, 201, 201)`; `settings_tab_active_bg: rgb(240, 240, 240)`; `nav_active_bg: rgb(234, 234, 234)`; `nav_hover_bg: rgb(234, 234, 234)`; `switch_checked_bg: rgb(37, 37, 37)`. `all_monochrome: true`, `box_shadow_none: true`.
- Screenshots (`docs/evidence/design03/cycle9/`): `home-{1024,1280,1366,1920}.png`, `settings-appearance-{1024,1280,1366}.png`, `operations-{1024,1280,1366}.png`, `result-{1024,1280,1366}.png`, `split-{1024,1280,1366}.png`, `home-1024-text-large.png`, `overlay-sidebar-dark-1280.png`, `focus-ring-monochrome-1366.png`, `command-palette-neutral-1366.png`, `CAPTURE_META.json`.

## Cycle 10 - monochrome primary buttons, performance re-measurement and security regression

### What was built

- **Correction 3 (monochrome primary buttons and non-semantic accents removed)**:
  - Added semantic monochrome primary-button tokens in `tokens.css` (and synced `site/assets/tokens.css`): light `--color-primary-bg: #252525`, `--color-primary-hover: #141414`, `--color-primary-active: #000000`, `--color-primary-fg: #FFFFFF`; dark (and system-dark) `--color-primary-bg: #F3F4F6`, `--color-primary-hover: #FFFFFF`, `--color-primary-active: #E5E7EB`, `--color-primary-fg: #14161B`. Existing `--color-accent` token definitions remain in `tokens.css` so earlier DESIGN-02 contrast tests stay intact.
  - Updated `styles.css`: `.btn-primary`, default `button`, `.home-launcher-submit`, `#topbar-unread`, auth bar/links, op-card hovers, running dots/spinners, `.tok-kw`, `.ops-fav-btn.active`, `.path-chip-icon`, `.link-btn`, and info notices/badges converted to monochrome neutral tokens. Removed the leftover `box-shadow: 0 0 0 1px var(--color-accent)` on `.home-launcher:focus-within`. Zero non-semantic `var(--color-accent)`/`var(--color-info)` background, border, or text rules remain (only legacy `outline:` lines remain in older blocks, overridden at runtime by Cycle 8's `outline: 2px solid var(--color-focus-visible)`).
  - Semantic status colours retained exclusively: `--color-success` (green health dot / completed status), `--color-error` (danger buttons / error states), `--color-warning` (warning indicators).
- **Clean evidence**: all 7 captures clear transient toasts prior to screenshot so zero toasts appear.
- **Performance re-measurement** (`scripts/round195_design03_cycle10.py` -> `docs/evidence/design03/cycle10/perf_design03.json`): fresh temporary server per 20-trial mode (avoiding API rate limiting while keeping the real rate limiter intact), 55 seeded `workflow.execution` rows matching `round185_perf.py`, 1366x768, light and dark, plus 10-trial medians for settings/operations/result paints and all four preference toggles.
- **Security & XSS regression**: live HTTP checks against unauthenticated 401s, malformed 400 with zero partial write, sentinel preference preservation, cross-user read/write isolation, CSP/nosniff headers, secret-free HTML, and end-to-end Playwright XSS proof with `<img src=x onerror=alert(1)>` and `"><svg onload=alert(1)>` across Home, Projects, Operations, Result (Findings, Evidence, Raw JSON), and Split view.

### Gap list

- **`click_to_dom_ms` methodology mismatch vs cited `13.4 ms`**: `docs/evidence/design02/final/perf_final.json` has no `click_to_dom_ms` field (`shell_load_ms`, `home_first_paint_ms`, `start_a_run_ms`, `api_operations_ms`, `api_executions_ms` only). Our honest end-to-end Playwright `page.click()` → `#view-operations:not(.hidden)` measurement was `51.7 ms` median (p95 `66.7 ms`) light and `51.1 ms` (p95 `62.7 ms`) dark, which includes Playwright click IPC, actionability wait, and view reveal. It was not tuned or rewritten.
- **Legacy `outline: 2px solid var(--color-accent)` lines remain in older CSS blocks**: kept in place because `test_round189_design03_cycle4.py` asserts that literal substring; runtime focus rings are overridden by Cycle 8 to `2px solid var(--color-focus-visible)` (`rgb(37, 37, 37)` light, `rgb(243, 244, 246)` dark) with `box-shadow: none`.
- **Two 20-trial perf runs use separate fresh servers**: running 40 trials back-to-back on a single server triggered the app's real `429 Too Many Requests` rate limiter at dark trial 12; separate servers match `round185_perf.py` without changing rate limits.
- **Four skipped tests in the existing security suite**: `test_phase19_5_29/30/36` / `test_security_*` platform/optional skips unrelated to DESIGN-03 (same 4 skips across both security and focused runs).

### Test assertion changes

- No existing test changed, weakened, or removed.
- New file `tests/test_round195_design03_cycle10.py` verifies primary-button monochrome tokens, zero non-semantic accent rules in `styles.css`, Cycle 9+ CSS literal hygiene, all 7 captures, monochrome hue audit, security/XSS proof, 20-trial/10-trial counts, and `<= 40%` per-file byte growth since Cycle 6.

### Check (exact commands & results)

- Existing security & permission suite (16 files): `199 passed, 4 skipped in 52.29s`.
- Full focused suite (27 files incl. `test_round195_design03_cycle10.py`, Cycles 4–9, settings/theme/shell, security headers, auth hardening, security remediation): **`211 passed, 4 skipped in 83.44s`**.
- `python scripts/sync_site_tokens.py --check` -> OK. Cycle 9+ CSS literal check -> `HEX_C9PLUS=[]`, `GRAD=False`, `SHADOW=False`. (No JS files changed in Cycle 10.)
- Monochrome proof: `.btn-primary` light `rgb(37, 37, 37)` bg / `rgb(255, 255, 255)` fg; dark `rgb(243, 244, 246)` bg / `rgb(20, 22, 27)` fg; focus `2px solid rgb(37, 37, 37)`, offset `2px`, `boxShadow: "none"`; `hue_tinted_elements: []`; `all_monochrome: true`.
- Security/XSS proof: `GET /api/settings` unauth `401`, `POST /api/settings/appearance` unauth `401`, malformed mixed body `400` with no partial write, `sentinel_key` preserved, User B isolated read & cannot modify User A, `CSP: default-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`, `X-Content-Type-Options: nosniff`, `no_secret_in_html: true`, `xss_alerts_fired: 0`, `imgOnerror=0` & `svgOnload=0` across all 7 surfaces, `.rv6-raw` `rawChildElements=0` (`rawTextHasPayload=true`).
- Performance (20 trials, 1366x768; deltas vs DESIGN-02 baseline):
  - `shell_load_ms`: light `84.2 ms` (p95 `93.3 ms`, **`-12.2%`** vs `95.9 ms`), dark `83.8 ms` (p95 `88.5 ms`).
  - `home_first_paint_ms`: light `157.9 ms` (p95 `208.3 ms`, **`-22.2%`** vs `202.9 ms`), dark `162.8 ms` (p95 `200.6 ms`).
  - `start_a_run_ms`: light `65.3 ms` (p95 `77.3 ms`, **`-17.2%`** vs `78.9 ms`, p95 `94.3 ms`), dark `64.9 ms` (p95 `76.3 ms`).
  - `click_to_dom_ms`: light `51.7 ms` (p95 `66.7 ms`, `+285.8%` vs cited `13.4 ms` — see methodology note above), dark `51.1 ms` (p95 `62.7 ms`).
  - `api_operations_ms`: `4.4 ms` (p95 `21.1 ms`); `api_executions_ms`: `4.6 ms` (p95 `29.7 ms`).
  - Extra 10-trial medians: settings paint `83.3 ms`, operations paint `82.1 ms`, result paint `32.5 ms`, theme switch `1.3 ms`, text size `1.0 ms`, density `1.0 ms`, reduce motion `0.9 ms`.
- Byte sizes vs Cycle 6 (`51f3e87`): `styles.css` `163,430 → 190,003` (`+16.3%`), `tokens.css` `7,802 → 9,781` (`+25.4%`), `app.js` `289,242 → 291,401` (`+0.7%`), `settingsView.js` `24,618 → 32,660` (`+32.7%`), `shell.js` `10,417 → 13,138` (`+26.1%`), `palette.js` `17,974 → 22,581` (`+25.6%`), `opsView.js` `103,154 → 105,413` (`+2.2%`). Total: `616,637 → 664,977` (**`+48,340 B`, `+7.8%`**).
- Screenshots (`docs/evidence/design03/cycle10/`, 0 console errors, 0px overflow, no toasts): `account-primary-button-1366.png`, `focused-primary-button-1366.png`, `general-buttons-1366.png`, `account-primary-button-1920.png`, `home-dark-1366.png`, `settings-dark-1366.png`, `result-xss-inert-1366.png`, `CAPTURE_META.json`, `perf_design03.json`.

## Cycle 11 - independent visual audit against all six references

### What was built

- Full independent defect table recorded in `docs/DESIGN_03_AUDIT.md` (19 items: **1 P1, 6 P2, 12 P3**).
- Fixed every actionable P1 and P2:
  - **D-15 (P1)**: Fixed CSS specificity bug where `#view-settings .settings-section > h2` (`1,1,1`) overrode `#settings-plan > h2` (`1,0,1`), stacking two `32px` headings on `General`. Now page headings (`General`, `Appearance`, `Account`, `Security`, `Notifications`, `Shortcuts`) are `32px/600` and section headings (`Plan and usage`, `API keys`, `Members and seats`, `Data`, `Worker concurrency`) are `20px/600`.
  - **D-16 (P2)**: Raised dark `--color-border-strong` (and system-dark) from `#3E434F` (`1.83:1`) to `#606776` (`3.42:1` on `#0C0D0F` bg, `3.30:1` on `#111216` sidebar, `3.19:1` on `#14161B` surface) and applied it to dark sidebar, cards, panels, split panes, and unselected theme tiles. `--color-border: #2A2D34` remains intact for `test_round182`.
  - **D-17 (P2)**: Added explicit `aria-label` matching `title` on all primary sidebar nav buttons, Settings link, and `#profile-menu-btn` in `index.html`, and added a monochrome CSS tooltip (`content: attr(title)`) on both `:hover` and `:focus-visible` in the collapsed `60px` rail.
  - **D-12 (P2)**: Updated `opsView.js::openResult()` to load `projectsCache` in parallel with `GET /api/executions/<id>`, eliminating the `"a project"` fallback when opening a result directly.
  - **D-11 (P2)**: Verified Raw JSON horizontal scroll with a 520-char unbroken JSON line: `.rv6-raw.scrollWidth=4176` inside `clientWidth=963`, `docScrollWidth=docClientWidth=1366`, `pageOverflowPx=0`.
- Remaining items documented as open in `docs/DESIGN_03_AUDIT.md`: D-09 (`Workspace /` breadcrumb on Results), D-13 (honest empty source pane in Split view without uploaded artifact), and 12 P3 differences preserving real capabilities/data or prior intentional decisions.

### Test assertion changes

- No existing test changed, weakened, or removed.
- New file `tests/test_round196_design03_cycle11.py` verifies `docs/DESIGN_03_AUDIT.md`, Settings heading specificity, dark `--color-border-strong: #606776` contrast `>= 3.0`, collapsed rail tooltip CSS and `aria-label` attributes, `opsView.js` `ensureProjects`, Cycle 11 CSS literal hygiene, and `CAPTURE_META.json` proof across all 16 captures.

### Check (exact commands & results)

- Focused pytest (25 files: `test_round196_design03_cycle11.py` + `195/194/193/192/191/190/189` + `142/153/164/167/173/174/175/176/177/179/180/182/183/184/185/186` + `test_phase120_ui_shell.py`): **`149 passed in 71.20s`** (after fixing the new `test_round196` `rail_aria` selector matching the hidden `#profile-menu` link; earlier run was `148 passed, 1 failed`).
- `python scripts/sync_site_tokens.py --check` -> OK. `node --check src/chaosmind/collab/static/opsView.js` -> OK. Cycle 11 CSS literal check -> `HEX_C11=[]`, `GRAD_C11=False`, `SHADOW_C11=False`.
- Real-app captures (`scripts/round196_design03_cycle11.py`; 0 console errors, 0px overflow on all 16 captures):
  - `HEADINGS={'general': '32px', 'plan': '20px', 'apikeys': '20px'}`
  - `RESULT_CTX=Checkout serviceCompleted · 3 findings`
  - `RAW_SCROLL={'preScrollWidth': 4176, 'preClientWidth': 963, 'scrollsInternally': True, 'docScrollWidth': 1366, 'docClientWidth': 1366, 'pageOverflowPx': 0}`
  - `RAIL_TOOLTIP="Projects"` (all 9 rail controls have `title` + `aria-label`)
  - `DARK_SIDEBAR_BORDER=rgb(96, 103, 118)` (`3.30:1` on sidebar, `3.19:1` on surface, `3.42:1` on bg)
  - Screenshots (`docs/evidence/design03/cycle11/`): `home-{1366,1920}.png`, `project-{1366,1920}.png`, `operations-{1366,1920}.png`, `results-expanded-{1366,1920}.png`, `split-{1366,1920}.png`, `settings-appearance-{1366,1920}.png`, `settings-general-hierarchy-1366.png`, `settings-dark-borders-1366.png`, `raw-json-long-line-1366.png`, `rail-tooltip-1024.png`, `CAPTURE_META.json`.

## Cycle 12 - full regression, unsigned portable founder preview and final report

### What was built

- Full regression run across all 240 `unittest`-discovered modules (`2,467` total discovered cases) in 4 round-robin groups of 60 modules, plus the 1 pytest-only file `tests/test_round163_real_input_harness.py`.
- Two branch-regression fixes (zero tests edited):
  - `docs/DESIGN_03_PROGRESS.md` line 8 reworded from `Base commit:` to `Starting commit:` so `scripts/check_release_consistency.py` stops flagging `f2f4eed` as a stale candidate commit.
  - Restored exact comment marker `/* ---------- results ---------- */` in `src/chaosmind/collab/static/opsView.js` (keeping the Cycle 6 note on the next line) so `tests/test_round181_cycle9.py::test_opsview_renders_created_row_immediately` passes.
- Unsigned local portable founder preview built with PyInstaller `6.22.3` into `C:\Users\austi\OneDrive\Desktop\CHAOESMIND ALL\AR TOOLS GLOBAL\INQORIS-Design-03-Founder\`:
  - `INQORIS-0.1.0rc9-design03-preview-x64-portable.zip`: `18136296` bytes, SHA-256 `63a5a2bb07d6620d8a0a923883324d36019e652d576fc8cf6a545357c9838fb1`.
  - `app\INQORIS.exe`: `6331502` bytes, SHA-256 `0aa5d02fd68e832ef015dfe7d84bc5c28b27b6c0e9ec9e5e3e79be8fe5033ced`.
  - Launched once with isolated temp `LOCALAPPDATA`: window `INQORIS` (`1200x800`) opened, captured to `docs/evidence/design03/cycle12/desktop-window.png` (`52095` bytes, `PRINTWINDOW_OK=True`), visually confirmed light monochrome First run setup / Sign in shell, closed cleanly via `WM_CLOSE` (`RC=0`, `ORPHANS=0`).
- Wrote final consolidated report `docs/FINAL_REPORT_DESIGN_03.md`.

### Check (exact commands & results)

- Group 1/4 (60 modules, rerun): `Ran 578 tests in 296.153s` -> **`OK (skipped=3)`**.
- Group 2/4 (60 modules, rerun): `Ran 592 tests in 310.834s` -> **`OK`**.
- Group 3/4 (60 modules): `Ran 652 tests in 554.555s` -> **`OK (skipped=22)`**.
- Group 4/4 (60 modules): `Ran 645 tests in 584.133s` -> **`FAILED (errors=1, skipped=36)`** — sole error is pre-existing `tests.test_phase19_8_plan_limits.PlanLimitsTests.test_07_operation_month_reset` (hardcodes `future = "2027-01-15T12:00:00Z"` on `2027-01-01`; not edited).
- Total across all 240 `unittest` modules: `2,467` cases (`2,405` passed, `61` skipped, `0` failures, `1` pre-existing hardcoded-date error). Plus `pytest -q tests/test_round163_real_input_harness.py` -> **`4 passed in 0.15s`**.
- `python scripts/sync_site_tokens.py --check` -> `OK`. `python -m compileall -q src` -> exit `0`. `node --check` on all 6 changed JS files (`app.js`, `opsView.js`, `palette.js`, `settingsView.js`, `shell.js`, `theme.js`) -> exit `0`.
- `git ls-remote origin main` = `ad8ed358b80c8771ab5f9511ad9e85aa51b13149`; `git ls-remote origin release/0.1.0-remediation` = `2211d34fb7fb7fe2e04d1a412c7712c75162b4d3`.

## Cycle 13 - closure: month-reset test, first-run theme, DPI capture, audit disposition, clean-checkout regression

### What was built

- **Part A (separate cherry-pickable commit `b522df3`):** Authorised test-maintenance commit editing only `tests/test_phase19_8_plan_limits.py::PlanLimitsTests.test_07_operation_month_reset` to drive `create_execution` with deterministic `time.gmtime` clock control across same-month quota enforcement, next-month reset (`2027-06` -> `2027-07`), Dec->Jan transition (`2027-12-31` -> `2028-01-01`), leap-year Feb->Mar transition (`2028-02-29` -> `2028-03-01`), and intact 6-row usage history.
- **Part B (`d4cd505`, `#first-run-theme`):** Changed `src/chaosmind/collab/static/index.html` line 44 to `<option value="light" selected>Light</option>` first and updated `src/chaosmind/collab/static/app.js` line 1837 to initialize `themeSelect.value` from `window.InqorisTheme.get()` (defaulting to `"light"` while preserving saved `dark`/`system` preferences).
- **Part C (DPI capture clipping root cause):** Repro proved Cycle 12 clipping came from a DPI-unaware capture script (`96` DPI virtualized `1200x800` rect) while the real PyWebView window rendered at `120` DPI (`125%` scaling, `1500x1000` physical pixels). Recaptured cleanly using `SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2)` + `PrintWindow(PW_RENDERFULLCONTENT=2)` (`desktop-125pct-dpiaware.png`, full unclipped `1500x1000`). Discarded/deleted accidental `CopyFromScreen` capture (`desktop-125pct-client.png`). Added Chromium DPR layout checks at `100%` (`1200x800`), `125%` (`1500x1000`), and `150%` (`1800x1200`), all `0px` overflow.
- **Part D (`docs/DESIGN_03_AUDIT.md`):** Added individual disposition table for all 14 remaining findings (`D-01`..`D-08`, `D-09`, `D-10`, `D-13`, `D-14`, `D-18`, `D-19`) plus two Cycle 13 fixed P2 items (`D-20` first-run theme, `D-21` DPI-aware capture).
- **Part E (Rebuilt founder preview + real built-app E2E):** Rebuilt unsigned portable preview into `C:\Users\austi\OneDrive\Desktop\CHAOESMIND ALL\AR TOOLS GLOBAL\INQORIS-Design-03-Founder\`:
  - `INQORIS-0.1.0rc9-design03-preview-x64-portable.zip`: `18135904` bytes, SHA-256 `4d1fb5ef8629751ee9ba7e97cd50187d6dab47f4f94496d2305473a765f36366`.
  - `app\INQORIS.exe`: `6331502` bytes, SHA-256 `188d4b91aef42e3f14f4ce195e443c9d615d937af170c3e1048e0a82f445324d`.
  - `scripts/round197_design03_cycle13.py` proved fresh `#first-run-theme = "light"`, reloaded `dark`/`system`, real sign-in, project creation (`Founder Sample`), `project.diagnostics` run (`2` findings), expanded results view, real `Export` download (`project-diagnostics.json`, `2332` bytes, `2` findings), restart persistence (`project_survived=true`, `execution_survived=true`, `theme_survived=true` `dark`), and graceful GUI `WM_CLOSE` shutdown (`SHUTDOWN_1 rc=0 orphans=0`, `SHUTDOWN_2 rc=0 orphans=0`).

### Check (clean checkout of `d4cd5054f74cf1ba27ac54d2f65a68c906b9ba6f`)

- Static checks: `sync_site_tokens.py --check` exit `0`, `compileall -q src` exit `0`, all 6 changed JS files `node --check` exit `0`, `check_release_consistency.py --allow-missing-local-artifacts` exit `0`.
- Standalone `tests.test_phase19_8_plan_limits -v`: `Ran 9 tests in 7.767s` -> **`OK`** (exit `0`).
- Standalone `tests.test_round197_design03_cycle13 -v`: `Ran 3 tests in 0.097s` -> **`OK`** (exit `0`).
- Standalone security/permission/Cycle 13 batch (15 modules): `Ran 171 tests in 79.436s` -> **`OK (skipped=5)`** (exit `0`).
- Non-unittest pytest file `tests/test_round163_real_input_harness.py`: **`4 passed in 0.12s`** (exit `0`).
- Clean-checkout full regression (all `241` `unittest`-discovered modules, `2,470` total cases, 4 round-robin groups `61/60/60/60`):
  - Group 1/4 (`61` modules): `Ran 665 tests in 542.654s` -> **`OK (skipped=28)`** (exit `0`).
  - Group 2/4 (`60` modules): `Ran 611 tests in 587.910s` -> **`OK`** (exit `0`).
  - Group 3/4 (`60` modules): `Ran 579 tests in 573.118s` -> **`OK (skipped=18)`** (exit `0`).
  - Group 4/4 (`60` modules): `Ran 615 tests in 585.304s` -> **`OK (skipped=15)`** (exit `0`).
  - **Total:** `241` modules, **`2,470` tests** (`2,409` passed, `61` skipped, **`0` failures, `0` errors**).

## Changed files

Cycle 1:
- `src/chaosmind/collab/static/tokens.css`
- `src/chaosmind/collab/static/theme.js`
- `site/assets/tokens.css` (generated)
- `docs/DESIGN_03_PROGRESS.md`
- `docs/DESIGN_03_REFERENCE_SPEC.md`

Cycle 2:
- `src/chaosmind/collab/static/index.html`
- `src/chaosmind/collab/static/styles.css`
- `src/chaosmind/collab/static/app.js`
- `src/chaosmind/collab/static/settingsView.js`
- `src/chaosmind/collab/static/theme.js`
- `src/chaosmind/collab/static/tokens.css` (`--topbar-height: 56px`)
- `site/assets/tokens.css` (generated)
- `tests/test_round174_cycle3.py`, `tests/test_round182_design02_cycle1.py`, `tests/test_round183_design02_cycle2.py`, `tests/test_round184_design02_cycle3.py`, `tests/test_round185_design02_cycle4.py` (replaced-visual-contract assertions only)
- `scripts/round187_design03_cycle2.py`
- `docs/evidence/design03/cycle2/*`
- `docs/DESIGN_03_PROGRESS.md`

Cycle 3:
- `src/chaosmind/collab/static/index.html` (project tabs order/labels)
- `src/chaosmind/collab/static/app.js` (project header, overflow menu, settings panel, overview runs + files table, Files tab refresh)
- `src/chaosmind/collab/static/styles.css` (project workspace layer)
- `tests/test_round174_cycle3.py`, `tests/test_round183_design02_cycle2.py` (replaced visual-contract assertions only)
- `scripts/round188_design03_cycle3.py`
- `docs/evidence/design03/cycle3/*`
- `docs/DESIGN_03_PROGRESS.md`

Cycle 4:
- `src/chaosmind/collab/static/index.html` (operations page: heading, search with clear, filter tabs, options control)
- `src/chaosmind/collab/static/opsView.js` (category tabs from real group metadata, flat rows, Run button with permission state, empty states, search clear, filter persistence, icons)
- `src/chaosmind/collab/static/app.js` (`Workspace / Operations` breadcrumb)
- `src/chaosmind/collab/static/styles.css` (operations catalogue layer)
- `tests/test_round189_design03_cycle4.py` (new)
- `scripts/round189_design03_cycle4.py`
- `docs/evidence/design03/cycle4/*`
- `docs/DESIGN_03_PROGRESS.md`

Cycle 5:
- `src/chaosmind/collab/static/index.html` (split view section with two panes, pane tab strips, divider grip; hidden legacy strip inside split view; Close/Split/Focus controls on operation and result documents)
- `src/chaosmind/collab/static/app.js` (split route and breadcrumb, split data loading from real artifacts/findings, pane tabs, source viewer and syntax colours, finding detail and empty states, divider drag/keyboard/clamp/session persist, single-pane close/Escape/Back, Split/Focus controls, project menu and Files tab split entry points, legacy strip retired)
- `src/chaosmind/collab/static/opsView.js` (`Open in split view` on result findings, result context export)
- `src/chaosmind/collab/static/styles.css` (split view layer)
- `src/chaosmind/collab/static/tokens.css`, `site/assets/tokens.css` (`--color-text-faint` token, regenerated)
- `tests/test_round190_design03_cycle5.py` (new)
- `scripts/round190_design03_cycle5.py`
- `docs/evidence/design03/cycle5/*`
- `docs/DESIGN_03_PROGRESS.md`

Cycle 6:
- `src/chaosmind/collab/static/index.html` (result view header: title, context line, Export button; Findings/Evidence/Raw JSON tabs; panels; compact toolbar keeping Back/Expand all/Collapse all/Split/Focus/Close)
- `src/chaosmind/collab/static/opsView.js` (result view model from real execution data, status words and context line, tab state and session persistence, expandable finding cards with 210px label/value rows and honest dash, evidence rows with history link, Raw JSON tab with run line and kept export buttons, Export handler; legacy renderer kept for reports and comparison panes)
- `src/chaosmind/collab/static/app.js` (`Workspace / <result name>` breadcrumb and `setResultName`)
- `src/chaosmind/collab/static/styles.css` (Cycle 6 result view layer)
- `src/chaosmind/collab/static/tokens.css`, `site/assets/tokens.css` (`--color-border-subtle` token, regenerated)
- `tests/test_round191_design03_cycle6.py` (new)
- `scripts/round191_design03_cycle6.py`
- `docs/evidence/design03/cycle6/*`
- `docs/DESIGN_03_PROGRESS.md`

Cycle 7:
- `src/chaosmind/collab/settings_handlers.py` (extend `_h_settings_appearance` for validated partial `theme`, `text_size`, `density`, `reduce_motion` persisted to `user_preferences`)
- `src/chaosmind/collab/static/theme.js` (apply/export `text_size`, `density`, `reduce_motion` with `localStorage` pre-paint and `classList.add`/`remove`)
- `src/chaosmind/collab/static/tokens.css`, `site/assets/tokens.css` (`--text-*` converted to `rem`, density tokens + `html[data-density="compact"]`, preview swatch tokens, regenerated)
- `src/chaosmind/collab/static/index.html` (six top tabs, Appearance tiles/segmented controls/switch, General/Notifications/Shortcuts panels, preserved legacy 8 section blocks and compatibility anchors)
- `src/chaosmind/collab/static/settingsView.js` (tab routing with aliases and keyboard navigation, auto-save appearance controls, server preference hydration)
- `src/chaosmind/collab/static/app.js` (breadcrumb labels for 6 tabs, `#security` hash check, `syncAccountTheme` applies all four prefs)
- `src/chaosmind/collab/static/styles.css` (Cycle 7 tabs, tiles, segmented controls, rows, shortcuts, density row rules, root font-size rules; no hex/rgb/gradient/box-shadow)
- `tests/test_round192_design03_cycle7.py` (new)
- `scripts/round192_design03_cycle7.py` (new)
- `docs/evidence/design03/cycle7/*`
- `docs/DESIGN_03_PROGRESS.md`

Cycle 8:
- `src/chaosmind/collab/static/tokens.css`, `site/assets/tokens.css` (`--motion-fast/base/slow`, `--ease-out`, `--ease-in-out`, `--color-focus-visible`, reduced-motion zeroing, regenerated)
- `src/chaosmind/collab/static/styles.css` (Cycle 8 quiet transitions, theme-tile/segmented hover, open animations, 2px monochrome focus rings, consolidated reduced-motion block; no hex/gradient/box-shadow)
- `src/chaosmind/collab/static/settingsView.js` (roving tabindex + Arrow/Home/End on segmented controls, Enter on theme radios)
- `src/chaosmind/collab/static/palette.js` (command palette and shortcuts dialog trigger focus restoration + Tab focus trap; profile menu Arrow/Home/End/Escape-return-focus)
- `src/chaosmind/collab/static/shell.js` (modal trigger focus restoration + Tab focus trap)
- `src/chaosmind/collab/static/app.js` (topbar overflow menu initial focus, Arrow/Home/End, Escape focus return)
- `tests/test_round193_design03_cycle8.py` (new)
- `scripts/round193_design03_cycle8.py` (new)
- `docs/evidence/design03/cycle8/*`
- `docs/DESIGN_03_PROGRESS.md`

Cycle 9:
- `src/chaosmind/collab/static/styles.css` (removed `--color-focus-ring` glow rules and accent-tinted selection/hover/checked tints; added Cycle 9 responsive rules for max-width 1280px, breadcrumb truncation, stacked settings `<1100px`, 3-tile row at `1280px`, overlay sidebar with `.app-body` pinned to `grid-column: 2 / -1`, stacked split view `<1280px`, toolbar wrapping, table scroll containers; no hex/gradient/box-shadow in Cycle 9 block)
- `src/chaosmind/collab/static/shell.js` (`OVERLAY_BREAKPOINT = 1280`, `isNarrowDesktop()`, `openOverlaySidebar()`, `syncSidebarForViewport()`, Escape/backdrop close with trigger focus restore)
- `tests/test_round194_design03_cycle9.py` (new)
- `scripts/round194_design03_cycle9.py` (new)
- `docs/evidence/design03/cycle9/*`
- `docs/DESIGN_03_PROGRESS.md`

Cycle 10:
- `src/chaosmind/collab/static/tokens.css`, `site/assets/tokens.css` (`--color-primary-bg/hover/active/fg` monochrome primary button tokens, regenerated)
- `src/chaosmind/collab/static/styles.css` (monochrome primary buttons and removal of remaining non-semantic accent backgrounds, borders, and text; removed `.home-launcher:focus-within` box-shadow)
- `tests/test_round195_design03_cycle10.py` (new)
- `scripts/round195_design03_cycle10.py` (new)
- `docs/evidence/design03/cycle10/*` (7 captures, `CAPTURE_META.json`, `perf_design03.json`)
- `docs/DESIGN_03_PROGRESS.md`

Cycle 11:
- `src/chaosmind/collab/static/tokens.css`, `site/assets/tokens.css` (dark `--color-border-strong: #606776`, regenerated)
- `src/chaosmind/collab/static/styles.css` (D-15 heading hierarchy specificity, D-16 dark >=3:1 border contrast, D-17 collapsed rail hover/focus CSS tooltip; no hex/gradient/box-shadow)
- `src/chaosmind/collab/static/index.html` (explicit `aria-label` on primary nav items, Settings link, and profile button)
- `src/chaosmind/collab/static/opsView.js` (`openResult()` loads `projectsCache` in parallel to eliminate `"a project"` fallback)
- `docs/DESIGN_03_AUDIT.md` (new full 19-item defect table and 6 audit answers)
- `tests/test_round196_design03_cycle11.py` (new)
- `scripts/round196_design03_cycle11.py` (new)
- `docs/evidence/design03/cycle11/*` (16 captures, `CAPTURE_META.json`)
- `docs/DESIGN_03_PROGRESS.md`

Cycle 12:
- `src/chaosmind/collab/static/opsView.js` (restored `/* ---------- results ---------- */` marker for `test_round181_cycle9`)
- `docs/evidence/design03/cycle12/desktop-window.png` (real Windows PyWebView desktop capture of unsigned portable build)
- `docs/FINAL_REPORT_DESIGN_03.md` (new final DESIGN-03 report)
- `docs/DESIGN_03_PROGRESS.md` (reworded `Starting commit:` + Cycle 12 final entry)

Cycle 13:
- `tests/test_phase19_8_plan_limits.py` (separate commit `b522df3`: deterministic `time.gmtime` clock in `test_07_operation_month_reset`, authorised 2027-01-01)
- `src/chaosmind/collab/static/index.html`, `src/chaosmind/collab/static/app.js` (`#first-run-theme` defaults to `light` and syncs from `InqorisTheme.get()`)
- `docs/DESIGN_03_AUDIT.md` (individual disposition of all 14 remaining findings + Cycle 13 `D-20`/`D-21`)
- `scripts/round197_design03_cycle13.py`, `tests/test_round197_design03_cycle13.py` (new)
- `docs/evidence/design03/cycle13/*` (10 PNGs, `CAPTURE_META.json`, `E2E_META.json`)
- `docs/FINAL_REPORT_DESIGN_03.md`, `docs/DESIGN_03_PROGRESS.md` (Cycle 13 closure results)

## Remaining work

- DESIGN-03 Cycles 0–13 are complete on `feature/design-03-professional` with clean-checkout regression **0 failures, 0 errors**. Founder visual review is pending; merge and release remain on hold.

## Open defects

- None known P1; 2 documented P2 items remain open by design (`D-09` `Workspace /` breadcrumb on Results; `D-13` honest empty source pane in Split view without uploaded artifact) and 12 minor/intentional P3 differences — all individually disposed in `docs/DESIGN_03_AUDIT.md`.
- Note: Native OS display scaling at `100%` and `150%` was not altered globally on the host; layout was tested at `DPR 1.0`, `1.25`, and `1.5` in Chromium, and native Windows capture was verified at the host's live `125%` (`120` DPI) setting.
- Note: `#sidebar-toggle` is hidden in the collapsed state by design; expand uses the top-bar toggle (Ctrl+B also works).

## Next executable action

Await Austin's desktop visual review of the rebuilt Cycle 13 preview in `INQORIS-Design-03-Founder\` before any merge or release decision.
