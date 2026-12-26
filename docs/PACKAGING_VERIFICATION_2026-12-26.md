# Packaging Verification — INQORIS `0.1.0rc1` (`2026-12-26`)

- **Repository:** `<repo-root>`
- **Base commit:** `6dc871d` (`origin/main..HEAD`: 81 local commits, not pushed)
- **Changes made:** `pyproject.toml` updated with PEP 639 license metadata (`license = "Apache-2.0"`, `license-files = ["LICENSE"]`) and `[tool.setuptools.package-data]` (`"chaosmind.collab" = ["static/*"]`). No `src/` or `tests/` changes.

## Step-by-step verification

| Step | Check | Exit | Result |
| --- | --- | --- | --- |
| 1 | Build venv (`%TEMP%\inqoris_build_r26`) + `pip install --upgrade pip setuptools wheel build` | `0` | **PASS** — installed `pip 26.3.1`, `setuptools 84.2.1`, `wheel 0.48.0`, `build 1.6.1`. |
| 2 | `python -m build --outdir %TEMP%\inqoris_dist_r26` (build isolation ON) | `0` | **PASS** — built both wheel and sdist with zero warnings. |
| 3 | Wheel content inspection (after adding `[tool.setuptools.package-data]`) | `0` | **PASS** — 207 files; top-level `['chaosmind', 'inqoris', 'inqoris-0.1.0rc1.dist-info']`; all 3 static UI files included; 0 forbidden files. |
| 4 | Install wheel into fresh venv (`%TEMP%\inqoris_install_r26`, `--no-deps`) + smoke checks from `%TEMP%` | `0` | **PASS** — import (`0.1.0rc1 0.1.0rc1` from `site-packages`), `inqoris --help`, `pip show inqoris`, and live server smoke (`/api/v1/health` 200 `schema_version: 32`, `/` 200 `17031` bytes). |
| 5 | PEP 639 `license = "Apache-2.0"` + `license-files = ["LICENSE"]` | `0` | **PASS** — zero warnings in `python -m build`; wheel bundles `inqoris-0.1.0rc1.dist-info/licenses/LICENSE`; `pip show inqoris` reports `License-Expression: Apache-2.0`. |
| 6 | Documentation & cleanup of temp venvs / dist / `src/inqoris.egg-info` | `0` | **PASS** — all temp directories and `src/inqoris.egg-info` removed; `dist/` and `build/` absent. |
| 7 | Benchmark alias decision recorded (no code change) | — | **RECORDED** — keep `bugs_in_py.py`, `bugsinpy.py`, and `bugsinpy_adapter.py`. |

## Initial packaging bug caught and fixed in Step 2/3

The **first** `python -m build` run succeeded (`204` files, `bytes=594523`, `sha256=3dc47c8880dc0e1c4b3d3923c02dfe64f66fedc173d5f86c5daadc883df494ba`), **but** wheel inspection reported `STATIC_FILES: []` because `pyproject.toml` had no `[tool.setuptools.package-data]`. Adding:

```toml
[tool.setuptools.package-data]
"chaosmind.collab" = ["static/*"]
```

fixed the wheel so it ships `chaosmind/collab/static/app.js`, `chaosmind/collab/static/index.html`, and `chaosmind/collab/static/styles.css`.

## Final built artifacts (after `[tool.setuptools.package-data]` fix)

- **Wheel:** `inqoris-0.1.0rc1-py3-none-any.whl`
  - Size: `618400` bytes
  - SHA-256: `bce14cf0e0bdf9604bcf3eb54bc93ecff58502298b758fa886a39d9e72c0090b`
  - Total files: `207`
  - Top-level entries: `['chaosmind', 'inqoris', 'inqoris-0.1.0rc1.dist-info']`
  - Static UI files: `['chaosmind/collab/static/app.js', 'chaosmind/collab/static/index.html', 'chaosmind/collab/static/styles.css']`
  - License file: `['inqoris-0.1.0rc1.dist-info/licenses/LICENSE']`
  - Forbidden entries (`tests/`, `_tmp`, `.git/`, `venv`): `[]`
- **Source distribution:** `inqoris-0.1.0rc1.tar.gz`
  - Size: `799682` bytes
  - SHA-256: `1550f320e395dc493b3677b775c6a977d232264a47909f6c9c0a514528836606`

## Smoke checks from fresh venv (`%TEMP%\inqoris_install_r26`, cwd `%TEMP%`)

- `python -c "import chaosmind, inqoris; print(chaosmind.__version__, inqoris.__version__)"`:
  - Output: `0.1.0rc1 0.1.0rc1` (both loaded from `...\inqoris_install_r26\Lib\site-packages\...`) — **EXIT `0`**
