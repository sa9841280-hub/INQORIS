# Push Readiness Audit — 2026-12-26

- **Repository:** `C:/Users/austi/OneDrive/Desktop/CHAOESMIND ALL/AR TOOLS GLOBAL/CHAOSMIND`
- **Branch:** `main`
- **Base commit audited:** `4051f67` (`origin/main..HEAD`: **79** local commits, **0** merges)
- **Working tree at audit:** **0** tracked modified, **428** untracked (preserved untouched)
- **Mode:** Strictly read-only audit. No code, tests, `.gitignore`, or history were modified.

## Summary table

| # | Area | Result | Headline |
| --- | --- | --- | --- |
| 1 | History range (`origin/main..HEAD`) | PASS | 79 linear commits, 0 merge commits. |
| 2 | Secrets in reachable history | PASS | 0 real secrets; 5 pattern hits are dummy test/script literals. |
| 3 | Working-tree sensitive files & `.gitignore` | RISK | 0 real secret files on disk (`.env.example` template only), but `.gitignore` omits `.env`, `*.pem`, `*.key`, `*.p12`, `credentials*.json`, `secrets*`, `*.log`, `*.sqlite*`, and `node_modules/`. |
| 4 | Large files & binaries (`origin/main..HEAD`) | PASS | 350 blobs / 95 unique paths; largest is `0.1327 MB`; 0 > 1 MB; 0 binary extensions. |
| 5 | Local & personal paths / email in tracked files | RISK | `C:/Users/austi/OneDrive/...` in `docs/OPERATIONS.md` (5 lines) and `docs/BASELINE_ASSESSMENT_2026-12-26.md` (1 line); `sa9841280@gmail.com` in `research/CHAOSMIND_V0_1_FINAL_PUBLICATION_REVIEW.md` (6 lines). |
| 6 | Generated junk committed | PASS | 0 tracked hits for `__pycache__`, `*.pyc`, caches, `node_modules`, venvs, `*.log`, `*.db`, `*.sqlite*`, `m_suite*`, or editor folders. |
| 7 | Licence & package metadata | RISK | `LICENSE` (Apache-2.0) and `pyproject.toml` (`0.1.0rc1`, `>=3.10`, `README.md`) agree, but `[project.urls]` is missing and `license` uses the `{ file = "LICENSE" }` table rather than SPDX string. |
| 8 | Repo hygiene & CI | PASS | 888 tracked files, 0 mixed tab/space files > 100 lines, 0 committed logs, `.github/workflows/tests.yml` runs on `ubuntu-latest` for Python 3.10 and 3.12 with `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`. |

## 1. History range (`origin/main..HEAD`)

Commands:
```text
git rev-list --count origin/main..HEAD   # 79
git log --oneline --merges origin/main..HEAD   # 0
git log --oneline origin/main..HEAD
```

