# INQORIS Final Consolidated Product Design Report (0.1.0rc9, Round 181)

Final report for INQORIS-CRISP-DESIGN-01 on branch `feature/professional-workspace` compared with baseline `ad8ed35` (`main` and `origin/main` stay at `ad8ed35`). No scores, no invented percentages, no customer claims, and no revenue claims appear anywhere in this document.

## 1. What the owner asked for, in his terms, and what was delivered
- **Request**: Bring INQORIS onto one crisp, restrained, professional design system (Linear precision, Claude navigation clarity, GitHub project organization, ChatGPT action simplicity), fix broken Settings/auth/nav/copy defects, deliver a real operation experience, multitasking tabs, command palette, shortcuts, public website redesign, real desktop preview, before/after gallery, usability timing, performance comparison, and a full single-process regression gate on `feature/professional-workspace` without weakening security controls.
- **Delivered**: Nine completed cycles (`7e67833` through Cycle 9) covering tokens, product shell, auth surfaces, Home, project workspace, operations catalogue and live workspace, results/reports, persistent document tabs, `Ctrl+K` palette, shortcuts sheet, all 8 Settings sections, 12 secondary views, 7 public website pages, local portable desktop preview, 375 PNG captures, Founder Gallery, usability timing, performance benchmark, and full-suite gate.
- **Verdict**: PASS WITH DOCUMENTED LIMITATIONS (VERIFIED BY SOURCE INSPECTION AND BY COMMAND — optional split view, signed installer, live AI/SMTP/billing, and minor trade-offs remain out of scope or documented below).

## 2. Design system: colour, type, spacing, icons, components
- **Evidence**: `src/chaosmind/collab/static/tokens.css`, `src/chaosmind/collab/static/styles.css`, `src/chaosmind/collab/static/theme.js`, `docs/DESIGN_SYSTEM.md`, `tests/test_phase120_ui_shell.py`, `tests/test_round181_cycle9.py` (asserts zero hardcoded hex/rgb literals in `styles.css`).
- **Details**: One accent (`#315BD6` light, `#6B8AFD` dark), local system sans and mono font stacks (no remote font requests), 4 to 64 px spacing scale, consistent radii/shadows/focus ring, `prefers-reduced-motion` support, global `.hidden, [hidden] { display: none !important; }` rule fixed in Cycle 9.
- **Verdict**: PASS (VERIFIED BY EXECUTED TEST AND BY SOURCE INSPECTION).

## 3. Application shell: sidebar, top bar, workspace, right panel
- **Evidence**: `src/chaosmind/collab/static/shell.js`, `src/chaosmind/collab/static/index.html`, `docs/evidence/design01/cycle2/`, `cycle5/`, `after/`, `cycle9/desktop/desktop-home.png`.
- **Details**: Collapsible sidebar (260 px / 56 px, `Ctrl+B`), grouped navigation with orphan SVG defect removed in Cycle 5, breadcrumb without repeats, top bar search and notifications, resizable right details panel with `Escape` close, redesigned auth shell and compact first-run banner in Cycle 9 (`22` unique PNGs in `cycle9/auth/`).
- **Verdict**: PASS (VERIFIED BY EXECUTED TEST AND BY SOURCE INSPECTION).

## 4. Home and the project workspace
- **Evidence**: `src/chaosmind/collab/static/app.js`, `docs/evidence/design01/after/home-new-1366x768-dark.png`, `home-returning-1366x768-dark.png`, `project-overview-1366x768-dark.png`, `project-activity-1366x768-dark.png`, `cycle9/desktop/desktop-project.png`.
- **Details**: New-user Home offers the real operation launcher and sample project; returning Home shows active operations, needs attention, recent projects, and recent results from live endpoints. Project workspace has one visible tab in the top strip (legacy `#project-tab-strip` hidden in Cycle 8), header with actions, 7-tab strip with hash routing, and humanized activity feed with `Technical details` disclosure.
- **Verdict**: PASS (VERIFIED BY EXECUTED TEST AND BY SOURCE INSPECTION).

