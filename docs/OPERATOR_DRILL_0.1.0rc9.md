# Operator drill for v0.1.0rc9

## Download and checksum
- Downloaded `inqoris-0.1.0rc9-py3-none-any.whl` from the published release.
- SHA-256 matches `SHA256SUMS.txt`: `9b21e0e316dcbece39ada1b895685776829eaf2ffa6430799c96924b26fd3910`.

## Machine A drill
- `inqoris init --db ...`: `initialised ... schema 33`
- `inqoris doctor`: `ready`
- Health: `{"status": "ok", "schema_version": 33}`
- Created user `bob`, organization `OrgB`, workspace `WSB`, project `ProjB`, operation `OpB` (`concluded`/`completed`), API key `inq_SMV9aaIe...`.

## Operator commands
- `inqoris backup --out`: `C:/Users/.../backup.zip 1572864 33`
- `inqoris housekeeping --dry-run`: `total: 0` / `dry run: no changes made`
- `inqoris housekeeping`: `total: 0`
- `inqoris secrets rotate --dry-run`: `read=0 resealed=0 failed=0`
- `inqoris secrets rotate`: `read=0 resealed=0 failed=0`
- `inqoris apikey list`: `keyB inq_SMV9aaIe owner=bob@example.com scope=read ...`
- `inqoris doctor`: `ready`

## Restore into fresh install
- `inqoris restore --from backup.zip --db restored.sqlite`: `...restored.sqlite 33 -`
- Doctor: `ready`; health: `{"status": "ok", "schema_version": 33}`.
- User `bob` signed in; organization `OrgB`, workspace `WSB`, project `ProjB`, operation `OpB` (`concluded`/`completed`) present.
- API key returned 200 on `GET /api/v1/auth/me`.

## Beginner path
- `inqoris doctor` on an absent database printed `database: not initialised; run: inqoris init --db ...`.
- Running that command initialised the database; doctor then printed `ready`.

## Not proven
- Docker/Compose, PostgreSQL, S3/live Groq, provider email delivery, public TLS, KMS/Vault, multi-host, external sandbox.
