# Round 166 multitasking evidence

This round proves per-tab operation views and four simultaneous worker operations.

## Method

- All UI actions used real input in the running pywebview window: `SendInput` mouse clicks, mouse wheel, keyboard text, Tab, and Enter.
- `evaluate_js` was used only to read element rectangles, state, and IDs, and to compute scroll fit. It was not used to click, type, or change app state.
- The test window was moved fully on screen at `(40, 20)` before input. The window outer size was 1200x800. The WebView client area was `1184x761` (innerWidth x innerHeight).
- Every capture used `scripts/capture_printwindow.ps1` on the whole `INQORIS` window handle (title bar included).
- The test data folder was `scratchpad/round166_data`, copied from the seed user `dbguser3`. Project creation and worker run row creation used the local API to set up the test. Tab opening, tab switching, run start, settings, and scrolling used real input.
- When a target was out of view, the harness wheeled with real mouse input until the union of the target elements fit under the sticky top bar. Fit numbers below are `top/bottom/left/right` against `innerWidth=1184` and `innerHeight=761`.

## Per-tab operation view

### Projects and executions

| Item | Value |
| --- | --- |
| Project A | `284b65e51fc10042a10a39829f9883a7` (`Round166 Tab A`) |
| Project B | `e31ff7c6aff41ff4ec0532e9deb2f2bb` (`Round166 Tab B`) |
| Run started in tab A | `44ff1e1e-c1ca-436d-a51f-b5792851fd14` (`workflow.execution`, `succeeded`) |
| Run started in tab B | `1ccf39d8-28c4-4f79-9787-7089abccb5bc` (`workflow.execution`, `succeeded`) |

### Capture A: tab A selected

- Capture: `action-tab-a-selected.png`.
- Shows the whole `INQORIS` window with title bar.
- Shows tab `Round166 Tab A` active and `Round166 Tab B` inactive.
- Shows `Project id` and `Start a run` project fields set to `284b65e51fc10042a10a39829f9883a7`.
- Shows the `Started run 44ff1e1e-c1ca-436d-a51f-b5792851fd14.` message.
- Shows exactly one row in `#executions-body`: `44ff1e1e-c1ca-436d-a51f-b5792851fd14` with status `succeeded`.
- IDs present in `#executions-body` at capture: `["44ff1e1e-c1ca-436d-a51f-b5792851fd14"]`. Project B execution `1ccf39d8-28c4-4f79-9787-7089abccb5bc` is absent.
- Fit: `top=244`, `bottom=752`, `left=16`, `right=1153`, height 508, `innerHeight=761`, wheel steps 0, fit true.

### Capture B: tab B selected

- Capture: `action-tab-b-selected.png`.
- Shows the whole `INQORIS` window with title bar.
- Shows tab `Round166 Tab B` active and `Round166 Tab A` inactive.
- Shows `Project id` and `Start a run` project fields set to `e31ff7c6aff41ff4ec0532e9deb2f2bb`.
- Shows the `Started run 1ccf39d8-28c4-4f79-9787-7089abccb5bc.` message.
- Shows exactly one row in `#executions-body`: `1ccf39d8-28c4-4f79-9787-7089abccb5bc` with status `succeeded`.
- IDs present in `#executions-body` at capture: `["1ccf39d8-28c4-4f79-9787-7089abccb5bc"]`. Project A execution `44ff1e1e-c1ca-436d-a51f-b5792851fd14` is absent.
- Before starting run B, after switching from A to B, the detail panel was hidden and empty (`hidden=true`, text length 0), so tab A's detail was not shown in tab B.
- Fit: `top=244`, `bottom=752`, `left=16`, `right=1153`, height 508, `innerHeight=761`, wheel steps 0, fit true.

### Capture C: back on tab A