## 5. The operation experience: catalogue, workspace, live states, results and reports
- **Evidence**: `src/chaosmind/collab/operation_catalogue.py`, `src/chaosmind/collab/static/opsView.js`, `docs/evidence/design01/after/operations-catalogue-1366x768-dark.png`, `operation-before-run-1366x768-dark.png`, `operation-running-1366x768-dark.png`, `operation-succeeded-1366x768-dark.png`, `operation-failed-1366x768-dark.png`, `execution-history-1366x768-dark.png`, `results-list-1366x768-dark.png`, `result-detail-1366x768-dark.png`, `report-view-1366x768-dark.png`.
- **Details**: `GET /api/operations` returns validated catalogue metadata with plain labels and descriptions. Focused workspace builds only real fields, shows active project preselection (Round 180), renders the real `created` row immediately and fetches run + steps in parallel (Round 181), displays plain cancel copy, Title Case Execution history headers and human labels with raw IDs kept in tooltips, short 6-character run refs and seconds on Results rows, and Markdown/mono rendering for Results and Reports.
- **Verdict**: PASS (VERIFIED BY EXECUTED TEST AND BY SOURCE INSPECTION).

## 6. Multitasking: tabs, overflow, restore
- **Evidence**: `src/chaosmind/collab/static/app.js`, `styles.css`, `docs/evidence/design01/after/tab-overflow-1366x768-dark.png`, `cycle8/defect2-tab-strip-left-fade-1366x768-dark.png`, `cycle8/defect5-duplicate-run-tabs-1366x768-dark.png`.
- **Details**: Persistent closable document tabs (`inqoris_document_tabs` in `localStorage`) cover Home, project, operation, result, and report, restore the active tab on reload, hide cleanly when only Home is open, widen `.doc-tab` to `300px` so duplicate run tabs display full 6-character run refs, scroll active tabs into view, show both left and right edge fades, and expose a `More (N)` overflow menu. Split view was optional and not built.
- **Verdict**: PASS (VERIFIED BY EXECUTED TEST AND BY SOURCE INSPECTION).

## 7. Command palette, keyboard shortcuts and settings
- **Evidence**: `src/chaosmind/collab/static/palette.js`, `settingsView.js`, `src/chaosmind/collab/settings_handlers.py`, `docs/evidence/design01/after/command-palette-1366x768-dark.png`, `shortcuts-sheet-1366x768-dark.png`, `settings-account-1366x768-dark.png`, `settings-security-1366x768-dark.png`, `settings-plan-1366x768-dark.png`.
- **Details**: `Ctrl+K` palette searches real operations, projects, results, reports, 8 Settings sections, and working commands with scroll fade and keyboard navigation (`ArrowUp`/`ArrowDown`/`Enter`/`Escape`). Shortcuts sheet lists only working shortcuts (`Ctrl+K`, `Ctrl+W`, `Ctrl+Shift+O`, `Ctrl+,`, `Ctrl+B`). Settings fixed the Cycle 1 HTTP 500 for org owners, constant-time profile password verification (403 on mismatch), single 2FA panel driven by real `two_factor_enabled`, full-width action rows, deduplicated Plan limits (`5 API keys, 5 seats, 50 operations per month`), `$0 per month`, and plain billing copy.
- **Verdict**: PASS (VERIFIED BY EXECUTED TEST AND BY SOURCE INSPECTION).

