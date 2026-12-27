# Release Candidate Artifacts — INQORIS `0.1.0rc2` (Round 52)

- **Code commit built:** `332996a` (`main`, `Bump version to 0.1.0rc2`)
- **Version:** `0.1.0rc2`
- **Python version:** `Python 3.12.10`
- **Build tool:** `build 1.6.1` (isolated build in `<temp>\inqoris_rc2b\build_venv`)
- **Export:** `git archive --format=zip --output=<temp>\inqoris_rc2b\head.zip HEAD` (`3,026,842` bytes, `909` extracted files)
- **Supersession:** `v0.1.0rc1` (`3f8af34`) is superseded because it failed Linux CI (run `52058977172`).

## Built artifacts and checksums (kept outside the repo under `<temp>\inqoris_rc2b\dist\`)

| Artifact | Size (bytes) | SHA-256 | Notes |
| --- | ---: | --- | --- |
| `inqoris-0.1.0rc2-py3-none-any.whl` | `636045` | `eb1b12945a9b12866c9776ccf57768eb5e7b1345f9b12e3b5fe13087256892b8` | `208` files inside wheel archive |
| `inqoris-0.1.0rc2.tar.gz` | `823695` | `a7f6899cf5232e2e6df97b47eaee519b83dafaa63717d7942e67d535289b4902` | Source distribution (sdist) |

## Installed-wheel smoke results (Round 51, `run_venv`, `--no-deps`)

- `pip install --no-deps inqoris-0.1.0rc2-py3-none-any.whl`: `INSTALL_EXIT:0`
- `python -c "import chaosmind; print('PY_VERSION=' + chaosmind.__version__)"`: `PY_VERSION=0.1.0rc2`
- `inqoris --version`: `0.1.0rc2` (`CLI_EXIT:0`)

## GitHub Actions CI (run `52064017698` on `332996a`)

- Overall: `completed` / **`success`**
- `test (3.10)`: `completed` / **`success`** (`2026-12-27T05:40:02Z`–`05:47:30Z`)
- `test (3.12)`: `completed` / **`success`** (`2026-12-27T05:40:05Z`–`05:45:30Z`)

## Status

- Wheel and sdist stay outside the repo and out of git.
- Tag `v0.1.0rc2` and GitHub pre-release are published immediately after this docs commit.
