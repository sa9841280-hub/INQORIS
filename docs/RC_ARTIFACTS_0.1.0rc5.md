# Release Candidate Artifacts — INQORIS `0.1.0rc5` (Round 78)

- **Code commit built:** `c555903` (`main`, `Bump version to 0.1.0rc5`)
- **Version:** `0.1.0rc5`
- **Schema version:** `32`
- **Python version:** `Python 3.12.10`
- **Build tool:** `build 1.6.1` (isolated build in `<temp>\inqoris_rc5\build-venv`)
- **Export:** `git archive --format=zip --output=<temp>\inqoris_rc5\head.zip HEAD` (`3,077,488` bytes)
- **Supersession:** `v0.1.0rc4` (`b023ba7`) is superseded by `v0.1.0rc5`.

## Built artifacts and checksums (kept outside the repo under `<temp>\inqoris_rc5\dist\`)

| Artifact | Size (bytes) | SHA-256 | Notes |
| --- | ---: | --- | --- |
| `inqoris-0.1.0rc5-py3-none-any.whl` | `643818` | `24231f80821b4690c5f91d1820d1ab78a3d4ee9bda94289bb1110184a3c11f4b` | `208` files inside wheel archive |
| `inqoris-0.1.0rc5.tar.gz` | `840220` | `bac371733e21e0643759ff978b1a590e8b8df76179fc69918503e0e2906a474d` | Source distribution (sdist) |

## Installed-wheel smoke results (`smoke-venv`, `--no-deps`)

- `pip install --quiet --no-deps inqoris-0.1.0rc5-py3-none-any.whl`: exit `0`
- `python -c "import chaosmind, inqoris.sdk; print(chaosmind.__version__, inqoris.sdk.__version__)"`: `0.1.0rc5 0.1.0rc5`
- `inqoris --version`: `0.1.0rc5`
- Server `/api/v1/health` (free port, fresh DB, stopped immediately): `200`, body `{"status": "ok", "schema_version": 32}`, `Server: INQORISPlatform/0.1.0rc5 Python/3.12.10`

## Local full suite (`c555903`, Windows Python 3.12.10)

- `CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest discover -s tests -t .`
- Result: `Ran 2039 tests in 598.938s`, `OK (skipped=56)`, exit `0`.

## GitHub Actions CI (verified before this push)

- Run `52111370669` on `c555903`:
  - `test (3.10)`: `completed` / `success`
  - `test (3.12)`: `completed` / `success`
- Run `52111370530` on `c555903`:
  - `guards`: `completed` / `success`

## Status

- Wheel and sdist stay outside the repo and out of git.
- Tag `v0.1.0rc5` and GitHub pre-release are created after this commit in Step 9.
- Published release details are recorded in the final reply for this round.