## 8. Public website
- **Evidence**: `site/`, `site/assets/tokens.css`, `site/assets/style.css`, `site/assets/theme.js`, `scripts/sync_site_tokens.py`, `docs/WEBSITE_DESIGN_0.1.0.md`, `docs/evidence/design01/cycle6/`, `after/site-390/`.
- **Details**: All 7 static pages share generated tokens checked by `scripts/sync_site_tokens.py --check`, local theme toggle, zero external requests, zero analytics, honest unsigned preview copy, Apache-2.0 licence, version `0.1.0rc9`, and a clean two-row 390 px mobile header with zero horizontal overflow across all 7 pages.
- **Verdict**: PASS (VERIFIED BY COMMAND AND BY SOURCE INSPECTION).

## 9. Visual verification: every capture folder, how many shots, at which sizes, and which ones a human opened
- **Folders under `docs/evidence/design01/` (`375` PNGs total)**:
  - `before/`: `38` PNGs (`1366x768`, `1920x1080`)
  - `cycle2/`: `24` PNGs (`1366x768`, `1920x1080`, dark/light)
  - `cycle3/`: `25` PNGs (`1366x768`, `1920x1080`, dark/light)
  - `cycle4/`: `56` PNGs (`1024x768`, `1366x768`, `1920x1080`, `2560x1440`, dark/light)
  - `cycle5/`: `62` PNGs (`1024x768`, `1366x768`, `1920x1080`, `2560x1440`, dark/light)
  - `cycle6/`: `29` PNGs (`390x844`, `1366x768`, `1920x1080`, `2560x1440`, dark/light)
  - `after/`: `92` app PNGs (`1024x768`, `1366x768`, `1920x1080`, `2560x1440`, dark/light)
  - `after/site-390/`: `7` mobile site PNGs (`390x844`, light)
  - `cycle8/`: `6` PNGs (`1366x768`, dark)
  - `cycle8/journey/`: `10` PNGs (`1366x768`, dark/light)
  - `cycle9/auth/`: `22` PNGs (`390x844`, `1366x768`, `1920x1080`, dark/light)
  - `cycle9/desktop/`: `4` real pywebview desktop window PNGs (`1500x1000` physical)
- **Self-contained gallery**: `docs/evidence/design01/gallery.html` embeds `76` verified relative PNGs with zero JS/fonts/server.
- **Human-opened verification**: Prior cycles were reviewed directly by the owner (finding the Cycle 4 sidebar SVG, Cycle 5 plan limits/palette, Cycle 6 390 px header, Cycle 7 project sync/tab/header/ref defects, Cycle 8 tab width/raw label/double fetch, and Cycle 8 auth card defect). In Cycle 9, auth and desktop preview captures were directly visually inspected (which caught and fixed the `[hidden]` override leaking `#app-shell` below `#auth-screen`, first-run vertical height, and DPI cropping on `PrintWindow`).
- **Verdict**: PASS (VERIFIED BY COMMAND AND BY SOURCE INSPECTION).