- Capture: `action-tab-a-again.png`.
- Shows the whole `INQORIS` window with title bar.
- Shows tab `Round166 Tab A` active again with `Round166 Tab B` inactive.
- Shows the row `44ff1e1e-c1ca-436d-a51f-b5792851fd14` still present with status `succeeded`.
- Shows the `Started run 44ff1e1e-c1ca-436d-a51f-b5792851fd14.` message. Project B's message and row are gone.
- IDs present in `#executions-body` at capture: `["44ff1e1e-c1ca-436d-a51f-b5792851fd14"]`. Project B execution `1ccf39d8-28c4-4f79-9787-7089abccb5bc` is absent.
- Fit: `top=132`, `bottom=640`, `left=16`, `right=1153`, height 508, `innerHeight=761`, wheel steps 0, fit true.

### Per-tab detail captures

| Capture | Detail shown | Tab active | Fit (`top/bottom`, `innerHeight=761`, wheel steps) |
| --- | --- | --- | --- |
| `action-tab-a-detail.png` | `Execution 44ff1e1e-c1ca-436d-a51f-b5792851fd14`, status `succeeded` | Tab A | `273/745`, wheel 3, fit true |
| `action-tab-b-detail.png` | `Execution 1ccf39d8-28c4-4f79-9787-7089abccb5bc`, status `succeeded` | Tab B | `273/745`, wheel 3, fit true |
| `action-tab-a-detail-restored.png` | `Execution 44ff1e1e-c1ca-436d-a51f-b5792851fd14` after the A -> B -> A switch, with the tab strip and its active tab visible | Tab A | `155/705.5`, wheel 1, fit true |

These captures show each tab has its own detail. The detail panel was cleared when switching to B and restored to A's own detail when switching back to A. In the recheck run, a real click opened A's detail, a real click switched to B and cleared that detail, a real click opened B's detail, and a real click switched back to A and restored A's detail.

The restored detail panel alone is pixel-identical by nature when it returns to the same scroll position. The original `action-tab-a-detail-restored.png` was a byte copy of `action-tab-a-detail.png`, so it proved nothing extra. The replacement capture shows the A -> B -> A restore in a fresh whole-window frame: it shows the tab strip with `Round166 Tab A` active and `Round166 Tab B` inactive, the A row, and the restored detail heading `Execution 44ff1e1e-c1ca-436d-a51f-b5792851fd14`. The two files now differ:

- `action-tab-a-detail.png` SHA-256: `0cf80adcbb57c5d32ff5561d4c9bf3a0ebbccbda10ec9ba6c48d40d702c32edf`
- `action-tab-a-detail-restored.png` SHA-256: `2597196d85657a7cf403b417129fccbd63ef095ea48251f5953636d40a7a7ff7`

The fit for the replacement capture is `top=155`, `bottom=705.5`, `left=16`, `right=1153`, height 550.5, `innerHeight=761`, wheel steps 1, fit true. The fit covers the tab strip and the detail heading with the full execution id.

### Restart: tabs come back

- The first window was closed. The backend stopped. A second window was opened with the same persistent WebView store and the same saved local port (`53802`). The same origin is needed because `localStorage` is scoped by origin.
- Login used real input again. On login, the app loaded `chaosmind_project_tabs` and opened the active tab's operations view.
- Capture: `action-tabs-after-restart.png`.
- Shows the whole `INQORIS` window with title bar.
- Shows both restored tabs: `284b65e51fc10042a10a39829f9883a7` (`Round166 Tab A`) and `e31ff7c6aff41ff4ec0532e9deb2f2bb` (`Round166 Tab B`). Tab A is active.
- Shows the project field set to `284b65e51fc10042a10a39829f9883a7`.
- Shows one row in `#executions-body`: `44ff1e1e-c1ca-436d-a51f-b5792851fd14` with status `succeeded`.
- IDs present in `#executions-body` at capture: `["44ff1e1e-c1ca-436d-a51f-b5792851fd14"]`. Project B execution `1ccf39d8-28c4-4f79-9787-7089abccb5bc` is absent.
- Stored value at capture: `{"tabs":[{"id":"284b65e51fc10042a10a39829f9883a7","name":"Round166 Tab A"},{"id":"e31ff7c6aff41ff4ec0532e9deb2f2bb","name":"Round166 Tab B"}],"active":"284b65e51fc10042a10a39829f9883a7"}`.
- Fit: `top=255`, `bottom=728`, `left=16`, `right=1153`, height 473, `innerHeight=761`, wheel steps 4, fit true.

