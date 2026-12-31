# INQORIS Design After Review (0.1.0rc9, Cycle 7)

Strict visual review of the 26 after surfaces in `docs/evidence/design01/after/` plus the 7 mobile website header checks in `docs/evidence/design01/after/site-390/`.

## Surface Verdicts

| # | Surface | Purpose | What changed since baseline | Screenshot | Verdict |
| --- | --- | --- | --- | --- | --- |
| 1 | Home (new user) | First-run launcher with no projects | Replaced raw onboarding dump with welcome card, project picker, operation picker, and sample-project action | `docs/evidence/design01/after/home-new-1366x768-dark.png` | PASS |
| 2 | Home (returning user) | Returning workspace dashboard | Added shell navigation and structured summary cards (Continue, Active, Attention, Recent projects/results) | `docs/evidence/design01/after/home-returning-1366x768-dark.png` | PASS |
| 3 | Projects list | Create, browse and discover projects | Cycle 7 upgraded header, Refresh action, `.form-grid` create form, `.form-actions` button width, and tag/button spacing | `docs/evidence/design01/after/projects-list-1366x768-dark.png` | PASS |
| 4 | Project overview | Project metadata, active work, tasks, results | Unified header, status badges, plain labels, activity disclosure | `docs/evidence/design01/after/project-overview-1366x768-dark.png` | PASS WITH DOCUMENTED LIMITATIONS |
| 5 | Project activity | Chronological project activity feed | Plain actor/action sentences with relative time and collapsible Technical details | `docs/evidence/design01/after/project-activity-1366x768-dark.png` | PASS |
| 6 | Operations catalogue | Browse and search all registered operations | Grouped cards with plain descriptions, search box, no raw operation identifiers | `docs/evidence/design01/after/operations-catalogue-1366x768-dark.png` | PASS |
| 7 | Operation before run | Configure and start an operation | Generated from real API catalogue fields, plain JSON placeholder with monospace font, plain cancel note | `docs/evidence/design01/after/operation-before-run-1366x768-dark.png` | PASS |
| 8 | Operation running | Live running state and elapsed timer | Live Running badge, elapsed seconds, step table area | `docs/evidence/design01/after/operation-running-1366x768-dark.png` | PASS |
| 9 | Operation succeeded | Finished run summary and Open result | Succeeded badge, step table, Open result action | `docs/evidence/design01/after/operation-succeeded-1366x768-dark.png` | PASS WITH DOCUMENTED LIMITATIONS |
| 10 | Operation failed | Failed run error details | Real error box with Failed badge and elapsed time | `docs/evidence/design01/after/operation-failed-1366x768-dark.png` | PASS |
| 11 | Execution history | Table and create form for runs | Cycle 7 switched Operation select labels to plain names via `operationLabel`, aligned Start a run form with `.form-grid` and `.form-actions` | `docs/evidence/design01/after/execution-history-1366x768-dark.png` | PASS WITH DOCUMENTED LIMITATIONS |
| 12 | Results list | Succeeded runs with openable results | Card rows with status badge, real short run ref (`Run xxxxxx`), and timestamp with seconds | `docs/evidence/design01/after/results-list-1366x768-dark.png` | PASS |
| 13 | Result detail | Rendered run report and output | Headings, lists, mono code blocks, technical disclosure; Cycle 7 added 48 px tab fade clearance so active tab stays clear | `docs/evidence/design01/after/result-detail-1366x768-dark.png` | PASS |
| 14 | Reports list | Investigation reports list | Card list replacing raw investigation ID input | `docs/evidence/design01/after/reports-list-1366x768-dark.png` | PASS |
| 15 | Report view | Opened investigation report body | Clean card layout with headings and Technical details disclosure | `docs/evidence/design01/after/report-view-1366x768-dark.png` | PASS |
| 16 | Investigations list | List and create autonomous investigations | Cycle 7 restyled header, `.form-grid`, `.form-actions`, cards, status badges, and humanized domain names | `docs/evidence/design01/after/investigations-list-1366x768-dark.png` | PASS |
| 17 | Investigation detail | Autonomous investigation state and actions | Cycle 7 replaced raw UUID and `software_debugging` token with short ref, Technical details disclosure, and secondary button hierarchy | `docs/evidence/design01/after/investigation-detail-1366x768-dark.png` | PASS |
| 18 | Knowledge | Search and filter knowledge records | Cycle 5/7 card form, humanized option labels, actionable empty state | `docs/evidence/design01/after/knowledge-1366x768-dark.png` | PASS |
| 19 | Search results | Global search across workspace | Cycle 5 card layout and empty states; Cycle 7 clarified heading as Public projects to match `/api/discover/projects` | `docs/evidence/design01/after/search-results-1366x768-dark.png` | PASS WITH DOCUMENTED LIMITATIONS |
| 20 | Settings account | Display name and email management | Single-section routing, `.form-grid`, full-width Save/Cancel row, modal password confirmation | `docs/evidence/design01/after/settings-account-1366x768-dark.png` | PASS |
| 21 | Settings security | Password, sessions and two-factor | Single 2FA panel from real state, Active sessions 24 px gap and border divider | `docs/evidence/design01/after/settings-security-1366x768-dark.png` | PASS |
| 22 | Settings plan and usage | Edition, deduplicated limits and billing state | Deduplicated `"Limits: 5 API keys, 5 seats, 50 operations per month"`, `"$0 per month"`, plain billing copy | `docs/evidence/design01/after/settings-plan-1366x768-dark.png` | PASS |
| 23 | Command palette | `Ctrl/Cmd+K` search and actions | Dedicated scroll area with bottom padding, gradient fade, arrow-key scroll-into-view | `docs/evidence/design01/after/command-palette-1366x768-dark.png` | PASS |
| 24 | Shortcuts sheet | Working keyboard shortcuts reference | Clean modal sheet listing only 5 verified working shortcuts | `docs/evidence/design01/after/shortcuts-sheet-1366x768-dark.png` | PASS |
| 25 | Tab strip with overflow | Multi-tab document strip | Scrollable strip, right-edge fade, `More (N)` menu, active tab scrolled clear of fade | `docs/evidence/design01/after/tab-overflow-1366x768-dark.png` | PASS WITH DOCUMENTED LIMITATIONS |
| 26 | Notifications | Notifications inbox and mark-read | Header with Mark all read, card empty state naming next action | `docs/evidence/design01/after/notifications-1366x768-dark.png` | PASS |