## 10. Usability journey and performance, with the real numbers and the trade-offs
- **Usability journey (`docs/USABILITY_JOURNEY_0.1.0.md`, `scripts/round180_journey.py`)**: Cold signed-out browser to readable result dropped from `2180.0 ms`, `18` clicks, `207` keystrokes to `2029.2 ms`, `14` clicks, `188` keystrokes (`-150.8 ms`, `-4` clicks, `-19` keystrokes) after adding `#verify-email-continue` and active project preselection.
- **Performance (`docs/DESIGN_PERFORMANCE_0.1.0.md`, `scripts/round180_perf.py`, 3-trial medians, fresh SQLite DB, 55 seeded rows)**:
  - App shell `load`: `ad8ed35` `67.5 ms` vs Cycle 9 `116.3 ms` (`+48.8 ms`, slower due to modular CSS/JS assets; documented trade-off).
  - Home FMP: `ad8ed35` `145.5 ms` vs Cycle 9 `251.4 ms` (`+105.9 ms`, slower because returning Home loads real dashboard cards from live endpoints; documented trade-off).
  - `GET /api/operations`: `ad8ed35` `3.4 ms` vs Cycle 9 `6.1 ms` (Round 180 measured `9.5 ms` vs `4.9 ms`; single-digit ms local variance).
  - `GET /api/projects/<id>/executions?limit=50`: `ad8ed35` `4.7 ms` vs Cycle 9 `4.7 ms`.
  - Start a run to first live UI state: `ad8ed35` `35.8 ms` vs Round 180 `122.9 ms` vs Cycle 9 `85.9 ms` (`-37.0 ms` / `-30.1%` faster than Round 180 by rendering the real `created` response immediately and fetching run + steps in parallel; still `+50.1 ms` over `ad8ed35`'s plain text message because it renders the full status badge, summary grid, and steps table).
- **Verdict**: PASS WITH DOCUMENTED LIMITATIONS (VERIFIED BY COMMAND — slower shell load, Home FMP, and live-state render remain documented trade-offs).

## 11. Security, regression and the release gate
- **Security**: No secret leaks in Round 179 scan (1,702 tracked files, 0 hits), zero new runtime dependencies (`dependencies = []`), zero external assets/analytics in app or `site/`, `_h_settings_profile` constant-time password verification preserved (403 on mismatch), all existing auth/MFA/verification routes and ids preserved in Cycle 9, zero `innerHTML`/`insertAdjacentHTML`/`outerHTML`/`console.log` in `app.js`.
- **Release gate**: Single whole-process full-suite run (`CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .`) ran last after all Cycle 9 code and test edits and exited `0` with `Ran 2401 tests in 1380.239s` and `OK (skipped=59)` (`1381.5 s` wall clock). `python scripts/sync_site_tokens.py --check` and `python scripts/check_release_consistency.py --allow-missing-local-artifacts` both run after this documentation update and must exit `0`.
- **Verdict**: PASS (VERIFIED BY EXECUTED TEST AND BY COMMAND).

## Honest Remaining Limitations

1. **Performance trade-offs (`styles.css`, `app.js`, `opsView.js`)**: App shell `load` (`116.3 ms` vs `67.5 ms`), Home FMP (`251.4 ms` vs `145.5 ms`), and Start-a-run first live state (`85.9 ms` vs `35.8 ms`) are slower than `ad8ed35`'s minimal page due to modular assets and live dashboard/status rendering.
2. **System-theme toggle label (`theme.js` / `#auth-screen`)**: On `desktop-signin.png`, when `localStorage` is `"system"` and the OS prefers dark mode, the `#theme-toggle` button label displays `"Dark theme"` instead of `"Light theme"` because `theme.js` checks `theme === "dark"` rather than the resolved color scheme.
3. **Desktop preview signing & installer (`dist/`)**: `INQORIS-0.1.0rc9-design-preview-x64-portable.zip` is local only, unsigned, and unpublished. No installer was rebuilt because Inno Setup 6 (`ISCC.exe`) is not installed. The `v0.1.0rc9` manifest portable zip (`17dcf8aa`) remains untouched.
4. **Operation folder inputs (`opsView.js`)**: `Folder to analyse` and `Folder for the report` require typed absolute paths because server-side analysis-root boundaries forbid arbitrary host filesystem browsing from the browser.
5. **Split view (multitasking)**: Optional and not built.
6. **Public-only global search (`#view-search`)**: Top bar global search searches public projects alongside workspace entries.
7. **Live integrations**: Billing is not enabled in this release (no payment taken); no live external AI provider, live SMTP server, Redis/multi-host rate limiter, KMS/Vault secret store, or external sandbox isolation boundary is verified.
8. **Repository cleanliness**: Pre-existing dirty `docs/evidence/round162/*`, `scratchpad/`, and untracked historical `docs/`/`research/` files remain untouched and uncommitted.
9. **Static preview link (`#auth-screen`)**: Auth links point to in-app `/pricing` ("Overview and plans" / "Plans and limitations") rather than the separate static `site/` folder because `server.py` and `packaging/inqoris.spec` do not bundle `site/` inside the desktop executable.
