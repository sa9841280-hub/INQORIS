# Push Readiness Audit — `0.1.0rc1` (Round 42)

- **Repository:** local checkout (`main`)
- **Range audited:** `origin/main..HEAD` (`f706bc5..7dd73e4`, **102** commits, `122 files changed, 23141 insertions(+), 230 deletions(-)`)
- **Working tree at audit start:** **0** tracked modified, **906** tracked files, **428** untracked (`research/`: `365`, `docs/`: `63`; not opened)
- **Supersedes / updates:** [PUSH_READINESS_AUDIT_2026-12-26.md](PUSH_READINESS_AUDIT_2026-12-26.md) (which covered the first 79 commits at `4051f67`)
- **Mode:** Strictly read-only audit. No code, tests, `.gitignore`, or history were modified. Only this doc file is added.

## Final gate table

| # | Area | Verdict | Summary |
| --- | --- | --- | --- |
| 1 | Secrets | **PASS** | 0 real keys, tokens, passwords, private keys, `.env`, credential, or database files committed in `origin/main..HEAD`. |
| 2 | Personal data | **RISK** | Personal email is **still present** in 3 tracked files (including `research/CHAOSMIND_V0_1_FINAL_PUBLICATION_REVIEW.md`, which **is tracked** despite `docs/RC_CHECKLIST_0.1.0rc1.md:41`); quoted local user paths remain in 2 tracked files (the earlier audit doc and the publication review log). |
| 3 | Size and junk | **PASS** | 0 files >= 500 KB added/changed in `origin/main..HEAD` (largest changed file is `138.9 KB`); 0 binaries >= 500 KB anywhere in tracked files; 0 committed caches, build outputs, `node_modules`, venvs, wheels, logs, or DBs. |
| 4 | Licence and metadata | **PASS** | Apache-2.0 SPDX licence, `license-files = ["LICENSE"]`, `[project.urls]`, and consistent version `0.1.0rc1` across `pyproject.toml`, `src/chaosmind/__init__.py`, `src/inqoris/sdk/__init__.py`, and `src/chaosmind/collab/server.py`. |
| 5 | Test claims | **PASS** | Both `docs/PROJECT_STATE.md` and `docs/RC_CHECKLIST_0.1.0rc1.md` match `2021` tests (`OK (skipped=56)`, exit `0`) at code commit `1909bf7`. |
| 6 | Tracked & untracked separation | **PASS** | 906 tracked files (907 after adding this doc), 0 modified tracked files, and 428 untracked files cleanly outside the index (`research/`: 365, `docs/`: 63). |

**Publication verdict:** Pushing `main` and tagging `v0.1.0rc1` is safe on secrets, size/junk, licence/metadata, test claims, and untracked separation, **but carry one open RISK: decide whether to redact the remaining tracked personal email and quoted local user paths (and correct the inaccurate "untracked today" note in `docs/RC_CHECKLIST_0.1.0rc1.md:41`) before pushing publicly.**

## 1. Secrets (`origin/main..HEAD`)

- **Sensitive filenames in range:** Checked `git diff --name-status origin/main..HEAD` and `git log --oneline origin/main..HEAD -- "*.env" ".env" "*.db" "*.sqlite" "*.sqlite3" "*.pem" "*.key" "*.p12"`. **0** `.env`, database, key, certificate, or credential files were committed. The only name match in the diff was `A tests/test_phase19_5_29_secret_storage.py`. Across all 906 tracked files, the only match is `.env.example` (commented template).
- **Content patterns searched** via `git log --oneline -F -S <pattern> origin/main..HEAD` (plus `git diff -U0 origin/main..HEAD -- src/`):
  - `PRIVATE KEY`: **0 hits**
  - `BEGIN RSA`: **0 hits**
  - `ghp_`: **0 hits**
  - `sk-`: **1 commit** (`b38e388` — pattern-name text inside `docs/PUSH_READINESS_AUDIT_2026-12-26.md`, not a key)
  - `gsk_`: **1 commit** (`b38e388` — same audit doc)
  - `AKIA`: **1 commit** (`b38e388` — same audit doc)
  - `ASIA`: **1 commit** (`b38e388` — same audit doc)
  - `api_key=`: **1 commit** (`c8ed157` — `src/chaosmind/collab/model_provider.py:841` passes variable `api_key=api_key`; `tests/test_phase19_1_groq.py` uses dummy `"k"`)
  - `password=`: **2 commits** (`97e685a` — `src/chaosmind/collab/mail.py:175` reads `os.environ.get(MAIL_SMTP_PASSWORD_ENV, "")`; `cd2d559` — `tests/test_phase19_5_19_server_access_log.py:114` uses dummy test query value)
  - `token=`: **21 commits** — **0** hits in `src/`. Checked representative commits (`c8ed157`, `cd2d559`, `97e685a`, `ab70647`, `1909bf7`): all hits are Python keyword arguments (`token=self.token`, `token=body["token"]`, `token=None`) or dummy test query strings (`tests/test_phase19_5_19_server_access_log.py:114`, `tests/test_phase19_5_29_secret_storage.py`).