All 79 commits (newest first):
```text
4051f67 docs: reconcile tracked docs with current state and set 0.1.0rc1
6032b9b test: add end-to-end user journey check and document its result
cd2d559 feat: add structured HTTP access logging and TLS reverse proxy guidance
0dcfa3b fix: bound rate limiter buckets and make access thread-safe
0f34f5b feat: replace 501 investigation route stubs with real behaviour
f06d7bd docs: add verified baseline assessment of 2026-12-26
987144c fix: align workflow_execution_keys ensure_table with migration 32
7a25d90 docs: document migration 32 and schema version 32
5f72581 feat: rebuild workflow_execution_keys with REAL NOT NULL time columns in migration 32
ebd8e9c docs: state that worker outcome counts come from the rows
bbf5c20 fix: read worker outcome counts from the execution rows so a poll cannot see a final row before its count
ae5d083 docs: describe the run form, the lineage panel and the UI check
15da000 feat: start a run and show execution lineage in the workspace
f6d6ef6 docs: document execution lineage and migration 31
9f7d45a feat: add the execution parent link, the children route and migration 31
03f76b9 docs: document the execution audit trail
9dbf47f feat: add an audit row on every successful execution route
83d2cfd docs: document execution route permissions
2b01da2 fix: enforce project membership on execution and workflow routes
d0c7a0e docs: document recovery states and migration checks
2ce6522 fix: remove the recovery race and cover migration and recovery
37c3249 docs: document worker start, stop, status and reboot setup
183a2eb feat: run the execution worker as a supervised service
5a241cc docs: document the execution workspace UI
c75781a feat: show operations, steps and details in the workspace UI
898d72f docs: document async execution
b32676e feat: add async execution through the HTTP API
5d9602e docs: document cross-operation workflows
f6a327e feat: add cross-operation workflow engine
63da72b docs: document the operations contract
76eba40 feat: add static code review operation
1e0e739 docs: document operation dispatch and schema 29
5ba7cd0 feat: dispatch executions to any registered operation
78c0831 docs: update execution API codes
156010b fix: correct execution API status codes and list fields
c8537df test: verify executions workspace in a real browser
4707cd7 docs: correct PROJECT_STATE state lines
3b81160 feat: add Executions section to the web workspace
e4fc0bc feat: add executions command group to the CLI
144be74 docs: update PROJECT_STATE.md for operation contract slice
8735cda feat: Phase 19.5.3 common operation contract and workflow.execution slice
f036f05 docs: update PROJECT_STATE.md for Phase 19.5.3 background execution worker
cc959b2 feat: Phase 19.5.3 background execution worker
8205374 docs: update PROJECT_STATE.md for Phase 19.5.3
8697ea7 feat: Phase 19.5.3 execution lifecycle e2e tests and lifecycle fixes
f3f43b3 docs: update PROJECT_STATE.md for Phase 19.5.2
9aea43b docs: update PROJECT_STATE.md for Phase 19.5.2
8bc54eb fix: atomic claim in run_execution raises ConflictError on lost claim
b4867c4 docs: update PROJECT_STATE.md for Phase 19.5.2
dca565c feat: wire execution lifecycle API routes and handlers
4d431f2 docs: update ahead count to 28 in PROJECT_STATE.md
c429921 docs: fix HEAD and ahead count in PROJECT_STATE.md
e9631e3 docs: update PROJECT_STATE.md for Phase 19.5.2
c6aa15a feat: add execution lifecycle API routes and handlers
e98e4d4 docs: update PROJECT_STATE.md for Phase 19.5.1 correction 2
5968bab fix: atomic single-limit retry_run + strengthened concurrency tests
8ee537b docs: update PROJECT_STATE.md for Phase 19.5.1 correction
ea1fa26 fix: atomic retry limit in retry_run
9dee8c1 docs: update PROJECT_STATE.md for Phase 19.5.1
68f8d1f chore: update schema version assertions from 27 to 28
633162d feat: execution lifecycle service layer
4bb52ac chore: migration 28 - workflow_executions table with full lifecycle columns
771a4da Merge project state into docs/PROJECT_STATE.md, delete root duplicate
bbbb66d Update PROJECT_STATE.md with real HEAD and ahead count
4123789 Update PROJECT_STATE.md with real HEAD and wired state
de7d259 Add run_execution_with_retry_limit() to workflow_execution.py
325a721 Wire Phase 19.4 Part B: recovery, reconciliation, retry API endpoints with proper DB handling and auth
11c6527 Update PROJECT_STATE.md HEAD to a7ff580, Part B accepted
a7ff580 Phase 19.4 Part B: recovery, reconciliation, retry limits
b254f0b Update PROJECT_STATE.md HEAD to 251d35e, Part A accepted
251d35e Add failure_code field to API error responses
2f6943e Update PROJECT_STATE.md HEAD to 7695b8c with written-at-commit marker
7695b8c Update PROJECT_STATE.md HEAD to 79ee084
79ee084 Phase 19.4 part A: failure codes, API error mapping, record fix
976607d Update PROJECT_STATE.md for Phase 19.4
4373726 Phase 19.4: workflow execution idempotency and records correction
73d449e Phase 19.4 project state records and backlog
c8ed157 Phase 19.1-19.3 provider infrastructure, key management, and security hardening
d15650c Phase 19: provider-independent model architecture (disabled live provider)
```

## 2. Secrets in reachable history (`origin/main..HEAD`)

Command: `git log -p --no-color origin/main..HEAD` scanned across added lines (`+...`) for AWS keys (`AKIA`/`ASIA`), private key blocks, `sk-` / `gsk_` / `gh[pousr]_` tokens, credentialed URLs (`://user:pass@`), literal `Authorization: Bearer ...`, and `api_key`/`apikey`/`secret`/`password`/`passwd`/`access_token` literals.

- `aws_key`: **0 hits**
- `privkey_hdr`: **0 hits**
- `sk_key`: **0 hits**
- `groq_key`: **0 hits**
- `gh_token`: **0 hits**
- `conn_creds`: **0 hits**
- `bearer_lit`: **1 hit**
  - `[cd2d559]` `tests/test_phase19_5_19_server_access_log.py:116` (`Authoriz...` / `Bearer s...`) — test fixture verifying tokens are never logged. Severity: **acceptable**.