## Four simultaneous operations

### Set worker concurrency to 4

- Capture: `action-concurrency-setting.png`.
- Shows the whole `INQORIS` window with title bar.
- Shows `Operations at once` = `4`, a filled password field, and `Saved: 4` under `Worker concurrency`.
- Shows the INQORIS design system in dark theme: the sticky INQORIS top bar, dark page background, rounded bordered panels in a two-column grid, sans-serif headings, styled inputs, and blue action buttons. The page loads `/static/styles.css` and `/static/settings.css`.
- Computed values at capture: `data-theme=dark`, body background `rgb(13, 17, 23)`, body and heading font `system-ui, -apple-system, "Segoe UI", ...`, panel background `rgb(22, 27, 34)`, panel border `rgb(48, 54, 61)`, button background `rgb(88, 166, 255)`.
- The value was saved with a real mouse click on `Save concurrency`.
- The database read after save returned `worker_concurrency=4`.
- Fit for `#concurrency`: `top=469`, `bottom=745`, `left=50.5`, `right=576.5`, height 276, `innerHeight=761`, wheel steps 1, fit true.
- Capture SHA-256: `7b5971e659ef6c37065bb9d65fff7f433fee0944f8d9ea02d1a194da8f11098f`.

### Worker run

- The worker command was `python -m chaosmind.collab.execution_worker --once --db ...` with no `--threads`, so it read `worker_concurrency` from the database. It read `4`.
- Four queued `code.review.static` runs used four different source roots. Each root had 100 Python files and 40 functions per file. Each root had distinct function names and distinct file SHA-256 values.
- All four runs were created in project `a6cedbdc340c0547ba5cc91c327c3eae` (`Round166 Concurrency`).
- Worker exit code: `0`. Worker summary: `{"claimed": 4, "failed": 0, "recovered": 0, "skipped": 3, "succeeded": 4, "timed_out": 0}`.
- Wall time for the worker process: `15.269` seconds.
- Peak worker process working set: `164.96` MB. Peak pagefile use: `154.43` MB. Memory samples: `292`.
- Common overlap across all four runs from stored timestamps: `14.0` seconds (`max started_at` = `2026-12-30T15:30:37Z`, `min finished_at` = `2026-12-30T15:30:51Z`).

| Execution id | Started at (UTC) | Finished at (UTC) | Worker elapsed | Status | Files analyzed | Result root matches request |
| --- | --- | --- | --- | --- | --- | --- |
| `4f43dc1e-37dd-455e-9089-67f75823f753` | `2026-12-30T15:30:37Z` | `2026-12-30T15:30:51Z` | 13.933 s | `succeeded` | 100 | yes (`round166_analysis\run1`) |
| `0f11a50d-0cbc-4bb9-9a7a-6adc8fc88f9a` | `2026-12-30T15:30:37Z` | `2026-12-30T15:30:52Z` | 14.093 s | `succeeded` | 100 | yes (`round166_analysis\run2`) |
| `1b07fbf9-077d-4258-ba50-5ff1e972a439` | `2026-12-30T15:30:37Z` | `2026-12-30T15:30:52Z` | 14.071 s | `succeeded` | 100 | yes (`round166_analysis\run3`) |
| `0974eb38-6188-4028-ab84-8811e0d95766` | `2026-12-30T15:30:37Z` | `2026-12-30T15:30:52Z` | 14.086 s | `succeeded` | 100 | yes (`round166_analysis\run4`) |

