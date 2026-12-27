# Release Candidate Artifacts — INQORIS `0.1.0rc3` (Round 62)

- **Code commit built:** `df936c5` (`main`, `Bump version to 0.1.0rc3`)
- **Version:** `0.1.0rc3`
- **Schema version:** `32`
- **Python version:** `Python 3.12.10`
- **Build tool:** `build 1.6.1` (isolated build in `<temp>\inqoris_rc3\build_venv`)
- **Export:** `git archive --format=zip --output=<temp>\inqoris_rc3\head.zip HEAD` (`3,048,251` bytes, `914` extracted files)
- **Supersession:** `v0.1.0rc2` (`3e5316a`) is superseded by `v0.1.0rc3`.

## Built artifacts and checksums (kept outside the repo under `<temp>\inqoris_rc3\dist\`)

| Artifact | Size (bytes) | SHA-256 | Notes |
| --- | ---: | --- | --- |
| `inqoris-0.1.0rc3-py3-none-any.whl` | `641418` | `241fec8ffeae3fabd553bd3e2c64e456433367766bf54344687ebec1917cf431` | `208` files inside wheel archive |
| `inqoris-0.1.0rc3.tar.gz` | `834425` | `9cf8442b42d4a115701abd59557967cbb709df1a5d84df4cac7853a520710dbe` | Source distribution (sdist) |

## Installed-wheel smoke results (`run_venv`, `--no-deps`)

- `pip install --no-deps inqoris-0.1.0rc3-py3-none-any.whl`: `INSTALL_EXIT:0`
- `python -c "import chaosmind; print('PY_VERSION=' + chaosmind.__version__)"`: `PY_VERSION=0.1.0rc3`
- `inqoris --version`: `0.1.0rc3` (`CLI_EXIT:0`)
- Server `/api/v1/health` (free port, fresh DB, stopped immediately): `HEALTH_STATUS= 200 HEALTH_BODY= {"status": "ok", "schema_version": 32}` (`HEALTH_EXIT:0`)

## GitHub Actions CI (run `52069637699` on `df936c5`)

- Overall: `completed` / **`success`**
- `test (3.10)`: `completed` / **`success`** (`2026-12-27T06:35:08Z`–`06:42:07Z`)
- `test (3.12)`: `completed` / **`success`** (`2026-12-27T06:35:08Z`–`06:41:39Z`)

## Status

- Wheel and sdist stay outside the repo and out of git.
- Tag `v0.1.0rc3` and GitHub pre-release are published immediately after this docs commit.
