# Release Candidate Artifacts — INQORIS `0.1.0rc1` (Round 44)

- **Source commit built:** `1639982` (`main`, `104` commits ahead of `origin/main`, not pushed, not tagged)
- **Version:** `0.1.0rc1`
- **Schema version:** `32`
- **Python version:** `Python 3.12.10`
- **Build tool:** `build 1.6.1` (isolated PEP 517 build inside fresh venv `build_venv`)
- **Export method:** `git archive --format=zip --output=<temp>/inqoris_rc44/head.zip HEAD` (`3,022,422` bytes, `907` files extracted; none of the `428` untracked files entered the build)
- **Artifact location:** kept outside the repository under `<temp>/inqoris_rc44/dist/` (not committed to git)

## Built artifacts and checksums

| Artifact | Size (bytes) | SHA-256 | Notes |
| --- | ---: | --- | --- |
| `inqoris-0.1.0rc1-py3-none-any.whl` | `635588` | `922958d7cc713647a88c68503462ec08106e76535fdb085a762ffea6f4abb0e6` | `208` files inside wheel archive |
| `inqoris-0.1.0rc1.tar.gz` | `823185` | `9e195fb20886ea07e9ae94d29e525997a4ff35354d4a36a9b9dcf94a7208094f` | Source distribution (sdist) |

## Build commands

```text
git archive --format=zip --output="<temp>\inqoris_rc44\head.zip" HEAD
python -m venv "<temp>\inqoris_rc44\build_venv"
"<temp>\inqoris_rc44\build_venv\Scripts\python.exe" -m pip install --upgrade pip build -q
"<temp>\inqoris_rc44\build_venv\Scripts\python.exe" -m build --wheel --sdist --outdir "<temp>\inqoris_rc44\dist"
```

Final build line: `Successfully built inqoris-0.1.0rc1-py3-none-any.whl and inqoris-0.1.0rc1.tar.gz` (`BUILD_EXIT:0`).

## Packaged static UI entries

Confirmed inside both the wheel zip and the installed `site-packages/chaosmind/collab/static/`:

- `app.js` (`113826` B)
- `index.html` (`20844` B)
- `styles.css` (`5460` B)

## Installed-wheel smoke test results (`run_venv`)

Installed via `pip install --no-deps inqoris-0.1.0rc1-py3-none-any.whl` (`INSTALL_EXIT:0`) in a second fresh venv outside the repo, invoked from `<temp>` (no working-tree `src/` on `sys.path`):

| Check | Result | Output / detail |
| --- | --- | --- |
| `import chaosmind, inqoris.sdk` | **PASS** | `0.1.0rc1 0.1.0rc1` from `run_venv\Lib\site-packages\chaosmind\__init__.py` |
| `inqoris --version` | **PASS** | `0.1.0rc1` (`VERSION_EXIT:0`) |
| `inqoris --help` | **PASS** | Listed 19 subcommands: `version`, `list-tasks`, `run-task`, `run`, `report`, `order-bias`, `domains`, `inspect-domain`, `models`, `cross-domain`, `solve`, `workflow`, `debug`, `serve`, `experiment`, `agent`, `executions`, `worker`, `auth` |
| Static UI files in installed package | **PASS** | `app.js` (`113826` B), `index.html` (`20844` B), `styles.css` (`5460` B) |
| Server `/api/v1/health` (free port, fresh DB) | **PASS** | `200` `{"status": "ok", "schema_version": 32}` (`DB_SCHEMA_VERSION= 32`, `HEALTH_EXIT:0`) |
| Server `/health` (unprefixed) | Note | `404` `{"error": {"code": "not_found", "message": "not found"}}` (health route is served under `/api/v1/health`) |
| Server `/` | **PASS** | `200` HTML workspace page |
| `scripts/e2e_journey.py` (isolated copy, no `src/` sibling) | **PASS** | `E2E_EXIT:0` — register, login, create project, list 4 operations, create & run `workflow.code.review`, 2 steps succeeded (`review`, `report`), 1 high finding `cross_file_call_binding` at `app.py:4`, report written and verified |

## Published pre-release (Round 46)

- **Release URL:** `https://github.com/sa9841280-hub/INQORIS/releases/tag/v0.1.0rc1`
- **State:** `isPrerelease: true` (annotated tag `v0.1.0rc1` pointing to `3f8af34`)
- **Uploaded assets:**
  - `inqoris-0.1.0rc1-py3-none-any.whl` (`635588` B, `sha256:922958d7cc713647a88c68503462ec08106e76535fdb085a762ffea6f4abb0e6`)
  - `inqoris-0.1.0rc1.tar.gz` (`823185` B, `sha256:9e195fb20886ea07e9ae94d29e525997a4ff35354d4a36a9b9dcf94a7208094f`)
  - `SHA256SUMS.txt` (`190` B, `sha256:743743aa640e07b65e547f1e86d92c9321fed865480e9c42d0fc86e435ffcddd`)
- **CI (`3f8af34`):** `in_progress` — workflow `tests`, run `52058977172`, `main` `push`, started `2026-12-27T04:49:53Z` (`1m50s` elapsed when checked; not waited on)
- **Local docs note:** This Round 46 update commit stays local and is not pushed.

## Status

- Wheel and sdist remain outside the repo and out of git; published copies are attached to the GitHub pre-release above.