- **Verdict:** **PASS** (0 real secrets).

## 2. Personal data (tracked files)

This audit deliberately avoids repeating the literal personal email address or full user home path so this document does not add another occurrence.

- **Personal email check:** The flagged owner Gmail address **does still appear** in tracked files (no other personal email domains such as yahoo/outlook/hotmail/icloud/protonmail were found):
  - `research/CHAOSMIND_V0_1_FINAL_PUBLICATION_REVIEW.md` lines `9`, `29`, `31` — **confirmed tracked** by `git ls-files`. (Correction needed: `docs/RC_CHECKLIST_0.1.0rc1.md:41` inaccurately says *"That file is untracked today"*.)
  - `docs/PUSH_READINESS_AUDIT_2026-12-26.md` lines `17`, `184`, `219` (prior audit report quoting the email).
  - `docs/RC_CHECKLIST_0.1.0rc1.md` lines `41`, `109` (RC checklist quoting the email).
- **Local user paths (`C:/Users/<owner>` / `C:\Users\<owner>`):**
  - `docs/OPERATIONS.md`: **0** remaining (fixed since the 2026-12-26 audit).
  - `docs/BASELINE_ASSESSMENT_2026-12-26.md`: **0** real user paths (line `104` only mentions generic `` `C:/Users/...` ``).
  - `docs/PUSH_READINESS_AUDIT_2026-12-26.md` lines `3`, `17`, `182`, `183`, `184`, `219` (quotes the local repo path and old redacted path notes).
  - `research/CHAOSMIND_V0_1_FINAL_PUBLICATION_REVIEW.md` lines `30`, `32`, `34` (redaction table quoting the old paths replaced).
- **Already-redacted placeholders (acceptable):**
  - `experiments/phase2/phase2_4/refmap_Lang-28.json:2-4`, `refmap_Lang-63.json:2-4`, `refmap_Time-5.json:2-4` (`C:/Users/<user>/...` / `C:\Users\<user>\...`).
  - `experiments/phase2/phase2_5/methodmap_Lang-28.json`, `methodmap_Lang-63.json`, `methodmap_Time-5.json` (`C:\Users\<user>\...`).
  - `research/PHASE_2_2_ISOLATION_ASSESSMENT.md:23,264` (`C:\Users\...`, `C:\Users\<you>\.wslconfig`).
  - `research/PHASE_2_3_ENVIRONMENT_SETUP.md:24,100,102,114,489` (`C:\Users\<you>\.wslconfig`, `C:\Users\<user>\.wslconfig`).
- **Owner / author name:** `Austin Sakthivel` appears intentionally in `LICENSE:189`, `pyproject.toml:13`, `architecture/ADR-013-INVESTIGATION_METADATA_STORAGE.md:5`, `architecture/ADR-014-AGENT-SCHEMA-BOOTSTRAP.md:5`, `docs/RISK_REGISTER.md:5-12`, and `research/CHAOSMIND_V0_1_RELEASE_CANDIDATE_REPORT.md:10`. (Other substring hits for `austi` are inside the word `exhaustion`.)
- **Verdict:** **RISK**.

## 3. Size and junk

- **Largest tracked files changed in `origin/main..HEAD` (122 files, checked via `Get-Item`):**
  1. `src/chaosmind/collab/api.py` — `138.9 KB` (`142,216 B`)
  2. `src/chaosmind/collab/static/app.js` — `111.2 KB` (`113,826 B`)
  3. `tests/test_phase3_platform.py` — `94.9 KB` (`97,207 B`)
  4. `src/chaosmind/collab/migrations.py` — `72.5 KB` (`74,265 B`)
  5. `src/chaosmind/cli.py` — `56.6 KB` (`57,989 B`)
  6. `src/chaosmind/collab/auth.py` — `54.6 KB` (`55,961 B`)
  7. `docs/PUBLICATION_PLAN_0.1.0rc1.md` — `43.9 KB` (`44,992 B`)
  8. `docs/OPERATIONS.md` — `38.1 KB` (`39,058 B`)