- `inqoris --help`:
  - Printed all 17 subcommands (`list-tasks`, `run-task`, `run`, `report`, `order-bias`, `domains`, `inspect-domain`, `models`, `cross-domain`, `solve`, `workflow`, `debug`, `serve`, `experiment`, `agent`, `executions`, `worker`) — **EXIT `0`**
- `pip show inqoris`:
  - `Name: inqoris`, `Version: 0.1.0rc1`, `Home-page: https://github.com/sa9841280-hub/INQORIS`, `License-Expression: Apache-2.0`, `Requires:` (empty — zero runtime dependencies), `Location: ...\inqoris_install_r26\Lib\site-packages` — **EXIT `0`**
- Live server smoke from installed package (`chaosmind.collab.server.create_server` verified inside `site-packages`):
  - `HEALTH: 200 {'status': 'ok', 'schema_version': 32}`
  - `INDEX_HTML_BYTES: 17031 HAS_TITLE: True` — **EXIT `0`**

Note: An extra inline full-API `workflow.code.review` snippet run against the fresh venv hit a PowerShell double-quote string interpolation error (`NameError: name 'f' is not defined`) before the temp venv was deleted; the core `create_server` health + static UI smoke passed, and the full HTTP journey was already verified in Round 22 (`docs/E2E_JOURNEY_2026-12-26.md`).

## Fresh user install and run

```bash
python -m venv .venv
# activate .venv, then:
pip install inqoris-0.1.0rc1-py3-none-any.whl
inqoris --help
inqoris serve --host 127.0.0.1 --port 8000
```

For production deployments, put `inqoris serve --host 127.0.0.1` behind a TLS-terminating reverse proxy as documented in `docs/OPERATIONS.md`.

## Owner decision: benchmark alias modules (Step 7)

Keep `src/chaosmind/benchmarks/bugs_in_py.py`, `src/chaosmind/benchmarks/bugsinpy.py`, and `src/chaosmind/benchmarks/bugsinpy_adapter.py`: they are tiny re-export aliases that cost nothing and removing them could break an existing import. No code was changed.

## Round 27 update (`setuptools>=77`, editable install, full suite)

- **`[build-system].requires`** bumped from `["setuptools>=61"]` to `["setuptools>=77"]` in `pyproject.toml`.
- **Wheel build:** **VERIFIED** (`WHEEL_BUILD_EXIT:0`, isolated `setuptools==84.2.1`, zero warnings).
  - Artifact: `inqoris-0.1.0rc1-py3-none-any.whl` (`618400` bytes, SHA-256 `d0651282f36d24c1d4ef2a281a41934b87b6fa6183f1dc6e9ff4da923e8239d6`).
  - Contents: `207` files, `static/{app.js,index.html,styles.css}`, `inqoris-0.1.0rc1.dist-info/licenses/LICENSE`, `METADATA` reports `License-Expression: Apache-2.0` (`WHEEL_INSPECT_EXIT:0`).
- **Wheel install:** **VERIFIED** (Round 26 fresh venv, `PIP_INSTALL_EXIT:0`, `IMPORT_EXIT:0`, `CLI_HELP_EXIT:0`, `PIP_SHOW_EXIT:0`, `SERVER_SMOKE_EXIT:0`).
- **Editable install (`pip install -e .`):** **VERIFIED** in fresh venv `%TEMP%\inqoris_edit_r27`:
  - `EDITABLE_PIP_EXIT:0` (0 runtime dependencies; build isolation installed `setuptools>=77`).
  - `EDITABLE_IMPORT_EXIT:0` (`0.1.0rc1`, `inqoris: 0.1.0rc1` from `<repo-root>\src\chaosmind\__init__.py`, run from `%TEMP%`).
  - `inqoris --help` printed usage cleanly (note: PowerShell's `Select-Object -First 5` closed stdout early and yielded pipe-close exit `-1`).
  - `EDITABLE_STATIC_EXIT:0` (`['app.js', 'index.html', 'styles.css']` reachable from `chaosmind.collab.server`).
- **Full suite on final tree (`m_suite34.log`, `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`, `C:\Program Files\Git\usr\bin` on `PATH`):** `Ran 1973 tests in 456.468s`, `OK (skipped=56)` (exit `0`).
- **Cleanup:** all temp venvs, dist, `build/`, `src/inqoris.egg-info`, and `m_suite34.log` deleted.

## Still NOT VERIFIED

- **Docker image build & runtime** (`Dockerfile`).
- **Docker Compose stack & healthcheck** (`docker-compose.yml`).
- **PostgreSQL backend** (raises `NotImplementedError` in `src/chaosmind/collab/db_config.py`).
- **S3 storage backend** (requires optional `boto3` and external credentials/bucket).
- **Live external model provider (Groq)** (requires external API key and network).
