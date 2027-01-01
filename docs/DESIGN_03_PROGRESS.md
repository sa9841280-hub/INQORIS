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

## Changed files

- `src/chaosmind/collab/static/tokens.css`
- `src/chaosmind/collab/static/theme.js`
- `site/assets/tokens.css` (generated)
- `docs/DESIGN_03_PROGRESS.md`
- `docs/DESIGN_03_REFERENCE_SPEC.md`

## Remaining work

- Cycle 2+: shell, sidebar and typography rework to the references.
- Home workspace rework (reference 01).
- Project workspace rework (reference 02).
- Operations catalogue rework (reference 03).
- Results / diagnostics rework (reference 04).
- Split view source + diagnostic pane rework (reference 05).
- Settings / appearance rework incl. the working Reduce motion switch wired to `html.reduce-motion` (reference 06).
- Remove leftover DESIGN-02 visual artifacts: marquee/scroll fade gradients, skeleton shimmer gradient, blue-tinted leftover surfaces, emoji-free audit of copy.
- Component-level token audit: radii currently keep `--radius-input: 10px` / `--radius-launcher: 14px` because the DESIGN-02 contract test asserts them; new components should use 6-8px radii.
- Cycle 9 performance re-measurement against `docs/evidence/design02/final/perf_final.json`.

## Open defects

- None known at end of Cycle 1. The visual component layer still renders the DESIGN-02 dark-first layout while using the new light tokens; a pixel comparison against the six references has not been done yet.

## Next executable action

Start Cycle 2: rebuild the shell and sidebar markup/styles to reference 01 (264px grey sidebar, INQORIS wordmark, Search + Ctrl K, Home/Projects/Operations/Workflows/Reports/History, Pinned, Settings + account row, top bar breadcrumb + Local workspace + overflow), keeping all existing capabilities and tests intact.
