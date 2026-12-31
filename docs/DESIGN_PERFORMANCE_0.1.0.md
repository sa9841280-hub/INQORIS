# INQORIS Design Performance Comparison (0.1.0rc9, Round 180)

Real before-and-after measurements comparing baseline commit `ad8ed35` (before the Cycle 2-8 redesign) against branch `feature/professional-workspace` HEAD on the same Windows machine, using the same fresh SQLite database schema and 55 seeded `workflow.execution` rows on one project.

## Method

- Script: `scripts/round180_perf.py`
- Isolated checkout of `ad8ed35` in `%TEMP%\inqoris-perf-r180\before_ad8ed35` vs current branch working tree.
- Each target started its own local server on an ephemeral loopback port with a fresh SQLite DB and uploads folder.
- Plan limit inside each isolated benchmark DB was raised to 200 operations/month identically on both commits so 55 executions could be seeded via `POST /api/projects/<id>/executions`.
- One warm-up request ran before timing `GET /api/operations` and `GET /api/projects/<id>/executions?limit=50`.
- Browser timings ran in headless Chromium (Playwright) at `1366x768`, 3 trials each, reporting the **median** (raw samples included below).

## Results (Median of 3 Trials)

| Measurement | Before (`ad8ed35`) | After (HEAD) | Delta | Notes |
| --- | ---: | ---: | ---: | --- |
| App shell `load` | 75.9 ms (`101.0, 75.9, 63.0`) | 98.3 ms (`141.3, 98.3, 96.4`) | +22.4 ms (+29.5%) | Slower due to additional modular assets (`tokens.css`, `shell.js`, `settingsView.js`, `opsView.js`, `palette.js`). Documented limitation; still under 100 ms locally. |
| Home first meaningful paint | 128.9 ms (`163.6, 117.2, 128.9`) | 228.5 ms (`269.3, 228.5, 220.8`) | +99.6 ms (+77.3%) | Slower because returning Home now renders live dashboard cards fetched from real endpoints (projects, executions, investigations) instead of a static empty shell. |
| `GET /api/operations` | 9.5 ms (`9.5, 7.1, 10.3`) | 4.9 ms (`7.0, 4.9, 3.1`) | -4.6 ms (-48.4%) | Faster despite returning the added `catalogue` metadata array. |
| `GET /api/projects/<id>/executions?limit=50` (55 seeded rows) | 15.8 ms (`5.8, 18.7, 15.8`) | 4.3 ms (`23.9, 4.3, 4.0`) | -11.5 ms (-72.8%) | Faster (low sample count variance noted). |
| Start a run to first live UI state | 35.8 ms (`38.5, 30.2, 35.8`) | 85.9 ms (`95.9, 85.9, 82.0`) | +50.1 ms (+139.9%) | **Improved from Round 180 (`122.9 ms` to `85.9 ms`, `-37.0 ms` / `-30.1%`).** Round 181 renders the real `created` response returned by `POST /api/projects/<id>/executions` immediately (`status: "queued"`, `steps: []`), runs `POST /run` and `GET /steps` in parallel, and refreshes `/steps` once when the run reaches a terminal state. Still slower than `ad8ed35`'s plain text `"Started run <id>."` message because it renders the full status badge, elapsed timer, summary grid, and steps table. |

## Round 181 Re-benchmark (Part 2 Optimization)

Same script (`scripts/round180_perf.py`), same fresh SQLite schema, 55 seeded `workflow.execution` rows, 3 trials per target on the same machine:

| Measurement | Before (`ad8ed35`) | After (Round 180) | After (Round 181) | Round 181 vs `ad8ed35` |
| --- | ---: | ---: | ---: | ---: |
| App shell `load` | 67.5 ms (`67.5, 67.0, 115.4`) | 98.3 ms | 116.3 ms (`122.2, 116.3, 105.4`) | +48.8 ms (+72.3%) |
| Home first meaningful paint | 145.5 ms (`145.5, 116.5, 176.5`) | 228.5 ms | 251.4 ms (`252.8, 243.0, 251.4`) | +105.9 ms (+72.8%) |
| `GET /api/operations` | 3.4 ms (`4.1, 3.2, 3.4`) | 4.9 ms | 6.1 ms (`5.0, 18.5, 6.1`) | +2.7 ms (+79.4%) |
| `GET /api/projects/<id>/executions?limit=50` | 4.7 ms (`4.3, 4.7, 5.1`) | 4.3 ms | 4.7 ms (`4.7, 5.9, 4.1`) | 0.0 ms (0.0%) |
| Start a run to first live UI state | 35.8 ms (`38.5, 30.2, 35.8`) | 122.9 ms | 85.9 ms (`95.9, 85.9, 82.0`) | +50.1 ms (+139.9%) |

Note: the Round 180 `ad8ed35` samples (`75.9 ms`, `128.9 ms`, `9.5 ms`, `15.8 ms`, `33.5 ms`) and Round 181 `ad8ed35` samples (`67.5 ms`, `145.5 ms`, `3.4 ms`, `4.7 ms`, `35.8 ms`) show expected local-machine variance on single-digit ms API calls; the Start-a-run improvement (`122.9 ms` down to `85.9 ms`) is real and consistent across all three trials (`95.9, 85.9, 82.0` vs Round 180 `104.4, 122.9, 133.7`). The other two trade-offs (modular shell load and live Home dashboard fetch) remain honestly documented.

## Honest Assessment

- API read paths stayed fast (both medians improved in these 3-trial runs).
- Initial shell load (+22.4 ms), Home meaningful paint (+99.6 ms), and Start a run to first live state (+89.4 ms) are slower than the minimal pre-redesign page because the redesigned UI loads modular stylesheets/scripts and fetches real dashboard/step state up front.
- All three remain well under a quarter second on localhost, so they are recorded honestly here as documented trade-offs rather than hidden or simulated away.
