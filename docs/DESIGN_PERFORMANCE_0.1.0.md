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
| Start a run to first live UI state | 33.5 ms (`33.5, 38.5, 30.4`) | 122.9 ms (`104.4, 122.9, 133.7`) | +89.4 ms (+266.9%) | Slower because the Cycle 4 operation workspace creates the run, attaches live polling, and fetches `GET /api/executions/<id>` plus `/steps` to render the status badge, elapsed timer, and steps table instead of a plain text `"Started run <id>."` message. |

## Honest Assessment

- API read paths stayed fast (both medians improved in these 3-trial runs).
- Initial shell load (+22.4 ms), Home meaningful paint (+99.6 ms), and Start a run to first live state (+89.4 ms) are slower than the minimal pre-redesign page because the redesigned UI loads modular stylesheets/scripts and fetches real dashboard/step state up front.
- All three remain well under a quarter second on localhost, so they are recorded honestly here as documented trade-offs rather than hidden or simulated away.
