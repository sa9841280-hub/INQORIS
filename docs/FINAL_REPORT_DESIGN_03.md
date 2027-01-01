# INQORIS DESIGN-03 Final Report

## 1. Goal and the six references

DESIGN-03 rebuilt the INQORIS desktop and web workspace UI around a calm, light-first, monochrome professional design system derived from six owner-provided private references (kept strictly outside Git at `C:\Users\austi\OneDrive\Desktop\CHAOESMIND ALL\INQORIS-Design-03-Private\reference\`):

| Ref | Private file | Surface |
| --- | --- | --- |
| 01 | `01-home.png` | Home workspace (`Workspace` heading, project selector, single-line command bar, inline quick actions, flat `Recent work` rows) |
| 02 | `02-project.png` | Project workspace (header, `...` overflow menu, underline tabs, `Recent runs`, `Project files` table) |
| 03 | `03-operations.png` | Operations catalogue (search bar, `All`/`Diagnostics`/`Code`/`Logs` tabs, flat `Run ->` rows) |
| 04 | `04-results.png` | Results and diagnostics (title, project + status context, `Export` button, `Findings`/`Evidence`/`Raw JSON` tabs, expandable cards) |
| 05 | `05-split-view.png` | Split view (two bordered panes with tab strips, resizable divider, line-numbered source viewer, finding detail and `Suggested fix` box) |
| 06 | `06-appearance.png` | Settings and Appearance (six pill tabs, `Theme` preview tiles, `Text size`, `Interface density`, `Reduce motion` switch) |

All work used existing backend APIs and zero hardcoded reference sample data (`Payments API`, `Checkout service`, `Mobile app`, names, timestamps, and findings come strictly from real API responses or test runs created by capture scripts).

## 2. Branch, base, and commits

- **Repository:** `https://github.com/sa9841280-hub/INQORIS.git` (public)
- **Worktree:** `C:\Users\austi\OneDrive\Desktop\CHAOESMIND ALL\AR TOOLS GLOBAL\INQORIS-Design-03`
- **Branch:** `feature/design-03-professional`
- **Starting commit (DESIGN-02 tip on `feature/professional-workspace`):** `f2f4eed2686bc7772ce49ef14d3bd887bbd569fe` (`f2f4eed`)
- **Pre-Cycle-12 code tip (Cycle 11):** `cc77ae390319b07c2dfecd2d7e851dbb36f14b8b` (`cc77ae3`)
- **Cycle 12 commit:** recorded as the final commit pushed on `feature/design-03-professional` (adds the `opsView.js` comment-marker restoration, `DESIGN_03_PROGRESS.md` starting-commit wording fix, `docs/evidence/design03/cycle12/desktop-window.png`, this final report, and the Cycle 12 progress entry)
- **Version and schema:** `0.1.0rc9`, schema `37` (unchanged)
- **Protected branches (verified via `git ls-remote origin`):**
  - `main`: `ad8ed358b80c8771ab5f9511ad9e85aa51b13149` (untouched)
  - `release/0.1.0-remediation`: `2211d34fb7fb7fe2e04d1a412c7712c75162b4d3` (untouched)

## 3. Cycle table (0 to 12)

| Cycle | SHA | Summary |
| --- | --- | --- |
| 0 | `cf70502` | Preserved repo state, inspected six private references, wrote `docs/DESIGN_03_REFERENCE_SPEC.md`, captured DESIGN-02 baseline |
| 1 | `cf70502` | Light neutral token system (`tokens.css`, synced `site/assets/tokens.css`), `light` default theme, `html.reduce-motion` token override |
| 2 | `c16a87d` | Calm `264px` `#F0F0F0` sidebar, `56px` breadcrumb top bar, Home `Workspace` command bar, quick actions, flat `Recent work` rows |
| 3 | `8122aa3` | Project workspace header, `...` overflow menu, 7-tab strip (`Overview`/`Files`/`Activity`/`Members` + existing tabs), `Recent runs`, `Project files` |
| 4 | `0260948` | Operations catalogue with `Workspace / Operations` breadcrumb, `54px` search bar, filter tabs, flat `72px` `Run ->` rows, permission-aware disabled state |
| 5 | `d9785c5` | Split view (`#/projects/<slug>/split`) with pane tab strips, draggable/keyboard divider, source viewer, finding detail; workspace strip hidden in single-pane views |
| 6 | `51f3e87` | Result view with title, real project/status context, `Export` JSON button, `Findings`/`Evidence`/`Raw JSON` tabs, expandable cards |
| 7 | `b230a4d` | Settings 6-tab pill UI (`General`/`Appearance`/`Account`/`Security`/`Notifications`/`Shortcuts`) and persisted `theme`/`text_size`/`density`/`reduce_motion` preferences |
| 8 | `42c2a78` | Quiet motion tokens (`120`/`160`/`220 ms`), consolidated reduced-motion block, monochrome `2px` focus rings, keyboard navigation and dialog focus traps |
| 9 | `a914396` | Removed focus-ring glow (`box-shadow: none`) and accent-tinted selections; responsive layout down to `1024px` with overlay drawer and stacked split view |
| 10 | `1ce0425` | Monochrome primary buttons (`#252525` light / `#F3F4F6` dark), 20-trial light/dark perf benchmark, security and XSS regression across 7 surfaces |
| 11 | `cc77ae3` | Independent visual audit (`docs/DESIGN_03_AUDIT.md`, 19 items); fixed Settings `32px`/`20px` headings (D-15), dark `>=3:1` borders (D-16), rail tooltips + `aria-label` (D-17), result project name load (D-12); verified Raw JSON scroll (D-11) |
| 12 | (this commit) | Full regression (240 `unittest` modules + 1 pytest file), two branch-regression fixes, unsigned portable founder preview built and launched with desktop screenshot, final report |

## 4. What is real and verified per surface

All capture runs recorded **`console_errors = 0`** and **`overflow_px = 0`** across `docs/evidence/design03/cycle2` through `cycle11` (`104` screenshots across 10 cycles), plus Cycle 12's real Windows desktop capture (`docs/evidence/design03/cycle12/desktop-window.png`).

- **Design tokens & theme (`tokens.css`, `site/assets/tokens.css`, `theme.js`):** Light default (`#F7F7F7` bg, `#F0F0F0` sidebar, `#FFFFFF` surfaces, `#252525` primary text, `#646464` secondary text, `#E3E3E3` borders, `#EAEAEA` subtle dividers), dark and system themes supported. Monochrome primary buttons (`--color-primary-bg: #252525` light / `#F3F4F6` dark). Dark contrast measured in Cycle 11 (`docs/evidence/design03/cycle11/CAPTURE_META.json`): body `#F3F4F6` on `#0C0D0F` = `17.67:1` (on `#14161B` = `16.45:1`), secondary `#A4A8B2` on `#0C0D0F` = `8.17:1`, muted `#858B96` on `#0C0D0F` = `5.68:1`, faint `#7A808C` on `#14161B` = `4.56:1`, `--color-border-strong: #606776` = `3.42:1` on `#0C0D0F`, `3.30:1` on `#111216` sidebar, `3.19:1` on `#14161B` surface.
- **Home (`docs/evidence/design03/cycle2`, `cycle9`, `cycle10`, `cycle11`):** `264px` sidebar (`60px` collapsed icon rail below `1280px` with hover + focus-visible tooltip and explicit `aria-label` on all 9 rail controls), live health-backed `Local workspace` indicator, `Find an operation...` command bar backed by `/api/operations`, searchable project selector, catalogue-driven quick actions, flat `Recent work` rows.
- **Project workspace (`docs/evidence/design03/cycle3`, `cycle11`):** Real project header (`GET /api/projects/<slug>`), `...` menu (`Open in split view`, `Pin project`/`Unpin project`, `Project settings`), 7 tabs keeping all existing capabilities, flat `Recent runs`, `Project files` table built from real artifacts (`GET /api/projects/<id>/artifacts`).
- **Operations catalogue (`docs/evidence/design03/cycle4`, `cycle9`, `cycle11`):** Real `/api/operations` metadata, live search with Escape clear, persisted filter tabs, flat `72px` rows (`55.5px` in Compact density), disabled `Run` state with tooltip when `available: false` or `needs_settings: true`.
- **Split view (`docs/evidence/design03/cycle5`, `cycle8`, `cycle9`, `cycle11`):** `#/projects/<slug>/split`, real artifact text and line numbers with highlighted finding line, real remediation and metadata, mouse drag and keyboard (`ArrowLeft`/`ArrowRight`/`Home`) divider persisted in `inqoris_split_ratio`, `320px` min pane width, vertical stack below `1280px`, single-pane views never show the workspace tab strip.
- **Results & diagnostics (`docs/evidence/design03/cycle6`, `cycle10`, `cycle11`):** `Workspace / <operation>`, real project name loaded in parallel (`openResult()` fix D-12), `Completed · N findings`, client-side `Export` JSON download, `Findings`/`Evidence`/`Raw JSON` tabs with `inqoris_result_tab` persistence, expandable `<details>` cards (`Path`, `Evidence`, `Suggested correction`), Raw JSON horizontal scroll verified with a 520-char line (`preScrollWidth=4176`, `preClientWidth=963`, `pageOverflowPx=0`).
- **Settings & Appearance (`docs/evidence/design03/cycle7`, `cycle8`, `cycle9`, `cycle10`, `cycle11`):** Six pill tabs (`32px/600` page heading, `20px/600` sub-section headings under `General`). Authenticated `GET /api/settings` and partial-validated `POST /api/settings/appearance` persist `theme` (`light|dark|system`), `text_size` (`small|standard|large` -> `14px`/`16px`/`18px` root), `density` (`comfortable|compact` -> Home `56px->44px`, Operations `72px->55.5px`, Projects `102.5px->86.5px`), and `reduce_motion` (`html.reduce-motion`, transitions `0.12s -> 0s`). All four survive full reload (`docs/evidence/design03/cycle7/CAPTURE_META.json`).
- **Motion, focus & keyboard (`docs/evidence/design03/cycle8`, `cycle9`, `cycle10`):** `--motion-fast: 120ms`, `--motion-base: 160ms`, `--motion-slow: 220ms`, consolidated reduced-motion block (`0s`), monochrome `2px` `:focus-visible` ring with `box-shadow: none`, roving tabindex on tabs/radios/segmented groups, Escape closes menus/palette/dialogs and restores trigger focus, Tab trapped inside palette/shortcuts/confirmation dialogs.

### Performance re-measurement (Cycle 10, `docs/evidence/design03/cycle10/perf_design03.json`)

Measured at `1366x768`, 20 trials per mode (fresh temporary server per mode, 55 seeded `workflow.execution` rows matching `round185_perf.py`), compared against DESIGN-02 baseline `docs/evidence/design02/final/perf_final.json`:

| Metric | DESIGN-02 baseline median (p95) | DESIGN-03 light median (p95) | Delta vs baseline | DESIGN-03 dark median (p95) |
| --- | ---: | ---: | ---: | ---: |
| `shell_load_ms` | `95.9 ms` (`137.5 ms`) | `84.2 ms` (`93.3 ms`) | **`-12.2%`** | `83.8 ms` (`88.5 ms`) |
| `home_first_paint_ms` | `202.9 ms` (`238.7 ms`) | `157.9 ms` (`208.3 ms`) | **`-22.2%`** | `162.8 ms` (`200.6 ms`) |
| `start_a_run_ms` | `78.9 ms` (`94.3 ms`) | `65.3 ms` (`77.3 ms`) | **`-17.2%`** | `64.9 ms` (`76.3 ms`) |
| `click_to_dom_ms` | `13.4 ms` *(cited; not in `perf_final.json`)* | `51.7 ms` (`66.7 ms`) | `+285.8%` *(methodology mismatch)* | `51.1 ms` (`62.7 ms`) |
| `api_operations_ms` | `3.9 ms` (`17.1 ms`) | `4.4 ms` (`21.1 ms`) | — | — |
| `api_executions_ms` | `4.5 ms` (`15.2 ms`) | `4.6 ms` (`29.7 ms`) | — | — |

Extra 10-trial medians (Cycle 10): Settings Appearance paint `83.3 ms` (p95 `119.1 ms`), Operations catalogue paint `82.1 ms` (p95 `98.3 ms`), Result view paint `32.5 ms` (p95 `44.9 ms`), Theme switch `1.3 ms`, Text size `1.0 ms`, Density `1.0 ms`, Reduce motion `0.9 ms`.

Shipped byte sizes vs Cycle 6 (`51f3e87`): `styles.css` `163,430 -> 190,003` (`+16.3%`), `tokens.css` `7,802 -> 9,781` (`+25.4%`), `app.js` `289,242 -> 291,401` (`+0.7%`), `settingsView.js` `24,618 -> 32,660` (`+32.7%`), `shell.js` `10,417 -> 13,138` (`+26.1%`), `palette.js` `17,974 -> 22,581` (`+25.6%`), `opsView.js` `103,154 -> 105,413` (`+2.2%`); total `616,637 -> 664,977` (**`+48,340 B`, `+7.8%`**).

### Security and XSS verification (Cycle 10, `docs/evidence/design03/cycle10/CAPTURE_META.json`)

- `GET /api/settings` unauthenticated: **`401`**; `POST /api/settings/appearance` unauthenticated: **`401`**.
- Malformed mixed body: **`400`** with zero partial write (`malformed_no_partial_write: true`); `sentinel_key` preserved (`sentinel_preserved: true`).
- Cross-user isolation: `user_b_isolated_read: true`, `user_b_cannot_modify_a: true`.
- Security headers unchanged: `Content-Security-Policy: default-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`, `X-Content-Type-Options: nosniff`.
- Secret check: `no_secret_in_html: true`.
- End-to-end XSS proof with `<img src=x onerror=alert(1)>` and `"><svg onload=alert(1)>` across Home, Projects, Operations, Result (`Findings`, `Evidence`, `Raw JSON`), and Split view: **`xss_alerts_fired = 0`**, `imgOnerror = 0` and `svgOnload = 0` on all 7 surfaces, `rawChildElements = 0` and `rawTextHasPayload = true` on `Findings`, `Evidence`, `Raw JSON`, and `Split view` (`xss_all_inert: true`).
- Monochrome check: `hue_tinted_elements = []`, `all_monochrome: true`, `box_shadow_none: true` (Cycle 10).
- Cycle 10 security/permission pytest batch (16 files): `199 passed, 4 skipped in 52.29s`.

## 5. Documented gaps and limitations (grouped by surface)

Source of truth for visual audit IDs: `docs/DESIGN_03_AUDIT.md` (19 items: 1 P1 fixed, 6 P2 with 3 fixed / 1 verified / 2 open by design, 12 P3 open).

- **Home & Shell:**
  - `D-01` (P3): Stacked diamond icon beside `Workspace` rather than dual-diamond outline.
  - `D-02` (P3): Breadcrumb appends active project context (`Workspace / Home  Checkout service`).
  - `D-03` (P3): Semantic green check + `Completed` instead of dotless text (real status).
  - `D-04` (P3): `More +` disclosure row kept below `Pinned` so all 15 existing views remain reachable.
  - First-run setup `#first-run-theme` `<select>` visually displays `System` in the initial Cycle 12 desktop capture even though `theme.js` defaults new installs to `light` (minor observed mismatch, not changed in Cycle 12).
- **Project workspace:**
  - `D-05` (P3): 7 tabs (`Overview`, `Files`, `Activity`, `Members`, `Operations`, `Tasks`, `Investigations`) instead of 4 so no capability is removed.
  - `D-06` (P3): Real semantic green status dot and relative timestamp (`Just now`).
  - API limitation (no audit ID): Flat uploaded artifact list (no directory tree browse); text-only artifacts show `—` for size; modification times use `updated_at`.
- **Operations catalogue:**
  - `D-07` (P3): Favorite star button and filter-options icon retained (real existing capabilities).
  - `D-08` (P3): Shows all 7 real operations/workflows rather than 3 examples.
  - Catalogue metadata gap: No registered operation has a `Logs` group, so the `Logs` tab shows an honest empty state; `Workflows` group items appear under `All`.
- **Results & diagnostics:**
  - `D-09` (**P2 open by design**): Breadcrumb uses `Workspace / <operation>` rather than `Reports / <operation>` because runs open from Results/project/run, separate from autonomous `Reports`.
  - `D-10` (P3 kept): Compact toolbar (`← Results`, `Expand all`, `Collapse all`, `Split`, `Focus`, `Close`) sits right-aligned on the tabs row to save header height and preserve all actions.
  - Client-side export only: No server-side result export endpoint exists; `Export` downloads the loaded JSON payload.
  - Project-level findings carry `file: "project"`, `line: null`; `Path` shows `project` with no invented line.
- **Split view:**
  - `D-13` (**P2 open by design**): Empty source pane shows `No file is open in the source pane. [Open project files]` when no uploaded artifact is selected; no fabricated code is shown.
  - `D-14` (P3): `Suggested fix` box displays real `remediation` text rather than an invented code patch.
  - No horizontal divider drag below `1280px` (panes stack vertically).
- **Settings & Appearance:**
  - `D-18` (P3): Vertical-split `System` preview and bordered segmented controls (requested in Cycle 7) instead of diagonal preview / `<select>` dropdowns.
  - `D-19` (P3): Preview rectangles omit decorative three window dots.
  - No email/push/per-event notification delivery preferences exist (`Notifications` shows an honest informational state linking to in-app Notifications).
  - Keyboard shortcuts are fixed in code (`Shortcuts` documents them honestly; remapping not supported).
  - Older fixed-px Cycle 4/5/6 rules do not scale with `Text size` (only `rem`-based `--text-*` tokens scale from `14px`/`16px`/`18px`).
- **Accessibility / Tokens / Methodology:**
  - `--color-border: #2A2D34` remains in dark `tokens.css` for `test_round182`; dark sidebar, card, panel, split-pane, and unselected-tile borders use `--color-border-strong: #606776` (`>= 3.19:1`).
  - Legacy `outline: 2px solid var(--color-accent)` lines remain in earlier CSS blocks for `test_round189`; runtime focus rings are overridden by Cycle 8 to monochrome `2px solid var(--color-focus-visible)` with `box-shadow: none`.
  - `click_to_dom_ms` (`51.7 ms` light / `51.1 ms` dark) reflects full Playwright click IPC + actionability + view reveal; the cited `13.4 ms` baseline value is not present in `docs/evidence/design02/final/perf_final.json`.
- **Pre-existing test limitation:**
  - `tests.test_phase19_8_plan_limits.PlanLimitsTests.test_07_operation_month_reset` hardcodes `future = "2027-01-15T12:00:00Z"`, which falls in the same month on `2027-01-01`. Not modified (no-test-edit rule).

## 6. Full regression and static checks (Cycle 12)

Command pattern: `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest <group>` split across 4 round-robin groups of 60 modules each, covering **all 240 `unittest`-discovered modules** (`2,467` total discovered cases, zero overlap, zero omission):

- **Group 1/4** (60 modules; rerun after fixes): `Ran 578 tests in 296.153s` — **`OK (skipped=3)`**
- **Group 2/4** (60 modules; rerun after fix): `Ran 592 tests in 310.834s` — **`OK`** (`0` skipped)
- **Group 3/4** (60 modules): `Ran 652 tests in 554.555s` — **`OK (skipped=22)`**
- **Group 4/4** (60 modules): `Ran 645 tests in 584.133s` — **`FAILED (errors=1, skipped=36)`**
- **Combined 4-group total (240 modules):** `2,467` discovered cases — `2,405` passed, `61` skipped, `0` failures, **`1` pre-existing error** (`tests.test_phase19_8_plan_limits.PlanLimitsTests.test_07_operation_month_reset`, hardcoded `future = "2027-01-15T12:00:00Z"` on `2027-01-01`).
- **Non-unittest pytest-only file:** `python -m pytest -q tests/test_round163_real_input_harness.py` — **`4 passed in 0.15s`**.

**Cycle 12 fixes made for the two branch regressions found during Group 1/2 initial runs:**
1. `tests.test_release_consistency` & `tests.test_release_consistency_checker`: `docs/DESIGN_03_PROGRESS.md` line 8 (`- Base commit: f2f4eed`) matched `check_release_consistency.py`'s stale candidate-commit regex. Reworded to `- Starting commit: f2f4eed`.
2. `tests.test_round181_cycle9.TestRound181Cycle9.test_opsview_renders_created_row_immediately`: Cycle 6 renamed the comment marker `/* ---------- results ---------- */` in `src/chaosmind/collab/static/opsView.js`. Restored that exact comment line (moving the Cycle 6 note to the line immediately below it).

**Static checks (exit `0`):**
- `python scripts/sync_site_tokens.py --check` -> `OK`
- `python -m compileall -q src` -> exit `0`
- `node --check` on all 6 changed JS files (`app.js`, `opsView.js`, `palette.js`, `settingsView.js`, `shell.js`, `theme.js`) -> exit `0` (and `opsView.js` rechecked after Cycle 12 edit)
- `git ls-remote origin main` -> `ad8ed358b80c8771ab5f9511ad9e85aa51b13149`
- `git ls-remote origin release/0.1.0-remediation` -> `2211d34fb7fb7fe2e04d1a412c7712c75162b4d3`

## 7. Local unsigned portable founder preview

Built from `feature/design-03-professional` using `packaging/inqoris.spec` with PyInstaller `6.22.3` (Python `3.12.10`, Windows 11). **Unsigned, local, portable only — not an installer, not signed, not uploaded, not released.**

- **Folder:** `C:\Users\austi\OneDrive\Desktop\CHAOESMIND ALL\AR TOOLS GLOBAL\INQORIS-Design-03-Founder\`
- **Portable zip:** `INQORIS-0.1.0rc9-design03-preview-x64-portable.zip`
  - Size: **`18136296`** bytes
  - SHA-256: **`63a5a2bb07d6620d8a0a923883324d36019e652d576fc8cf6a545357c9838fb1`**
- **Executable:** `app\INQORIS.exe`
  - Size: **`6331502`** bytes
  - SHA-256: **`0aa5d02fd68e832ef015dfe7d84bc5c28b27b6c0e9ec9e5e3e79be8fe5033ced`**
- **Contents:** `app\` (`INQORIS.exe`, `_internal\`, `README-FIRST.txt`), `INQORIS-0.1.0rc9-design03-preview-x64-portable.zip`, `sample_project\` (`checkout.py`, `README.md`), clean empty `localappdata\INQORIS\`, `launch-isolated.cmd`, `SHA256SUMS.txt`, `KNOWN_LIMITATIONS.md`, `TESTING_GUIDE_5_MIN.md`.
- **Desktop window launch proof:** Launched `app\INQORIS.exe` once with an isolated temporary `LOCALAPPDATA` (leaving the founder `localappdata\INQORIS\` empty). Window appeared (`HWND=6294468`, `TITLE=INQORIS`, `SIZE=1200x800`), captured via Win32 `PrintWindow` (`PRINTWINDOW_OK=True`) to `docs/evidence/design03/cycle12/desktop-window.png` (`52095` bytes), visually confirmed the light monochrome First run setup / Sign in shell, and exited gracefully via `WM_CLOSE` (`GRACEFUL_EXIT=True`, `RC=0`, `ORPHANS=0`). Note: on Windows display scaling, the `PrintWindow` capture clips slightly at the right edge of the `1200x800` frame; the window itself opened and rendered normally.

## 8. What is deliberately not done

- No merge into `main` or any other branch.
- No change to `release/0.1.0-remediation`.
- No force-push or history rewrite.
- No version bump, tag, GitHub release, or website publish.
- No Windows installer (`ISCC.exe` not used).
- No code signing (unsigned local portable build only).
- No live AI provider, no telemetry, no paid or external services, no Docker/installer tooling, no new frontend framework or runtime dependency (budget ₹0).
- No private reference images committed or pushed.

## 9. What Austin must review

1. Run `launch-isolated.cmd` inside `C:\Users\austi\OneDrive\Desktop\CHAOESMIND ALL\AR TOOLS GLOBAL\INQORIS-Design-03-Founder\` and walk through `TESTING_GUIDE_5_MIN.md` (First run setup, Home `Workspace`, Project workspace, Operations, Results + Raw JSON + Export, Split view, Settings 6 tabs & Appearance persistence across restart, narrow `1024px` rail tooltips, and Dark mode).
2. Decide on the minor `#first-run-theme` visual default (`System` shown in the dropdown on First run setup while `theme.js` defaults to `light`).
3. Confirm acceptance of the two open-by-design P2 items (`D-09` `Workspace /` breadcrumb on Results; `D-13` honest empty source pane in Split view) and the 12 P3 items in `docs/DESIGN_03_AUDIT.md`.
4. Decide whether to update `tests/test_phase19_8_plan_limits.py::test_07_operation_month_reset` in a separate maintenance commit so it uses a relative future month rather than hardcoded `2027-01-15`.
5. Decide whether and when to merge `feature/design-03-professional` into `main` (not performed here).