Summary counts: **21 PASS**, **5 PASS WITH DOCUMENTED LIMITATIONS**, **0 FAIL**.

## Findings Fixed in Cycle 7

1. **Investigations list and detail (fixed)**: Replaced legacy `<h2>Autonomous investigation control centre</h2>`, cramped `.row.wrap` form, raw `software_debugging` token, raw UUID `ID: 0f316808...`, unstyled `.item` rows, and all-primary buttons with `.page-header`, `.form-grid`, `.form-actions`, `.card`, `statusBadge`, `humanizeText`, short ref, `Technical details` disclosure, and proper button hierarchy.
2. **Projects list (fixed)**: Fixed full-width stretched `Create project` button by moving it into `.row.form-actions`, replaced cramped 6-field row with `.form-grid`, moved `Refresh` into `.page-header`, and added vertical spacing between tags and `Open project` buttons.
3. **Execution history (fixed)**: Changed Operation `<select>` option text to plain names via `operationLabel(name)` and aligned `Start a run` using `.form-grid` and `.form-actions` while preserving required test hooks (`<th>id</th>`, `<h2>Executions</h2>`, `request` textarea).
4. **Document tab fade overlap on active tab (fixed)**: Added `padding-right: 48px` (`scroll-padding-right: 52px`) on `.doc-tab-scroll` and `48px` clearance in `scrollActiveDocTabIntoView` so the active tab is never covered by `.doc-tab-fade`.
5. **Global search scope honesty (fixed)**: Updated the project search heading and empty state to `"Public projects"` so it matches `/api/discover/projects` without exposing private projects or weakening backend permissions.
6. **Public website 390 px mobile header (fixed)**: Separated brand and bordered Dark/Download actions (`>= 8 px` gap) on row 1 and placed links in a single horizontally scrollable row with a top border on row 2 so `Feedback` never wraps alone and horizontal page overflow is 0 px across all 7 pages.

## Open Limitations (Documented)

1. **Project overview (`PASS WITH DOCUMENTED LIMITATIONS`)**: Displays both the top document tab strip and the legacy `#project-tab-strip` chip retained for existing `tests/test_round166_tab_view_isolation.py` contracts (`ChaosmindTabs`, `renderProjectTabs`).
2. **Operation succeeded (`PASS WITH DOCUMENTED LIMITATIONS`)**: Rounded integer elapsed display can show `Elapsed 0s` when sub-second execution steps complete under one second.
3. **Execution history (`PASS WITH DOCUMENTED LIMITATIONS`)**: Keeps lowercase table headers (`id`, `operation`, `status`, `attempt`, `created`, `failure code`, `action`) and lowercase status options required by `tests/test_phase19_5_4_workspace_executions_ui.py` and `tests/test_phase19_5_10_workspace_operation_ui.py`; also `loadProjectSelects()` defaults to the first accessible project rather than always syncing to the topbar context project.
4. **Search results (`PASS WITH DOCUMENTED LIMITATIONS`)**: Global search queries the public discovery endpoint (`/api/discover/projects`), so private projects do not appear in Global search results.
5. **Tab strip with overflow (`PASS WITH DOCUMENTED LIMITATIONS`)**: Opening two runs of the same operation produces two tabs with the same operation name (`Code review workflow`); adding a short run ref to tab labels is a future refinement.
