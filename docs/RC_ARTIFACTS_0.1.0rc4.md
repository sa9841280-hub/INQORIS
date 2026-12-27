# Release Candidate Artifacts — INQORIS `0.1.0rc4` (Round 66)

- **Code commit built:** `f78b044` (`main`, `Bump version to 0.1.0rc4`)
- **Version:** `0.1.0rc4`
- **Schema version:** `32`
- **Python version:** `Python 3.12.10`
- **Build tool:** `build 1.6.1` (isolated build in `<temp>\inqoris_rc4\build-venv`)
- **Export:** `git archive --format=zip --output=<temp>\inqoris_rc4\head.zip HEAD` (`3,056,679` bytes, `917` extracted files)
- **Supersession:** `v0.1.0rc3` (`2138685`) is superseded by `v0.1.0rc4`.
- **Rate limiter proof note:** Cross-process rate limiting in `tests/test_phase19_5_31_durable_rate_limit.py` is proven across two independent `Database` connections to one SQLite file inside one process, not two separate operating-system processes.

## Built artifacts and checksums (kept outside the repo under `<temp>\inqoris_rc4\dist\`)

| Artifact | Size (bytes) | SHA-256 | Notes |
| --- | ---: | --- | --- |
| `inqoris-0.1.0rc4-py3-none-any.whl` | `642954` | `b9c201a74b4590e1f16850a92a1a8ebbbdd8da9fdb69ccf4c00ee99b0f8d2347` | `208` files inside wheel archive |
| `inqoris-0.1.0rc4.tar.gz` | `837300` | `baa46f31519f465a66301f4247f756ebb16b6c4b26db52594439b625c2188a01` | Source distribution (sdist) |

## Installed-wheel smoke results (`smoke-venv`, `--no-deps`)

- `pip install --quiet --no-deps inqoris-0.1.0rc4-py3-none-any.whl`: exit `0`
- `python -c "import chaosmind, inqoris.sdk; print(chaosmind.__version__, inqoris.sdk.__version__)"`: `0.1.0rc4 0.1.0rc4`
- `inqoris --version`: `0.1.0rc4`
- Server `/api/v1/health` (free port, fresh DB, stopped immediately): `200`, body `{"status": "ok", "schema_version": 32}`, `Server: INQORISPlatform/0.1.0rc4 Python/3.12.10`

## Local full suite (`f78b044`, Windows Python 3.12.10)

- `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .`
- Result: `Ran 2035 tests in 514.908s`, `OK (skipped=56)`, exit `0`.

## GitHub Actions CI (verified prior runs before this push)

- Run `52095369065` on `f1ba5ef` (Round 64 code+docs):
  - `test (3.10)`: `completed` / **`success`** (`2026-12-27T10:32:04Z`–`10:39:05Z`)
  - `test (3.12)`: `completed` / **`success`** (`2026-12-27T10:32:02Z`–`10:38:04Z`)
- Run `52096249188` on `aab60de` (Round 65 CI record):
  - `test (3.10)`: `completed` / **`success`** (`2026-12-27T10:39:54Z`–`10:46:44Z`)
  - `test (3.12)`: `completed` / **`success`** (`2026-12-27T10:39:55Z`–`10:46:33Z`)

## Status

- Wheel and sdist stay outside the repo and out of git.
- Tag `v0.1.0rc4` and GitHub pre-release are published (see below).

## Published release

- **Release URL:** `https://github.com/sa9841280-hub/INQORIS/releases/tag/v0.1.0rc4` (`isPrerelease: true`)
- **Tag object:** `01d19193f90141d4d77f357599530d64068916b2` (annotated `v0.1.0rc4`)
- **Peeled tag commit:** `b023ba7` (`b023ba78f70deb1ebb1a53eb4df35b5376cab8bc`)
- **GitHub Actions CI (run `52098201191` on `b023ba7`):**
  - Overall: `completed` / **`success`**
  - `test (3.10)`: `completed` / **`success`** (`2026-12-27T10:57:46Z`–`11:04:49Z`)
  - `test (3.12)`: `completed` / **`success`** (`2026-12-27T10:57:45Z`–`11:04:37Z`)
- **Uploaded assets:** `inqoris-0.1.0rc4-py3-none-any.whl` (`642954` B), `inqoris-0.1.0rc4.tar.gz` (`837300` B), `SHA256SUMS.txt` (`190` B)
- **Download verification:** `SHA256SUMS.txt` `MATCH` (`b9c201a74b4590e1f16850a92a1a8ebbbdd8da9fdb69ccf4c00ee99b0f8d2347`), `inqoris --version` → `0.1.0rc4`
- **Final state after Round 66:** `0` ahead / `0` behind `origin/main`