- All four runs were claimed before any finished, and all four finished within about one second of each other. This shows overlap, not one run after another.
- No result was mixed: each execution's `result_json.provenance.root` matched its own request root, all four result roots were different, and each result's `m0.py` SHA-256 matched the expected digest for its own root.

### Capture: four execution rows

- Capture: `action-concurrency-four-rows.png`.
- Shows the whole `INQORIS` window with title bar.
- Shows project tab `Round166 Concurrency` active, plus the two restored tabs.
- Shows the project field set to `a6cedbdc340c0547ba5cc91c327c3eae`.
- Shows exactly four rows in `#executions-body`, all with operation `code.review.static` and status `succeeded`:
  - `0f11a50d-0cbc-4bb9-9a7a-6adc8fc88f9a`
  - `1b07fbf9-077d-4258-ba50-5ff1e972a439`
  - `0974eb38-6188-4028-ab84-8811e0d95766`
  - `4f43dc1e-37dd-455e-9089-67f75823f753`
- IDs present in `#executions-body` at capture: `["0f11a50d-0cbc-4bb9-9a7a-6adc8fc88f9a", "1b07fbf9-077d-4258-ba50-5ff1e972a439", "0974eb38-6188-4028-ab84-8811e0d95766", "4f43dc1e-37dd-455e-9089-67f75823f753"]`.
- Fit: `top=141`, `bottom=728`, `left=16`, `right=1153`, height 587, `innerHeight=761`, wheel steps 2, fit true.

## Targeted tests

Command run:

```
CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_round166_tab_view_isolation tests.test_round154_concurrency tests.test_phase119_desktop_launcher -v
node tests/test_round154_tabs.js
node --check src/chaosmind/collab/static/app.js
node --check src/chaosmind/collab/static/tabs.js
```

Result: `Ran 18 tests in 22.597s`, `OK (skipped=2)`. The two skips are the POSIX mode check and the skipped real-window launcher test. `tabs ok` printed from the tab store test. No existing test was changed.

## Product changes checked by these captures

- `static/app.js`: adds the operations tab strip wiring, per-tab project filter, per-tab detail ID, per-tab run message, stale execution-list response guard, and per-tab run response guard.
- `static/index.html`: adds `#executions-tab-strip` inside the Executions view.
- `static/tabs.js`: adds `data-tab-id` and `data-tab-close` attributes.
- `static/styles.css`: adds active tab styling so the selected tab is visible.
- `desktop/launcher.py`: keeps a persistent WebView store and reuses a saved local port (`desktop.port`) so the tab store origin survives a window restart.

## Round 166 failures found and fixed during the real run

- First real run: the selected project tab had no active visual style, and the shared "Started run" message kept tab B's id when returning to tab A. Fixed with tab styles and per-tab run messages.
- Second real run: the settings nav click landed behind the sticky top bar. Fixed by scrolling with real wheel until the target sat below the top bar.
- Restart runs: a new random local port changed the origin, so `localStorage` was empty after restart. Fixed by saving and reusing `desktop.port` in the launcher. After the fix, both tabs and tab A's view came back in `action-tabs-after-restart.png`.
- Restart login: the persistent browser profile showed an identifier autofill popup that covered a mouse click on the password field. Fixed in the harness by moving focus with real Tab and submitting with real Enter.
- Round 167 review: `action-tab-a-detail-restored.png` was byte-identical to `action-tab-a-detail.png`. Fixed by a new real A -> B -> A run and a fresh capture with the tab strip and restored detail heading visible. The new hashes differ as shown above.
- Round 167 review: the settings page linked only `/static/settings.css` and showed browser default styling. Fixed by linking `/static/styles.css` and `/static/theme.js`, adding a settings grid layout, and re-capturing `action-concurrency-setting.png` in the dark design system. Added `tests/test_round167_settings_design.py` to fail if `settings.html` does not link the app stylesheet.