- `kv_secret`: **4 hits**
  - `[6032b9b]` `scripts/e2e_journey.py:115` (`e2e-pass...`) — ephemeral test-server user password. Severity: **acceptable**.
  - `[15da000]` `scripts/ui_check.mjs:10` (`password...`) — CLI usage comment / placeholder. Severity: **acceptable**.
  - `[c8ed157]` `tests/test_phase19_1_groq.py:286` (`super-se...`) — dummy string in `test_secret_not_in_audit_or_error`. Severity: **acceptable**.
  - `[c8ed157]` `tests/test_phase19_audit.py:237` (`super-se...`) — dummy string in `test_secret_not_in_audit`. Severity: **acceptable**.

**Plain verdict:** No real secret was found in any of the 79 commits in `origin/main..HEAD`.

## 3. Working-tree sensitive files & `.gitignore`

- Tracked matches for `(.env*, *.pem, *.key, *.p12, credentials*.json, secrets*)`: **1** — `.env.example` (commented template, no secret values). Severity: **acceptable**.
- Untracked matches: **0**.
- `.gitignore` gaps found (**should fix**): `.gitignore` covers `__pycache__/`, `*.py[cod]`, `*.egg-info/`, `build/`, `dist/`, `.venv/`, `venv/`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`, `.DS_Store`, `Thumbs.db`, `.idea/`, `.vscode/`, `experiments/phase1/pilot-*/`, `demos/**/out/`, `scratchpad/`, `*.db`, `*.db-wal`, `*.db-shm` — it does **not** ignore:
  - `.env` / `.env.*` (keep `!.env.example`)
  - `*.pem`, `*.key`, `*.p12`
  - `credentials*.json`, `secrets*`
  - `*.log`
  - `*.sqlite`, `*.sqlite3`
  - `node_modules/`

## 4. Large files and binaries in `origin/main..HEAD`

Command: `git rev-list --objects origin/main..HEAD` piped through `git cat-file --batch-check`.

- Total blobs seen: **350** (**95** unique paths)
- Over 1 MB: **0**
- Binary extensions (`.db`, `.zip`, `.pdf`, `.png`, `.exe`, `.whl`, `.log`, `.sqlite*`, `.jpg`, `.jpeg`, `.bin`, `.tar`, `.gz`): **0**

Top 20 blobs by size:
```text
0.1327 MB  (139189 B)  de9a0d14  src/chaosmind/collab/api.py
0.0983 MB  (103074 B)  4ce4e3c2  src/chaosmind/collab/static/app.js
0.0911 MB  ( 95533 B)  216b15ec  tests/test_phase3_platform.py
0.0693 MB  ( 72633 B)  418a80de  src/chaosmind/collab/migrations.py
0.0513 MB  ( 53843 B)  876dd6d9  src/chaosmind/cli.py
0.0364 MB  ( 38117 B)  cfb0f925  tests/test_phase14_validation.py
0.0342 MB  ( 35864 B)  84cdb5ee  src/chaosmind/collab/model_provider.py
0.0328 MB  ( 34443 B)  02e687a2  tests/test_phase14_experiments.py
0.0287 MB  ( 30124 B)  bb7ed50c  tests/test_phase14_execution.py
0.0277 MB  ( 29092 B)  7b96b26b  scripts/ui_check.mjs
0.0275 MB  ( 28808 B)  30d0c1f9  tests/test_phase14_lifecycle.py
0.0257 MB  ( 26903 B)  48434e24  src/chaosmind/collab/execution_lifecycle.py
0.0254 MB  ( 26682 B)  c01aa47c  docs/BASELINE_ASSESSMENT_2026-12-26.md
0.0242 MB  ( 25361 B)  0f273c57  src/chaosmind/collab/investigations.py
0.0235 MB  ( 24617 B)  383d1f66  src/chaosmind/collab/provider_infra.py
0.0187 MB  ( 19646 B)  d25b026c  src/chaosmind/collab/execution_worker.py
0.0185 MB  ( 19353 B)  43829c14  tests/test_phase4_platform.py
0.0183 MB  ( 19209 B)  69a70890  tests/test_phase19_5_3_execution_e2e.py
0.0182 MB  ( 19042 B)  25aa5495  tests/test_phase19_5_8_cross_operation_workflow.py
0.0180 MB  ( 18926 B)  56bac07d  docs/PUBLIC_API_REFERENCE.md
```

## 5. Local and personal paths in tracked files

Findings (severity **should fix** for personal paths/email; **acceptable** for `<user>` placeholders and synthetic fixture paths):

- `docs/OPERATIONS.md` lines 67, 112, 131, 327, 328 (added in `[5d9602e]` and `[63da72b]`): exposes `C:/Users/austi/OneDrive/Desktop/CHAOESMIND ALL/AR TOOLS GLOBAL/CHAOSMIND/...` and `C:/Users/austi/AppData/Local/Temp/...`. **should fix**.
- `docs/BASELINE_ASSESSMENT_2026-12-26.md` line 3 (added in `[f06d7bd]`): exposes `C:/Users/austi/OneDrive/Desktop/CHAOESMIND ALL/AR TOOLS GLOBAL/CHAOSMIND`. **should fix**.
- `research/CHAOSMIND_V0_1_FINAL_PUBLICATION_REVIEW.md` lines 9, 29–32: contains personal email `sa9841280@gmail.com` and notes referencing `C:/Users/austi/...`. **should fix**.
- `README.md:229`, `docs/PROJECT_STATE.md:11`: mention `C:\Program Files\Git\usr\bin` (standard Windows Git install path). **acceptable**.
- `security/baseline/v1/README.md:22`, `security/baseline/v1/manifest.example.json:165`, `tests/trust_fixtures.py:124,242`: mention `C:\WSL\chaosmind-exec` and `/home/chaosmind-exec`. **acceptable** (example/fixture paths).
- `experiments/phase2/phase2_4/refmap_*.json` and `research/PHASE_2_*.md`: already redacted to `C:/Users/<user>/...` or `C:\Users\<you>\...`. **acceptable**.

## 6. Generated junk committed

Command: regex scan over all 888 tracked files from `git ls-files`.
- Hits: **0**. (No `__pycache__`, `*.pyc`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `node_modules`, `.venv`, `venv`, `*.log`, `*.db`, `*.sqlite*`, `m_suite*`, `.vscode/`, or `.idea/` tracked.)

## 7. Licence and package metadata

- `LICENSE` is tracked and contains the **Apache License, Version 2.0** (January 2004).
- `pyproject.toml` declares `name = "inqoris"`, `version = "0.1.0rc1"`, `description`, `readme = "README.md"`, `requires-python = ">=3.10"`, `license = { file = "LICENSE" }`, `authors = [{ name = "Austin Sakthivel" }]`, `dependencies = []`, optional `crypto = ["cryptography>=42.0"]`.
- Gaps (**should fix**):
  - No `[project.urls]` section (Homepage / Repository / Issues).
  - `license = { file = "LICENSE" }` works on older setuptools, though newer packaging guidance prefers SPDX `license = "Apache-2.0"` + `license-files = ["LICENSE"]`.

## 8. Repo hygiene & CI

- `git ls-files` count: **888** tracked files.
- Mixed tabs/spaces in code/config files over 100 lines: **0**.
- Committed test logs: **0**.
- Duplicate module basenames in `src/chaosmind/`: **9** (`adapter.py`, `base.py`, `diagnosis.py`, `evidence.py`, `experiments.py`, `registry.py`, `report.py`, `runner.py`, `uncertainty.py`) — normal across subpackages, except `src/chaosmind/benchmarks/` contains **both** `bugs_in_py.py`/`bugs_in_py_adapter.py` and `bugsinpy.py`/`bugsinpy_adapter.py` (**should fix** — confusing duplicate naming).
- `.github/workflows/tests.yml` exists and runs on `ubuntu-latest` for Python `3.10` and `3.12` with `PYTHONPATH=src` and `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0`. Suitable for a public repo (`openssl` is preinstalled on `ubuntu-latest`).

## What is safe to publish as it stands

- Git history `origin/main..HEAD` (79 commits) has **zero real secrets**, **zero large files (>1 MB)**, **zero binaries**, and **zero committed junk**. Pushing the code commits alone does not leak credentials or local databases.

## What must be fixed before `2027-01-02` public release

**Git/repo blockers:** **None** (no real secret, binary, or license conflict found in the 79 local commits).

**Should fix before public release (`2027-01-02`):**
1. Redact/replace `C:/Users/austi/OneDrive/...` in `docs/OPERATIONS.md` (5 lines) and `docs/BASELINE_ASSESSMENT_2026-12-26.md` (1 line), and review `sa9841280@gmail.com` in `research/CHAOSMIND_V0_1_FINAL_PUBLICATION_REVIEW.md`.
2. Add missing ignore rules to `.gitignore` (`.env`, `.env.*`, `!.env.example`, `*.pem`, `*.key`, `*.p12`, `credentials*.json`, `secrets*`, `*.log`, `*.sqlite`, `*.sqlite3`, `node_modules/`).
3. Add `[project.urls]` to `pyproject.toml` (and consider SPDX license syntax if upgrading build tooling).
4. Clarify or consolidate `src/chaosmind/benchmarks/bugs_in_py*.py` vs `bugsinpy*.py`.
5. Track or stop linking the untracked `research/FINAL_REMEDIATION_COMPLETION_DECISION.md` referenced by `README.md`.
6. Product-level release blockers tracked separately in `docs/BASELINE_ASSESSMENT_2026-12-26.md` (reverse-proxy TLS deployment, disabled external sandbox, unverified live LLM provider, SQLite-only DB, auth hardening, no billing).
