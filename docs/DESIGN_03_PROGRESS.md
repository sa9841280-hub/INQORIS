# INQORIS DESIGN-03 progress record

Authoritative progress record for INQORIS DESIGN-03. Update after every cycle.

## Current state

- Branch: `feature/design-03-professional`
- Base commit: `f2f4eed` (DESIGN-02 tip, `feature/professional-workspace`)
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

## Remaining work

- Cycle 7: settings/appearance view (reference 06), including wiring `Text size` and `Interface density` to real stored preferences.
- Component-level token audit: radii keep `--radius-input: 10px` / `--radius-launcher: 14px` because the DESIGN-02 contract test asserts them; new components use 6-8px radii.
- Cycle 9 performance re-measurement against `docs/evidence/design02/final/perf_final.json`.

## Open defects

- None known at end of Cycle 6. Settings/appearance still shows the DESIGN-02 layout (Cycle 7); Home, project workspace, operations catalogue, split view and result view now match references 01, 02, 03, 05 and 04.
- Known limitation (documented gap): the result view shows the real remediation text and real line, not a corrected code snippet, because the diagnostics result gives no corrected code; project-level findings have no line and show the real `file` value (`project`).
- Note: `#sidebar-toggle` is hidden in the collapsed state by design; expand uses the top-bar toggle (Ctrl+B also works).

## Next executable action

Start Cycle 7: rebuild settings/appearance to reference 06 using real stored preferences, including Text size and Interface density.
