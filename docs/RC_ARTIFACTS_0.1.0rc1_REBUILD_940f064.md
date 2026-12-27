# Rebuilt Artifacts from CI-Fixed Commit `940f064` (Round 49)

- **Commit built:** `940f064` (`main`, pushed to `origin/main` in Round 49)
- **Version printed by package:** **`0.1.0rc1`** (the package version was **not** bumped in this round, so the built artifacts and this filename truthfully use `0.1.0rc1`, not `0.1.0rc2`)
- **Python version:** `Python 3.12.10`
- **Build tool:** `build 1.6.1` (isolated build in `%TEMP%\inqoris_rc2\build_venv`)
- **Export:** `git archive --format=zip --output=<temp>\inqoris_rc2\head.zip HEAD` (`3,025,572` bytes, `908` extracted files)
- **CI run triggered by `940f064`:** run `52062507194` (`tests` workflow on `main`, `push`, `status: queued` when recorded)
- **Supersession note:** The earlier `v0.1.0rc1` release (`3f8af34`) is superseded because it failed Linux CI (run `52058977172`).

## Built artifacts (kept outside the repo under `<temp>\inqoris_rc2\dist\`)

| Artifact | Size (bytes) | SHA-256 | Notes |
| --- | ---: | --- | --- |
| `inqoris-0.1.0rc1-py3-none-any.whl` | `636046` | `1f1e5cac7d31f6d36025334addddd19de54d6ba75125dd3811933a09222cf059` | `208` files inside wheel archive |
| `inqoris-0.1.0rc1.tar.gz` | `823576` | `83ad33ebc0d8be5b1207feecfc6ad4d57d4f79f36965270e7330b15c885f0d05` | Source distribution (sdist) |

## Installed-wheel smoke results (`run_venv`, `--no-deps`)

1. `python -c "import chaosmind; print(chaosmind.__version__)"`: **`0.1.0rc1`** (loaded from `run_venv\Lib\site-packages\chaosmind\__init__.py`)
2. `inqoris --version`: **`0.1.0rc1`** (`VERSION_EXIT:0`)
3. Server `/api/v1/health` (free port, fresh DB, stopped immediately): **`STATUS= 200 BODY= {"status": "ok", "schema_version": 32}`** (`HEALTH_EXIT:0`)

## Status

- No tag created, no GitHub release created or edited, and this Round 49 docs commit stays local (not pushed).
- Wheel and sdist stay outside the repo and out of git.