- **Files >= 500 KB across all 906 tracked files:** **0** in `origin/main..HEAD`, **0** binaries anywhere; **5** pre-range CSV/JSON experiment data files exist:
  - `experiments/phase1/confirmatory-2026-12-11/runs.csv` (`6,284,285 B`)
  - `experiments/phase1_1/followup-2026-12-12/runs.csv` (`3,634,661 B`)
  - `experiments/phase2/phase2_5/methodmap_Time-5.json` (`3,005,071 B`)
  - `experiments/phase2/phase2_5/methodmap_Lang-63.json` (`1,063,952 B`)
  - `experiments/phase2/phase2_5/methodmap_Lang-28.json` (`784,410 B`)
- **Committed junk check** (all 906 tracked files matched against `__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `node_modules`, `.venv`, `venv`, `dist`, `build`, `.idea`, `.vscode`, `*.pyc`, `*.pyo`, `*.whl`, `*.tar.gz`, `*.zip`, `*.exe`, `*.bin`, `*.png`, `*.jpg`, `*.jpeg`, `*.log`, `*.db`, `*.sqlite*`, `m_suite*`, `*.egg-info`): **0 hits**.
- **Verdict:** **PASS**.

## 4. Licence and metadata

Improved from **RISK** on 2026-12-26 to **PASS**:

- `LICENSE`: Apache License, Version 2.0 (`Copyright 2026 Austin Sakthivel`).
- `pyproject.toml`: `name = "inqoris"`, `version = "0.1.0rc1"`, `license = "Apache-2.0"`, `license-files = ["LICENSE"]`, `requires-python = ">=3.10"`, `readme = "README.md"`, `authors = [{ name = "Austin Sakthivel" }]`.
- `[project.urls]` present: `Homepage`, `Repository`, and `Issues` all point to `https://github.com/sa9841280-hub/INQORIS`.
- Version consistency:
  - `pyproject.toml:7` — `version = "0.1.0rc1"`
  - `src/chaosmind/__init__.py:18` — `__version__ = "0.1.0rc1"`
  - `src/inqoris/sdk/__init__.py:33` — `__version__ = "0.1.0rc1"`
  - `src/chaosmind/collab/server.py:31` — `server_version = "INQORISPlatform/0.1.0rc1"`
- **Verdict:** **PASS**.

## 5. Test claims

- `docs/PROJECT_STATE.md:5,6,11`: records code HEAD `1909bf7` (`101` ahead at `1909bf7`), last full suite `Ran 2021 tests in 498.726s`, `OK (skipped=56)`, exit `0` (`2026-12-27`, Round 41).
- `docs/RC_CHECKLIST_0.1.0rc1.md:5,10`: records code commit `1909bf7` (`101` ahead at `1909bf7`), `Ran 2021 tests in 498.726s`, `OK (skipped=56)`, exit `0` (`m_suite45.log`, deleted after reading).
- Both match `2021` tests and code commit `1909bf7`.
- **Verdict:** **PASS**.

## 6. Tracked and untracked file summary

- **Tracked files (`git ls-files`):** `906` at audit start (`907` once this audit doc is committed).
- **Modified tracked files:** `0`.
- **Untracked files (`git ls-files --others --exclude-standard`):** `428` (not opened):
  - `research/`: `365`
  - `docs/`: `63`
- **Verdict:** **PASS** (keep all 428 untracked files excluded when committing and pushing).

## Delta from 2026-12-26 audit

- **Fixed since 2026-12-26:** `docs/OPERATIONS.md` and `docs/BASELINE_ASSESSMENT_2026-12-26.md` personal paths removed; `pyproject.toml` switched to SPDX `license = "Apache-2.0"` + `license-files = ["LICENSE"]` and gained `[project.urls]`; `.gitignore` rules hardened (added earlier in `6dc871d`); Round 41 hardened local secret storage, redaction, and SQLite permissions (`1909bf7`).
- **Still open:** Redact/review the tracked personal email and quoted local paths in `research/CHAOSMIND_V0_1_FINAL_PUBLICATION_REVIEW.md`, `docs/PUSH_READINESS_AUDIT_2026-12-26.md`, and `docs/RC_CHECKLIST_0.1.0rc1.md`, and correct the inaccurate "untracked today" wording at `docs/RC_CHECKLIST_0.1.0rc1.md:41`.
